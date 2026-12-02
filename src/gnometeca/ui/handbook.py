"""Tu Official Handbook: elegirlo en Ajustes y su pestaña en las fichas de personaje, con las páginas tal cual."""
import io
import time
from pathlib import Path
from threading import Thread

import gi

from .. import assistant, glossary, gtranslate, handbook, levels, reflist, translate
from ..i18n import _, ngettext, spanish_interface
from ..naming import FLAGS
from ..settings import HANDBOOK_INDEX, HANDBOOK_TRANSLATIONS, RECORDS_DB
from .constants import GCD_SITE, HANDBOOK_ICONS, TRANSLATE_ICONS
from .pageviewer import PageViewer, zoom_button
from .recordlayout import RecordLayout
from .uatu import PREFERRED_MODEL
from .widgets import Gdk, Gio, GLib, Gtk, Pango, icon_button, later, pick_icon, release_focus

gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Graphene, Gsk

PANEL_SIDE = 420     # lo que ocupa como mucho cada página en el panel: debajo tienen que verse los datos
SHARP_SIDE = 1260    # y con cuánto detalle se cargan, para que se vean nítidas en pantallas escaladas
LARGE_SIDE = 3200
STACKED = 90         # un dato más largo que esto va bajo su etiqueta


def _texture(image, side: int):
    image = image.copy()
    image.thumbnail((side, side))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=90)
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(buffer.getvalue()))


def _appearances(intro: str, entries: list[tuple[str, str]]) -> str:
    """Una entrada por párrafo, con su título y número destacados."""
    escape = GLib.markup_escape_text
    lines = [f"• <b>{escape(ref)}</b> {escape(said)}".rstrip() for ref, said in entries]
    return "\n\n".join([escape(intro), *lines] if intro else lines)


def rung_names(scale: str) -> list[str]:
    """Los escalones de una escala, de menor a mayor, en el idioma de la aplicación."""
    names = {"below normal": _("Por debajo de lo normal"), "normal": _("Normal"), "athlete": _("Atleta"),
             "peak human": _("Cima humana"), "enhanced human": _("Humano mejorado"), "superhuman": _("Sobrehumano"),
             "metahuman": _("Metahumano"), "demi-godlike": _("Semidivino"), "godlike": _("Divino"),
             "immeasurable": _("Inconmensurable"), "totally indestructible": _("Indestructible"),
             "incalculable": _("Incalculable"), "non-sentient": _("No consciente"),
             "learning impaired": _("Dificultad de aprendizaje"), "above normal": _("Superior a lo normal"),
             "gifted": _("Con talento"), "genius": _("Genio"), "extraordinary genius": _("Genio extraordinario"),
             "hover only": _("Solo flota"), "directed hovering": _("Flotación dirigida"),
             "natural winged": _("Alas naturales"), "artificial winged": _("Alas artificiales"),
             "subsonic": _("Subsónica"), "speed of sound": _("Del sonido"), "supersonic": _("Supersónica"),
             "orbital velocity": _("Orbital"), "escape velocity": _("De escape"), "sub-light speed": _("Sublumínica"),
             "light speed": _("De la luz"), "warp speed": _("Hiperlumínica")}
    return [names.get(step) or _("Clase {tons}").format(tons=step.rsplit(" ", 1)[1]) for step in levels.SCALES[scale]]


def ladder(text: str, scale: str, step: int, regenerates: bool):
    """La celda de un nivel: lo que dice el libro y, debajo, su escala con los escalones hasta él pintados."""
    cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True, css_classes=["meta-cell"])
    cell.append(Gtk.Label(label=text + (" ↻" if regenerates else ""), xalign=0, wrap=True, selectable=True,
                          max_width_chars=30))
    rungs = cell.rungs = Gtk.Box(spacing=2, homogeneous=True)
    names = rung_names(scale)
    for at, name in enumerate(names):
        style = ["rung", f"rank-{at + 1}"] if at <= step else ["rung"]
        if at == step:
            style.append("rung-here")
        rungs.append(Gtk.Box(css_classes=style, height_request=9, hexpand=True,
                             tooltip_text=_("{number} de {total}: {name}").format(number=at + 1, total=len(names),
                                                                                  name=name)))
    cell.append(rungs)
    return cell


