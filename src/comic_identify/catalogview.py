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
    label: str = ""        # su celda en la tabla; sin etiqueta, el texto ocupa la fila entera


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
    facts: list[tuple[str, str]] = field(default_factory=list)   # (etiqueta, valor)
    cover_credit: str = ""                                       # quién firma la portada, solo los nombres
    sections: list[Section] = field(default_factory=list)
    originals: list[tuple[str, str]] = field(default_factory=list)   # (texto, ruta) de las fichas USA: una pestaña cada una
    character_index: list = field(default_factory=list)          # las fichas de personajes que existen


def main_tab_label(view: FichaView) -> str:
    """La pestaña del ejemplar: «Forum nº 1»; sin número (un especial), su editorial o, en último caso, su título."""
    number = split_ficha_title(view.title)[1]
    if not number:
        return view.publisher or view.title
    return " ".join(part for part in (view.publisher, f"nº {number}") if part)


def group_originals(originals: Sequence[tuple[str, str]]) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """Los originales (texto, ruta) agrupados por serie, en el orden en que aparece cada una: [(serie, [(«#16», texto
    entero, ruta)])]. Los que no llevan número (una novela gráfica) van al final, en un grupo sin nombre, enteros."""
    series: dict[str, list[tuple[str, str, str]]] = {}
    loose: list[tuple[str, str, str]] = []
    for text, page in originals:
        name, mark, number = text.rpartition(" #")
        if mark and name and number:
            # «Cloak and Dagger» y «Cloak And Dagger» son la misma serie
            same = next((known for known in series if known.casefold() == name.casefold()), name)
            series.setdefault(same, []).append((f"#{number}", text, page))
        else:
            loose.append((text, text, page))
    return [*series.items(), *([("", loose)] if loose else [])]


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
        facts = [(_("Fecha"), date), (_("A la venta"), details.on_sale), (_("Precio"), details.price),
                 (_("Código de barras"), details.barcode), ("ISBN", details.isbn)]
    elif hit.date:
        facts = [(_("Fecha"), hit.date.removesuffix("-00").removesuffix("-00"))]
    facts = _filled([*facts, (_("Serie"), f"{hit.series} ({hit.years})" if hit.years else hit.series),
                     (_("País"), hit.country.upper())])
    roles = (("script", _("Guion")), ("pencils", _("Lápiz")), ("inks", _("Tinta")), ("colors", _("Color")),
             ("letters", _("Rotulación")), ("translator", _("Traducción")), ("editing", _("Edición")))
    sections = []
    position = 0
    for story in sheet.stories:
        position += not story.is_cover
        heading = _("Portada") if story.is_cover else story.title or _("Historia {position}").format(position=position)
        lines = [Line(story.credits[role], label=label) for role, label in roles if story.credits.get(role)]
        if story.inherited:
            lines.append(Line(_("Créditos de la historia original que reimprime."), dim=True))
        lines += [Line(value, label=label) for label, value in _filled(
            [(_("Género"), story.genre), (_("Personajes"), story.characters)])]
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


def _filled(facts: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(label, value) for label, value in facts if value]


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
    facts = _filled([(_("Fecha"), ficha.date_text), (_("Páginas"), str(ficha.pages or "")), (_("Precio"), price),
                     (_("Color"), ficha.color), (_("Formato"), kind), (_("Tamaño"), ficha.size), (_("Edición"), editor),
                     ("ISBN", ficha.isbn), (_("Código de barras"), ficha.barcode)])
    sections = []
    for position, story in enumerate(ficha.stories, 1):
        lines = [Line(names, label=role) for role, names in story.credits.items()]
        lines += [Line(ref.text, url=urljoin(BASE, ref.page), label=_("Original"))
                  for ref in story.usa]   # las fichas USA
        lines += [Line(name or page, url=urljoin(BASE, page), label=_("En España"))
                  for page, name in zip(story.spanish, story.spanish_names, strict=False)]
        if story.synopsis:
            lines.append(Line(story.synopsis, dim=True))
        sections.append(Section(story_heading(story, position), lines, story.characters, story.character_links))
    if ficha.comments:
        sections.append(Section(_("Comentarios de la edición"), [Line(comment) for comment in ficha.comments]))
    return FichaView(ficha.title, ficha.comic_title, ficha.publisher, facts,
                     ficha.cover_credits, sections,
                     [(text, page) for page, text in usa_refs(ficha)])


def tebeosfera_view(ficha: TbFicha) -> FichaView:
    name = ficha.series or smart_title(ficha.collection_title)
    title = f"{name} #{ficha.number}" if ficha.number else name
    if ficha.number and ficha.count:
        title = _("{title} (de {count})").format(title=title, count=ficha.count)
    publisher = " · ".join(dict.fromkeys(_present([ficha.imprint, ficha.publisher, ficha.group])))
    pages = ficha.pages_text or str(ficha.pages or "")
    # junto a la portada, solo lo principal (como en Universo Marvel); Tebeosfera da mucho más y haría una tabla
    # larguísima y estrecha: el resto va en su propia tabla, a todo el ancho
    facts = _filled([(_("Fecha"), ficha.date_label), (_("Páginas"), pages), (_("Precio"), ficha.price_label),
                     (_("Color"), ficha.color_text), (_("Formato"), ficha.format)])
    edition = [Line(value, label=label) for label, value in _filled(
        [(_("Tamaño"), ficha.size), (_("Edición"), ficha.edition), (_("Origen"), ficha.origin),
         (_("Idioma"), ficha.language_text), (_("Impresión"), ficha.printing),
         (_("Distribución"), ficha.distributor), (_("Ciudad"), ficha.city), ("ISBN", ficha.isbn),
         (_("Código de barras"), ficha.gtin), ("ISSN", ficha.issn), (_("Depósito legal"), ficha.legal_deposit)])]
    credits = [Line(names, label=LABELS.get(key, key)) for key, names in ficha.credits.items()
               if names and key != "CoverArtist"]   # quién firma la portada va junto a ella
    credits += [Line(names, label=role) for role, names in ficha.other_credits.items() if names]
    groups = ((_("Créditos"), credits),
              (_("Datos de la edición"), edition),
              (_("Géneros"), [Line(", ".join(ficha.genres))] if ficha.genres else []),
              (_("Sagas"), [Line(", ".join(ficha.sagas))] if ficha.sagas else []),
              (_("Ediciones relacionadas"), [Line(text) for text in ficha.related]),
              (_("Comentarios de la edición"), [Line(text) for text in ficha.comments]))
    return FichaView(title, ficha.issue_title, publisher, facts, ficha.credits.get("CoverArtist", ""),
                     [Section(heading, lines) for heading, lines in groups if lines])
