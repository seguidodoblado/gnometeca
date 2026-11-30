"""Panel propio de Universo Marvel: la colección (sus números) y la ficha de un número, sin navegar por la web."""
from threading import Lock, Thread
from urllib.parse import urljoin

from ..i18n import _
from ..identify import Candidate, alternative_candidate, page_candidate
from ..marvelview import Collection, ficha_facts, grouped, neighbours, story_heading
from ..settings import UNIVERSOMARVEL_DB
from ..universomarvel import (
    BASE,
    Entry,
    Ficha,
    SeriesIssue,
    Subpage,
    UniversoMarvelClient,
    UniversoMarvelError,
    UniversoMarvelIndex,
)
from .widgets import Gdk, GLib, Gtk, Pango, icon_button, later, webkit_available

COVER_SIZE = (170, 260)


def candidate_entry(candidate: Candidate) -> Entry:
    """La entrada del índice de la que sale un candidato de Universo Marvel (colección o ficha)."""
    return Entry(candidate.extra.get("index_publisher", ""), candidate.extra.get("section", ""),
                 candidate.title, candidate.extra["page"])


class MarvelPanelMixin:
    def _marvel_view(self):
        """La página del panel: una barra de navegación fija y, debajo, la colección o la ficha."""
        self._um_collection: Collection | None = None
        self._um_page = ""          # la ficha a la vista; vacío si se ve la colección
        self._um_ficha: Ficha | None = None
        self._um_load = 0           # descarta la respuesta si el panel ya enseña otra cosa
        self._um_client = None
        self._um_lock = Lock()      # de una en una: así se respetan las pausas entre peticiones
        view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.um_back = icon_button(("go-previous-symbolic",), _("Colección"), tooltip_text=_("Volver a los números"))
        self.um_back.connect("clicked", lambda _b: self._um_show_collection())
        self.um_previous = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Número anterior"))
        self.um_next = Gtk.Button(icon_name="go-next-symbolic", tooltip_text=_("Número siguiente"))
        for button, step in ((self.um_previous, 0), (self.um_next, 1)):
            button.connect("clicked", lambda _b, s=step: self._um_step(s))
        steps = Gtk.Box(spacing=6, hexpand=True, halign=Gtk.Align.END)
        steps.append(self.um_previous)
        steps.append(self.um_next)
        self.um_bar = Gtk.Box(spacing=6)
        self.um_bar.append(self.um_back)
        self.um_bar.append(steps)
        self.um_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        view.append(self.um_bar)
        view.append(self.um_scroll)
        return view

    # ---- Carga ------------------------------------------------------------------------
    def _um_fetch(self, work, done, url: str):
        """Hace `work(cliente)` en segundo plano y pasa el resultado a `done`; si falla, lo dice en el panel."""
        self._um_load += 1
        load = self._um_load
        self._um_message(_("Consultando Universo Marvel…"))

        def run():
            try:
                with self._um_lock:
                    if self._um_client is None:
                        self._um_client = UniversoMarvelClient(UniversoMarvelIndex(UNIVERSOMARVEL_DB))
                    result = work(self._um_client)
            except (UniversoMarvelError, OSError) as error:
                later(self._um_failed, load, str(error), url, lambda: self._um_fetch(work, done, url))
            else:
                later(lambda: load == self._um_load and done(result))
        Thread(target=run, daemon=True).start()

    def _um_message(self, text: str, *buttons):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=24, margin_start=8, margin_end=8)
        box.append(Gtk.Label(label=text, wrap=True, max_width_chars=40, css_classes=["dim-label"]))
        for button in buttons:
            button.set_halign(Gtk.Align.CENTER)
            box.append(button)
        self.um_scroll.set_child(box)

    def _um_failed(self, load: int, problem: str, url: str, retry):
        if load != self._um_load:
            return
        again = Gtk.Button(label=_("Reintentar"))
        again.connect("clicked", lambda _b: retry())
        buttons = [again]
        if webkit_available():   # si el lector no entiende la página, queda la web
            web = Gtk.Button(label=_("Ver la web"))
            web.connect("clicked", lambda _b: self._show_web(url, _("Ficha de Universo Marvel")))
            buttons.append(web)
        self._um_message(_("No se pudo consultar {site}: {error}").format(site="Universo Marvel", error=problem),
                         *buttons)

    # ---- La colección ------------------------------------------------------------------
    def _show_marvel_series(self, series: Candidate):
        entry = candidate_entry(series)
        self._um_open(entry.title, entry.url)
        if self._um_collection is not None and self._um_collection.entry.page == entry.page:
            self._um_show_collection()
            return
        self._um_collection, self._um_page = None, ""
        self.um_bar.set_visible(False)
        self._um_fetch(lambda client: client.listing(entry), lambda listing: self._um_loaded(entry, *listing),
                       entry.url)

    def _um_open(self, title: str, url: str):
        self._open_preview(title, url, "marvel")
        self.use_ficha.set_visible(False)

    def _um_loaded(self, entry: Entry, issues: list[SeriesIssue], subpages: list[Subpage]):
        self._um_collection = Collection(entry, issues, subpages)
        self._um_show_collection()

    def _um_open_range(self, collection: Collection, sub: Subpage):
        def done(listing):
            collection.range_page, collection.range_issues = sub.page, listing[0]
            self._um_show_collection()
        self._um_fetch(lambda client: client.listing(collection.entry, sub), done, urljoin(BASE, sub.page))

    def _um_show_collection(self):
        collection = self._um_collection
        if collection is None:
            return
        self._um_load += 1   # una ficha aún en camino ya no se enseña
        current, self._um_page = self._um_page, ""
        self._um_open(collection.entry.title, collection.entry.url)
        self.um_bar.set_visible(False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=4, margin_end=10)
        if collection.subpages:
            ranges = self._um_flow()
            for sub in collection.subpages:
                button = Gtk.Button(label=sub.label)
                if sub.page == collection.range_page:
                    button.add_css_class("suggested-action")
                button.connect("clicked", lambda _b, s=sub: self._um_open_range(collection, s))
                ranges.append(button)
            box.append(ranges)
        for title, issues in grouped(collection.listed):
            if title:
                box.append(Gtk.Label(label=title, xalign=0, wrap=True, css_classes=["heading"]))
            flow = self._um_flow()
            for issue in issues:
                button = Gtk.Button(label=issue.label)
                if issue.page == current:   # el que se estaba viendo
                    button.add_css_class("suggested-action")
                button.connect("clicked", lambda _b, i=issue: self._um_show_issue(i.page))
                flow.append(button)
            box.append(flow)
        if not collection.listed:
            hint = _("Elige un rango de números.") if collection.subpages and not collection.range_page else (
                _("Esta página no lista números."))
            box.append(Gtk.Label(label=hint, xalign=0, wrap=True, css_classes=["dim-label"]))
        box.append(self._um_attribution())
        self.um_scroll.set_child(box)

    @staticmethod
    def _um_flow():
        return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=20, column_spacing=4,
                           row_spacing=4, valign=Gtk.Align.START, halign=Gtk.Align.FILL)

    @staticmethod
    def _um_attribution():
        return Gtk.LinkButton(uri=BASE, label=_("Datos e imagen de Universo Marvel"), halign=Gtk.Align.START)

    # ---- La ficha de un número -------------------------------------------------------------
    def _show_marvel_ficha(self, candidate: Candidate):
        """La ficha del resultado elegido; la colección se conserva solo si esa ficha es una de las suyas."""
        page = candidate.extra["page"]
        collection = self._um_collection
        if collection is not None and page not in {i.page for i in (*collection.issues, *collection.range_issues)}:
            self._um_collection = None
        self._um_show_issue(page)

    def _um_show_issue(self, page: str):
        url = urljoin(BASE, page)
        self._um_open(_("Ficha de Universo Marvel"), url)
        self._um_page, self._um_ficha = page, None
        self._um_update_bar()

        def work(client):
            ficha = client.ficha(page)
            try:
                cover = client.cover(ficha.cover_image) if ficha.cover_image else None
            except (UniversoMarvelError, OSError):
                cover = None   # sin portada la ficha vale igual
            return ficha, cover
        self._um_fetch(work, lambda result: self._um_draw_ficha(page, *result), url)

    def _um_update_bar(self):
        collection = self._um_collection
        self.um_bar.set_visible(collection is not None)
        previous, following = neighbours(collection.listed, self._um_page) if collection else (None, None)
        self.um_previous.set_sensitive(previous is not None)
        self.um_next.set_sensitive(following is not None)

    def _um_step(self, direction: int):
        if self._um_collection is None:
            return
        issue = neighbours(self._um_collection.listed, self._um_page)[direction]
        if issue is not None:
            self._um_show_issue(issue.page)

    def _um_draw_ficha(self, page: str, ficha: Ficha, cover: bytes | None):
        self._um_ficha = ficha
        self.preview_title.set_text(ficha.title)
        chosen = self.selected is not None and self.selected.extra.get("SpanishPage") == page
        self.use_ficha.set_visible(not chosen)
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
        for text, css in ((ficha.comic_title, "heading"), (ficha.publisher, ""),
                          *((fact, "") for fact in ficha_facts(ficha))):
            if text:
                facts.append(self._um_text(text, css))
        if ficha.cover_credits:
            facts.append(self._um_text(_("Portada: {names}").format(names=ficha.cover_credits), "dim-label"))
        top.append(facts)
        box.append(top)
        for position, story in enumerate(ficha.stories, 1):
            box.append(Gtk.Separator())
            box.append(self._um_text(story_heading(story, position), "heading"))
            for role, names in story.credits.items():
                box.append(self._um_text(f"{role}: {names}"))
            for ref in story.usa:   # la ficha USA se abre en tu navegador
                url = urljoin(BASE, ref.page)
                link = self._um_text("")
                link.set_markup(f'<a href="{GLib.markup_escape_text(url)}" title="{GLib.markup_escape_text(url)}">'
                                f'{GLib.markup_escape_text(ref.text)} ↗</a>')
                box.append(link)
            if story.synopsis:
                box.append(self._um_text(story.synopsis, "dim-label"))
        if ficha.comments:
            box.append(Gtk.Separator())
            box.append(self._um_text(_("Comentarios de la edición"), "heading"))
            for comment in ficha.comments:
                box.append(self._um_text(f"• {comment}"))
        box.append(self._um_attribution())
        self.um_scroll.set_child(box)

    @staticmethod
    def _um_text(text: str, css: str = ""):
        return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True,
                         max_width_chars=40, css_classes=[css] if css else [])

    def _use_marvel_ficha(self):
        """La ficha que se ve pasa a ser el resultado elegido, con todos sus datos."""
        page, ficha = self._um_page, self._um_ficha
        if not page or ficha is None:
            return
        if self._um_collection is not None:   # con la editorial de su colección
            stub = alternative_candidate(self._um_collection.entry, SeriesIssue("", ficha.title, page))
        else:
            stub = page_candidate(ficha.title, page)
        self.use_ficha.set_visible(False)
        self.results.unselect_all()
        self.selected = stub
        self._resolve_catalog(stub)
