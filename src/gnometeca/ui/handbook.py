"""Tu Official Handbook: elegirlo en Ajustes y su pestaña en las fichas de personaje, con las páginas tal cual."""
import io
import re
import time
from pathlib import Path
from threading import Thread

import gi

from .. import assistant, glossary, gtranslate, handbook, levels, reflist, textlayout, translate
from ..i18n import _, ngettext, spanish_interface
from ..naming import FLAGS
from ..settings import HANDBOOK_INDEX, HANDBOOK_TRANSLATIONS, RECORDS_DB
from . import confirm, layoutbar
from .constants import GCD_SITE, HANDBOOK_ICONS, TRANSLATE_ICONS
from .pageviewer import PageViewer, zoom_button
from .recordlayout import RecordLayout
from .replacebar import ReplaceRow, replace_in
from .uatu import PREFERRED_MODEL
from .widgets import Gdk, Gio, GLib, Gtk, Pango, icon_button, later, pick_icon, release_focus

gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Graphene, Gsk

PANEL_SIDE = 420     # lo que ocupa como mucho cada página en el panel: debajo tienen que verse los datos
SHARP_SIDE = 1260    # y con cuánto detalle se cargan, para que se vean nítidas en pantallas escaladas
LARGE_SIDE = 3200
STACKED = 90         # un dato más largo que esto va bajo su etiqueta


def _texture_bytes(image, side: int) -> bytes:
    """La imagen reducida y codificada: lo que de verdad tarda. Esto sí vale hacerlo desde un hilo aparte; lo que
    no vale es construir la textura de GTK ahí (no es seguro fuera del hilo principal, y puede colgar el
    renderizador: issue #45, visto al guardar en el Taller)."""
    image = image.copy()
    image.thumbnail((side, side))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def _texture_from_bytes(data: bytes):
    """La textura de GTK a partir de lo que dio `_texture_bytes`: solo desde el hilo principal."""
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))


def _texture(image, side: int):
    """Atajo cuando ya se está en el hilo principal: decodifica y construye la textura de un tirón."""
    return _texture_from_bytes(_texture_bytes(image, side))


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


def _rung_row(scale: str, paint_in: list, pick=None) -> Gtk.Box:
    """Los escalones de una escala (pulsables con `pick(escalón)`), que quedan en `paint_in`."""
    rungs, names = Gtk.Box(spacing=2, homogeneous=True), rung_names(scale)
    for at, name in enumerate(names):
        tip = _("{number} de {total}: {name}").format(number=at + 1, total=len(names), name=name)
        if pick is None:
            rung = Gtk.Box(css_classes=["rung"], height_request=9, hexpand=True, tooltip_text=tip)
        else:
            rung = Gtk.Button(css_classes=["rung"], hexpand=True, tooltip_text=tip)
            rung.set_cursor_from_name("pointer")
            rung.connect("clicked", lambda _b, number=at: pick(number))
        paint_in.append(rung)
        rungs.append(rung)
    return rungs


def _paint(rungs: list, solid: int | None, here: int | None, striped=(), unknown=()):
    """`solid`: pintados hasta ese; `here`: el marcado; `striped`: los que añade una variante; `unknown`: sin saber."""
    for at, rung in enumerate(rungs):
        plain = at not in striped and at not in unknown
        for style, on in ((f"rank-{at + 1}", plain and solid is not None and at <= solid), ("rung-here", at == here),
                          ("rung-variant", at in striped), ("rung-unknown", at in unknown)):
            (rung.add_css_class if on else rung.remove_css_class)(style)


