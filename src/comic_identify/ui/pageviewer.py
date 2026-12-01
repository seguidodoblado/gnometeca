"""La ventana grande de las páginas de tus libros: una debajo de otra; la rueda y el arrastre sirven para moverse, y con
Mayús la rueda hace zoom hacia donde apunta el ratón."""
from threading import Thread

from .. import pagelayout
from ..i18n import _
from .widgets import Gdk, Gtk, gi, icon_button, later

gi.require_version("Graphene", "1.0")
from gi.repository import Graphene

ARROW, MARGIN = 60, 24
LEAST_WIDTH = 460   # para que quepan los botones


class _Page(Gtk.Widget):
    """Una página a un tamaño exacto: un Gtk.Picture pediría siempre el de la imagen y el zoom no podría reducirlo."""

    def __init__(self, texture):
        super().__init__(halign=Gtk.Align.CENTER)
        self.texture, self.size = texture, (texture.get_width(), texture.get_height())
        self.shown = self.size

    def show_at(self, zoom: float):
        self.shown = pagelayout.scaled(self.size, zoom)
        self.queue_resize()

    def do_measure(self, orientation, _for_size):
        side = self.shown[0 if orientation == Gtk.Orientation.HORIZONTAL else 1]
        return side, side, -1, -1

    def do_snapshot(self, snapshot):
        area = Graphene.Rect().init(0, 0, self.get_width(), self.get_height())
        snapshot.append_texture(self.texture, area)


