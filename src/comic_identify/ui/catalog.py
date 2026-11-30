"""Panel propio de los catálogos (Universo Marvel y Tebeosfera): la colección (sus números) y la ficha de un número,
sin navegar por sus webs."""
from threading import Lock, Thread
from urllib.parse import urljoin

from .. import tebeosfera as tb
from ..catalogview import (
    Collection,
    FichaView,
    chunks,
    grouped,
    main_tab_label,
    marvel_view,
    neighbours,
    tebeosfera_issues,
    tebeosfera_view,
)
from ..i18n import _
from ..identify import (
    Candidate,
    alternative_candidate,
    page_candidate,
    tebeosfera_alternative,
    tebeosfera_entry,
    tebeosfera_page_candidate,
)
from ..settings import TEBEOSFERA_DB, UNIVERSOMARVEL_DB
from ..universomarvel import (
    BASE,
    Entry,
    SeriesIssue,
    Subpage,
    UniversoMarvelClient,
    UniversoMarvelError,
    UniversoMarvelIndex,
)
from .constants import SOURCE_STYLES
from .widgets import Gdk, GLib, Gtk, Pango, icon_button, later, webkit_available

SITES = {"Universo Marvel": BASE, "Tebeosfera": tb.BASE}
ERRORS = (UniversoMarvelError, tb.TebeosferaError, OSError)

COVER_SIZE = (170, 260)


def candidate_entry(candidate: Candidate):
    """La entrada del índice de la que sale un candidato de colección."""
    if candidate.source == "Tebeosfera":
        return tebeosfera_entry(candidate)
    return Entry(candidate.extra.get("index_publisher", ""), candidate.extra.get("section", ""),
                 candidate.title, candidate.extra["page"])


def new_client(site: str):
    if site == "Tebeosfera":
        return tb.TebeosferaClient(tb.TebeosferaIndex(TEBEOSFERA_DB))
    return UniversoMarvelClient(UniversoMarvelIndex(UNIVERSOMARVEL_DB))


