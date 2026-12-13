"""El texto de una ficha de un Gamer's Handbook de TSR: características, datos y textos (sin interfaz).

Cada página tiene tres columnas (el dibujo ocupa lo alto de las dos de la derecha, y se descarta porque tesseract no se
fía de lo que «lee» en él). Los apartados llevan siempre los mismos títulos. Las características se comprueban solas:
cada rango tiene su cifra, la salud es la suma de las cuatro primeras y el karma la de las tres últimas."""
import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from PIL import Image, ImageOps

from . import glossary, handbook, readcache, rpg, rpgtables

DPI = 300
READER = 6   # súbelo si cambia cómo se lee una ficha: las guardadas se vuelven a leer
COLUMNS = ((0.0, 0.352), (0.352, 0.658), (0.658, 1.0))
TOP, BOTTOM = 0.075, 0.955          # entre la franja del nombre y el número de página
ABILITIES = "FASERIP"
# los rangos del juego y su cifra corriente (las clases y «Shift», más allá de lo humano); «SH0» (Nulo, debajo de
# Endeble) y «BY» (Beyond/Más allá, sin cifra fija en los libros: su número es solo un relleno para ordenarlo y
# colorearlo, nunca un dato real) son los dos extremos de la escala (issue #45 revisado)
RANKS = {"SH0": 0, "FE": 2, "PR": 4, "TY": 6, "GD": 10, "EX": 20, "RM": 30, "IN": 40, "AM": 50, "MN": 75, "UN": 100,
         "SHX": 150, "SHY": 200, "SHZ": 500, "CL1000": 1000, "CL3000": 3000, "CL5000": 5000, "BY": 10000}
_BY_NUMBER = {number: rank for rank, number in RANKS.items()}
_ALIASES = {"FB": "FE", "PA": "PR", "TV": "TY", "6D": "GD", "G0": "GD", "BM": "RM", "1N": "IN", "LN": "IN",
            "AN": "AM", "MM": "MN", "ON": "UN", "UM": "UN"}
_RANKED = re.compile(r"^(.*?)\(\s*([\dOolI,]+)\s*\)")
# la sigla de cada línea y cómo la lee a veces el OCR
_STAT_LINE = re.compile(r"^(Ss|[FASERIPsl|1])\s+(.+)$")
_LETTERS = {"Ss": "S", "s": "S", "l": "I", "|": "I", "1": "I"}
_DIRT = "~—-_.,'’| "       # lo que el escaneo deja pegado delante de una línea
# los rangos de clase, que el libro a veces escribe sin su cifra detrás
_CLASS = re.compile(r"^(?:CL|CLASS)\s?([135][0O]{3})$", re.IGNORECASE)
_STATISTIC = re.compile(r"\(\s*[\dOolI,]+\s*\)|\bCL[135][0O]{3}\b|^(?:STATISTICS|Health|Karma|Resources|Popularity)\b", re.IGNORECASE)
HEADINGS = {"STATISTICS": "statistics", "BACKGROUND": "background", "KNOWN POWERS": "powers", "TALENTS": "talents",
            "CONTACTS": "contacts", "ROLE-PLAYING NOTES": "roleplaying", "HISTORY": "history",
            "ADDITIONAL NOTES": "notes"}
_HEADING = re.compile(r"^(" + "|".join(HEADINGS) + r")\s*:?\s*(.*)$")
_INLINE = re.compile(r"^(Talents|Contacts|TALENTS|CONTACTS|falents)\s*:\s*(.*)$")
# restos de una marca del escaneo delante de un título («(0 KNOWN POWERS:»): solo si el título va solo en su línea
_SPECK = re.compile(r"^\S{1,3}\s+(?=(?:" + "|".join(HEADINGS) + r")\s*:?$)")
# los datos personales, que empiezan cada uno con su etiqueta
BACKGROUND = ("Real Name", "Occupation", "Legal Status", "Identity", "Other Known Aliases", "Place of Birth",
              "Marital Status", "Known Relatives", "Base of Operations", "Past Group Affiliations",
              "Past Group Affiliation", "Present Group Affiliations", "Present Group Affiliation", "Group Affiliation")
