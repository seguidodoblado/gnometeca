"""La hoja de índice («Contents») de un Gamer's Handbook: de su imagen a «número de página → nombre» (sin interfaz).

Lo que estorba al leerla son las hileras de puntos entre cada nombre y su número, y que los escaneos vienen algo
torcidos. Se borran los puntos, se endereza la hoja y se lee renglón a renglón, para que cada nombre no se separe de su
número. La hoja se corta de dos maneras porque ninguna basta sola: dejando los bloques como salen y partiendo los que
son dos renglones pegados."""
import bisect
import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

INK = 160              # un punto más oscuro que esto es tinta
DOT = 11               # lado máximo de un punto de la hilera (a 300 ppp)
ROW_MIN, ROW_MAX = 18, 70
TALL = 56              # un bloque más alto que esto puede ser dos renglones pegados
GAP = 28               # un hueco mayor separa nombre y número; al leer se acercan
_PAIR = re.compile(r"([A-Za-z(“\"\-—*~].*?)[\s.·…:_=~—-]+[“\"*]?((?:\d|A(?=\d))\d{0,2})(?![\d])")
_HEADER = re.compile(r"ISBN|Volum|Content|Official|Accessory|Copyright|\bTSR\b|\bPOB\b|\bPos\b", re.IGNORECASE)


