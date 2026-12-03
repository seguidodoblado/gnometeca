"""«Restablecer» una ficha: el botón y la confirmación, que dice lo que se va a perder."""
from collections.abc import Callable

from ..i18n import _
from .widgets import GLib, Gtk, pick_icon


def reset_button(on_click: Callable[[], None]) -> Gtk.Button:
    button = Gtk.Button(icon_name=pick_icon("edit-clear-all-symbolic", "edit-undo-symbolic"),
                        css_classes=["circular", "handbook-edit"], valign=Gtk.Align.CENTER,
                        tooltip_text=_("Restablecer"))
    button.connect("clicked", lambda _b: on_click())
    return button


def ask(widget: Gtk.Widget, detail: str, action: Callable[[], None], message: str = "", accept: str = "") -> None:
    """Pregunta antes de borrar: no se puede deshacer."""
    dialog = Gtk.AlertDialog(message=message or _("¿Restablecer esta ficha?"),
                             detail=detail + "\n" + _("No se puede deshacer. Tus imágenes se quedan."),
                             buttons=[_("Cancelar"), accept or _("Restablecer")], cancel_button=0, default_button=0)

    def answered(source, result):
        try:
            chosen = source.choose_finish(result)
        except GLib.Error:
            return
        if chosen == 1:
            action()
    root = widget.get_root()
    dialog.choose(root if isinstance(root, Gtk.Window) else None, None, answered)
