"""Una caja que coloca ella misma a sus hijos. Sigue siendo una `Gtk.Box`, que los suelta sola al desaparecer; lo único
que cambia es quién mide y reparte: sus `arrange_measure` y `arrange_allocate`."""
from .widgets import Gtk


class _Delegate(Gtk.LayoutManager):
    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, widget, orientation, for_size):
        return widget.arrange_measure(orientation, for_size)

    def do_allocate(self, widget, width, height, _baseline):
        widget.arrange_allocate(width, height)


class Arranged(Gtk.Box):
    def __init__(self, *children):
        super().__init__()
        self.set_layout_manager(_Delegate())
        for child in children:
            self.append(child)
