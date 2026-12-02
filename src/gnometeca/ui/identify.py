"""Página «Identificar»: carga de la portada, búsqueda y lista de candidatos."""
from pathlib import Path
from threading import Thread

from ..comicinfo import MetadataError, read_info
from ..comicvine import ComicVineClient
from ..covers import (
    COMIC_EXTENSIONS,
    IMAGE_EXTENSIONS,
    cover_to_png,
    extract_cover,
    list_pages,
)
from ..gcd import GcdIndex
from ..i18n import _
from ..identify import (
    CATALOG_SOURCES,
    identify,
    search_gcd,
    search_marvel,
    search_tebeosfera,
)
from ..library import Library
from ..metadata import delete_info
from ..metaform import (
    describe_info,
    is_long_value,
    link_segments,
    split_header,
)
from ..settings import (
    GCD_DB,
    LIBRARY_DB,
    METADATA_LOG,
    TEBEOSFERA_DB,
    UNIVERSOMARVEL_DB,
)
from ..sources import GROUPS, SHOP_GROUPS, SHOPS, SOURCES, search_url, shop_url
from ..tebeosfera import TebeosferaIndex
from ..universomarvel import (
    UniversoMarvelIndex,
)
from .constants import (
    ASSISTANT_ICONS,
    CENTER_MIN_WIDTH,
    COMICVINE_HOST,
    COVER_WIDTH,
    FALLBACK_ICON,
    GCSTAR_ICONS,
    INITIAL_STATUS,
    LIVE_DELAY_MS,
    META_MAX_HEIGHT,
)
from .widgets import (
    Gdk,
    GLib,
    Gtk,
    MetaTable,
    icon_button,
    later,
    meta_cell,
    pick_icon,
)

TEXT_FIELDS = ("Summary", "Notes")


