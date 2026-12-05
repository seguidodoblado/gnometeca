"""Años del material original de una edición, consultando ComicVine.

Una edición española suele recoger números de una serie americana: si el usuario indica el título original y los
números que contiene, se toman las fechas de portada de ComicVine de esos números (`[AAAA]` o `[AAAA-AAAA]`).
Con una serie de Universo Marvel no hace falta: sus fichas dicen qué originales recoge cada número.
"""
from dataclasses import dataclass

from .comicvine import ComicVineClient
from .i18n import _
from .identify import usa_refs
from .universomarvel import Entry, SeriesIssue, UniversoMarvelClient, UniversoMarvelError


@dataclass
class Volume:
    id: int
    name: str
    start_year: str
    publisher: str
    issues: str

    @property
    def label(self) -> str:
        details = [self.publisher, _("{issues} números").format(issues=self.issues) if self.issues else ""]
        year = f" ({self.start_year})" if self.start_year else ""
        return f"{self.name}{year} · " + " · ".join(d for d in details if d) if any(details) else f"{self.name}{year}"


def find_volumes(client: ComicVineClient, title: str) -> list[Volume]:
    """Series de ComicVine que se llaman como `title` (el título original, normalmente en inglés)."""
    if not title.strip():
        raise ValueError(_("Escribe el título original."))
    return [Volume(int(v["id"]), v.get("name") or "?", str(v.get("start_year") or ""),
                   (v.get("publisher") or {}).get("name") or "", str(v.get("count_of_issues") or ""))
            for v in client.search_volumes(title.strip(), limit=10)]


def content_years(client: ComicVineClient, volume_id: int, first: str, last: str = "") -> str:
    """Años de portada de los números `first` y `last` (o solo `first`): «1999» o «1999-2001»."""
    numbers = list(dict.fromkeys(n.strip() for n in (first, last) if n.strip()))
    if not numbers:
        raise ValueError(_("Indica al menos el número inicial."))
    years = []
    for number in numbers:
        for record in client.issues(volume_id, number)[:1]:
            date = record.get("cover_date") or ""
            if date[:4].isdigit():
                years.append(int(date[:4]))
    if not years:
        raise LookupError(_("ComicVine no tiene fecha de portada para esos números."))
    low, high = min(years), max(years)
    return str(low) if low == high else f"{low}-{high}"


def _span(years) -> str:
    low, high = min(years), max(years)
    return str(low) if low == high else f"{low}-{high}"


def series_numbers(client: UniversoMarvelClient, entry: Entry) -> list[SeriesIssue]:
    """Todo lo que compone la serie y tiene ficha, anuales y extras incluidos, en el orden en que se lista. Solo pide
    la página de la serie (o las de sus rangos, en las largas): ninguna ficha."""
    if entry.is_single_issue:
        issues = client.series_issues(entry)
    else:
        issues, subpages = client.listing(entry)
        if subpages and not issues:   # las series largas se reparten por rangos
            issues = [issue for sub in subpages for issue in client.listing(entry, sub)[0]]
    found = list({issue.page: issue for issue in issues if issue.page}.values())
    if not found:
        raise LookupError(_("Esa serie no lista números con ficha."))
    return found


def series_ends(issues: list[SeriesIssue]) -> tuple[int, int]:
    """Los puestos del primer y el último número que se proponen: los de la numeración principal (la del primer grupo
    que la tiene), sin anuales ni extras; si no hay números, el primero y el último de la lista."""
    numbered = [(int(issue.label), at) for at, issue in enumerate(issues) if issue.label.strip().isdigit()]
    if not numbered:
        return 0, len(issues) - 1
    group = issues[numbered[0][1]].group
    main = [pair for pair in numbered if issues[pair[1]].group == group]
    return min(main)[1], max(main)[1]


def marvel_years(client: UniversoMarvelClient, title: str, ends: list[SeriesIssue]) -> tuple[str, str]:
    """(años del contenido, años de la edición) mirando solo esos números (el primero y el último): los de los
    originales que recogen y los de su propia fecha. Una página de red por ficha no guardada."""
    content, edition = [], []
    for issue in {issue.page: issue for issue in ends}.values():
        ficha = client.ficha(issue.page)
        if ficha.year:
            edition.append(ficha.year)
        found = []
        for page, _text in usa_refs(ficha):
            try:
                year = client.ficha(page).year
            except UniversoMarvelError:
                continue
            if year:
                found.append(year)
        if not found:
            raise LookupError(_("La ficha del número {number} no dice los años de sus originales.").format(
                number=issue.label or title))
        content += found
    return _span(content), _span(edition) if edition else ""
