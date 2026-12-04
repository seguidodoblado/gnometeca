"""El Official Handbook of the Marvel Universe que tengas tú, como fuente de fichas de personajes (sin interfaz).

La aplicación no trae nada del libro: eliges tus archivos (CBZ/CBR) y en tu equipo se crea un índice «nombre → páginas»
leyendo con `tesseract` la franja negra con el nombre que encabeza cada página de datos. La página anterior, sin esa
franja, es la lámina del personaje. Las páginas se enseñan tal cual, desde tu archivo."""
import difflib
import io
import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, fields
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from . import readcache
from .covers import list_pages, read_page
from .gcd import fold
from .i18n import _

OCR_THREADS = 6
READER = 2   # súbelo si cambia cómo se lee una ficha: las guardadas se vuelven a leer
TIMEOUT = 60
_ROMAN = re.compile(r"(?<=\s)[Il1|!U]{2,3}$")            # «BLACK KNIGHT Il»: el OCR confunde el número romano
_TRAILING = re.compile(r"(\s+([\[\]._—~=:-]+|oO))+$")   # restos del borde de la franja
_LEADING = re.compile(r"^([|!\[\]._—~=:-]+\s+)+")
_AFTER_ROMAN = re.compile(r"(?<=\s)([Il1|!U]{2,3})(\s+[|!]+)+$")   # tras un número, otro trazo es el borde
_ONE = re.compile(r"(?<=\s)[1|!l]$")                      # un «I» suelto, que distingue a «Black Knight I»
_ALLOWED = re.compile(r"[A-Za-z0-9 ,.'’()&:!/-]+")
_SUFFIX = re.compile(r"\s+(?:I{1,3}|IV|V)$")


# un número romano hasta el XXXIX, como los de «THOR II»: se queda en mayúsculas
_SHOWN_ROMAN = re.compile(r"\b(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})\b", re.IGNORECASE)


def display_name(name: str) -> str:
    """El nombre del índice, que está en mayúsculas, como se escribe: «CAPTAIN MARVEL II» → «Captain Marvel II»."""
    titled = re.sub(r"(?<=\w)'S\b", "'s", name.title())   # «Devil's», no «Devil'S»
    return _SHOWN_ROMAN.sub(lambda found: found.group().upper(), titled)


class HandbookError(Exception):
    """No se pudo leer el libro."""


@dataclass
class Entry:
    name: str                    # como lo escribe el libro: «BLACK KNIGHT II»
    pages: list[int]             # sus páginas de datos (posición en el archivo, desde 0)
    figure: int | None = None    # la lámina, si la tiene
    record: dict | None = None   # solo juego de rol: la ficha corregida a mano (ver rpgfixes)
    reviewed: bool = False
    images: dict | None = None   # y tus imágenes: «personaje:forma» -> archivo (ver rpgimages)
    book_name: str = ""          # si le has cambiado el nombre, el que le da el libro
    elements: dict | None = None   # juego de rol: lo que añades a cada personaje (ver boosts): «puesto» -> lista
    belongs: dict | None = None     # y de qué formas es cada bloque del libro, cuáles son equipamiento y los
    gear: dict | None = None        # datos personales que cambian en cada forma (ver rpgfixes.MARKS)
    form_data: dict | None = None


@dataclass
class Volume:
    path: str
    size: int
    mtime: float
    entries: list[Entry] = field(default_factory=list)

    @property
    def current(self) -> bool:
        """Si el archivo sigue siendo el que se leyó."""
        try:
            status = Path(self.path).stat()
        except OSError:
            return False
        return (status.st_size, status.st_mtime) == (self.size, self.mtime)


