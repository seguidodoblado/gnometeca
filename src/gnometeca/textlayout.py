"""Cómo repartir un texto largo en párrafos y listas sin tocar sus palabras (sin interfaz, sin red y sin modelos).

Solo se reconoce lo que el propio texto marca: listas con guiones, relaciones separadas por «;» y apartados del tipo
«Nombre (P):». La prosa seguida se queda como está, y lo que ya trae sus saltos de línea, también. Para esa prosa se
puede pedir un reparto: un plan que solo dice en qué frase empieza cada trozo (ver `planned` y `layouts`)."""
import re
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

LONG = 300          # más corto no gana nada partido
PROSE = 600         # la prosa sin marcas, desde aquí merece pedir que se reparta
# fin de frase: un punto (y lo que cierre) seguido de otra que empieza; no tras una abreviatura o una inicial
_END = re.compile(r"(?<![A-ZÁÉÍÓÚÑ]\.)(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bSt\.)(?<!\bSr\.)(?<!\bSra\.)"
                  r"(?<!\bJr\.)(?<!\bvs\.)(?<=[.!?…\"»”)])\s+(?=[A-ZÁÉÍÓÚÑ¿¡«\"“])")
# un guion solo marca tras un signo (en medio de una frase es un inciso); una viñeta, siempre
_DASH = re.compile(r"(?:(?:^|(?<=[:.;]))\s*-\s+(?=[A-ZÁÉÍÓÚÑ¿¡«\"(])|\s*•\s*)")
_NAMED = re.compile(r"(?<=\.)\s+(?=[A-ZÁÉÍÓÚÑ][^.:;()]{1,50}\([A-Z]{1,2}\)\s*:)")
_LEADS = (re.compile(r"^[^.;]{2,60}?\([A-Z]{1,2}\)(?:\s*:)?"), re.compile(r"^[^.,;:()]{2,50}:"))


@dataclass(frozen=True)
class Block:
    start: int            # dónde empieza y acaba en el texto
    end: int
    item: bool = False    # un elemento de una lista
    bold: int = 0         # cuántas letras del principio son su nombre


def _block(text: str, start: int, end: int, item: bool = False, named: bool = False) -> Block | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if start == end:
        return None
    lead = next((found for pattern in _LEADS if (found := pattern.match(text[start:end]))), None) if named else None
    return Block(start, end, item, lead.end() if lead else 0)


def _dashes(text: str) -> list[Block]:
    marks = list(_DASH.finditer(text))
    if len(marks) < 2:
        return []
    found = [_block(text, 0, marks[0].start())]
    for mark, after in zip(marks, [*marks[1:], None], strict=True):
        found.append(_block(text, mark.end(), after.start() if after else len(text), True, True))
    return [block for block in found if block]


def _series(text: str) -> list[Block]:
    """Una relación de apariciones: casi todas sus partes citan un número."""
    cuts, depth = [], 0
    for at, letter in enumerate(text):
        depth += {"(": 1, ")": -1}.get(letter, 0)
        if letter == ";" and depth <= 0:   # dentro de un paréntesis no separa
            cuts.append(at)
    edges = list(zip([0, *(at + 1 for at in cuts)], [*cuts, len(text)], strict=True))
    if len(edges) < 4 or sum(bool(re.search(r"#\s?\d", text[a:b])) for a, b in edges) < 0.7 * len(edges):
        return []
    return [block for a, b in edges if (block := _block(text, a, b, True))]


def _named(text: str) -> list[Block]:
    marks = list(_NAMED.finditer(text))
    if len(marks) < 2:
        return []
    starts = [0, *(mark.end() for mark in marks)]
    return [block for a, b in zip(starts, [*starts[1:], len(text)], strict=True)
            if (block := _block(text, a, b, named=a > 0 or bool(_LEADS[0].match(text))))]


def blocks(text: str) -> list[Block]:
    """Los trozos en que se reparte; vacío si se deja como está."""
    if len(text) < LONG or "\n" in text.strip():
        return []
    for rule in (_dashes, _series, _named):
        if len(found := rule(text)) > 1:
            return found
    return []


def sentences(text: str) -> list[tuple[int, int]]:
    """(desde, hasta) de cada frase."""
    cuts = [mark for mark in _END.finditer(text) if text[:mark.start()].rstrip("\"»”)")[-1:] in ".!?…"]
    starts = [0, *(mark.end() for mark in cuts)]
    ends = [*(mark.start() for mark in cuts), len(text)]
    return [(block.start, block.end) for a, b in zip(starts, ends, strict=True) if (block := _block(text, a, b))]


def wants_help(text: str) -> bool:
    """Prosa larga que ni tú ni sus marcas habéis repartido."""
    return len(text) >= PROSE and "\n" not in text.strip() and not blocks(text) and len(sentences(text)) > 3


def planned(text: str, plan) -> list[Block]:
    """Los trozos según `plan`, [[número de frase, "p" párrafo | "l" elemento de lista | "t" título], …]. Los trozos
    salen de las frases del propio texto, así que no puede cambiar nada. Vacío si el plan no vale o no parte nada."""
    spans = sentences(text)
    if not isinstance(plan, list):
        return []
    marks: dict[int, str] = {}
    for entry in plan:
        if not (isinstance(entry, list) and len(entry) == 2 and type(entry[0]) is int
                and 1 <= entry[0] <= len(spans) and entry[1] in ("p", "l", "t") and entry[0] not in marks):
            return []
        marks[entry[0]] = entry[1]
    marks.setdefault(1, "p")
    for number, kind in list(marks.items()):   # un título es una sola frase: lo que sigue empieza aparte
        if kind == "t" and number < len(spans):
            marks.setdefault(number + 1, "p")
    starts = sorted(marks)
    found = []
    for number, after in zip(starts, [*starts[1:], len(spans) + 1], strict=True):
        kind = marks[number]
        block = _block(text, spans[number - 1][0], spans[after - 2][1], kind == "l", kind == "l")
        if kind == "t":
            block = Block(block.start, block.end, False, block.end - block.start)
        found.append(block)
    return found if len(found) > 1 else []


_used: ContextVar[tuple | None] = ContextVar("layout", default=None)


@contextmanager
def using(lookup: Callable[[str], list[Block]], seen: list[str]):
    """Mientras dure, `resolved` mira antes `lookup` y anota en `seen` cada texto que se enseña."""
    token = _used.set((lookup, seen))
    try:
        yield
    finally:
        _used.reset(token)


def resolved(text: str) -> list[Block]:
    """Cómo se enseña `text`: con el reparto que tenga guardado o, si no, con lo que él mismo marca."""
    if (used := _used.get()) is None:
        return blocks(text)
    lookup, seen = used
    seen.append(text)
    return lookup(text) or blocks(text)
