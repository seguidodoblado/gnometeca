"""Una línea de dos grupos que, si no caben a lo ancho, pone el segundo debajo: al estrechar con los divisores no se
pierde ningún botón."""
from .arranged import Arranged
from .widgets import Gdk, Gtk

GAP = 8


class WrapLine(Arranged):
    def __init__(self, first, second, halves_from: int = 0):
        """`halves_from`: desde ese ancho van a la par, a partes iguales; sin él, en cuanto caben."""
        super().__init__(first, second)
        self.halves_from = halves_from
        self.first, self.second = first, second

    def _widths(self, child) -> tuple[int, int]:
        return child.measure(Gtk.Orientation.HORIZONTAL, -1)[:2]

    def _stacked(self, width: int) -> bool:
        return width < max(self.halves_from, self._widths(self.first)[0] + GAP + self._widths(self.second)[0])

    def arrange_measure(self, orientation, for_size):
        first, second = self._widths(self.first), self._widths(self.second)
        if orientation == Gtk.Orientation.HORIZONTAL:   # lo menos: el grupo más ancho, ya uno sobre otro
            return max(first[0], second[0]), first[1] + GAP + second[1], -1, -1
        if 0 <= for_size and self._stacked(for_size):
            height = sum(self._tall(child, for_size) for child in (self.first, self.second)) + GAP
        else:
            wide = self._shares(for_size) if for_size >= 0 else (-1, -1)
            height = max(map(self._tall, (self.first, self.second), wide))
        return height, height, -1, -1

    def _tall(self, child, width: int) -> int:
        return child.measure(Gtk.Orientation.VERTICAL, max(width, self._widths(child)[0]) if width >= 0 else -1)[1]

    def _shares(self, width: int) -> tuple[int, int]:
        """Lo que le toca a cada uno cuando van a la par."""
        if self.halves_from:
            return (width - GAP) // 2, width - GAP - (width - GAP) // 2
        side = min(self._widths(self.second)[1], width - GAP - self._widths(self.first)[0])
        return width - GAP - side, side   # el segundo, a lo suyo y a la derecha; el sitio que sobra, para el primero

    def arrange_allocate(self, width, height):
        if self._stacked(width):
            tall = [self._tall(child, width) for child in (self.first, self.second)]
            self._place(self.first, 0, 0, width, tall[0])
            self._place(self.second, 0, tall[0] + GAP, width, tall[1])
        else:
            first, second = self._shares(width)
            self._place(self.first, 0, 0, first, height)
            self._place(self.second, width - second, 0, second, height)

    @staticmethod
    def _place(child, x: int, y: int, width: int, height: int):
        area = Gdk.Rectangle()
        area.x, area.y, area.width, area.height = x, y, width, height
        child.size_allocate(area, -1)
