"""La fila «Versión» de las fichas de tus libros: una casilla por cada libro en que sale el personaje, siempre a la
vista, y un lápiz para cambiar el rótulo de la que miras."""
from pathlib import Path

from .. import handbook, versions
from ..i18n import _
from .constants import LABEL_ICONS
from .widgets import Gtk, later, pick_icon


class VersionMixin:
    def _versions(self, source: str, found: list) -> tuple[list, int]:
        """Las fichas por orden de antigüedad y cuál toca ver: la que elegiste antes para este personaje o la primera."""
        found = sorted(found, key=lambda item: versions.order(item[0].path))
        wanted = self._version_choice.get((source, self._cat_character[0]))
        return found, next((at for at, (volume, entry) in enumerate(found)
                            if (volume.path, tuple(entry.pages)) == wanted), 0)

    def _version_row(self, box, source: str, found: list, selected: int, redraw):
        """`redraw()`: vuelve a pintar la ficha, ya con la elegida."""
        names = [(volume.path, handbook.display_name(entry.name)) for volume, entry in found]
        box.append(Gtk.Label(label=_("Versión"), xalign=0, css_classes=["dim-label"]))
        row = Gtk.Box(spacing=4)
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=4, row_spacing=4, hexpand=True,
                           min_children_per_line=1, max_children_per_line=6, css_classes=["versions"])
        first = None
        self.version_buttons = []
        for at, (text, (volume, entry)) in enumerate(zip(versions.labels(names, self.settings.version_labels), found,
                                                         strict=True)):
            label = Gtk.Label(label=text, wrap=True, max_width_chars=22, justify=Gtk.Justification.CENTER)
            button = Gtk.ToggleButton(child=label, active=at == selected, css_classes=["version-chip"], halign=Gtk.Align.START,
                                      tooltip_text=Path(volume.path).stem)
            button.label_widget = label
            if first is None:
                first = button
            else:
                button.set_group(first)

            def pick(widget, key=(volume.path, tuple(entry.pages))):
                if widget.get_active():
                    self._version_choice[(source, self._cat_character[0])] = key
                    later(redraw)   # fuera del aviso: al redibujar se quita el propio botón
            button.connect("toggled", pick)
            flow.append(button)
            self.version_buttons.append(button)
        row.append(flow)
        row.append(self._version_rename(found[selected][0].path, redraw))
        box.append(row)

    def _version_rename(self, path: str, redraw):
        name = Path(path).name
        entry = Gtk.Entry(text=self.settings.version_labels.get(name, ""), placeholder_text=versions.label(path),
                          width_chars=22)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_bottom=6,
                          margin_start=6, margin_end=6)
        content.append(Gtk.Label(label=_("Rótulo de este libro (vacío: el automático)"), wrap=True,
                                 max_width_chars=28, xalign=0))
        content.append(entry)
        popover = Gtk.Popover(child=content)

        def save(_entry):
            text = entry.get_text().strip()
            if text:
                self.settings.version_labels[name] = text
            else:
                self.settings.version_labels.pop(name, None)
            self.settings.save()
            popover.popdown()
            later(redraw)
        entry.connect("activate", save)
        keep = Gtk.Button(label=_("Guardar"), css_classes=["suggested-action"])
        keep.connect("clicked", save)
        content.append(keep)
        button = Gtk.MenuButton(popover=popover, icon_name=pick_icon(*LABEL_ICONS), valign=Gtk.Align.START,
                                css_classes=["flat"], tooltip_text=_("Cambiar el rótulo de esta versión"))
        self.version_entry = entry
        return button
