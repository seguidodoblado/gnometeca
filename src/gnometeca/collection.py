"""Series de la colección y sus huecos, a partir de lo indexado (metadatos del archivo y nombres de carpeta y archivo).

Una serie es el conjunto de archivos de una misma carpeta con la misma serie de ComicInfo (y volumen; sin volumen y
volumen 1 son lo mismo). Si es la única serie de una carpeta con nombre normalizado, se llama como la carpeta, tenga
metadatos o no: así etiquetarla no le quita la bandera, los años ni el sello. Los archivos sin
metadatos solo forman serie si su carpeta tiene un nombre normalizado (bandera, años o sello): en carpetas sueltas
como «Por colocar» los números no significan nada. El total esperado es el `Count` de los metadatos; sin él solo se
pueden detectar huecos entre los números que hay.
"""
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _
from .naming import detect_number, is_annual_name, looks_normalized, natural_key, parse_name

STRAY_GAP = 20        # un número a más de esta distancia del resto de la serie es «aislado»
MIN_RUN = 5           # números que hacen falta para fiarse de la serie y detectar aislados
MIN_DENSITY = 0.4     # sin total, por debajo de esta fracción del rango los números son sueltos, no una serie


@dataclass
class SeriesReport:
    folder: str
    name: str
    category: str = ""
    files: int = 0
    tagged: int = 0                                          # archivos con ComicInfo.xml
    owned: list[int] = field(default_factory=list)           # números enteros que hay, sin repetir
    count: int | None = None                                 # total de la serie según los metadatos
    missing: list[int] = field(default_factory=list)
    duplicated: list[int] = field(default_factory=list)      # números con más de un archivo
    other: int = 0                                           # archivos sin número entero (especiales, sin número…)
    starts_at: int | None = None                             # primer número que hay, si no es el 1 (o el 0)
    strays: list[int] = field(default_factory=list)          # números aislados o mayores que el total: ¿de otra serie?
    sparse: bool = False                                     # números sueltos, sin total: no se calculan huecos
    mixed: bool = False                                      # carpeta con varias series: los números no dicen nada
    members: set[str] = field(default_factory=set)           # las rutas de sus archivos
    paths: dict[int, str] = field(default_factory=dict)      # el archivo de cada número (el primero, si se repite)
    number_of: dict[str, int] = field(default_factory=dict)  # y el número de cada archivo
    cover: str | None = None                                 # portada de la serie: el primer archivo, tenga número o no
    annual_owned: list[int] = field(default_factory=list)    # números de Annual que hay: numeración propia, aparte
    annual_paths: dict[int, str] = field(default_factory=dict)  # el archivo de cada Annual
    extras: list[tuple[int, str]] = field(default_factory=list)  # (número, archivo) de cada Extra; puede repetirse
                                                                  # número (p.ej. un mismo ejemplar en 5 partes)
    gaps: Counter = field(default_factory=Counter)            # campo de comicinfo.CHECKED_FIELDS -> nº de archivos
                                                               # a los que les falta (ver comicinfo.missing_fields)
    gap_numbers: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))   # y en qué números
    annual_gap_numbers: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))   # de sus Annual
    extra_gap_numbers: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))     # y de sus Extra

    @property
    def total(self) -> int:
        return self.count or max([0, *(n for n in self.owned if n not in self.strays)])

    @property
    def status_key(self) -> str:
        """Estado estable (no se traduce): mixed, incomplete, sparse o complete."""
        if self.mixed:
            return "mixed"
        if self.missing:
            return "incomplete"
        if self.sparse or not self.count:
            return "sparse"
        return "complete"

    @property
    def status(self) -> str:
        """Etiqueta del estado, en el idioma de la interfaz."""
        return {"mixed": _("mezcla"), "incomplete": _("incompleta"), "sparse": _("sin total"),
                "complete": _("completa")}[self.status_key]


def ranges(numbers: list[int], limit: int = 110) -> str:
    """`3, 7, 13-36`: los números consecutivos se agrupan. Se recorta si es muy largo."""
    parts, start, previous = [], None, None
    for number in [*sorted(numbers), None]:
        if start is not None and number is not None and number == previous + 1:
            previous = number
            continue
        if start is not None:
            parts.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = number
    text = ", ".join(parts)
    return text if len(text) <= limit else text[:limit].rsplit(", ", 1)[0] + "…"


def _strays(numbers: list[int]) -> list[int]:
    """Números que están lejos del grueso de la serie y son pocos (uno o dos): casi seguro archivos de otra serie."""
    clusters: list[list[int]] = []
    for number in numbers:
        if clusters and number - clusters[-1][-1] <= STRAY_GAP:
            clusters[-1].append(number)
        else:
            clusters.append([number])
    main = max(clusters, key=len)
    if len(main) < MIN_RUN:
        return []
    return [n for cluster in clusters if cluster is not main and len(cluster) <= 2 for n in cluster]


def _looks_normalized(folder_name: str) -> bool:
    return looks_normalized(parse_name(folder_name))


def series_of(reports: Iterable[SeriesReport], path: Path) -> SeriesReport | None:
    """La serie a la que pertenece un archivo; None si el índice no lo cuenta en ninguna."""
    return next((report for report in reports if str(path) in report.members), None)


