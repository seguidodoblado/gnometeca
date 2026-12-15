"""Panel propio de los catálogos (Universo Marvel, Tebeosfera y GCD): la colección (sus números) y la ficha de un número,
sin navegar por sus webs. GCD sale entero de su índice local."""
import sqlite3
from threading import Lock, Thread
from urllib.parse import urlencode, urljoin

from .. import cvcharacters, textlayout, wikipedia
from .. import tebeosfera as tb
from ..catalogview import (
    LOCAL_SITES,
    Collection,
    FichaView,
    GcdEntry,
    GcdSource,
    character_markup,
    chunks,
    failure_kind,
    gcd_issue_id,
    gcd_issues,
    gcd_page,
    gcd_view,
    group_originals,
    grouped,
    main_tab_label,
    marvel_view,
    neighbours,
    tebeosfera_issues,
    tebeosfera_view,
)
from ..comicvine import ComicVineError
from ..covers import thumbnail_bytes
from ..gcd import GcdIndex
from ..i18n import _, ngettext
from ..identify import (
    Candidate,
    alternative_candidate,
    page_candidate,
    tebeosfera_alternative,
    tebeosfera_entry,
    tebeosfera_page_candidate,
)
from ..personajes import INDEX_PAGE, CharacterRef, match_character
from ..settings import COMICVINE_DB, GCD_DB, TEBEOSFERA_DB, UNIVERSOMARVEL_DB, WIKIPEDIA_CHOICES
from ..universomarvel import (
    BASE,
    Entry,
    SeriesIssue,
    Subpage,
    UniversoMarvelClient,
    UniversoMarvelError,
    UniversoMarvelIndex,
)
from ..wikipedia import HOST as WIKIPEDIA_HOST
from . import layoutbar
from .constants import (
    COMICVINE_HOST,
    GCD_LICENSE_URL,
    GCD_SITE,
    HANDBOOK_ICONS,
    RPG_ICONS,
    SOURCE_STYLES,
)
from .pageviewer import FixedImage, PageViewer, zoom_button
from .widgets import (
    Gdk,
    GLib,
    Gtk,
    MetaTable,
    Pango,
    icon_button,
    later,
    meta_cell,
    pick_icon,
    release_focus,
    source_chip,
    webkit_available,
)

SITES = {"Universo Marvel": BASE, "Tebeosfera": tb.BASE, "GCD": GCD_SITE}
ERRORS = (UniversoMarvelError, tb.TebeosferaError, wikipedia.WikipediaError, ComicVineError, OSError, LookupError,
          sqlite3.Error)

COVER_SIZE = (170, 260)
ORIGINALS_MAX_HEIGHT = 190   # alto máximo de la lista de originales; con más, se desplaza
PORTRAIT_SIDE = 300


def candidate_entry(candidate: Candidate):
    """La entrada del índice de la que sale un candidato de colección."""
    if candidate.source == "GCD":
        return GcdEntry(candidate.series_id, candidate.title)
    if candidate.source == "Tebeosfera":
        return tebeosfera_entry(candidate)
    return Entry(candidate.extra.get("index_publisher", ""), candidate.extra.get("section", ""),
                 candidate.title, candidate.extra["page"])


def new_client(site: str):
    if site == "GCD":
        return GcdSource(GcdIndex(GCD_DB))
    if site == "Wikipedia":   # sus respuestas se guardan en la base de Universo Marvel, de donde vienen los nombres
        return wikipedia.WikipediaClient(UniversoMarvelIndex(UNIVERSOMARVEL_DB))
    if site == "ComicVine":
        return cvcharacters.ComicVineCharacters(UniversoMarvelIndex(COMICVINE_DB))
    if site == "Tebeosfera":
        return tb.TebeosferaClient(tb.TebeosferaIndex(TEBEOSFERA_DB))
    return UniversoMarvelClient(UniversoMarvelIndex(UNIVERSOMARVEL_DB))


