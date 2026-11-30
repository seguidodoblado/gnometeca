"""Lógica del panel propio de los catálogos (sin interfaz): qué se enseña de una colección y de una ficha de Universo
Marvel o de Tebeosfera."""
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from urllib.parse import urljoin

from . import tebeosfera as tb
from .gcd import SERIES_URL, GcdHit, GcdIndex, GcdStory, IssueDetails
from .i18n import _
from .identify import usa_refs
from .metaform import LABELS
from .personajes import resolve_character
from .tbficha import TbFicha, smart_title
from .universomarvel import BASE, Ficha, SeriesIssue, Subpage, split_ficha_title

CHUNK = 100   # una colección local más larga que esto se reparte en tramos: miles de botones no se manejan
LOCAL_SITES = ("Tebeosfera", "GCD")   # sus números salen del índice local: se conocen todos de antemano


@dataclass
class Collection:
    """La colección que se está recorriendo: lo que ya se ha cargado de ella."""
    site: str                                                     # «Universo Marvel» | «Tebeosfera»
    entry: object                                                 # la entrada del índice de esa web
    issues: list[SeriesIssue] = field(default_factory=list)      # los que lista su propia página (o el índice)
    subpages: list[Subpage] = field(default_factory=list)        # series largas: rangos de números
    range_page: str = ""                                          # el rango abierto
    range_issues: list[SeriesIssue] = field(default_factory=list)

    @property
    def listed(self) -> list[SeriesIssue]:
        """Los números a la vista."""
        return self.range_issues if self.range_page else self.issues

    @property
    def walkable(self) -> list[SeriesIssue]:
        """Por los que se pasa con «anterior» y «siguiente»: con los números en local se conocen todos de antemano."""
        return self.issues if self.site in LOCAL_SITES else self.listed

    def contains(self, page: str) -> bool:
        return any(issue.page == page for issue in (*self.issues, *self.range_issues))


@dataclass
class Line:
    text: str
    url: str = ""          # si es un enlace, que se abre en el navegador
    dim: bool = False


@dataclass
class Section:
    title: str
    lines: list[Line] = field(default_factory=list)
    characters: dict[str, list[str]] = field(default_factory=dict)   # grupo -> nombres: se enlazan los que tienen ficha
    character_links: dict[str, list[str]] = field(default_factory=dict)   # los enlaces que pone la web


@dataclass
class FichaView:
    """Lo que el panel enseña de una ficha, venga de la web que venga."""
    title: str
    heading: str = ""                                            # el título del cómic
    publisher: str = ""
    facts: list[str] = field(default_factory=list)
    cover_credit: str = ""
    sections: list[Section] = field(default_factory=list)
    originals: list[tuple[str, str]] = field(default_factory=list)   # (texto, ruta) de las fichas USA: una pestaña cada una
    character_index: list = field(default_factory=list)          # las fichas de personajes que existen


def main_tab_label(view: FichaView) -> str:
    """La pestaña del ejemplar: «Forum nº 1»; sin número (un especial), su editorial o, en último caso, su título."""
    number = split_ficha_title(view.title)[1]
    if not number:
        return view.publisher or view.title
    return " ".join(part for part in (view.publisher, f"nº {number}") if part)


def character_markup(names: Sequence[str], links: dict, index: list, escape) -> str:
    """Los nombres en marcado de Pango, todos pulsables: «pj:ruta|nombre» si tiene una sola ficha en Universo Marvel,
    «pj?:nombre» si hay varias donde elegir y «wiki:nombre» si no tiene ninguna (se busca en Wikipedia al pulsarlo)."""
    shown = []
    for name in names:
        target = resolve_character(name, links.get(name), index)
        if not target.pages:
            uri = f"wiki:{target.query}"
        elif len(target.pages) == 1:
            uri = f"pj:{target.pages[0].page}|{target.query}"
        else:
            uri = f"pj?:{target.query}"
        shown.append(f'<a href="{escape(uri)}">{escape(name)}</a>')
    return " · ".join(shown)


@dataclass
class GcdEntry:
    """Una serie de GCD como colección del panel."""
    series_id: int
    title: str

    @property
    def url(self) -> str:
        return SERIES_URL.format(self.series_id)


def gcd_page(issue_id: int) -> str:
    """La «ruta» de un número de GCD en el panel, que es también la de su ficha en comics.org."""
    return f"issue/{issue_id}/"


def gcd_issue_id(page: str) -> int:
    return int(page.strip("/").rsplit("/", 1)[-1])