_LABEL = re.compile(r"^(" + "|".join(BACKGROUND) + r")\s*[:;.]\s*(.*)$", re.IGNORECASE)
# «identity.» al final de una frase partida no abre el dato; «identity: Secret», mal leída la mayúscula, sí
_SENTENCE_END = re.compile(r"^[a-z][^:;.]*\.")
_SUBHEAD = re.compile(r"^([A-Z0-9.][^:.]{1,45}):\s*(.*)$")


@dataclass
class Stat:
    rank: str = ""          # «EX»; vacío si no se pudo saber
    number: int | None = None
    deduced: bool = False   # la cifra no se leyó bien: sale de la suma del juego, y coincide con su rango


@dataclass
class Statistics:
    abilities: list[Stat] = field(default_factory=lambda: [Stat() for _ in ABILITIES])   # en el orden FASERIP
    health: int | None = None
    karma: int | None = None
    resources: str = ""
    popularity: str = ""
    unsummable: bool = False   # el libro no da una cifra de salud o de karma («Varies»): no hay con qué comprobar

    @property
    def complete(self) -> bool:
        return all(stat.rank and stat.number is not None for stat in self.abilities)

    @property
    def checks(self) -> bool:
        """Si las dos sumas del juego cuadran. Es buena señal, no una garantía de cada valor."""
        if not self.complete or self.health is None or self.karma is None:
            return False
        numbers = [stat.number for stat in self.abilities]
        return sum(numbers[:4]) == self.health and sum(numbers[4:]) == self.karma

    def deduce(self) -> None:
        """Si en una de las sumas falla un solo valor y la cuenta pide justo la cifra corriente de su rango, es esa:
        «RM (80)» con una salud que solo cuadra con 30 es un 3 leído como 8. Si falla más de uno, no se toca nada."""
        for part, total in ((self.abilities[:4], self.health), (self.abilities[4:], self.karma)):
            if total is None:
                continue
            doubtful = [stat for stat in part if not stat.rank or stat.number != RANKS[stat.rank]]
            if len(doubtful) != 1 or any(stat.number is None for stat in part if stat is not doubtful[0]):
                continue
            wanted = total - sum(stat.number for stat in part if stat is not doubtful[0])
            odd = doubtful[0]
            # hace falta que el rango leído lo confirme: sacar un valor solo de la suma haría que cuadrara por fuerza
            if wanted != odd.number and odd.rank and _BY_NUMBER.get(wanted) == odd.rank:
                odd.number, odd.deduced = wanted, True


@dataclass
class Form:
    """Otra forma o momento del mismo personaje, con sus propias características (de una tabla de varias columnas)."""
    name: str
    statistics: Statistics
    image: str = ""   # tu imagen de esta forma (ver rpgimages); se guarda aparte de la ficha
    es_name: str = ""   # cómo se llama en español; se guarda con las traducciones, como el del personaje


@dataclass
class Member:
    """Un personaje: el de la ficha, o cada uno (miembro o forma) de una ficha de grupo."""
    name: str = ""
    statistics: Statistics | None = None
    background: list[tuple[str, str]] = field(default_factory=list)
    texts: dict[str, list[tuple[str, str]]] = field(default_factory=dict)   # apartado -> [(subtítulo, texto)]
    # la versión en español escrita o repasada a mano (ver rpgfixes). Los textos van a la par de `texts`: en cada
    # apartado, tantos (subtítulo, texto) como en inglés, vacío lo que no esté traducido
    es_background: dict[str, str] = field(default_factory=dict)   # etiqueta en inglés -> valor
    es_texts: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    form: str = ""                                           # cómo se llama la forma de `statistics`, si hay más
    others: list[Form] = field(default_factory=list)         # y las demás
    image: str = ""                                          # la imagen de la primera forma, o del personaje
    es_name: str = ""     # su nombre en español mientras se edita; se guarda con las traducciones, no en la ficha
    es_form: str = ""     # y el de la primera forma

    @property
    def forms(self) -> list[Form]:
        """Todas sus formas, la primera la de `statistics`. Vacío si no tiene características."""
        return [] if self.statistics is None else [Form(self.form, self.statistics, self.image, self.es_form), *self.others]


