"""Extraer una imagen de las páginas de un libro: arrastras un rectángulo sobre la figura y se guarda ese recorte, con el
fondo transparente si quieres, y con zoom y pincel para retocarlo a mano. Sirve para ponerle imagen a un personaje sin
pasar por un programa de dibujo."""
import threading
from collections.abc import Callable
from pathlib import Path

import cairo
import numpy as np
from PIL import Image, ImageChops, ImageOps

from .. import imagecut, rpg, rpgimages
from ..handbook import HandbookError
from ..i18n import _
from ..retouch import Retouch
from ..settings import RPG_INDEX
from .retouchview import WHEEL, ZOOM_STEP, RetouchCanvas
from .widgets import Gdk, GLib, Gtk, later

FINAL_DPI = 300          # el recorte definitivo se vuelve a dibujar del PDF a esta resolución
CLOSE_AT_FINAL = 3       # píxeles que se engruesa la tinta a 300 ppp (a la resolución de la vista, 2)
CLOSE_AT_VIEW = 2
SQUARE = 12              # lado de los cuadros que dejan ver la transparencia
BRUSH = 12               # radio de partida del pincel, en píxeles del recorte
MAX_BRUSH = 120
MAX_PAGE_ZOOM = 12.0     # ampliación máxima de la página al elegir la zona


