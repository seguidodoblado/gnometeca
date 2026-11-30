"""Lógica del panel propio de Universo Marvel (sin interfaz): qué se enseña de una colección y de una ficha."""
from collections.abc import Sequence
from dataclasses import dataclass, field

from .i18n import _
from .universomarvel import Entry, Ficha, SeriesIssue, Story, Subpage


@dataclass
class Collection:
    """La colección que se está recorriendo: lo que ya se ha cargado de ella."""
    entry: Entry
    issues: list[SeriesIssue] = field(default_factory=list)      # los que lista su propia página
    subpages: list[Subpage] = field(default_factory=list)        # series largas: rangos de números
    range_page: str = ""                                          # el rango abierto
    range_issues: list[SeriesIssue] = field(default_factory=list)

    @property
    def listed(self) -> list[SeriesIssue]:
        return self.range_issues if self.range_page else self.issues


def grouped(issues: Sequence[SeriesIssue]) -> list[tuple[str, list[SeriesIssue]]]:
    """Los números por la tabla de la página a la que pertenecen, en el orden de la web."""
    groups: list[tuple[str, list[SeriesIssue]]] = []
    for issue in issues:
        if not groups or groups[-1][0] != issue.group:
            groups.append((issue.group, []))
        groups[-1][1].append(issue)
    return groups


def neighbours(issues: Sequence[SeriesIssue], page: str) -> tuple[SeriesIssue | None, SeriesIssue | None]:
    """(anterior, siguiente) de la ficha `page` en la lista de la colección; nada si no está en ella."""
    pages = list(dict.fromkeys(issue.page for issue in issues))
    if page not in pages:
        return None, None
    by_page = {issue.page: issue for issue in issues}
    at = pages.index(page)
    return (by_page[pages[at - 1]] if at else None,
            by_page[pages[at + 1]] if at + 1 < len(pages) else None)


def ficha_facts(ficha: Ficha) -> list[str]:
    """Los datos del ejemplar, una línea cada uno y solo los que la ficha trae."""
    facts = [ficha.date_text,
             _("{pages} págs.").format(pages=ficha.pages) if ficha.pages else "",
             ficha.price_text, ficha.color, ficha.format, ficha.size,
             f"ISBN {ficha.isbn}" if ficha.isbn else "",
             _("Código de barras: {outcome_barcode}").format(outcome_barcode=ficha.barcode) if ficha.barcode else ""]
    return [fact for fact in facts if fact]


def story_heading(story: Story, position: int) -> str:
    """«Título (22 págs.)»; sin título en la web, el número de orden."""
    title = story.title or _("Historia {position}").format(position=position)
    return f"{title} ({story.pages})" if story.pages else title
