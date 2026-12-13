"""La ventana grande de las páginas de tus libros: una debajo de otra; la rueda y el arrastre sirven para moverse, y con
Mayús la rueda hace zoom hacia donde apunta el ratón."""
from threading import Thread

from .. import pagelayout
from ..i18n import _
from .widgets import Gdk, GLib, Gtk, gi, icon_button, later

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


FixedImage = _Page   # y para quien quiera una imagen que ni crezca con el sitio ni dependa de sus píxeles


def zoom_button(child, tip: str, action):
    """Una imagen de una ficha: con la lupa en el puntero, y al pulsarla `action()` la abre en grande."""
    button = Gtk.Button(child=child, halign=Gtk.Align.CENTER, css_classes=["flat", "portrait-open"], tooltip_text=tip)
    button.set_cursor_from_name("zoom-in")
    button.connect("clicked", lambda _b: action())
    return button


class PagesArea(Gtk.ScrolledWindow):
    """Las páginas, una debajo de otra: se mueven con la rueda, arrastrando o con las teclas, y con Mayús la rueda hace
    zoom hacia el ratón."""

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, focusable=True)
        self.zoom, self.pages, self.opening = 1.0, [], False
        self._pointer: tuple[float, float] | None = None
        self._drag_from: tuple[float, float] | None = None
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=pagelayout.GAP, valign=Gtk.Align.START)
        self.set_child(self.column)
        # en la fase de captura: antes de que la zona con desplazamiento se quede con la rueda o con el arrastre
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES,
                                          propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._wheel)
        self.add_controller(wheel)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _c, x, y: setattr(self, "_pointer", (x, y)))
        motion.connect("leave", lambda _c: setattr(self, "_pointer", None))
        self.add_controller(motion)
        drag = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag_update)
        drag.connect("drag-end", lambda *_args: self.set_cursor_from_name("grab"))
        self.add_controller(drag)
        self.set_cursor_from_name("grab")

    def show_pages(self, textures: list):
        while (child := self.column.get_first_child()) is not None:
            self.column.remove(child)
        self.pages = [_Page(texture) for texture in textures]
        for page in self.pages:
            self.column.append(page)

    def open_at(self, first: int):
        """Cuando sepa lo que mide: la página `first`, entera y arriba."""
        self._first, self.opening = first, True
        self.add_tick_callback(self._open_fitted)

    def _open_fitted(self, *_args) -> bool:
        if self._first >= len(self.pages):   # entretanto se han quitado las páginas (se ha pasado a otra ficha)
            self.opening = False
            return False
        if self.get_width() <= 0 or self.get_height() <= 0:
            return True
        self.set_zoom(pagelayout.whole_page(self.sizes[self._first], (self.get_width() - MARGIN, self.get_height())))
        self._place(0, pagelayout.origin(self.sizes, self.zoom, self._first, self.get_width())[1])
        self.opening = False
        return False

    @property
    def sizes(self) -> list[tuple[int, int]]:
        return [page.size for page in self.pages]

    def _view(self) -> tuple[int, int]:
        return self.get_width(), self.get_height()

    def _scrolled(self) -> tuple[float, float]:
        return self.get_hadjustment().get_value(), self.get_vadjustment().get_value()

    def _place(self, x: float, y: float):
        """Desplaza a (x, y). Los límites se ponen ya: GTK no los pondría al día hasta redibujar."""
        total, view = pagelayout.content(self.sizes, self.zoom), self._view()
        for adjustment, value, whole, seen in zip((self.get_hadjustment(), self.get_vadjustment()),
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
            self.set_zoom(pagelayout.fit_width(self.sizes, max(100, self.get_width() - MARGIN)))

    def _wheel(self, controller, dx, dy) -> bool:
        """Con Mayús, zoom hacia el ratón; sin ella no se toca: la zona con desplazamiento mueve las páginas."""
        if not self.pages or not controller.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK:
            return False
        if turn := dy or dx:   # con Mayús, GTK puede dar el giro en horizontal
            self.zoom_by(pagelayout.STEP ** -max(-3.0, min(3.0, turn)), self._pointer)
        return True

    def _on_scrollbar(self, x: float, y: float) -> bool:
        widget = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        while widget is not None and widget is not self:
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
        self.set_cursor_from_name("grabbing")

    def _drag_update(self, _gesture, dx: float, dy: float):
        if self._drag_from is None:
            return
        self.get_hadjustment().set_value(self._drag_from[0] - dx)
        self.get_vadjustment().set_value(self._drag_from[1] - dy)

    def key(self, value) -> bool:
        """Las teclas de movimiento y de zoom; falso si no es ninguna."""
        vertical, horizontal = self.get_vadjustment(), self.get_hadjustment()
        page = max(ARROW, self.get_height() - ARROW)
        moves = {Gdk.KEY_Up: (vertical, -ARROW), Gdk.KEY_Down: (vertical, ARROW), Gdk.KEY_Left: (horizontal, -ARROW),
                 Gdk.KEY_Right: (horizontal, ARROW), Gdk.KEY_Page_Up: (vertical, -page),
                 Gdk.KEY_Page_Down: (vertical, page)}
        if value in moves:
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




class PageViewer(Gtk.Window):
    """`load()` devuelve las páginas ya decodificadas (bytes de imagen), en orden (se llama desde un hilo: la
    textura de GTK se construye aquí, de vuelta en el hilo principal, nunca en el de `load()` — issue #45);
    `first`: la que se ve al abrir; `room`: lo más que puede medir. La ventana se enseña cuando ya sabe qué
    páginas tiene, con el tamaño que les va."""

    def __init__(self, parent, title: str, room: tuple[int, int], load, first: int = 0):
        super().__init__(title=title, transient_for=parent)
        self.room, self._parent, self._first = room, parent, first
        self.area = PagesArea()
        bar = zoom_bar(self.area)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.area)
        self.chrome = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)   # lo que no son páginas
        self.chrome.append(bar)
        self.chrome.append(Gtk.Label(label=_("Rueda o arrastrar: mover · Mayús + rueda: zoom"), wrap=True,
                                     justify=Gtk.Justification.CENTER, css_classes=["dim-label"], margin_bottom=6))
        box.append(self.chrome)
        self.set_child(box)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        parent.set_cursor_from_name("progress")
        Thread(target=lambda: later(self._loaded, load()), daemon=True).start()

    def _key(self, _controller, value, _code, _state) -> bool:
        if value == Gdk.KEY_Escape:
            self.close()
            return True
        return self.area.key(value)

    def _loaded(self, pages: list):
        self._parent.set_cursor(None)
        textures = []
        for data in pages:
            try:
                textures.append(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
            except GLib.Error:
                pass
        if not textures:
            self.area.column.append(Gtk.Label(label=_("No se pudieron leer las páginas de tu archivo: ¿lo has movido?"),
                                              wrap=True, margin_top=24, margin_bottom=24))
            self.set_default_size(LEAST_WIDTH, -1)
            self.present()
            return
        self.area.show_pages(textures)
        first = min(self._first, len(textures) - 1)
        below = self.chrome.measure(Gtk.Orientation.VERTICAL, LEAST_WIDTH)[1]
        self.wanted = pagelayout.view_size(self.area.sizes, first, (self.room[0], self.room[1] - below), MARGIN,
                                           LEAST_WIDTH)
        self.set_default_size(self.wanted[0], self.wanted[1] + below)
        self.area.open_at(first)
        self.present()


def zoom_bar(area: PagesArea):
    bar = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=6, margin_bottom=6)
    for name, tip, factor in (("zoom-out-symbolic", _("Reducir"), 1 / pagelayout.STEP),
                              ("zoom-in-symbolic", _("Ampliar"), pagelayout.STEP)):
        button = Gtk.Button(icon_name=name, tooltip_text=tip)
        button.connect("clicked", lambda _b, f=factor: area.zoom_by(f))
        bar.append(button)
    fit = icon_button(("zoom-fit-best-symbolic",), _("Ajustar al ancho"))
    fit.connect("clicked", lambda _b: area.fit())
    bar.append(fit)
    return bar