# ---- Lectura de las páginas ---------------------------------------------------------------
def header_band(data: bytes) -> Image.Image | None:
    """La franja negra con el nombre, en negro sobre blanco y lista para leer; None si la página no la tiene (una
    lámina, una portada, un índice)."""
    try:
        image = Image.open(io.BytesIO(data))
        image.draft("L", (image.width // 2, image.height // 2))   # a la mitad se lee igual y cuesta mucho menos
        image = image.convert("L")
    except (OSError, ValueError):
        return None
    width, height = image.size
    if width < height:   # las páginas de datos son apaisadas
        return None
    top = image.crop((0, 0, width, int(height * 0.14)))
    # la mitad derecha de la franja no lleva letras: ahí se ve dónde empieza y acaba
    right = top.crop((width // 2, 0, width, top.height)).resize((1, top.height), Image.Resampling.BOX)
    start, best = None, (0, 0)
    for y in range(top.height + 1):
        dark = y < top.height and right.getpixel((0, y)) < 70
        if dark and start is None:
            start = y
        elif not dark and start is not None:
            if y - start > best[1] - best[0]:
                best = (start, y)
            start = None
    first, last = best
    if not height * 0.018 < last - first < height * 0.07:
        return None
    band = ImageOps.invert(top.crop((0, first + 2, width // 2, last - 2))).point(lambda p: 255 if p > 150 else 0)
    return ImageOps.expand(band, 20, 255)


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _tesseract(image: Image.Image, *options: str) -> str:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    try:
        done = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", *options], input=buffer.getvalue(),
                              capture_output=True, timeout=TIMEOUT, check=True,
                              env={**os.environ, "OMP_THREAD_LIMIT": "1"})   # ya se leen varias a la vez
    except (OSError, subprocess.SubprocessError) as error:
        raise HandbookError(_("No se pudo usar tesseract: {error}").format(error=error)) from error
    return done.stdout.decode("utf-8", "replace")


def ocr(image: Image.Image) -> str:
    return _tesseract(image, "--psm", "7")


def clean_header(text: str) -> str:
    """El nombre leído, sin restos; vacío si aquello no es un nombre."""
    name = _LEADING.sub("", _TRAILING.sub("", " ".join(text.split())))
    name = _AFTER_ROMAN.sub(r"\1", name)
    name = _ONE.sub("I", _ROMAN.sub(lambda found: "I" * len(found.group()), name))
    letters = [c for c in name if c.isalpha()]
    if (not _ALLOWED.fullmatch(name) or len(letters) < 3 or sum(c.isupper() for c in letters) < 0.75 * len(letters)
            or max(len(word) for word in name.split()) < 3):
        return ""
    return name.upper()


def starts_record(data: bytes, reader: Callable[[Image.Image], str]) -> bool:
    """Si una página de datos empieza una ficha: arriba a la izquierda, su primer apartado («Biographical data»). Las que
    siguen a otra, y los repartos de grupos y secundarios, no lo llevan."""
    try:
        image = Image.open(io.BytesIO(data)).convert("L")
    except (OSError, ValueError):
        return False
    width, height = image.size
    corner = image.crop((0, int(height * 0.06), int(width * 0.27), int(height * 0.26)))
    # el rótulo va en negro sobre un gris de puntos: a la mitad y desenfocado, el gris queda liso y se puede aclarar
    corner = corner.resize((corner.width // 2, corner.height // 2), Image.Resampling.LANCZOS)
    smooth = corner.filter(ImageFilter.GaussianBlur(0.8))
    return any("BIOGRAPHICAL" in reader(smooth.point(lambda p, light=light: 255 if p > light else 0)).upper()
               for light in (110, 90, 135))


def entries_from(headers: Sequence[str], starts: Callable[[int], bool] = lambda _page: False) -> list[Entry]:
    """De la cabecera de cada página (vacía si no tiene) a las fichas: las páginas seguidas con el mismo nombre son una
    sola, y la anterior sin cabecera es su lámina. Si tras otra lámina `starts(página)` dice que vuelve a empezar, es
    otra versión del personaje (otro traje), con su lámina y su ficha."""
    found: list[Entry] = []
    for page, name in enumerate(headers):
        if not name:
            continue
        gap = page - found[-1].pages[-1] if found else 0
        if found and found[-1].name == name and gap <= 2 and not (gap == 2 and starts(page)):
            found[-1].pages.append(page)
        else:
            found.append(Entry(name, [page], page - 1 if page and not headers[page - 1] else None))
    return found


def read_volume(path: Path, progress: Callable[[int, int], None] | None = None,
                reader: Callable[[Image.Image], str] | None = None,
                block_reader: Callable[[Image.Image], str] | None = None) -> Volume:
    names = list_pages(path)
    if not names:
        raise HandbookError(_("No se pudieron leer las páginas de «{name}».").format(name=path.name))
    reader, block_reader = reader or ocr, block_reader or (lambda image: _tesseract(image, "--psm", "6"))

    def header(name: str) -> str:
        data = read_page(path, name)
        band = header_band(data) if data else None
        return clean_header(reader(band)) if band is not None else ""

    headers = []
    with ThreadPoolExecutor(OCR_THREADS) as pool:
        for done, found in enumerate(pool.map(header, names), 1):
            headers.append(found)
            if progress is not None:
                progress(done, len(names))
    def starts(page: int) -> bool:
        data = read_page(path, names[page])
        return bool(data) and starts_record(data, block_reader)
    entries = entries_from(headers, starts)
    if not entries:
        raise HandbookError(_("En «{name}» no se ha reconocido ninguna ficha: ¿es el Official Handbook?").format(
            name=path.name))
    status = path.stat()
    return Volume(str(path), status.st_size, status.st_mtime, entries)


def page_image(path: str, page: int, upright: bool = False) -> Image.Image | None:
    """Una página de tu archivo. `upright`: las láminas de algunos volúmenes vienen tumbadas, con la cabeza a la
    izquierda, y se giran."""
    names = list_pages(Path(path))
    data = read_page(Path(path), names[page]) if 0 <= page < len(names) else None
    if data is None:
        return None
    try:
        image = Image.open(io.BytesIO(data)).convert("RGB")
    except (OSError, ValueError):
        return None
    return image.transpose(Image.Transpose.ROTATE_270) if upright and image.height > image.width else image


# ---- La ficha: el texto de las páginas de datos -------------------------------------------
# apartados del libro, y la etiqueta con la que empieza cada uno
SECTIONS = (("Biographical data", ("Real name",)), ("Physical description", ("Height",)),
            ("Powers and abilities", ("Intelligence",)),
            ("Paraphernalia", ("Costume specifications", "Personal weaponry")), ("Bibliography", ("First appearance",)))
# toda etiqueta: mayúscula inicial y el resto en minúsculas («Base of operations at time of death:»)
_LABEL = re.compile(r"[A-Z][a-z]+(?: [a-z()]+){0,7} ?:")
MIN_WORD, MIN_LINE = 40, 65   # confianza de tesseract: por debajo suele ser el dibujo, no texto
GOOD_LINE = 80                # en una línea así de segura, una palabra dudosa es texto («“Nega-bands”»): se queda


@dataclass
class Section:
    title: str
    fields: list[tuple[str, str]] = field(default_factory=list)


def _blank_runs(body: Image.Image, least: float) -> list[tuple[int, int]]:
    """Los tramos sin tinta, de lado a lado, lo bastante anchos para separar columnas."""
    width = body.width
    ink = body.point(lambda p: 255 if p < 128 else 0).resize((width, 1), Image.Resampling.BOX)
    runs, start = [], None
    for x in range(width + 1):
        blank = x < width and ink.getpixel((x, 0)) <= 1
        if blank and start is None:
            start = x
        elif not blank and start is not None:
            if x - start > least:
                runs.append((start, x))
            start = None
    return runs


# trozos de la altura (de, a) donde buscar el corte que una ilustración tapa en el resto: primero los más altos
_BANDS = ((0.5, 1.0), (0.0, 0.5), (0.66, 1.0), (0.0, 0.34), (0.33, 0.67))


def _split_wide(body: Image.Image, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Una ilustración que cruza dos columnas tapa el hueco entre ellas y se leerían como una sola, mezclando sus
    renglones. La columna mucho más ancha que las demás se parte donde deba caer el corte, si ahí hay hueco en algún
    trozo de la altura."""
    widths = sorted(b - a for a, b in spans)
    if len(widths) < 2:
        return spans
    usual = widths[(len(widths) - 1) // 2]
    least = body.width * 0.008
    found = []
    for left, right in spans:
        parts = round((right - left) / usual)
        for part in range(1, parts):
            wanted = left + (right - left) / (parts - part + 1)
            for top, bottom in _BANDS:
                band = body.crop((0, int(body.height * top), body.width, int(body.height * bottom)))
                near = [run for run in _blank_runs(band, least) if abs((run[0] + run[1]) / 2 - wanted) < usual * 0.15]
                if near:
                    run = min(near, key=lambda r: abs((r[0] + r[1]) / 2 - wanted))
                    found.append((left, run[0]))
                    left = run[1]
                    break
        found.append((left, right))
    return found


def text_columns(image: Image.Image) -> list[Image.Image]:
    """Las columnas de una página de datos, de izquierda a derecha: lo que hay entre las dos franjas negras, partido por
    los huecos verticales en blanco."""
    gray = image.convert("L")
    width, height = gray.size
    rows = gray.resize((1, height), Image.Resampling.BOX)
    bars, start = [], None
    for y in range(height + 1):
        dark = y < height and rows.getpixel((0, y)) < 90
        if dark and start is None:
            start = y
        elif not dark and start is not None:
            if y - start > height * 0.015:
                bars.append((start, y))
            start = None
    if not bars:
        return []
    body = gray.crop((0, bars[0][1] + 6, width, bars[-1][0] - 6 if len(bars) > 1 else height))
    spans = [(left[1], right[0]) for left, right in pairwise(_blank_runs(body, width * 0.008))]
    spans = _split_wide(body, [(a, b) for a, b in spans if b - a > width * 0.1])
    return [ImageOps.expand(body.crop((a - 8, 0, b + 8, body.height)), 20, 255) for a, b in spans]


def ocr_lines(image: Image.Image) -> str:
    """La salida detallada de tesseract (TSV) de una columna."""
    return _tesseract(image, "--psm", "6", "tsv")


def lines_from(tsv: str) -> list[str]:
    """Las líneas de texto, sin las palabras ni las líneas de las que tesseract no se fía (el dibujo de la página)."""
    lines: dict[tuple, list] = {}
    for row in tsv.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) >= 12 and cells[0] == "5" and cells[11].strip():
            lines.setdefault(tuple(cells[1:5]), []).append((float(cells[10]), cells[11]))
    found = []
    for words in lines.values():
        average = sum(confidence for confidence, _word in words) / len(words)
        floor = 0 if average >= GOOD_LINE else MIN_WORD
        if average >= MIN_LINE and (text := " ".join(word for confidence, word in words if confidence >= floor)):
            found.append(text)
    return found


def _join(lines: Sequence[str]) -> tuple[str, set[int]]:
    """El texto seguido, deshaciendo los cortes de palabra, y dónde empezaba cada línea. En minúsculas («train-» +
    «ing») el guion se quita salvo que el texto escriba así la palabra en otro sitio («nega-bands»); en mayúsculas
    («SUPER-» + «HEROES») se queda salvo que la palabra salga entera en otro sitio («CAP-» + «TAIN»)."""
    whole = " ".join(lines).lower()

    def written(word: str) -> bool:
        return re.search(rf"(?<![\w-]){re.escape(word.lower())}(?![\w-])", whole) is not None

    text, starts = "", set()
    for line in lines:
        left = re.search(r"([A-Za-z]+)-$", text)
        right = re.match(r"[A-Za-z]+", line)
        if text.endswith("-") and left and right:
            joined, hyphenated = left[1] + right[0], f"{left[1]}-{right[0]}"
            if written(joined) if joined.isupper() else not written(hyphenated):
                text = text[:-1]
            starts.add(len(text))
        else:
            text += " " if text else ""
            starts.add(len(text))
        text += line
    return text, starts


def parse_record(lines: Sequence[str]) -> list[Section]:
    """De las líneas leídas (columna tras columna, página tras página) a los apartados con sus datos. Vacío si no se
    reconoce una ficha."""
    headings = {key(title) for title, _first in SECTIONS}
    text, starts = _join([line for line in lines if key(line) not in headings])
    labels = [found for found in _LABEL.finditer(text) if found.start() in starts]
    sections: list[Section] = []
    for position, found in enumerate(labels):
        label = found.group().rstrip(": ")
        end = labels[position + 1].start() if position + 1 < len(labels) else len(text)
        title = next((title for title, first in SECTIONS if label in first), "")
        if title and all(section.title != title for section in sections):
            sections.append(Section(title))
        if sections:
            sections[-1].fields.append((label, text[found.end():end].strip()))
    return sections if sum(len(section.fields) for section in sections) >= 5 else []


def read_record(path: str, pages: Sequence[int], reader: Callable[[Image.Image], str] | None = None) -> list[Section]:
    columns = []
    for page in pages:
        if (image := page_image(path, page)) is None:   # a medias no: quedaría guardada así
            raise HandbookError(_("No se pudieron leer las páginas de «{name}».").format(name=Path(path).name))
        columns += text_columns(image)
    with ThreadPoolExecutor(OCR_THREADS) as pool:
        read = list(pool.map(reader or ocr_lines, columns))
    return parse_record([line for tsv in read for line in lines_from(tsv)])


def saved_record(store: Path, path: str, pages: Sequence[int]) -> list[Section]:
    """La ficha, leída solo si no lo estaba ya."""
    return readcache.cached(
        store, "handbook", READER, path, pages, lambda: read_record(path, pages),
        lambda found: [asdict(section) for section in found],
        lambda data: [Section(item["title"], [(label, value) for label, value in item["fields"]]) for item in data])


# ---- Nombres ---------------------------------------------------------------------------------
def key(name: str) -> str:
    """Para comparar: sin mayúsculas, tildes ni signos; «DRAKE, FRANK» es «Frank Drake» y el «The» inicial no cuenta."""
    name = re.sub(r"\([^()]*\)", " ", name)
    if name.count(",") == 1:
        last, first = name.split(",")
        name = f"{first} {last}"
    plain = re.sub(r"[^a-z0-9]+", " ", fold(name)).split()
    if plain[:1] == ["the"]:
        plain = plain[1:]
    return "".join(plain)


def query_names(*titles: str) -> list[str]:
    """Los nombres por los que buscar a partir de títulos como «Aaron Stack / Hombre Máquina» o «Ant-Man (Henry Pym)»:
    cada parte y lo que va entre paréntesis, sin repetir y en ese orden."""
    found: dict[str, str] = {}
    for title in titles:
        for part in title.split(" / "):
            for text in (re.sub(r"\([^()]*\)", " ", part), *re.findall(r"\(([^()]*)\)", part)):
                if len(key(text)) > 2:
                    found.setdefault(key(text), " ".join(text.split()))
    return list(found.values())


class Handbook:
    """El índice, guardado en tu equipo: los volúmenes leídos y las elecciones que hayas hecho a mano."""

    def __init__(self, path: Path):
        self.path = path
        self.volumes: list[Volume] = []
        self.chosen: dict[str, list[str]] = {}   # nombre buscado -> fichas que elegiste para él
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            known = {each.name for each in fields(Entry)}   # un campo que no se conozca no puede dejarte sin libros
            self.volumes = [Volume(v["path"], v["size"], v["mtime"],
                                   [Entry(**{name: value for name, value in e.items() if name in known})
                                    for e in v["entries"]])
                            for v in data["volumes"]]
            self.chosen = {str(k): [str(n) for n in v] for k, v in data.get("chosen", {}).items()}
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps(self.data(), ensure_ascii=False), encoding="utf-8")
        draft.replace(self.path)

    def data(self) -> dict:
        """Lo que se guarda: cada ficha, sin los campos que no usa."""
        volumes = [asdict(volume) for volume in self.volumes]
        for volume in volumes:
            for entry in volume["entries"]:
                if entry["record"] is None:
                    del entry["record"], entry["reviewed"]
                for optional in ("images", "book_name", "elements", "belongs", "gear", "form_data"):
                    if not entry[optional]:
                        del entry[optional]
        return {"volumes": volumes, "chosen": self.chosen}

    def add(self, volume: Volume) -> None:
        self.volumes = sorted([v for v in self.volumes if v.path != volume.path] + [volume], key=self.order)

    @staticmethod
    def order(volume: Volume):
        """En el Handbook, por su primera ficha: los volúmenes van de la A a la Z."""
        return volume.entries[0].name

    def entries(self) -> list[tuple[Volume, Entry]]:
        return [(volume, entry) for volume in self.volumes for entry in volume.entries]

    def named(self, names: Sequence[str]) -> list[tuple[Volume, Entry]]:
        wanted = set(names)
        return [(volume, entry) for volume, entry in self.entries() if entry.name in wanted]

    @staticmethod
    def name_key(volume: Volume, entry: Entry) -> str:
        """La clave con la que se guarda el nombre en español de esa ficha."""
        return f"{entry.name}:{','.join(map(str, entry.pages))}"

    @staticmethod
    def name_owner(key: str) -> str:
        """De una clave guardada, la parte que dice de qué ficha es."""
        return key

    def spanish_names(self) -> Callable[[Volume, Entry], list[str]]:
        """Los nombres en español que has puesto, ficha a ficha. Están junto a las traducciones (`…-es.json`) y se leen
        al pedirlos, así que lo recién escrito ya cuenta."""
        try:
            data = json.loads(self.path.with_name(f"{self.path.stem}-es.json").read_text(encoding="utf-8"))
            names = list(data.get("names", {}).items())
        except (OSError, ValueError, AttributeError):
            names = []
        found: dict[str, dict[str, None]] = {}
        for key_, name in names:
            if isinstance(name, str) and name and not re.search(r"#\d+$", key_):   # esas son de formas
                found.setdefault(self.name_owner(key_), {})[name] = None
        return lambda volume, entry: list(found.get(self.name_key(volume, entry), ()))

    def find(self, queries: Sequence[str]) -> list[tuple[Volume, Entry]]:
        """Las fichas de un personaje: lo que elegiste para ese nombre; si no, las que se llaman así, con o sin número
        romano detrás («Black Knight I», «II»…). Nunca por parecido. Si lo marcaste sin ficha, ninguna."""
        for query in queries:
            if (names := self.chosen.get(key(query))) == []:
                return []
            if names and (found := self.named(names)):
                return found
        spanish = self.spanish_names()
        for query in queries:
            wanted = key(query)
            found = [(volume, entry) for volume, entry in self.entries()
                     if wanted in (key(entry.name), key(_SUFFIX.sub("", re.sub(r"\s*\([^()]*\)", "", entry.name))),
                                   *map(key, spanish(volume, entry)))]
            if found:
                return found
        return []

    def suggest(self, text: str, limit: int = 12) -> list[str]:
        """Nombres del libro que contienen `text` o se le parecen, para elegir a mano."""
        wanted = key(text)
        if not wanted:
            return []
        spanish = self.spanish_names()
        keys = [(entry.name, key(name)) for volume, entry in self.entries()
                for name in (entry.name, *spanish(volume, entry))]   # en inglés y en español
        containing = [name for name, found in keys if wanted in found]
        close = difflib.get_close_matches(wanted, [found for _name, found in keys], n=limit, cutoff=0.7)
        similar = [name for match in close for name, found in keys if found == match]
        return list(dict.fromkeys([*containing, *similar]))[:limit]

    def without(self, queries: Sequence[str]) -> bool:
        """Si dijiste que ese personaje no tiene ficha: el primer nombre con una elección tuya es el que manda."""
        for query in queries:
            if (names := self.chosen.get(key(query))) is not None and (not names or self.named(names)):
                return not names
        return False

    def choose_none(self, query: str) -> None:
        self.chosen[key(query)] = []
        self.save()

    def forget(self, queries: Sequence[str]) -> None:
        """Quita las marcas de «sin ficha» de esos nombres."""
        for query in queries:
            if self.chosen.get(key(query)) == []:
                del self.chosen[key(query)]
        self.save()

    def choose(self, query: str, name: str) -> None:
        self.chosen[key(query)] = [name]
        self.save()