def gcd_issues(numbers: Sequence[tuple[int, str]]) -> list[SeriesIssue]:
    return [SeriesIssue("", _("s/n") if number in ("", "[nn]") else number, gcd_page(issue_id))
            for issue_id, number in numbers]


@dataclass
class GcdSheet:
    """Todo lo que el índice local sabe de un número."""
    hit: GcdHit
    details: IssueDetails | None
    stories: list[GcdStory] = field(default_factory=list)


class GcdSource:
    """El índice local de GCD con la misma forma que los clientes de las otras webs: no pide nada a la red."""

    def __init__(self, index: GcdIndex):
        self.index = index

    def ficha(self, page: str) -> GcdSheet:
        issue_id = gcd_issue_id(page)
        hit = self.index.issue_by_id(issue_id) if self.index.is_ready() else None
        if hit is None:
            raise LookupError(_("Ese número no está en tu índice de GCD."))
        return GcdSheet(hit, self.index.issue_details(issue_id), self.index.stories(issue_id))


def gcd_view(sheet: GcdSheet) -> FichaView:
    hit, details = sheet.hit, sheet.details
    title = f"{hit.series} #{hit.number}" if hit.number not in ("", "[nn]") else hit.series
    publisher = " · ".join(dict.fromkeys(_present([hit.brand, hit.publisher])))
    facts = []
    if details is not None:
        date = "-".join(part.zfill(2) for part in details.date if part)
        facts = _present([date, _labelled(_("A la venta"), details.on_sale), _labelled(_("Precio"), details.price),
                          _("Código de barras: {outcome_barcode}").format(outcome_barcode=details.barcode)
                          if details.barcode else "", f"ISBN {details.isbn}" if details.isbn else ""])
    elif hit.date:
        facts = [hit.date.removesuffix("-00").removesuffix("-00")]
    facts += _present([_labelled(_("Serie"), f"{hit.series} ({hit.years})" if hit.years else ""),
                       _labelled(_("País"), hit.country.upper())])
    roles = (("script", _("Guion")), ("pencils", _("Lápiz")), ("inks", _("Tinta")), ("colors", _("Color")),
             ("letters", _("Rotulación")), ("translator", _("Traducción")), ("editing", _("Edición")))
    sections = []
    position = 0
    for story in sheet.stories:
        position += not story.is_cover
        heading = _("Portada") if story.is_cover else story.title or _("Historia {position}").format(position=position)
        lines = [Line(f"{label}: {story.credits[role]}") for role, label in roles if story.credits.get(role)]
        if story.inherited:
            lines.append(Line(_("Créditos de la historia original que reimprime."), dim=True))
        lines += [Line(text) for text in _present([_labelled(_("Género"), story.genre),
                                                   _labelled(_("Personajes"), story.characters)])]
        if story.synopsis:
            lines.append(Line(story.synopsis, dim=True))
        sections.append(Section(heading, lines))
    if not sections:
        sections.append(Section(_("Historias y créditos"), [Line(_(
            "GCD no tiene anotadas las historias ni los créditos de este número."), dim=True)]))
    return FichaView(title, hit.title, publisher, facts, "", sections)


def failure_kind(error: BaseException) -> str:
    """«missing» si la web dice que la página no existe, «timeout» si no respondió a tiempo y «» en lo demás."""
    cause = error.__cause__ or error
    if getattr(cause, "code", None) == 404:
        return "missing"
    reason = getattr(cause, "reason", cause)
    return "timeout" if isinstance(reason, TimeoutError) else ""


def tebeosfera_issues(issues: Sequence[tb.Issue]) -> list[SeriesIssue]:
    """Los números del índice de Tebeosfera, como los pinta el panel («variante_2» -> «variante 2»)."""
    return [SeriesIssue("", issue.label.replace("_", " "), issue.page) for issue in issues]


def chunks(issues: Sequence[SeriesIssue], size: int = CHUNK) -> tuple[list[Subpage], dict[str, list[SeriesIssue]]]:
    """Los tramos de una colección larga: sus botones («1 – 100») y los números de cada uno. Nada si cabe entera."""
    if len(issues) <= size:
        return [], {}
    subpages, found = [], {}
    for at in range(0, len(issues), size):
        part = list(issues[at:at + size])
        key = f"tramo:{at}"
        subpages.append(Subpage(f"{part[0].label} – {part[-1].label}", key))
        found[key] = part
    return subpages, found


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