class _Surface:
    """Una imagen de Pillow como superficie de cairo (premultiplicada), conservando sus bytes mientras se use."""

    def __init__(self, image: Image.Image):
        rgba = np.asarray(image.convert("RGBA"), dtype=np.uint16)
        alpha = rgba[..., 3:4]
        rgb = (rgba[..., :3] * alpha // 255).astype(np.uint8)
        bgra = np.dstack([rgb[..., 2], rgb[..., 1], rgb[..., 0], rgba[..., 3].astype(np.uint8)])
        self.data = bytearray(np.ascontiguousarray(bgra).tobytes())
        self.size = image.size
        self.surface = cairo.ImageSurface.create_for_data(self.data, cairo.FORMAT_ARGB32, image.width, image.height,
                                                          image.width * 4)


def _zoom_bar(label: Gtk.Label, view) -> Gtk.Box:
    """Alejar, cuánto, acercar y «Ver entera»: para la página y para el lienzo."""
    bar = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
    out = Gtk.Button(icon_name="zoom-out-symbolic", tooltip_text=_("Alejar"))
    out.connect("clicked", lambda _b: view.zoom_by(1 / ZOOM_STEP))
    closer = Gtk.Button(icon_name="zoom-in-symbolic", tooltip_text=_("Acercar"))
    closer.connect("clicked", lambda _b: view.zoom_by(ZOOM_STEP))
    whole = Gtk.Button(label=_("Ver entera"))
    whole.connect("clicked", lambda _b: view.fit())
    for widget in (out, label, closer, whole):
        bar.append(widget)
    return bar


class PageSelector(Gtk.DrawingArea):
    """Una página con un rectángulo que se arrastra encima. La caja se guarda en fracciones de la página.

    Para afinar se amplía: Mayús + rueda hace zoom hacia donde apunta el ratón, la rueda mueve y también se arrastra la
    página con Mayús pulsada (o con el botón derecho o el central)."""

    def __init__(self, on_change: Callable[[tuple[float, float, float, float]], None],
                 on_zoomed: Callable[[], None] = lambda: None):
        super().__init__(hexpand=True, vexpand=True, content_width=380, content_height=520)
        self.on_change, self.on_zoomed = on_change, on_zoomed
        self.zoom = 1.0   # sobre la página entera
        self.shift = (0.0, 0.0)   # cuánto se ha movido desde el centro, en pantalla
        self._grabbed: tuple[float, float] | None = None
        self._pointer: tuple[float, float] | None = None
        self.picture: _Surface | None = None
        self.box: tuple[float, float, float, float] | None = None
        self._anchor: tuple[float, float] | None = None
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", self._end)
        self.add_controller(drag)
        for button in (Gdk.BUTTON_MIDDLE, Gdk.BUTTON_SECONDARY):
            move = Gtk.GestureDrag(button=button)
            move.connect("drag-begin", lambda _g, _x, _y: setattr(self, "_grabbed", self.shift))
            move.connect("drag-update", lambda _g, dx, dy: self._drag_page(dx, dy))
            move.connect("drag-end", lambda _g, _x, _y: setattr(self, "_grabbed", None))
            self.add_controller(move)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        wheel.connect("scroll", self._wheel)
        self.add_controller(wheel)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _c, x, y: setattr(self, "_pointer", (x, y)))
        motion.connect("leave", lambda _c: setattr(self, "_pointer", None))
        self.add_controller(motion)
        self.set_cursor_from_name("crosshair")
        self.set_draw_func(self._draw)

    def show_page(self, image: Image.Image | None):
        self.picture = _Surface(image) if image is not None else None
        self.box, self._anchor = None, None
        self.fit()

    # ---- Zoom y desplazamiento ---------------------------------------------------------------
    def fit(self):
        """La página entera."""
        self.zoom, self.shift = 1.0, (0.0, 0.0)
        self.queue_draw()
        self.on_zoomed()

    def zoom_by(self, factor: float, at: tuple[float, float] | None = None):
        """Con `at` (en pantalla), lo que hay ahí no se mueve; si no, el centro."""
        if self.picture is None:
            return
        wide, tall = self.get_width(), self.get_height()
        at = at or (wide / 2, tall / 2)
        left, top, scale = self._frame()
        spot = ((at[0] - left) / scale, (at[1] - top) / scale)
        self.zoom = min(max(self.zoom * factor, 1.0), MAX_PAGE_ZOOM)
        scale = self._scale()
        image_wide, image_tall = self.picture.size
        self._move_to((at[0] - spot[0] * scale - (wide - image_wide * scale) / 2,
                       at[1] - spot[1] * scale - (tall - image_tall * scale) / 2))
        self.on_zoomed()

    def pan(self, dx: float, dy: float):
        self._move_to((self.shift[0] + dx, self.shift[1] + dy))

    def _move_to(self, shift: tuple[float, float]):
        """Mueve la página sin que se salga: lo que cabe se queda centrado."""
        if self.picture is None:
            return
        scale = self._scale()
        room = [max((size * scale - area) / 2, 0.0)
                for size, area in zip(self.picture.size, (self.get_width(), self.get_height()), strict=True)]
        self.shift = tuple(min(max(value, -limit), limit) for value, limit in zip(shift, room, strict=True))
        self.queue_draw()

    def _drag_page(self, dx: float, dy: float):
        if self._grabbed is not None:
            self._move_to((self._grabbed[0] + dx, self._grabbed[1] + dy))

    def _wheel(self, controller, dx, dy) -> bool:
        if controller.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK:
            if step := dy or dx:   # con Mayús hay escritorios que mandan la rueda como horizontal
                self.zoom_by(ZOOM_STEP ** -step, self._pointer)
        else:
            self.pan(-dx * WHEEL, -dy * WHEEL)
        return True

    # ---- El rectángulo -----------------------------------------------------------------------
    def select(self, box):
        """Elige una zona (fracciones de la página) sin arrastrar: lo mismo que hace el ratón al soltar."""
        self.box = imagecut.clamp_box(box)
        self.queue_draw()
        self.on_change(self.box)

    def _frame(self) -> tuple[float, float, float]:
        """Dónde cae la página en el área: (x, y, escala)."""
        wide, tall = self.get_width(), self.get_height()
        image_wide, image_tall = self.picture.size
        scale = self._scale()
        return ((wide - image_wide * scale) / 2 + self.shift[0], (tall - image_tall * scale) / 2 + self.shift[1],
                scale)

    def _scale(self) -> float:
        image_wide, image_tall = self.picture.size
        return min(self.get_width() / image_wide, self.get_height() / image_tall) * self.zoom

    def _fraction(self, x: float, y: float) -> tuple[float, float]:
        left, top, scale = self._frame()
        image_wide, image_tall = self.picture.size
        return (min(max((x - left) / (image_wide * scale), 0.0), 1.0),
                min(max((y - top) / (image_tall * scale), 0.0), 1.0))

    def _begin(self, gesture, x, y):
        if self.picture is None:
            return
        if gesture.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK:   # con Mayús se mueve, no se elige
            self._grabbed, self._anchor = self.shift, None
            return
        self._anchor, self.box = self._fraction(x, y), None
        self.queue_draw()

    def _update(self, gesture, dx, dy):
        if self._anchor is None:
            return self._drag_page(dx, dy)
        if self.picture is None or self._anchor is None:
            return
        _ok, start_x, start_y = gesture.get_start_point()
        self.box = imagecut.clamp_box((*self._anchor, *self._fraction(start_x + dx, start_y + dy)))
        self.queue_draw()

    def _end(self, gesture, dx, dy):
        self._update(gesture, dx, dy)
        chosen, self._anchor, self._grabbed = self._anchor is not None, None, None
        if chosen and self.box is not None:
            self.on_change(self.box)

    def _draw(self, _area, cr, width, height):
        cr.set_source_rgb(0.12, 0.12, 0.13)
        cr.paint()
        if self.picture is None:
            return
        left, top, scale = self._frame()
        image_wide, image_tall = self.picture.size
        cr.save()
        cr.translate(left, top)
        cr.scale(scale, scale)
        cr.set_source_surface(self.picture.surface, 0, 0)
        cr.paint()
        cr.restore()
        if self.box is None:
            return
        x0, y0, x1, y1 = self.box
        rect = (left + x0 * image_wide * scale, top + y0 * image_tall * scale,
                (x1 - x0) * image_wide * scale, (y1 - y0) * image_tall * scale)
        cr.save()   # lo de fuera, oscurecido
        cr.rectangle(left, top, image_wide * scale, image_tall * scale)
        cr.rectangle(*rect)
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.set_source_rgba(0, 0, 0, 0.45)
        cr.fill()
        cr.restore()
        cr.rectangle(*rect)   # y el marco, con borde negro: se ve sobre cualquier fondo
        cr.set_source_rgb(0, 0, 0)
        cr.set_line_width(3)
        cr.stroke_preserve()
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(1.5)
        cr.set_dash([6, 4])
        cr.stroke()


