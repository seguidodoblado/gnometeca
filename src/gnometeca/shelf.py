"""La estantería visual: agrupa la colección indexada por Tipo → Franquicia/País → Categoría → Serie → números.

Todo sale de metadatos (ComicInfo.xml), nunca de la carpeta: Tipo, Franquicia y País son tres etiquetas de
vocabulario fijo que se guardan en `Tags` (ver `comicinfo.py`), igual mecanismo que Categoría. Un cómic sin Tipo
puesto no pasa por ningún nivel: va directo a «Por colocar» (`UNPLACED`).
"""
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .collection import SeriesReport, build_series
from .comicinfo import CATEGORIES, TYPES
from .i18n import _

UNPLACED = ""   # kind == "": sin Tipo puesto


@dataclass(frozen=True)
class ShelfRow:
    """Una fila de `Library.shelf_rows()`, con las tres etiquetas de la estantería además de lo que ya usa Serie."""
    path: str
    series: str
    volume: str
    number: str
    count: int | None
    category: str
    tagged: bool
    role: str
    gaps: str
    kind: str
    franchise: str
    country: str

    @property
    def legacy(self) -> tuple:
        """Las columnas de `Library.series_rows()`, para reutilizar `build_series` tal cual."""
        return (self.path, self.series, self.volume, self.number, self.count, self.category, int(self.tagged),
                self.role, self.gaps)


def rows_from(raw: Iterable[tuple]) -> list[ShelfRow]:
    """Convierte lo que da `Library.shelf_rows()` (tuplas) en `ShelfRow`."""
    return [ShelfRow(*row) for row in raw]


@dataclass(frozen=True)
class GroupCount:
    name: str   # «» es «Por colocar» en el nivel de Tipo
    count: int


def subgroup_of(row: ShelfRow) -> str:
    """La Franquicia (Americano) o el País (Europeo) de una fila; «» si es Japonés o no tiene Tipo."""
    return row.franchise if row.kind == "Americano" else row.country if row.kind == "Europeo" else ""


def type_counts(rows: Iterable[ShelfRow]) -> list[GroupCount]:
    """El mapa de arriba: cuántos cómics hay de cada Tipo, en el orden de `TYPES`, y «Por colocar» al final."""
    counter = Counter(row.kind for row in rows)
    order = (*TYPES, UNPLACED)
    return [GroupCount(kind, counter[kind]) for kind in order if counter[kind]]


def subgroup_counts(rows: Iterable[ShelfRow], kind: str) -> list[GroupCount]:
    """Franquicias (Americano) o países (Europeo) de ese Tipo; vacío para Japonés, que no tiene nivel propio."""
    counter = Counter(subgroup_of(row) for row in rows if row.kind == kind)
    return [GroupCount(name, counter[name]) for name in sorted(counter) if name]


def category_counts(rows: Iterable[ShelfRow], kind: str, subgroup: str | None) -> list[GroupCount]:
    """Categorías de ese Tipo (y, si lo hay, esa Franquicia/País), en el orden de `CATEGORIES` (el de las carpetas
    numeradas: Series, Etapas y autores…), no alfabético; lo que no sea del vocabulario fijo va al final."""
    filtered = [row for row in rows if row.kind == kind and (subgroup is None or subgroup_of(row) == subgroup)]
    counter = Counter(row.category for row in filtered if row.category)
    order = {name: index for index, name in enumerate(CATEGORIES)}
    names = sorted(counter, key=lambda name: (order.get(name, len(CATEGORIES)), name))
    return [GroupCount(name, counter[name]) for name in names]


def series_for(rows: Iterable[ShelfRow], kind: str, subgroup: str | None = None,
              category: str | None = None) -> list[SeriesReport]:
    """Las series (con sus números y huecos) de ese punto de la jerarquía; reutiliza `build_series`.

    Con `kind=UNPLACED` y el resto en None, da «Por colocar»: todo lo sin Tipo, sin pasar por ningún nivel.
    """
    filtered = [row.legacy for row in rows if row.kind == kind
                and (subgroup is None or subgroup_of(row) == subgroup)
                and (category is None or row.category == category)]
    return build_series(filtered)


def unplaced_label() -> str:
    return _("Por colocar")
