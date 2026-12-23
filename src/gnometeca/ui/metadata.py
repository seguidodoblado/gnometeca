"""Metadatos ComicInfo.xml de archivos y carpetas."""
import json
from pathlib import Path
from threading import Thread
from typing import ClassVar

from .. import handbook
from ..comicinfo import (
    CATEGORIES,
    COUNTRIES,
    FRANCHISES,
    TYPES,
    MetadataError,
    build_xml,
    read_info,
)
from ..covers import (
    COMIC_EXTENSIONS,
    list_pages,
)
from ..i18n import _, ngettext
from ..identify import CATALOG_SOURCES
from ..library import Library
from ..metadata import delete_batch, differs, write_batch
from ..metadata import undo_last as undo_metadata
from ..metaform import (
    LABELS,
    append_block,
    candidate_fields,
    common_value,
    field_change,
    file_changes,
    initial_category,
    initial_country,
    initial_form,
    initial_franchise,
    initial_manga,
    initial_type,
    merge_values,
    series_changes,
    suggest_fields,
)
from ..naming import (
    Values,
    detect_number,
    detect_role,
    natural_key,
    parse_name,
    series_values,
    suggest_values,
)
from ..settings import (
    LIBRARY_DB,
    METADATA_LOG,
    UNIVERSOMARVEL_DB,
)
from ..translate import TranslationError
from ..universomarvel import (
    UniversoMarvelClient,
    UniversoMarvelIndex,
)
from .constants import (
    STOP_ICON,
)
from .uatu import PREFERRED_MODEL
from .widgets import (
    GLib,
    Gtk,
    NotesBox,
    Pango,
    icon_button,
    later,
    pick_icon,
)


class _MetadataForm:
    """Las rejillas del formulario, con el rótulo encima de cada campo, y las marcas de lo que va a cambiar."""

    CAPTIONS: ClassVar[dict[str, str]] = {
        "Series": _("Serie"), "Volume": _("Volumen"), "Publisher": _("Editorial"), "Imprint": _("Sello"),
        "Year": _("Año"), "Month": _("Mes"), "Day": _("Día"), "Count": _("Total de números"),
        "LanguageISO": _("Idioma"), "Genre": _("Género"), "Characters": _("Personajes"),
        "Web": "Web", "Notes": _("Notas"), "Writer": _("Guion"), "Penciller": _("Lápiz"), "Inker": _("Tinta"),
        "Colorist": _("Color"), "Letterer": _("Rotulación"), "CoverArtist": _("Portada"),
        "Translator": _("Traducción"), "Editor": _("Edición")}
    HINTS: ClassVar[dict[str, str]] = {"Series": _("nombre de la serie"), "Volume": "8", "Publisher": _("Panini, Planeta…"),
             "Imprint": _("el impreso en el ejemplar"), "Year": "2000", "Month": _("opcional, 01-12"),
             "Day": _("opcional, 01-31"), "Count": _("los que tiene la serie"), "LanguageISO": _("es, en…"),
             "Genre": _("crimen, superhéroes…"),
             "Characters": _("Punisher, Micro…"), "Web": _("ficha de GCD u otra"),
             "Notes": _("comentarios de la edición…"), "Writer": _("quien escribe"), "Penciller": _("quien dibuja"),
             "Inker": _("quien entinta"), "Colorist": _("quien colorea"), "Letterer": _("quien rotula"),
             "CoverArtist": _("quien dibuja la portada"), "Translator": _("quien traduce"),
             "Editor": _("quien edita")}

    def __init__(self, good: list, texts: dict, entries: dict, captions: dict):
        self.good, self.texts, self.entries, self.captions = good, texts, entries, captions

    @staticmethod
    def grid() -> Gtk.Grid:
        return Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True, margin_top=6, margin_bottom=6,
                        margin_start=2, margin_end=10, valign=Gtk.Align.START)

    def own(self, grid, key: str, caption: str, control, column: int, row: int, width: int):
        """Coloca un control ya creado bajo su rótulo y lo apunta para poder marcarlo."""
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        label = Gtk.Label(label=caption, xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["field-caption"])
        cell.append(label)
        cell.append(control)
        grid.attach(cell, column, row, width, 1)
        self.captions[key] = (label, caption, control, control.get_tooltip_text() or "")

    def place(self, grid, key: str, column: int, row: int, width: int):
        """Un campo común a todos los archivos del lote."""
        value, absent = common_value(self.good, key)
        shown = _("(distinto en cada archivo: se deja como está)") if not value and not absent else self.HINTS[key]
        if key == "Notes":   # varias líneas: contenido original, ejemplares USA y comentarios de la edición
            entry = NotesBox(self.texts[key], shown)
        else:
            entry = Gtk.Entry(text=self.texts[key], hexpand=True, width_chars=4, placeholder_text=shown)
        self.entries[key] = entry
        self.own(grid, key, self.CAPTIONS[key], entry, column, row, width)

    def mark(self, written: list, single: bool) -> tuple[int, int, list[str]]:
        """Marca cada campo según lo que cambie en los archivos que se van a escribir. Devuelve (campos nuevos, campos
        que cambian, nombres de los que cambian sin tener un campo a la vista)."""
        new = modified = 0
        for key, (label, caption, control, hint) in self.captions.items():
            change = field_change(key, written)
            for css in ("field-new", "field-changed"):
                control.remove_css_class(css)
            if not change.new and not change.modified:
                label.set_text(caption)
                control.set_tooltip_text(hint or None)
                continue
            kind = "field-changed" if change.modified else "field-new"
            new, modified = new + (kind == "field-new"), modified + (kind == "field-changed")
            control.add_css_class(kind)
            word = _("cambia") if change.modified else _("nuevo")   # fuera de la f-string: xgettext no lee dentro
            label.set_text(f"{caption} · {word}")   # que no dependa solo del color
            if not change.modified:
                tooltip = _("El archivo no lo tenía.") if single else _("Nuevo en {count} archivo(s).").format(
                    count=change.new)
            elif single:
                tooltip = _("Ahora en el archivo: {value}").format(value=change.previous[0])
            else:
                tooltip = _("Cambia en {count} archivo(s). Ahora: {value}").format(
                    count=change.modified, value="; ".join(change.previous[:3]) + ("…" if len(change.previous) > 3 else ""))
            control.set_tooltip_text(tooltip)
        touched = dict.fromkeys(key for _current, changes in written for key in changes if key not in self.captions)
        hidden = [LABELS.get(key, key) for key in touched
                  if (found := field_change(key, written)).new or found.modified]
        return new, modified, hidden