class Preview(Gtk.DrawingArea):
    """Lo que saldrá, sobre cuadros claros y oscuros para que se vea qué es transparente."""

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, content_width=300, content_height=260)   # bajo: la columna cabe
        self.picture: _Surface | None = None
        self.set_draw_func(self._draw)

    def show(self, image: Image.Image | None):
        self.picture = _Surface(image) if image is not None else None
        self.queue_draw()

    def _draw(self, _area, cr, width, height):
        for row in range(int(height // SQUARE) + 1):
            for column in range(int(width // SQUARE) + 1):
                shade = 0.80 if (row + column) % 2 else 0.58
                cr.set_source_rgb(shade, shade, shade)
                cr.rectangle(column * SQUARE, row * SQUARE, SQUARE, SQUARE)
                cr.fill()
        if self.picture is None:
            return
        image_wide, image_tall = self.picture.size
        scale = min(width / image_wide, height / image_tall)
        cr.save()
        cr.translate((width - image_wide * scale) / 2, (height - image_tall * scale) / 2)
        cr.scale(scale, scale)
        cr.set_source_surface(self.picture.surface, 0, 0)
        cr.paint()
        cr.restore()


def _open_picture(path: Path) -> Image.Image | None:
    """Una imagen tuya, derecha y en RGB (o RGBA si trae transparencia); None si no se puede leer."""
    try:
        if path.stat().st_size > rpgimages.MAX_BYTES:
            return None
        with Image.open(path) as opened:
            opened.load()
            image = ImageOps.exif_transpose(opened)
            transparent = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
            return image.convert("RGBA" if transparent else "RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _without_paper(image: Image.Image, tolerance: int, close: int) -> Image.Image:
    """Quita el fondo sin devolver nada de lo que ya fuera transparente."""
    result = imagecut.remove_background(image, tolerance, close)
    if image.mode == "RGBA":
        result.putalpha(ImageChops.darker(result.getchannel("A"), image.getchannel("A")))
    return result


class ImageExtractor(Gtk.Window):
    """`path` y `pages`: el PDF y las páginas de la ficha; con `picture`, se recorta esa imagen tuya en vez de las
    páginas (y desde aquí se puede abrir otra). `on_done(nombre)` recibe la imagen ya guardada en tu carpeta."""

    def __init__(self, parent, path: str, pages: list[int], title: str, on_done: Callable[[str], None],
                 index: Path = RPG_INDEX, picture: Path | None = None):
        super().__init__(title=_("Extraer una imagen"), transient_for=parent, default_width=1000,
                         default_height=720)
        self.path, self.pages, self.on_done, self.index = path, list(pages), on_done, index
        self.source: Path | None = None   # la imagen tuya que se está recortando; sin ella, las páginas
        self.images: list[Image.Image | None] = [None] * len(self.pages)
        self.page, self.box, self._version, self._timer = 0, None, 0, 0
        self.retouch: Retouch | None = None   # mientras retocas a mano

        self.page_zoom = Gtk.Label(width_chars=6, label="100 %")
        self.selector = PageSelector(self._selected,
                                     lambda: self.page_zoom.set_text(f"{round(self.selector.zoom * 100)} %"))
        self.previous = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Página anterior"),
                                   sensitive=False)
        self.following = Gtk.Button(icon_name="go-next-symbolic", tooltip_text=_("Página siguiente"),
                                    sensitive=len(self.pages) > 1)
        self.page_label = Gtk.Label(hexpand=True)
        self.previous.connect("clicked", lambda _b: self._turn(-1))
        self.following.connect("clicked", lambda _b: self._turn(1))
        nav = self.nav = Gtk.Box(spacing=8, visible=len(self.pages) > 1)
        for widget in (self.previous, self.page_label, self.following):
            nav.append(widget)
        picking = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        picking.append(self.selector)
        picking.append(_zoom_bar(self.page_zoom, self.selector))
        picking.append(Gtk.Label(label=_("Mayús + rueda: zoom · Rueda o Mayús + arrastrar: mover"), wrap=True,
                                 justify=Gtk.Justification.CENTER, css_classes=["dim-label"]))
        picking.append(nav)
        sources = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        other = Gtk.Button(label=_("Abrir una imagen…"), tooltip_text=_("Recortar una imagen tuya en vez de las páginas"))
        other.connect("clicked", lambda _b: self._choose_picture())
        self.back_to_pages = Gtk.Button(label=_("Volver a las páginas"), visible=False)
        self.back_to_pages.connect("clicked", lambda _b: self._show_pages())
        sources.append(other)
        sources.append(self.back_to_pages)
        picking.append(sources)
        left = self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        left.add_named(picking, "page")
        left.add_named(self._retouch_side(), "retouch")

        self.hint = Gtk.Label(label=_("Arrastra sobre la página para elegir la figura."), xalign=0, wrap=True,
                              max_width_chars=34)
        self.preview = Preview()
        self.remove_background = Gtk.CheckButton(label=_("Quitar el fondo"), active=True, tooltip_text=_(
            "Borra el papel que toca el borde del recorte; lo que queda dentro del contorno se conserva"))
        self.tolerance = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, imagecut.MAX_TOLERANCE, 1)
        self.tolerance.set_value(imagecut.TOLERANCE)
        self.tolerance.set_draw_value(False)
        self.tolerance.set_tooltip_text(_("Cuánto puede parecerse un color al del papel para borrarse. Si falta "
                                          "fondo por quitar, súbela; si se come la figura, bájala."))
        self.remove_background.connect("toggled", lambda _b: self._changed())
        self.tolerance.connect("value-changed", lambda _s: self._changed())
        self.status = Gtk.Label(xalign=0, wrap=True, max_width_chars=34, css_classes=["dim-label"])
        self.use_button = Gtk.Button(label=_("Usar esta imagen"), css_classes=["suggested-action"], sensitive=False)
        self.use_button.connect("clicked", lambda _b: self._use())
        cancel = Gtk.Button(label=_("Cancelar"))
        cancel.connect("clicked", lambda _b: self.close())
        self.retouch_button = Gtk.Button(label=_("Retocar a mano"), sensitive=False, tooltip_text=_(
            "Amplía el recorte y borra o recupera con un pincel lo que haga falta"))
        self.retouch_button.connect("clicked", lambda _b: self._start_retouch())
        self.background_controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for widget in (self.remove_background, Gtk.Label(label=_("Tolerancia"), xalign=0), self.tolerance,
                       self.retouch_button):
            self.background_controls.append(widget)
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        buttons.append(cancel)
        buttons.append(self.use_button)
        # sin ensancharse: el sitio de la ventana es para la página o para el lienzo
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, width_request=330, hexpand=False)
        for widget in (Gtk.Label(label=title, xalign=0, wrap=True, max_width_chars=34, css_classes=["heading"]),
                       self.hint, self.preview, self.background_controls, self._brush_controls(), self.status,
                       buttons):
            right.append(widget)

        content = Gtk.Box(spacing=14, margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        content.append(left)
        content.append(right)
        self.set_child(content)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        self._show_page_label()
        self.status.set_text(_("Dibujando las páginas…"))
        threading.Thread(target=self._load, daemon=True).start()
        if picture is not None:
            self.open_picture(picture)

    # ---- Una imagen tuya ---------------------------------------------------------------------
    def _choose_picture(self):
        def chosen(dialog, result):
            try:
                found = dialog.open_finish(result)
            except GLib.Error:
                return
            if found.get_path() is not None:
                self.open_picture(Path(found.get_path()))
        from .rpgmedia import image_filters
        Gtk.FileDialog(title=_("Imagen que recortar"), filters=image_filters()).open(self, None, chosen)

    def open_picture(self, source: Path):
        """Recortar `source`: entera de partida; tu archivo no se toca."""
        image = _open_picture(source)
        if image is None:
            self.status.set_text(_("«{image}» no es una imagen válida.").format(image=source.name))
            return
        if self.retouch is not None:
            self._leave_retouch()
        self.source = source
        self.own_image = image
        self.nav.set_visible(False)
        self.back_to_pages.set_visible(bool(self.pages))
        self.remove_background.set_active(image.mode != "RGBA")   # si ya es transparente, se respeta
        self.hint.set_text(_("Arrastra para elegir una parte, o úsala entera."))
        self.selector.show_page(image)
        self.selector.select((0.0, 0.0, 1.0, 1.0))

    def _show_pages(self):
        if self.retouch is not None:
            self._leave_retouch()
        self.source = None
        self.nav.set_visible(len(self.pages) > 1)
        self.back_to_pages.set_visible(False)
        self.remove_background.set_active(True)
        self.hint.set_text(_("Arrastra sobre la página para elegir la figura."))
        self.box = None
        self.selector.show_page(self.images[self.page])
        self.preview.show(None)
        self._ready(False)

    def _shown(self) -> Image.Image | None:
        """Lo que hay delante: tu imagen o la página."""
        return self.own_image if self.source is not None else self.images[self.page]

    # ---- Las páginas ------------------------------------------------------------------------
    def _load(self):
        for number, page in enumerate(self.pages):
            later(self._page_ready, number, rpg.large_page(self.path, page))

    def _page_ready(self, number: int, image):
        self.images[number] = image
        if number == self.page and self.source is None:
            self.selector.show_page(image)
            self.status.set_text("" if image is not None else _("No se pudo dibujar esta página."))

    def _turn(self, step: int):
        self.page = min(max(self.page + step, 0), len(self.pages) - 1)
        self.previous.set_sensitive(self.page > 0)
        self.following.set_sensitive(self.page < len(self.pages) - 1)
        self.box = None
        self.selector.show_page(self.images[self.page])
        self.preview.show(None)
        self._ready(False)
        self._show_page_label()

    def _show_page_label(self):
        self.page_label.set_text(_("Página {number} de {count}").format(number=self.page + 1, count=len(self.pages)))

    # ---- La vista previa --------------------------------------------------------------------
    def _selected(self, box):
        self.box = box
        self._changed()

    def _ready(self, ready: bool):
        """Si hay una zona de la que sacar imagen."""
        self.use_button.set_sensitive(ready)
        self.retouch_button.set_sensitive(ready)

    def _changed(self):
        """Algo cambió (la zona, el fondo o la tolerancia): la vista previa se rehace sin que cada píxel del arrastre
        o de la tolerancia lance un cálculo."""
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(120, self._start_preview)

    def _start_preview(self) -> bool:
        self._timer = 0
        image = self._shown()
        if self.box is None or image is None:
            return False
        if not imagecut.big_enough(self.box, image.size):
            self.preview.show(None)
            self._ready(False)
            self.status.set_text(_("Esa zona es demasiado pequeña: arrastra sobre la figura entera."))
            return False
        self._version += 1
        version, box = self._version, self.box
        remove, tolerance = self.remove_background.get_active(), round(self.tolerance.get_value())
        self.status.set_text(_("Preparando la vista previa…"))

        def work():
            crop = imagecut.cut(image, box)
            if remove:
                crop = imagecut.trim(_without_paper(crop, tolerance, CLOSE_AT_VIEW))
            elif crop.mode == "RGBA":
                crop = imagecut.trim(crop)   # ya era transparente: se ajusta a la figura
            later(self._preview_ready, version, crop)
        threading.Thread(target=work, daemon=True).start()
        return False

    def _preview_ready(self, version: int, image: Image.Image):
        if version != self._version:   # llegó tarde: ya hay otra más reciente
            return
        self.preview.show(image)
        self._ready(True)
        text = (_("{wide} × {tall} px.") if self.source is not None else
                _("{wide} × {tall} px en la vista; al usarla se vuelve a dibujar con más detalle."))
        self.status.set_text(text.format(wide=image.width, tall=image.height))

    # ---- Retocarla a mano ---------------------------------------------------------------------
    def _retouch_side(self):
        """El lienzo y, debajo, su zoom."""
        self.canvas = RetouchCanvas(self._painted, self._zoomed)
        self.zoom_label = Gtk.Label(width_chars=6)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        side.append(self.canvas)
        side.append(_zoom_bar(self.zoom_label, self.canvas))
        return side

    def _brush_controls(self):
        box = self.brush_controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        tools = Gtk.Box(css_classes=["linked"])
        self.erase_tool = Gtk.ToggleButton(label=_("Borrar"), active=True, hexpand=True)
        self.restore_tool = Gtk.ToggleButton(label=_("Recuperar"), group=self.erase_tool, hexpand=True)
        self.erase_tool.connect("toggled", lambda _b: self._tool_changed())
        tools.append(self.erase_tool)
        tools.append(self.restore_tool)
        self.only_white = Gtk.CheckButton(label=_("Solo blanco"), tooltip_text=_(
            "El pincel solo borra lo que es del color del papel: puedes pasar por encima del contorno sin comértelo"))
        self.white_tolerance = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, imagecut.MAX_TOLERANCE, 1)
        self.white_tolerance.set_value(imagecut.TOLERANCE)
        self.white_tolerance.set_draw_value(True)
        self.white_controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
        self.white_controls.append(Gtk.Label(label=_("Tolerancia del blanco"), xalign=0))
        self.white_controls.append(self.white_tolerance)
        self.only_white.connect("toggled", lambda _b: self._tool_changed())
        self.white_tolerance.connect("value-changed", lambda _s: self._tool_changed())
        self.brush = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, MAX_BRUSH, 1)
        self.brush.set_value(BRUSH)
        self.brush.set_draw_value(True)
        self.brush.connect("value-changed", lambda scale: self._brush_size(scale.get_value()))
        self.undo_button = Gtk.Button(label=_("Deshacer el trazo"), sensitive=False, tooltip_text="Ctrl+Z")
        self.undo_button.connect("clicked", lambda _b: self.canvas.undo())
        discard = Gtk.Button(label=_("Volver a la zona (descarta los retoques)"))
        discard.get_child().set_wrap(True)
        discard.get_child().set_max_width_chars(28)   # en una línea ensancharía la columna a costa del lienzo
        discard.connect("clicked", lambda _b: self._leave_retouch())
        help_text = Gtk.Label(label=_("La rueda mueve la imagen; con Mayús, hace zoom. El botón izquierdo pinta y el "
                                      "derecho la arrastra."),
                              xalign=0, wrap=True, max_width_chars=34, css_classes=["dim-label"])
        for widget in (tools, self.only_white, self.white_controls,
                       Gtk.Label(label=_("Tamaño del pincel"), xalign=0), self.brush, self.undo_button,
                       discard, help_text):
            box.append(widget)
        return box

    def _tool_changed(self):
        """Borrar o recuperar, y si al borrar solo cuenta el blanco (recuperar no filtra nada)."""
        erasing = self.erase_tool.get_active()
        self.only_white.set_sensitive(erasing)
        self.white_controls.set_visible(erasing and self.only_white.get_active())
        self.canvas.erase = erasing
        self.canvas.only_paper = round(self.white_tolerance.get_value()) if self.only_white.get_active() else None

    def _brush_size(self, size: float):
        self.canvas.brush = size
        self.canvas.queue_draw()

    def _zoomed(self):
        self.zoom_label.set_text(f"{round(self.canvas.zoom * 100)} %")

    def _settings(self):
        return (self.box, self.pages[self.page], self.remove_background.get_active(),
                round(self.tolerance.get_value()))

    def _render(self, box, page: int) -> Image.Image:
        """La zona elegida: de tu imagen, tal cual; de las páginas, dibujada otra vez del PDF a más resolución, así no
        sale pixelada."""
        if self.source is not None:
            crop = imagecut.cut(self.own_image, box)
            crop.thumbnail((rpgimages.SIDE, rpgimages.SIDE))
            return crop
        _count, points_wide, points_tall = rpg.page_info(Path(self.path))
        size = (round(points_wide * FINAL_DPI / 72), round(points_tall * FINAL_DPI / 72))
        return rpg.render(Path(self.path), page, FINAL_DPI, imagecut.pixels(box, size))

    def _start_retouch(self):
        if self.box is None:
            return
        box, page, remove, tolerance = self._settings()
        self._ready(False)
        self.background_controls.set_sensitive(False)
        self.status.set_text(_("Preparando el retoque…"))

        def work():
            try:
                original = self._render(box, page)
                result = _without_paper(original, tolerance, CLOSE_AT_FINAL) if remove else original.convert("RGBA")
                retouch = Retouch(original, result)
            except (HandbookError, OSError, ValueError) as error:
                later(self._failed, str(error))
                return
            later(self._retouching, retouch)
        threading.Thread(target=work, daemon=True).start()

    def _retouching(self, retouch: Retouch):
        self.retouch = retouch
        self.background_controls.set_sensitive(True)
        self.background_controls.set_visible(False)
        self.brush_controls.set_visible(True)
        self.stack.set_visible_child_name("retouch")
        self.canvas.brush = self.brush.get_value()
        self._tool_changed()
        self.canvas.show(retouch)
        self.hint.set_text(_("Pinta sobre la imagen lo que sobre; con «Recuperar», lo que falte."))
        self.status.set_text("")
        self.use_button.set_sensitive(True)
        self._painted()

    def _painted(self):
        self.preview.show(self.retouch.image())
        self.undo_button.set_sensitive(self.retouch.can_undo)

    def _leave_retouch(self):
        self.retouch = None
        self.canvas.show(None)
        self.stack.set_visible_child_name("page")
        self.brush_controls.set_visible(False)
        self.background_controls.set_visible(True)
        self.hint.set_text(_("Arrastra para elegir una parte, o úsala entera.") if self.source is not None else
                           _("Arrastra sobre la página para elegir la figura."))
        self._changed()

    def _key(self, _controller, value, _code, state) -> bool:
        if self.retouch is not None and value in (Gdk.KEY_z, Gdk.KEY_Z) and state & Gdk.ModifierType.CONTROL_MASK:
            self.canvas.undo()
            return True
        return False

    # ---- Guardarla --------------------------------------------------------------------------
    def _use(self):
        if self.box is None:
            return
        box, page, remove, tolerance = self._settings()
        retouched = self.retouch.image() if self.retouch is not None else None
        self.use_button.set_sensitive(False)
        self.status.set_text(_("Extrayendo la imagen…"))

        def work():
            try:
                if retouched is not None:   # lo que ves en el lienzo, ajustado a lo que has dejado
                    image = imagecut.trim(retouched)
                else:
                    image = self._render(box, page)
                    if remove:
                        image = imagecut.trim(_without_paper(image, tolerance, CLOSE_AT_FINAL))
                    elif image.mode == "RGBA":
                        image = imagecut.trim(image)
                name = rpgimages.add_image(self.index, image)
            except (HandbookError, rpgimages.ImageError, OSError, ValueError) as error:
                later(self._failed, str(error))
                return
            later(self._finish, name)
        threading.Thread(target=work, daemon=True).start()

    def _finish(self, name: str):
        self.on_done(name)
        self.close()

    def _failed(self, message: str):
        self.status.set_text(message)
        self.background_controls.set_sensitive(True)
        self._ready(True)