@dataclass
class Record:
    members: list[Member] = field(default_factory=lambda: [Member()])
    fixed: bool = field(default=False, compare=False)   # corregida a mano (ver rpgfixes): se enseña tal cual

    @property
    def statistics(self) -> list[Statistics]:
        return [form.statistics for member in self.members for form in member.forms]

    @property
    def reliable(self) -> bool:
        """Si cada cosa parece estar con su personaje. En una ficha de grupo, cada uno necesita nombre; y nadie puede
        tener dos veces el mismo dato personal, que es lo que pasa cuando se mezclan dos."""
        if self.fixed:
            return True
        if any(len({label for label, _value in member.background}) != len(member.background)
               for member in self.members):
            return False
        with_numbers = [member for member in self.members if member.statistics is not None]
        return len(with_numbers) <= 1 or all(member.name for member in with_numbers)


def _digits(text: str) -> int | None:
    plain = text.translate(str.maketrans("OolI", "0011")).replace(",", "")
    return int(plain) if plain.isdigit() else None


def stat(value: str) -> Stat | None:
    """«EX (20)» → rango y cifra. Si uno de los dos se ha leído mal, el otro lo dice; si se contradicen, queda sin
    rango para que se vea que hay que revisarlo."""
    if bare := _CLASS.match(value.strip()):
        rank = "CL" + bare[1].upper().replace("O", "0")
        return Stat(rank, RANKS[rank])
    found = _RANKED.match(value.strip())
    if not found:
        return None
    letters = re.sub(r"[^A-Z0-9]", "", found[1].upper().replace("SHIFT", "SH").replace("CLASS", "CL"))
    letters = _ALIASES.get(letters, letters)
    number = _digits(found[2])
    if letters in RANKS:
        if number is None:
            return Stat(letters, RANKS[letters])
        # una cifra distinta de la corriente puede ser correcta (los rangos abarcan un tramo), pero no la de otro rango
        return Stat(letters if _BY_NUMBER.get(number, letters) == letters else "", number)
    return Stat(_BY_NUMBER.get(number, ""), number)


def _join(lines: Sequence[str]) -> str:
    """Las líneas seguidas, deshaciendo los cortes de palabra."""
    return handbook._join([line.rstrip(" —_~") for line in lines if line.strip(" —_~.-")])[0] if lines else ""


_CAPITALS = re.compile(r"^[\"“]?[A-Z][A-Z0-9 .,'’\"“”()&/-]{2,34}$")


def _name_before(lines: list[str]) -> str:
    """Quita del final de `lines` las que son el nombre del miembro que empieza (en mayúsculas, a veces en dos líneas) y
    lo devuelve."""
    found: list[str] = []
    while lines and len(found) < 2 and _CAPITALS.match(lines[-1].strip()) and not _HEADING.match(lines[-1].strip()):
        found.insert(0, lines.pop().strip())
    return re.sub(r"(?<=[A-Z])- (?=[A-Z])", "", " ".join(found))   # «TATTER-» + «DEMALION»


NEW_PAGE = "\f"   # entre las líneas, dónde empieza cada página


