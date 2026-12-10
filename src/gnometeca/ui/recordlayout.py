"""La disposición de una ficha de tus libros según el ancho del panel:

- estrecho: una columna: nombre, imagen, selectores, datos y páginas;
- medio: los selectores, pegados a la imagen; debajo, los datos y las páginas;
- ancho: a la izquierda, fijo al desplazar, lo que identifica la ficha (nombre, imagen, selectores y páginas); al
  lado, los datos en dos columnas.
"""
from .arranged import Arranged
from .widgets import Gdk, Gtk

MEDIUM, WIDE = 600, 1100   # desde qué ancho de la ficha
GAP, SPACING = 16, 10
ASIDE = 320                # lo menos que mide la columna fija
SIDE = 440                 # lo más que ocupan los selectores junto a la imagen


class RecordLayout(Arranged):
    """Sus huecos: `header` (nombre), `media` (imagen), `side` (selectores), `first` y `second` (los datos: en ancho,
    uno al lado del otro; si no, seguidos) y `pages`."""

    def __init__(self, header, media, side):
        first, second, pages = (Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8) for _ in range(3))
        super().__init__(header, media, side, first, second, pages)
        self.header, self.media, self.side = header, media, side
        self.first, self.second, self.pages = first, second, pages
        self._parts = (header, media, side, first, second, pages)
        self.mode, self.offset = "narrow", 0
        self.on_mode = None   # para que lo de fuera reaccione a un cambio de modo (ver `RecordView._set_wide_mode`)
        self._adjustment, self._scrolled = None, 0
        self.connect("map", self._follow)
        self.connect("unmap", self._unfollow)

    # ---- La columna fija, al desplazar ---------------------------------------------------
    def _follow(self, _widget):
        scroller = self.get_ancestor(Gtk.ScrolledWindow)
        if scroller is not None:
            self._adjustment = scroller.get_vadjustment()
            self._scrolled = self._adjustment.connect("value-changed", self._moved)

    def _unfollow(self, _widget):
        if self._adjustment is not None:
            self._adjustment.disconnect(self._scrolled)
            self._adjustment = None

    def _moved(self, adjustment):
        offset = 0
        viewport = self.get_ancestor(Gtk.Viewport)
        if self.mode == "wide" and viewport is not None and (content := viewport.get_child()) is not None:
            found, bounds = self.compute_bounds(content)
            if found:
                width = self.get_width()
                tall = self._stack_height(self._aside(), self._aside_width(width))
                # si no cabe entera, baja hasta que se ve su final y ahí se queda
                beyond = max(0, tall - adjustment.get_page_size())
                offset = round(max(0, min(adjustment.get_value() - bounds.get_y() - beyond, self.get_height() - tall)))
        if offset != self.offset:
            self.offset = offset
            self.queue_allocate()

    # ---- Medidas -------------------------------------------------------------------------
    def _aside(self):
        return (self.header, self.media, self.side, self.pages)

    @staticmethod
    def _shown(widget) -> bool:
        return widget.get_visible() and (not isinstance(widget, Gtk.Box) or widget.get_first_child() is not None)

    @staticmethod
    def _widths(widget) -> tuple[int, int]:
        return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[:2]

    def _height(self, widget, width: int) -> int:
        return widget.measure(Gtk.Orientation.VERTICAL, max(width, self._widths(widget)[0]))[1]

    def _stack_height(self, parts, width: int) -> int:
        tall = [self._height(part, width) for part in parts if self._shown(part)]
        return sum(tall) + SPACING * max(0, len(tall) - 1)

    def _aside_width(self, width: int) -> int:
        wanted = [self._widths(part)[1] for part in (self.media, self.pages) if self._shown(part)]
        return min(max([ASIDE, self._widths(self.side)[0], *wanted]), width // 2)

    def _mode(self, width: int) -> str:
        if width >= WIDE:
            return "wide"
        if (width >= MEDIUM and self._shown(self.media)
                and self._widths(self.media)[1] + GAP + self._widths(self.side)[0] <= width):
            return "medium"
        return "narrow"

    def _plan(self, width: int) -> tuple[str, list, int]:
        """(modo, [(hueco, x, y, ancho, alto)], alto total) para ese ancho."""
        mode, places = self._mode(width), []

        def stack(parts, x: int, y: int, wide: int) -> int:
            for part in parts:
                if self._shown(part):
                    tall = self._height(part, wide)
                    places.append((part, x, y, wide, tall))
                    y += tall + SPACING
            return y

        if mode == "wide":
            aside = self._aside_width(width)
            left = stack(self._aside(), 0, 0, aside)
            x, rest = aside + GAP, width - aside - GAP
            if self._shown(self.second) and self._shown(self.first):
                half = (rest - GAP) // 2
                right = max(stack((self.first,), x, 0, half), stack((self.second,), x + half + GAP, 0, rest - half - GAP))
            else:
                right = stack((self.first, self.second), x, 0, rest)
            return mode, places, max(0, max(left, right) - SPACING)
        y = stack((self.header,), 0, 0, width)
        if mode == "medium":
            image = self._widths(self.media)[1]
            beside = min(width - image - GAP, SIDE)
            tall = max(self._height(self.media, image), self._height(self.side, beside))
            places.append((self.media, 0, y, image, tall))
            if self._shown(self.side):
                places.append((self.side, image + GAP, y, beside, tall))
            y += tall + SPACING
        else:
            y = stack((self.media, self.side), 0, y, width)
        y = stack((self.first, self.second, self.pages), 0, y, width)
        return mode, places, max(0, y - SPACING)

    def arrange_measure(self, orientation, for_size):
        shown = [part for part in self._parts if self._shown(part)]
        least = max((self._widths(part)[0] for part in shown), default=0)
        natural = max([least, *(self._widths(part)[1] for part in shown)])
        if orientation == Gtk.Orientation.HORIZONTAL:
            return least, natural, -1, -1
        height = self._plan(max(for_size, least) if for_size >= 0 else natural)[2]
        return height, height, -1, -1

    def arrange_allocate(self, width, height):
        self.mode, places, _total = self._plan(width)
        if self.on_mode is not None:
            self.on_mode(self.mode)
        offset = self.offset if self.mode == "wide" else 0
        for part, x, y, wide, tall in places:
            area = Gdk.Rectangle()
            area.x, area.y, area.width, area.height = x, y, max(wide, self._widths(part)[0]), tall
            if offset and part in self._aside():
                area.y += offset
            part.set_child_visible(True)
            part.size_allocate(area, -1)
        placed = {part for part, *_rest in places}
        for part in self._parts:   # lo que no tiene sitio (vacío) no se dibuja
            if part not in placed:
                part.set_child_visible(False)
