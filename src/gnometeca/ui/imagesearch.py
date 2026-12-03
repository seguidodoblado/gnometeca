"""La ventana de Google Imágenes: navegas, eliges una con el botón derecho y la usas tal cual o la recortas."""
from pathlib import Path
from threading import Thread

import gi

from .. import imagesearch, rpgimages
from ..i18n import _
from .rpgmedia import texture_from
from .widgets import Gio, GLib, Gtk, later, pick_icon, webkit_available

ICONS = ("system-search-symbolic", "edit-find-symbolic")
PREVIEW_ROOM = (800, 560)


def open_search(parent, query: str, take, source: tuple):
    """`take(ruta)` recibe la imagen elegida; `source`: (PDF, páginas, título, índice) para recortarla. Sin WebKit se
    abre en tu navegador, y la imagen se elige o se arrastra como siempre."""
    if not webkit_available():
        Gtk.UriLauncher.new(imagesearch.search_url(query)).launch(parent, None, None)
        return None
    window = ImageSearch(parent, query, take, source)
    window.present()
    return window


class ImageSearch(Gtk.Window):
    def __init__(self, parent, query: str, take, source: tuple):
        super().__init__(title=_("Buscar imagen en Google"), transient_for=parent, modal=True, default_width=1000,
                         default_height=760)
        self.take, self.source = take, source
        self.found: Path | None = None
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8, margin_bottom=8,
                          margin_start=8, margin_end=8)
        line = Gtk.Box(spacing=6)
        self.entry = Gtk.Entry(text=query, hexpand=True)
        self.entry.connect("activate", lambda _e: self.search())
        go = Gtk.Button(icon_name=pick_icon(*ICONS), tooltip_text=_("Buscar"))
        go.connect("clicked", lambda _b: self.search())
        line.append(self.entry)
        line.append(go)
        content.append(line)
        self.hint = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"], label=_(
            "Pulsa una imagen para verla grande y, sobre ella, botón derecho → «Usar esta imagen». La de la rejilla es "
            "solo una miniatura."))
        content.append(self.hint)
        self.stack = Gtk.Stack(vexpand=True, hexpand=True)
        self.view = self._make_view()
        self.stack.add_named(self.view, "web")
        chosen = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.preview = Gtk.Box(vexpand=True, hexpand=True, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        chosen.append(self.preview)
        self.size = Gtk.Label(css_classes=["dim-label"])
        chosen.append(self.size)
        actions = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.back = Gtk.Button(label=_("Volver a los resultados"))
        self.crop = Gtk.Button(label=_("Recortar…"))
        self.use = Gtk.Button(label=_("Usar"), css_classes=["suggested-action"])
        self.back.connect("clicked", lambda _b: self.stack.set_visible_child_name("web"))
        self.crop.connect("clicked", lambda _b: self._crop())
        self.use.connect("clicked", lambda _b: self._use(self.found))
        for button in (self.back, self.crop, self.use):
            actions.append(button)
        chosen.append(actions)
        self.stack.add_named(chosen, "chosen")
        content.append(self.stack)
        self.problem = Gtk.Label(xalign=0, wrap=True, css_classes=["warning"], visible=False)
        content.append(self.problem)
        self.set_child(content)
        self.search()

    def _make_view(self):
        gi.require_version("WebKit", "6.0")
        from gi.repository import WebKit
        self._webkit = WebKit
        # sesión aparte y sin nada en disco: ni cookies ni historial
        view = WebKit.WebView(network_session=WebKit.NetworkSession.new_ephemeral(), vexpand=True, hexpand=True)
        view.connect("context-menu", self._menu)
        view.connect("create", self._new_window)
        return view

    def _new_window(self, view, navigation):
        """«Abrir en una ventana nueva» (o un enlace que la pide): aquí no hay más ventanas, se abre en esta."""
        if uri := navigation.get_request().get_uri():
            view.load_uri(uri)

    def _menu(self, _view, menu, hit):
        # descargar no lleva a ninguna parte en esta ventana: la imagen se coge con «Usar esta imagen»
        for item in list(menu.get_items()):
            if item.get_stock_action().value_name.rsplit("_", 1)[-1] == "DISK":
                menu.remove(item)
        if hit.context_is_image() and (uri := hit.get_image_uri()):
            action = Gio.SimpleAction.new("use-image", None)
            action.connect("activate", lambda *_args: self.picked(uri))
            self._action = action   # el menú no la sujeta
            menu.prepend(self._webkit.ContextMenuItem.new_from_gaction(action, _("Usar esta imagen"), None))
        return False

    def search(self):
        self.stack.set_visible_child_name("web")
        if (query := self.entry.get_text().strip()) and hasattr(self.view, "load_uri"):
            self.view.load_uri(imagesearch.search_url(query))

    def picked(self, uri: str):
        self.problem.set_visible(False)
        folder = Path(GLib.get_user_cache_dir()) / "gnometeca" / "imagesearch"

        def run():
            try:
                later(self._show, imagesearch.fetch(uri, folder))
            except imagesearch.ImageSearchError as error:
                later(self._failed, str(error))
        Thread(target=run, daemon=True).start()

    def _failed(self, message: str):
        self.problem.set_text(message)
        self.problem.set_visible(True)

    def _show(self, found: Path):
        texture = texture_from(found, PREVIEW_ROOM)
        if texture is None:
            self._failed(_("Ese formato de imagen no se admite."))
            return
        self.found = found
        while (child := self.preview.get_first_child()) is not None:
            self.preview.remove(child)
        self.preview.append(Gtk.Picture(paintable=texture, can_shrink=True, width_request=texture.get_width() // 2,
                                        height_request=texture.get_height() // 2))
        from PIL import Image
        with Image.open(found) as opened:
            self.size.set_text(f"{opened.width} × {opened.height}")
        self.stack.set_visible_child_name("chosen")

    def _use(self, found: Path | None):
        if found is not None:
            self.take(found)
            self.close()

    def _crop(self):
        if self.found is None:
            return
        from .extractor import ImageExtractor
        path, pages, title, index = self.source
        self.extractor = ImageExtractor(self, path, pages, title,
                                        lambda name: self._use(rpgimages.path(index, name)), index, picture=self.found)
        self.extractor.present()