def without_leaders(gray: Image.Image) -> Image.Image:
    """La hoja sin las hileras de puntos: las manchas pequeñas que tienen otras tres a su altura y cerca. El punto de una
    «i» o de una abreviatura va suelto y se queda."""
    ink = np.asarray(gray) < INK
    parent: list[int] = []
    boxes, runs, previous = [], [], []

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    for y in range(ink.shape[0]):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], ink[y].view(np.int8), [0]))))
        current = []
        for left, right in zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True):
            item = len(parent)
            parent.append(item)
            boxes.append((left, y, right, y + 1))
            runs.append((y, left, right))
            for above_left, above_right, above in previous:
                if above_left <= right and left <= above_right and find(item) != find(above):
                    parent[find(item)] = find(above)
            current.append((left, right, item))
        previous = current
    blobs: dict[int, tuple] = {}
    for item, (left, top, right, bottom) in enumerate(boxes):
        known = blobs.get(find(item))
        blobs[find(item)] = (left, top, right, bottom) if known is None else (
            min(known[0], left), min(known[1], top), max(known[2], right), max(known[3], bottom))
    small = [(blob, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2) for blob, box in blobs.items()
             if box[2] - box[0] <= DOT and box[3] - box[1] <= DOT]
    levels: dict[int, list] = {}
    for blob, x, y in small:
        levels.setdefault(int(y) // 8, []).append((x, y, blob))
    dots = {blob for blob, x, y in small
            if sum(1 for step in (-1, 0, 1) for other_x, other_y, other in levels.get(int(y) // 8 + step, [])
                   if other != blob and abs(other_y - y) <= 4 and abs(other_x - x) <= 60) >= 3}
    clean = np.array(gray)
    for item, (y, left, right) in enumerate(runs):
        if find(item) in dots:
            clean[y, max(0, left - 1):right + 1] = 255
    return Image.fromarray(clean)


def straighten(sheet: Image.Image) -> Image.Image:
    """Girada lo que haga falta para que los renglones queden lo más marcados posible."""
    small = sheet.resize((max(1, sheet.width // 3), max(1, sheet.height // 3)))

    def sharpness(angle: float) -> float:
        ink = np.asarray(small.rotate(angle, fillcolor=255, resample=Image.Resampling.BILINEAR)) < INK
        return float((ink.sum(axis=1).astype(float) ** 2).sum())

    best = max((tenth / 10 for tenth in range(-25, 26)), key=sharpness)
    return sheet.rotate(best, fillcolor=255, resample=Image.Resampling.BICUBIC)


def _spans(profile: Sequence, minimum: int, join: int) -> list[tuple[int, int]]:
    """Los tramos en los que `profile` llega a `minimum`, uniendo los separados por `join` o menos."""
    found: list[list[int]] = []
    start = None
    for at, value in enumerate([*profile, 0]):
        if value >= minimum and start is None:
            start = at
        elif value < minimum and start is not None:
            if found and start - found[-1][1] <= join:
                found[-1][1] = at
            else:
                found.append([start, at])
            start = None
    return [(first, last) for first, last in found]


def _split(profile: Sequence, top: int, bottom: int) -> list[tuple[int, int]]:
    """Parte un bloque alto por donde menos tinta hay, hasta que cada trozo mida como un renglón."""
    if bottom - top <= TALL:
        return [(top, bottom)]
    middle = (top + bottom) / 2
    cut = min(range(top + ROW_MIN, bottom - ROW_MIN + 1), key=lambda y: (profile[y], abs(y - middle)))
    return _split(profile, top, cut) + _split(profile, cut, bottom)


def rows_of(sheet: Image.Image) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Los renglones (arriba, abajo) con cada uno de los dos cortes."""
    profile = (np.asarray(sheet) < INK).sum(axis=1).tolist()
    blocks = _spans(profile, 3, 2)
    whole = [(top, bottom) for top, bottom in blocks if ROW_MIN <= bottom - top <= ROW_MAX]
    cut = [(first, last) for top, bottom in blocks if ROW_MIN <= bottom - top <= 400
           for first, last in _split(profile, top, bottom) if last - first >= ROW_MIN]
    return whole, cut


def line_image(sheet: Image.Image, top: int, bottom: int) -> Image.Image | None:
    """Un renglón, con sus trozos (nombres y números de cada columna) acercados."""
    band = sheet.crop((0, max(0, top - 4), sheet.width, min(sheet.height, bottom + 4)))
    ink = np.asarray(band) < INK
    parts = [(left, right) for left, right in _spans(ink.sum(axis=0).tolist(), 1, GAP)
             if right - left >= 8 and ink[:, left:right].sum() > 40]
    if not parts:
        return None
    pieces = [band.crop((max(0, left - 3), 0, right + 3, band.height)) for left, right in parts]
    line = Image.new("L", (sum(piece.width for piece in pieces) + 36 * len(pieces) + 40, band.height + 24), 255)
    x = 20
    for piece in pieces:
        line.paste(piece, (x, 12))
        x += piece.width + 36
    return line


def read_sheet(sheet: Image.Image, reader: Callable[[Image.Image], str], threads: int) -> tuple[list[str], list[str]]:
    """Las líneas de una hoja de índice con cada corte (cada renglón se lee una sola vez)."""
    sheet = straighten(without_leaders(sheet.convert("L")))
    whole, cut = rows_of(sheet)

    def read(box: tuple[int, int]) -> str:
        image = line_image(sheet, *box)
        return " ".join(reader(image).split()) if image is not None else ""

    boxes = list(dict.fromkeys([*whole, *cut]))
    with ThreadPoolExecutor(threads) as pool:
        text = dict(zip(boxes, pool.map(read, boxes), strict=True))
    return [text[box] for box in whole], [text[box] for box in cut]


# ---- De las líneas a las entradas ----------------------------------------------------------
# cómo salen los números romanos de la hoja: la «I» como «l», «!» o «|». Solo lo que va suelto o es inequívoco; pegado a
# una palabra («Novall») no se puede saber sin mirar la franja
_ROMANS = ((re.compile(r"\s*[|!]\s*,\s*(?:II|Il|ll)$"), " I, II"),
           (re.compile(r"(?<=[a-z])\s*[Il|!]\s?and\s*(?:II|Il|ll)$"), " I and II"),
           (re.compile(r"\([Il|]\s?and\s*(?:III|Ill|lll)\)"), "(I and III)"),
           (re.compile(r"\s*[|!]\s?\.?$"), " I"),
           (re.compile(r"\s(?:Ill|lll|IlI|lIl|IIl)$"), " III"),
           (re.compile(r"\s(?:Il|ll|lI)$"), " II"))


def romans(name: str) -> str:
    for pattern, number in _ROMANS:
        if pattern.search(name):
            return pattern.sub(number, name)
    return name


def pairs(line: str) -> list[tuple[str, int]]:
    """(nombre, número) de cada columna de un renglón."""
    found = []
    # «Spirit of '76»: la comilla de un año se lee como la que a veces precede a un número de página
    line = re.sub(r"[\"“‘'](?=\d\d[\s.·…]+(?:\d|A\d))", "’", line)
    for name, number in _PAIR.findall(line):
        name = re.sub(r"^[^A-Za-z(“\"]+|[\s.·…:,;_=~—-]+$", "", name).strip()
        name = romans(name).rstrip(" |")
        if name and not _HEADER.search(name):
            found.append((name, int(number.replace("A", "4"))))
    return found


def readable(name: str) -> bool:
    """Si aquello parece un nombre y no el ruido de una cabecera o de un renglón mal cortado."""
    letters = sum(letter.isalpha() for letter in name)
    return bool(len(name) <= 60 and letters >= 3 and re.search(r"[A-Za-z]{2}", name)   # «S’ym»
                and not re.search(r"[^A-Za-z0-9 ,.'’\"“”()&/!|:-]", name)
                and not re.search(r"\b[a-z]{1,2} [a-z]{1,2}\b", name)
                # el ruido de una cabecera es largo y casi todo mayúsculas; «SHIELD II» también lo es, pero corto
                and (letters <= 12 or sum(letter.isupper() for letter in name) <= 0.6 * letters + 2))


def spaced(name: str) -> str:
    """«DoctorDoom» → «Doctor Doom»: en el índice los espacios estrechos a veces no se ven."""
    return re.sub(r"(?<=[a-z’'])(?<!Mc)(?=[A-Z][a-z])", " ", name)


def suspicious(name: str) -> bool:
    """Un nombre que parece cortado por el principio («sgardians»), con restos, con una mayúscula de más («WHeadlok») o
    que acaba como un número romano pegado («Novall»): se comprueba en la franja de su página."""
    return not name[:1].isupper() or bool(re.search(r"[|!]|^[A-Z]{2}[a-z]|[a-z]l$", name))


def _in_order(numbers: Sequence[int]) -> set[int]:
    """Las posiciones de la secuencia creciente más larga: los números de los que fiarse."""
    tails: list[int] = []
    ends: list[int] = []
    previous: list[int | None] = [None] * len(numbers)
    for at, number in enumerate(numbers):
        length = bisect.bisect_left(tails, number)
        if length == len(tails):
            tails.append(number)
            ends.append(at)
        else:
            tails[length], ends[length] = number, at
        previous[at] = ends[length - 1] if length else None
    found, at = set(), ends[-1] if ends else None
    while at is not None:
        found.add(at)
        at = previous[at]
    return found


def corrections(column: Sequence[tuple[str, int]], last: int) -> dict[int, tuple[str, int]]:
    """En una columna los números suben. El que no encaja se corrige solo si entre sus vecinos cabe una única página (o
    una sola que acabe en su última cifra, que suele leerse bien): {página buena: (nombre, número leído)}."""
    good = _in_order([number for _name, number in column])
    good = {at for at in good if column[at][1] % 2 and column[at][1] <= last}
    taken = {column[at][1] for at in good}
    found = {}
    for at, (name, number) in enumerate(column):
        if at in good or not readable(name):
            continue
        low = next((column[i][1] for i in range(at - 1, -1, -1) if i in good), None)
        high = next((column[i][1] for i in range(at + 1, len(column)) if i in good), None)
        if low is None or high is None:
            continue
        free = [page for page in range(low + 2, high, 2) if page not in taken]
        match = [page for page in free if str(page).endswith(str(number)[-1])]
        if len(match) == 1 or len(free) == 1:
            found[(match if len(match) == 1 else free)[0]] = (name, number)
    return found


@dataclass
class Contents:
    names: dict[int, str] = field(default_factory=dict)   # página -> nombre
    doubtful: set[int] = field(default_factory=set)       # dos nombres distintos, o uno que parece cortado


def _columns(lines: Sequence[str]) -> list[list[tuple[str, int]]]:
    """Lo leído, columna a columna: la posición de cada pareja dentro de su renglón."""
    columns: list[list[tuple[str, int]]] = []
    for line in lines:
        for at, pair in enumerate(pairs(line)):
            while len(columns) <= at:
                columns.append([])
            columns[at].append(pair)
    return columns


def contents(sheets: Sequence[tuple[list[str], list[str]]], pages: int) -> Contents:
    """Junta las hojas y los dos cortes. Manda el corte entero si se lee; el partido aporta lo que le faltaba."""
    last = pages - 2

    def valid(number: int) -> bool:
        return 3 <= number <= last and number % 2 == 1      # cada ficha empieza en página impar

    seen: dict[int, list[str]] = {}
    for which in (0, 1):
        for sheet in sheets:
            for line in sheet[which]:
                for name, number in pairs(line):
                    if valid(number) and readable(name):
                        seen.setdefault(number, []).append(name)
    result = Contents({number: names[0] for number, names in seen.items()})
    for number, names in seen.items():
        keys = {re.sub(r"[^a-z]", "", name.lower()) for name in names}
        if any(a not in b and b not in a for a in keys for b in keys) or suspicious(names[0]):
            result.doubtful.add(number)
    for sheet in sheets:
        for column in _columns(sheet[1]):
            for number, (name, read) in corrections(column, last).items():
                if result.names.get(read) == name:           # estaba apuntado en la página equivocada
                    others = [other for other in seen[read] if other != name]
                    if others:
                        result.names[read] = others[0]
                    else:
                        del result.names[read]
                        result.doubtful.discard(read)
                result.names.setdefault(number, name)
    return result