class MetadataMixin:
    def _choose_metadata_folder(self, _button):
        # si ya hay un cómic abierto o elegido, su carpeta es casi siempre la que se quiere: no hace falta
        # volver a buscarla a mano con un selector
        target = self._normalize_target()
        if target is not None:
            self._metadata_folder_from(target.parent)
            return
        Gtk.FileDialog(title=_("Carpeta con los cómics")).select_folder(self, None, self._metadata_folder_chosen)

    def _metadata_folder_chosen(self, dialog, result):
        try:
            folder = Path(dialog.select_folder_finish(result).get_path())
        except GLib.Error:
            return
        self._metadata_folder_from(folder)

    def _metadata_folder_from(self, folder: Path):
        files = sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in COMIC_EXTENSIONS),
                       key=lambda p: natural_key(p.name))
        if not files:
            self.status.set_text(_("No hay archivos de cómic directamente en {folder_name}.").format(folder_name=folder.name))
            return
        self._start_metadata(folder, files)

    def _metadata_file(self, _button):
        target = self._normalize_target()
        if target is not None:
            self._start_metadata(target, [target])

    def _choose_delete_metadata_folder(self, _button):
        """Borra el ComicInfo.xml entero de todos los cómics de una carpeta, de una sola vez: para empezar de cero
        una colección entera, en vez de archivo a archivo (issue #63)."""
        target = self._normalize_target()
        if target is not None:
            self._confirm_delete_folder_metadata(target.parent)
            return
        Gtk.FileDialog(title=_("Carpeta con los cómics")).select_folder(self, None, self._delete_metadata_folder_chosen)

    def _delete_metadata_folder_chosen(self, dialog, result):
        try:
            folder = Path(dialog.select_folder_finish(result).get_path())
        except GLib.Error:
            return
        self._confirm_delete_folder_metadata(folder)

    def _confirm_delete_folder_metadata(self, folder: Path):
        files = sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in COMIC_EXTENSIONS),
                       key=lambda p: natural_key(p.name))
        if not files:
            self.status.set_text(_("No hay archivos de cómic directamente en {folder_name}.").format(folder_name=folder.name))
            return
        dialog = Gtk.AlertDialog(
            message=ngettext("¿Borrar el ComicInfo.xml del archivo de «{folder_name}»?",
                             "¿Borrar el ComicInfo.xml de los {count} archivos de «{folder_name}»?",
                             len(files)).format(count=len(files), folder_name=folder.name),
            detail=_("Se quita entero de cada uno; los cómics no se tocan. Se puede recuperar con «Deshacer» en "
                    "Ajustes, como cualquier otra escritura de metadatos."),
            buttons=[_("Cancelar"), _("Borrar")], cancel_button=0, default_button=0, modal=True)

        def chosen(source, result):
            try:
                answer = source.choose_finish(result)
            except GLib.Error:
                return   # se cerró sin elegir
            if answer == 1:
                self._delete_folder_metadata(folder, files)
        dialog.choose(self, None, chosen)

    def _delete_folder_metadata(self, folder: Path, files: list[Path]):
        self.status.set_text(_("Borrando metadatos de {count} archivo(s)…").format(count=len(files)))

        def progress(done, total):
            later(self.status.set_text, _("Borrando metadatos… {done}/{total}").format(done=done, total=total))

        def run():
            library = Library(LIBRARY_DB) if LIBRARY_DB.exists() else None
            result = delete_batch(files, METADATA_LOG, library, progress)
            later(self._folder_metadata_deleted, folder, result)
        Thread(target=run, daemon=True).start()

    def _folder_metadata_deleted(self, folder: Path, result):
        self._refresh_series()
        if self.source_file is not None and self.source_file in result.written:
            self._refresh_meta()
        message = _("ComicInfo.xml borrado de {count} archivo(s) de «{folder_name}».").format(
            count=len(result.written), folder_name=folder.name)
        if result.written:
            message += " " + _("«Deshacer» en Ajustes lo recupera.")
        if result.unchanged:
            message += " " + _("{count} ya no tenían.").format(count=len(result.unchanged))
        if result.failed:
            message += " " + _("{count} fallaron: ").format(count=len(result.failed)) + "; ".join(
                f"{p.name}: {e}" for p, e in result.failed[:3])
        self.status.set_text(message)

    def _start_metadata(self, where: Path, files: list[Path]):
        self.status.set_text(_("Leyendo los metadatos de {files_count} archivo(s)…").format(files_count=len(files)))
        chosen = self.selected   # con una ficha de Universo Marvel y un solo archivo, también las fichas USA
        wants_usa = (len(files) == 1 and chosen is not None and chosen.source == "Universo Marvel"
                     and chosen.extra.get("level") == "issue")
        if wants_usa:
            self._start_search_progress("usa")

        def read():   # en otro hilo: un RAR se lee lanzando `unrar`
            infos, counts = [], {}
            for path in files:
                try:
                    infos.append((read_info(path), ""))
                except MetadataError as error:
                    infos.append((None, str(error)))
                counts[path] = len(list_pages(path))   # las páginas del archivo real, no las de ninguna ficha
            usa, usa_error = None, ""
            if wants_usa:   # guion, lápiz, tinta y color están en la ficha del original USA de cada historia
                try:
                    refs = [tuple(ref) for ref in json.loads(chosen.extra.get("UsaRefs", "[]"))]
                    if refs:
                        client = UniversoMarvelClient(UniversoMarvelIndex(UNIVERSOMARVEL_DB))
                        usa = client.usa_info(refs, chosen.extra.get("SpanishPage", ""),
                                              lambda message: later(self.status.set_text, message))
                except Exception as error:  # noqa: BLE001 - los créditos USA son un extra: el diálogo se abre igualmente
                    usa_error = str(error)
            later(self._metadata_loaded, where, files, infos, counts, usa, usa_error)
        Thread(target=read, daemon=True).start()

    def _metadata_loaded(self, where: Path, files: list[Path], infos: list, counts: dict, usa=None,
                         usa_error: str = ""):
        self._stop_search_progress("usa")
        self.status.set_text(_("Metadatos leídos de {files_count} archivo(s).").format(files_count=len(files)))
        gcd = self._gcd()
        info = None
        if gcd is not None and self.selected is not None and self.selected.series_id:
            info = gcd.series_info(self.selected.series_id)
        title, _number, publisher, _year = self._fields()
        catalog = self.selected is not None and self.selected.source in CATALOG_SOURCES
        values = merge_values(parse_name(where.stem if where.is_file() else where.name),
                              suggest_values(self.selected) if catalog else
                              series_values(info) if info is not None else None, title)
        extra, per_issue, candidate_publisher, notice, notice_warning = candidate_fields(
            self.selected, len(files) == 1, gcd, usa, usa_error)
        publisher = publisher or candidate_publisher
        self._open_metadata_dialog(where, files, infos, values, publisher, info, extra, counts, per_issue, notice,
                                   notice_warning)

    def _open_metadata_dialog(self, where: Path, files: list[Path], infos: list, values: Values, publisher: str,
                              gcd_info, extra=None, counts=None, per_issue=None, notice: str = "",
                              notice_warning: bool = False):
        good = [i for i, _error in infos if i is not None]
        suggested = suggest_fields(values, publisher, gcd_info)
        suggested.update({key: value for key, value in (extra or {}).items() if value})   # la ficha manda
        texts, baseline = initial_form(good, suggested)
        if (per_issue or {}).get("NotesBlock"):   # ejemplares USA y comentarios de la ficha, bajo lo que ya haya
            texts["Notes"] = append_block(texts.get("Notes", ""), per_issue["NotesBlock"])
        single = len(files) == 1 and not where.is_dir()   # un archivo: sus datos van en el formulario, no en una lista
        # ni `modal` ni `transient_for`: igual que en «Normalizar nombre/carpeta», para que se pueda maximizar
        # (issue #63)
        window = Gtk.Window(title=_("Metadatos"), application=self.get_application(), default_width=820,
                            default_height=760)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12, margin_bottom=12,
                        margin_start=14, margin_end=14)
        window.set_child(outer)
        outer.append(self._metadata_header(where, files, counts))
        if notice:   # de dónde salen los datos o qué hay que revisar: siempre a la vista
            note_label = Gtk.Label(xalign=0, wrap=True, label=notice)
            note_label.add_css_class("warning" if notice_warning else "dim-label")
            outer.append(note_label)

        entries: dict[str, Gtk.Entry] = {}
        captions: dict[str, tuple] = {}   # campo -> (su rótulo, el texto del rótulo, su control, su ayuda)
        form = _MetadataForm(good, texts, entries, captions)

        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows = []
        for path, (info, error) in zip(files, infos, strict=True):
            number = detect_number(path.stem)[0] or (info or {}).get("Number", "")
            role = (info or {}).get("Format", "") or detect_role(path.stem)
            year = (info or {}).get("Year", "") or suggested.get("Year", "")
            include = Gtk.CheckButton(active=info is not None, sensitive=info is not None,
                                      tooltip_text=_("Escribir los metadatos de este archivo"))
            number_entry = Gtk.Entry(text=number, width_chars=5, placeholder_text=_("Nº"),
                                     tooltip_text=_("Número de ejemplar (se toma del nombre del archivo)"))
            year_entry = Gtk.Entry(text=year, width_chars=5, placeholder_text=_("Año"),
                                   tooltip_text=_("Año de este ejemplar (se toma de su propio ComicInfo.xml, si ya "
                                                  "lo tiene)."))
            role_entry = Gtk.Entry(text=role, width_chars=8, placeholder_text=_("Formato"),
                                   tooltip_text=_("Annual, Extra… (vacío = ejemplar regular)."))
            title_entry = Gtk.Entry(text=(info or {}).get("Title", "") or (per_issue or {}).get("Title", ""),
                                    width_chars=16, hexpand=True,
                                    placeholder_text=_("Título del ejemplar (opcional)"))
            summary_text = (info or {}).get("Summary", "") or (per_issue or {}).get("Summary", "")
            summary_entry = NotesBox(summary_text, _("Resumen del ejemplar (opcional)"))
            state_label = Gtk.Label(xalign=0, width_chars=14, ellipsize=Pango.EllipsizeMode.END, tooltip_text=error)
            if not single:
                listing.append(self._metadata_row(path, error, include, number_entry, year_entry, role_entry,
                                                  title_entry, summary_entry, state_label))
            rows.append({"path": path, "info": info, "error": error, "include": include, "number": number_entry,
                         "year": year_entry, "role": role_entry, "title": title_entry, "summary": summary_entry,
                         "state": state_label, "changes": None, "pages": (counts or {}).get(path, 0)})

        general = form.grid()
        form.place(general, "Series", 0, 0, 6 if not single else 4)
        if single:
            form.own(general, "Number", _("Nº"), rows[0]["number"], 4, 0, 2)
        form.place(general, "Volume", 0 if single else 6, 1 if single else 0, 3 if single else 2)
        if single:
            form.place(general, "Count", 3, 1, 3)
            form.own(general, "Title", _("Título"), rows[0]["title"], 0, 2, 4)
            form.own(general, "Format", _("Formato"), rows[0]["role"], 4, 2, 2)
        for line, keys in enumerate((("Publisher", "Imprint"), ("Year", "Month", "Day") if single else
                                     ("Month", "Day", "Count"), ("LanguageISO",)), 3):
            width = (8 if not single else 6) // len(keys)
            for index, key in enumerate(keys):
                if key == "Year":   # por archivo, como el Nº: no es un campo común a todo el lote
                    form.own(general, "Year", _("Año"), rows[0]["year"], index * width, line, width)
                    continue
                form.place(general, key, index * width, line, width)
        wanted = initial_category(good)
        names = ("", *CATEGORIES)
        category = Gtk.DropDown.new_from_strings([name or _("(no cambiar)") for name in names])
        category.set_selected(names.index(wanted))
        form.own(general, "Tags", _("Categoría (se guarda en las etiquetas)"), category, 0, 6, 6)

        type_names = ("", *TYPES)
        kind = Gtk.DropDown.new_from_strings([name or _("(no cambiar)") for name in type_names])
        kind.set_selected(type_names.index(initial_type(good)))
        franchise_names = ("", *FRANCHISES)
        franchise = Gtk.DropDown.new_from_strings([name or _("(no cambiar)") for name in franchise_names])
        franchise.set_selected(franchise_names.index(initial_franchise(good)))
        country_names = ("", *COUNTRIES)
        country = Gtk.DropDown.new_from_strings([name or _("(no cambiar)") for name in country_names])
        country.set_selected(country_names.index(initial_country(good)))
        manga_names = ("", "No", "Yes", "YesAndRightToLeft")
        manga_shown = {"No": _("No"), "Yes": _("Sí"), "YesAndRightToLeft": _("Sí (derecha a izquierda)")}
        manga = Gtk.DropDown.new_from_strings([manga_shown.get(name, _("(no cambiar)")) for name in manga_names])
        manga.set_selected(manga_names.index(initial_manga(good)))

        def _shelf_cell(caption: str, control) -> Gtk.Box:
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
            cell.append(Gtk.Label(label=caption, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                  css_classes=["field-caption"]))
            cell.append(control)
            return cell
        kind_cell = _shelf_cell(_("Tipo (estantería visual)"), kind)
        franchise_cell = _shelf_cell(_("Franquicia"), franchise)
        country_cell = _shelf_cell(_("País"), country)
        manga_cell = _shelf_cell(_("Manga"), manga)
        general.attach(kind_cell, 0, 7, 2, 1)
        general.attach(franchise_cell, 2, 7, 2, 1)
        general.attach(country_cell, 4, 7, 2, 1)
        general.attach(manga_cell, 0, 8, 2, 1)

        def _shown_subgroup(*_args):
            chosen = type_names[kind.get_selected()]
            franchise_cell.set_visible(chosen == "Americano")
            country_cell.set_visible(chosen == "Europeo")
        kind.connect("notify::selected", _shown_subgroup)
        _shown_subgroup()

        credit_grid = form.grid()
        for index, key in enumerate(("Writer", "Penciller", "Inker", "Colorist", "Letterer", "CoverArtist",
                                     "Translator", "Editor")):
            form.place(credit_grid, key, index % 2, index // 2, 1)

        story = form.grid()
        if single:
            summary_control = rows[0]["summary"]
            if summary_control.get_text().strip():
                summary_control = self._metadata_summary_box(summary_control)
            form.own(story, "Summary", _("Resumen"), summary_control, 0, 0, 2)
        form.place(story, "Notes", 0, 1, 2)
        form.place(story, "Genre", 0, 2, 1)
        form.place(story, "Characters", 1, 2, 1)
        form.place(story, "Web", 0, 3, 2)

        pages = [("general", _("General"), general), ("credits", _("Créditos"), credit_grid),
                 ("content", _("Contenido"), story)]
        if not single:
            files_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            files_page.append(self._metadata_bulk_actions(rows))
            files_page.append(self._metadata_row_header())
            files_page.append(listing)
            pages.append(("files", _("Archivos ({count})").format(count=len(files)), files_page))
        stack = Gtk.Stack(vexpand=True)
        for name, title, widget in pages:
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.set_child(widget)
            stack.add_titled(scroll, name, title)
        outer.append(Gtk.StackSwitcher(stack=stack, halign=Gtk.Align.CENTER))
        outer.append(stack)

        summary = Gtk.Label(xalign=0, wrap=True)
        also = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"], visible=False)
        problem = Gtk.Label(xalign=0, wrap=True)
        problem.add_css_class("error")
        write_progress = Gtk.ProgressBar(show_text=False, visible=False)   # avance al escribir (issue #63)
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel = icon_button(STOP_ICON, _("Cancelar"))
        apply = icon_button(("emblem-ok-symbolic", "object-select-symbolic"), _("Escribir metadatos"))
        apply.add_css_class("suggested-action")
        for widget in (cancel, apply):
            buttons.append(widget)
        for widget in (Gtk.Separator(), summary, also, problem, write_progress, buttons):
            outer.append(widget)
        state = {"busy": False}

        def chosen_category() -> str:
            return names[category.get_selected()]

        def chosen_kind() -> str:
            return type_names[kind.get_selected()]

        def chosen_franchise() -> str:
            return franchise_names[franchise.get_selected()]

        def chosen_country() -> str:
            return country_names[country.get_selected()]

        def chosen_manga() -> str:
            return manga_names[manga.get_selected()]

        def refresh(*_args):
            if state["busy"]:
                return
            series = series_changes({key: entry.get_text() for key, entry in entries.items()}, baseline)
            if chosen := chosen_manga():
                series["Manga"] = chosen
            blocking = ""
            try:
                build_xml(None, series)   # valida números y fechas antes de tocar nada
            except MetadataError as error:
                blocking = str(error)
            category = chosen_category()
            pending = same = 0
            for r in rows:
                r["changes"] = None
                if r["error"]:
                    r["state"].set_text(_("no se puede leer"))
                elif not r["include"].get_active():
                    r["state"].set_text(_("sin tocar"))
                elif blocking:
                    r["state"].set_text("—")
                else:
                    changes = file_changes(series, category, r["number"].get_text(), r["title"].get_text(),
                                           r["summary"].get_text(), r["info"], r["pages"],
                                           {key: (per_issue or {}).get(key, "") for key in ("GTIN", "BlackAndWhite")},
                                           chosen_kind(), chosen_franchise(), chosen_country(),
                                           r["role"].get_text(), r["year"].get_text())
                    try:
                        build_xml(None, changes)   # el año es de este archivo: si está mal, no bloquea a los demás
                    except MetadataError as error:
                        r["state"].set_text(str(error))
                        continue
                    if differs(r["info"], changes):
                        r["changes"] = changes
                        r["state"].set_text(_("se modifica") if r["info"] else _("se crea"))
                        pending += 1
                    else:
                        r["state"].set_text(_("ya está igual"))
                        same += 1
            skipped = sum(1 for r in rows if not r["include"].get_active() or r["error"])
            written = [(r["info"] or {}, r["changes"]) for r in rows if r["changes"]]
            new, modified, hidden = form.mark(written, single)
            if single:
                counted = [ngettext("{count} campo nuevo", "{count} campos nuevos", new).format(count=new) if new else "",
                           ngettext("{count} campo cambia", "{count} campos cambian", modified).format(count=modified)
                           if modified else ""]
                summary.set_text(" · ".join(part for part in counted if part) or (
                    _("no se puede leer") if rows[0]["error"] else _("No hay nada que cambiar.")))
            else:
                summary.set_text(_("{pending} archivo(s) se modifican · {same} ya están igual · {skipped} sin tocar").format(pending=pending, same=same, skipped=skipped))
            also.set_visible(bool(hidden))
            also.set_text(_("También se actualiza: {fields}.").format(fields=", ".join(hidden)))
            problem.set_text(blocking)
            apply.set_sensitive(bool(pending) and not blocking)

        def finished(result):
            state["busy"] = False
            write_progress.set_visible(False)
            self._refresh_series()
            if self.source_file in result.written:
                self._refresh_meta()
            self.status.set_text(
                _("Metadatos escritos en {result_written_count} archivo(s)").format(result_written_count=len(result.written))
                + (_("; {result_unchanged_count} ya estaban igual").format(result_unchanged_count=len(result.unchanged)) if result.unchanged else "")
                + (_(". {result_failed_count} fallaron: ").format(result_failed_count=len(result.failed)) + "; ".join(f"{p.name}: {e}" for p, e in result.failed[:3])
                   if result.failed else "."))
            if result.failed and not result.written:
                problem.set_text(_("No se ha escrito nada: ") + "; ".join(f"{p.name}: {e}" for p, e in result.failed[:3]))
                for widget in (cancel, apply):
                    widget.set_sensitive(True)
                return
            window.close()

        def do_apply(_button):
            items = [(r["path"], r["changes"]) for r in rows if r["changes"]]
            state["busy"] = True
            for widget in (cancel, apply):
                widget.set_sensitive(False)
            library = Library(LIBRARY_DB) if LIBRARY_DB.exists() else None
            write_progress.set_fraction(0)
            write_progress.set_visible(True)

            def progress(done, total):
                later(summary.set_text, _("Escribiendo… {done}/{total}").format(done=done, total=total))
                later(write_progress.set_fraction, done / total if total else 1)

            def run():
                later(finished, write_batch(items, METADATA_LOG, library, progress))
            Thread(target=run, daemon=True).start()

        for entry in (*entries.values(), *(r["number"] for r in rows), *(r["year"] for r in rows),
                     *(r["role"] for r in rows), *(r["title"] for r in rows), *(r["summary"] for r in rows)):
            entry.connect("changed", refresh)
        category.connect("notify::selected", refresh)
        for dropdown in (kind, franchise, country, manga):
            dropdown.connect("notify::selected", refresh)
        for r in rows:
            r["include"].connect("toggled", refresh)
        cancel.connect("clicked", lambda _b: window.close())
        apply.connect("clicked", do_apply)
        self.metadata_dialog = {"window": window, "entries": entries, "category": category, "kind": kind,
                                "franchise": franchise, "country": country, "manga": manga, "rows": rows,
                                "summary": summary, "problem": problem, "apply": apply,
                                "write_progress": write_progress}   # para las pruebas
        refresh()
        window.present()
        entries["Series"].grab_focus()

    def _metadata_header(self, where: Path, files: list[Path], counts) -> Gtk.Box:
        """Qué se va a escribir: la portada (si es el cómic abierto), el nombre y, tras un botón, cómo funciona."""
        header = Gtk.Box(spacing=12)
        single = len(files) == 1 and not where.is_dir()
        if single and where == self.source_file and self.image is not None:
            picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True)
            picture.set_filename(str(self.image))
            picture.set_size_request(54, 80)
            frame = Gtk.Box(hexpand=False)
            frame.append(picture)
            header.append(frame)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        text.append(Gtk.Label(label=where.name, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, tooltip_text=str(where),
                              css_classes=["heading"]))
        pages = (counts or {}).get(files[0], 0)
        detail = (_("{page_count} páginas").format(page_count=pages) if single else
                  ngettext("{count} archivo", "{count} archivos", len(files)).format(count=len(files)))
        text.append(Gtk.Label(label=detail, xalign=0, css_classes=["dim-label"]))
        header.append(text)
        help_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=8,
                            margin_start=10, margin_end=10)
        for explanation in (
                _("Los metadatos se escriben en los propios archivos, no en copias (antes se verifica una copia de cada "
                  "uno); cada lote se puede deshacer desde Ajustes."),
                _("Se rellena con lo que ya tienen los archivos y, en lo demás, con la serie de GCD y el nombre. Un campo "
                  "vacío no se toca; si quitas un valor que todos tenían, se borra. Revisa lo que viene de GCD."),
                _("Los campos marcados en verde son nuevos y los marcados en ámbar cambian lo que había: al pasar el "
                  "ratón se ve el valor anterior.")):
            help_text.append(Gtk.Label(label=explanation, xalign=0, wrap=True, max_width_chars=52))
        header.append(Gtk.MenuButton(popover=Gtk.Popover(child=help_text), valign=Gtk.Align.CENTER, has_frame=False,
                                     icon_name=pick_icon("help-about-symbolic", "dialog-information-symbolic"),
                                     tooltip_text=_("Cómo se escriben los metadatos")))
        return header

    def _metadata_summary_box(self, summary: NotesBox) -> Gtk.Box:
        """El Resumen con un botón redondo para traducirlo (Google o el asistente, según Ajustes): sustituye el texto
        en el sitio, igual que con los personajes de ComicVine."""
        model = self.settings.translate_model or self.settings.assistant_model or PREFERRED_MODEL
        tip = (_("Envía a Google el resumen para traducirlo") if self.settings.translator == "google" else
              _("Envía al modelo «{model}» de tu asistente el resumen para traducirlo").format(model=model))
        button = self._round_translate_button(tip)
        job = self._translation_job(model)

        def go(_button):
            text = summary.get_text()
            if not text.strip():
                return
            button.set_sensitive(False)
            work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "translate"

            def run():
                try:
                    found = job(work, [handbook.Section(_("Resumen"), [(_("Resumen"), text)])])
                except TranslationError as error:
                    later(self._metadata_summary_translated, button, summary, None, str(error))
                else:
                    later(self._metadata_summary_translated, button, summary, found[0].fields[0][1], "")
            Thread(target=run, daemon=True).start()
        button.connect("clicked", go)
        box = Gtk.Box(spacing=6, hexpand=True)
        box.append(summary)
        box.append(button)
        return box

    @staticmethod
    def _metadata_summary_translated(button, summary: NotesBox, found: str | None, problem: str):
        button.set_sensitive(True)
        if found:
            summary.set_text(found)
        elif problem:
            button.set_tooltip_text(problem)

    @staticmethod
    def _metadata_bulk_actions(rows: list[dict]) -> Gtk.Box:
        """Poner de golpe, en todos los archivos de la carpeta, lo que normalmente se escribe a mano: con 144
        ejemplares a la vez, uno a uno no es plan. Annual/Extra, y los títulos o resúmenes que sí tengas, se tocan a
        mano; esto es para el caso normal, el de marcar los que de verdad no tienen.
        «Sin título»/«Sin resumen»: no se deja vacío -una casilla vacía sigue contando como «falta» en la tabla de
        «Metadatos que faltan» de «Colección»- se escribe esa frase para que cuente como dato y no como hueco."""
        box = Gtk.Box(spacing=16, margin_start=6)
        for caption, button_label, tooltip, key, value in (
                (_("Formato de todos:"), _("Regular"),
                 _("Deja vacía la casilla Formato de todos los archivos de la lista"), "role", ""),
                (_("Título de todos:"), _("Sin título"),
                 _("Escribe «Sin título» en la casilla Título de todos los archivos de la lista: así no sale como "
                   "metadato que falta"), "title", _("Sin título")),
                (_("Resumen de todos:"), _("Sin resumen"),
                 _("Escribe «Sin resumen» en el Resumen de todos los archivos de la lista: así no sale como "
                   "metadato que falta"), "summary", _("Sin resumen"))):
            group = Gtk.Box(spacing=6)
            group.append(Gtk.Label(label=caption, css_classes=["dim-label"]))
            button = Gtk.Button(label=button_label, css_classes=["flat"], tooltip_text=tooltip)
            button.connect("clicked", lambda _b, key=key, value=value: [entry[key].set_text(value) for entry in rows])
            group.append(button)
            box.append(group)
        return box

    @staticmethod
    def _metadata_row_header() -> Gtk.Box:
        """Cabecera de la lista de archivos: sin ella, la casilla de Formato (estrecha y sin más que un
        placeholder gris) pasa fácilmente desapercibida junto al número y el título."""
        header = Gtk.Box(spacing=8, margin_start=6, margin_end=6, css_classes=["dim-label"])
        blank = Gtk.Label(label="")   # alinea con la casilla «incluir» de cada fila, que no lleva rótulo
        labels = ((_("Archivo"), 18), (_("Nº"), 5), (_("Año"), 5), (_("Formato"), 8), (_("Título"), 16),
                 (_("Estado"), 14))
        header.append(blank)
        for text, width in labels:
            header.append(Gtk.Label(label=text, xalign=0, width_chars=width, hexpand=text == _("Título")))
        return header

    @staticmethod
    def _metadata_row(path: Path, error: str, include, number, year, role, title, summary, state_label) -> Gtk.Box:
        """Un archivo de la carpeta: incluirlo, su número, año, formato, título y estado; el resumen, al desplegarlo."""
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=4, margin_bottom=4,
                      margin_start=6, margin_end=6)
        line = Gtk.Box(spacing=8)
        name = Gtk.Label(label=path.name, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, width_chars=18,
                         max_width_chars=26, tooltip_text=error or str(path))
        unfold = Gtk.ToggleButton(icon_name=pick_icon("pan-down-symbolic"), has_frame=False,
                                  tooltip_text=_("Resumen del ejemplar"))
        for widget in (include, name, number, year, role, title, state_label, unfold):
            line.append(widget)
        revealer = Gtk.Revealer(child=summary)
        unfold.bind_property("active", revealer, "reveal-child")
        row.append(line)
        row.append(revealer)
        return row

    def _undo_metadata(self, _button):
        library = Library(LIBRARY_DB) if LIBRARY_DB.exists() else None
        self.metadata_undo_button.set_sensitive(False)
        self.metadata_undo_info.set_text(_("Deshaciendo…"))

        def run():
            try:
                later(self._metadata_undone, undo_metadata(METADATA_LOG, library), None)
            except (OSError, LookupError, ValueError) as error:
                later(self._metadata_undone, None, error)
        Thread(target=run, daemon=True).start()

    def _metadata_undone(self, result, error):
        self.metadata_undo_button.set_sensitive(True)
        self._refresh_series()
        self._refresh_meta()
        if error is not None:
            self.metadata_undo_info.set_text(_("No se pudo deshacer: {error}").format(error=error))
            return
        text = _("Deshecho el último lote: {result_restored_count} archivo(s) restaurados.").format(result_restored_count=len(result.restored))
        if result.skipped:
            text += _(" {result_skipped_count} omitidos: ").format(result_skipped_count=len(result.skipped)) + "; ".join(f"{p.name} ({why})" for p, why in result.skipped[:3])
        self.metadata_undo_info.set_text(text)
