"""Lo que encabeza una ficha del juego de rol: tu imagen del personaje (y de cada una de sus formas) y, al lado, la
miniatura de sus páginas, que abre todas en la ventana grande."""
import io
from pathlib import Path

from .. import rpg, rpgfixes, rpgimages, thumbs
from ..i18n import _, ngettext
from ..settings import RPG_INDEX, RPG_THUMBS
from .widgets import Gdk, Gio, GLib, Gtk, later

IMAGE_ROOM = (220, 400)     # lo que ocupa tu imagen en el panel: el mismo hueco para todas
DETAIL = 3                  # con cuántos puntos por cada uno se prepara, para que se vea nítida
THUMB_ROOM = (104, 146)     # y la miniatura de la primera página


def image_bytes_from(path: Path, room: tuple[int, int]) -> bytes | None:
    """Lo mismo que `texture_from`, pero solo los bytes codificados, sin construir la textura: para cuando se
    hace desde un hilo (la textura, al volver al principal: no es seguro hacerlo fuera de él, issue #45)."""
    try:
        from PIL import Image
        with Image.open(path) as opened:
            transparent = opened.mode in ("RGBA", "LA", "PA") or "transparency" in opened.info
            image = opened.convert("RGBA" if transparent else "RGB")
    except (OSError, ValueError):
        return None
    image.thumbnail(room)
    buffer = io.BytesIO()
    if transparent:
        image.save(buffer, "PNG")
    else:
        image.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def texture_from(path: Path, room: tuple[int, int]):
    """La imagen reducida para que quepa en `room`; None si no se puede leer.

    Si tiene fondo transparente se conserva (PNG): se ve el del tema, claro u oscuro. Solo vale llamarlo desde
    el hilo principal; si no, usa `image_bytes_from` y construye la textura al volver a él."""
    data = image_bytes_from(path, room)
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)) if data is not None else None


def image_filters():
    images = Gtk.FileFilter(name=_("Imágenes"))
    images.add_pixbuf_formats()
    images.add_mime_type("image/webp")   # sin el cargador de GTK no estaría en la lista; se lee con Pillow
    filters = Gio.ListStore.new(Gtk.FileFilter)
    filters.append(images)
    return filters


def accept_drop(widget, take):
    """Soltar un archivo de imagen sobre `widget` llama a `take(ruta)`."""
    target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)

    def drop(_target, value, _x, _y):
        files = value.get_files()
        if not files or files[0].get_path() is None:
            return False
        take(Path(files[0].get_path()))
        return True
    target.connect("drop", drop)
    widget.add_controller(target)


class MediaRow(Gtk.Box):
    """`index`: tu rpg.json, donde queda anotada la imagen. `show_slot` la cambia al elegir personaje o forma."""

    def __init__(self, window, path: str, pages: list[int], name: str, title: str, index: Path = RPG_INDEX):
        super().__init__(spacing=10, halign=Gtk.Align.CENTER)
        self.window, self.path, self.pages, self.entry_name, self.title = window, path, list(pages), name, title
        self.index, self.member, self.form = index, 0, 0

        mine = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.START)
        self.image_button = Gtk.Button(css_classes=["media-card"], halign=Gtk.Align.CENTER)
        self.image_button.connect("clicked", self._pressed)
        mine.append(self.image_button)
        self.append(mine)

        book = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.thumb = Gtk.Box(halign=Gtk.Align.CENTER, width_request=THUMB_ROOM[0], height_request=THUMB_ROOM[1])
        book.append(self.thumb)
        caption = ngettext("PDF · {count} pág.", "PDF · {count} págs.", len(self.pages)).format(count=len(self.pages))
        # con la letra grande, en una sola línea sería más ancho que la miniatura y ensancharía el panel
        book.append(Gtk.Label(label=caption, wrap=True, max_width_chars=12, justify=Gtk.Justification.CENTER))
        self.pdf_button = Gtk.Button(child=book, valign=Gtk.Align.START, css_classes=["media-card"],
                                     tooltip_text=_("Ver todas las páginas de esta ficha en grande"))
        self.pdf_button.set_cursor_from_name("zoom-in")
        self.pdf_button.connect("clicked", lambda _b: self._open_pages())
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.START)
        side.append(self.pdf_button)
        self.append(side)
        self.show_slot(0, 0)

    def load_thumbnail(self):
        """Desde un hilo: dibujar la primera página tarda un momento. Solo decodifica; la textura de GTK se
        construye en `_thumbnail`, ya en el hilo principal (no es seguro hacerlo fuera de él, issue #45)."""
        image = thumbs.get(RPG_THUMBS, self.path, self.pages[0], THUMB_ROOM, rpg.page_image)
        data = None
        if image is not None:
            from .handbook import _texture_bytes
            data = _texture_bytes(image, max(THUMB_ROOM))
        later(self._thumbnail, data)

    def _thumbnail(self, data):
        if data is None:
            self.thumb.append(Gtk.Label(label=_("No se puede leer"), wrap=True, max_width_chars=12))
        else:
            from .handbook import _texture_from_bytes
            self.thumb.append(Gtk.Picture(paintable=_texture_from_bytes(data), can_shrink=False))

    def _open_pages(self):
        self.window._handbook_large(self.path, [(page, False) for page in self.pages], 0, self.title, rpg.large_page)

    # ---- Tu imagen -----------------------------------------------------------------------
    def _images(self) -> dict[str, str]:
        try:
            return rpgfixes.Fixes(self.index).images(self.path, self.pages)
        except rpgfixes.FixesError:
            return {}

    def show_slot(self, member: int, form: int):
        self.member, self.form = member, form
        images = self._images()
        name = rpgimages.choose(images, member, form)
        found = rpgimages.path(self.index, name) if name else None
        texture = (texture_from(found, (IMAGE_ROOM[0] * DETAIL, IMAGE_ROOM[1] * DETAIL))
                   if found is not None else None)
        self.shown = found if texture is not None else None
        if texture is not None:
            from .handbook import Sheet
            self.image_button.set_child(Sheet(texture, IMAGE_ROOM, fill=True))
            self.image_button.set_tooltip_text(_("Ver la imagen en grande"))
            self.image_button.set_cursor_from_name("zoom-in")
        else:
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER,
                              width_request=IMAGE_ROOM[0], height_request=THUMB_ROOM[1])
            content.append(Gtk.Label(label=_("Sin imagen"), css_classes=["heading"], wrap=True, max_width_chars=14,
                                     justify=Gtk.Justification.CENTER))
            content.append(Gtk.Label(label=_("añádela en el Taller"), wrap=True, max_width_chars=18,
                                     justify=Gtk.Justification.CENTER, css_classes=["dim-label"]))
            self.image_button.set_child(content)
            self.image_button.set_tooltip_text(None)
            self.image_button.set_cursor_from_name("default")
        self.image_button.set_sensitive(texture is not None)

    def _pressed(self, _button):
        if self.shown is not None:
            self._open_image()

    def _open_image(self):
        found = self.shown

        def load():
            from .handbook import LARGE_SIDE
            data = image_bytes_from(found, (LARGE_SIDE, LARGE_SIDE))
            return [data] if data is not None else []
        from .pageviewer import PageViewer
        self.window.page_viewer = PageViewer(self.window, self.title, self.window._screen_room(), load)