def ladder(text: str | None, scale: str, step: int | None, regenerates: bool = False, pick=None, variants=(),
           unknown: bool = False, guess: bool = False, doubtable: bool = False, doubted=(), renewable: bool = False):
    """La celda de un nivel: lo que dice el libro y, debajo, su escala con los escalones hasta el suyo pintados; lo que
    añade cada variante va rayado, y lo que no se revela, en gris con «?». La leyenda numerada, con sus colores, se abre en un
    cuadro flotante con su ⓘ (o pulsando la escala). Con `pick`, los escalones se pulsan: `pick(escalón)` devuelve el que queda marcado. `text` None:
    solo la escala, para ponerla debajo de un campo que se edita. `variants`: (situación, escalón). Con `doubtable`,
    una casilla (`cell.doubt`) para decir que el nivel es solo posible. `doubted`: las situaciones cuyo nivel lo es.
    Con `renewable`, otra (`cell.renewal`) para decir que además se regenera."""
    cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True, css_classes=["meta-cell"])
    if text is not None:
        cell.append(Gtk.Label(label=text + (" ↻" if regenerates else ""), xalign=0, wrap=True, selectable=True,
                              max_width_chars=30,
                              tooltip_text=_("↻: además del nivel, se regenera") if regenerates else None))
    names, steps = rung_names(scale), []
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=6, margin_bottom=6, margin_start=6,
                   margin_end=6)
    legend = []
    for at in range(len(names)):
        legend.append(Gtk.Label(xalign=0, css_classes=["meta-cell", "rank-key", f"rank-{at + 1}"]))
        rows.append(legend[at])
    if regenerates or renewable:
        rows.append(Gtk.Label(label=_("↻: además del nivel, se regenera"), xalign=0, margin_top=4,
                              css_classes=["dim-label"]))
    cell.legend = legend
    popover = cell.popover = Gtk.Popover(child=Gtk.ScrolledWindow(
        child=rows, propagate_natural_height=True, propagate_natural_width=True, max_content_height=460,
        hscrollbar_policy=Gtk.PolicyType.NEVER))
    info = Gtk.MenuButton(icon_name=pick_icon("help-about-symbolic", "dialog-information-symbolic"), popover=popover,
                          valign=Gtk.Align.CENTER, css_classes=["flat", "ladder-info"],
                          tooltip_text=_("Los niveles de esta escala"))
    caption = cell.caption = Gtk.Label(xalign=0, wrap=True, max_width_chars=30, css_classes=["rank-caption"])
    state = {"step": step, "unknown": unknown, "guess": guess}
    lit: set[str] = set()

    def paint():
        current = state["step"]
        doubt = state["guess"] and current is not None
        active = [at for name, at in variants if name in lit]
        top = max(active) if active else current
        striped = set()
        for name, at in variants:
            if name not in lit:
                striped |= set(range(current + 1, at + 1)) if current is not None and at > current else {at}
        grey = set(range(len(names))) if state["unknown"] else {current} if doubt else set()
        maybe = {at for name, at in variants if name in doubted and name not in lit}
        striped -= maybe
        grey |= maybe
        _paint(steps, None if state["unknown"] else top, top if active else current, striped - set(range((top or -1) + 1)),
               grey)
        escape = GLib.markup_escape_text
        for at, name in enumerate(names):
            line = escape(f"{at + 1} · {name}")
            for situation, found in variants:
                if found == at:
                    line += escape(f"  ▨ {situation}")
            legend[at].set_markup(f"<b>{line}  ◀</b>" if at == current else line)
        lines = []
        if state["unknown"]:
            lines.append(escape("? " + _("No revelado")))
        elif doubt:
            lines.append(escape("? " + _("Posiblemente: {name}").format(name=names[current])))
        for name, at in variants:
            said = _("Posiblemente: {name}").format(name=names[at]) if name in doubted else names[at]
            line = escape(f"▨ {name}: {said}")
            lines.append(f"<b>{line}</b>" if name in lit else line)
        caption.set_markup("\n".join(lines))
        caption.set_visible(bool(lines))

    def chosen(number: int):
        state.update(step=pick(number), unknown=False)
        if not doubtable:   # sin casilla, elegir un escalón lo da por seguro
            state["guess"] = False
        if state["step"] is None:   # vuelve a lo del libro
            state.update(unknown=unknown, step=step)
            if not doubtable:
                state["guess"] = guess
        paint()

    def light(name: str, on: bool):
        (lit.add if on else lit.discard)(name)
        paint()
    cell.light = light
    cell.rungs = _rung_row(scale, steps, chosen if pick is not None else None)
    if pick is None:
        cell.rungs.set_cursor_from_name("pointer")
        click = Gtk.GestureClick()
        click.connect("released", lambda *_a: info.popup())
        cell.rungs.add_controller(click)
    paint()
    cell.rungs.set_hexpand(True)
    cell.rungs.set_valign(Gtk.Align.CENTER)
    scale_row = Gtk.Box(spacing=4)
    scale_row.append(cell.rungs)
    scale_row.append(info)
    cell.append(scale_row)
    if doubtable:
        cell.doubt = Gtk.CheckButton(label=_("Solo posible"), active=guess,
                                     tooltip_text=_("El nivel no es seguro: se pinta en gris como «Posiblemente»"))

        def doubted(check):
            state["guess"] = check.get_active()
            paint()
        cell.doubt.connect("toggled", doubted)
        cell.append(cell.doubt)
    if renewable:
        cell.renewal = Gtk.CheckButton(label=_("Se regenera ↻"), active=regenerates,
                                       tooltip_text=_("↻: además del nivel, se regenera"))
        cell.append(cell.renewal)
    cell.append(caption)
    return cell