def shelf(report: SeriesReport, current: int | None = None, limit: int = 200) -> list[int]:
    """Los números que se enseñan en orden: los que tienes y, si se sabe que faltan, también esos. Con más de `limit`,
    un tramo que rodea al que se mira."""
    numbers = sorted(set(report.owned) | set(report.missing))
    if len(numbers) <= limit:
        return numbers
    at = numbers.index(current) if current in numbers else 0
    start = min(max(at - limit // 2, 0), len(numbers) - limit)
    return numbers[start:start + limit]


def build_series(rows: Iterable[tuple]) -> list[SeriesReport]:
    """Agrupa las filas de `Library.series_rows()` en series y calcula lo que falta de cada una."""
    groups: dict[tuple[str, str, str], list[tuple]] = defaultdict(list)
    loose: dict[str, list[tuple]] = defaultdict(list)     # sin serie en los metadatos, en una carpeta normalizada
    for row in rows:
        path, series, volume = Path(row[0]), row[1], row[2]
        if series:
            groups[(str(path.parent), series, volume)].append(row)
        elif _looks_normalized(path.parent.name):
            loose[str(path.parent)].append(row)
    for folder, name, volume in [key for key in groups if key[2] == ""]:   # sin volumen = el primero, si lo hay
        if (folder, name, "1") in groups:
            groups[(folder, name, "1")].extend(groups.pop((folder, name, "")))
    for folder, members in loose.items():
        owners = [key for key in groups if key[0] == folder]
        if len(owners) == 1:                    # una sola serie con metadatos en la carpeta: los demás son suyos
            groups[owners[0]].extend(members)
        else:
            groups[(folder, Path(folder).name, "")].extend(members)
    from_folder = {key for key in groups if not any(row[1] for row in groups[key])}
    in_folder = Counter(folder for folder, _name, _volume in groups)
    reports = []
    for key, members in groups.items():
        folder, name, volume = key
        if in_folder[folder] == 1 and _looks_normalized(Path(folder).name):
            title = Path(folder).name   # el nombre completo, que es el que distingue las ediciones
        else:   # varias series en la carpeta, o una carpeta sin normalizar: mandan los metadatos
            title = f"{name} Volumen {volume}" if volume.isdigit() else name
        report = SeriesReport(folder, title)
        seen: dict[int, int] = defaultdict(int)
        annual_seen: dict[int, int] = defaultdict(int)
        for path, _series, _volume, number, count, category, tagged, role, gaps in sorted(
                members, key=lambda m: natural_key(m[0])):
            report.files += 1
            report.members.add(path)
            report.cover = report.cover or path
            report.tagged += 1 if tagged else 0
            report.category = report.category or category
            report.count = max(report.count or 0, count or 0) or None
            stem = Path(path).stem
            role = role.lower()
            is_annual = role == "annual" if role else is_annual_name(stem)
            # con Rol=Annual explícito manda ese; sin él (archivos antiguos sin re-etiquetar), se adivina
            # del nombre, igual que number cuando number viene vacío de los metadatos
            is_extra = role == "extra"   # contenido extra del mismo ejemplar: no tiene nombre que lo delate,
                                         # así que solo cuenta si está puesto a mano
            text = number if number.isdigit() else ("" if number else detect_number(stem)[0])
            # un Annual o Extra puede compartir número con la grapa regular: se anotan aparte (`annual_gap_numbers`,
            # `extra_gap_numbers`), para no dar a entender que es la grapa la que tiene el hueco (issue #63)
            for gap in filter(None, gaps.split(",")):
                report.gaps[gap] += 1
                if text.isdigit():
                    bucket = (report.annual_gap_numbers if is_annual else
                             report.extra_gap_numbers if is_extra else report.gap_numbers)
                    bucket[gap].append(int(text))
            if not text.isdigit():
                report.other += 1
            elif is_annual:
                annual_seen[int(text)] += 1
                report.annual_paths.setdefault(int(text), path)
            elif is_extra:   # aparte, como los Annual: varios Extra pueden compartir número (p.ej. un mismo
                report.extras.append((int(text), path))   # ejemplar en varias partes) sin ser duplicados entre sí
            else:
                seen[int(text)] += 1
                report.paths.setdefault(int(text), path)
                report.number_of[path] = int(text)
        report.annual_owned = sorted(annual_seen)
        report.owned = sorted(seen)
        report.duplicated = [n for n in report.owned if seen[n] > 1]
        if key in from_folder and report.duplicated:
            report.mixed = True                 # sin metadatos, números repetidos: son varias series en una carpeta
        elif report.owned or report.count:
            if report.count:
                report.strays = [n for n in report.owned if n > report.count]
            elif report.owned:
                report.strays = _strays(report.owned)
            real = [n for n in report.owned if n not in report.strays]
            first = real[0] if real else 1
            report.starts_at = first if first > 1 else None
            start = 0 if 0 in seen else 1
            if not report.count:   # sin total: solo se fían los huecos si la serie, desde el primero que hay, es densa
                span = report.total - first + 1 if real else 0
                report.sparse = bool(real) and len(real) / span < MIN_DENSITY
                if not report.sparse and real:
                    # ¿compensa fiarse también del hueco antes del primero que hay (p.ej. del 1 al 7 si empieza
                    # en el 8)? Solo si no diluye demasiado la densidad ya contrastada arriba; si no, se queda
                    # como estaba (sin extender hacia atrás), como en una numeración histórica con huecos reales
                    full_span = report.total - start + 1
                    if len(real) / full_span < MIN_DENSITY:
                        start = first
            if not report.sparse:
                report.missing = [n for n in range(start, report.total + 1) if n not in seen]
        reports.append(report)
    return sorted(reports, key=lambda r: natural_key(r.name))
