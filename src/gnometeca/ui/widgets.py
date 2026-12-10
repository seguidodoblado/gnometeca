"""Piezas comunes de la interfaz GTK: carga de GTK, iconos y el cuadro de notas.

Este módulo importa GTK al cargarse; solo lo importa `window`, que a su vez lo carga `run_gui` (así los comandos sin
interfaz no necesitan PyGObject).
"""
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango  # noqa: F401

from .theming import icon_choice


def webkit_available() -> bool:
    """WebKitGTK 6.0 instalado (se comprueba sin cargarlo; solo se importa al abrir una ficha)."""
    return "6.0" in gi.Repository.get_default().enumerate_versions("WebKit")

theme_state = {"dark": False, "system": ""}   # modo elegido y tema GTK que tenía el sistema al arrancar

def pick_icon(*names: str) -> str:
    """El primer icono de la lista que exista en el tema del usuario ('' si ninguno): simbólico en el modo oscuro y
    de color en el claro (ver theming.icon_choice)."""
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    return icon_choice(names, theme_state["dark"], theme.has_icon)

def icon_button(icons: tuple[str, ...], text: str, **properties):
    """Botón con un icono del tema y su texto; `set_icon_button` cambia ambos en caliente."""
    image = Gtk.Image(icon_name=pick_icon(*icons))
    label = Gtk.Label(label=text)
    content = Gtk.Box(spacing=6)
    content.append(image)
    content.append(label)
    button = Gtk.Button(child=content, **properties)
    button.icon_widget, button.label_widget = image, label
    return button

def set_icon_button(button, icons: tuple[str, ...], text: str):
    button.icon_widget.set_from_icon_name(pick_icon(*icons))
    button.label_widget.set_text(text)

def later(function, *args):
    """Ejecuta `function` en el hilo de la interfaz una sola vez."""
    def call():
        function(*args)
        return GLib.SOURCE_REMOVE
    GLib.idle_add(call)

def source_chip(source: str, css_class: str):
    """La etiqueta de color de una fuente. Va en una caja vertical, que no tiene línea base: junto a un
    texto que salta de línea, la suya descuadraba un píxel el alto de la fila y GTK lo daba por crítico."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
    box.append(Gtk.Label(label=source, css_classes=["source-chip", css_class]))
    return box


class NotesBox(Gtk.ScrolledWindow):
    """Texto de varias líneas con la interfaz mínima de un Gtk.Entry (get_text, set_text y la señal «changed»)."""

    def __init__(self, text: str = "", tooltip: str = ""):
        super().__init__(hexpand=True, has_frame=True, min_content_height=88, max_content_height=200,
                         propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        if tooltip:
            self.set_tooltip_text(tooltip)
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=4, bottom_margin=4, left_margin=6,
                                 right_margin=6)
        self.buffer = self.view.get_buffer()
        self.buffer.set_text(text)
        self.set_child(self.view)

    def get_text(self) -> str:
        return self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), False)

    def set_text(self, text: str):
        self.buffer.set_text(text)

    def connect(self, signal, callback, *args):
        if signal == "changed":
            return self.buffer.connect("changed", lambda _buffer: callback(self, *args))
        return super().connect(signal, callback, *args)

    def grab_focus(self):
        return self.view.grab_focus()

def release_focus(container):
    """Antes de rehacer `container`: si el foco está dentro (el botón recién pulsado), se suelta. Si desaparece con él,
    GTK se lo pasa a lo primero que pueda tenerlo, arriba del todo, y la lista se desplaza hasta allí."""
    root = container.get_root()
    focus = root.get_focus() if root is not None else None
    if focus is not None and (focus is container or focus.is_ancestor(container)):
        root.set_focus(None)


def meta_cell(text: str, *styles: str, **properties):
    """Una celda de las fichas en tabla: las rayas y los fondos los pone la hoja de estilo."""
    return Gtk.Label(label=text, xalign=0, yalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                     width_chars=10, max_width_chars=36, css_classes=["meta-cell", *styles], **properties)


class MetaTable:
    """Una ficha en tabla de dos columnas (`grid`), que se rellena de arriba abajo."""

    def __init__(self, grid=None):
        self.grid = grid or Gtk.Grid(valign=Gtk.Align.START, css_classes=["meta-table"])
        self.rows = 0

    def _attach(self, *cells):
        for column, cell in enumerate(cells):
            if not self.rows:
                cell.add_css_class("meta-first")   # sin raya encima: ya está el borde
            self.grid.attach(cell, column, self.rows, 2 if len(cells) == 1 else 1, 1)
        self.rows += 1

    def head(self, cell):
        cell.add_css_class("meta-head")
        self._attach(cell)

    def full_row(self, key, value):
        """Una fila con las dos celdas ya hechas."""
        self._attach(key, value)

    def full(self, cell):
        self._attach(cell)

    def row(self, label: str, value, wrap_label: bool = False, classes: tuple = ()):
        """`wrap_label`: para etiquetas que no son nuestras (las de una web), que pueden ser largas. `classes`: para
        teñir también la celda del rótulo (p. ej. del mismo color que su valor)."""
        key = meta_cell(label, "meta-key", *classes)
        key.set_wrap(wrap_label)
        self._attach(key, value)

    def stacked(self, label: str, value):
        """Un texto largo: la etiqueta encabeza su fila y el valor va debajo, a todo el ancho."""
        self._attach(meta_cell(label, "meta-key"))
        self._attach(value)