# los apartados del libro que van en la segunda columna; el resto, en la primera
SECOND_COLUMN = ("Powers and abilities", "Paraphernalia", "Bibliography")


class VariantEditor(Gtk.Box):
    """Las variantes de un nivel mientras editas: la situación y su escalón en cada una."""

    def __init__(self, scale: str, rows, english: dict | None = None, doubted=()):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.scale, self.rows, self.known = scale, [], english or {}
        self.maybe = set(doubted)
        self.add = Gtk.Button(label=_("+ Variante"), halign=Gtk.Align.START,
                              tooltip_text=_("Otro nivel para una situación concreta, como las noches de luna llena"))
        self.add.connect("clicked", lambda _b: self._row("", None))
        self.append(self.add)
        for name, step in rows:
            self._row(name, step)

    def _row(self, name: str, step: int | None):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        top = Gtk.Box(spacing=4)
        entry = Gtk.Entry(text=name, hexpand=True, width_chars=12, placeholder_text=_("Situación"))
        remove = Gtk.Button(icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), css_classes=["flat"],
                            tooltip_text=_("Quitar esta variante"))
        other = Gtk.Entry(text=self.known.get(name, ""), width_chars=12, placeholder_text=_("En inglés (opcional)"),
                          tooltip_text=_("Cómo se llama esta variante con la bandera 🇺🇸"))
        doubt = Gtk.CheckButton(label=_("Solo posible"), active=name in self.maybe,
                                tooltip_text=_("El nivel no es seguro: se pinta en gris como «Posiblemente»"))
        row = {"entry": entry, "english": other, "step": step, "box": box, "rungs": [], "doubt": doubt}
        remove.connect("clicked", lambda _b: (self.rows.remove(row), self.remove(box)))
        top.append(entry)
        top.append(remove)

        def paint(*_args):
            current = row["step"]
            _paint(row["rungs"], current, current, unknown={current} if doubt.get_active() else ())

        def pick(number: int):
            row["step"] = number
            paint()
        rungs = _rung_row(self.scale, row["rungs"], pick)
        doubt.connect("toggled", paint)
        paint()
        box.append(top)
        box.append(other)
        box.append(rungs)
        box.append(doubt)
        self.rows.append(row)
        self.insert_child_after(box, self.add.get_prev_sibling())

    def doubted(self) -> set[str]:
        """Las situaciones cuyo nivel has marcado como solo posible."""
        return {row["entry"].get_text().strip() for row in self.rows
                if row["doubt"].get_active() and row["entry"].get_text().strip() and row["step"] is not None}

    def english(self) -> dict[str, str]:
        """Situación -> cómo la has llamado en inglés."""
        return {row["entry"].get_text().strip(): row["english"].get_text().strip() for row in self.rows
                if row["entry"].get_text().strip() and row["english"].get_text().strip()}

    def value(self) -> list[tuple[str, int]]:
        """Las que tienen situación y escalón."""
        return [(row["entry"].get_text().strip(), row["step"]) for row in self.rows
                if row["entry"].get_text().strip() and row["step"] is not None]