class Sheet(Gtk.Widget):
    """Una página en pequeño, siempre del mismo tamaño por ancho que sea el panel, dibujada con todo el detalle que
    tiene. En grande se ve en su ventana, al pulsarla."""

    def __init__(self, texture):
        super().__init__(halign=Gtk.Align.CENTER)
        self.texture = texture
        wide, tall = texture.get_width(), texture.get_height()
        factor = min(PANEL_SIDE / max(wide, tall), 1.0)
        self.size = (round(wide * factor), round(tall * factor))

    def do_measure(self, orientation, _for_size):
        side = self.size[0 if orientation == Gtk.Orientation.HORIZONTAL else 1]
        return side, side, -1, -1

    def do_snapshot(self, snapshot):
        area = Graphene.Rect().init(0, 0, self.get_width(), self.get_height())
        snapshot.append_scaled_texture(self.texture, Gsk.ScalingFilter.TRILINEAR, area)


class HandbookMixin:
    def _handbook(self) -> handbook.Handbook:
        if self._handbook_index is None:
            self._handbook_index = handbook.Handbook(HANDBOOK_INDEX)
        return self._handbook_index

    # ---- Ajustes ---------------------------------------------------------------------------
    def _settings_handbook(self, page):
        """Tus archivos del Official Handbook y su índice."""
        page = self._block(page, _("Manual"),
                           _("Tu ejemplar del Official Handbook of the Marvel Universe, como fuente de fichas de personajes."), icons=HANDBOOK_ICONS, details=_(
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
        self._refresh_character_search()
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
        found, selected = self._versions("Handbook", found)   # una cada vez: las demás, en la fila «Versión»
        pages = []
        for volume, entry in [found[selected]]:
            header = self._cat_character_name(box, handbook.display_name(entry.name))
            side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, width_request=220)
            self._version_row(side, "Handbook", found, selected, lambda: self._cat_show_handbook(names))
            controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)   # banderas y botones
            side.append(controls)
            holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER)
            holder.append(Gtk.Label(label=_("Cargando las páginas…"), xalign=0, css_classes=["dim-label"]))
            box.remove(header)   # pasa a la disposición de la ficha, que la coloca según el ancho
            layout = RecordLayout(header, holder, side)
            box.append(layout)
            record, originals = layout.first, layout.pages
            record.controls, record.second = controls, layout.second
            record.name_header, record.english_name = header, handbook.display_name(entry.name)   # nombre en español
            record.append(Gtk.Label(label=_("Leyendo la ficha…"), xalign=0, css_classes=["dim-label"]))
            pages.append((holder, record, originals, volume, entry))
        other = self._wrapped_button(_("No es este personaje: buscar otro"))
        other.connect("clicked", lambda _b: self._handbook_other(character, queries))
        box.append(other)
        self.cat_scroll.set_child(box)
        # con el alto mínimo, el de serie, los párrafos largos salen cortados (como pasó con el resumen del ComicInfo)
        self.cat_scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        load = self._cat_load

        def run():
            for holder, record, originals, volume, entry in pages:
                def load_pages(wanted, target, path=volume.path, name=entry.name):
                    images = []
                    for page, upright in wanted:
                        image = handbook.page_image(path, page, upright)
                        if image is not None:
                            images.append((_texture(image, SHARP_SIDE), page, upright))
                    later(self._handbook_pages, load, target, path, name, images)
                # la lámina primero; las páginas de datos, debajo de la ficha, para poder comprobarla
                if entry.figure is not None:
                    load_pages([(entry.figure, True)], holder)
                else:
                    later(self._handbook_pages, load, holder, volume.path, entry.name, None)
                load_pages([(page, False) for page in entry.pages], originals)
            for _holder, record, _originals, volume, entry in pages:   # leer el texto tarda unos segundos
                if load != self._cat_load:
                    return
                try:
                    known = handbook.saved_record(RECORDS_DB, volume.path, entry.pages)
                except handbook.HandbookError:
                    known = []
                # la ficha del libro, para tus correcciones: su nombre y sus páginas
                ident = f"{entry.name}:{','.join(map(str, entry.pages))}"
                self._handbook_ids[translate.Translations.key(known)] = ident
                self._handbook_raw[ident] = known
                later(self._handbook_record, load, record, known)
        Thread(target=run, daemon=True).start()

    def _handbook_record(self, load: int, holder, sections: list, original: bool = False, problem: str = "",
                         editing: bool = False):
        """La ficha con nuestro diseño: una tabla por apartado. Con la aplicación en español, los apartados, las
        etiquetas y los valores comunes salen ya traducidos; el resto, cuando pides «Traducir». Tus
        correcciones del inglés se aplican antes que nada, sobre lo que se leyó del libro."""
        if load != self._cat_load:
            return
        ident = self._handbook_ids.get(translate.Translations.key(sections), "")
        raw = self._handbook_raw.get(ident, sections)   # lo leído, sin tus correcciones
        store = translate.Translations(HANDBOOK_TRANSLATIONS)
        fixed = store.original_edits(ident) if ident else {}
        if fixed:
            sections = translate.with_edits(raw, raw, fixed)
            self._handbook_ids[translate.Translations.key(sections)] = ident   # la ficha corregida se reconoce igual
        else:
            sections = raw
        self._handbook_view = (load, holder, sections)   # la ficha a la vista: ahí se pinta una traducción al llegar
        self._handbook_editing = holder if editing else None
        release_focus(holder)
        second = getattr(holder, "second", None)   # en ancho, la segunda columna de apartados
        for part in (holder, second):
            while part is not None and (child := part.get_first_child()) is not None:
                part.remove(child)
        if not sections:
            holder.append(self._cat_text(_("No se ha podido leer el texto de esta ficha: abajo tienes sus páginas."),
                                         "dim-label"))
            return
        spanish, complete, automatic, edits = None, False, None, {}
        if spanish_interface():
            automatic = store.get(sections)
            complete = automatic is not None or not glossary.pending(sections)
            automatic = automatic or glossary.localize(sections)
            edits = store.edits(ident)
            spanish = translate.with_edits(sections, automatic, edits)
        self.show_character_name(holder, store.name(ident) if ident else "", original or spanish is None)
        shown = sections if original or spanish is None else spanish
        above = getattr(holder, "controls", holder)   # junto a la lámina
        if above is not holder:
            release_focus(above)
            while (child := above.get_first_child()) is not None:
                above.remove(child)
        if not editing:
            bar = Gtk.Box(spacing=12, halign=Gtk.Align.START)   # las banderas y, a su lado, «Editar»
            if spanish is not None:
                bar.append(self._handbook_language(load, holder, sections, original))
            edit = self._round_edit_button()
            edit.connect("clicked", lambda _b: self._handbook_record(load, holder, sections, original, editing=True))
            bar.append(edit)
            waiting = None
            again = spanish is not None and complete and store.get(sections) is not None
            if spanish is not None and not original and (again or not complete):
                translator, waiting = self._handbook_translate_button(load, holder, sections, again)
                bar.append(translator)
            above.append(bar)
            if waiting is not None:
                above.append(waiting)
        problem = problem or self._handbook_problems.get(translate.Translations.key(sections), "")
        if problem and not editing:
            holder.append(self._cat_text(_("No se ha podido traducir: {problem}").format(problem=problem), "warning"))
        entries: dict[str, Gtk.TextView] = {}
        names = iter(translate.fields(sections))
        english = original or spanish is None   # lo que se corrige: el inglés del libro o la traducción
        name_entry = None
        if editing and not english:   # el nombre del personaje, en español
            name_entry = Gtk.Entry(text=store.name(ident), hexpand=True, placeholder_text=_("Nombre en español"))
        buttons = (self._handbook_edit_buttons(load, holder, sections, raw, ident, automatic, entries, name_entry,
                                               english) if editing else None)
        if buttons is not None:
            holder.append(buttons)
        if name_entry is not None:
            row = Gtk.Box(spacing=8)
            row.append(Gtk.Label(label=_("Nombre en español"), xalign=0))
            row.append(name_entry)
            holder.append(row)
        # la primera mitad del texto, en la primera columna; el resto, en la segunda (solo se ven a la par en ancho)
        sizes = [sum(len(value) + 40 for _label, value in section.fields) for section in shown]
        target, done = holder, 0
        for at, (section, size) in enumerate(zip(shown, sizes, strict=True)):
            if second is not None and not editing and done and done + size / 2 > sum(sizes) / 2:
                target = second
            done += size
            table = self._cat_table(section.title)
            for row, (label, value) in enumerate(section.fields):
                # el nivel se lee del inglés, se vea en el idioma que se vea
                level = None if editing else levels.read(*sections[at].fields[row])
                if editing:
                    cell = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, hexpand=True, top_margin=4,
                                        bottom_margin=4, left_margin=8, right_margin=8, accepts_tab=False,
                                        css_classes=["meta-cell", "meta-edit"])
                    cell.get_buffer().set_text(value)
                    entries[next(names)] = cell
                elif level is not None:
                    cell = ladder(value, *level)
                else:
                    cell = self._cat_value(value)
                    if found := reflist.split(value):
                        cell.set_markup(_appearances(*found))
                if len(value) > STACKED:   # un texto largo, a todo el ancho
                    table.stacked(label, cell)
                else:
                    table.row(label, cell, wrap_label=True)
            target.append(table.grid)
        self.handbook_entries = entries
        if editing:   # al final también, para no tener que subir en una ficha larga
            holder.append(self._handbook_edit_buttons(load, holder, sections, raw, ident, automatic, entries,
                                                      name_entry, english))
            return
        note = _("Texto leído automáticamente de la página: puede tener errores. La original está debajo.")
        if shown is spanish and not complete:
            note += " " + _("Lo que sigue en inglés es lo que no se repite de una ficha a otra.")
        elif shown is spanish and glossary.pending(sections):
            note += " " + _("Traducción automática: puede no ser fiel.")
        count = len(edits) if shown is spanish else len(fixed)
        if count:
            note += " " + ngettext("Con {count} dato corregido por ti.", "Con {count} datos corregidos por ti.",
                                   count).format(count=count)
        target.append(self._cat_text(note, "dim-label"))

    def _handbook_edit_buttons(self, load: int, holder, sections: list, raw: list, ident: str, automatic: list,
                               entries: dict, name_entry=None, english: bool = False):
        """Guardar, cancelar y quitar tus correcciones. `english`: corriges lo leído del libro; si no, la traducción
        (y el nombre en español)."""
        def close():
            self._handbook_record(load, holder, sections, original=english)

        def save(_button):
            typed = {}
            for name, view in entries.items():
                buffer = view.get_buffer()
                typed[name] = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()
            store = translate.Translations(HANDBOOK_TRANSLATIONS)
            if english:
                store.edit_original(ident, raw, typed)
            else:
                store.edit(ident, sections, automatic, typed)
                if name_entry is not None:
                    store.set_name(ident, name_entry.get_text())
            close()

        def restore(_button):
            store = translate.Translations(HANDBOOK_TRANSLATIONS)
            if english:
                store.forget_original_edits(ident)
            else:
                store.forget_edits(ident)
                store.set_name(ident, "")
            close()
        box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        keep = Gtk.Button(label=_("Guardar cambios"), css_classes=["suggested-action"])
        keep.connect("clicked", save)
        cancel = Gtk.Button(label=_("Cancelar"))
        cancel.connect("clicked", lambda _b: close())
        box.append(keep)
        box.append(cancel)
        store = translate.Translations(HANDBOOK_TRANSLATIONS)
        if store.original_edits(ident) if english else (store.edits(ident) or store.name(ident)):
            undo = Gtk.Button(label=_("Quitar mis correcciones"), tooltip_text=_(
                "Vuelve a lo leído y traducido automáticamente") if not english else _("Vuelve a lo leído del libro"))
            undo.connect("clicked", restore)
            box.append(undo)
        return box

    def _handbook_language(self, load: int, holder, sections: list, original: bool):
        box = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER)
        # la traducción y el libro, que está en inglés; el nombre de cada una, al pasar el ratón
        first = Gtk.ToggleButton(label=FLAGS["es"], active=not original, tooltip_text=_("En español"))
        second = Gtk.ToggleButton(label=FLAGS["us"], active=original, group=first, tooltip_text=_("Original"))
        for button, wanted in ((first, False), (second, True)):
            button.add_css_class("handbook-flag")
            button.connect("clicked", lambda _b, w=wanted: self._handbook_record(load, holder, sections, w))
            box.append(button)
        return box

    # ---- Con qué se traduce ----------------------------------------------------------------
    def _translator_name(self) -> str:
        return "Google" if self.settings.translator == "google" else self.settings.shown_name

    def _translation_job(self, model: str, names=(), failed: set | None = None):
        """`función(carpeta, apartados)` que traduce con lo elegido en Ajustes. Se pide en el hilo de la interfaz y se
        llama desde otro. `names`: lo que Google no debe traducir."""
        if self.settings.translator == "google":
            return lambda _work, wanted: gtranslate.translate(wanted, list(names), failed=failed)
        return lambda work, wanted: translate.translate(list(assistant.AGENT_COMMAND), work, wanted, model)

    def _handbook_translate_button(self, load: int, holder, sections: list, again: bool = False):
        model = self.settings.translate_model or self.settings.assistant_model or PREFERRED_MODEL
        record = translate.Translations.key(sections)
        tip = (_("Envía a Google los datos de esta ficha que siguen en inglés (no las páginas). La traducción se guarda "
                 "en tu equipo") if self.settings.translator == "google" else _(
            "Envía al modelo «{model}» de tu asistente los datos de esta ficha que siguen en inglés (no las páginas). "
            "La traducción se guarda en tu equipo").format(model=model))
        button = self._round_translate_button(tip, again)
        if record in self._handbook_jobs:   # ya está en marcha, aunque hayas salido y vuelto: no se pide dos veces
            return button, self._show_translating(button, self._handbook_jobs, record)

        def go(_button):
            if record in self._handbook_jobs:
                return
            self._handbook_jobs[record] = time.monotonic()
            self._handbook_problems.pop(record, None)
            self._handbook_record(load, holder, sections)
            work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "translate"

            job = self._translation_job(model)

            def run():
                try:
                    found = job(work, sections)
                except translate.TranslationError as error:
                    later(self._handbook_translated, sections, None, str(error))
                else:
                    later(self._handbook_translated, sections, found, "")
            Thread(target=run, daemon=True).start()
        button.connect("clicked", go)
        return button, None

    # ---- Los botones redondos de una ficha ---------------------------------------------------
    def _round_edit_button(self):
        tip = _("Corrige a mano lo que se haya leído mal en el libro o la traducción, y pon el nombre en español")
        return Gtk.Button(icon_name=pick_icon("document-edit-symbolic"), css_classes=["circular", "handbook-edit"],
                          valign=Gtk.Align.CENTER, tooltip_text=_("Editar") + ": " + tip)

    def _round_translate_button(self, detail: str, again: bool = False):
        """`again`: ya está traducido y se pide de nuevo; sustituye a lo anterior si llega bien."""
        wording = _("Volver a traducir con {name}") if again else _("Traducir con {name}")
        title = wording.format(name=self._translator_name())
        return Gtk.Button(icon_name=pick_icon(*TRANSLATE_ICONS), css_classes=["circular", "handbook-edit"],
                          valign=Gtk.Align.CENTER, tooltip_text=f"{title}: {detail}")

    def _show_translating(self, button, jobs: dict, job: str):
        """El botón, apagado y girando; devuelve el rótulo con el tiempo que lleva, para ponerlo debajo: tarda, y así
        se ve que sigue en marcha."""
        name = self._translator_name()
        caption = Gtk.Label(wrap=True, max_width_chars=34, justify=Gtk.Justification.CENTER, css_classes=["dim-label"])
        button.set_child(Gtk.Spinner(spinning=True))
        button.set_sensitive(False)
        button.set_tooltip_text(_("Puede tardar varios minutos, según el modelo. Puedes seguir usando la aplicación: la "
                                  "traducción se guardará aunque salgas de la ficha."))

        def tick() -> bool:
            if job not in jobs:
                return False
            minutes, seconds = divmod(int(time.monotonic() - jobs[job]), 60)
            caption.set_text(_("{name} está traduciendo… {time}").format(name=name, time=f"{minutes}:{seconds:02}"))
            return caption.get_parent() is not None
        tick()
        GLib.timeout_add_seconds(1, tick)
        return caption

    def _handbook_translated(self, sections: list, found: list | None, problem: str):
        record = translate.Translations.key(sections)
        self._handbook_jobs.pop(record, None)
        if found is None:
            self._handbook_problems[record] = problem
        else:
            translate.Translations(HANDBOOK_TRANSLATIONS).store(sections, found)   # aunque ya mires otra cosa
        view = self._handbook_view
        # mientras editas no se redibuja: se perdería lo que estés escribiendo
        if view is not None and view[1] is not self._handbook_editing and translate.Translations.key(view[2]) == record:
            self._handbook_record(*view)

    def _handbook_pages(self, load: int, holder, path: str, name: str, images: list | None):
        if load != self._cat_load:
            return   # el panel ya enseña otra cosa
        while (child := holder.get_first_child()) is not None:
            holder.remove(child)
        if images is None:   # una ficha sin lámina: los selectores ocupan su sitio
            holder.set_visible(False)
            return
        if not images:
            holder.append(Gtk.Label(label=_("No se pudieron leer sus páginas: ¿se ha movido el archivo?"), xalign=0,
                                    wrap=True))
        group = [(page, upright) for _texture_, page, upright in images]
        for number, (texture, page, upright) in enumerate(images):
            holder.append(zoom_button(Sheet(texture), _("Ver la página en grande"),
                                      lambda n=number: self._handbook_large(path, group, n, handbook.display_name(name))))

    def _handbook_other(self, character: str, queries: list[str]):
        box = self._cat_character_box()
        self.cat_scroll.set_child(box)
        self._handbook_picker(box, character, queries)

    def _handbook_picker(self, box, character: str, queries: list[str]):
        """Sin coincidencia segura (el libro está en inglés): se busca y se elige a mano, y queda recordado."""
        self.handbook_search = self._name_picker(
            box, self._handbook(), _("Elige la ficha de «{name}» en tu Manual (está en inglés). Tu elección se "
                                     "recordará.").format(name=character), queries,
            lambda name: self._handbook_chosen(character, name))

    def _name_picker(self, box, index, intro: str, queries: list[str], pick):
        """Un buscador de nombres de `index`; `pick(nombre)` al elegir uno. Devuelve el campo de búsqueda."""
        box.append(self._cat_text(intro))
        search = Gtk.SearchEntry(placeholder_text=_("Nombre en inglés"))
        results = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(search)
        box.append(results)

        def fill(text: str, fallback: list[str] = ()):
            while (child := results.get_first_child()) is not None:
                results.remove(child)
            names = index.suggest(text) or list(fallback)
            spanish = index.spanish_names()
            shown = {entry.name: spanish(volume, entry) for volume, entry in index.named(names)}
            for name in names:
                button = self._wrapped_button(" · ".join([handbook.display_name(name), *shown.get(name, [])]))
                button.connect("clicked", lambda _b, n=name: pick(n))
                results.append(button)
            if not names and text.strip():
                results.append(self._cat_text(_("No hay ninguna ficha con ese nombre."), "dim-label"))
        search.connect("search-changed", lambda entry: fill(entry.get_text()))
        self.name_search = search
        fill(queries[0], [name for query in queries[1:] for name in index.suggest(query)])
        return search

    def _handbook_chosen(self, character: str, name: str):
        self._handbook().choose(handbook.query_names(character)[0] if handbook.query_names(character) else character,
                                name)
        self._cat_show_handbook([name])

    # ---- La página en grande -----------------------------------------------------------------
    def _handbook_large(self, path: str, pages: list, first: int, title: str, read=None):
        """En su ventana, juntas y una debajo de otra, las `pages` (página, si va girada) de un mismo grupo: la lámina
        por un lado y las de datos por otro. `first`: la que se pulsó."""
        render = read or handbook.page_image

        def load():
            found = []
            for page, upright in pages:
                if (image := render(path, page, upright)) is not None:
                    found.append(_texture(image, LARGE_SIDE))
            return found
        self.page_viewer = PageViewer(self, title, self._screen_room(), load, first)
