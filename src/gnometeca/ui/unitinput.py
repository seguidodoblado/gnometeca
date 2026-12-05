"""La casilla del alcance y la de la munición: cantidad, unidad y, en la munición, «por cargador»."""
from .. import units
from ..i18n import _
from ..rpgrecord import RANKS
from .widgets import Gtk


class UnitInput(Gtk.Box):
    """Se usa como una casilla de texto: `get_text` da lo que se guarda y `set_text` lo reconoce (ver `units`)."""

    def __init__(self, kinds: tuple, value: str, hint: str, rank_label):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.kinds, self.keys = kinds, ["", *kinds, "other"]
        self.entry = Gtk.Entry(hexpand=True, width_chars=8, placeholder_text=hint)
        labels = units.names()
        self.unit = Gtk.DropDown.new_from_strings(
            [_("Unidad…"), *(labels[kind] for kind in kinds), _("Otro (texto libre)")])
        self.ranks = list(RANKS)
        self.rank = Gtk.DropDown.new_from_strings([rank_label(code) for code in self.ranks])
        self.clip = Gtk.CheckButton(label=_("por cargador"))
        line = Gtk.Box(spacing=4)
        for widget in (self.entry, self.rank, self.unit):
            line.append(widget)
        self.rank.set_hexpand(True)
        self.append(line)
        self.append(self.clip)   # debajo: al lado no cabe sin ensanchar el panel
        self.unit.connect("notify::selected", lambda *_a: self._arrange())
        self.set_text(value)

    @property
    def kind(self) -> str:
        return self.keys[self.unit.get_selected()]

    def _arrange(self):
        kind = self.kind
        self.entry.set_visible(kind != "rank" and kind not in units.BARE)
        self.rank.set_visible(kind == "rank")
        self.clip.set_visible(self.kinds == units.AMMO and kind not in ("other", "unlimited"))

    def set_text(self, value: str):
        measure = units.parse(value, self.kinds) if value else None
        kind = measure.kind if measure else "other" if value else ""
        self.unit.set_selected(self.keys.index(kind))
        self.entry.set_text(units.written(measure.amount) if measure and measure.amount and kind != "rank"
                            else "" if measure else value)
        if kind == "rank":
            self.rank.set_selected(self.ranks.index(measure.amount))
        self.clip.set_active(bool(measure and measure.clip))
        self._arrange()

    def get_text(self) -> str:
        kind, typed = self.kind, self.entry.get_text().strip()
        if kind == "rank":
            return units.encode(units.Measure(kind, self.ranks[self.rank.get_selected()]))
        if kind in units.BARE:
            return units.encode(units.Measure(kind))
        if kind == "other" or not typed:
            return typed
        if not kind:   # sin elegir unidad: lo que diga, o áreas y disparos si es una cifra
            measure = units.parse(typed, self.kinds)
            return units.encode(measure) if measure else typed
        if (number := units.amount(typed)) is None:
            return typed
        return units.encode(units.Measure(kind, number, self.clip.get_visible() and self.clip.get_active()))

    def grab_focus(self):
        return self.entry.grab_focus()