class Sheet(Gtk.Widget):
    """Una página en pequeño, siempre del mismo tamaño por ancho que sea el panel, dibujada con todo el detalle que
    tiene. En grande se ve en su ventana, al pulsarla. Con `fill`, ocupa siempre todo `room`: la imagen se amplía o se
    reduce hasta llenarlo por su lado largo, sin deformarse, y va centrada."""

    def __init__(self, texture, room: tuple[int, int] | None = None, fill: bool = False):
        super().__init__(halign=Gtk.Align.CENTER)
        self.texture = texture
        wide, tall = texture.get_width(), texture.get_height()
        across, down = room or (PANEL_SIDE, PANEL_SIDE)
        factor = min(across / wide, down / tall, *(() if fill else (1.0,)))
        self.size = (round(wide * factor), round(tall * factor))
        self.room = (across, down) if fill else self.size

    def do_measure(self, orientation, _for_size):
        side = self.room[0 if orientation == Gtk.Orientation.HORIZONTAL else 1]
        return side, side, -1, -1

    def do_snapshot(self, snapshot):
        across, down = self.get_width() / self.room[0], self.get_height() / self.room[1]
        wide, tall = self.size[0] * across, self.size[1] * down
        area = Graphene.Rect().init((self.get_width() - wide) / 2, (self.get_height() - tall) / 2, wide, tall)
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
            self._cat_set_content(box)
            if not names and self._handbook().without(queries):
                self._without_record(box, character, self._handbook(), queries, self._cat_show_handbook)
            else:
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
        box.append(self._other_character(lambda: self._handbook_other(character, queries)))
        self._cat_set_content(box)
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
                            # solo lo decodificado, nunca la textura: se construye en el hilo principal
                            # (`_handbook_pages`), no aquí
                            images.append((_texture_bytes(image, SHARP_SIDE), page, upright))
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
        long_texts: list = []   # los que enseña seguidos: se pueden repartir
        kept = layoutbar.kept()
        idents = iter(translate.fields(sections))
        picked = store.levels(ident) if ident else {}
        own = store.variants(ident) if ident else {}
        doubts = store.doubts(ident) if ident else {}
        checks: dict[str, tuple] = {}   # dato -> (su casilla «Solo posible», si el libro ya lo dudaba)
        in_english = store.variant_names(ident) if ident else {}
        renewals = store.renewals(ident) if ident else {}
        renewal_checks: dict[str, tuple] = {}   # dato -> (su casilla «Se regenera», si el libro ya lo decía)
        editors: dict[str, tuple] = {}   # dato -> (sus variantes en el editor, las del libro)
        ladders: list[tuple] = []        # (celda, sus situaciones)
        english = original or spanish is None   # lo que se corrige: el inglés del libro o la traducción
        name_entry = None
        if editing and not english:   # el nombre del personaje, en español
            name_entry = Gtk.Entry(text=store.name(ident), hexpand=True, placeholder_text=_("Nombre en español"))
        changes = (picked, own, editors, doubts, checks, renewals, renewal_checks)
        buttons = (self._handbook_edit_buttons(load, holder, sections, raw, ident, automatic, entries, name_entry,
                                               english, changes) if editing else None)
        if buttons is not None:
            holder.append(buttons)
        if name_entry is not None:
            row = Gtk.Box(spacing=8)
            row.append(Gtk.Label(label=_("Nombre en español"), xalign=0))
            row.append(name_entry)
            holder.append(row)
        replacing = None
        if editing:   # se pone aquí y se rellena al final, cuando ya están las casillas
            replacing = self.handbook_replace = self._handbook_replace_row(
                ident, "" if english or not ident else store.name(ident), entries, editors)
            holder.append(replacing)
        # cada apartado, siempre en su columna (solo se ven a la par en ancho): así «Poderes y habilidades» encabeza
        # la segunda, midan lo que midan los demás. Estrecho y al editar, todo seguido
        split = second is not None and not editing
        for at, section in enumerate(shown):
            target = second if split and sections[at].title in SECOND_COLUMN else holder
            folds = sections[at].title == "Bibliography" and not editing
            table = self._cat_table("" if folds else section.title)
            for row, (label, value) in enumerate(section.fields):
                # el nivel se lee del inglés, se vea en el idioma que se vea
                original_label, original_value = sections[at].fields[row]
                key = next(idents)
                read = levels.parse(original_label, original_value)
                variants = list(read.variants) if read else []
                if variants and shown is spanish and (names := levels.situations(value, len(variants))):
                    variants = [(name, step) for name, (_english, step) in zip(names, variants, strict=True)]
                automatic_variants = [(name[:1].upper() + name[1:], step) for name, step in variants]
                variants = own.get(key, automatic_variants)
                maybe = {name for name, _step in variants if doubts.get(f"{key}\t{name}")}
                if not editing and shown is sections and key in own:   # con la bandera del original, sus nombres en inglés
                    variants = [(in_english.get(name, name), step) for name, step in variants]
                    maybe = {in_english.get(name, name) for name in maybe}
                mine = levels.chosen_step(original_label, picked.get(key))
                said = bool(read and read.regenerates)
                renews = renewals.get(key, said)
                if editing:
                    cell = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, hexpand=True, top_margin=4,
                                        bottom_margin=4, left_margin=8, right_margin=8, accepts_tab=False,
                                        css_classes=["meta-cell", "meta-edit"])
                    cell.get_buffer().set_text(value)
                    entries[key] = cell
                    if scale := levels.LABELS.get(original_label) if ident else None:
                        field, cell = cell, Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
                        cell.append(field)
                        step = read.step if read else None
                        guessed = bool(read and read.guess)
                        scaled = ladder(None, scale, mine[1] if mine else step,
                                        pick=self._level_pick(picked, key, step),
                                        unknown=bool(read and read.unknown and not mine),
                                        guess=doubts.get(key, guessed and not mine), doubtable=True,
                                        regenerates=renews, renewable=scale == "durability")
                        checks[key] = (scaled.doubt, guessed)
                        if scale == "durability":
                            renewal_checks[key] = (scaled.renewal, said)
                        cell.append(scaled)
                        editors[key] = (VariantEditor(scale, variants, in_english, maybe), automatic_variants)
                        cell.append(editors[key][0])
                elif mine is not None or read is not None or (
                        (variants or renewals.get(key)) and original_label in levels.LABELS):
                    scale = levels.LABELS[original_label]
                    step = mine[1] if mine else read.step if read else None
                    if mine and read and not (read.variants or read.unknown or read.guess):
                        # el texto era solo el nivel: dice el que has elegido
                        value = (rung_names(scale)[step] if shown is spanish else
                                 levels.SCALES[scale][step].capitalize())
                    cell = ladder(value, scale, step, renews, variants=variants, doubted=maybe,
                                  unknown=bool(read and read.unknown and not mine),
                                  guess=doubts.get(key, bool(read and read.guess and not mine)))
                    if variants:
                        ladders.append((cell, [name for name, _step in variants]))
                else:
                    cell = self._cat_value(value)
                    if found := reflist.split(value):
                        cell.set_markup(_appearances(*found))
                    else:
                        with textlayout.using(layoutbar.lookup(self, kept), long_texts):
                            if marked := layoutbar.laid(value):
                                cell.set_markup(marked)
                if len(value) > STACKED:   # un texto largo, a todo el ancho
                    table.stacked(label, cell)
                else:
                    table.row(label, cell, wrap_label=True)
            target.append(self._handbook_fold(section.title, table.grid) if folds else table.grid)
        self.handbook_entries, self.handbook_variants = entries, editors
        if not editing and long_texts:
            def seen():
                if load == self._cat_load and self._handbook_editing is not holder:
                    self._handbook_record(load, holder, sections, original)
            icons, below = layoutbar.controls(self, self, list(dict.fromkeys(long_texts)), kept, seen)
            after = edit
            for made in icons:
                bar.insert_child_after(made, after)
                after = made
            if below is not None:
                above.append(below)
        self._situation_buttons(ladders)
        if editing:   # al final también, para no tener que subir en una ficha larga
            holder.append(self._handbook_edit_buttons(load, holder, sections, raw, ident, automatic, entries,
                                                      name_entry, english, changes))
            return
        note = _("Texto leído automáticamente de la página: puede tener errores. La original está debajo.")
        if shown is spanish and not complete:
            note += " " + _("Lo que sigue en inglés es lo que no se repite de una ficha a otra.")
        elif shown is spanish and glossary.pending(sections):
            note += " " + _("Traducción automática: puede no ser fiel.")
        count = len(set(edits if shown is spanish else fixed) | set(picked) | set(own) | set(renewals)
                    | {key.split("\t")[0] for key in doubts})
        if count:
            note += " " + ngettext("Con {count} dato corregido por ti.", "Con {count} datos corregidos por ti.",
                                   count).format(count=count)
        (second if split else holder).append(self._cat_text(note, "dim-label"))

    @staticmethod
    def _handbook_replace_row(ident: str, spanish: str, entries: dict, editors: dict):
        """«Sustituir en todo» en los datos y las variantes; viene con el nombre en inglés y el tuyo en español."""
        book = re.sub(r"\s+[IVXL]+$", "", ident.rsplit(":", 1)[0]).title() if spanish else ""

        def apply(old: str, new: str) -> str:
            variants = [row["entry"] for editor, _read in editors.values() for row in editor.rows]
            total = replace_in([*entries.values(), *variants], old, new)
            return _("Cambiado {count} veces. Se guarda con «Guardar cambios».").format(count=total)
        return ReplaceRow(book, spanish, apply, _(
            "Cambia las palabras enteras, sin distinguir mayúsculas, en todos los datos y variantes de abajo"))

    def _handbook_fold(self, title: str, child):
        """La bibliografía, plegada: es lo largo que menos se consulta. Se recuerda si la dejas abierta."""
        key = "handbook:Bibliography"
        fold = Gtk.Expander(label=title, child=child, expanded=self.settings.record_folds.get(key, False))

        def toggled(expander, _property):
            self.settings.record_folds[key] = expander.get_expanded()
            self.settings.save()
        fold.connect("notify::expanded", toggled)
        return fold

    @staticmethod
    def _situation_buttons(ladders: list):
        """Bajo cada escalera, un botón por variante suya. Una misma situación se activa a la vez en todas."""
        buttons: dict[str, list] = {}

        def toggled(button, wanted):
            on = button.get_active()
            for cell, found in ladders:
                if wanted in found:
                    cell.light(wanted, on)
            for other in buttons[wanted]:
                if other.get_active() != on:
                    other.set_active(on)
        for cell, found in ladders:
            for name in dict.fromkeys(found):
                toggle = Gtk.ToggleButton(label=name, halign=Gtk.Align.START,
                                          tooltip_text=_("Ver los niveles en esta situación"))
                toggle.connect("toggled", toggled, name)
                buttons.setdefault(name, []).append(toggle)
                cell.append(toggle)

    @staticmethod
    def _level_pick(picked: dict, key: str, read: int | None):
        """Al pulsar un escalón: lo anota en `picked` (volver a pulsar el elegido, o el del libro, lo olvida)."""
        def pick(step: int) -> int | None:
            if step == read or picked.get(key) == step:
                picked.pop(key, None)
            else:
                picked[key] = step
            return picked.get(key, read)
        return pick

    def _handbook_edit_buttons(self, load: int, holder, sections: list, raw: list, ident: str, automatic: list,
                               entries: dict, name_entry=None, english: bool = False, changes: tuple | None = None):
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
            if ident and changes is not None:
                picked, own, editors, doubts, checks, renewals, renewal_checks = changes
                store.set_levels(ident, picked)
                for key, (check, said) in renewal_checks.items():
                    if check.get_active() == said:
                        renewals.pop(key, None)
                    else:
                        renewals[key] = check.get_active()
                store.set_renewals(ident, renewals)
                for key, (check, guessed) in checks.items():
                    if check.get_active() == (guessed and key not in picked):   # lo que saldría sin decir nada
                        doubts.pop(key, None)
                    else:
                        doubts[key] = check.get_active()
                for key, (editor, _read) in editors.items():
                    for gone in [found for found in doubts if found.startswith(f"{key}\t")]:
                        del doubts[gone]
                    doubts.update({f"{key}\t{name}": True for name in editor.doubted()})
                store.set_doubts(ident, doubts)
                for key, (editor, read) in editors.items():
                    typed_variants = editor.value()
                    if typed_variants == read:
                        own.pop(key, None)
                    else:
                        own[key] = typed_variants
                store.set_variants(ident, own)
                shown_names = {name for editor, _read in editors.values() for name, _step in editor.value()}
                kept = {name: said for name, said in store.variant_names(ident).items() if name not in shown_names}
                for editor, _read in editors.values():
                    kept.update(editor.english())
                store.set_variant_names(ident, kept)
            if english:
                store.edit_original(ident, raw, typed)
            else:
                store.edit(ident, sections, automatic, typed)
                if name_entry is not None:
                    store.set_name(ident, name_entry.get_text())
            close()

        def restore():
            store = translate.Translations(HANDBOOK_TRANSLATIONS)
            store.set_levels(ident, {})
            store.set_doubts(ident, {})
            store.set_renewals(ident, {})
            store.set_variants(ident, {})
            store.set_variant_names(ident, {})
            store.forget_original_edits(ident)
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
        texts = len(store.original_edits(ident)) + len(store.edits(ident))
        marked, others = len(store.levels(ident)), len(store.variants(ident))
        lost = []
        if texts:
            lost.append(ngettext("{count} texto corregido", "{count} textos corregidos", texts).format(count=texts))
        if store.name(ident):
            lost.append(_("el nombre en español"))
        if marked:
            lost.append(ngettext("{count} nivel elegido", "{count} niveles elegidos", marked).format(count=marked))
        if doubted := len(store.doubts(ident)):
            lost.append(ngettext("{count} marca «Solo posible»", "{count} marcas «Solo posible»",
                                   doubted).format(count=doubted))
        if renewed := len(store.renewals(ident)):
            lost.append(ngettext("{count} marca «Se regenera»", "{count} marcas «Se regenera»",
                                 renewed).format(count=renewed))
        if others:
            lost.append(ngettext("las variantes de {count} dato", "las variantes de {count} datos", others).format(
                count=others))
        if lost:
            detail = _("Se borrará de esta ficha, en los dos idiomas: {what}.").format(what=", ".join(lost))
            box.append(confirm.reset_button(lambda: confirm.ask(box, detail, restore)))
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
        group = [(page, upright) for _data, page, upright in images]
        for number, (data, page, upright) in enumerate(images):
            holder.append(zoom_button(Sheet(_texture_from_bytes(data)), _("Ver la página en grande"),
                                      lambda n=number: self._handbook_large(path, group, n, handbook.display_name(name))))

    def _handbook_other(self, character: str, queries: list[str]):
        box = self._cat_character_box()
        self._cat_set_content(box)
        self._handbook_picker(box, character, queries)

    def _handbook_picker(self, box, character: str, queries: list[str]):
        """Sin coincidencia segura (el libro está en inglés): se busca y se elige a mano, y queda recordado."""
        self.handbook_search = self._name_picker(
            box, self._handbook(), _("Elige la ficha de «{name}» en tu Manual (está en inglés). Tu elección se "
                                     "recordará.").format(name=character), queries,
            lambda name: self._handbook_chosen(character, name))
        self._none_button(box, self._handbook(), character, self._cat_show_handbook)

    def _none_button(self, box, index, character: str, redraw):
        """Al pie del buscador: dar al personaje por «sin ficha»."""
        button = Gtk.Button(label=_("Marcar como «Sin ficha»"), halign=Gtk.Align.START, margin_top=6, tooltip_text=_(
            "Para quien no sale en tus libros: no se vuelve a buscar ni a proponer otra. Se puede quitar"))

        def mark(_button):
            index.choose_none((handbook.query_names(character) or [character])[0])
            redraw()
        button.connect("clicked", mark)
        self.no_record_button = button
        box.append(button)

    def _without_record(self, box, character: str, index, queries: list[str], redraw):
        box.append(self._cat_text(_("Sin ficha: has marcado que «{name}» no sale en estos libros.").format(
            name=character)))
        button = Gtk.Button(label=_("Quitar la marca y buscar"), halign=Gtk.Align.START)

        def unmark(_button):
            index.forget(queries)
            redraw()
        button.connect("clicked", unmark)
        self.unmark_button = button
        box.append(button)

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
            # desde el hilo de `PageViewer`: solo lo decodificado, la textura la construye él al volver al
            # hilo principal (issue #45)
            found = []
            for page, upright in pages:
                if (image := render(path, page, upright)) is not None:
                    found.append(_texture_bytes(image, LARGE_SIDE))
            return found
        self.page_viewer = PageViewer(self, title, self._screen_room(), load, first)
