"""El lienzo del retoque a mano: tu recorte en grande, sobre cuadros de transparencia, con zoom y pincel.

Como en el visor de páginas: la rueda mueve y con Mayús hace zoom hacia donde apunta el ratón. El botón izquierdo pinta;
el derecho o el central arrastran la imagen."""
from collections.abc import Callable

import cairo
import numpy as np

from ..retouch import Retouch
from .widgets import Gdk, GLib, Gtk

SQUARE = 12                 # lado de los cuadros de transparencia, en pantalla
MIN_ZOOM, MAX_ZOOM = 0.05, 32.0
ZOOM_STEP = 1.25
WHEEL = 48                  # lo que se mueve con cada muesca de la rueda


class RetouchCanvas(Gtk.DrawingArea):
    def __init__(self, on_painted: Callable[[], None], on_zoomed: Callable[[], None]):
        super().__init__(hexpand=True, vexpand=True, content_width=380, content_height=520, focusable=True)
        self.on_painted, self.on_zoomed = on_painted, on_zoomed
        self.retouch: Retouch | None = None
        self.brush, self.erase = 12.0, True      # radio en píxeles del recorte, y si borra o recupera
        self.only_paper: int | None = None       # al borrar, solo lo que se parece al papel, hasta esta tolerancia
        self.zoom, self.offset = 1.0, (0.0, 0.0)
        self._fit_pending = False
        self._pointer: tuple[float, float] | None = None
        self._last: tuple[float, float] | None = None
        self._grabbed: tuple[float, float] | None = None
        self._buffer = bytearray()
        self._surface = None
        paint = Gtk.GestureDrag(button=Gdk.BUTTON_PRIMARY)
        paint.connect("drag-begin", self._paint_begin)
        paint.connect("drag-update", self._paint_update)
        paint.connect("drag-end", self._paint_end)
        self.add_controller(paint)
        for button in (Gdk.BUTTON_MIDDLE, Gdk.BUTTON_SECONDARY):
            move = Gtk.GestureDrag(button=button)
            move.connect("drag-begin", lambda _g, _x, _y: setattr(self, "_grabbed", self.offset))
            move.connect("drag-update", self._move_update)
            self.add_controller(move)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        wheel.connect("scroll", self._wheel)
        self.add_controller(wheel)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _c, x, y: self._moved((x, y)))
        motion.connect("leave", lambda _c: self._moved(None))
        self.add_controller(motion)
        self.set_cursor_from_name("crosshair")
        self.set_draw_func(self._draw)

    # ---- Lo que se retoca --------------------------------------------------------------------
    def show(self, retouch: Retouch | None):
        self.retouch, self._surface = retouch, None
        if retouch is None:
            return
        wide, tall = retouch.size
        self._buffer = bytearray(wide * tall * 4)
        self._refresh((0, 0, wide, tall))
        self._surface = cairo.ImageSurface.create_for_data(self._buffer, cairo.FORMAT_ARGB32, wide, tall, wide * 4)
        self.fit()

    def _refresh(self, area: tuple[int, int, int, int]):
        """Pone al día, en la imagen que dibuja cairo (premultiplicada), solo la zona cambiada."""
        left, top, right, bottom = area
        wide, tall = self.retouch.size
        if self._surface is not None:
            self._surface.flush()
        view = np.frombuffer(self._buffer, dtype=np.uint8).reshape(tall, wide, 4)
        alpha = self.retouch.alpha[top:bottom, left:right].astype(np.uint16)
        colors = self.retouch.colors[top:bottom, left:right].astype(np.uint16)
        view[top:bottom, left:right, :3] = (colors[..., ::-1] * alpha[..., None] // 255).astype(np.uint8)
        view[top:bottom, left:right, 3] = alpha.astype(np.uint8)
        if self._surface is not None:
            self._surface.mark_dirty()

    def paint(self, points: list[tuple[float, float]]):
        """Un trazo entero por esos puntos (en píxeles del recorte): lo mismo que arrastrar el pincel."""
        if self.retouch is None or not points:
            return
        self.retouch.begin()
        last = points[0]
        for point in points:
            self._stroke(last, point)
            last = point
        self.on_painted()

    def _stroke(self, start, end):
        if (area := self.retouch.stroke(start, end, self.brush, self.erase, self.only_paper)) is not None:
            self._refresh(area)
            self.queue_draw()

    def undo(self):
        if self.retouch is not None and self.retouch.undo():
            self._refresh((0, 0, *self.retouch.size))
            self.queue_draw()
            self.on_painted()

    # ---- Zoom y desplazamiento ---------------------------------------------------------------
    def to_image(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.offset[0]) / self.zoom, (y - self.offset[1]) / self.zoom

    def fit(self, drawing: bool = False):
        """La imagen entera, centrada. Si el lienzo aún no mide nada, se hará al dibujarlo (`drawing`)."""
        width, height = self.get_width(), self.get_height()
        if self.retouch is None or width <= 0 or height <= 0:
            self._fit_pending = True
            self.queue_draw()
            return
        self._fit_pending = False
        wide, tall = self.retouch.size
        self.zoom = min(max(min(width / wide, height / tall) * 0.96, MIN_ZOOM), MAX_ZOOM)
        self.offset = ((width - wide * self.zoom) / 2, (height - tall * self.zoom) / 2)
        if drawing:   # en pleno pintado no se puede cambiar el rótulo del zoom: GTK pintaría su caja sin tamaño
            GLib.idle_add(lambda: self.on_zoomed())
            return
        self.queue_draw()
        self.on_zoomed()

    def zoom_by(self, factor: float, at: tuple[float, float] | None = None):
        """Con `at` (en pantalla), lo que hay ahí no se mueve; si no, el centro."""
        at = at or (self.get_width() / 2, self.get_height() / 2)
        spot = self.to_image(*at)
        self.zoom = min(max(self.zoom * factor, MIN_ZOOM), MAX_ZOOM)
        self.offset = (at[0] - spot[0] * self.zoom, at[1] - spot[1] * self.zoom)
        self.queue_draw()
        self.on_zoomed()

    def pan(self, dx: float, dy: float):
        self.offset = (self.offset[0] + dx, self.offset[1] + dy)
        self.queue_draw()

    def _wheel(self, controller, dx, dy) -> bool:
        if controller.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK:
            step = dy or dx   # con Mayús hay escritorios que mandan la rueda como horizontal
            if step:
                self.zoom_by(ZOOM_STEP ** -step, self._pointer)
        else:
            self.pan(-dx * WHEEL, -dy * WHEEL)
        return True

    def _move_update(self, _gesture, dx, dy):
        if self._grabbed is not None:
            self.offset = (self._grabbed[0] + dx, self._grabbed[1] + dy)
            self.queue_draw()

    # ---- El pincel ---------------------------------------------------------------------------
    def _paint_begin(self, _gesture, x, y):
        if self.retouch is None:
            return
        self.retouch.begin()
        self._last = self.to_image(x, y)
        self._stroke(self._last, self._last)

    def _paint_update(self, gesture, dx, dy):
        if self.retouch is None or self._last is None:
            return
        _ok, x, y = gesture.get_start_point()
        there = self.to_image(x + dx, y + dy)
        self._pointer = (x + dx, y + dy)
        self._stroke(self._last, there)
        self._last = there

    def _paint_end(self, _gesture, _dx, _dy):
        if self._last is not None:
            self._last = None
            self.on_painted()

    def _moved(self, pointer):
        self._pointer = pointer
        self.queue_draw()

    # ---- Dibujo ------------------------------------------------------------------------------
    def _draw(self, _area, cr, width, height):
        if self._fit_pending and self.retouch is not None:
            self.fit(drawing=True)
        cr.set_source_rgb(0.12, 0.12, 0.13)
        cr.paint()
        if self.retouch is None or self._surface is None:
            return
        wide, tall = self.retouch.size
        left, top = self.offset
        shown = (max(left, 0), max(top, 0), min(left + wide * self.zoom, width), min(top + tall * self.zoom, height))
        if shown[2] > shown[0] and shown[3] > shown[1]:
            cr.save()
            cr.rectangle(shown[0], shown[1], shown[2] - shown[0], shown[3] - shown[1])
            cr.clip()
            cr.set_source_rgb(0.80, 0.80, 0.80)
            cr.paint()
            cr.set_source_rgb(0.58, 0.58, 0.58)
            for row in range(int(shown[1] // SQUARE), int(shown[3] // SQUARE) + 1):
                for column in range(int(shown[0] // SQUARE), int(shown[2] // SQUARE) + 1):
                    if (row + column) % 2:
                        cr.rectangle(column * SQUARE, row * SQUARE, SQUARE, SQUARE)
            cr.fill()
            cr.translate(left, top)
            cr.scale(self.zoom, self.zoom)
            cr.set_source_surface(self._surface, 0, 0)
            if self.zoom >= 3:   # muy ampliado, cada píxel nítido: se ve dónde acaba el trazo
                cr.get_source().set_filter(cairo.FILTER_NEAREST)
            cr.paint()
            cr.restore()
        if self._pointer is not None:   # el tamaño del pincel, bajo el ratón
            radius = max(self.brush * self.zoom, 2)
            for color, line in (((0, 0, 0), 2.5), ((1, 1, 1), 1.0)):
                cr.new_sub_path()
                cr.arc(*self._pointer, radius, 0, 6.2832)
                cr.set_source_rgb(*color)
                cr.set_line_width(line)
                cr.stroke()