class PageViewer(Gtk.Window):
    """`load()` devuelve las texturas, en orden (se llama desde un hilo); `first`: la que se ve al abrir; `room`: lo
    más que puede medir. La ventana se enseña cuando ya sabe qué páginas tiene, con el tamaño que les va."""

    def __init__(self, parent, title: str, room: tuple[int, int], load, first: int = 0):
        super().__init__(title=title, transient_for=parent)
        self.room, self._parent = room, parent
        self.zoom, self.pages, self._first = 1.0, [], first
        self._pointer: tuple[float, float] | None = None
        self._drag_from: tuple[float, float] | None = None
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=pagelayout.GAP, valign=Gtk.Align.START)
        self.scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True, focusable=True)
        self.scroll.set_child(self.column)

        bar = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=6, margin_bottom=6)
        for name, tip, action in (("zoom-out-symbolic", _("Reducir"), lambda: self.zoom_by(1 / pagelayout.STEP)),
                                  ("zoom-in-symbolic", _("Ampliar"), lambda: self.zoom_by(pagelayout.STEP))):
            button = Gtk.Button(icon_name=name, tooltip_text=tip)
            button.connect("clicked", lambda _b, a=action: a())
            bar.append(button)
        fit = icon_button(("zoom-fit-best-symbolic",), _("Ajustar al ancho"))
        fit.connect("clicked", lambda _b: self.fit())
        bar.append(fit)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.scroll)
        self.chrome = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)   # lo que no son páginas
        self.chrome.append(bar)
        self.chrome.append(Gtk.Label(label=_("Rueda o arrastrar: mover · Mayús + rueda: zoom"), wrap=True,
                                     justify=Gtk.Justification.CENTER, css_classes=["dim-label"], margin_bottom=6))
        box.append(self.chrome)
        self.set_child(box)

        # en la fase de captura: antes de que la zona con desplazamiento se quede con la rueda o con el arrastre
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES,
                                          propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._wheel)
        self.scroll.add_controller(wheel)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _c, x, y: setattr(self, "_pointer", (x, y)))
        motion.connect("leave", lambda _c: setattr(self, "_pointer", None))
        self.scroll.add_controller(motion)
        drag = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag_update)
        drag.connect("drag-end", lambda *_args: self.scroll.set_cursor_from_name("grab"))
        self.scroll.add_controller(drag)
        self.scroll.set_cursor_from_name("grab")
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)

        parent.set_cursor_from_name("progress")
        Thread(target=lambda: later(self._loaded, load()), daemon=True).start()

    def _loaded(self, textures: list):
        self._parent.set_cursor(None)
        if not textures:
            self.column.append(Gtk.Label(label=_("No se pudieron leer las páginas de tu archivo: ¿lo has movido?"),
                                         wrap=True, margin_top=24, margin_bottom=24))
            self.set_default_size(LEAST_WIDTH, -1)
            self.present()
            return
        self.pages = [_Page(texture) for texture in textures]
        for page in self.pages:
            self.column.append(page)
        self._first = min(self._first, len(self.pages) - 1)
        below = self.chrome.measure(Gtk.Orientation.VERTICAL, LEAST_WIDTH)[1]
        self.wanted = pagelayout.view_size(self.sizes, self._first, (self.room[0], self.room[1] - below), MARGIN,
                                           LEAST_WIDTH)
        self.set_default_size(self.wanted[0], self.wanted[1] + below)
        self._opening = True
        self.scroll.add_tick_callback(self._open_fitted)
        self.present()

    def _open_fitted(self, *_args) -> bool:
        """En cuanto la ventana sabe lo que mide: la página que se pulsó, entera y arriba."""
        if self.scroll.get_width() <= 0 or self.scroll.get_height() <= 0:
            return True
        view = (self.scroll.get_width() - MARGIN, self.scroll.get_height())
        self.set_zoom(pagelayout.whole_page(self.sizes[self._first], view))
        self._place(0, pagelayout.origin(self.sizes, self.zoom, self._first, self.scroll.get_width())[1])
        self._opening = False
        return False

    @property
    def sizes(self) -> list[tuple[int, int]]:
        return [page.size for page in self.pages]

    def _view(self) -> tuple[int, int]:
        return self.scroll.get_width(), self.scroll.get_height()

    def _scrolled(self) -> tuple[float, float]:
        return self.scroll.get_hadjustment().get_value(), self.scroll.get_vadjustment().get_value()

    def _place(self, x: float, y: float):
        """Desplaza a (x, y). Los límites se ponen ya: GTK no los pondría al día hasta redibujar."""
        total, view = pagelayout.content(self.sizes, self.zoom), self._view()
        for adjustment, value, whole, seen in zip((self.scroll.get_hadjustment(), self.scroll.get_vadjustment()),
                                                  (x, y), total, view, strict=True):
            adjustment.set_upper(max(whole, seen))
            adjustment.set_value(value)

    def set_zoom(self, zoom: float, pointer: tuple[float, float] | None = None):
        """Con `pointer` (en la zona de las páginas), lo que hay ahí no se mueve; si no, el centro."""
        if not self.pages:
            return
        new, view = pagelayout.clamp(zoom), self._view()
        spot = pointer or (view[0] / 2, view[1] / 2)
        x, y = pagelayout.zoomed_scroll(self.sizes, self.zoom, new, view, self._scrolled(), spot)
        self.zoom = new
        for page in self.pages:
            page.show_at(new)
        self._place(x, y)

    def zoom_by(self, factor: float, pointer: tuple[float, float] | None = None):
        self.set_zoom(self.zoom * factor, pointer)

    def fit(self):
        if self.pages:
            self.set_zoom(pagelayout.fit_width(self.sizes, max(100, self.scroll.get_width() - MARGIN)))

    def _wheel(self, controller, dx, dy) -> bool:
        """Con Mayús, zoom hacia el ratón; sin ella no se toca: la zona con desplazamiento mueve las páginas."""
        if not self.pages or not controller.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK:
            return False
        if turn := dy or dx:   # con Mayús, GTK puede dar el giro en horizontal
            self.zoom_by(pagelayout.STEP ** -max(-3.0, min(3.0, turn)), self._pointer)
        return True

    def _on_scrollbar(self, x: float, y: float) -> bool:
        widget = self.scroll.pick(x, y, Gtk.PickFlags.DEFAULT)
        while widget is not None and widget is not self.scroll:
            if isinstance(widget, Gtk.Scrollbar):
                return True
            widget = widget.get_parent()
        return False

    def _drag_begin(self, gesture, x, y):
        if self._on_scrollbar(x, y):   # las barras se siguen manejando como siempre
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            self._drag_from = None
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._drag_from = self._scrolled()
        self.scroll.set_cursor_from_name("grabbing")

    def _drag_update(self, _gesture, dx: float, dy: float):
        if self._drag_from is None:
            return
        self.scroll.get_hadjustment().set_value(self._drag_from[0] - dx)
        self.scroll.get_vadjustment().set_value(self._drag_from[1] - dy)

    def _key(self, _controller, value, _code, _state) -> bool:
        vertical, horizontal = self.scroll.get_vadjustment(), self.scroll.get_hadjustment()
        page = max(ARROW, self.scroll.get_height() - ARROW)
        moves = {Gdk.KEY_Up: (vertical, -ARROW), Gdk.KEY_Down: (vertical, ARROW), Gdk.KEY_Left: (horizontal, -ARROW),
                 Gdk.KEY_Right: (horizontal, ARROW), Gdk.KEY_Page_Up: (vertical, -page),
                 Gdk.KEY_Page_Down: (vertical, page)}
        if value == Gdk.KEY_Escape:
            self.close()
        elif value in moves:
            adjustment, step = moves[value]
            adjustment.set_value(adjustment.get_value() + step)
        elif value in (Gdk.KEY_plus, Gdk.KEY_KP_Add):
            self.zoom_by(pagelayout.STEP)
        elif value in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.zoom_by(1 / pagelayout.STEP)
        elif value in (Gdk.KEY_0, Gdk.KEY_KP_0):
            self.fit()
        else:
            return False
        return True


