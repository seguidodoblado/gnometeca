"""Lo que encabeza una ficha del juego de rol: tu imagen del personaje (y de cada una de sus formas) y, al lado, la
miniatura de sus páginas, que abre todas en la ventana grande."""
import io
from pathlib import Path
from threading import Thread

from .. import rpg, rpgfixes, rpgimages, thumbs
from ..i18n import _, ngettext
from ..settings import RPG_INDEX, RPG_THUMBS
from .widgets import Gdk, Gio, GLib, Gtk, later, pick_icon, release_focus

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
        # iconos pequeños bajo la imagen, con su explicación al pasar el ratón: ocupan poco y no ensanchan el panel
        self.actions = Gtk.Box(spacing=2, halign=Gtk.Align.CENTER)

        def icon(names, tip, action):
            button = Gtk.Button(icon_name=pick_icon(*names), css_classes=["flat"], tooltip_text=tip)
            button.connect("clicked", lambda _b: action())
            self.actions.append(button)
            return button
        self.change = icon(("insert-image-symbolic", "document-open-symbolic"), _("Cambiar la imagen"), self._choose)
        self.extract = icon(("image-crop-symbolic", "edit-cut-symbolic", "camera-photo-symbolic"),
                            _("Extraer una imagen de las páginas del PDF: arrastras un rectángulo sobre la figura"),
                            self._extract)
        self.recut = icon(("applications-graphics-symbolic", "edit-select-all-symbolic"),
                          _("Recortar o retocar esta imagen (se guarda como una nueva)"), self._recut)
        self.remove = icon(("user-trash-symbolic", "edit-delete-symbolic"),
                           _("Quita la imagen de la ficha; tu archivo no se borra"), lambda: self._set(""))
        mine.append(self.actions)
        self.problem = Gtk.Label(wrap=True, max_width_chars=26, css_classes=["warning"], visible=False)
        mine.append(self.problem)
        accept_drop(mine, self.edit_file)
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
        self.own = rpgimages.slot(member, form) in images   # si no, la que se ve es la principal del personaje
        if texture is not None:
            from .handbook import Sheet
            self.image_button.set_child(Sheet(texture, IMAGE_ROOM, fill=True))
            self.image_button.set_tooltip_text(_("Ver la imagen en grande"))
        else:
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER,
                              width_request=IMAGE_ROOM[0], height_request=THUMB_ROOM[1])
            content.append(Gtk.Label(label=_("+ Añadir imagen"), css_classes=["heading"], vexpand=True,
                                     wrap=True, max_width_chars=14, justify=Gtk.Justification.CENTER,
                                     valign=Gtk.Align.END))
            content.append(Gtk.Label(label=_("o arrastra un archivo aquí"), wrap=True, max_width_chars=18,
                                     justify=Gtk.Justification.CENTER, css_classes=["dim-label"], vexpand=True,
                                     valign=Gtk.Align.START))
            self.image_button.set_child(content)
            self.image_button.set_tooltip_text(_("Elige una imagen tuya para este personaje"))
        self.image_button.set_cursor_from_name("zoom-in" if texture is not None else "pointer")
        # en una forma que enseña la principal, cambiar le pone la suya y no hay nada propio que quitar
        self.change.set_visible(texture is not None)
        self.change.set_tooltip_text(_("Cambiar la imagen") if self.own or not form
                                     else _("Poner otra imagen a esta forma"))
        self.remove.set_visible(self.own)
        self.recut.set_visible(texture is not None)
        self.actions.set_visible(any(button.get_visible() for button in (self.change, self.extract, self.recut,
                                                                        self.remove)))

    def _extract(self):
        """Una imagen del propio PDF: se abre la herramienta y lo que saques pasa a ser la imagen de lo que se ve."""
        from .extractor import ImageExtractor
        self.window.extractor = ImageExtractor(self.window, self.path, self.pages, self.title,
                                               lambda name: self._set(name), self.index)
        self.window.extractor.present()

    def _recut(self):
        """La imagen que se ve, en la herramienta de extraer: lo que salga la sustituye."""
        if self.shown is None:
            return
        from .extractor import ImageExtractor
        self.window.extractor = ImageExtractor(self.window, self.path, self.pages, self.title,
                                               lambda name: self._set(name), self.index, picture=self.shown)
        self.window.extractor.present()

    def _pressed(self, _button):
        if self.shown is None:
            self._choose()
        else:
            self._open_image()

    def _open_image(self):
        found = self.shown

        def load():
            from .handbook import LARGE_SIDE
            data = image_bytes_from(found, (LARGE_SIDE, LARGE_SIDE))
            return [data] if data is not None else []
        from .pageviewer import PageViewer
        self.window.page_viewer = PageViewer(self.window, self.title, self.window._screen_room(), load)

    def _choose(self):
        def chosen(dialog, result):
            try:
                found = dialog.open_finish(result)
            except GLib.Error:
                return
            if found.get_path() is not None:
                self.edit_file(Path(found.get_path()))
        Gtk.FileDialog(title=_("Imagen del personaje"), filters=image_filters()).open(self.window, None, chosen)

    def use_file(self, source: Path):
        """Copia la imagen a tu carpeta de datos (en un hilo: puede ser grande) y la pone en lo que se está viendo."""
        member, form = self.member, self.form

        def run():
            try:
                later(self._set, rpgimages.add(self.index, source), member, form)
            except (rpgimages.ImageError, OSError) as error:
                later(self._failed, str(error))
        Thread(target=run, daemon=True).start()

    def edit_file(self, source: Path):
        """Como `use_file`, pero abriendo antes el recorte (como extraer del PDF): para cuando la eliges o la
        arrastras tú, no para cuando la pone otro código (el taller, al copiar de otra forma…)."""
        member, form = self.member, self.form
        from .extractor import ImageExtractor
        self.window.extractor = ImageExtractor(self.window, self.path, self.pages, self.title,
                                               lambda name: self._set(name, member, form), self.index, picture=source)
        self.window.extractor.present()

    def _failed(self, message: str):
        self.problem.set_text(message)
        self.problem.set_visible(True)

    def _set(self, name: str, member: int | None = None, form: int | None = None):
        member, form = self.member if member is None else member, self.form if form is None else form
        release_focus(self)
        try:
            rpgfixes.Fixes(self.index).set_image(self.path, self.pages, self.entry_name, member, form, name)
        except (rpgfixes.FixesError, OSError) as error:
            self._failed(str(error))
            return
        self.problem.set_visible(False)
        self.show_slot(self.member, self.form)