def _present(lines: Sequence[str]) -> list[str]:
    return [line for line in lines if line]


def _labelled(label: str, value: str) -> str:
    return f"{label}: {value}" if value else ""


def story_heading(story, position: int) -> str:
    """«Título (22 págs.)»; sin título en la web, el número de orden."""
    title = story.title or _("Historia {position}").format(position=position)
    return f"{title} ({story.pages})" if story.pages else title


# en las fichas USA el lector deja el precio y el editor pegados al formato: «Grapa, 1.00 $, Editor, Sid Jacobson»
_USA_FORMAT = re.compile(r"^(?P<format>.*?),\s*(?P<price>[\d.,]+\s*[$¢])(?:,\s*Editor,\s*(?P<editor>.+))?$")


def marvel_view(ficha: Ficha) -> FichaView:
    mixed = _USA_FORMAT.match(ficha.format)
    kind, price, editor = (mixed["format"], mixed["price"], mixed["editor"] or "") if mixed else (
        ficha.format, ficha.price_text, "")
    facts = _present([ficha.date_text, _("{pages} págs.").format(pages=ficha.pages) if ficha.pages else "",
                      price, ficha.color, kind, ficha.size, _labelled(_("Edición"), editor), f"ISBN {ficha.isbn}" if ficha.isbn else "",
                      _("Código de barras: {outcome_barcode}").format(outcome_barcode=ficha.barcode)
                      if ficha.barcode else ""])
    sections = []
    for position, story in enumerate(ficha.stories, 1):
        lines = [Line(f"{role}: {names}") for role, names in story.credits.items()]
        lines += [Line(ref.text, url=urljoin(BASE, ref.page)) for ref in story.usa]   # las fichas USA
        lines += [Line(_("Publicado en España: {name}").format(name=name or page), url=urljoin(BASE, page))
                  for page, name in zip(story.spanish, story.spanish_names, strict=False)]
        if story.synopsis:
            lines.append(Line(story.synopsis, dim=True))
        sections.append(Section(story_heading(story, position), lines, story.characters, story.character_links))
    if ficha.comments:
        sections.append(Section(_("Comentarios de la edición"), [Line(f"• {c}") for c in ficha.comments]))
    return FichaView(ficha.title, ficha.comic_title, ficha.publisher, facts,
                     _("Portada: {names}").format(names=ficha.cover_credits) if ficha.cover_credits else "", sections,
                     [(text, page) for page, text in usa_refs(ficha)])


def tebeosfera_view(ficha: TbFicha) -> FichaView:
    name = ficha.series or smart_title(ficha.collection_title)
    title = f"{name} #{ficha.number}" if ficha.number else name
    if ficha.number and ficha.count:
        title = _("{title} (de {count})").format(title=title, count=ficha.count)
    publisher = " · ".join(dict.fromkeys(_present([ficha.imprint, ficha.publisher, ficha.group])))
    pages = ficha.pages_text or (_("{pages} págs.").format(pages=ficha.pages) if ficha.pages else "")
    facts = _present([ficha.date_label, pages, ficha.price_label, ficha.color_text, ficha.format, ficha.size,
                      ficha.edition, _labelled(_("Origen"), ficha.origin), ficha.language_text,
                      _labelled(_("Impresión"), ficha.printing), _labelled(_("Distribución"), ficha.distributor),
                      ficha.city, f"ISBN {ficha.isbn}" if ficha.isbn else "",
                      _("Código de barras: {outcome_barcode}").format(outcome_barcode=ficha.gtin) if ficha.gtin else "",
                      f"ISSN {ficha.issn}" if ficha.issn else "",
                      _labelled(_("Depósito legal"), ficha.legal_deposit)])
    credits = [Line(f"{LABELS.get(key, key)}: {names}") for key, names in ficha.credits.items() if names]
    credits += [Line(f"{role}: {names}") for role, names in ficha.other_credits.items() if names]
    groups = ((_("Créditos"), credits),
              (_("Géneros"), [Line(", ".join(ficha.genres))] if ficha.genres else []),
              (_("Sagas"), [Line(", ".join(ficha.sagas))] if ficha.sagas else []),
              (_("Ediciones relacionadas"), [Line(f"• {text}") for text in ficha.related]),
              (_("Comentarios de la edición"), [Line(text) for text in ficha.comments]))
    return FichaView(title, ficha.issue_title, publisher, facts, "",
                     [Section(heading, lines) for heading, lines in groups if lines])
