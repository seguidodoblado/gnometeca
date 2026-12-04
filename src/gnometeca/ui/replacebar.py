"""La fila «Sustituir en todo» de los editores de fichas."""
from .. import textsub
from ..i18n import _
from .widgets import Gtk, Pango


def replace_in(widgets, old: str, new: str) -> int:
    """Hace el cambio en esos campos (casillas o textos de varias líneas). Cuántas veces."""
    total = 0
    for widget in widgets:
        buffer = widget.get_buffer() if isinstance(widget, Gtk.TextView) else None
        text = buffer.get_text(*buffer.get_bounds(), False) if buffer is not None else widget.get_text()
        text, count = textsub.replace(text, old, new)
        if count:
            (buffer.set_text(text) if buffer is not None else widget.set_text(text))
            total += count
    return total


class ReplaceRow(Gtk.Box):
    """`apply(buscar, por)` hace el cambio y devuelve lo que se cuenta de él."""

    def __init__(self, old: str, new: str, apply, tooltip: str):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.old = Gtk.Entry(text=old, placeholder_text=_("Buscar"), hexpand=True, width_chars=10)
        self.new = Gtk.Entry(text=new, placeholder_text=_("Sustituir por"), hexpand=True, width_chars=10)
        self.button = Gtk.Button(label=_("Sustituir en todo"), tooltip_text=tooltip)
        self.result = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=40,
                                css_classes=["dim-label"], visible=False)

        def go(_widget):
            wanted, put = self.old.get_text().strip(), self.new.get_text().strip()
            if not wanted or not put:
                (self.new if wanted else self.old).grab_focus()
                return
            self.result.set_text(apply(wanted, put))
            self.result.set_visible(True)
        self.button.connect("clicked", go)
        line = Gtk.Box(spacing=8)
        for widget in (self.old, self.new, self.button):
            line.append(widget)
        self.append(line)
        self.append(self.result)