class CatalogPanelMixin:
    def _catalog_view(self):
        """La página del panel: una barra de navegación fija y, debajo, la colección o la ficha."""
        self._cat_collection: Collection | None = None
        self._cat_site = "Universo Marvel"
        self._cat_page = ""          # la ficha a la vista; vacío si se ve la colección
        self._cat_title = ""         # su título, para usarla
        self._cat_load = 0           # descarta la respuesta si el panel ya enseña otra cosa
        self._cat_clients: dict = {}
        self._cat_lock = Lock()      # de una en una: así se respetan las pausas entre peticiones
        view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.cat_back = icon_button(("go-previous-symbolic",), _("Colección"), tooltip_text=_("Volver a los números"))
        self.cat_back.connect("clicked", lambda _b: self._cat_show_collection())
        self.cat_previous = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Número anterior"))
        self.cat_next = Gtk.Button(icon_name="go-next-symbolic", tooltip_text=_("Número siguiente"))
        for button, step in ((self.cat_previous, 0), (self.cat_next, 1)):
            button.connect("clicked", lambda _b, s=step: self._cat_step(s))
        steps = Gtk.Box(spacing=6, hexpand=True, halign=Gtk.Align.END)
        steps.append(self.cat_previous)
        steps.append(self.cat_next)
        self.cat_bar = Gtk.Box(spacing=6)
        self.cat_bar.append(self.cat_back)
        self.cat_bar.append(steps)
        self.cat_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._cat_tab_buttons: dict[str, Gtk.ToggleButton] = {}   # ruta de la ficha -> su pestaña
        self.cat_tabs = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER, visible=False,
                                           propagate_natural_height=True)   # con muchos originales, se desplazan
        view.append(self.cat_bar)
        view.append(self.cat_tabs)
        view.append(self.cat_scroll)
        view.append(Gtk.Separator())
        self.cat_credits = {site: self._attribution(site, url) for site, url in SITES.items()}
        for credit in self.cat_credits.values():   # fija al pie: la fuente se ve siempre, sin desplazarse
            view.append(credit)
        return view

    def _attribution(self, source: str, url: str):
        """De quién son los datos: el icono de su web y su etiqueta de color, con un enlace a ella."""
        host, css_class = SOURCE_STYLES[source]
        content = Gtk.Box(spacing=8)
        content.append(Gtk.Label(label=_("Datos e imagen de")))
        content.append(self._icon(host, 20))
        content.append(Gtk.Label(label=source, valign=Gtk.Align.CENTER, css_classes=["source-chip", css_class]))
        return Gtk.LinkButton(uri=url, child=content, halign=Gtk.Align.CENTER, tooltip_text=url)

    # ---- Carga ------------------------------------------------------------------------
    def _cat_fetch(self, site: str, work, done, url: str):
        """Hace `work(cliente)` en segundo plano y pasa el resultado a `done`; si falla, lo dice en el panel."""
        self._cat_load += 1
        load = self._cat_load
        self._cat_message(_("Consultando {site}…").format(site=site))

        def run():
            try:
                with self._cat_lock:
                    if site not in self._cat_clients:
                        self._cat_clients[site] = new_client(site)
                    result = work(self._cat_clients[site])
            except ERRORS as error:
                later(self._cat_failed, load, site, str(error), url,
                      lambda: self._cat_fetch(site, work, done, url))
            else:
                later(lambda: load == self._cat_load and done(result))
        Thread(target=run, daemon=True).start()

    def _cat_message(self, text: str, *buttons):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=24, margin_start=8, margin_end=8)
        box.append(Gtk.Label(label=text, wrap=True, max_width_chars=40, css_classes=["dim-label"]))
        for button in buttons:
            button.set_halign(Gtk.Align.CENTER)
            box.append(button)
        self.cat_scroll.set_child(box)

    def _cat_web_button(self, url: str):
        button = Gtk.Button(label=_("Ver la web"), halign=Gtk.Align.CENTER)
        button.connect("clicked", lambda _b: self._show_web(url, _("Ficha de {candidate_source}").format(
            candidate_source=self._cat_site)))
        return button

    def _cat_failed(self, load: int, site: str, problem: str, url: str, retry):
        if load != self._cat_load:
            return
        again = Gtk.Button(label=_("Reintentar"))
        again.connect("clicked", lambda _b: retry())
        buttons = [again]
        if webkit_available():   # si el lector no entiende la página, queda la web
            buttons.append(self._cat_web_button(url))
        self._cat_message(_("No se pudo consultar {site}: {error}").format(site=site, error=problem), *buttons)

    # ---- La colección ------------------------------------------------------------------
    def _show_catalog_series(self, series: Candidate):
        site, entry = series.source, candidate_entry(series)
        self._cat_site = site
        self._cat_open(entry.title, entry.url)
        current = self._cat_collection
        if current is not None and current.site == site and current.entry.url == entry.url:
            self._cat_show_collection()
            return
        self._cat_collection, self._cat_page = None, ""
        self.cat_bar.set_visible(False)
        self._cat_set_tabs([])

        def work(client):
            if site == "Tebeosfera":   # los números ya están en el índice local: no se pide nada a la web
                issues = tebeosfera_issues(client.issues(entry))
                return issues, chunks(issues)[0]
            return client.listing(entry)
        self._cat_fetch(site, work, lambda found: self._cat_loaded(site, entry, *found), entry.url)

    def _cat_open(self, title: str, url: str):
        self._open_preview(title, url, "catalog")
        for site, credit in self.cat_credits.items():
            credit.set_visible(site == self._cat_site)
        self.use_ficha.set_visible(False)

    def _cat_loaded(self, site: str, entry, issues: list[SeriesIssue], subpages: list[Subpage]):
        self._cat_collection = Collection(site, entry, issues, subpages)
        if site == "Tebeosfera" and subpages:   # colección larga: se abre por su primer tramo
            self._cat_open_range(self._cat_collection, subpages[0])
        else:
            self._cat_show_collection()

    def _cat_open_range(self, collection: Collection, sub: Subpage):
        def done(issues):
            collection.range_page, collection.range_issues = sub.page, issues
            self._cat_show_collection()
        if collection.site == "Tebeosfera":
            self._cat_page = ""
            done(chunks(collection.issues)[1][sub.page])
            return
        self._cat_fetch(collection.site, lambda client: client.listing(collection.entry, sub)[0], done,
                        urljoin(BASE, sub.page))

    def _cat_show_collection(self):
        collection = self._cat_collection
        if collection is None:
            return
        self._cat_load += 1   # una ficha aún en camino ya no se enseña
        self._cat_site = collection.site
        current, self._cat_page = self._cat_page, ""
        if current and collection.site == "Tebeosfera":   # volver al tramo del número que se estaba viendo
            for key, part in chunks(collection.issues)[1].items():
                if any(issue.page == current for issue in part):
                    collection.range_page, collection.range_issues = key, part
        self._cat_open(collection.entry.title, collection.entry.url)
        self.cat_bar.set_visible(False)
        self._cat_set_tabs([])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=4, margin_end=10)
        if collection.subpages:
            ranges = self._cat_flow()
            for sub in collection.subpages:
                button = Gtk.Button(label=sub.label)
                if sub.page == collection.range_page:
                    button.add_css_class("suggested-action")
                button.connect("clicked", lambda _b, s=sub: self._cat_open_range(collection, s))
                ranges.append(button)
            box.append(ranges)
            box.append(Gtk.Separator())
        # una colección de Tebeosfera repartida en tramos no enseña nada hasta abrir uno
        listed = collection.listed if collection.range_page or not (
            collection.site == "Tebeosfera" and collection.subpages) else []
        for title, issues in grouped(listed):
            if title:
                box.append(Gtk.Label(label=title, xalign=0, wrap=True, css_classes=["heading"]))
            flow = self._cat_flow()
            for issue in issues:
                button = Gtk.Button(label=issue.label)
                if issue.page == current:   # el que se estaba viendo
                    button.add_css_class("suggested-action")
                button.connect("clicked", lambda _b, i=issue: self._cat_show_issue(i.page))
                flow.append(button)
            box.append(flow)
        if not listed:
            if collection.subpages and not collection.range_page:
                box.append(Gtk.Label(label=_("Elige un rango de números."), xalign=0, wrap=True,
                                     css_classes=["dim-label"]))
            else:
                box.append(Gtk.Label(label=_("No hay números de esta colección: prueba a escribir uno en «Nº»."),
                                     xalign=0, wrap=True, max_width_chars=40, css_classes=["dim-label"]))
                if webkit_available():
                    box.append(self._cat_web_button(collection.entry.url))
        self.cat_scroll.set_child(box)

    @staticmethod
    def _cat_flow():
        return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=20, column_spacing=4,
                           row_spacing=4, valign=Gtk.Align.START, halign=Gtk.Align.FILL)

    # ---- La ficha de un número -------------------------------------------------------------
    def _show_catalog_ficha(self, candidate: Candidate):
        """La ficha del resultado elegido; la colección se conserva solo si esa ficha es una de las suyas."""
        site, page = candidate.source, candidate.extra["page"]
        collection = self._cat_collection
        if collection is not None and not (collection.site == site and collection.contains(page)):
            self._cat_collection = None
        self._cat_site = site
        self._cat_show_issue(page)

    def _cat_show_issue(self, page: str):
        self._cat_page, self._cat_title = page, ""
        self._cat_set_tabs([])
        self._cat_load_ficha(page)
        self._cat_update_bar()

    def _cat_load_ficha(self, page: str):
        """Carga en el panel la ficha del número elegido o la de uno de sus originales (otra pestaña)."""
        site = self._cat_site
        url = urljoin(SITES[site], page)
        self._cat_open(_("Ficha de {candidate_source}").format(candidate_source=site), url)

        def work(client):
            ficha = client.ficha(page)
            try:
                cover = client.cover(ficha.cover_image) if ficha.cover_image else None
            except ERRORS:
                cover = None   # sin portada la ficha vale igual
            return (tebeosfera_view if site == "Tebeosfera" else marvel_view)(ficha), cover
        self._cat_fetch(site, work, lambda result: self._cat_draw_ficha(page, *result), url)

    # ---- Pestañas de los originales -------------------------------------------------------
    def _cat_set_tabs(self, tabs: list[tuple[str, str]]):
        """Las pestañas (texto, ruta): la primera, el número que se está viendo; las demás, sus originales. Cada una se
        pide a la web solo al abrirla. Con una sola no hay nada que elegir y no se enseñan."""
        self._cat_tab_buttons = {}
        row = Gtk.Box(css_classes=["linked"])
        first = None
        for text, page in tabs if len(tabs) > 1 else []:
            button = Gtk.ToggleButton(label=text, active=first is None)
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("clicked", lambda _b, p=page: self._cat_load_ficha(p))
            self._cat_tab_buttons[page] = button
            row.append(button)
        self.cat_tabs.set_child(row)
        self.cat_tabs.set_visible(bool(self._cat_tab_buttons))

    def _cat_follow_link(self, url: str) -> bool:
        """Un enlace a un original que tiene pestaña la abre; los demás van al navegador."""
        for page, button in self._cat_tab_buttons.items():
            if urljoin(SITES[self._cat_site], page) == url:
                button.set_active(True)
                self._cat_load_ficha(page)
                return True
        return False

    def _cat_update_bar(self):
        collection = self._cat_collection
        self.cat_bar.set_visible(collection is not None)
        previous, following = neighbours(collection.walkable, self._cat_page) if collection else (None, None)
        self.cat_previous.set_sensitive(previous is not None)
        self.cat_next.set_sensitive(following is not None)

    def _cat_step(self, direction: int):
        if self._cat_collection is None:
            return
        issue = neighbours(self._cat_collection.walkable, self._cat_page)[direction]
        if issue is not None:
            self._cat_show_issue(issue.page)

    def _cat_draw_ficha(self, page: str, view: FichaView, cover: bytes | None):
        self.preview_title.set_text(view.title)
        main = page == self._cat_page   # no la pestaña de un original
        if main:
            self._cat_title = view.title
            if not self._cat_tab_buttons and view.originals:
                self._cat_set_tabs([(main_tab_label(view), page), *view.originals])
        chosen = self.selected is not None and self.selected.extra.get("SpanishPage") == page
        self.use_ficha.set_visible(main and not chosen)   # los metadatos son los del ejemplar, no los del original
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=4, margin_end=10)
        top = Gtk.Box(spacing=12)
        if cover:
            try:
                picture = Gtk.Picture(paintable=Gdk.Texture.new_from_bytes(GLib.Bytes.new(cover)),
                                      content_fit=Gtk.ContentFit.CONTAIN, valign=Gtk.Align.START, can_shrink=True)
                picture.set_size_request(*COVER_SIZE)
                frame = Gtk.Box(hexpand=False, valign=Gtk.Align.START)
                frame.append(picture)
                top.append(frame)
            except GLib.Error:
                pass
        facts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        for text, css in ((view.heading, "heading"), (view.publisher, ""), *((fact, "") for fact in view.facts),
                          (view.cover_credit, "dim-label")):
            if text:
                facts.append(self._cat_text(text, css))
        top.append(facts)
        box.append(top)
        for section in view.sections:
            box.append(Gtk.Separator())
            box.append(self._cat_text(section.title, "heading"))
            for line in section.lines:
                label = self._cat_text(line.text, "dim-label" if line.dim else "")
                if line.url:   # se abre en tu navegador
                    url = GLib.markup_escape_text(line.url)
                    arrow = "→" if any(urljoin(SITES[self._cat_site], p) == line.url
                                       for p in self._cat_tab_buttons) else "↗"
                    label.set_markup(f'<a href="{url}" title="{url}">{GLib.markup_escape_text(line.text)} {arrow}</a>')
                    label.connect("activate-link", lambda _l, uri: self._cat_follow_link(uri))
                box.append(label)
        self.cat_scroll.set_child(box)

    @staticmethod
    def _cat_text(text: str, css: str = ""):
        return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True,
                         max_width_chars=40, css_classes=[css] if css else [])

    def _use_catalog_ficha(self):
        """La ficha que se ve pasa a ser el resultado elegido, con todos sus datos."""
        page, title, collection = self._cat_page, self._cat_title, self._cat_collection
        if not page or not title:
            return
        if self._cat_site == "Tebeosfera":
            if collection is not None:   # con la editorial de su colección
                label = next((i.label for i in collection.issues if i.page == page), "")
                stub = tebeosfera_alternative(collection.entry, tb.Issue(label, page))
            else:
                stub = tebeosfera_page_candidate(title, page)
        elif collection is not None:
            stub = alternative_candidate(collection.entry, SeriesIssue("", title, page))
        else:
            stub = page_candidate(title, page)
        self.use_ficha.set_visible(False)
        self.results.unselect_all()
        self.selected = stub
        self._resolve_catalog(stub)