def parse(lines: Sequence[str], entry: str = "") -> Record:
    """De las líneas de todas las columnas, en orden de lectura, a la ficha. Cada «STATISTICS» después del primero abre
    otro personaje, con el nombre que lo precede.

    `entry`: el nombre de la ficha, el de la franja de sus páginas. El primer personaje, si no trae el suyo escrito en
    la página, es ese. Y una «HISTORY» que encabeza una página es la de él, aunque antes se haya colado otro que
    comparte las anteriores (la historia de Thor, tras las páginas que comparte con Beta Ray Thor)."""
    record = Record()
    member = record.members[0]
    section, subtitle, pending = "", "", []
    stats: Statistics | None = None
    label, slot = "", 0
    page_start = False
    shown_name = handbook.display_name(entry).upper()

    def close():
        nonlocal pending, subtitle, label
        text = _join(pending)
        if section == "background" and label:
            member.background.append((label, text))
        elif section and section not in ("statistics", "background") and (text or subtitle):
            member.texts.setdefault(section, []).append((subtitle, text))
        pending, subtitle, label = [], "", ""

    for raw in lines:
        if raw == NEW_PAGE:
            page_start = True
            continue
        line = _SPECK.sub("", raw.strip().lstrip("~—-_ "))
        if _HEADING.match(bare := line.lstrip(_DIRT)):   # «-.STATISTICS»; en el texto, unos puntos suspensivos se quedan
            line = bare
        if not line:
            continue
        opens_page, page_start = page_start, False
        if heading := _HEADING.match(line):
            if HEADINGS[heading[1]] == "statistics":
                name = _name_before(pending)
                close()
                if member.statistics is not None:
                    member = Member()
                    record.members.append(member)
                member.name = name or member.name
                stats = member.statistics = Statistics()
                slot = 0
            else:
                close()
                first = record.members[0]
                if (opens_page and HEADINGS[heading[1]] == "history" and member is not first
                        and (first.name or shown_name).upper() == shown_name):
                    member = first
                if heading[2]:
                    pending = [heading[2]]
            section = HEADINGS[heading[1]]
            continue
        if inline := _INLINE.match(line):
            close()
            section = inline[1].lower().replace("falents", "talents")
            pending = [inline[2]] if inline[2] else []
            continue
        if section == "statistics" and stats is not None:
            if found := re.match(r"^(Health|Karma)\s*[:;.]\s*(.*)$", line, re.IGNORECASE):
                number = _digits(found[2].split()[0]) if found[2].split() else None
                setattr(stats, found[1].lower(), number)
                stats.unsummable = stats.unsummable or (number is None and bool(found[2].strip()))
            elif found := re.match(r"^(Resources|Popularity)\s*[:;.]\s*(.+)$", line, re.IGNORECASE):
                setattr(stats, found[1].lower(), found[2].strip())
            elif slot < len(ABILITIES):
                lettered = _STAT_LINE.match(line)
                if (value := stat(lettered[2] if lettered else line)) is not None:
                    if lettered:   # la sigla dice cuál es, aunque se haya perdido alguna línea de antes
                        letter = _LETTERS.get(lettered[1], lettered[1])
                        slot = max(ABILITIES.index(letter), slot)
                    stats.abilities[slot] = value
                    slot += 1
            continue
        if section == "background":
            if (found := _LABEL.match(line)) and not _SENTENCE_END.match(line):
                close()
                label = next(name for name in BACKGROUND if name.lower() == found[1].lower())
                pending = [found[2]] if found[2] else []
            else:
                pending.append(line)
            continue
        if section == "powers" and (found := _SUBHEAD.match(line)):
            close()
            subtitle, pending = found[1], [found[2]] if found[2] else []
            continue
        pending.append(line)
    close()
    if entry and not record.members[0].name and len(record.members) > 1:
        record.members[0].name = shown_name
    for found_statistics in record.statistics:
        found_statistics.deduce()
    return record


def lines_from(tsv: str) -> list[str]:
    """Las líneas de una columna. Como en el Handbook, fuera lo poco fiable (lo que «lee» en el dibujo), salvo las de las
    características: una cifra dudosa vale más que una línea de menos, y las sumas ya dicen si está bien."""
    rows: dict[tuple, list] = {}
    for row in tsv.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) >= 12 and cells[0] == "5" and cells[11].strip():
            rows.setdefault(tuple(cells[1:5]), []).append((float(cells[10]), cells[11]))
    found = []
    for words in rows.values():
        whole = " ".join(word for _confidence, word in words)
        # una mancha delante («~ STATISTICS», a la que tesseract no da ninguna confianza) no puede tirar el título
        if len(words) <= 5 and _STATISTIC.search(whole.lstrip(_DIRT)):
            found.append(whole)
        else:
            average = sum(confidence for confidence, _word in words) / len(words)
            floor = 0 if average >= handbook.GOOD_LINE else handbook.MIN_WORD
            text = " ".join(word for confidence, word in words if confidence >= floor)
            if average >= handbook.MIN_LINE and text:
                found.append(text)
    return found


# ---- Para el gráfico, la traducción y tus correcciones ------------------------------------
STEPS = len(RANKS)
HUMAN_STEPS = list(RANKS).index("UN") + 1      # hasta «Unearthly»: la escala corriente del gráfico
# los apartados de texto, con el título con el que se envían a traducir
TEXT_TITLES = (("powers", "Powers"), ("talents", "Talents"), ("contacts", "Contacts"),
               ("roleplaying", "Role-playing notes"), ("history", "History"), ("notes", "Notes"))


def rank_step(stat: Stat) -> int | None:
    """El anillo del gráfico que le toca: los rangos van a la misma distancia unos de otros (en cifras, de 2 a 5000, un
    solo valor alto aplastaría a los demás). None si no se sabe el rango: no se dibuja como un cero."""
    return list(RANKS).index(stat.rank) + 1 if stat.rank in RANKS else None


