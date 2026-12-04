"""Fichas pequeñas que se colocan una tras otra, cada una a su ancho, y bajan de línea cuando no caben."""
from .arranged import Arranged
from .widgets import Gdk, Gtk

GAP = 6


class Chips(Arranged):
    def arrange_measure(self, orientation, for_size):
        chips = list(self._chips())
        widths = [chip.measure(Gtk.Orientation.HORIZONTAL, -1) for chip in chips]
        if orientation == Gtk.Orientation.HORIZONTAL:
            least = max((width[0] for width in widths), default=0)
            return least, max(least, sum(width[1] for width in widths) + GAP * max(len(chips) - 1, 0)), -1, -1
        height = max((bottom for *_rest, bottom in self._lines(for_size if for_size >= 0 else 10**6)), default=0)
        return height, height, -1, -1

    def arrange_allocate(self, width, height):
        for chip, x, y, wide, tall, _bottom in self._lines(width):
            area = Gdk.Rectangle()
            area.x, area.y, area.width, area.height = x, y, wide, tall
            chip.size_allocate(area, -1)

    def _chips(self):
        chip = self.get_first_child()
        while chip is not None:
            yield chip
            chip = chip.get_next_sibling()

    def _lines(self, width: int):
        """(ficha, x, y, ancho, alto, hasta dónde llega todo) de cada una."""
        x = y = line = 0
        for chip in self._chips():
            wide = min(chip.measure(Gtk.Orientation.HORIZONTAL, -1)[1], width)
            wide = max(wide, chip.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
            tall = chip.measure(Gtk.Orientation.VERTICAL, wide)[1]
            if x and x + wide > width:
                x, y, line = 0, y + line + GAP, 0
            line = max(line, tall)
            yield chip, x, y, wide, tall, y + line
            x += wide + GAP
