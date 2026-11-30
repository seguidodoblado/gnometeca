"""Tu Official Handbook: elegirlo en Ajustes y su pestaña en las fichas de personaje, con las páginas tal cual."""
import io
from pathlib import Path
from threading import Thread

from .. import handbook
from ..i18n import _, ngettext
from ..settings import HANDBOOK_INDEX
from .constants import GCD_SITE
from .widgets import Gdk, Gio, GLib, Gtk, Pango, icon_button, later, pick_icon

PANEL_SIDE = 440     # ancho de las páginas en el panel; en grande se ven en su ventana
LARGE_SIDE = 3200


def _texture(image, side: int):
    image = image.copy()
    image.thumbnail((side, side))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=90)
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(buffer.getvalue()))


class HandbookMixin:
    def _handbook(self) -> handbook.Handbook:
        if self._handbook_index is None:
            self._handbook_index = handbook.Handbook(HANDBOOK_INDEX)
        return self._handbook_index

    # ---- Ajustes ---------------------------------------------------------------------------
    def _settings_handbook(self, page):
        """Tus archivos del Official Handbook y su índice."""
        page = self._block(page, "Official Handbook of the Marvel Universe",
                           _("Tu ejemplar, como fuente de fichas de personajes."), details=_(
            "La aplicación no trae nada del libro: eliges tus archivos CBZ o CBR y en tu equipo se crea un índice "
            "leyendo el nombre que encabeza cada página (necesita tesseract). Tus archivos no se modifican ni se "
            "copian; si los mueves, vuelve a añadirlos."))
        self.handbook_books = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.handbook_add = icon_button(("list-add-symbolic", "document-open-symbolic"), _("Añadir un volumen…"),
                                        halign=Gtk.Align.START)
        self.handbook_add.connect("clicked", self._choose_handbook)
        self.handbook_progress = Gtk.ProgressBar(visible=False, show_text=True)
        self.handbook_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (self.handbook_books, self.handbook_add, self.handbook_progress, self.handbook_info):
            page.append(widget)
        self._refresh_handbook()

    def _refresh_handbook(self):
        while (child := self.handbook_books.get_first_child()) is not None:
            self.handbook_books.remove(child)
        for volume in self._handbook().volumes:
            row = Gtk.Box(spacing=8)
            name = Path(volume.path).name
            text = ngettext("{name}: {count} ficha", "{name}: {count} fichas", len(volume.entries)).format(
                name=name, count=len(volume.entries))
            if not volume.current:
                text += " — " + _("el archivo ha cambiado o ya no está: vuelve a añadirlo")
            row.append(Gtk.Label(label=text, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.MIDDLE,
                                 tooltip_text=f"{text}\n{volume.path}"))
            remove = Gtk.Button(icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), has_frame=False,
                                tooltip_text=_("Quitar de la aplicación (tu archivo no se borra)"))
            remove.connect("clicked", lambda _b, p=volume.path: self._remove_handbook(p))
            row.append(remove)
            self.handbook_books.append(row)

    def _remove_handbook(self, path: str):
        index = self._handbook()
        index.volumes = [volume for volume in index.volumes if volume.path != path]
        index.save()
        self._refresh_handbook()

    def _choose_handbook(self, _button):
        kinds = Gtk.FileFilter(name=_("Cómics (CBZ, CBR, CB7)"))
        for pattern in ("*.cbz", "*.cbr", "*.cb7"):
            kinds.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(kinds)

        def chosen(dialog, result):
            try:
                files = dialog.open_multiple_finish(result)
            except GLib.Error:
                return   # selección cancelada
            self._index_handbook([Path(files.get_item(i).get_path()) for i in range(files.get_n_items())])
        Gtk.FileDialog(title=_("Tu Official Handbook"), filters=filters).open_multiple(self, None, chosen)

    def _index_handbook(self, paths: list[Path]):
        if not handbook.ocr_available():
            self.handbook_info.set_text(_("Falta tesseract: instala el paquete tesseract-ocr."))
            return
        self.handbook_add.set_sensitive(False)
        self.handbook_progress.set_visible(True)
        self.handbook_info.set_text("")

        def run():
            problems = []
            for path in paths:
                def progress(done, total, name=path.name):
                    if done % 10 == 0 or done == total:
                        later(self._handbook_progressed, name, done, total)
                try:
                    later(self._handbook_read, handbook.read_volume(path, progress))
                except (handbook.HandbookError, OSError) as error:
                    problems.append(str(error))
            later(self._handbook_done, problems)
        Thread(target=run, daemon=True).start()

    def _handbook_progressed(self, name: str, done: int, total: int):
        self.handbook_progress.set_fraction(done / total)
        self.handbook_progress.set_text(_("Leyendo la página {done} de {total}").format(done=done, total=total))
        self.handbook_progress.set_tooltip_text(name)

    def _handbook_read(self, volume):
        self._handbook().add(volume)
        self._handbook().save()
        self._refresh_handbook()

    def _handbook_done(self, problems: list[str]):
        self.handbook_add.set_sensitive(True)
        self.handbook_progress.set_visible(False)
        self.handbook_info.set_text("\n".join(problems) if problems else _("Índice creado."))

    # ---- La pestaña del personaje -----------------------------------------------------------
    def _cat_show_handbook(self, names: list[str] | None = None):
        """Las fichas del personaje en tu libro. `names`: las que se acaban de elegir a mano."""
        character = self._cat_character[0]
        queries = handbook.query_names(character, *self._cat_titles) or [character]
        found = self._handbook().named(names) if names else self._handbook().find(queries)
        self._cat_leave_ficha()
        self._cat_open(_("Ficha de personaje"), "", "Handbook")
        self.preview_link.set_uri(GCD_SITE)   # sin enlace: el libro es tuyo, no está en ninguna web
        self._cat_set_source("Handbook")
        box = self._cat_character_box()
        if not found:
            self.cat_scroll.set_child(box)
            self._handbook_picker(box, character, queries)
            return
        pages = []
        for volume, entry in found:
            self._cat_character_name(box, entry.name.title())
            holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            holder.append(Gtk.Label(label=_("Cargando las páginas…"), xalign=0, css_classes=["dim-label"]))
            box.append(holder)
            pages.append((holder, volume, entry))
        other = Gtk.Button(label=_("No es este personaje: buscar otro"), halign=Gtk.Align.START)
        other.connect("clicked", lambda _b: self._handbook_other(character, queries))
        box.append(other)
        self.cat_scroll.set_child(box)
        load = self._cat_load

        def run():
            for holder, volume, entry in pages:
                wanted = [(entry.figure, True)] if entry.figure is not None else []
                images = []
                for page, upright in (*wanted, *((page, False) for page in entry.pages)):
                    image = handbook.page_image(volume.path, page, upright)
                    if image is not None:
                        images.append((_texture(image, PANEL_SIDE), page, upright))
                later(self._handbook_pages, load, holder, volume.path, entry.name, images)
        Thread(target=run, daemon=True).start()

    def _handbook_pages(self, load: int, holder, path: str, name: str, images: list):
        if load != self._cat_load:
            return   # el panel ya enseña otra cosa
        while (child := holder.get_first_child()) is not None:
            holder.remove(child)
        if not images:
            holder.append(Gtk.Label(label=_("No se pudieron leer sus páginas: ¿se ha movido el archivo?"), xalign=0,
                                    wrap=True))
        for texture, page, upright in images:
            # sin poder encoger: en la zona con desplazamiento se quedaría en alto 0
            picture = Gtk.Picture(paintable=texture, can_shrink=False, halign=Gtk.Align.CENTER)
            button = Gtk.Button(child=picture, has_frame=False, tooltip_text=_("Ver la página en grande"))
            button.connect("clicked", lambda _b, p=page, u=upright: self._handbook_large(path, p, u, name.title()))
            holder.append(button)

    def _handbook_other(self, character: str, queries: list[str]):
        box = self._cat_character_box()
        self.cat_scroll.set_child(box)
        self._handbook_picker(box, character, queries)

    def _handbook_picker(self, box, character: str, queries: list[str]):
        """Sin coincidencia segura (el libro está en inglés): se busca y se elige a mano, y queda recordado."""
        box.append(self._cat_text(_("Elige la ficha de «{name}» en tu Handbook (está en inglés). Tu elección se "
                                    "recordará.").format(name=character)))
        search = Gtk.SearchEntry(placeholder_text=_("Nombre en inglés"))
        results = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(search)
        box.append(results)

        def fill(text: str, fallback: list[str] = ()):
            while (child := results.get_first_child()) is not None:
                results.remove(child)
            names = self._handbook().suggest(text) or list(fallback)
            for name in names:
                button = Gtk.Button(label=name.title(), halign=Gtk.Align.START)
                button.connect("clicked", lambda _b, n=name: self._handbook_chosen(character, n))
                results.append(button)
            if not names and text.strip():
                results.append(self._cat_text(_("No hay ninguna ficha con ese nombre."), "dim-label"))
        search.connect("search-changed", lambda entry: fill(entry.get_text()))
        self.handbook_search = search
        fill(queries[0], [name for query in queries[1:] for name in self._handbook().suggest(query)])

    def _handbook_chosen(self, character: str, name: str):
        self._handbook().choose(handbook.query_names(character)[0] if handbook.query_names(character) else character,
                                name)
        self._cat_show_handbook([name])

    # ---- La página en grande -----------------------------------------------------------------
    def _handbook_large(self, path: str, page: int, upright: bool, title: str):
        width, height = self._viewer_size()
        window = Gtk.Window(title=title, transient_for=self, default_width=max(width, int(height * 1.2)),
                            default_height=int(height * 0.9))
        picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN, hexpand=True, vexpand=True)
        scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        scroll.set_child(picture)
        actual = Gtk.ToggleButton(label=_("Tamaño real"), halign=Gtk.Align.CENTER, margin_top=6, margin_bottom=6,
                                  tooltip_text=_("Muestra la página sin reducirla (con barras de desplazamiento)"))
        actual.connect("toggled", lambda b: picture.set_can_shrink(not b.get_active()))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(scroll)
        box.append(actual)
        window.set_child(box)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, value, _k, _m: value == Gdk.KEY_Escape and (window.close() or True))
        window.add_controller(keys)

        def run():
            image = handbook.page_image(path, page, upright)
            if image is not None:
                texture = _texture(image, LARGE_SIDE)
                later(picture.set_paintable, texture)
        Thread(target=run, daemon=True).start()
        window.present()
