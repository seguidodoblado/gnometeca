"""Las tablas de características con varias columnas de un Gamer's Handbook (Thor: «Original», «Hela-Cursed»…), a partir
de las palabras de la página entera y dónde está cada una (sin interfaz).

La lectura por columnas de página no sirve aquí: la tabla las cruza. En la página entera, los valores salen alineados;
las letras F, A, S… en cambio no, así que la referencia son las siete filas de valores que hay encima de cada «Health»."""
import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

ABILITY_ROWS = 7
_VALUE = re.compile(r"^[A-Za-z][A-Za-z0-9 ]{0,12}\(\s*\(?\s*[\dOolI,]+\s*\)")
_NUMBER = re.compile(r"^[-–—]?\s*[\dOolI,]+$|^[A-Z][a-z]+$")   # una cifra, o «Varies»
_IN_TURN = re.compile(r"[^:;]{1,6}:\s*(\d+)\s*(?=;|$)")   # «I: 32; II: 28», un valor para cada columna en su orden
_LABELS = ("health", "karma", "resources", "popularity")


@dataclass
class Word:
    left: int
    top: int
    width: int
    height: int
    text: str

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def middle(self) -> float:
        return self.top + self.height / 2


@dataclass
class Column:
    name: str
    abilities: list[str]       # «EX(20)», en el orden FASERIP; vacío lo que no se haya leído
    health: str = ""
    karma: str = ""
    resources: str = ""
    popularity: str = ""


@dataclass
class Table:
    columns: list[Column]
    box: tuple[int, int, int, int]   # (izquierda, arriba, derecha, abajo): lo que ocupa en la página


def words_from(tsv: str) -> list[Word]:
    found = []
    for row in tsv.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) >= 12 and cells[0] == "5" and cells[11].strip():
            found.append(Word(int(cells[6]), int(cells[7]), int(cells[8]), int(cells[9]), cells[11].strip()))
    return found


def _cells(words: Sequence[Word], height: float) -> list[Word]:
    """Las palabras pegadas de una misma línea («UN» «(100)») forman una celda."""
    cells: list[Word] = []
    for word in sorted(words, key=lambda w: w.left):
        for number in range(len(cells) - 1, -1, -1):
            last = cells[number]
            if abs(last.middle - word.middle) < height * 0.5 and -height < word.left - last.right < height * 0.9:
                top = min(last.top, word.top)
                cells[number] = Word(last.left, top, word.right - last.left,
                                     max(last.top + last.height, word.top + word.height) - top,
                                     f"{last.text} {word.text}")
                break
        else:
            cells.append(word)
    return cells


def _rows(cells: Sequence[Word], pitch: float) -> list[list[Word]]:
    """Las celdas por filas. Solo se le dan las de valores: el texto de al lado, a media altura, uniría dos filas."""
    rows: list[list[Word]] = []
    for cell in sorted(cells, key=lambda c: c.middle):
        # contra la última de la fila: los paréntesis hacen unas cajas más altas que otras y sus centros bailan
        if rows and cell.middle - rows[-1][-1].middle < pitch:
            rows[-1].append(cell)
        else:
            rows.append([cell])
    return [sorted(row, key=lambda c: c.left) for row in rows]


def _label(word: Word) -> str:
    plain = word.text.rstrip(":;.").lower()
    return plain if plain in _LABELS else ""


def _near(cells: Sequence[Word], left: int, reach: float) -> Word | None:
    close = [cell for cell in cells if abs(cell.left - left) <= reach]
    return min(close, key=lambda cell: abs(cell.left - left), default=None)