class IdentifyMixin:
    def _identify_page(self):
        page = self._box()
        controls = self._identify_controls()
        cover = self._identify_cover_column()
        side = self._identify_search_side()
        # dos divisores que se arrastran: la columna de la portada, a la izquierda, y el panel, a la derecha; ganan
        # ancho a costa del centro, hasta lo mínimo que este necesita
        body = self.body = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True, margin_end=12,
                                     shrink_start_child=False, shrink_end_child=False, resize_start_child=False)
        body.set_start_child(cover)
        body.set_end_child(side)
        if self.settings.cover_width > COVER_WIDTH:
            body.set_position(self.settings.cover_width)
        body.connect("notify::position", lambda *_args: self._layout_changed())
        paned = self.panel_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, vexpand=True, wide_handle=True,
                                             shrink_start_child=False, shrink_end_child=False,
                                             resize_end_child=False)
        paned.set_start_child(body)
        paned.set_end_child(self._preview_panel())
        paned.connect("notify::position", lambda *_args: self._layout_changed())
        for widget in (controls, self._chat_bar(), self.status, self.search_progress, paned):
            page.append(widget)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._dropped)
        page.add_controller(drop)
        return page

    def _identify_controls(self):
        """Barra de arriba: abrir, pegar y limpiar a la izquierda; «Catalogar» y la IA a la derecha."""
        controls = Gtk.Box(spacing=8)
        open_button = icon_button(("document-open-symbolic", "folder-open-symbolic"), _("Abrir…"), tooltip_text=(
            _("Abre un cómic (CBR, CBZ, CB7) o una imagen de portada; también puedes pegarla o arrastrarla")))
        paste_button = icon_button(("edit-paste-symbolic",), _("Pegar"), tooltip_text=(
            _("Pega una imagen copiada, o un cómic (CBR, CBZ, CB7) o imagen copiados en el gestor de archivos (Ctrl+V)")))
        open_button.connect("clicked", self._choose_image)
        paste_button.connect("clicked", lambda _button: self._paste())
        # Uatu, el Vigilante, todo lo observa: un guiño para el asistente de IA (el icono es propio, no arte de Marvel)
        self.ask_button = icon_button(ASSISTANT_ICONS,
                                      _("Preguntar a {name}").format(name=self.settings.shown_name),
                                      sensitive=False, tooltip_text=(
            _("Pregunta a tu asistente de IA (necesita OpenCode) para que identifique la portada")))
        self.ask_button.connect("clicked", self._ask_ai)
        self._show_assistant_icon(self.ask_button.icon_widget)
        self.normalize_button = icon_button(("document-edit-symbolic",), _("Normalizar nombre…"), sensitive=False,
                                            tooltip_text=(
            _("Renombra el CBR/CBZ con el patrón de Estructura.md (abre un cómic o elige una coincidencia de "
            "«Mi colección» para activarlo). Actúa sobre el archivo original, no sobre una copia.")))
        self.normalize_button.connect("clicked", self._normalize)
        folder_button = icon_button(("folder-symbolic", "folder-open-symbolic"), _("Normalizar carpeta…"),
                                    tooltip_text=(_("Renombra una carpeta-serie y numera los archivos de dentro "
                                                  "(elige antes una serie de GCD para rellenar sus datos)")))
        folder_button.connect("clicked", self._choose_series_folder)
        meta_folder = icon_button(("document-properties-symbolic", "document-edit-symbolic"), _("Metadatos carpeta…"),
                                  tooltip_text=_("Escribe el ComicInfo.xml (serie, editorial, categoría…) en todos los "
                                               "cómics de una carpeta"))
        meta_folder.connect("clicked", self._choose_metadata_folder)
        self.metadata_button = icon_button(("document-properties-symbolic", "document-edit-symbolic"),
                                           _("Metadatos archivo…"), sensitive=False, tooltip_text=(
            _("Escribe el ComicInfo.xml del cómic abierto o de la coincidencia de «Mi colección» elegida, en el archivo "
            "original")))
        self.metadata_button.connect("clicked", self._metadata_file)
        clear = icon_button(("edit-clear-all-symbolic", "edit-clear-symbolic"), _("Limpiar"),
                            tooltip_text=_("Quita todos los datos: campos, resultados, portada y panel"))
        clear.connect("clicked", self._reset)
        catalog = self._identify_catalog_menu(folder_button, meta_folder)
        catalog.set_hexpand(True)
        catalog.set_halign(Gtk.Align.END)
        for widget in (open_button, paste_button, clear, catalog, self._ask_controls()):
            controls.append(widget)
        return controls

    def _identify_catalog_menu(self, folder_button, meta_folder):
        """Menú «Catalogar»: todo lo que escribe o exporta (nombres, metadatos y GCstar)."""
        self.gcstar_button = icon_button(GCSTAR_ICONS, _("Transferir a GCstar…"),
                                         sensitive=False, tooltip_text=(
            _("Añade el cómic a tu colección de GCstar (créditos, editorial, año, páginas, portada y "
            "contraportada) sin tocar el resto de su archivo .gcs; configúralo en Ajustes")))
        self.gcstar_button.connect("clicked", self._open_gcstar_transfer)
        popover = Gtk.Popover()
        entries = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=6, margin_bottom=6,
                          margin_start=6, margin_end=6)
        for group in ((self.normalize_button, folder_button), (self.metadata_button, meta_folder),
                      (self.gcstar_button,)):
            if entries.get_first_child() is not None:
                entries.append(Gtk.Separator(margin_top=2, margin_bottom=2))
            for button in group:
                button.set_has_frame(False)
                button.get_child().set_halign(Gtk.Align.START)
                button.connect("clicked", lambda _b: popover.popdown())
                entries.append(button)
        popover.set_child(entries)
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name=pick_icon("document-edit-symbolic", FALLBACK_ICON)))
        content.append(Gtk.Label(label=_("Catalogar")))
        content.append(Gtk.Image(icon_name=pick_icon("pan-down-symbolic")))
        return Gtk.MenuButton(child=content, popover=popover, tooltip_text=_(
            "Normalizar nombres, escribir metadatos y transferir a GCstar"))

    def _identify_cover_column(self):
        """Columna izquierda: portada, sus acciones, navegación de páginas y panel del ComicInfo.xml."""
        self.status = Gtk.Label(label=INITIAL_STATUS, xalign=0, wrap=True)   # sin ajuste, un estado largo obliga a ensanchar la ventana
        self.status.connect("notify::label", self._plain_status)
        self.search_progress = Gtk.ProgressBar(show_text=False, visible=False)   # solo mientras se consulta a
        self._search_pulse_id = 0
        self._progress_jobs: set[str] = set()   # quién la mantiene encendida: ComicVine, Universo Marvel…                                              # ComicVine: tarda varios segundos
        self.picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN, vexpand=True)
        self.picture.set_size_request(300, 260)   # se encoge sola si falta altura: debajo van las páginas y los metadatos
        self.cover_placeholder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                                         halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.cover_placeholder.add_css_class("dim-label")
        self.cover_placeholder.append(Gtk.Image(icon_name="gnometeca", pixel_size=96))
        self.cover_placeholder.append(Gtk.Label(label=_("Ningún cómic abierto")))
        self.cover_overlay = Gtk.Overlay(vexpand=True)   # muestra un icono genérico mientras no hay portada
        self.cover_overlay.set_child(self.picture)
        self.cover_overlay.add_overlay(self.cover_placeholder)

        self.pages: list[str] = []      # páginas del cómic abierto; la primera es la portada
        self.page_index = self._page_request = 0
        self._page_cache: dict[int, bytes] = {}
        self.page_buttons = []
        for icon, tip, target in (("go-previous-symbolic", _("Página anterior"), lambda: self.page_index - 1),
                                  ("go-next-symbolic", _("Página siguiente"), lambda: self.page_index + 1)):
            button = Gtk.Button(icon_name=pick_icon(icon), tooltip_text=tip, has_frame=False)
            button.connect("clicked", lambda _b, t=target: self._go_page(t()))
            self.page_buttons.append(button)
        self.page_label = Gtk.Label(width_chars=8, css_classes=["dim-label"])
        self.page_nav = Gtk.Box(spacing=2, visible=False)
        for widget in (self.page_buttons[0], self.page_label, self.page_buttons[1]):
            self.page_nav.append(widget)
        # poco usado: un icono discreto, que solo sale cuando hay un archivo del que extraerla
        self.export_cover_button = Gtk.Button(
            icon_name=pick_icon("document-save-symbolic", "image-x-generic-symbolic"), has_frame=False,
            sensitive=False, visible=False, css_classes=["dim-label"], tooltip_text=(
            _("Extraer portada: la guarda como imagen junto al archivo, con su mismo nombre (para usarla, por ejemplo, "
            "de portada en GCstar); no la recodifica, así que conserva su calidad original")))
        self.export_cover_button.connect("notify::sensitive", lambda b, _p: b.set_visible(b.get_sensitive()))
        self.export_cover_button.connect("clicked", self._export_cover)
        # a la vista nada más abrir el cómic, sin desplegar «Catalogar»
        self.gcstar_cover_mark = self._gcstar_chip(visible=False)
        # una sola línea fina bajo la portada, sin taparla: la marca, las páginas y la extracción
        cover_actions = Gtk.CenterBox()
        cover_actions.set_start_widget(self.gcstar_cover_mark)
        cover_actions.set_center_widget(self.page_nav)
        cover_actions.set_end_widget(self.export_cover_button)
        click = Gtk.GestureClick()   # doble clic: la página a la vista, en una ventana grande
        click.connect("pressed", lambda _g, presses, _x, _y: presses == 2 and self._open_viewer())
        self.picture.add_controller(click)
        self.meta_heading = Gtk.Label(label=_("ComicInfo.xml"), xalign=0, hexpand=True, css_classes=["meta-title"])
        self.delete_meta_button = Gtk.Button(
            icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), has_frame=False, sensitive=False,
            visible=False, tooltip_text=_("Eliminar el ComicInfo.xml de este archivo"))
        # sin ComicInfo.xml no hay nada que borrar: la papelera no se enseña desactivada
        self.delete_meta_button.connect("notify::sensitive", lambda b, _p: b.set_visible(b.get_sensitive()))
        self.delete_meta_button.connect("clicked", self._confirm_delete_meta)
        meta_header = Gtk.Box(spacing=6)
        meta_header.append(self.meta_heading)
        meta_header.append(self.delete_meta_button)
        self.meta_grid = Gtk.Grid(margin_end=8, css_classes=["meta-table"], valign=Gtk.Align.START)
        # el resumen y las notas, largos, en su pestaña: no empujan fuera de la vista a los demás datos
        self.meta_texts = Gtk.Grid(margin_end=8, css_classes=["meta-table"], valign=Gtk.Align.START)
        self.meta_stack = Gtk.Stack(vhomogeneous=False, hhomogeneous=False, vexpand=True)
        # cada pestaña con su desplazamiento
        for name, title, grid in (("data", _("Datos"), self.meta_grid), ("texts", _("Resumen y notas"), self.meta_texts)):
            scroll = Gtk.ScrolledWindow(min_content_height=160, max_content_height=META_MAX_HEIGHT,
                                        propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.set_overlay_scrolling(False)   # la barra, siempre a la vista: la flotante no se ve y parece que acaba ahí
            scroll.set_child(grid)
            # por defecto da al contenido su alto *mínimo*, y el de unos párrafos que se parten puede ser mucho menor que el
            # que ocupan: cree que caben, no deja desplazarse y salen cortados
            scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
            self.meta_stack.add_titled(scroll, name, title)
        self.meta_tabs = Gtk.StackSwitcher(stack=self.meta_stack, halign=Gtk.Align.CENTER, visible=False)
        self.meta_stack.connect("notify::visible-child",
                                lambda stack, _p: stack.get_visible_child().get_vadjustment().set_value(0))
        self.meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False, margin_top=4)
        self.meta_box.append(Gtk.Separator())
        self.meta_box.append(meta_header)
        self.meta_box.append(self.meta_tabs)
        self.meta_box.append(self.meta_stack)
        # hexpand=False explícito: si no, hereda el de los textos del ComicInfo.xml y le quita ancho a los resultados
        cover = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=False)
        cover.set_size_request(COVER_WIDTH, -1)   # ancho fijo: una portada es vertical y solo gana con el alto
        for widget in (self.cover_overlay, cover_actions, self.meta_box):   # la portada se queda con el alto que sobra
            cover.append(widget)
        return cover

    def _identify_search_side(self):
        """Columna central: búsqueda y resultados."""
        refine = self._identify_search_fields(self._identify_external_menu())
        scroll = self._identify_results()
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, width_request=CENTER_MIN_WIDTH)
        # con desplazamiento horizontal: la fila de búsqueda ya no impone su ancho y el centro puede ceder sitio a los
        # paneles de los lados; solo si de verdad no cabe, sale una barra
        refine = Gtk.ScrolledWindow(child=refine, hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                    vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        side.append(refine)
        side.append(scroll)
        return side

    def _identify_search_fields(self, external_menu):
        """Campos de búsqueda (título, número, editorial, año) y sus botones."""
        # con un mínimo: junto a un panel ancho, los botones lo dejaban en unas pocas letras
        self.query = Gtk.Entry(placeholder_text=_("Título a buscar"), hexpand=True, width_chars=20)
        self.number = Gtk.Entry(placeholder_text=_("Nº"), width_chars=6)
        self.publisher = Gtk.Entry(placeholder_text=_("Editorial / distribuidor (Panini, Planeta, Forum…)"),
                                   hexpand=True)
        self.year = Gtk.Entry(placeholder_text=_("Año"), width_chars=6)
        content = Gtk.Box(spacing=6)
        content.append(self._icon(COMICVINE_HOST, 16))
        comicvine_text = Gtk.Label(label=_("Buscar en ComicVine"))
        content.append(comicvine_text)
        search = Gtk.Button(child=content, tooltip_text=(
            _("Busca en ComicVine con estos datos (necesita su clave gratuita, en Ajustes)")))
        self.search_texts.append(comicvine_text)
        search.connect("clicked", lambda _button: self._search(*self._fields()))
        for entry in (self.query, self.publisher):
            entry.connect("activate", lambda _e: search.emit("clicked"))
        for entry in (self.query, self.number, self.publisher, self.year):
            entry.connect("changed", self._typed)
        filters_line = Gtk.Box(spacing=8)
        filters_line.append(self.publisher)
        filters_line.append(self.year)
        revealer = Gtk.Revealer(child=filters_line)
        self.filters_label = Gtk.Label(label=_("Filtros"))
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name=pick_icon("view-more-symbolic", FALLBACK_ICON)))
        content.append(self.filters_label)
        self.filters_button = Gtk.ToggleButton(child=content, tooltip_text=_("Acotar por editorial y año"))
        self.filters_button.bind_property("active", revealer, "reveal-child")
        for entry in (self.publisher, self.year):
            entry.connect("changed", self._filters_changed)
        line = Gtk.Box(spacing=8)
        for widget in (self.query, self.number, self.filters_button, search, external_menu, self._character_button()):
            line.append(widget)
        refine = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        refine.append(line)
        filters_line.set_margin_top(6)
        refine.append(revealer)
        return refine

    def _compact_search(self, compact: bool):
        """Junto al asistente, el panel más ancho, los botones de buscar se quedan en su icono (su explicación sale al
        pasar el ratón) y el sitio es para el título."""
        for label in self.search_texts:
            label.set_visible(not compact)

    def _filters_changed(self, entry):
        """El botón «Filtros» cuenta los que están en uso y se abre cuando se rellena uno desde fuera."""
        used = sum(bool(field.get_text().strip()) for field in (self.publisher, self.year))
        self.filters_label.set_text(_("Filtros ({count})").format(count=used) if used else _("Filtros"))
        if entry.get_text() and self._quiet:
            self.filters_button.set_active(True)

    def _identify_results(self):
        """Lista de resultados con su desplazamiento."""
        self.results = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self._just_selected = None
        self.results.connect("row-selected", self._row_selected)
        self.results.connect("row-activated", self._row_activated)
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scroll.set_child(self.results)
        return scroll

    def _identify_external_menu(self):
        """Menú «Buscar fuera»: las webs de información y las tiendas, en dos pestañas, con una casilla común."""
        popover = Gtk.Popover()
        pages = Gtk.Stack()
        pages.add_titled(self._external_page(
            popover, _("Se abre en tu navegador"), GROUPS, SOURCES, self._open_all_sources, self._open_source,
            _("Busca en las {SOURCES_count} webs, cada una en su pestaña").format(SOURCES_count=len(SOURCES))),
            "info", _("Información"))
        pages.add_titled(self._external_page(
            popover, _("Busca el ejemplar en tu navegador"), SHOP_GROUPS, SHOPS, self._open_all_shops,
            self._open_shop,
            _("Busca en las {SHOPS_count} tiendas, cada una en su pestaña").format(SHOPS_count=len(SHOPS))),
            "shops", _("Comprar"))
        self.web_extra = Gtk.CheckButton(label=_("Incluir también la editorial y el año"), active=True, tooltip_text=(
            _("Añade la editorial y el año a la búsqueda de las webs y de las tiendas; si no salen resultados, desmárcalo")))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_bottom=6,
                      margin_start=6, margin_end=6)
        for widget in (Gtk.StackSwitcher(stack=pages, halign=Gtk.Align.CENTER), self.web_extra, pages):
            box.append(widget)
        popover.set_child(box)
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name=pick_icon("web-browser-symbolic", FALLBACK_ICON)))
        outside_text = Gtk.Label(label=_("Buscar fuera"))
        content.append(outside_text)
        self.search_texts = [outside_text]   # los textos que sobran cuando falta sitio
        content.append(Gtk.Image(icon_name=pick_icon("pan-down-symbolic")))
        return Gtk.MenuButton(child=content, popover=popover, tooltip_text=(
            _("Abre en tu navegador la búsqueda en otras webs, en tiendas o en webs de segunda mano "
            "(Forum y Vértice ya no publican: solo se encuentran de segunda mano)")))

    def _external_page(self, popover, caption: str, groups, sites, open_all, open_one, all_tooltip: str):
        """Una pestaña del menú: «Todas» (solo las de esta pestaña) y cada web, por grupos."""
        entries = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        entries.append(Gtk.Label(label=caption, xalign=0, margin_start=6, margin_bottom=4, css_classes=["dim-label"]))
        all_content = Gtk.Box(spacing=8)
        all_content.append(Gtk.Image(icon_name=pick_icon("edit-select-all-symbolic", FALLBACK_ICON), pixel_size=16))
        all_content.append(Gtk.Label(label=_("Todas"), xalign=0))
        all_button = Gtk.Button(child=all_content, has_frame=False, tooltip_text=all_tooltip)
        all_button.connect("clicked", lambda _b: (popover.popdown(), open_all()))
        entries.append(all_button)
        entries.append(Gtk.Separator(margin_top=2, margin_bottom=2))
        for group in groups:
            entries.append(Gtk.Label(label=group, xalign=0, margin_start=6, margin_top=6, css_classes=["heading"]))
            for site in (s for s in sites if s.category == group):
                line = Gtk.Box(spacing=8)
                line.append(self._icon(site.host, 16))
                line.append(Gtk.Label(label=site.name, xalign=0))
                button = Gtk.Button(child=line, has_frame=False,
                                    tooltip_text=_("Busca en {source_host}").format(source_host=site.host))
                button.connect("clicked", lambda _b, n=site.name: (popover.popdown(), open_one(n)))
                entries.append(button)
        return entries

    def _open_source(self, name: str):
        title, number, publisher, year = self._fields()
        if not self.web_extra.get_active():
            publisher = year = ""
        try:
            url = search_url(name, title, number, publisher, year)
        except ValueError:
            self.status.set_text(_("Escribe un título para buscarlo en {name}.").format(name=name))
            return
        Gtk.UriLauncher.new(url).launch(self, None, lambda *_args: None)

    def _shop_terms(self) -> tuple[str, str, str, str]:
        """Qué buscar al comprar: el resultado elegido (serie, número y editorial o sello) o, si no hay ninguno con
        datos, lo escrito en los campos; con la casilla desmarcada, sin editorial ni año."""
        title, number, publisher, year = self._fields()
        chosen = self.selected
        if chosen is not None and chosen.source in ("GCD", *CATALOG_SOURCES) and chosen.series:
            title, number = chosen.series, chosen.number or number
            publisher, year = chosen.brand or chosen.publisher or publisher, chosen.year or year
        if not self.web_extra.get_active():
            publisher = year = ""
        return title, number, publisher, year

    def _open_shop(self, name: str):
        try:
            url = shop_url(name, *self._shop_terms())
        except ValueError:
            self.status.set_text(_("Escribe un título (o elige un resultado) para buscarlo en {name}.").format(name=name))
            return
        Gtk.UriLauncher.new(url).launch(self, None, lambda *_args: None)

    def _open_all_shops(self):
        try:
            urls = [shop_url(shop.name, *self._shop_terms()) for shop in SHOPS]
        except ValueError:
            self.status.set_text(_("Escribe un título (o elige un resultado) para buscarlo en las tiendas."))
            return
        for url in urls:
            Gtk.UriLauncher.new(url).launch(self, None, lambda *_args: None)
        self.status.set_text(_("Abriendo la búsqueda en {SHOPS_count} tiendas, cada una en su pestaña…").format(SHOPS_count=len(SHOPS)))

    def _open_all_sources(self, _button=None):
        title, number, publisher, year = self._fields()
        if not title.strip():
            self.status.set_text(_("Escribe un título para buscarlo."))
            return
        if not self.web_extra.get_active():
            publisher = year = ""
        for source in SOURCES:
            Gtk.UriLauncher.new(search_url(source.name, title, number, publisher, year)).launch(
                self, None, lambda *_args: None)
        self.status.set_text(_("Abriendo la búsqueda en {SOURCES_count} webs, cada una en su pestaña…").format(SOURCES_count=len(SOURCES)))

    def _choose_image(self, _button):
        images = Gtk.FileFilter(name=_("Cómics (CBR/CBZ/CB7) e imágenes"))
        images.add_mime_type("image/*")
        for extension in COMIC_EXTENSIONS:
            images.add_suffix(extension.lstrip("."))
        dialog = Gtk.FileDialog(title=_("Abrir cómic o imagen de portada"), default_filter=images)
        dialog.open(self, None, self._image_chosen)

    def _image_chosen(self, dialog, result):
        try:
            self._load(Path(dialog.open_finish(result).get_path()))
        except GLib.Error:
            pass  # Selección cancelada.

    def _open_file(self, path: Path):
        """Abre un cómic o una imagen (arrastrados o pegados); cualquier otro archivo se rechaza con un aviso."""
        if path.suffix.lower() in (*COMIC_EXTENSIONS, *IMAGE_EXTENSIONS):
            self._load(path)
        else:
            self.status.set_text(_("«{path_name}» no es un cómic (CBR, CBZ, CB7) ni una imagen.").format(path_name=path.name))

    def _dropped(self, _target, files, _x, _y):
        paths = [f.get_path() for f in files.get_files() if f.get_path()]
        if paths:
            self._open_file(Path(paths[0]))
        return bool(paths)

    def _paste(self):
        """Pega lo que haya en el portapapeles: un archivo copiado en el gestor de archivos (un cómic o una
        imagen) o una imagen copiada."""
        clipboard = self.get_clipboard()
        if clipboard.get_formats().contain_gtype(Gdk.FileList.__gtype__):
            clipboard.read_value_async(Gdk.FileList, GLib.PRIORITY_DEFAULT, None, self._pasted_files)
        else:
            clipboard.read_texture_async(None, self._pasted)

    def _pasted_files(self, clipboard, result):
        try:
            paths = [f.get_path() for f in clipboard.read_value_finish(result).get_files() if f.get_path()]
        except GLib.Error:
            paths = []
        if paths:
            self._open_file(Path(paths[0]))
        else:
            self.status.set_text(_("El portapapeles no contiene un archivo que se pueda abrir."))

    def _pasted(self, clipboard, result):
        try:
            texture = clipboard.read_texture_finish(result)
        except GLib.Error:
            texture = None
        if texture is None:
            self.status.set_text(_("El portapapeles no contiene una imagen ni un cómic copiado."))
            return
        target = Path(GLib.get_user_cache_dir()) / "gnometeca" / "pegada.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        texture.save_to_png(str(target))
        self._load(target)

    def _load(self, path: Path):
        """Abre una imagen o un CBR/CBZ. Leer la portada de un archivo puede tardar (hasta ~1 s, más con
        escaneos enormes), así que se hace en un hilo para que la ventana no se congele."""
        self._generation += 1   # invalida cualquier carga o búsqueda anterior
        generation = self._generation
        if path.suffix.lower() not in COMIC_EXTENSIONS:
            self._finish_load(path, None, generation)
            return
        self.status.set_text(_("Leyendo la portada de {path_name}…").format(path_name=path.name))
        Thread(target=self._extract_cover, args=(path, generation), daemon=True).start()

    def _extract_cover(self, comic: Path, generation: int):
        target = self.cache_dir / f"portada_{generation}.png"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            cover_to_png(comic, target)
        except (OSError, ValueError) as error:
            later(self._load_failed, comic, error, generation)
        else:
            later(self._finish_load, target, comic, generation)

    def _load_failed(self, comic: Path, error, generation: int):
        if generation == self._generation:   # si llegó otra carga, este error ya no importa
            self.status.set_text(_("No se pudo leer la portada de {comic_name}: {error}").format(comic_name=comic.name, error=error))

    def _finish_load(self, image: Path, source: Path | None, generation: int):
        if generation != self._generation:
            if source is not None:   # portada extraída de una carga que ya no vale
                image.unlink(missing_ok=True)
            return
        for old in self.cache_dir.glob("portada_*.png"):   # portadas extraídas de cargas anteriores
            if old != image:
                old.unlink(missing_ok=True)
        if self.preview.get_visible():   # el panel era de otro cómic (o de su sesión de IA): un elemento nuevo lo cierra
            self._close_preview(None)
        self.chat_bar.set_visible(False)   # el mensaje era de otro cómic
        self.source_file = source
        self.image = image
        self._set_pages([])
        self.meta_box.set_visible(False)
        self.delete_meta_button.set_sensitive(False)
        self.picture.set_tooltip_text(_("Doble clic para verla más grande"))
        if source is not None:
            Thread(target=self._read_source, args=(source, generation), daemon=True).start()
        self.ask_button.set_sensitive(True)
        self._update_normalize()
        self.picture.set_filename(str(image))
        self.cover_placeholder.set_visible(False)
        self._set_fields("", "", "", "")
        self.library_matches = []
        self._search("", "")

    def _set_pages(self, pages: list[str]):
        """Fija las páginas del cómic abierto y vuelve a la portada; con una sola página no hay nada que navegar."""
        self.pages, self.page_index, self._page_cache = pages, 0, {}
        self._page_request += 1     # descarta lo que se estuviera leyendo del cómic anterior
        self._update_pages()

    def _read_source(self, source: Path, generation: int):
        """En otro hilo: las páginas del archivo y su ComicInfo.xml (leer un RAR lanza `unrar`)."""
        later(self._pages_listed, source, list_pages(source), generation)
        self._read_meta(source, generation)

    def _read_meta(self, source: Path, generation: int):
        try:
            info, error = read_info(source), ""
        except MetadataError as problem:
            info, error = {}, str(problem)
        later(self._show_meta, source, info, error, generation)

    def _refresh_meta(self):
        if self.source_file is not None:
            Thread(target=self._read_meta, args=(self.source_file, self._generation), daemon=True).start()

    def _confirm_delete_meta(self, _button):
        """Pregunta antes de borrar: un icono suelto se pulsa sin querer con facilidad."""
        target = self.source_file
        if target is None:
            return
        dialog = Gtk.AlertDialog(
            message=_("¿Eliminar el ComicInfo.xml de «{target_name}»?").format(target_name=target.name),
            detail=_("Se quita entero; el cómic no se toca. Se puede recuperar con «Deshacer» en Ajustes."),
            buttons=[_("Cancelar"), _("Eliminar")], cancel_button=0, default_button=0, modal=True)

        def chosen(source, result):
            try:
                answer = source.choose_finish(result)
            except GLib.Error:
                return   # se cerró sin elegir
            if answer == 1 and target == self.source_file:
                self._delete_meta(target)
        dialog.choose(self, None, chosen)

    def _delete_meta(self, target: Path):
        """Quita el ComicInfo.xml entero del archivo (no campo a campo): para empezar de cero. Se puede deshacer, como
        cualquier otra escritura de metadatos, con «Deshacer» en Ajustes."""
        self.delete_meta_button.set_sensitive(False)

        def run():
            library = Library(LIBRARY_DB) if LIBRARY_DB.exists() else None
            try:
                removed = delete_info(target, METADATA_LOG, library)
            except MetadataError as error:
                later(self._meta_deleted, target, None, error)
            else:
                later(self._meta_deleted, target, removed, None)
        Thread(target=run, daemon=True).start()

    def _meta_deleted(self, target: Path, removed: bool | None, error):
        if error is not None:
            self.status.set_text(_("No se pudo eliminar el ComicInfo.xml de {target_name}: {error}").format(target_name=target.name, error=error))
        elif removed:
            self.status.set_text(_("ComicInfo.xml de {target_name} eliminado. «Deshacer» en Ajustes lo recupera.").format(target_name=target.name))
        else:
            self.status.set_text(_("{target_name} ya no tenía ComicInfo.xml.").format(target_name=target.name))
        self._refresh_series()
        if target == self.source_file:
            self._refresh_meta()

    @staticmethod
    def _link_markup(value: str) -> str:
        """El valor en marcado de Pango, con los enlaces acortados y su dirección completa al pasar el ratón."""
        escape = GLib.markup_escape_text
        return "\n".join(
            "".join(f'<a href="{escape(url)}" title="{escape(url)}">{escape(text)}</a>' if url else escape(text)
                    for text, url in link_segments(line))
            for line in value.splitlines())

    def _show_meta(self, source: Path, info: dict, error: str, generation: int):
        if generation != self._generation or source != self.source_file:
            return
        for grid in (self.meta_grid, self.meta_texts):
            while (child := grid.get_first_child()) is not None:
                grid.remove(child)
        self.meta_stack.set_visible_child_name("data")
        present = bool(describe_info(info))
        self.delete_meta_button.set_sensitive(present)
        table = MetaTable(self.meta_grid)
        if error or not present:
            text = _("No se pudo leer: {error}").format(error=error) if error else _("Este archivo no tiene ComicInfo.xml.")
            table.full(meta_cell(text, "dim-label"))
        series, issue, published, rest = split_header({} if error else info)
        if series:
            title = f"<b>{GLib.markup_escape_text(series)}</b>"
            if issue:
                title += f"  {GLib.markup_escape_text(issue)}"
            if published:
                title += f"\n{GLib.markup_escape_text(published)}"
            header = meta_cell("", selectable=True)
            header.set_markup(title)
            table.head(header)
        long_texts = {key: rest.pop(key) for key in TEXT_FIELDS if str(rest.get(key, "")).strip()}
        texts = MetaTable(self.meta_texts)
        for label, value in describe_info(long_texts):
            shown = meta_cell("", "meta-value", selectable=True, hexpand=True)
            shown.set_markup(self._link_markup(value))
            texts.stacked(label, shown)
        self.meta_tabs.set_visible(bool(long_texts))   # sin textos no hay segunda pestaña
        for label, value in describe_info(rest):
            shown = meta_cell("", "meta-value", selectable=True, hexpand=True)
            shown.set_markup(self._link_markup(value))
            (table.stacked if is_long_value(value) else table.row)(label, shown)
        self.meta_box.set_visible(True)

    def _reset(self, _button=None):
        """Vuelve al estado inicial: sin campos, resultados, portada, ficha ni sesión de IA."""
        self._generation += 1
        self._marvel_request += 1   # lo que aún venga de Universo Marvel o Tebeosfera ya no interesa
        self.busy = False
        self._stop_search_progress()
        if self._live_timer:
            GLib.source_remove(self._live_timer)
            self._live_timer = 0
        self._set_fields("", "", "", "")
        self.image = self.source_file = None
        self._set_pages([])
        self.meta_box.set_visible(False)
        self.delete_meta_button.set_sensitive(False)
        self.picture.set_tooltip_text(None)
        self.picture.set_paintable(None)
        self.cover_placeholder.set_visible(True)
        self.library_matches = []
        self._show_candidates([])
        self.selected = None
        self._close_preview(None)
        self.ask_button.set_sensitive(False)
        self.chat_bar.set_visible(False)
        self._update_normalize()
        self.status.set_text(INITIAL_STATUS)

    def _fields(self) -> tuple[str, str, str, str]:
        """Título, número, editorial y año, sin espacios sobrantes."""
        return tuple(entry.get_text().strip() for entry in (self.query, self.number, self.publisher, self.year))

    def _search(self, query: str, number: str, publisher: str = "", year: str = ""):
        if self.busy or self.image is None:
            return
        self.busy = True
        key = self.settings.api_key.strip()
        client = ComicVineClient(key) if key else None
        if client is not None:   # consultar ComicVine tarda varios segundos (varias peticiones seguidas);
            self._start_search_progress()   # GCD y la propia colección son locales y no lo necesitan
        Thread(target=self._work, args=(self.image, client, query, number, publisher, year, self._generation),
               daemon=True).start()

    def _start_search_progress(self, job: str = "comicvine"):
        """Barra pulsante bajo el estado mientras dura algún trabajo lento de red (ComicVine, Universo Marvel);
        sigue encendida hasta que terminan todos."""
        self._progress_jobs.add(job)
        self.search_progress.set_visible(True)
        if not self._search_pulse_id:
            self.search_progress.pulse()
            self._search_pulse_id = GLib.timeout_add(150, lambda: (self.search_progress.pulse(), True)[1])

    def _stop_search_progress(self, job: str | None = None):
        """Termina el trabajo `job` (o todos, sin argumento); la barra se apaga cuando no queda ninguno."""
        if job is None:
            self._progress_jobs.clear()
        else:
            self._progress_jobs.discard(job)
        if self._progress_jobs:
            return
        if self._search_pulse_id:
            GLib.source_remove(self._search_pulse_id)
            self._search_pulse_id = 0
        self.search_progress.set_visible(False)

    def _work(self, image, client, query, number, publisher, year, generation):
        library = Library(LIBRARY_DB) if LIBRARY_DB.exists() else None
        gcd = self._gcd()
        try:
            outcome = identify(image, library, client, query, number,
                               progress=lambda message: later(self._progress, message, generation), gcd=gcd,
                               publisher=publisher, year=year, marvel=self._marvel(),
                               tebeosfera=self._tebeosfera())
        except Exception as error:  # noqa: BLE001 - se muestra al usuario, no debe cerrar la app
            later(self._failed, error, generation)
        else:
            later(self._show, outcome, generation)

    def _plain_status(self, label, _property):
        """Un mensaje nuevo (aviso, error, progreso…) se ve normal y sin las ayudas del resumen anterior."""
        label.remove_css_class("dim-label")
        label.set_tooltip_text(None)

    def _set_summary(self, parts: list[str], hints: list[str], quiet: bool = True):
        """El resumen de una búsqueda: las indicaciones salen al pasar el ratón; atenuado si no avisa de nada."""
        self.status.set_text(" · ".join(parts))
        self.status.set_tooltip_text("\n".join(hints) or None)
        if quiet:
            self.status.add_css_class("dim-label")
        else:
            self.status.remove_css_class("dim-label")

    def _progress(self, message: str, generation: int):
        if generation == self._generation:
            self.status.set_text(message)

    def _failed(self, error, generation=None):
        if generation is not None and generation != self._generation:
            return   # se ha limpiado mientras tanto
        self.busy = False
        self._stop_search_progress("comicvine")
        self.status.set_text(_("No se pudo procesar la imagen: {error}").format(error=error))

    def _show(self, outcome, generation=None):
        if generation is not None and generation != self._generation:
            return   # se ha limpiado mientras tanto
        self.busy = False
        self._stop_search_progress("comicvine")
        if outcome.issue_number and not self.number.get_text():   # p. ej. del código de barras
            self._set_fields(number=outcome.issue_number)
        self.library_matches = [c for c in outcome.candidates if c.source == "Mi colección"]
        self._show_candidates(outcome.candidates)
        summary = [_("Código de barras: {outcome_barcode}").format(outcome_barcode=outcome.barcode)] if outcome.barcode else []
        summary += outcome.notes
        if not outcome.candidates and not outcome.notes:
            summary.append(_("Sin resultados; prueba a corregir el título o el número."))
        if outcome.candidates:
            summary.append(_("{outcome_candidates_count} candidato(s), de más a menos parecido.").format(outcome_candidates_count=len(outcome.candidates)))
        hints: list[str] = []
        self._add_panel_hint(hints, outcome.candidates)
        self._set_summary(summary, hints, quiet=bool(outcome.candidates) and not outcome.notes)

    def _add_panel_hint(self, summary, candidates):
        if any(c.source in ("ComicVine", "GCD", *CATALOG_SOURCES)
               for c in candidates):
            summary.append(_("Haz clic en una sugerencia para ver su ficha a la derecha."))

    def _show_candidates(self, candidates):
        self.results.unselect_all()
        while (row := self.results.get_first_child()) is not None:
            self.results.remove(row)
        self._gcstar_marks = []
        self.candidates = list(candidates)
        for candidate in self.candidates:
            self.results.append(self._row(candidate))

    # ---- Búsqueda al vuelo en GCD (local: sin red ni límites) -----------------------------
    @staticmethod
    def _gcd():
        index = GcdIndex(GCD_DB)
        return index if index.is_ready() else None

    @staticmethod
    def _marvel():
        index = UniversoMarvelIndex(UNIVERSOMARVEL_DB)
        return index if index.is_ready() else None

    @staticmethod
    def _tebeosfera():
        index = TebeosferaIndex(TEBEOSFERA_DB)
        return index if index.is_ready() else None

    def _set_fields(self, query=None, number=None, publisher=None, year=None):
        self._quiet = True
        for entry, text in ((self.query, query), (self.number, number),
                            (self.publisher, publisher), (self.year, year)):
            if text is not None:
                entry.set_text(text)
        self._quiet = False

    def _typed(self, _entry):
        if self._quiet:
            return
        if self._live_timer:
            GLib.source_remove(self._live_timer)
        self._live_timer = GLib.timeout_add(LIVE_DELAY_MS, self._live_search)

    def _live_search(self):
        self._live_timer = 0
        query, number, publisher, year = self._fields()
        gcd, marvel, tebeosfera = self._gcd(), self._marvel(), self._tebeosfera()
        if gcd is None and marvel is None and tebeosfera is None:
            self.status.set_text(_("Importa el volcado de GCD o descarga el índice de Universo Marvel o de Tebeosfera "
                                 "(pestaña Ajustes) para buscar mientras escribes; «Buscar en ComicVine» consulta ComicVine."))
        elif len(query) < 2:
            self._show_candidates(self.library_matches)
        else:
            hits = search_gcd(gcd, query, number, publisher, year) if gcd is not None else []
            marvel_hits = search_marvel(marvel, query, publisher) if marvel is not None else []
            tebeosfera_hits = search_tebeosfera(tebeosfera, query, publisher) if tebeosfera is not None else []
            catalog_hits = marvel_hits + tebeosfera_hits
            self._show_candidates(self.library_matches + tebeosfera_hits + marvel_hits + hits)
            found = ([_("{hits_count} de GCD").format(hits_count=len(hits))] if gcd is not None else []) + (
                [_("{marvel_hits_count} de Universo Marvel").format(marvel_hits_count=len(marvel_hits))] if marvel is not None else []) + (
                [_("{tebeosfera_hits_count} de Tebeosfera").format(tebeosfera_hits_count=len(tebeosfera_hits))] if tebeosfera is not None else [])
            comicvine = _("«Buscar en ComicVine» lo consulta también.")
            if hits or catalog_hits:
                hints = [comicvine]
                self._add_panel_hint(hints, hits + catalog_hits)
                self._set_summary(found, hints)
            else:   # sin resultados, qué hacer sigue a la vista
                self._set_summary([_("Sin resultados para «{query}»").format(query=query), comicvine], [], quiet=False)
        return GLib.SOURCE_REMOVE

    # ---- Normalizar el nombre del archivo ---------------------------------------------------
    def _export_cover(self, _button):
        target = self._normalize_target()
        if target is None:
            return
        self.status.set_text(_("Extrayendo la portada de {target_name}…").format(target_name=target.name))

        def work():
            try:
                saved = extract_cover(target, target.with_suffix(""))
            except (OSError, ValueError) as error:
                later(self._export_cover_failed, error)
            else:
                later(self._export_cover_done, saved)
        Thread(target=work, daemon=True).start()

    def _export_cover_done(self, saved: Path):
        self.status.set_text(_("Portada guardada como «{saved_name}», junto al archivo.").format(saved_name=saved.name))

    def _export_cover_failed(self, error):
        self.status.set_text(_("No se pudo extraer la portada: {error}").format(error=error))

    # ---- Transferir a GCstar ---------------------------------------------------------------------
