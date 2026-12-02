"""Extraer una imagen de las páginas de un libro: arrastras un rectángulo sobre la figura y se guarda ese recorte, con el
fondo transparente si quieres. Sirve para ponerle imagen a un personaje sin pasar por un programa de dibujo."""
import threading
from collections.abc import Callable
from pathlib import Path

import cairo
import numpy as np
from PIL import Image

from .. import imagecut, rpg, rpgimages
from ..handbook import HandbookError
from ..i18n import _
from ..settings import RPG_INDEX
from .widgets import GLib, Gtk, later

FINAL_DPI = 300          # el recorte definitivo se vuelve a dibujar del PDF a esta resolución
CLOSE_AT_FINAL = 3       # píxeles que se engruesa la tinta a 300 ppp (a la resolución de la vista, 2)
CLOSE_AT_VIEW = 2
SQUARE = 12              # lado de los cuadros que dejan ver la transparencia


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


class PageSelector(Gtk.DrawingArea):
    """Una página con un rectángulo que se arrastra encima. La caja se guarda en fracciones de la página."""

    def __init__(self, on_change: Callable[[tuple[float, float, float, float]], None]):
        super().__init__(hexpand=True, vexpand=True, content_width=380, content_height=520)
        self.on_change = on_change
        self.picture: _Surface | None = None
        self.box: tuple[float, float, float, float] | None = None
        self._anchor: tuple[float, float] | None = None
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", self._end)
        self.add_controller(drag)
        self.set_cursor_from_name("crosshair")
        self.set_draw_func(self._draw)

    def show_page(self, image: Image.Image | None):
        self.picture = _Surface(image) if image is not None else None
        self.box, self._anchor = None, None
        self.queue_draw()

    def select(self, box):
        """Elige una zona (fracciones de la página) sin arrastrar: lo mismo que hace el ratón al soltar."""
        self.box = imagecut.clamp_box(box)
        self.queue_draw()
        self.on_change(self.box)

    def _frame(self) -> tuple[float, float, float]:
        """Dónde cae la página en el área: (x, y, escala)."""
        wide, tall = self.get_width(), self.get_height()
        image_wide, image_tall = self.picture.size
        scale = min(wide / image_wide, tall / image_tall)
        return (wide - image_wide * scale) / 2, (tall - image_tall * scale) / 2, scale

    def _fraction(self, x: float, y: float) -> tuple[float, float]:
        left, top, scale = self._frame()
        image_wide, image_tall = self.picture.size
        return (min(max((x - left) / (image_wide * scale), 0.0), 1.0),
                min(max((y - top) / (image_tall * scale), 0.0), 1.0))

    def _begin(self, _gesture, x, y):
        if self.picture is not None:
            self._anchor, self.box = self._fraction(x, y), None
            self.queue_draw()

    def _update(self, gesture, dx, dy):
        if self.picture is None or self._anchor is None:
            return
        _ok, start_x, start_y = gesture.get_start_point()
        self.box = imagecut.clamp_box((*self._anchor, *self._fraction(start_x + dx, start_y + dy)))
        self.queue_draw()

    def _end(self, gesture, dx, dy):
        self._update(gesture, dx, dy)
        self._anchor = None
        if self.box is not None:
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
        super().__init__(hexpand=True, content_width=300, content_height=340)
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