def _block(words: list[Word], health: Word) -> tuple[list[int], list[list[Word]], float] | None:
    """Las siete filas de valores encima de un «Health»: dónde empieza cada columna, las filas y la altura de letra."""
    height = health.height
    above = [w for w in words if w.middle < health.middle - height * 0.6 and w.left >= health.left - height
             and health.middle - w.middle < height * 17]
    values = [cell for cell in _cells(above, height) if _VALUE.match(cell.text)]
    rows = _rows(values, height * 0.7)[-ABILITY_ROWS:]
    if len(rows) < ABILITY_ROWS:
        return None
    middles = [row[0].middle for row in rows] + [health.middle]
    if max(b - a for a, b in pairwise(middles)) > height * 2.4:
        return None   # no son filas seguidas
    starts: list[list[int]] = []
    for left in sorted(cell.left for row in rows for cell in row):
        if starts and left - starts[-1][-1] <= height * 1.6:
            starts[-1].append(left)
        else:
            starts.append([left])
    columns = [sorted(group)[len(group) // 2] for group in starts if len(group) >= 5]
    return (columns, rows, height) if columns else None


def _line_under(words: list[Word], after: float, height: float, left: int) -> list[Word]:
    found = [w for w in words if w.left >= left - height and after - height * 0.6 < w.middle < after + height * 0.6]
    return sorted(found, key=lambda w: w.left)


def _table(words: list[Word], health: Word, labels: list[Word], block) -> Table | None:
    columns, rows, height = block
    reach = height * 2.6
    right = columns[-1] + max(cell.width for row in rows for cell in row)
    result = [Column("", [(cell.text if (cell := _near(row, left, reach)) else "") for row in rows])
              for left in columns]
    bottom = health.top + health.height
    under = {"health": health}
    for name in _LABELS[1:]:   # las etiquetas de debajo, en la misma columna que «Health»
        for word in labels:
            if (_label(word) == name and abs(word.left - health.left) < height * 2
                    and 0 < word.middle - health.middle < height * 7):
                under[name] = word
    in_turn = False   # el libro da los valores seguidos en una línea en vez de uno bajo cada columna
    for name, label in under.items():
        line = [w for w in words if abs(w.middle - label.middle) < height * 0.9 and w.left > label.right]
        cells = _cells(line, height)
        written = " ".join(w.text for w in sorted(line, key=lambda w: w.left) if w.left < right + height * 6)
        values = _IN_TURN.findall(written)
        if len(columns) > 1 and ";" in written and len(values) == len(columns):
            for column, value in zip(result, values, strict=True):
                setattr(column, name, value)
            in_turn = True
            continue
        if in_turn and len(cells) == 1 and name in ("resources", "popularity"):   # uno solo: vale para todas
            if (_VALUE if name == "resources" else _NUMBER).match(cells[0].text):
                for column in result:
                    setattr(column, name, cells[0].text)
            continue
        for column, left in zip(result, columns, strict=True):
            # con una sola columna el valor va justo detrás de su etiqueta, no debajo de las características
            cell = (cells[0] if cells else None) if len(columns) == 1 else _near(cells, left, reach)
            if cell is not None:
                # lo que no tiene forma de dato (restos de la lectura) se deja vacío
                wanted = _VALUE if name == "resources" else _NUMBER
                if wanted.match(cell.text):
                    setattr(column, name, cell.text)
        bottom = max(bottom, label.top + label.height + int(height * 0.7))
    first = rows[0][0].top
    headers = [w for w in words if health.left - height <= w.left < right + height
               and 0 < first - w.middle < height * 3.4 and not w.text.upper().startswith("STATISTICS")]
    for column, left in zip(result, columns, strict=True):
        if len(columns) == 1:
            mine = headers
        else:
            width = (columns[1] - columns[0])
            mine = [w for w in headers if left - width * 0.35 <= w.left < left + width * 0.75]
        parts = [w.text for w in sorted(mine, key=lambda w: (round(w.middle / height), w.left))]
        name = re.sub(r"-\s+", "-", " ".join(parts)).strip(" :")
        # un resto de la lectura («ul», por un número romano) no es un nombre: se deja sin él
        column.name = name if len(name) > 1 and name[0].isupper() else ""
    top = min([rows[0][0].top, *(w.top for w in headers)])
    return Table(result, (max(0, health.left - int(height * 0.5)), max(0, top - 4), right + int(height), bottom))


def tables(words: list[Word]) -> list[Table]:
    """Las tablas de varias formas de una página, de arriba abajo. Solo si hay alguna de dos columnas o más: entonces
    cuentan también los bloques de una sola que tengan debajo («Alternate Future»). Una página corriente no da nada."""
    labels = [w for w in words if _label(w)]
    healths = sorted((w for w in labels if _label(w) == "health"), key=lambda w: w.top)
    blocks = [(health, block) for health in healths if (block := _block(words, health)) is not None]

    def side_by_side(health: Word, columns: list[int]) -> bool:
        """Otro «Health» entre las columnas: no es una tabla, son fichas distintas puestas una al lado de otra."""
        return any(other is not health and health.right < other.left <= columns[-1] + health.height
                   and abs(other.middle - health.middle) < health.height * 9 for other in healths)
    multiple = [(health, block) for health, block in blocks
                if len(block[0]) > 1 and not side_by_side(health, block[0])]
    if not multiple:
        return []
    first_health, (first_columns, *_rest) = multiple[0]
    single = [(health, block) for health, block in blocks
              if len(block[0]) == 1 and health.top > first_health.top
              and abs(health.left - first_health.left) < health.height * 2
              and abs(block[0][0] - first_columns[0]) < health.height * 2.6]
    found = []
    for health, block in sorted(multiple + single, key=lambda item: item[0].top):
        if (table := _table(words, health, labels, block)) is not None:
            found.append(table)
    return found
