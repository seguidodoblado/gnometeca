"""Tus Gamer's Handbook of the Marvel Universe (el juego de rol de TSR) como fuente de fichas de personajes (sin
interfaz).

La aplicación no trae nada de los libros: eliges tus PDF y en tu equipo se crea un índice «nombre → páginas» a partir de
la hoja «Contents» de cada uno (ver `rpgindex`), leída con `tesseract`. La franja con el nombre que encabeza las páginas
solo se consulta donde el índice deja dudas. Las páginas se enseñan tal cual, desde tu archivo, dibujadas con
`pdftoppm`. El índice es el mismo que el del Official Handbook (`handbook.Handbook`), en otro archivo."""
import difflib
import io
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

from . import handbook, rpgindex
from .handbook import Entry, HandbookError, Volume, key
from .i18n import _

DPI = 150                              # la resolución de los escaneos
LARGE_DPI = 220                        # en la ventana grande
DARK = 70                              # un fondo más oscuro que esto lleva las letras en blanco
LIGHT = 150                            # y uno más claro, en negro; entre medias, según lo que haya escrito
LEAK = 0.18                            # con más «tinta» que esto, lo que se cuela es el fondo
BLANK = 0.005                          # con menos tinta que esto la franja está vacía (grano del escaneo)
BAND_DPI = 300                         # la franja, al doble: es como mejor se leen sus letras anchas
BAND = (0.06, 0.018, 0.97, 0.062)      # dónde cae la franja del nombre (en fracciones de la página)
CONTENTS_PAGES = (1, 2)                # las hojas del índice (la segunda y la tercera del PDF)
MIN_ENTRIES = 10                       # con menos, eso no es el índice de uno de estos libros
THRESHOLDS = (100, 130)                # si con el primero no sale un nombre, se prueba el segundo
TIMEOUT = 120
# la franja de las notas finales de una ficha (la «A» puede quedar cortada por el borde)
_NOTES = re.compile(r"^.{0,3}DDITIONAL\s+NOTES\s+(?:FOR|ON)\s+", re.IGNORECASE)
_WORD = re.compile(r"[A-Z]{2,}|^[IVX]$|^&$")
_SUFFIX = re.compile(r"\s+[IVX]+$")


def available() -> list[str]:
    """Los programas que faltan para leer los libros."""
    return [tool for tool in ("pdftoppm", "pdfinfo", "tesseract") if shutil.which(tool) is None]


def _run(command: list[str]) -> bytes:
    try:
        return subprocess.run(command, capture_output=True, timeout=TIMEOUT, check=True).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise HandbookError(_("No se pudo leer el PDF con {tool}: {error}").format(tool=command[0],
                                                                                   error=error)) from error


def page_info(path: Path) -> tuple[int, float, float]:
    """(número de páginas, ancho y alto de la primera, en puntos)."""
    text = _run(["pdfinfo", str(path)]).decode("utf-8", "replace")
    pages = re.search(r"^Pages:\s+(\d+)", text, re.MULTILINE)
    size = re.search(r"^Page size:\s+([\d.]+) x ([\d.]+)", text, re.MULTILINE)
    if not pages or not size:
        raise HandbookError(_("No se pudieron leer las páginas de «{name}».").format(name=path.name))
    return int(pages[1]), float(size[1]), float(size[2])


def render(path: Path, page: int, dpi: int = DPI, crop: tuple[int, int, int, int] | None = None) -> Image.Image:
    """Una página (desde 0), o un recorte (x, y, ancho, alto en puntos de imagen) de ella."""
    command = ["pdftoppm", "-r", str(dpi), "-f", str(page + 1), "-l", str(page + 1), "-singlefile", "-png"]
    if crop is not None:
        command += ["-x", str(crop[0]), "-y", str(crop[1]), "-W", str(crop[2]), "-H", str(crop[3])]
    data = _run([*command, str(path)])
    try:
        return Image.open(io.BytesIO(data)).convert("RGB")
    except (OSError, ValueError) as error:
        raise HandbookError(_("No se pudieron leer las páginas de «{name}».").format(name=path.name)) from error


def page_image(path: str, page: int, _upright: bool = False) -> Image.Image | None:
    try:
        return render(Path(path), page)
    except HandbookError:
        return None