class ImageExtractor(Gtk.Window):
    """`path` y `pages`: el PDF y las páginas de la ficha. `on_done(nombre)` recibe la imagen ya guardada en tu carpeta."""

    def __init__(self, parent, path: str, pages: list[int], title: str, on_done: Callable[[str], None],
                 index: Path = RPG_INDEX):
        super().__init__(title=_("Extraer una imagen de las páginas"), transient_for=parent, default_width=1000,
                         default_height=720)
        self.path, self.pages, self.on_done, self.index = path, list(pages), on_done, index
        self.images: list[Image.Image | None] = [None] * len(self.pages)
        self.page, self.box, self._version, self._timer = 0, None, 0, 0

        self.selector = PageSelector(self._selected)
        self.previous = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Página anterior"),
                                   sensitive=False)
        self.following = Gtk.Button(icon_name="go-next-symbolic", tooltip_text=_("Página siguiente"),
                                    sensitive=len(self.pages) > 1)
        self.page_label = Gtk.Label(hexpand=True)
        self.previous.connect("clicked", lambda _b: self._turn(-1))
        self.following.connect("clicked", lambda _b: self._turn(1))
        nav = Gtk.Box(spacing=8, visible=len(self.pages) > 1)
        for widget in (self.previous, self.page_label, self.following):
            nav.append(widget)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.append(self.selector)
        left.append(nav)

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
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        buttons.append(cancel)
        buttons.append(self.use_button)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, width_request=330)
        for widget in (Gtk.Label(label=title, xalign=0, wrap=True, max_width_chars=34, css_classes=["heading"]),
                       self.hint, self.preview, self.remove_background,
                       Gtk.Label(label=_("Tolerancia"), xalign=0), self.tolerance, self.status, buttons):
            right.append(widget)

        content = Gtk.Box(spacing=14, margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        content.append(left)
        content.append(right)
        self.set_child(content)
        self._show_page_label()
        self.status.set_text(_("Dibujando las páginas…"))
        threading.Thread(target=self._load, daemon=True).start()

    # ---- Las páginas ------------------------------------------------------------------------
    def _load(self):
        for number, page in enumerate(self.pages):
            later(self._page_ready, number, rpg.large_page(self.path, page))

    def _page_ready(self, number: int, image):
        self.images[number] = image
        if number == self.page:
            self.selector.show_page(image)
            self.status.set_text("" if image is not None else _("No se pudo dibujar esta página."))

    def _turn(self, step: int):
        self.page = min(max(self.page + step, 0), len(self.pages) - 1)
        self.previous.set_sensitive(self.page > 0)
        self.following.set_sensitive(self.page < len(self.pages) - 1)
        self.box = None
        self.selector.show_page(self.images[self.page])
        self.preview.show(None)
        self.use_button.set_sensitive(False)
        self._show_page_label()

    def _show_page_label(self):
        self.page_label.set_text(_("Página {number} de {count}").format(number=self.page + 1, count=len(self.pages)))

    # ---- La vista previa --------------------------------------------------------------------
    def _selected(self, box):
        self.box = box
        self._changed()

    def _changed(self):
        """Algo cambió (la zona, el fondo o la tolerancia): la vista previa se rehace sin que cada píxel del arrastre
        o de la tolerancia lance un cálculo."""
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(120, self._start_preview)

    def _start_preview(self) -> bool:
        self._timer = 0
        image = self.images[self.page]
        if self.box is None or image is None:
            return False
        if not imagecut.big_enough(self.box, image.size):
            self.preview.show(None)
            self.use_button.set_sensitive(False)
            self.status.set_text(_("Esa zona es demasiado pequeña: arrastra sobre la figura entera."))
            return False
        self._version += 1
        version, box = self._version, self.box
        remove, tolerance = self.remove_background.get_active(), round(self.tolerance.get_value())
        self.status.set_text(_("Preparando la vista previa…"))

        def work():
            crop = imagecut.cut(image, box)
            if remove:
                crop = imagecut.trim(imagecut.remove_background(crop, tolerance, CLOSE_AT_VIEW))
            later(self._preview_ready, version, crop)
        threading.Thread(target=work, daemon=True).start()
        return False

    def _preview_ready(self, version: int, image: Image.Image):
        if version != self._version:   # llegó tarde: ya hay otra más reciente
            return
        self.preview.show(image)
        self.use_button.set_sensitive(True)
        self.status.set_text(_("{wide} × {tall} px en la vista; al usarla se vuelve a dibujar con más detalle.").format(
            wide=image.width, tall=image.height))

    # ---- Guardarla --------------------------------------------------------------------------
    def _use(self):
        if self.box is None:
            return
        box, page = self.box, self.pages[self.page]
        remove, tolerance = self.remove_background.get_active(), round(self.tolerance.get_value())
        self.use_button.set_sensitive(False)
        self.status.set_text(_("Extrayendo la imagen…"))

        def work():
            try:   # del PDF otra vez, a más resolución y solo la zona: así no sale pixelada
                _count, points_wide, points_tall = rpg.page_info(Path(self.path))
                size = (round(points_wide * FINAL_DPI / 72), round(points_tall * FINAL_DPI / 72))
                image = rpg.render(Path(self.path), page, FINAL_DPI, imagecut.pixels(box, size))
                if remove:
                    image = imagecut.trim(imagecut.remove_background(image, tolerance, CLOSE_AT_FINAL))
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
        self.use_button.set_sensitive(True)
