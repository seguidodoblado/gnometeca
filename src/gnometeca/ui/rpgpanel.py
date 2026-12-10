"""Tus Gamer's Handbook del juego de rol de TSR: añadirlos en Ajustes y su pestaña en las fichas de personaje, con las
páginas tal cual."""
from pathlib import Path
from threading import Thread

from .. import handbook, rpg, rpgfixes, rpgrecord
from ..i18n import _, ngettext
from ..settings import RECORDS_DB, RPG_INDEX
from .constants import GCD_SITE, RPG_ICONS, WORKSHOP_ICONS
from .recordlayout import RecordLayout
from .rpgmedia import MediaRow
from .rpgrecordview import ElementStore, RecordView
from .widgets import Gio, GLib, Gtk, Pango, icon_button, later, pick_icon

SOURCE = "Juego de rol"   # el nombre interno de la pestaña; en pantalla se traduce
BOOKS = "Gamer's Handbook of the Marvel Universe"


class RpgMixin:
    def _rpg(self) -> handbook.Handbook:
        if self._rpg_index is None:
            self._rpg_index = rpg.Books(RPG_INDEX)
        return self._rpg_index

    # ---- Ajustes ---------------------------------------------------------------------------
    def _settings_rpg(self, page):
        """Tus PDF del juego de rol y su índice."""
        page = self._block(page, _("Juego de rol de Marvel"),
                           _("Tus Gamer's Handbook, como fuente de fichas de personajes."), icons=RPG_ICONS, details=_(
            "La aplicación no trae nada de los libros: eliges tus PDF de Gamer's Handbook of the Marvel Universe y en "
            "tu equipo se crea un índice a partir de la hoja «Contents» de cada uno (necesita tesseract y "
            "poppler-utils; unos segundos por libro). Tus archivos no se modifican ni se copian; si los mueves, vuelve "
            "a añadirlos."))
        self.rpg_books = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.rpg_add = icon_button(("list-add-symbolic", "document-open-symbolic"), _("Añadir libros…"),
                                   halign=Gtk.Align.START)
        self.rpg_add.connect("clicked", self._choose_rpg)
        self.rpg_progress = Gtk.ProgressBar(visible=False, show_text=True)
        self.rpg_info = Gtk.Label(xalign=0, wrap=True)
        self.rpg_workshop = icon_button(WORKSHOP_ICONS, _("Taller de fichas…"), halign=Gtk.Align.START,
                                        tooltip_text=_("Repasa y corrige a mano las fichas, con sus páginas al lado"))
        self.rpg_workshop.connect("clicked", lambda _b: self._open_workshop())
        for widget in (self.rpg_books, self.rpg_add, self.rpg_workshop, self.rpg_progress, self.rpg_info):
            page.append(widget)
        self._refresh_rpg()

    def _refresh_rpg(self):
        self._refresh_character_search()
        self.rpg_workshop.set_sensitive(bool(self._rpg().volumes))
        while (child := self.rpg_books.get_first_child()) is not None:
            self.rpg_books.remove(child)
        for volume in self._rpg().volumes:   # en el orden en que se enseñan: los manuales y después las actualizaciones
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
            remove.connect("clicked", lambda _b, p=volume.path: self._remove_rpg(p))
            row.append(remove)
            self.rpg_books.append(row)

    def _remove_rpg(self, path: str):
        index = self._rpg()
        index.volumes = [volume for volume in index.volumes if volume.path != path]
        index.save()
        self._refresh_rpg()

    def _choose_rpg(self, _button):
        kinds = Gtk.FileFilter(name=_("Libros en PDF"))
        kinds.add_pattern("*.pdf")
        kinds.add_pattern("*.PDF")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(kinds)

        def chosen(dialog, result):
            try:
                files = dialog.open_multiple_finish(result)
            except GLib.Error:
                return   # selección cancelada
            self._index_rpg([Path(files.get_item(i).get_path()) for i in range(files.get_n_items())])
        Gtk.FileDialog(title=_("Tus Gamer's Handbook"), filters=filters).open_multiple(self, None, chosen)

    def _index_rpg(self, paths: list[Path]):
        if missing := rpg.available():
            self.rpg_info.set_text(_("Faltan programas: {tools}. Instala los paquetes tesseract-ocr y poppler-utils.")
                                   .format(tools=", ".join(missing)))
            return
        self.rpg_add.set_sensitive(False)
        self.rpg_progress.set_visible(True)
        self.rpg_info.set_text("")

        def run():
            problems = []
            for number, path in enumerate(paths, 1):
                def progress(done, total, number=number, name=path.name):
                    if done:
                        later(self._rpg_progressed, name, number, len(paths), done, total)
                try:
                    later(self._rpg_read, rpg.read_volume(path, progress))
                except (handbook.HandbookError, OSError) as error:
                    problems.append(str(error))
            later(self._rpg_done, problems)
        Thread(target=run, daemon=True).start()

    def _rpg_progressed(self, name: str, number: int, books: int, done: int, total: int):
        self.rpg_progress.set_fraction(done / total)
        self.rpg_progress.set_text(_("Libro {number} de {books}: paso {done} de {total}").format(
            number=number, books=books, done=done, total=total))
        self.rpg_progress.set_tooltip_text(name)

    def _rpg_read(self, volume):
        self._rpg().add(volume)   # cada libro se guarda al acabarlo: si cierras, no se pierden los ya leídos
        self._rpg().save()
        self._refresh_rpg()

    def _rpg_done(self, problems: list[str]):
        self.rpg_add.set_sensitive(True)
        self.rpg_progress.set_visible(False)
        self.rpg_info.set_text("\n".join(problems) if problems else _("Índice creado."))

    # ---- La pestaña del personaje -----------------------------------------------------------
    def _cat_show_rpg(self, names: list[str] | None = None):
        """Las fichas del personaje en tus libros del juego de rol. `names`: las que se acaban de elegir a mano."""
        character = self._cat_character[0]
        queries = handbook.query_names(character, *self._cat_titles) or [character]
        found = self._rpg().named(names) if names else self._rpg().find(queries)
        self._cat_leave_ficha()
        self._cat_open(_("Ficha de personaje"), "", SOURCE)
        self.preview_link.set_uri(GCD_SITE)   # sin enlace: los libros son tuyos, no están en ninguna web
        self._cat_set_source(SOURCE)
        box = self._cat_character_box()
        if not found:
            self._cat_set_content(box)
            if not names and self._rpg().without(queries):
                self._without_record(box, character, self._rpg(), queries, self._cat_show_rpg)
            else:
                self._rpg_picker(box, character, queries)
            return
        # una versión cada vez: las demás, en la fila «Versión»
        found, selected = self._versions(SOURCE, found)
        records = []
        for volume, entry in [found[selected]]:
            header = self._cat_character_name(box, handbook.display_name(entry.name))
            side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, width_request=220)
            self._version_row(side, SOURCE, found, selected, lambda: self._cat_show_rpg(names))
            controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)   # personaje, forma y botones
            side.append(controls)
            # tu imagen y, al lado, la miniatura de sus páginas: la ficha no se alarga con ellas
            media = MediaRow(self, volume.path, entry.pages, entry.name, handbook.display_name(entry.name),
                             on_edit=lambda v=volume, e=entry: self._open_workshop(v.path, list(e.pages)))
            box.remove(header)   # pasa a la disposición de la ficha, que la coloca según el ancho
            layout = RecordLayout(header, media, side)
            box.append(layout)
            record = layout.first
            record.controls, record.second = controls, layout.second
            record.name_header, record.english_name = header, handbook.display_name(entry.name)   # nombre en español
            record.append(Gtk.Label(label=_("Abriendo la ficha…"), xalign=0, css_classes=["dim-label"]))
            records.append((record, volume, entry, media))
        box.append(self._other_character(lambda: self._rpg_other(character, queries)))
        self._cat_set_content(box)
        self.rpg_media = [media for *_rest, media in records]
        # con el alto mínimo, el de serie, los párrafos largos salen cortados
        self.cat_scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        load = self._cat_load

        def run():
            unread = []   # las que habrá que leer del PDF
            for target, volume, entry, media in records:   # primero, el texto que ya está en tu equipo: es inmediato
                if load != self._cat_load:
                    return
                ident = f"{Path(volume.path).name}:{entry.pages[0]}"
                try:
                    known = rpgfixes.Fixes(RPG_INDEX).record(volume.path, entry.pages)
                except rpgfixes.FixesError:
                    known = None   # un archivo estropeado no impide ver lo leído
                if known is not None:
                    ident += ":fixed"   # las correcciones de «Editar» eran de lo leído: no se aplican a esta
                else:
                    known = rpgrecord.peek(RECORDS_DB, volume.path, entry.pages)
                if known is not None:
                    later(self._rpg_record, load, target, known, ident, media)
                else:
                    unread.append((target, volume, entry, media, ident))
                    later(self._rpg_reading, load, target)
            for _holder, _volume, _entry, media in records:   # las miniaturas, guardadas salvo la primera vez
                if load != self._cat_load:
                    return   # ya se está viendo otra cosa: no se dibujan más páginas
                media.load_thumbnail()
            for target, volume, entry, media, ident in unread:   # y lo que tarda de verdad: leer el PDF
                if load != self._cat_load:
                    return
                try:
                    known = rpgrecord.saved(RECORDS_DB, volume.path, entry.pages, entry.name)
                except handbook.HandbookError:
                    known = rpgrecord.Record()
                later(self._rpg_record, load, target, known, ident, media)
        Thread(target=run, daemon=True).start()

    def _rpg_reading(self, load: int, holder):
        if load != self._cat_load:
            return
        while (child := holder.get_first_child()) is not None:
            holder.remove(child)
        holder.append(Gtk.Label(label=_("Leyendo el PDF por primera vez: puede tardar unos segundos…"), xalign=0,
                                wrap=True, max_width_chars=34, css_classes=["dim-label"]))

    def _rpg_record(self, load: int, holder, record, ident: str, media=None):
        if load != self._cat_load:
            return
        while (child := holder.get_first_child()) is not None:
            holder.remove(child)
        controls, second = getattr(holder, "controls", None), getattr(holder, "second", None)
        for part in (controls, second):
            while part is not None and (child := part.get_first_child()) is not None:
                part.remove(child)
        self._rpg_view = RecordView(self, record, ident, media.show_slot if media is not None else None,
                                    lambda name, original: self.show_character_name(holder, name, original), controls,
                                    second, None if media is None else
                                    ElementStore(media.index, media.path, media.pages, media.entry_name))
        holder.append(self._rpg_view)
        if (layout := holder.get_ancestor(RecordLayout)) is not None:
            layout.on_mode = self._rpg_view._set_wide_mode

    def _rpg_other(self, character: str, queries: list[str]):
        box = self._cat_character_box()
        self._cat_set_content(box)
        self._rpg_picker(box, character, queries)

    def _rpg_picker(self, box, character: str, queries: list[str]):
        """Sin coincidencia segura (los libros están en inglés y algún nombre se lee con erratas): se elige a mano, y
        queda recordado."""
        self._name_picker(box, self._rpg(),
                          _("Elige la ficha de «{name}» en tus libros del juego de rol (están en inglés). Tu elección "
                            "se recordará.").format(name=character), queries,
                          lambda name: self._rpg_chosen(character, name))
        self._none_button(box, self._rpg(), character, self._cat_show_rpg)

    def _rpg_chosen(self, character: str, name: str):
        self._rpg().choose((handbook.query_names(character) or [character])[0], name)
        self._cat_show_rpg([name])
