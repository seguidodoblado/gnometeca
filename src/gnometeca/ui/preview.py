"""Panel derecho: ficha web o nativa de la fuente elegida."""
import json
from dataclasses import asdict
from pathlib import Path
from threading import Thread

from .. import tebeosfera as tebeosfera_site
from ..comicvine import ComicVineClient, ComicVineError
from ..gcd import issue_id_from_url
from ..gcd_api import GcdApiClient, GcdApiError
from ..i18n import _
from ..identify import (
    CATALOG_SOURCES,
    Candidate,
    alternative_candidate,
    attach_cover,
    comicvine_alternative_candidate,
    comicvine_issue_candidate,
    comicvine_issue_detail,
    ficha_key,
    gcd_issue_candidate,
    marvel_issue_candidate,
    page_candidate,
    tebeosfera_alternative,
    tebeosfera_entry,
    tebeosfera_issue_candidate,
    tebeosfera_page_candidate,
)
from ..metaform import LABELS
from ..settings import (
    TEBEOSFERA_DB,
    UNIVERSOMARVEL_DB,
)
from ..tebeosfera import TebeosferaClient, TebeosferaError, TebeosferaIndex
from ..universomarvel import Entry as MarvelEntry
from ..universomarvel import (
    UniversoMarvelClient,
    UniversoMarvelError,
    UniversoMarvelIndex,
    ficha_page,
)
from . import webfilter
from .constants import (
    ASSISTANT_WIDTH,
    COVER_WIDTH,
    GCD_HOST,
    GCD_SITE,
    GCSTAR_ICONS,
    MAX_ALTERNATIVES,
    MIN_PANEL_WIDTH,
    PANEL_FRAME,
    PANEL_MARGIN,
    PREVIEW_WIDTH,
    WINDOW_WIDTH,
)
from .recordlayout import WIDE
from .widgets import (
    Gdk,
    GLib,
    Gtk,
    MetaTable,
    Pango,
    gi,
    icon_button,
    later,
    meta_cell,
    pick_icon,
    webkit_available,
)

# antes de que la ficha salte a sus tres columnas (RecordLayout.WIDE): eso se reserva a «Ocupar también el centro»,
# así que a mano el panel no se deja arrastrar tan ancho. El margen de 20 cubre el hueco entre el ancho del panel y
# el de la ficha que muestra (unos 30 px de márgenes y barra de desplazamiento), con algo de holgura
DRAG_PREVIEW_LIMIT = WIDE + 20