class CatalogPanelMixin:
    def _catalog_view(self):
        """La página del panel: una barra de navegación fija y, debajo, la colección o la ficha."""
        self._cat_collection: Collection | None = None
        self._cat_site = "Universo Marvel"
        self._cat_page = ""          # la ficha a la vista; vacío si se ve la colección
        self._cat_shown = ""         # la ficha cargada (la del número o la de un original)
        self._cat_title = ""         # su título, para usarla
        self._cat_load = 0           # descarta la respuesta si el panel ya enseña otra cosa
        self._cat_clients: dict = {}
        self._cat_lock = Lock()      # de una en una: así se respetan las pausas entre peticiones
        self._cv_issue_names = False   # título bajo cada portada en «Cómics» de un personaje (ver cvpanel.py)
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
        self.cat_tabs = Gtk.Grid(column_spacing=10, row_spacing=6, visible=False)   # una fila por procedencia
        view.append(self.cat_bar)
        view.append(self.cat_tabs)
        self._cat_character: tuple[str, list, list] = ("", [], [])   # nombre, índice y sus fichas de Universo Marvel
        self._cat_titles: list[str] = []
        # centradas en el panel: primero las webs y, tras una línea, tus libros (esas solo si los has añadido)
        self.cat_sources = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, visible=False)
        web, books = Gtk.Box(css_classes=["linked"]), Gtk.Box(css_classes=["linked"])
        # cada grupo con su rótulo y su marco: lo de la web (a trazos) no se confunde con tus libros
        self.cat_web_sources = self._source_group(_("En la web"), web, "sources-web")
        self.cat_book_sources = self._source_group(_("En tu equipo"), books, "sources-local")
        self.cat_source_line = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, margin_top=4, margin_bottom=4)
        self._cat_source_buttons: dict[str, Gtk.ToggleButton] = {}
        for source, group in (("Universo Marvel", web), ("Wikipedia", web), ("ComicVine", web), ("Handbook", books),
                              ("Juego de rol", books)):   # un personaje puede tener datos en varias
            # con el icono de la fuente y su nombre al pasar el ratón: con texto no cabían
            own = {"Handbook": HANDBOOK_ICONS, "Juego de rol": RPG_ICONS}.get(source)
            image = (Gtk.Image(icon_name=pick_icon(*own), pixel_size=22) if own else
                     self._icon({"Wikipedia": WIKIPEDIA_HOST, "ComicVine": COMICVINE_HOST}.get(source) or
                                SOURCE_STYLES[source][0], 22))
            shown = {"Handbook": _("Manual"), "Juego de rol": _("Rol")}.get(source, source)
            button = Gtk.ToggleButton(child=image, tooltip_text=shown, width_request=46)
            if self._cat_source_buttons:
                button.set_group(self._cat_source_buttons["Universo Marvel"])
            button.connect("clicked", lambda _b, s=source: self._cat_show_source(s))
            self._cat_source_buttons[source] = button
            group.append(button)
        for widget in (self.cat_web_sources, self.cat_source_line, self.cat_book_sources):
            self.cat_sources.append(widget)
        self._cat_from_search = False
        back = self.cat_back = Gtk.Button(icon_name=pick_icon("go-previous-symbolic"), tooltip_text=_("Volver al cómic"),
                                          valign=Gtk.Align.END, margin_bottom=5)   # a la altura de los iconos
        back.connect("clicked", lambda _b: self._cat_return())
        self.cat_character_bar = Gtk.CenterBox(visible=False)   # fija: no se desplaza con la ficha
        self.cat_character_bar.set_start_widget(back)
        self.cat_character_bar.set_center_widget(self.cat_sources)
        view.append(self.cat_character_bar)
        view.append(self.cat_scroll)
        view.append(Gtk.Separator())
        self.cat_credits = {site: self._attribution(site, url) for site, url in SITES.items() if site != "GCD"}
        self.cat_credits["ComicVine"] = self._attribution("ComicVine", cvcharacters.SITE)
        self.cat_credits["GCD"] = self._licensed_credit("GCD", GCD_SITE, _("Datos de"), GCD_LICENSE_URL)
        self.cat_credits["Wikipedia"] = self._licensed_credit("Wikipedia", wikipedia.SITE, _("Texto de"),
                                                              wikipedia.LICENSE_URL)
        credit = self.cat_credits["Handbook"] = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, css_classes=["dim-label"])
        credit.append(Gtk.Image(icon_name=pick_icon(*HANDBOOK_ICONS), pixel_size=20))
        credit.append(Gtk.Label(label=_("Páginas de tu ejemplar del Official Handbook · © Marvel"), wrap=True,
                                justify=Gtk.Justification.CENTER))
        credit = self.cat_credits["Juego de rol"] = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, css_classes=["dim-label"])
        credit.append(Gtk.Image(icon_name=pick_icon(*RPG_ICONS), pixel_size=20))
        credit.append(Gtk.Label(label=_("Páginas de tu ejemplar del juego de rol de TSR · © Marvel"), wrap=True,
                                justify=Gtk.Justification.CENTER))
        for credit in self.cat_credits.values():   # fija al pie: la fuente se ve siempre, sin desplazarse
            view.append(credit)
        return view

    def _source_group(self, caption: str, buttons, css_class: str):
        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        group.append(Gtk.Label(label=caption, css_classes=["meta-title"]))
        frame = Gtk.Box(halign=Gtk.Align.CENTER, css_classes=[css_class])
        frame.append(buttons)
        group.append(frame)
        return group

    def _licensed_credit(self, source: str, url: str, caption: str, license_url: str):
        """Wikipedia y GCD piden, además de nombrarlos, decir con qué licencia se reutiliza lo suyo."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False)
        box.append(self._attribution(source, url, caption))
        box.append(Gtk.LinkButton(uri=license_url, halign=Gtk.Align.CENTER,
                                  label=_("Licencia {license}").format(license=wikipedia.LICENSE_NAME)))
        return box

    def _attribution(self, source: str, url: str, caption: str = ""):
        """De quién son los datos: el icono de su web y su etiqueta de color, con un enlace a ella."""
        host, css_class = SOURCE_STYLES[source]
        content = Gtk.Box(spacing=8)
        # puede saltar de línea: en una sola, con la letra grande ensanchaba el panel
        content.append(Gtk.Label(label=caption or _("Datos e imagen de"), wrap=True,
                                 natural_wrap_mode=Gtk.NaturalWrapMode.NONE))
        content.append(self._icon(host, 20))
        content.append(source_chip(source, css_class))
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
                later(self._cat_failed, load, site, error, url,
                      lambda: self._cat_fetch(site, work, done, url))
            else:
                later(lambda: load == self._cat_load and done(result))
        Thread(target=run, daemon=True).start()

    def _cat_set_content(self, widget):
        """Cambia lo que enseña el panel. Si el foco estaba dentro (el botón o la búsqueda recién usados), se suelta
        antes: GTK no debe arrastrarlo a un control que ya no está."""
        release_focus(self.cat_scroll)
        self.cat_scroll.set_child(widget)

    def _cat_message(self, text: str, *buttons):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=24, margin_start=8, margin_end=8)
        box.append(Gtk.Label(label=text, wrap=True, max_width_chars=40, css_classes=["dim-label"]))
        for button in buttons:
            button.set_halign(Gtk.Align.CENTER)
            box.append(button)
        self._cat_set_content(box)

    def _cat_web_button(self, url: str, label: str = ""):
        button = Gtk.Button(label=label or _("Ver la web"), halign=Gtk.Align.CENTER)
        button.connect("clicked", lambda _b: self._show_web(url, _("Ficha de {candidate_source}").format(
            candidate_source=self._cat_site)))
        return button

    def _cat_failed(self, load: int, site: str, error: Exception, url: str, retry):
        if load != self._cat_load:
            return
        kind = failure_kind(error)
        buttons = []
        if kind == "missing":   # ni reintentar ni ver la web sirven: la página no está
            text = _("{site} enlaza esta página, pero no existe en su web (todavía o ya).").format(site=site)
        else:
            text = (_("{site} no ha respondido a tiempo. Vuelve a intentarlo.").format(site=site) if kind == "timeout"
                    else _("No se pudo consultar {site}: {error}").format(site=site, error=error))
            again = Gtk.Button(label=_("Reintentar"))
            again.connect("clicked", lambda _b: retry())
            buttons.append(again)
            if site in SITES and webkit_available():   # si el lector no entiende la página, queda la web
                buttons.append(self._cat_web_button(url))
        self._cat_message(text, *buttons)
        self.cat_scroll.get_child().set_tooltip_text(str(error))   # el detalle técnico, al pasar el ratón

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
            if site in LOCAL_SITES:   # los números ya están en el índice local: no se pide nada a la web
                issues = (gcd_issues(client.index.numbers_of(entry.series_id)) if site == "GCD"
                          else tebeosfera_issues(client.issues(entry)))
                return issues, chunks(issues)[0]
            return client.listing(entry)
        self._cat_fetch(site, work, lambda found: self._cat_loaded(site, entry, *found), entry.url)

    def _cat_open(self, title: str, url: str, source: str = ""):
        self._open_preview(title, url, "catalog")
        self.cat_character_bar.set_visible(False)
        for site, credit in self.cat_credits.items():
            credit.set_visible(site == (source or self._cat_site))
        self._set_shown_ficha(None)

    def _cat_loaded(self, site: str, entry, issues: list[SeriesIssue], subpages: list[Subpage]):
        self._cat_collection = Collection(site, entry, issues, subpages)
        if site in LOCAL_SITES and subpages:   # colección larga: se abre por su primer tramo
            self._cat_open_range(self._cat_collection, subpages[0])
        else:
            self._cat_show_collection()

    def _cat_open_range(self, collection: Collection, sub: Subpage):
        def done(issues):
            collection.range_page, collection.range_issues = sub.page, issues
            self._cat_show_collection()
        if collection.site in LOCAL_SITES:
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
        if current and collection.site in LOCAL_SITES:   # volver al tramo del número que se estaba viendo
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
        # una colección local repartida en tramos no enseña nada hasta abrir uno
        listed = collection.listed if collection.range_page or not (
            collection.site in LOCAL_SITES and collection.subpages) else []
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
        if collection.site == "GCD" and webkit_available():
            box.append(self._cat_web_button(collection.entry.url, _("Ver las portadas en comics.org")))
        self._cat_set_content(box)

    @staticmethod
    def _cat_flow():
        return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=20, column_spacing=4,
                           row_spacing=4, valign=Gtk.Align.START, halign=Gtk.Align.FILL)

    # ---- La ficha de un número -------------------------------------------------------------
    def _show_catalog_ficha(self, candidate: Candidate):
        """La ficha del resultado elegido; la colección se conserva solo si esa ficha es una de las suyas."""
        site = candidate.source
        page = gcd_page(int(candidate.extra["issue_id"])) if site == "GCD" else candidate.extra["page"]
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
        self._cat_shown = page   # a la que se vuelve desde un personaje
        url = urljoin(SITES[site], page)
        self._cat_open(_("Ficha de {candidate_source}").format(candidate_source=site), url)

        def work(client):
            ficha = client.ficha(page)
            try:
                image = getattr(ficha, "cover_image", "")   # GCD no tiene portadas
                cover = client.cover(image) if image else None
            except ERRORS:
                cover = None   # sin portada la ficha vale igual
            view = {"Tebeosfera": tebeosfera_view, "GCD": gcd_view}.get(site, marvel_view)(ficha)
            if any(section.characters for section in view.sections):
                try:
                    view.character_index = client.characters()
                except ERRORS:
                    pass   # sin el índice, los nombres salen sin enlace
            return view, cover
        self._cat_fetch(site, work, lambda result: self._cat_draw_ficha(page, *result), url)

    # ---- Pestañas de los originales -------------------------------------------------------
    def _cat_set_tabs(self, tabs: list[tuple[str, str]]):
        """Las pestañas (texto, ruta): la primera, tu edición española; las demás, sus originales, agrupados por serie
        para que se vean todos de un vistazo. Cada una se pide a la web solo al abrirla, y las ya abiertas quedan
        marcadas. Sin originales no hay nada que elegir y no se enseñan."""
        self._cat_tab_buttons = {}
        while (child := self.cat_tabs.get_first_child()) is not None:
            self.cat_tabs.remove(child)
        self.cat_tabs.set_visible(len(tabs) > 1)
        if len(tabs) < 2:
            return
        spanish = _("Edición española")   # fuera de las f-strings: xgettext no lee dentro de ellas
        count = len(tabs) - 1
        originals = ngettext("Original", "Originales", count)
        if count > 1:
            originals = f"{originals} ({count})"

        def caption(text: str):
            return Gtk.Label(label=text, xalign=0, css_classes=["meta-title"])

        first = self._cat_tab(tabs[0][0], tabs[0][1], None)
        first.set_halign(Gtk.Align.START)
        title = caption(f"🇪🇸 {spanish}")
        # en su propia fila: en columnas de la rejilla de fuera, la primera se ensanchaba y descuadraba el botón
        edition = Gtk.Box(spacing=self.cat_tabs.get_column_spacing())
        edition.append(title)
        edition.append(first)
        self.cat_tabs.attach(edition, 0, 0, 2, 1)
        # dos columnas: los nombres de las series ocupan lo mismo que este rótulo, y así todos los botones empiezan en
        # el mismo punto. Es un ancho fijo: con solo «mismo tamaño» (SizeGroup), los botones le robaban unos píxeles
        names_width = title.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        title.set_size_request(names_width, -1)
        self.cat_tabs.attach(caption(f"🇺🇸 {originals}"), 0, 1, 2, 1)
        groups = Gtk.Grid(column_spacing=self.cat_tabs.get_column_spacing(), row_spacing=4, valign=Gtk.Align.START,
                          css_classes=["originals"])
        for row, (series, issues) in enumerate(group_originals(tabs[1:])):
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=4, row_spacing=4, hexpand=True,
                               min_children_per_line=1, max_children_per_line=30, homogeneous=False,
                               valign=Gtk.Align.START)
            for short, text, page in issues:
                button = self._cat_tab(short, page, first, text)
                if not series:   # sin número va el nombre entero, que se recorta antes que ensanchar el panel
                    button.get_child().set_ellipsize(Pango.EllipsizeMode.END)
                    button.get_child().set_max_width_chars(40)
                button.set_halign(Gtk.Align.START)
                flow.append(button)
            if series:
                name = Gtk.Label(label=series, xalign=0, yalign=0.5, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                 width_chars=12, max_width_chars=12, valign=Gtk.Align.START, margin_top=6)
                name.set_size_request(names_width, -1)
                groups.attach(name, 0, row, 1, 1)
                groups.attach(flow, 1, row, 1, 1)
            else:
                groups.attach(flow, 0, row, 2, 1)
        # con muchas series no se comen la ficha: a partir de cierta altura se desplazan
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True,
                                    propagate_natural_height=True, max_content_height=ORIGINALS_MAX_HEIGHT)
        scroll.set_overlay_scrolling(False)
        scroll.set_child(groups)
        scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        self.cat_originals = scroll
        self.cat_tabs.attach(scroll, 0, 2, 2, 1)

    def _cat_tab(self, text: str, page: str, group, full: str = ""):
        button = Gtk.ToggleButton(label=text, active=group is None, tooltip_text=full or None)
        if group is not None:
            button.set_group(group)

        def clicked(_button):
            if group is not None:
                button.add_css_class("tab-seen")
            self._cat_load_ficha(page)
        button.connect("clicked", clicked)
        self._cat_tab_buttons[page] = button
        return button

    def _cat_follow_link(self, url: str) -> bool:
        """Un enlace a un original que tiene pestaña la abre y uno a otra edición española se ve en el panel; los demás
        van al navegador."""
        if self._cat_site == "Universo Marvel" and url.startswith(BASE + "esp/"):
            self._cat_show_issue(url.removeprefix(BASE))
            return True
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
        # los metadatos son los del ejemplar, no los del original
        self._set_shown_ficha((self._cat_site, str(gcd_issue_id(page)) if self._cat_site == "GCD" else page)
                              if main else None)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=4, margin_end=10)
        top = Gtk.Box(spacing=12)
        if cover:
            try:
                picture = Gtk.Picture(paintable=Gdk.Texture.new_from_bytes(GLib.Bytes.new(cover)),
                                      content_fit=Gtk.ContentFit.CONTAIN, valign=Gtk.Align.START, can_shrink=True)
                picture.set_size_request(*COVER_SIZE)
                frame = Gtk.Box(hexpand=False, valign=Gtk.Align.START)
                frame.append(zoom_button(picture, _("Ver la imagen en grande"),
                                         lambda: self._cat_enlarge(cover, view.title, None)))
                top.append(frame)
            except GLib.Error:
                pass
        facts = self._cat_table(view.heading)
        rows = [(_("Editorial"), view.publisher), *view.facts, (_("Portada"), view.cover_credit)]
        for label, value in rows:
            if value:
                facts.row(label, self._cat_value(value))
        facts.grid.set_hexpand(True)
        top.append(facts.grid)
        box.append(top)
        if self._cat_site == "GCD" and webkit_available():   # la portada solo está en su web
            box.append(self._cat_web_button(urljoin(GCD_SITE, page), _("Ver la portada en comics.org")))
        for section in view.sections:   # una tabla por historia o apartado
            table = self._cat_table(section.title)
            for line in section.lines:
                value = self._cat_value(line.text, "dim-label" if line.dim else "")
                if line.url:
                    self._cat_link(value, line)
                if line.label:
                    table.row(line.label, value)
                else:
                    table.full(value)
            for role, names in section.characters.items():
                value = self._cat_value("")
                value.set_markup(character_markup(names, section.character_links, view.character_index,
                                                  GLib.markup_escape_text))
                value.connect("activate-link", lambda _l, uri, i=view.character_index: self._cat_character_link(uri, i))
                table.row(role, value)
            box.append(table.grid)
        self._cat_set_content(box)

    @staticmethod
    def _cat_table(heading: str):
        table = MetaTable()
        if heading:
            table.head(meta_cell(heading, "meta-heading", selectable=True))
        return table

    @staticmethod
    def _cat_value(text: str, style: str = ""):
        return meta_cell(text, "meta-value", *([style] if style else []), selectable=True, hexpand=True)

    def _cat_link(self, label, line):
        """Se abre en tu navegador, salvo las fichas que el panel sabe enseñar."""
        url = GLib.markup_escape_text(line.url)
        label.set_markup(f'<a href="{url}" title="{url}">{GLib.markup_escape_text(line.text)}</a>')
        label.connect("activate-link", lambda _l, uri: self._cat_follow_link(uri))

    # ---- Personajes ------------------------------------------------------------------------
    def _cat_character_link(self, uri: str, index: list) -> bool:
        """Al pulsar un nombre: su ficha de Universo Marvel (o la elección entre varias) y, si no tiene, Wikipedia."""
        kind, _separator, rest = uri.partition(":")
        if kind not in ("pj", "pj?", "wiki"):
            return False
        page, name = rest.split("|", 1) if kind == "pj" else ("", rest)
        hits = match_character(name, index)
        if kind == "pj" and page not in {ref.page for ref in hits}:
            hits = [CharacterRef(name, page)]   # la ficha que enlaza la propia web
        elif kind == "pj":
            hits = [ref for ref in hits if ref.page == page]   # ya se sabe qué versión es
        self._cat_from_search = False
        self._cat_character = (name, index, hits)
        self._cat_titles = []   # los títulos que vayan saliendo (a menudo traen el nombre en inglés)
        if kind == "pj":
            self._cat_show_character(page)
        else:
            self._cat_show_source("Wikipedia" if kind == "wiki" else "Universo Marvel")
        return True

    def _cat_show_source(self, source: str):
        name, _index, hits = self._cat_character
        if source == "Handbook":
            self._cat_show_handbook()
        elif source == "Juego de rol":
            self._cat_show_rpg()
        elif source == "Wikipedia":
            self._cat_search_wikipedia(name)
        elif source == "ComicVine":
            self._cat_show_comicvine()
        elif len(hits) == 1:
            self._cat_show_character(hits[0].page)
        else:
            self._cat_choose_character()

    def _cat_set_source(self, source: str):
        """Las pestañas del personaje: Universo Marvel si tiene ficha allí, Wikipedia, y tu Handbook y tus libros del
        juego de rol si los has añadido; con una sola no hay que elegir."""
        self._cat_source_buttons[source].set_active(True)
        self.cat_back.set_tooltip_text(_("Volver al buscador de personajes") if self._cat_from_search else
                                       _("Volver al cómic"))
        marvel, book = bool(self._cat_character[2]), bool(self._handbook().volumes)
        self._cat_source_buttons["Universo Marvel"].set_visible(marvel)
        self._cat_source_buttons["Handbook"].set_visible(book)
        game = bool(self._rpg().volumes)
        self._cat_source_buttons["Juego de rol"].set_visible(game)
        self.cat_book_sources.set_visible(book or game)
        self.cat_source_line.set_visible(book or game)   # la línea solo separa si hay libros
        self.cat_sources.set_visible(True)   # Wikipedia y ComicVine están siempre
        self.cat_character_bar.set_visible(True)

    def _cat_leave_ficha(self):
        """Un personaje se ve sin la barra ni las pestañas del cómic, con un botón para volver a donde se estaba."""
        self._cat_load += 1
        self.cat_bar.set_visible(False)
        self.cat_tabs.set_visible(False)
        self._set_shown_ficha(None)

    def _cat_return(self):
        if self._cat_from_search:   # se llegó desde el buscador de personajes: no hay cómic al que volver
            self._show_character_search()
            return
        self._cat_update_bar()
        self.cat_tabs.set_visible(bool(self._cat_tab_buttons))
        self._cat_load_ficha(self._cat_shown)

    def _cat_choose_character(self):
        name, _index, hits = self._cat_character
        self._cat_leave_ficha()
        self._cat_open(_("Ficha de personaje"), BASE + INDEX_PAGE, "Universo Marvel")
        self._cat_set_source("Universo Marvel")
        buttons = []
        for ref in hits:
            button = self._wrapped_button(ref.name)
            button.connect("clicked", lambda _b, p=ref.page: self._cat_show_character(p))
            buttons.append(button)
        self._cat_message(_("Hay varias fichas para «{name}». Elige una:").format(name=name), *buttons)

    def _cat_search_wikipedia(self, name: str):
        """Un personaje sin ficha en Universo Marvel: se busca en Wikipedia, en español, solo al pulsarlo."""
        url = wikipedia.SITE + "w/index.php?" + urlencode({"search": wikipedia.clean_name(name)})
        self._cat_leave_ficha()
        self._cat_open(_("Ficha de personaje"), url, "Wikipedia")
        self._cat_set_source("Wikipedia")
        if (chosen := wikipedia.Choices(WIKIPEDIA_CHOICES).get(name)) is not None:
            self._cat_load_article(chosen)
            return
        self._cat_fetch("Wikipedia", lambda client: client.search(name),
                        lambda found: self._cat_wikipedia_found(name, found), url)

    def _cat_wikipedia_found(self, name: str, found):
        if len(found.clear) == 1:
            self._cat_load_article(found.clear[0])
            return
        choices = found.clear or found.possible
        if found.clear:
            text = _("Hay varias fichas para «{name}». Elige una:").format(name=name)
        elif choices:
            text = _("Wikipedia no tiene un artículo que sea claramente «{name}». Quizá sea alguno de estos:").format(
                name=name)
        else:
            text = _("No hay información de «{name}» en Universo Marvel ni en Wikipedia.").format(name=name)
        buttons = []
        for article in choices:
            button = self._wrapped_button(article.title)
            button.connect("clicked", lambda _b, a=article: self._cat_choose_article(name, a))
            buttons.append(button)
        other = Gtk.Button(label=_("Buscar otro"), halign=Gtk.Align.START)
        other.connect("clicked", lambda _b: self._cat_wiki_picker(name, wikipedia.clean_name(name)))
        self.wiki_other = other
        self._cat_message(text, *buttons, other)

    def _cat_choose_article(self, name: str, article):
        wikipedia.Choices(WIKIPEDIA_CHOICES).choose(name, article)
        self._cat_load_article(article)

    def _cat_wiki_picker(self, name: str, text: str, found: list | None = None):
        """Buscar a mano el artículo de `name`: lo que elijas se recuerda. Sin `found`, se pide lo que haya de `text`."""
        if found is None:
            self._cat_fetch("Wikipedia", lambda client: client.results(text),
                            lambda results: self._cat_wiki_picker(name, text, results), wikipedia.SITE)
            return
        self._cat_load += 1
        box = self._cat_character_box()
        box.append(self._cat_text(_("Elige el artículo de «{name}» en Wikipedia; tu elección se recordará.").format(
            name=name)))
        search = Gtk.SearchEntry(text=text, placeholder_text=_("Qué buscar en Wikipedia"))
        search.connect("activate", lambda entry: entry.get_text().strip() and self._cat_wiki_picker(
            name, entry.get_text().strip()))
        again = Gtk.Button(label=_("Buscar"), halign=Gtk.Align.START)
        again.connect("clicked", lambda _b: search.emit("activate"))
        box.append(search)
        box.append(again)
        self.wiki_search_entry, self.wiki_results = search, []
        if not found:
            box.append(self._cat_text(_("Wikipedia no da nada con esas palabras: prueba con otras."), "dim-label"))
        for article in found:
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            words.append(Gtk.Label(label=article.title, xalign=0, wrap=True, max_width_chars=34,
                                   css_classes=["heading"]))
            words.append(Gtk.Label(label=article.extract.split("\n")[0], xalign=0, wrap=True, lines=3,
                                   ellipsize=Pango.EllipsizeMode.END, max_width_chars=34,
                                   css_classes=["dim-label"]))
            row = Gtk.Button(child=words)
            row.connect("clicked", lambda _b, a=article: self._cat_choose_article(name, a))
            box.append(row)
            self.wiki_results.append(row)
        self._cat_set_content(box)

    def _cat_load_article(self, article):
        """Pide el artículo entero (la búsqueda solo trae su introducción) y la imagen de su ficha lateral."""
        url = article.url or wikipedia.SITE
        self.preview_link.set_uri(url)

        def work(client):
            page = client.article(article.title)
            try:
                image = client.image(page.image) if page.image else None
            except ERRORS:
                image = None   # sin imagen el artículo vale igual
            return page, image
        self._cat_fetch("Wikipedia", work, lambda found: self._cat_draw_article(article, *found), url)

    def _cat_draw_article(self, article, page, image: bytes | None):
        """Como la ficha de un personaje: nombre, imagen y datos; la introducción y las secciones, plegadas."""
        self.preview_title.set_text(_("Ficha de personaje"))
        url = article.url or wikipedia.SITE
        self._cat_titles.append(page.title)
        box = self._cat_character_box()
        self._cat_character_name(box, page.title)
        if image and (picture := self._cat_portrait(image, page.title)) is not None:
            box.append(picture)
            if page.image_page:   # cada imagen tiene su autor y su licencia: están en su página
                box.append(Gtk.LinkButton(uri=page.image_page, label=_("Autor y licencia"),
                                          tooltip_text=page.image_page, halign=Gtk.Align.CENTER))
        facts = self._cat_table("")
        for label, value in page.facts:
            if label:
                facts.row(label, self._cat_value(value), wrap_label=True)
            else:   # el rótulo de un grupo de datos
                facts.head(meta_cell(value, "meta-heading", selectable=True))
        if page.facts:
            box.append(facts.grid)
        lead = page.lead or [("p", text) for text in article.extract.split("\n") if text.strip()]
        self._cat_blocks(box, lead)
        for section in page.sections:
            box.append(Gtk.Separator())
            box.append(self._cat_fold(section))
        box.append(Gtk.Separator())
        box.append(Gtk.LinkButton(uri=url, label=_("Ver el artículo en Wikipedia"), halign=Gtk.Align.START))
        box.append(self._cat_text(_("Texto de Wikipedia adaptado: sin referencias ni tablas."), "dim-label"))
        if (character := getattr(self, "_cat_character", None)) is not None:
            name = character[0]
            box.append(self._other_character(lambda: self._cat_wiki_picker(name, wikipedia.clean_name(name))))
        self._cat_set_content(box)

    def _cat_fold(self, section):
        """Una sección plegada: los artículos son largos. Su texto se monta la primera vez que se abre."""
        # en una sola línea y a todo el ancho: GtkExpander no calcula bien el alto de un rótulo con varias, que se
        # estrecha y se monta sobre el siguiente
        title = Gtk.Label(label=section.title, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                          tooltip_text=section.title, css_classes=["meta-title"], margin_top=2, margin_bottom=2)
        expander = Gtk.Expander(label_widget=title)

        def opened(widget, _property):
            if widget.get_expanded() and widget.get_child() is None:
                body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8)
                self._cat_blocks(body, section.blocks)
                widget.set_child(body)
        expander.connect("notify::expanded", opened)
        return expander

    def _cat_blocks(self, box, blocks: list[tuple[str, str]], lookup=None) -> list[tuple]:
        """`lookup`: con él, los párrafos largos se reparten (ver `textlayout`). Devuelve, de los bloques «img» (si
        hay), el hueco ya añadido y su url, para que quien llame pida esas imágenes (aquí no: son de ComicVine, con
        su propia clave y ritmo de peticiones; a quien no le interesen, los ignora)."""
        pictures = []
        for kind, text in blocks:
            if kind == "img":
                holder = Gtk.Box(halign=Gtk.Align.CENTER, margin_top=4, margin_bottom=4)
                box.append(holder)
                pictures.append((holder, text))
            elif kind == "h":
                box.append(self._cat_text(text, "heading"))
            elif kind == "li":
                item = self._cat_text(f"• {text}", "char-text")
                item.set_margin_start(8)
                box.append(item)
            else:
                made = self._cat_text(text, "char-text")
                if lookup is not None:
                    with textlayout.using(lookup, []):
                        if marked := layoutbar.laid(text):
                            made.set_markup(marked)
                box.append(made)
        return pictures

    @staticmethod
    def _cat_character_box():
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=6, margin_bottom=12,
                       margin_start=8, margin_end=14)

    def _cat_character_name(self, box, title: str):
        """«Aaron Stack / Hombre Máquina»: el primer nombre en grande y los demás debajo. Devuelve la cabecera, para
        poder cambiarla si el personaje tiene nombre en español."""
        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._fill_character_name(header, title)
        box.append(header)
        return header

    def _fill_character_name(self, header, title: str, english: str = ""):
        """`english`: el nombre del libro, que queda debajo cuando arriba va el que has puesto en español."""
        while (child := header.get_first_child()) is not None:
            header.remove(child)
        name, *others = title.split(" / ")
        if english:
            others = [english.replace(" / ", " · "), *others]
        lines = [self._cat_text(name, "char-name")]
        if others:
            lines.append(self._cat_text(" · ".join(others), "dim-label"))
        for line in lines:
            line.set_focusable(False)   # si coge el foco al abrirse la ficha, sale entero resaltado
            header.append(line)

    def show_character_name(self, holder, spanish: str, original: bool):
        """El nombre de la cabecera de `holder`: el español si lo hay y se ve la traducción; si no, el del libro."""
        header = getattr(holder, "name_header", None)
        if header is None:
            return
        english = holder.english_name
        if spanish and not original:
            self._fill_character_name(header, spanish, english)
        else:
            self._fill_character_name(header, english)

    def _cat_section_title(self, box, title: str):
        box.append(Gtk.Separator(margin_top=6))
        box.append(self._cat_text(title, "meta-title"))

    def _cat_show_character(self, page: str):
        url = urljoin(BASE, page)
        self._cat_leave_ficha()
        self._cat_open(_("Ficha de personaje"), url, "Universo Marvel")
        self._cat_set_source("Universo Marvel")

        def work(client):
            character = client.character(page)
            return character, self._cat_images(client, character.images[:1])
        self._cat_fetch("Universo Marvel", work, lambda found: self._cat_draw_character(page, *found), url)

    @staticmethod
    def _cat_images(client, images) -> list[tuple[bytes, str]]:
        found = []
        for path, caption in images:
            try:
                found.append((client.cover(path), caption))
            except ERRORS:
                pass   # sin esa imagen la ficha vale igual
        return found

    @staticmethod
    def _cat_picture(data: bytes):
        try:
            picture = Gtk.Picture(paintable=Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)),
                                  content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True)
        except GLib.Error:
            return None
        picture.set_size_request(*COVER_SIZE)
        return picture

    def _cat_portrait(self, data: bytes, title: str = "", larger=None):
        """La imagen principal de un personaje, arriba y centrada: nunca pasa de `PORTRAIT_SIDE`, por ancho que sea el
        panel, y al pulsarla se abre en grande. `larger()`: desde un hilo, la misma con más detalle (o None)."""
        try:   # al doble de píxeles de lo que ocupa: nítida en pantallas escaladas
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(thumbnail_bytes(data, PORTRAIT_SIDE * 2) or data))
        except GLib.Error:
            return None
        image = FixedImage(texture)   # un Gtk.Picture crece de alto con el ancho que le den
        image.show_at(min(1.0, PORTRAIT_SIDE / max(image.size)))
        return zoom_button(image, _("Ver la imagen en grande"),
                           lambda: self._cat_enlarge(data, title or self.preview_title.get_text(), larger))

    def _cat_enlarge(self, data: bytes, title: str, larger):
        # solo los bytes: la textura la construye PageViewer al volver al hilo principal (issue #45)
        def load():
            return [(larger() if larger is not None else None) or data]
        self.page_viewer = PageViewer(self, title, self._screen_room(), load)

    def _cat_draw_character(self, page: str, character, images: list[tuple[bytes, str]]):
        """Nombre; la imagen y, debajo, sus datos; el aviso de la web; las secciones y, al final, las demás imágenes."""
        self.preview_title.set_text(_("Ficha de personaje"))
        self._cat_titles.append(character.title)
        box = self._cat_character_box()
        self._cat_character_name(box, character.title)
        if images and (picture := self._cat_portrait(images[0][0], character.title)) is not None:
            box.append(picture)
        if character.facts:
            facts = self._cat_table("")
            for label, value in character.facts:
                facts.row(label, self._cat_value(value), wrap_label=True)
            box.append(facts.grid)
        if character.notice:   # a la vista y tal cual: de quién son y quién ha escrito la ficha
            notice = Gtk.Box(spacing=8, css_classes=["char-notice"])
            notice.append(Gtk.Image(icon_name=pick_icon("dialog-information-symbolic"), valign=Gtk.Align.START))
            notice.append(self._cat_text(character.notice))
            box.append(notice)
        for section in character.sections:
            self._cat_section_title(box, section.title)
            for paragraph in section.paragraphs:
                box.append(self._cat_text(paragraph, "char-text"))
        if len(character.images) > 1:   # las demás, solo si se piden: son una petición cada una
            self._cat_section_title(box, _("Más imágenes"))
            gallery = self._cat_flow()
            gallery.set_max_children_per_line(3)
            more = Gtk.Button(label=_("Ver más imágenes ({count})").format(count=len(character.images) - 1),
                              halign=Gtk.Align.START)
            more.connect("clicked", lambda b: self._cat_more_images(b, gallery, character.images[1:]))
            box.append(more)
            box.append(gallery)
        self._cat_set_content(box)

    def _cat_fill_gallery(self, gallery, images: list[tuple[bytes, str]]):
        for data, caption in images:
            if (picture := self._cat_picture(data)) is not None:
                item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                item.append(zoom_button(picture, _("Ver la imagen en grande"),
                                        lambda d=data, c=caption: self._cat_enlarge(
                                            d, c or self.preview_title.get_text(), None)))
                item.append(self._cat_text(caption, "dim-label"))
                gallery.append(item)

    def _cat_more_images(self, button, gallery, wanted):
        button.set_sensitive(False)
        load = self._cat_load

        def run():
            with self._cat_lock:
                found = self._cat_images(self._cat_clients["Universo Marvel"], wanted)

            def done():
                if load == self._cat_load:
                    self._cat_fill_gallery(gallery, found)
                    button.set_visible(len(found) < len(wanted))
                    button.set_sensitive(True)
            later(done)
        Thread(target=run, daemon=True).start()

    @staticmethod
    def _cat_text(text: str, css: str = ""):
        return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True,
                         max_width_chars=40, css_classes=[css] if css else [])

    @staticmethod
    def _other_character(action) -> Gtk.Widget:
        """Al pie de una ficha, discreto: cambiar la que se asocia a este personaje."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=6, margin_bottom=6)
        box.append(Gtk.Separator())
        line = Gtk.Box(spacing=8)
        line.append(Gtk.Image(icon_name=pick_icon("system-search-symbolic", "edit-find-symbolic")))
        line.append(Gtk.Label(label=_("¿No es este personaje? Buscar otro"), wrap=True, max_width_chars=30))
        button = Gtk.Button(child=line, halign=Gtk.Align.CENTER, css_classes=["flat", "other-character"],
                            tooltip_text=_("Elige otra ficha para este personaje: se recordará, y no se borra nada"))
        button.connect("clicked", lambda _b: action())
        box.append(button)
        return box

    def _use_catalog_ficha(self):
        """La ficha que se ve pasa a ser el resultado elegido, con todos sus datos."""
        if self._cat_site == "ComicVine":   # su índice no usa `_cat_collection`: la ficha vista queda aparte
            self._cv_use_previewed()
            return
        page, title, collection = self._cat_page, self._cat_title, self._cat_collection
        if not page or not title:
            return
        if self._cat_site == "GCD":   # ya está entero en local: se elige al momento
            self._set_shown_ficha(None)
            self._use_gcd_ficha(gcd_issue_id(page))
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
        self._set_shown_ficha(None)
        self.results.unselect_all()
        self.selected = stub
        self._resolve_catalog(stub)