def sections(member: Member) -> list[handbook.Section]:
    """Los textos de un personaje como apartados con datos, que es como se traducen y se corrigen. Cada apartado de texto
    va con sus subtítulos como etiquetas."""
    found = [handbook.Section("Background", list(member.background))] if member.background else []
    for name, title in TEXT_TITLES:
        if blocks := member.texts.get(name):
            found.append(handbook.Section(title, [(subtitle or title, text) for subtitle, text in blocks]))
    return found


def subtitles(original: Sequence[handbook.Section]) -> list[str]:
    """Los subtítulos de los apartados de texto (nombres de poderes y bloques), sin repetir."""
    return list(dict.fromkeys(label for section in original if section.title != "Background"
                              for label, _value in section.fields if label and label != section.title))


def with_titles(original: Sequence[handbook.Section], shown: Sequence[handbook.Section],
                titles: dict[str, str]) -> list[handbook.Section]:
    """`shown` con los subtítulos traducidos."""
    return [handbook.Section(section.title, [
        (label if source.title == "Background" else titles.get(read, label), value)
        for (read, _english), (label, value) in zip(source.fields, section.fields, strict=True)])
        for source, section in zip(original, shown, strict=True)]


def untitled(member: Member, original: Sequence[handbook.Section], titles: dict[str, str]) -> list[str]:
    """Los subtítulos que siguen en inglés: ni traducidos ni escritos a mano."""
    written = {subtitle for name, blocks in member.texts.items()
               for (subtitle, _text), (title, _translated) in zip(blocks, member.es_texts.get(name, []), strict=False)
               if title}
    return [found for found in subtitles(original) if found not in titles and found not in written]


def written_spanish(member: Member, shown: Sequence[handbook.Section]) -> list[handbook.Section]:
    """`shown` (los apartados de `sections`, en inglés o ya traducidos) con lo que haya en español escrito a mano."""
    names = {title: name for name, title in TEXT_TITLES}
    result = []
    for source, section in zip(sections(member), shown, strict=True):   # se reconocen por el original
        if source.title == "Background":
            fields = [(label, member.es_background.get(original) or value)
                      for (original, _english), (label, value) in zip(source.fields, section.fields, strict=True)]
        else:
            spanish = member.es_texts.get(names[source.title], [])
            fields = []
            for at, (label, value) in enumerate(section.fields):
                title, text = spanish[at] if at < len(spanish) else ("", "")
                fields.append((title or label, text or value))
        result.append(handbook.Section(section.title, fields))
    return result


def missing_spanish(member: Member) -> int:
    """Cuántos datos y textos en inglés no tienen su versión en español."""
    count = sum(1 for label, value in member.background
                if value and not member.es_background.get(label) and not glossary.common(value))
    for name, blocks in member.texts.items():
        spanish = member.es_texts.get(name, [])
        for at, (subtitle, text) in enumerate(blocks):
            title, translated = spanish[at] if at < len(spanish) else ("", "")
            count += bool(text and not translated) + bool(subtitle and not title)
    return count


def corrected(statistics: Statistics, edits: dict[str, str]) -> Statistics:
    """Las características con tus correcciones por encima: «F» → «EX 20» (o vacío), «health» y «karma» → una cifra,
    «resources» y «popularity» → el texto."""
    abilities = [replace(stat) for stat in statistics.abilities]
    for at, letter in enumerate(ABILITIES):
        if (value := edits.get(letter)) is not None:
            rank, _space, number = value.partition(" ")
            abilities[at] = Stat(rank if rank in RANKS else "", _digits(number))
    result = replace(statistics, abilities=abilities)
    for name in ("health", "karma"):
        if (value := edits.get(name)) is not None:
            setattr(result, name, _digits(value))
            result.unsummable = False
    for name in ("resources", "popularity"):
        if (value := edits.get(name)) is not None:
            setattr(result, name, value)
    return result


def _number(text: str) -> int | None:
    return _digits(text.lstrip("-–— "))