def large_page(path: str, page: int, _upright: bool = False) -> Image.Image | None:
    """Para la ventana grande, con más detalle: se puede ampliar."""
    try:
        return render(Path(path), page, dpi=LARGE_DPI)
    except HandbookError:
        return None


def has_band(strip: Image.Image) -> bool:
    """Si el recorte es una franja: casi todo él tiene color, gris o tinta, y no el blanco del papel."""
    darkest = ImageChops.darker(ImageChops.darker(*strip.split()[:2]), strip.split()[2])
    histogram = darkest.histogram()
    return sum(histogram[:205]) > 0.6 * strip.width * strip.height


def _span(values: Sequence[int], limit: int) -> tuple[int, int]:
    """El tramo seguido más largo en el que `values` llega a `limit`, como (primero, último + 1)."""
    best, start = (0, 0), None
    for at, value in enumerate([*values, -1]):
        if value >= limit and start is None:
            start = at
        elif value < limit and start is not None:
            if at - start > best[1] - best[0]:
                best = (start, at)
            start = None
    return best


def inside_band(strip: Image.Image) -> Image.Image:
    """El interior de la franja, sin el papel de alrededor ni la raya negra que la bordea en algunos libros. Dónde
    empieza y acaba se ve en su mitad izquierda, que no lleva letras."""
    darkest = ImageChops.darker(ImageChops.darker(*strip.split()[:2]), strip.split()[2])
    colored = darkest.point(lambda value: 255 if value < 205 else 0)
    rows = colored.crop((0, 0, strip.width // 2, strip.height)).resize((1, strip.height), Image.Resampling.BOX)
    top, bottom = _span([rows.getpixel((0, y)) for y in range(strip.height)], 180)
    margin = max(2, (bottom - top) // 12)
    if bottom - top <= 4 * margin:
        return strip
    return strip.crop((0, top + margin, strip.width, bottom - margin))


def band_letters(strip: Image.Image, threshold: int) -> Image.Image:
    """Solo las letras de la franja, en negro sobre blanco y recortadas a lo escrito. Sobre un color claro son negras
    (de cada punto se mira su canal más claro) y sobre uno oscuro, blancas (su canal más oscuro): así el fondo, sea del
    color que sea, desaparece."""
    inner = inside_band(strip)
    red, green, blue = inner.split()[:3]
    left = inner.crop((0, 0, inner.width // 2, inner.height)).convert("L").histogram()
    background = next(level for level in range(256) if sum(left[:level + 1]) * 2 >= sum(left))
    darkest = ImageChops.darker(ImageChops.darker(red, green), blue)
    lightest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    # en un gris oscuro, la tinta ha de ser bastante más oscura que el fondo: si no, todo él pasaría por letras
    black = lightest.point(lambda value: 0 if value < threshold else 255)
    if black.histogram()[0] > LEAK * black.width * black.height:
        black = lightest.point(lambda value: 0 if value < background * 13 // 20 else 255)
    white = darkest.point(lambda value: 0 if value > 255 - threshold else 255)
    # lo blanco que toca a la vez el borde de arriba y el de abajo es el papel de alrededor, no letras (con uno solo no
    # basta: en una franja algo torcida las letras lo rozan)
    edge = max(2, inner.height // 20)
    rows = [darkest.crop((0, top, inner.width, top + edge)).resize((inner.width, 1), Image.Resampling.BOX)
            for top in (0, inner.height - edge)]
    for x in range(inner.width):
        if all(row.getpixel((x, 0)) >= 190 for row in rows):
            white.paste(255, (x, 0, x + 1, inner.height))
    inked = white.histogram()[0] > black.histogram()[0]
    plain = white if background < DARK or (background < LIGHT and inked) else black
    # la raya que cierra la franja por un lado cruza todo su alto: no es una «I»
    columns = plain.resize((plain.width, 1), Image.Resampling.BOX)
    for x in range(plain.width):
        if columns.getpixel((x, 0)) < 20:
            plain.paste(255, (x, 0, x + 1, plain.height))
    if plain.histogram()[0] < BLANK * plain.width * plain.height:
        plain = Image.new("L", plain.size, 255)
    if written := ImageOps.invert(plain).getbbox():
        plain = plain.crop(written)
    return ImageOps.expand(plain, 30, 255)


def read_title(strip: Image.Image, reader: Callable[[Image.Image], str]) -> str:
    """El nombre de una franja; vacío si no lleva letras o no se entiende. Que tesseract falle con una no para el libro
    (con algunas casi en blanco se cierra de golpe)."""
    for threshold in THRESHOLDS:
        letters = band_letters(strip, threshold)
        if letters.histogram()[0] < 400:   # nada escrito, o una mota del escaneo: no hay qué leer
            continue
        try:
            if name := clean_title(reader(letters)):
                return name
        except HandbookError:
            continue
    return ""


def clean_title(text: str) -> str:
    """El nombre leído en la franja, sin los trazos sueltos de alrededor; vacío si aquello no es un nombre."""
    text = _NOTES.sub("", " ".join(text.replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")
                                   .replace("“", '"').replace("”", '"').split()))
    text = re.sub(r"(?<=\s)(?:[Il1|!]{1,3})(?=\s|$)", lambda found: "I" * len(found.group()), text)   # «TORCH Il»
    words = text.split()
    solid = [at for at, word in enumerate(words) if re.search(r"[A-Z]{3,}", word)]
    if not solid:
        return ""
    first, last = solid[0], solid[-1]
    # hacia la izquierda, unas «I» sueltas son rayas del escaneo, no un número romano
    while first and not re.fullmatch(r"I+", words[first - 1]) and (_WORD.search(words[first - 1].strip("()\"',.")) or words[first - 1].startswith(("(", '"'))):
        first -= 1
    tail, open_parenthesis = last + 1, " ".join(words[first:last + 1]).count("(") > " ".join(words[first:last + 1]).count(")")
    while tail < len(words) and (open_parenthesis or _WORD.search(words[tail].strip("()\"',.")) or
                                 words[tail].startswith("(")):
        open_parenthesis = (open_parenthesis or "(" in words[tail]) and ")" not in words[tail]
        tail += 1
    name = " ".join(words[first:tail]).strip(" -—_.,|:;~=")
    plain = re.sub(r"\([^()]*\)", "", name)
    letters = [letter for letter in plain if letter.isalpha()]
    if (len(letters) < 3 or sum(letter.isupper() for letter in letters) < 0.8 * len(letters)
            or re.search(r"[^A-Za-z0-9 ,.'’\"&()!/-]", plain)):
        return ""
    return name.upper()


def _same(previous: str, name: str) -> bool:
    """Si dos franjas seguidas dicen lo mismo, aunque una se haya leído con alguna errata. «Hobgoblin I» y «II» no."""
    if key(previous) == key(name):
        return True
    numbers = [(found.group().strip() if (found := _SUFFIX.search(text)) else "") for text in (previous, name)]
    return numbers[0] == numbers[1] and difflib.SequenceMatcher(None, previous, name).ratio() >= 0.8


def gaps(starts: Sequence[int], pages: int) -> list[int]:
    """Las páginas donde podría empezar una ficha que el índice no ha dado: las impares que quedan dentro de un salto de
    más de dos páginas (y antes de la primera o después de la última)."""
    edges = [1, *sorted(starts), pages - 1]
    return [page for first, after in pairwise(edges) for page in range(first + 2, after, 2)]


def _part_of(previous: str, name: str) -> bool:
    """Si una franja que el índice no lista es una parte de la ficha anterior: «Zodiac, Android» tras «Zodiac», o
    «Wrecker» tras «Wrecker and Wrecking Crew»."""
    head, _comma, rest = name.partition(",")
    previous_head = previous.partition(",")[0]
    return bool(rest and key(head) == key(previous_head)) or previous.startswith(f"{name} AND ")


def entries_from(names: dict[int, str], pages: int) -> list[Entry]:
    """De «página de comienzo → nombre» a las fichas: cada una llega hasta donde empieza la siguiente. La última son dos
    páginas, que es lo que ocupa una ficha corriente."""
    starts = sorted(names)
    ends = [*starts[1:], min(pages, starts[-1] + 2)] if starts else []
    return [Entry(names[start].upper(), list(range(start, end)))
            for start, end in zip(starts, ends, strict=True)]


# Erratas conocidas del índice impreso: ((página, lo que dice), (página, lo que dice)) con los dos nombres cambiados.
# Solo se corrige si el índice se lee exactamente así. En el volumen 3, Moondragon va antes que Moon Knight.
ERRATA = (((79, "Moon Knight"), (81, "Moondragon")),)


def without_errata(names: dict[int, str]) -> dict[int, str]:
    """`names` (página -> nombre) con las erratas conocidas deshechas."""
    fixed = dict(names)
    for (first, one), (second, other) in ERRATA:
        if key(fixed.get(first, "")) == key(one) and key(fixed.get(second, "")) == key(other):
            fixed[first], fixed[second] = fixed[second], fixed[first]
    return fixed


def read_volume(path: Path, progress: Callable[[int, int], None] | None = None,
                reader: Callable[[Image.Image], str] | None = None,
                titles: Callable[[Image.Image], str] | None = None) -> Volume:
    """El índice de un libro: sus hojas «Contents» dan los nombres y las páginas (la impresa coincide con la posición en
    el PDF, contando desde 0). La franja del nombre solo se mira donde hay dudas: en los saltos del índice y en los
    nombres que no se han leído bien. `reader` lee las líneas del índice y `titles`, las franjas."""
    count, width, height = page_info(path)
    reader = reader or handbook.ocr
    titles = titles or handbook.ocr
    full = width * BAND_DPI / 72, height * BAND_DPI / 72
    crop = (int(full[0] * BAND[0]), int(full[1] * BAND[1]),
            int(full[0] * (BAND[2] - BAND[0])), int(full[1] * (BAND[3] - BAND[1])))

    def title(page: int) -> str:
        strip = render(path, page, dpi=BAND_DPI, crop=crop)
        return read_title(strip, titles) if has_band(strip) else ""

    def report(done: int, total: int):
        if progress is not None:
            progress(done, total)

    sheets = []
    for number, page in enumerate(CONTENTS_PAGES):
        if page < count:
            sheets.append(rpgindex.read_sheet(render(path, page, dpi=BAND_DPI), reader, handbook.OCR_THREADS))
        report(number + 1, len(CONTENTS_PAGES) + 1)
    found = rpgindex.contents(sheets, count)
    if len(found.names) < MIN_ENTRIES:
        raise HandbookError(_("En «{name}» no se ha reconocido el índice: ¿es un Gamer's Handbook de TSR?").format(
            name=path.name))
    names = {page: rpgindex.spaced(name) for page, name in found.names.items()}
    check = sorted({*gaps(list(names), count), *found.doubtful})
    total = len(check) + len(CONTENTS_PAGES)
    with ThreadPoolExecutor(handbook.OCR_THREADS) as pool:
        for done, (page, read) in enumerate(zip(check, pool.map(title, check), strict=True), 1):
            report(len(CONTENTS_PAGES) + done, total)
            if not read:
                continue
            if page in names:
                names[page] = read       # el índice dudaba: manda la franja
            else:                        # una franja repetida es la misma ficha, que sigue
                before = max((start for start in names if start < page), default=None)
                previous = names[before].upper() if before is not None else ""
                if not previous or not (_same(previous, read) or _part_of(previous, read)):
                    names[page] = read
    status = path.stat()
    return Volume(str(path), status.st_size, status.st_mtime, entries_from(without_errata(names), count))


def book_order(name: str) -> tuple:
    """Primero los manuales iniciales y después las actualizaciones, estas por año; dentro de cada grupo, por el nombre
    del archivo comparando los números como números («2» antes que «10»)."""
    lower = name.lower()
    update = "update" in lower
    year = re.search(r"(?<!\d)(19[89]\d)(?!\d)", lower) if update else None
    natural = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"(\d+)", lower) if part)
    return update, int(year[1]) if year else 0, natural


class Books(handbook.Handbook):
    """El índice de tus libros del juego de rol, en su orden. También ordena los índices ya guardados."""

    def __init__(self, path: Path):
        super().__init__(path)
        self.volumes.sort(key=self.order)

    @staticmethod
    def order(volume: handbook.Volume):
        return book_order(Path(volume.path).name)

    @staticmethod
    def name_key(volume: handbook.Volume, entry: handbook.Entry) -> str:
        return f"{Path(volume.path).name}:{entry.pages[0]}"

    @staticmethod
    def name_owner(key: str) -> str:
        """«libro:página[:fixed]:personaje» -> «libro:página»."""
        return key.rpartition(":")[0].removesuffix(":fixed")

    def data(self) -> dict:
        """Con las correcciones que tenga el archivo: al guardar el índice no se tocan ni se pierden."""
        from . import rpgfixes  # aquí: rpgfixes usa rpgrecord, que importa este módulo
        return rpgfixes.keep(self.path, super().data())