class PreviewMixin:
    def _preview_panel(self):
        self.preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False)
        self.preview.set_size_request(PREVIEW_WIDTH, -1)
        header = Gtk.Box(spacing=8)
        self.preview_title = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)   # se recorta antes que ensanchar el panel
        self.assistant_back = icon_button(("go-previous-symbolic",), _("Volver a {name}").format(name=self.settings.shown_name),
                                          visible=False)
        self.assistant_back.connect("clicked", lambda _b: self._open_preview(
            self.settings.shown_name, "", "assistant", ASSISTANT_WIDTH))
        # y a la inversa: desde el asistente, a lo que enseñaba el panel, sin cerrar la conversación
        self._panel_page, self._before_assistant = "", None
        self.ficha_back = icon_button(("go-previous-symbolic",), _("Volver a la ficha"), visible=False)
        self.ficha_back.connect("clicked", lambda _b: self._back_to_ficha())
        self.preview_link = Gtk.LinkButton(uri=GCD_SITE)
        self.preview_link.set_child(Gtk.Image(icon_name=pick_icon("web-browser-symbolic", "external-link-symbolic",
                                                                  "applications-internet-symbolic"), pixel_size=24))
        self.preview_link.set_tooltip_text(_("Abrir en el navegador"))
        self.use_ficha = Gtk.Button(label=_("Usar esta ficha"), visible=False, css_classes=["suggested-action"], tooltip_text=(
            _("Es la ficha de un ejemplar de Universo Marvel, Tebeosfera o GCD: la usa para rellenar los metadatos")))
        self.use_ficha.connect("clicked", self._use_web_ficha)
        self._ficha_shown: tuple[str, str] | None = None   # la ficha de un ejemplar que se ve en el panel
        close = Gtk.Button(icon_name=pick_icon("window-close-symbolic"), tooltip_text=_("Cerrar el panel"))
        close.connect("clicked", self._close_preview)
        # todo el centro, sin la portada ni la búsqueda: para trabajar con un personaje o con el asistente
        self._expanded: int | None = None   # dónde estaba el divisor antes de ocupar el centro
        self.expand_button = Gtk.ToggleButton(icon_name=pick_icon("sidebar-show-symbolic", "view-fullscreen-symbolic"),
                                              tooltip_text=_("Ocupar también el centro"))
        self.expand_button.connect("toggled", lambda b: self._expand_panel(b.get_active()))
        for widget in (self.preview_title, self.use_ficha, self.preview_link, self.assistant_back,
                       self.ficha_back, self.expand_button, close):
            header.append(widget)
        # hhomogeneous=False: solo la página visible cuenta para el ancho (por defecto un Stack reserva el de la más ancha,
        # aunque esté oculta, y tras usar el asistente el panel de WebKit seguía ocupando su ancho)
        self.preview_stack = Gtk.Stack(vexpand=True, hhomogeneous=False)
        self.preview_stack.add_named(self._native_view(), "native")
        self.preview_stack.add_named(self._catalog_view(), "catalog")
        self.preview_stack.add_named(self._local_view(), "local")
        self.preview_stack.add_named(self._characters_view(), "characters")
        # un margen a la izquierda, para que nada quede pegado al separador. Va en cada parte y no en el panel: así queda
        # dentro de su ancho en vez de sumarse a él
        header.set_margin_start(PANEL_MARGIN)
        self.preview.append(header)
        # la ficha que se ve ya es la elegida: se dice, y desde aquí se completan los metadatos las veces que haga falta
        self.ficha_used = Gtk.Box(spacing=10, visible=False, css_classes=["ficha-used"], margin_top=2, margin_bottom=4,
                                  margin_end=4)
        self.ficha_used.append(Gtk.Label(label="✓", css_classes=["ficha-used-check"], valign=Gtk.Align.CENTER))
        state = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        state.append(Gtk.Label(label=_("Ficha en uso"), xalign=0, wrap=True, css_classes=["heading"]))
        state.append(Gtk.Label(label=_("La que usa «Catalogar»"), xalign=0, wrap=True, css_classes=["ficha-used-hint"]))
        self.ficha_used.append(state)
        self.ficha_metadata = icon_button(("document-properties-symbolic", "document-edit-symbolic"),
                                          _("Completar metadatos"), valign=Gtk.Align.CENTER,
                                          css_classes=["suggested-action"])
        self.ficha_metadata.connect("clicked", self._metadata_file)
        self._strip_button(self.ficha_metadata)
        self.ficha_used.append(self.ficha_metadata)
        self.preview.append(self.ficha_used)
        self.ficha_used.set_margin_start(PANEL_MARGIN)
        self.preview.append(self._gcstar_strip())
        self.preview_stack.set_margin_start(PANEL_MARGIN)
        self.preview.append(self.preview_stack)
        return self.preview

    @staticmethod
    def _strip_button(button):
        """El texto del botón de una franja salta de línea: en una sola, con la letra grande ensanchaba el panel."""
        label = button.label_widget
        label.set_wrap(True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_natural_wrap_mode(Gtk.NaturalWrapMode.NONE)
        label.set_justify(Gtk.Justification.CENTER)

    def _gcstar_strip(self):
        """Debajo de «Ficha en uso», en azul: si el cómic está ya en tu GCstar y el botón para transferirlo."""
        self.ficha_gcstar = Gtk.Box(spacing=10, visible=False, css_classes=["ficha-gcstar"], margin_bottom=4,
                                    margin_start=PANEL_MARGIN, margin_end=4)
        self.ficha_gcstar.append(Gtk.Image(icon_name=pick_icon(*GCSTAR_ICONS), pixel_size=16, valign=Gtk.Align.CENTER,
                                           css_classes=["ficha-gcstar-mark"]))
        state = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        state.append(Gtk.Label(label="GCstar", xalign=0, wrap=True, css_classes=["heading"]))
        self.ficha_gcstar_state = Gtk.Label(xalign=0, wrap=True, max_width_chars=22, css_classes=["ficha-used-hint"])
        state.append(self.ficha_gcstar_state)
        self.ficha_gcstar.append(state)
        self.ficha_transfer = icon_button(GCSTAR_ICONS, _("Transferir a GCstar"), valign=Gtk.Align.CENTER,
                                          css_classes=["suggested-action", "ficha-gcstar-send"])
        self.ficha_transfer.connect("clicked", self._open_gcstar_transfer)
        self._strip_button(self.ficha_transfer)
        self.ficha_gcstar.append(self.ficha_transfer)
        return self.ficha_gcstar

    def _refresh_ficha_gcstar(self, target):
        done = target is not None and target in self._gcstar_transferred()
        collection = bool(self.settings.gcstar_path.strip())
        if done:
            state = _("Ya está en tu colección")
        elif target is None:
            state = _("Abre antes el cómic")
        elif not collection:
            state = _("Indica tu colección en Ajustes")
        else:
            state = _("Aún no está en tu colección")
        self.ficha_gcstar_state.set_text(state)
        self.ficha_transfer.set_sensitive(target is not None and collection and not done)

    def _set_shown_ficha(self, shown: tuple[str, str] | None):
        self._ficha_shown = shown
        self._refresh_ficha_actions()

    def _refresh_ficha_actions(self):
        """«✓ Ficha en uso» si la que se ve es la elegida; si es otra, «Usar esta ficha»."""
        shown = self._ficha_shown
        chosen = shown is not None and self.selected is not None and ficha_key(self.selected) == shown
        self.ficha_used.set_visible(chosen)
        self.ficha_gcstar.set_visible(chosen)
        self.use_ficha.set_visible(shown is not None and not chosen)
        target = self._normalize_target()
        if chosen:
            self._refresh_ficha_gcstar(target)
        ready = target is not None
        self.ficha_metadata.set_sensitive(ready)
        self.ficha_metadata.set_tooltip_text(
            _("Abre la ventana de metadatos con los datos de esta ficha; no se escribe nada hasta que lo confirmes")
            if ready else _("Abre antes un cómic CBR o CBZ, o elige uno de «Mi colección»"))

    def _row_activated(self, _box, row):
        """Volver a pulsar la fila ya elegida enseña otra vez su ficha: la selección no cambia y no avisaría."""
        if row is not self._just_selected:
            self._row_selected(self.results, row)

    def _forget_just_selected(self) -> bool:
        self._just_selected = None
        return False

    def _native_view(self):
        """Ficha propia para ComicVine: su web va cargada de publicidad, la API da lo necesario."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        table = MetaTable()
        table.grid.set_margin_end(10)
        self.native_values = {}
        for key, label in (("name", _("Nombre")), ("year", _("Año")), ("issue", _("Número"))):
            value = meta_cell("", "meta-value", selectable=True, hexpand=True)
            table.row(label, value)
            self.native_values[key] = value
        self.native_facts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)   # créditos, personajes… si hay
        self.native_picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN, vexpand=True)
        attribution = self._attribution("ComicVine", "https://comicvine.gamespot.com/")
        for widget in (table.grid, self.native_facts, self.native_picture, attribution):
            box.append(widget)
        # con créditos, personajes y resumen puede pedir más alto que la pantalla (como el resto de páginas del
        # panel): sin esto, pedía ensanchar/estirar la ventana entera y rompía el maximizado
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(box)
        scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        return scroll

    def _fill_native_facts(self, candidate: Candidate):
        """Lo que trae la ficha del número además de nombre, año y número: editorial, créditos, personajes, equipos,
        saga, lugares y resumen (todo menos las fechas exactas, que ya están arriba)."""
        while (child := self.native_facts.get_first_child()) is not None:
            self.native_facts.remove(child)
        rows = [(_("Editorial"), candidate.publisher)]
        rows += [(LABELS.get(key, key), candidate.extra.get(key, "")) for key in (
            "StoryArc", "Writer", "Penciller", "Inker", "Colorist", "Letterer", "CoverArtist", "Editor",
            "Translator", "Characters", "Teams", "Locations")]
        present = [(label, value) for label, value in rows if value]
        if present:
            table = MetaTable()
            table.grid.set_margin_end(10)
            for label, value in present:
                table.row(label, meta_cell(value, "meta-value", selectable=True, hexpand=True))
            self.native_facts.append(table.grid)
        if summary := candidate.extra.get("Summary", ""):
            self.native_facts.append(Gtk.Label(label=summary, xalign=0, wrap=True, max_width_chars=40,
                                               css_classes=["dim-label"]))

    def _row_selected(self, _box, row):
        self._just_selected = row   # el mismo clic avisa además de que la fila se ha activado
        GLib.idle_add(self._forget_just_selected)
        if row is None or row.get_index() >= len(self.candidates):
            self.selected = None
            self._update_normalize()
            return
        candidate = self.candidates[row.get_index()]
        self.selected = candidate
        self._update_normalize()
        if candidate.path is not None:   # un archivo tuyo: qué tienes, en vez de una ficha de internet
            self._show_local(candidate.path)
        elif candidate.source == "ComicVine" and candidate.extra.get("level") == "series":
            if self._is_single_issue(candidate) or self.number.get_text().strip():
                self._resolve_catalog(candidate)
            else:
                self._show_comicvine_series(candidate)   # su índice de números, para elegir con un clic
        elif candidate.source == "ComicVine":
            self._show_native(candidate)
        elif candidate.source in CATALOG_SOURCES and candidate.extra.get("level") == "series" and (
                self._is_single_issue(candidate) or self.number.get_text().strip()):
            self._resolve_catalog(candidate)
        elif candidate.source in CATALOG_SOURCES:   # panel propio: la colección o la ficha, sin la web
            if candidate.extra.get("level") == "series" and not self._is_single_issue(candidate):
                self._show_catalog_series(candidate)
            elif candidate.extra.get("level") != "series" and candidate.extra.get("page"):
                self._show_catalog_ficha(candidate)
        elif candidate.source == "GCD":
            self._show_gcd(candidate)

    def _show_gcd(self, candidate: Candidate):
        """La ficha o la colección de GCD en el panel propio; un número que no está en el índice local (el que se trajo
        de su API) solo se puede ver en la web."""
        issue_id = candidate.extra.get("issue_id", "")
        if "ApiIssueDetails" in candidate.extra:
            if webkit_available():
                self._show_web(candidate.url, _("Ficha de Grand Comics Database"))
            else:
                Gtk.UriLauncher.new(candidate.url).launch(self, None, lambda *_args: None)
        elif issue_id:
            self._show_catalog_ficha(candidate)
        elif candidate.series_id:
            self._show_catalog_series(candidate)

    @staticmethod
    def _is_single_issue(series: Candidate) -> bool:
        """Un candidato de nivel «serie» que ya es la ficha de un número (un especial, un libro, o una fila elegida
        del índice de una serie de ComicVine, que ya trae su número): no pide número."""
        if series.source == "ComicVine":
            return bool(series.number)
        if series.source == "Tebeosfera":
            return bool(series.extra.get("single"))
        return series.extra["page"].startswith("esp/")

    def _resolve_catalog(self, series: Candidate):
        """Consulta (una sola vez: luego queda en la base local) la ficha del número escrito de una serie de
        Universo Marvel o Tebeosfera, y la pone entre los resultados como un candidato con sus datos."""
        number = self.number.get_text().strip()
        site = series.source
        single = self._is_single_issue(series)
        self._marvel_request += 1
        request = self._marvel_request
        self._start_search_progress("marvel")
        image = self.image   # la portada abierta, para compararla con la de la ficha
        self.status.set_text(_("Consultando la ficha en {site}…").format(site=site) if single else
                             _("Buscando el nº {number} de «{series_title}» en {site}…").format(
                                 number=number, series_title=series.title, site=site) if number else
                             _("Consultando el índice de «{series_title}» en {site}…").format(
                                 series_title=series.title, site=site))

        def run():
            fetch = (self._fetch_comicvine if site == "ComicVine" else
                     self._fetch_tebeosfera if site == "Tebeosfera" else self._fetch_marvel)
            try:
                candidate, others = fetch(series, number, image)
            except (UniversoMarvelError, TebeosferaError, ComicVineError, OSError) as error:
                later(self._marvel_resolved, request, series, None, _("No se pudo consultar {site}: {error}").format(site=site, error=error))
                return
            if candidate is None:
                problem = (_("«{series_title}» no tiene el nº {number} en {site} (o no está catalogado todavía).").format(
                    series_title=series.title, number=number, site=site) if number else
                    _("Elige un número de «{series_title}» en la lista.").format(series_title=series.title))
                later(self._marvel_resolved, request, series, None,
                      problem + (_(" Elige una de sus fichas en la lista.") if others and number else ""), others)
            else:
                later(self._marvel_resolved, request, series, candidate, "")
        Thread(target=run, daemon=True).start()

    @staticmethod
    def _fetch_marvel(series: Candidate, number: str, image) -> tuple[Candidate | None, list[Candidate]]:
        entry = MarvelEntry(series.extra.get("index_publisher", ""), series.extra.get("section", ""), series.title,
                            series.extra["page"])
        client = UniversoMarvelClient(UniversoMarvelIndex(UNIVERSOMARVEL_DB))
        issue = client.find_issue(entry, number)
        if issue is None:
            # una serie que lista sus fichas por título (Amalgam…) no tiene «nº 1»: se ofrecen tal cual
            others = [i for i in client.series_issues(entry) if i.page.startswith("esp/")][:MAX_ALTERNATIVES]
            return None, [alternative_candidate(entry, i) for i in others]
        ficha = client.ficha(issue.page)
        candidate = marvel_issue_candidate(entry, issue, ficha)
        try:   # la portada: una petición más la primera vez; si falla, la ficha vale igual
            if ficha.cover_image:
                attach_cover(candidate, client.cover(ficha.cover_image), image)
        except (UniversoMarvelError, OSError):
            pass
        return candidate, []

    @staticmethod
    def _fetch_tebeosfera(series: Candidate, number: str, image) -> tuple[Candidate | None, list[Candidate]]:
        entry = tebeosfera_entry(series)
        client = TebeosferaClient(TebeosferaIndex(TEBEOSFERA_DB))
        issue = client.find_issue(entry, number)
        if issue is None:   # los números más cercanos al escrito, para elegir a mano
            return None, [tebeosfera_alternative(entry, i) for i in client.nearest(entry, number, MAX_ALTERNATIVES)]
        ficha = client.ficha(issue.page)
        candidate = tebeosfera_issue_candidate(entry, issue, ficha)
        try:
            if ficha.cover_image:
                attach_cover(candidate, client.cover(ficha.cover_image), image)
        except (TebeosferaError, OSError):
            pass
        return candidate, []

    def _fetch_comicvine(self, series: Candidate, number: str, image) -> tuple[Candidate | None, list[Candidate]]:
        """A diferencia de Marvel/Tebeosfera (con índice local), aquí «lo más cercano al número» no es posible sin
        traer el índice entero: se ofrece sencillamente el principio de la serie, por número."""
        client = ComicVineClient(self.settings.api_key.strip())
        volume_id = int(series.extra.get("volume_id") or 0)
        wanted = series.number or number
        if wanted:
            candidate = self._comicvine_find_issue(client, volume_id, wanted, series.publisher, image)
            if candidate is not None:
                return candidate, []
        found, _total = client.volume_issues(volume_id, limit=MAX_ALTERNATIVES)
        return None, [comicvine_alternative_candidate(series, item) for item in found]

    @staticmethod
    def _comicvine_find_issue(client, volume_id: int, number: str, publisher: str, image) -> Candidate | None:
        records = client.issues(volume_id, number)
        if not records:
            return None
        record = records[0]   # variantes de portada del mismo número no se distinguen aquí
        candidate = comicvine_issue_candidate(comicvine_issue_detail(client, record), publisher)
        image_dict = record.get("image") or {}
        url = image_dict.get("medium_url") or image_dict.get("small_url")
        if url:
            try:
                attach_cover(candidate, client.download(url), image)
            except (ComicVineError, OSError):
                pass
        return candidate

    # ---- Índice de una serie de ComicVine (sin número escrito) ----------------------------------
    def _show_comicvine_series(self, series: Candidate):
        """Sus números, como botones, igual que ya pasa con Universo Marvel y Tebeosfera: elegir uno solo lo enseña
        (arriba, en una ficha breve); hace falta «Usar esta ficha» para que pase a ser el resultado."""
        self._cat_site = "ComicVine"
        self._cat_open(series.title, series.url)
        self.cat_bar.set_visible(False)
        self._cat_set_tabs([])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=4, margin_end=10)
        preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(preview)
        self._cat_set_content(box)
        self._cv_series_load(self._cat_load, series, box, preview, 0)

    def _cv_series_load(self, load: int, series: Candidate, box, preview, offset: int):
        from .catalog import ERRORS, new_client
        spinner = self._cat_text(_("Consultando…"), "dim-label")
        box.append(spinner)
        volume_id = int(series.extra.get("volume_id") or 0)
        key = self.settings.api_key.strip()

        def run():
            try:
                with self._cat_lock:
                    if "ComicVine" not in self._cat_clients:
                        self._cat_clients["ComicVine"] = new_client("ComicVine")
                    found, total = self._cat_clients["ComicVine"].volume_issues(key, volume_id, offset)
            except ERRORS as error:
                later(self._cv_series_failed, load, spinner, str(error))
            else:
                later(self._cv_series_put, load, series, box, preview, spinner, found, total, offset)
        Thread(target=run, daemon=True).start()

    def _cv_series_put(self, load: int, series: Candidate, box, preview, spinner, found: list, total: int,
                       offset: int):
        if load != self._cat_load or spinner.get_parent() is None:
            return
        box.remove(spinner)
        if not found and not offset:
            box.append(Gtk.Label(label=_("ComicVine no tiene números catalogados de esta serie."), xalign=0,
                                 wrap=True, max_width_chars=40, css_classes=["dim-label"]))
            return
        flow = self._cat_flow()
        buttons = {}
        for issue in found:
            button = Gtk.Button(label=issue.number or issue.name or "?", tooltip_text=issue.name or None)
            button.connect("clicked", lambda _b, i=issue: self._cv_series_pick(series, i, preview, buttons))
            flow.append(button)
            buttons[issue.number] = button
        box.append(flow)
        shown = offset + len(found)
        if shown < total:
            more = Gtk.Button(label=_("Cargar más ({shown} de {total})").format(shown=shown, total=total),
                              halign=Gtk.Align.START)
            more.connect("clicked", lambda _b: self._cv_series_more(load, series, box, preview, more, shown))
            box.append(more)

    def _cv_series_more(self, load: int, series: Candidate, box, preview, button, offset: int):
        box.remove(button)
        self._cv_series_load(load, series, box, preview, offset)

    def _cv_series_failed(self, load: int, spinner, problem: str):
        if load == self._cat_load and spinner.get_parent() is not None:
            spinner.set_text(_("No se pudo consultar: {problem}").format(problem=problem))

    def _cv_series_pick(self, series: Candidate, issue, preview, buttons: dict):
        """Pide y enseña esa ficha arriba del índice, sin elegirla todavía: hace falta «Usar esta ficha», igual que
        al elegir un número del índice de Universo Marvel o Tebeosfera."""
        for number, button in buttons.items():
            button.set_css_classes([] if number != issue.number else ["suggested-action"])
        while (child := preview.get_first_child()) is not None:
            preview.remove(child)
        preview.append(self._cat_text(_("Consultando la ficha…"), "dim-label"))
        self._cv_preview_request += 1
        request = self._cv_preview_request
        self._cv_previewed = None
        client = ComicVineClient(self.settings.api_key.strip())
        volume_id = int(series.extra.get("volume_id") or 0)
        image = self.image

        def run():
            try:
                candidate = self._comicvine_find_issue(client, volume_id, issue.number, series.publisher, image)
            except ComicVineError as error:
                later(self._cv_preview_failed, request, preview, str(error))
            else:
                later(self._cv_previewed_ready, request, series, preview, candidate)
        Thread(target=run, daemon=True).start()

    def _cv_preview_failed(self, request: int, preview, problem: str):
        if request != self._cv_preview_request:
            return
        while (child := preview.get_first_child()) is not None:
            preview.remove(child)
        preview.append(self._cat_text(_("No se pudo consultar: {problem}").format(problem=problem)))

    def _cv_previewed_ready(self, request: int, series: Candidate, preview, candidate: Candidate | None):
        if request != self._cv_preview_request or self.selected is not series:
            return
        while (child := preview.get_first_child()) is not None:
            preview.remove(child)
        if candidate is None:
            preview.append(self._cat_text(_("Ese número ya no está en ComicVine.")))
            return
        self._cv_previewed = candidate
        row = Gtk.Box(spacing=10)
        if candidate.cover and (picture := self._cat_picture(candidate.cover)) is not None:
            picture.set_size_request(170, 260)   # como el resto de portadas del catálogo (catalog.COVER_SIZE)
            row.append(picture)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        text.append(Gtk.Label(label=candidate.title, xalign=0, wrap=True, max_width_chars=40, css_classes=["heading"]))
        if candidate.subtitle:
            text.append(Gtk.Label(label=candidate.subtitle, xalign=0, wrap=True, max_width_chars=40,
                                  css_classes=["dim-label"]))
        row.append(text)
        preview.append(row)
        self.preview_title.set_text(candidate.title)
        self.preview_link.set_uri(candidate.url or GCD_SITE)
        self.preview_link.set_visible(bool(candidate.url))
        self._set_shown_ficha(ficha_key(candidate))

    def _cv_use_previewed(self):
        """Confirma la ficha que se estaba viendo (sin elegir) del índice de ComicVine: pasa a ser el resultado."""
        candidate = self._cv_previewed
        if candidate is None:
            return
        series = self.selected
        self._set_shown_ficha(None)
        rest = [c for c in self.candidates if c is not series and ficha_key(c) != ficha_key(candidate)]
        self._show_candidates([candidate, *rest])
        self._select_candidate(candidate)

    def _marvel_resolved(self, request: int, series: Candidate, candidate: Candidate | None, problem: str,
                         alternatives: list[Candidate] = ()):
        if request != self._marvel_request:
            return   # lo ha sustituido otra consulta (o se ha limpiado): ella se ocupa de la barra
        self._stop_search_progress("marvel")
        if self.selected is not series:
            return   # se ha elegido otra cosa mientras tanto
        if candidate is None:
            if alternatives:   # las fichas de esa serie, para elegir una (la serie deja de estar elegida)
                rest = [c for c in self.candidates if c is not series]
                self._show_candidates([*alternatives, *rest])
            elif series.source != "ComicVine" and not self._is_single_issue(series):
                self._show_catalog_series(series)   # sus números, para elegir con un clic
            self.status.set_text(problem)
            return
        rest = [c for c in self.candidates if c is not series and ficha_key(c) != ficha_key(candidate)]
        self._show_candidates([candidate, *rest])
        self._select_candidate(candidate)
        match = _(" · {candidate_similarity:.0%} de parecido con tu portada").format(candidate_similarity=candidate.similarity) if candidate.similarity is not None else ""
        self.status.set_text(_("Ficha de {candidate_source}: {candidate_title} · {candidate_subtitle}{match}").format(candidate_source=candidate.source, candidate_title=candidate.title, candidate_subtitle=candidate.subtitle, match=match))

    def _screen_width(self) -> int | None:
        monitor = Gdk.Display.get_default().get_monitor_at_surface(self.get_surface()) if self.get_surface() else None
        return monitor.get_geometry().width if monitor is not None else None

    def _panel_room(self, wanted: int) -> int:
        """El ancho que puede tener el panel derecho sin que la ventana se salga de la pantalla: lo que se pide, o lo
        que quede tras lo mínimo que necesita la parte izquierda (con tu tamaño de letra puede ser más que aquí)."""
        screen = self._screen_width()
        if screen is None:
            return wanted
        left_minimum = self.body.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        return max(MIN_PANEL_WIDTH, min(wanted, screen - left_minimum - PANEL_FRAME))

    def _expand_panel(self, expand: bool):
        """El panel ocupa todo el centro: al pulsarlo ya no te preocupa el cómic que buscabas, así que la portada se
        oculta igual que la búsqueda y los resultados."""
        if expand == (self._expanded is not None):
            return
        paned, body = self.panel_paned, self.body
        self._placing = True
        if expand:
            if self._layout_timer:   # un ancho recién movido, antes de dejar de medirlo
                GLib.source_remove(self._layout_timer)
                self._remember_layout()
            self._expanded = paned.get_position()
            body.set_visible(False)
            paned.set_resize_start_child(False)
            paned.set_resize_end_child(True)
            paned.set_position(0)
        else:
            position, self._expanded = self._expanded, None
            body.set_visible(True)
            paned.set_resize_start_child(True)
            paned.set_resize_end_child(False)
            paned.set_position(position)
        self._placing = False
        self.expand_button.set_icon_name(pick_icon("sidebar-show-symbolic", "view-fullscreen-symbolic"))
        self.expand_button.set_tooltip_text(_("Volver a ver el centro") if expand else _("Ocupar también el centro"))

    def _layout_changed(self):
        """Has movido un divisor (el de la portada o el del panel): lo tope aquí mismo, para que arrastrando no se
        llegue a las tres columnas, y, pasado un momento (sin guardar a cada píxel), se recuerda el ancho que
        dejaste."""
        if self._placing or self._expanded is not None:   # a todo el ancho no es una medida que recordar
            return
        self._cap_drag_width()
        if self._layout_timer:
            GLib.source_remove(self._layout_timer)
        self._layout_timer = GLib.timeout_add(400, self._remember_layout)

    def _cap_drag_width(self):
        """Arrastrando a mano, el panel no debe ensancharse hasta el punto de que la ficha salte a sus tres
        columnas: esa versión se reserva al botón de «Ocupar también el centro». Solo la página «catalog» enseña
        una ficha con esa disposición: en las demás, de sobra se puede arrastrar tan ancho como se quiera."""
        if self._panel_page != "catalog":
            return
        paned = self.panel_paned
        width = paned.get_width()
        if width <= 0:   # antes de dibujarse no mide nada
            return
        margins = paned.get_start_child().get_margin_end()
        minimum = width - DRAG_PREVIEW_LIMIT - margins
        if paned.get_position() < minimum:
            self._placing = True
            paned.set_position(minimum)
            self._placing = False

    def _remember_layout(self) -> bool:
        self._layout_timer = 0
        if self._expanded is not None:
            return False
        before = (self.settings.cover_width, dict(self.settings.panel_widths))
        cover = self.body.get_start_child().get_width()
        if cover > 0:   # antes de dibujarse no mide nada: no es que lo hayas dejado en el de serie
            self.settings.cover_width = cover if cover > COVER_WIDTH + 16 else 0   # cerca del de serie, nada que guardar
        if self.preview.get_visible() and self._panel_page and self.preview.get_width() > 0:
            panel = self.preview.get_width()
            if panel > self.preview.get_size_request()[0] + 16:   # a unos píxeles del de serie, es el de serie
                self.settings.panel_widths[self._panel_page] = panel
            else:
                self.settings.panel_widths.pop(self._panel_page, None)
        if (self.settings.cover_width, self.settings.panel_widths) == before:
            return False   # reescribir los ajustes sin cambios haría una copia de seguridad en cada cierre
        try:
            self.settings.save()
        except OSError:
            pass   # el ancho es una comodidad: si no se puede guardar, se queda para esta sesión
        return False

    def _widen_panel(self, page: str):
        """Al abrir un panel, el divisor se coloca donde lo dejaste la última vez (si fue más ancho que el de serie)."""
        if self._widen_timer:   # una apertura anterior que aún no había colocado el divisor: ya no vale
            GLib.source_remove(self._widen_timer)
            self._widen_timer = 0
        wanted = self.settings.panel_widths.get(page, 0)
        if wanted <= self.preview.get_size_request()[0]:
            return
        tries = [0]

        def place() -> bool:
            tries[0] += 1
            total, shown = self.panel_paned.get_width(), self.preview.get_width()
            if not self.preview.get_visible():
                self._widen_timer = 0
                return False
            if total <= 0 or shown <= 0:   # la ventana aún está creciendo para dar sitio al panel
                if tries[0] < 40:
                    return True
                self._widen_timer = 0
                return False
            handle = total - self.body.get_width() - shown
            room = total - self.body.measure(Gtk.Orientation.HORIZONTAL, -1)[0] - handle
            # se mueve el divisor solo lo que le falta al panel: calculando la posición desde cero, el margen del
            # centro se sumaba cada vez y el panel crecía un poco al cambiar de fuente
            if (missing := min(wanted, room) - shown) > 0:
                self._placing = True
                self.panel_paned.set_position(self.panel_paned.get_position() - missing)
                self._placing = False
            self._widen_timer = 0
            return False
        self._widen_timer = GLib.timeout_add(50, place)

    def _resize_for_panel(self, delta: int):
        """La ventana crece o se encoge lo que el panel, pero nunca pasa del ancho de la pantalla y, si está maximizada
        o a pantalla completa, no se toca: el panel se reparte el ancho que ya hay."""
        if self.is_maximized() or self.is_fullscreen():
            return
        width = self.get_width() + delta
        if (screen := self._screen_width()) is not None:
            width = min(width, screen)
        self.set_default_size(max(width, WINDOW_WIDTH if delta < 0 else 0), self.get_height())

    def _open_preview(self, title: str, url: str, page: str, width: int = PREVIEW_WIDTH):
        width = self._panel_room(width)
        if page == "assistant" and self.preview.get_visible() and self._panel_page not in ("", "assistant"):
            # tal como está ahora: la ficha puede haber cambiado su título después de abrirse
            self._before_assistant = (self.preview_title.get_text(), self.preview_link.get_uri(), self._panel_page,
                                      self._panel_width, self.preview_link.get_visible(), self._ficha_shown)
        self._panel_page = page
        expanded = self._expanded is not None   # a todo el ancho se queda así al cambiar de página
        if not self.preview.get_visible():   # la ventana crece para no aplastar la lista
            self._resize_for_panel(width)
            self.preview.set_visible(True)
        elif width != self._panel_width and not expanded:
            self._resize_for_panel(width - self._panel_width)
        self._panel_width = width
        self.preview.set_size_request(width, -1)
        if not expanded:
            self._widen_panel(page)
        self.preview_title.set_text(title)
        self.preview_link.set_uri(url or GCD_SITE)
        self.preview_link.set_visible(bool(url))
        self.preview_stack.set_visible_child_name(page)
        if page != "web":
            self._set_shown_ficha(None)
        if page != "catalog":
            self._cat_load += 1   # lo que aún llegue del panel propio ya no se enseña
        self.assistant_back.set_visible(self.assistant_box is not None and page != "assistant")
        self.ficha_back.set_visible(page == "assistant" and self._before_assistant is not None)

    def _back_to_ficha(self):
        title, url, page, width, linked, shown = self._before_assistant
        self._open_preview(title, url, page, width)
        self.preview_link.set_visible(linked)
        self._set_shown_ficha(shown)

    def _show_web(self, url: str, title: str = _("Ficha de Grand Comics Database")):
        if self.webview is None:
            gi.require_version("WebKit", "6.0")
            from gi.repository import WebKit
            data, cache = (Path(base()) / "gnometeca" / "webkit"
                           for base in (GLib.get_user_data_dir, GLib.get_user_cache_dir))
            data.mkdir(parents=True, exist_ok=True)
            cache.mkdir(parents=True, exist_ok=True)
            # Sesión propia y persistente (no la de tu navegador): guarda la cookie de Cloudflare
            # y evita repetir su comprobación en cada ficha.
            session = WebKit.NetworkSession.new(str(data), str(cache))
            session.get_website_data_manager().set_favicons_enabled(True)   # desactivados por defecto
            # sin cookies en disco (el panel no guarda ninguna) y, con las reglas de `webfilter`, sin cookies de las webs
            (data / "cookies.sqlite").unlink(missing_ok=True)   # las que dejó la versión anterior
            self.webview = WebKit.WebView(network_session=session, vexpand=True)
            self.webview.connect("notify::favicon", self._favicon_changed)
            self.webview.connect("notify::uri", self._web_uri_changed)
            self.preview_stack.add_named(self.webview, "web")
            self._web_filter_ready = False
            store = WebKit.UserContentFilterStore.new(str(cache / "filters"))
            store.save("tebeosfera", GLib.Bytes.new(webfilter.rules_json()), None, self._web_filter_saved)
        self._open_preview(title, url, "web")
        self._web_pending = url
        if self._web_filter_ready:
            self.webview.load_uri(url)   # si no, se carga en cuanto están compiladas las reglas (unos milisegundos)

    def _web_filter_saved(self, store, result):
        """Las reglas de bloqueo (ver `webfilter`) ya están compiladas: se aplican y se carga la página pedida. Si no se
        pudieron compilar, la página carga igual, sin bloqueos."""
        try:
            self.webview.get_user_content_manager().add_filter(store.save_finish(result))
        except GLib.Error:
            pass
        self._web_filter_ready = True
        if self._web_pending:
            self.webview.load_uri(self._web_pending)

    @staticmethod
    def _catalog_page(uri: str) -> tuple[str, str]:
        """(fuente, ruta o id) si `uri` es la ficha de un ejemplar de Universo Marvel, Tebeosfera o GCD; si no, vacío."""
        if page := ficha_page(uri):
            return "Universo Marvel", page
        if page := tebeosfera_site.ficha_page(uri):
            return "Tebeosfera", page
        if (issue_id := issue_id_from_url(uri)) is not None:
            return "GCD", str(issue_id)
        return "", ""

    def _web_uri_changed(self, webview, _param):
        """Al navegar hasta la ficha de un ejemplar, se ofrece usarla (o se dice que ya está en uso)."""
        if self.preview_stack.get_visible_child_name() != "web":
            return   # la web se quedó cargando por detrás de otra página del panel
        site, page = self._catalog_page(webview.get_uri())
        self._set_shown_ficha((site, page) if page else None)

    def _use_web_ficha(self, _button):
        """La ficha que se ve en el panel pasa a ser el resultado elegido, con todos sus datos."""
        if self.preview_stack.get_visible_child_name() == "catalog":
            self._use_catalog_ficha()
            return
        site, page = self._catalog_page(self.webview.get_uri())
        if not page:
            return
        self._set_shown_ficha(None)
        if site == "GCD":
            self._use_gcd_ficha(int(page))
            return
        title = self.webview.get_title() or page
        stub = tebeosfera_page_candidate(title, page) if site == "Tebeosfera" else page_candidate(title, page)
        self.results.unselect_all()
        self.selected = stub
        self._resolve_catalog(stub)

    def _use_gcd_ficha(self, issue_id: int):
        """GCD ya está entero en local: al contrario que Universo Marvel y Tebeosfera, no hace falta consultar nada,
        así que se resuelve al momento. Si el número no está en el índice (uno nuevo, o de un país que no se
        importa), se consulta como último recurso su API pública."""
        gcd = self._gcd()
        hit = gcd.issue_by_id(issue_id) if gcd is not None else None
        if hit is not None:
            self._show_gcd_candidate(gcd_issue_candidate(hit))
            return
        self._gcd_api_request += 1
        request = self._gcd_api_request
        self._start_search_progress("gcd_api")
        self.status.set_text(_("Ese número no está en tu índice de GCD: consultando su API pública…"))

        def run():
            try:
                hit, details = GcdApiClient().issue(issue_id)
            except GcdApiError as error:
                later(self._gcd_api_resolved, request, None, None, str(error))
            else:
                later(self._gcd_api_resolved, request, hit, details, "")
        Thread(target=run, daemon=True).start()

    def _gcd_api_resolved(self, request: int, hit, details, problem: str):
        if request != self._gcd_api_request:
            return   # se ha limpiado o elegido otra cosa mientras tanto
        self._stop_search_progress("gcd_api")
        if hit is None:
            self.status.set_text(_("No se pudo consultar la API pública de GCD: {problem}").format(problem=problem))
            return
        candidate = gcd_issue_candidate(hit)
        candidate.extra["ApiIssueDetails"] = json.dumps(asdict(details), ensure_ascii=False)
        self._show_gcd_candidate(candidate)

    def _select_candidate(self, candidate: Candidate):
        at = next(number for number, found in enumerate(self.candidates) if found is candidate)
        self.results.select_row(self.results.get_row_at_index(at))

    def _show_gcd_candidate(self, candidate: Candidate):
        self._show_candidates([candidate, *(c for c in self.candidates if ficha_key(c) != ficha_key(candidate))])
        self._select_candidate(candidate)
        self.status.set_text(_("Ficha de GCD: {candidate_title} · {candidate_subtitle}").format(candidate_title=candidate.title, candidate_subtitle=candidate.subtitle))

    def _favicon_changed(self, webview, _param):
        """comics.org bloquea la descarga directa de su icono; el motor del panel sí lo recibe al mostrar una ficha."""
        texture = webview.get_favicon()
        if texture is None or GCD_HOST not in (webview.get_uri() or ""):
            return
        target = self.icon_dir / f"{GCD_HOST}.png"
        if not target.exists():
            self.icon_dir.mkdir(parents=True, exist_ok=True)
            texture.save_to_png(str(target))
            (self.icon_dir / f"{GCD_HOST}.none").unlink(missing_ok=True)
            self._icon_ready(GCD_HOST, target)

    def _show_native(self, candidate: Candidate):
        name = candidate.series or candidate.title
        if candidate.issue_name:
            name += f" — {candidate.issue_name}"
        shown = {"name": name, "year": candidate.year or "—",
                 "issue": f"#{candidate.number}" if candidate.number else "—"}
        for key, text in shown.items():
            self.native_values[key].set_text(text)
        self._fill_native_facts(candidate)
        self._set_picture(candidate.cover)   # la miniatura ya descargada, mientras llega la grande
        self._open_preview(_("Ficha de ComicVine"), candidate.url, "native")
        self._set_shown_ficha(ficha_key(candidate))
        self._native_url = candidate.image_url
        if candidate.image_url and candidate.image_url in self._big_covers:
            self._set_picture(self._big_covers[candidate.image_url])
        elif candidate.image_url and self.settings.api_key.strip():
            client = ComicVineClient(self.settings.api_key.strip())
            Thread(target=self._download_big, args=(client, candidate.image_url), daemon=True).start()

    def _download_big(self, client, url: str):
        try:
            data = client.download(url)
        except ComicVineError:
            return   # se queda la miniatura
        later(self._big_ready, url, data)

    def _big_ready(self, url: str, data: bytes):
        self._big_covers[url] = data
        if url == self._native_url:   # solo si sigue seleccionada esa sugerencia
            self._set_picture(data)

    def _set_picture(self, data: bytes | None):
        if not data:
            self.native_picture.set_paintable(None)
            return
        try:
            self.native_picture.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
        except GLib.Error:
            self.native_picture.set_paintable(None)

    def _close_preview(self, _button):
        self.expand_button.set_active(False)
        self._panel_page, self._before_assistant = "", None
        self._set_shown_ficha(None)
        self.ficha_back.set_visible(False)
        self._cat_load += 1
        if self.preview.get_visible():
            self._resize_for_panel(-self._panel_width)
            self.preview.set_visible(False)
        self._drop_assistant()
        if self.webview is not None:   # libera los procesos de WebKit
            self.preview_stack.remove(self.webview)
            self.webview = None
        self.results.unselect_all()