def form_from(column: rpgtables.Column) -> Form:
    statistics = Statistics([stat(value) or Stat() for value in column.abilities], _number(column.health),
                            _number(column.karma), column.resources, column.popularity)
    statistics.unsummable = any(value.isalpha() for value in (column.health, column.karma))
    statistics.deduce()
    return Form(column.name, statistics)


def add_forms(record: Record, forms: list[Form]) -> Record:
    """Pone las formas de las tablas en su personaje: aquel cuya «STATISTICS» se quedó sin cifras al taparlas."""
    if not forms:
        return record
    empty = (member for member in record.members
             if member.statistics is not None and all(s == Stat() for s in member.statistics.abilities))
    member = next(empty, record.members[0])
    member.form, member.statistics = forms[0].name, forms[0].statistics
    member.others = forms[1:]
    return record


def column_images(page: Image.Image) -> list[Image.Image]:
    gray = ImageOps.grayscale(page)
    width, height = gray.size
    return [gray.crop((int(width * left), int(height * TOP), int(width * right), int(height * BOTTOM)))
            for left, right in COLUMNS]


def read(path: str, pages: Sequence[int], reader: Callable[[Image.Image], str] | None = None,
         limit: int = 12, entry: str = "",
         page_reader: Callable[[Image.Image], str] | None = None) -> Record:
    """Lee las páginas de una ficha. `reader` da la salida TSV de tesseract para una columna y `page_reader`, la de una
    página entera, que solo se pide en las que tienen «STATISTICS», para buscar tablas de varias columnas."""
    reader = reader or (lambda image: handbook._tesseract(image, "--psm", "4", "tsv"))
    page_reader = page_reader or (lambda image: handbook._tesseract(image, "--psm", "11", "tsv"))
    images = [ImageOps.grayscale(rpg.render(Path(path), page, dpi=DPI)) for page in list(pages)[:limit]]

    def columns_of(pool, wanted: list) -> list[list[str]]:
        """Las líneas de cada página de `wanted`, columna tras columna."""
        crops = [column_images(image) for image in wanted]
        found = iter(list(pool.map(reader, [column for page in crops for column in page])))
        return [[line for _column in page for line in lines_from(next(found))] for page in crops]

    forms: list[Form] = []
    with ThreadPoolExecutor(handbook.OCR_THREADS) as pool:
        read_pages = columns_of(pool, images)
        for number, lines in enumerate(read_pages):
            if not any((heading := _HEADING.match(line.strip())) and heading[1] == "STATISTICS" for line in lines):
                continue
            found = rpgtables.tables(rpgtables.words_from(page_reader(images[number])))
            if found:   # la tabla se tapa y la página se lee otra vez: sus restos no se mezclan con los textos
                masked = images[number].copy()
                for table in found:
                    masked.paste(255, table.box)
                read_pages[number] = columns_of(pool, [masked])[0]
                forms += [form_from(column) for table in found for column in table.columns]
    return add_forms(parse([line for lines in read_pages for line in (NEW_PAGE, *lines)], entry), forms)


def _encode(record: Record):
    return asdict(record) if record != Record() else None   # de la que no se sacó nada no hay qué guardar


def _statistics(data: dict) -> Statistics:
    return Statistics(**{**data, "abilities": [Stat(**value) for value in data["abilities"]]})


def _decode(data: dict) -> Record:
    members = []
    for item in data["members"]:
        found = item["statistics"]
        statistics = None if found is None else _statistics(found)
        others = [Form(other["name"], _statistics(other["statistics"])) for other in item["others"]]
        members.append(Member(item["name"], statistics, [(label, value) for label, value in item["background"]],
                              {name: [(title, text) for title, text in blocks]
                               for name, blocks in item["texts"].items()},
                              dict(item.get("es_background", {})),
                              {name: [(title, text) for title, text in blocks]
                               for name, blocks in item.get("es_texts", {}).items()}, item["form"], others))
    return Record(members)


def peek(store: Path, path: str, pages: Sequence[int]) -> Record | None:
    """La ficha si ya está leída y guardada; None si habría que leer el PDF."""
    return readcache.peek(store, "rpg", READER, path, pages, _decode)


def saved(store: Path, path: str, pages: Sequence[int], entry: str = "") -> Record:
    """La ficha, leída solo si no lo estaba ya."""
    return readcache.cached(store, "rpg", READER, path, pages, lambda: read(path, pages, entry=entry), _encode,
                            _decode)
