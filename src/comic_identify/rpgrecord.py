"""El texto de una ficha de un Gamer's Handbook de TSR: características, datos y textos (sin interfaz).

Cada página tiene tres columnas (el dibujo ocupa lo alto de las dos de la derecha, y se descarta porque tesseract no se
fía de lo que «lee» en él). Los apartados llevan siempre los mismos títulos. Las características se comprueban solas:
cada rango tiene su cifra, la salud es la suma de las cuatro primeras y el karma la de las tres últimas."""
import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from PIL import Image, ImageOps

from . import handbook, rpg

DPI = 300
COLUMNS = ((0.0, 0.352), (0.352, 0.658), (0.658, 1.0))
TOP, BOTTOM = 0.075, 0.955          # entre la franja del nombre y el número de página
ABILITIES = "FASERIP"
# los rangos del juego y su cifra corriente (las clases y «Shift», más allá de lo humano)
RANKS = {"FE": 2, "PR": 4, "TY": 6, "GD": 10, "EX": 20, "RM": 30, "IN": 40, "AM": 50, "MN": 75, "UN": 100,
         "SHX": 150, "SHY": 200, "SHZ": 500, "CL1000": 1000, "CL3000": 3000, "CL5000": 5000}
_BY_NUMBER = {number: rank for rank, number in RANKS.items()}
_ALIASES = {"FB": "FE", "PA": "PR", "TV": "TY", "6D": "GD", "G0": "GD", "BM": "RM", "1N": "IN", "LN": "IN",
            "AN": "AM", "MM": "MN", "ON": "UN", "UM": "UN"}
_RANKED = re.compile(r"^(.*?)\(\s*([\dOolI,]+)\s*\)")
# la sigla de cada línea y cómo la lee a veces el OCR
_STAT_LINE = re.compile(r"^(Ss|[FASERIPsl|1])\s+(.+)$")
_LETTERS = {"Ss": "S", "s": "S", "l": "I", "|": "I", "1": "I"}
_STATISTIC = re.compile(r"\(\s*[\dOolI,]+\s*\)|^(?:STATISTICS|Health|Karma|Resources|Popularity)\b", re.IGNORECASE)
HEADINGS = {"STATISTICS": "statistics", "BACKGROUND": "background", "KNOWN POWERS": "powers", "TALENTS": "talents",
            "CONTACTS": "contacts", "ROLE-PLAYING NOTES": "roleplaying", "HISTORY": "history",
            "ADDITIONAL NOTES": "notes"}
_HEADING = re.compile(r"^(" + "|".join(HEADINGS) + r")\s*:?\s*(.*)$")
_INLINE = re.compile(r"^(Talents|Contacts|TALENTS|CONTACTS)\s*:\s*(.*)$")
# los datos personales, que empiezan cada uno con su etiqueta
BACKGROUND = ("Real Name", "Occupation", "Legal Status", "Identity", "Other Known Aliases", "Place of Birth",
              "Marital Status", "Known Relatives", "Base of Operations", "Past Group Affiliations",
              "Past Group Affiliation", "Present Group Affiliations", "Present Group Affiliation", "Group Affiliation")
_LABEL = re.compile(r"^(" + "|".join(BACKGROUND) + r")\s*[:;.]\s*(.*)$", re.IGNORECASE)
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
class Member:
    """Un personaje: el de la ficha, o cada uno (miembro o forma) de una ficha de grupo."""
    name: str = ""
    statistics: Statistics | None = None
    background: list[tuple[str, str]] = field(default_factory=list)
    texts: dict[str, list[tuple[str, str]]] = field(default_factory=dict)   # apartado -> [(subtítulo, texto)]


@dataclass
class Record:
    members: list[Member] = field(default_factory=lambda: [Member()])

    @property
    def statistics(self) -> list[Statistics]:
        return [member.statistics for member in self.members if member.statistics is not None]

    @property
    def reliable(self) -> bool:
        """Si cada cosa parece estar con su personaje. En una ficha de grupo, cada uno necesita nombre; y nadie puede
        tener dos veces el mismo dato personal, que es lo que pasa cuando se mezclan dos."""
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


def parse(lines: Sequence[str]) -> Record:
    """De las líneas de todas las columnas, en orden de lectura, a la ficha. Cada «STATISTICS» después del primero abre
    otro personaje, con el nombre que lo precede."""
    record = Record()
    member = record.members[0]
    section, subtitle, pending = "", "", []
    stats: Statistics | None = None
    label, slot = "", 0

    def close():
        nonlocal pending, subtitle, label
        text = _join(pending)
        if section == "background" and label:
            member.background.append((label, text))
        elif section and section not in ("statistics", "background") and (text or subtitle):
            member.texts.setdefault(section, []).append((subtitle, text))
        pending, subtitle, label = [], "", ""

    for raw in lines:
        line = raw.strip().lstrip("~—-_ ")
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
                if heading[2]:
                    pending = [heading[2]]
            section = HEADINGS[heading[1]]
            continue
        if inline := _INLINE.match(line):
            close()
            section = inline[1].lower()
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
            if found := _LABEL.match(line):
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
        if len(words) <= 5 and _STATISTIC.search(whole):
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


def column_images(page: Image.Image) -> list[Image.Image]:
    gray = ImageOps.grayscale(page)
    width, height = gray.size
    return [gray.crop((int(width * left), int(height * TOP), int(width * right), int(height * BOTTOM)))
            for left, right in COLUMNS]


def read(path: str, pages: Sequence[int], reader: Callable[[Image.Image], str] | None = None,
         limit: int = 12) -> Record:
    """Lee las páginas de una ficha. `reader` da la salida TSV de tesseract para una columna."""
    reader = reader or (lambda image: handbook._tesseract(image, "--psm", "4", "tsv"))
    columns = [column for page in list(pages)[:limit] for column in column_images(rpg.render(Path(path), page, dpi=DPI))]
    with ThreadPoolExecutor(handbook.OCR_THREADS) as pool:
        read_columns = list(pool.map(reader, columns))
    return parse([line for tsv in read_columns for line in lines_from(tsv)])
