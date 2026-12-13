"""El taller de fichas: repasar y corregir a mano las fichas del juego de rol de TSR, con las páginas al lado, un panel
por personaje, las dos versiones (inglés y español) y tus imágenes. Lo que guardas se inserta en cada ficha de
`rpg.json`, el índice de tus libros, y Gnometeca lo enseña en vez de lo leído."""
import copy
import io
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock, Thread

from .. import (
    __version__,
    assistant,
    boosts,
    gtranslate,
    handbook,
    rpg,
    rpgfixes,
    rpgforms,
    rpgimages,
    translate,
    versions,
)
from .. import backup as backup_module
from .. import rpgrecord as r
from .. import rpgworkshop as model
from ..gcd import fold
from ..i18n import _, spanish_interface
from ..naming import FLAGS
from ..settings import RECORDS_DB, RPG_INDEX, RPG_TRANSLATIONS, Settings
from . import confirm
from .constants import TRANSLATE_ICONS
from .pageviewer import PagesArea, PageViewer, zoom_bar
from .replacebar import ReplaceRow, replace_in
from .rpgchart import RankChart
from .rpgmedia import DETAIL, IMAGE_ROOM, accept_drop, image_bytes_from, image_filters, texture_from
from .rpgrecordview import (
    BlockElements,
    ElementStore,
    ability_names,
    background_names,
    chart_with_scale,
)
from .uatu import PREFERRED_MODEL
from .viewer import ViewerMixin
from .widgets import Gdk, Gio, GLib, Gtk, Pango, later, pick_icon


def marks() -> dict[str, str]:
    return {"A": _("no se muestra"), "B": _("no se lee nada"), "C": _("sin características"),
            "D": _("en «Revisar»"), "U": _("sin cifra fija"), "OK": "", "": ""}


def filters() -> tuple[str, ...]:
    return (_("Todas"), _("Con problemas"), _("Sin revisar"), _("Revisadas"), _("Con cambios guardados"))


def clear(box):
    while (child := box.get_first_child()) is not None:
        box.remove(child)


def button(text: str, action, tip: str = "", **properties):
    made = Gtk.Button(label=text, tooltip_text=tip or None, **properties)
    made.connect("clicked", lambda _b: action())
    return made


def scrolled(child):
    area = Gtk.ScrolledWindow(vexpand=True, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
    area.set_child(child)
    return area


def column(**properties):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, **properties)


def both(english, spanish):
    """Un dato en las dos versiones, una sobre otra con su bandera: caben a cualquier ancho."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
    for flag, widget in ((FLAGS["us"], english), (FLAGS["es"], spanish)):
        line = Gtk.Box(spacing=6)
        line.append(Gtk.Label(label=flag, valign=Gtk.Align.START))
        line.append(widget)
        box.append(line)
    spanish.add_css_class("taller-es")
    return box


def wheel_scrolls(widget):
    """La rueda sobre un deslizador mueve la página, no su valor: si no, al bajar se cambiarían sin querer."""
    wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                      propagation_phase=Gtk.PropagationPhase.CAPTURE)

    def scroll(_controller, _dx, dy):
        area = widget.get_ancestor(Gtk.ScrolledWindow)
        if area is not None:
            adjustment = area.get_vadjustment()
            adjustment.set_value(adjustment.get_value() + dy * 50)
        return True
    wheel.connect("scroll", scroll)
    widget.add_controller(wheel)


def tab_label(text: str, limit: int):
    label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=limit)
    name_tab(label, text, limit)
    return label


def name_tab(label, text: str, limit: int):
    """Sin un mínimo, en una pestaña que se puede desplazar el nombre se queda en «…»."""
    label.set_text(text)
    label.set_width_chars(min(len(text), limit))
    label.set_tooltip_text(text)


class TextBox(Gtk.TextView):
    def __init__(self, text: str):
        super().__init__(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, hexpand=True, top_margin=4,
                         bottom_margin=4, left_margin=6, right_margin=6, css_classes=["meta-edit"])
        self.get_buffer().set_text(text)

    @property
    def text(self) -> str:
        buffer = self.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()


class ImageSlot(Gtk.Box):
    """Tu imagen para un personaje o una de sus formas. Se guarda con la ficha. Del mismo tamaño que en la ficha, y
    con los mismos iconos de acción: solo aquí se edita (en la ficha, solo se ve y se puede ampliar)."""

    def __init__(self, workshop, name: str, fallback: str = ""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.START)
        self.workshop, self.name_of_image, self.fallback = workshop, name, fallback
        self.image_button = Gtk.Button(css_classes=["media-card"], halign=Gtk.Align.CENTER)
        self.image_button.connect("clicked", lambda _b: self._open_image())
        self.append(self.image_button)
        self.actions = Gtk.Box(spacing=2, halign=Gtk.Align.CENTER)

        def icon(names, tip, action):
            made = Gtk.Button(icon_name=pick_icon(*names), css_classes=["flat"], tooltip_text=tip)
            made.connect("clicked", lambda _b: action())
            self.actions.append(made)
            return made
        self.change = icon(("insert-image-symbolic", "document-open-symbolic"), _("Elegir imagen…"), self.choose)
        self.extract = icon(("image-crop-symbolic", "edit-cut-symbolic", "camera-photo-symbolic"),
                            _("Extraer del PDF: arrastras un rectángulo sobre la figura, en sus páginas"),
                            self._extract)
        self.recut = icon(("applications-graphics-symbolic", "edit-select-all-symbolic"),
                          _("Recortar o retocar esta imagen (se guarda como una nueva)"), lambda: self._extract(own=True))
        self.remove = icon(("user-trash-symbolic", "edit-delete-symbolic"), _("Quitar"), lambda: self.set_image(""))
        self.append(self.actions)
        self.note = Gtk.Label(xalign=0, wrap=True, max_width_chars=26, justify=Gtk.Justification.CENTER,
                              css_classes=["dim-label"])
        self.append(self.note)
        accept_drop(self, self.edit_file)
        self._show()

    def _show(self):
        shown = self.name_of_image or self.fallback
        found = rpgimages.path(self.workshop.fixes.path, shown) if shown else None
        self.shown = found
        texture = texture_from(found, (IMAGE_ROOM[0] * DETAIL, IMAGE_ROOM[1] * DETAIL)) if found is not None else None
        if texture is not None:
            from .handbook import Sheet
            self.image_button.set_child(Sheet(texture, IMAGE_ROOM, fill=True))
            self.image_button.set_tooltip_text(_("Ver la imagen en grande"))
            self.image_button.set_cursor_from_name("zoom-in")
        else:
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER,
                              width_request=IMAGE_ROOM[0], height_request=IMAGE_ROOM[1] // 2)
            content.append(Gtk.Label(label=_("Sin imagen"), css_classes=["heading"], wrap=True, max_width_chars=16,
                                     justify=Gtk.Justification.CENTER))
            self.image_button.set_child(content)
            self.image_button.set_tooltip_text(None)
            self.image_button.set_cursor_from_name("default")
        self.image_button.set_sensitive(texture is not None)
        self.remove.set_sensitive(bool(self.name_of_image))
        self.recut.set_sensitive(found is not None)
        self.note.set_text(_("Su imagen.") if self.name_of_image else
                           _("Sin imagen propia: se ve la principal.") if self.fallback else _("Sin imagen."))

    def set_image(self, name: str):
        self.name_of_image = name
        self._show()

    def _open_image(self):
        if self.shown is None or self.workshop.current is None:
            return
        found = self.shown
        _volume, entry = self.workshop.entries[self.workshop.current]

        def load():
            from .handbook import LARGE_SIDE
            data = image_bytes_from(found, (LARGE_SIDE, LARGE_SIDE))
            return [data] if data is not None else []
        self.workshop.page_viewer = PageViewer(self.workshop, handbook.display_name(entry.name),
                                               self.workshop._screen_room(), load)

    def _extract(self, own: bool = False):
        """Saca la imagen de las páginas de la ficha que se está corrigiendo; con `own`, recorta la que ya tiene."""
        if self.workshop.current is None:
            return
        from .extractor import ImageExtractor
        volume, entry = self.workshop.entries[self.workshop.current]
        shown = rpgimages.path(self.workshop.fixes.path, self.name_of_image or self.fallback)
        self.workshop.extractor = ImageExtractor(self.workshop, volume.path, list(entry.pages),
                                                 handbook.display_name(entry.name), self.set_image,
                                                 self.workshop.fixes.path, picture=shown if own else None)
        self.workshop.extractor.present()

    def use_file(self, source: Path):
        try:
            self.set_image(rpgimages.add(self.workshop.fixes.path, source))
        except (rpgimages.ImageError, OSError) as error:
            self.workshop.status.set_text(str(error))

    def edit_file(self, source: Path):
        """Como `use_file`, pero abriendo antes el recorte (como extraer del PDF): para cuando la eliges o la
        arrastras tú, no para cuando la pone otro código."""
        if self.workshop.current is None:
            return
        from .extractor import ImageExtractor
        volume, entry = self.workshop.entries[self.workshop.current]
        self.workshop.extractor = ImageExtractor(self.workshop, volume.path, list(entry.pages),
                                                 handbook.display_name(entry.name), self.set_image,
                                                 self.workshop.fixes.path, picture=source)
        self.workshop.extractor.present()

    def choose(self):
        def chosen(dialog, result):
            try:
                found = dialog.open_finish(result)
            except GLib.Error:
                return
            self.edit_file(Path(found.get_path()))
        Gtk.FileDialog(title=_("Imagen del personaje"), filters=image_filters()).open(self.workshop, None, chosen)


class FormEditor(Gtk.Box):
    """Las características de una forma, con las sumas a la vista mientras se escribe."""

    def __init__(self, workshop, form: r.Form, fallback: str = ""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_start=6, margin_end=6)
        self.original = form.statistics
        self.picture = ImageSlot(workshop, form.image, fallback)
        self.chart_holder = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True)
        self.chart = None
        top = Gtk.Box(spacing=10)
        top.append(self.picture)
        top.append(self.chart_holder)
        self.append(top)
        grid = Gtk.Grid(column_spacing=8, row_spacing=4)
        self.name = Gtk.Entry(text=form.name, hexpand=True, placeholder_text=_("Cómo se llama esta versión, si hay varias"),
                              tooltip_text=_("Distingue las formas de un personaje en su pestaña y en el gráfico: por "
                                             "ejemplo, «Original» o «Hela-Cursed». Sin nombre, la primera es «Base»."))
        grid.attach(Gtk.Label(label=_("Nombre de la forma"), xalign=0), 0, 0, 1, 1)
        grid.attach(self.name, 1, 0, 3, 1)
        self.es_name = Gtk.Entry(text=form.es_name, hexpand=True, tooltip_text=_(
            "Es el que se ve en la ficha en español"))
        grid.attach(Gtk.Label(label=_("Nombre en español"), xalign=0), 0, 1, 1, 1)
        grid.attach(self.es_name, 1, 1, 3, 1)
        self.abilities, self.sliders = [], []
        self._syncing = False   # el deslizador escribe el texto o el texto mueve el deslizador, nunca los dos a la vez
        self._filling = False   # la suma está escribiendo salud o karma: no es una cifra tuya
        names = ability_names()
        for at, (letter, stat) in enumerate(zip(r.ABILITIES, form.statistics.abilities, strict=True)):
            slider, entry = self._ranked_row(grid, at + 2, names[letter], model.ability_text(stat))
            self.abilities.append(entry)
            self.sliders.append(slider)
        # los recursos son un valor más de la escala: «GD (10)» en el libro, «GD 10» aquí
        resources = form.statistics.resources
        found = r.stat(resources) if resources else None
        self.resources_text = model.ability_text(found) if found is not None and found.rank else resources
        self.resources_slider, self.resources = self._ranked_row(grid, len(r.ABILITIES) + 2, _("Recursos"),
                                                                 self.resources_text)
        self.fields = {}
        below = len(r.ABILITIES) + 3
        for at, (name, title) in enumerate((("health", _("Salud")), ("karma", _("Karma")))):
            value = getattr(form.statistics, name)
            if value is None and form.statistics.unsummable:
                value = "Varies"
            entry = Gtk.Entry(text="" if value is None else str(value), width_chars=9, hexpand=True)
            entry.connect("changed", lambda _e, which=name: self._field_typed(which))
            entry.set_tooltip_text(_("Se calcula sola con las características. Escribe otra cifra para una "
                                     "excepción; borra el campo para volver a lo automático."))
            grid.attach(Gtk.Label(label=title, xalign=0), at * 2, below, 1, 1)
            grid.attach(entry, at * 2 + 1, below, 1, 1)
            self.fields[name] = entry
        # la popularidad es una cifra que sube y baja, y negativa para los villanos; sin dato, queda como estaba hasta
        # que la toques
        self.popularity_original = form.statistics.popularity or ""
        try:
            start = int(self.popularity_original.strip().replace("\u2212", "-"))
        except ValueError:
            start = 0
        self.popularity_touched = False
        self.popularity = Gtk.SpinButton.new_with_range(-1000, 1000, 1)
        self.popularity.set_numeric(True)
        self.popularity.set_width_chars(6)
        self.popularity.set_hexpand(True)
        self.popularity.set_value(start)
        self.popularity.set_tooltip_text(_("Negativa para los villanos."))
        self.popularity.connect("value-changed", self._popularity_moved)
        grid.attach(Gtk.Label(label=_("Popularidad"), xalign=0), 0, below + 1, 1, 1)
        grid.attach(self.popularity, 1, below + 1, 1, 1)
        sums = self._sums()   # sigue a la suma salvo que lo que había sea una excepción (otra cifra o un texto)
        self.follow = {name: self.fields[name].get_text() in ("", str(sums[name])) for name in ("health", "karma")}
        self.append(grid)
        self.report = Gtk.Label(xalign=0, wrap=True)
        self.append(self.report)
        self.check()

    def _ranked_row(self, grid, row: int, title: str, text: str):
        """Una fila de la escala: el nombre, el deslizador de rangos y el texto («RM 30»), que se siguen el uno al otro."""
        slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, len(model.STEPS) - 1, 1)
        slider.set_round_digits(0)
        slider.set_draw_value(False)
        slider.set_hexpand(True)
        slider.set_size_request(180, -1)
        for mark in (0, list(model.STEPS).index("UN"), len(model.STEPS) - 1):
            slider.add_mark(mark, Gtk.PositionType.BOTTOM, None)
        slider.set_value(model.slider_step(text))
        wheel_scrolls(slider)
        entry = Gtk.Entry(text=text, width_chars=9, max_width_chars=9, placeholder_text="rm · ex 25")
        slider.connect("value-changed", self._slid, entry)
        entry.connect("changed", self._typed, slider)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _c, e=entry: self._tidy(e))
        entry.add_controller(focus)
        grid.attach(Gtk.Label(label=title, xalign=0), 0, row, 1, 1)
        grid.attach(slider, 1, row, 2, 1)
        grid.attach(entry, 3, row, 1, 1)
        return slider, entry

    def _sums(self) -> dict[str, int | None]:
        """Lo que suman las características: la salud, las cuatro primeras; el karma, las tres últimas. None si falta alguna."""
        numbers = [(model.parse_ability(entry.get_text()) or r.Stat()).number for entry in self.abilities]
        return {name: None if any(number is None for number in part) else sum(part)
                for name, part in (("health", numbers[:4]), ("karma", numbers[4:]))}

    def _popularity_moved(self, _spin):
        self.popularity_touched = True
        self.check(fill=False)

    def _field_typed(self, name: str):
        if not self._filling and name in self.follow:
            total = self._sums()[name]
            text = self.fields[name].get_text().strip()
            self.follow[name] = text == "" or (total is not None and text == str(total))
        self.check(fill=False)   # al editar el propio campo no se rellena: GTK lo vacía un instante al sustituir su texto

    def _autofill(self):
        """Salud y karma, a la par de las características mientras no sean una excepción tuya."""
        self._filling = True
        try:
            for name, total in self._sums().items():
                if total is not None and self.follow[name] and self.fields[name].get_text() != str(total):
                    self.fields[name].set_text(str(total))
        finally:
            self._filling = False

    def _slid(self, slider, entry):
        """El deslizador escribe su rango en el texto. Mientras lo hace, ni el texto mueve el deslizador ni este vuelve
        a escribir: al arrastrar con el ratón el valor es fraccionario y GTK lo redondea sobre la marcha, y sin esta
        guardia los dos se corregían el uno al otro sin parar."""
        if self._syncing:
            return
        step = round(slider.get_value())
        self._syncing = True
        try:
            entry.set_text(model.slider_text(step, entry.get_text()))
            if slider.get_value() != step:
                slider.set_value(step)
        finally:
            self._syncing = False

    def _typed(self, entry, slider):
        if not self._syncing and model.parse_ability(entry.get_text()) is not None:   # a medio teclear, se queda donde está
            self._syncing = True
            try:
                slider.set_value(model.slider_step(entry.get_text()))
            finally:
                self._syncing = False
        self.check()

    def draw(self, statistics: r.Statistics):
        clear(self.chart_holder)
        self.chart = RankChart(statistics, ability_names())
        self.chart_holder.append(chart_with_scale(self.chart, statistics))

    def _tidy(self, entry):
        if (stat := model.parse_ability(entry.get_text())) is not None:
            wanted = model.ability_text(stat)
            if wanted != entry.get_text():
                entry.set_text(wanted)

    @property
    def wrong(self) -> bool:
        return any(model.parse_ability(entry.get_text()) is None for entry in self.abilities)

    def statistics(self) -> r.Statistics:
        abilities = []
        for entry, before in zip(self.abilities, self.original.abilities, strict=True):
            stat = model.parse_ability(entry.get_text()) or r.Stat()
            if entry.get_text() == model.ability_text(before):
                stat = copy.copy(before)   # sin tocar: igual que estaba, con su marca de deducido
            abilities.append(stat)
        health, no_health = model.points(self.fields["health"].get_text())
        karma, no_karma = model.points(self.fields["karma"].get_text())
        typed = self.resources.get_text().strip()
        if typed == self.resources_text:
            resources = self.original.resources   # sin tocar: como estaba escrito en el libro
        else:
            found = model.parse_ability(typed)
            resources = f"{found.rank} ({found.number})" if found is not None and found.rank else typed
        return r.Statistics(abilities, health, karma, resources,
                            str(self.popularity.get_value_as_int()) if self.popularity_touched
                            else self.popularity_original,
                            no_health or no_karma)

    def check(self, fill: bool = True):
        if len(getattr(self, "fields", {})) < 2 or not hasattr(self, "follow") or not hasattr(self, "chart_holder"):
            return
        if fill:
            self._autofill()
        for entry in self.abilities:
            if model.parse_ability(entry.get_text()) is None:
                entry.add_css_class("taller-wrong")
            else:
                entry.remove_css_class("taller-wrong")
        statistics = self.statistics()
        if hasattr(self, "chart_holder"):
            self.draw(statistics)   # el gráfico, al momento
        good, text = model.sum_report(statistics)
        self.report.set_text(text)
        self.report.set_css_classes(["taller-good" if good else "taller-bad"])


def name_form_tab(label, editor, number: int):
    """La pestaña de una forma: en español si la interfaz lo está y le has puesto nombre."""
    spanish = editor.es_name.get_text().strip() if spanish_interface() else ""
    name_tab(label, model.form_label(spanish or editor.name.get_text().strip(), number), 16)


def _block_label(section: str, has: bool) -> str:
    if section == "contacts":
        return _("Forma ✓") if has else _("Forma")
    return _("Detalles ✓") if has else _("Detalles")


def _fold_title(english: str, spanish: str) -> str:
    """El rótulo de un bloque plegado: su subtítulo, con la traducción si ya la tiene, como en las filas del
    índice de personajes."""
    return " · ".join(part for part in (english, spanish) if part)


def _moved_blocks(before: r.Record, after: r.Record) -> dict[int, dict[str, str]]:
    """Personaje (por su puesto de ahora) -> claves de bloques que cambian al guardar (ver `boosts.moved_keys`)."""
    old = {getattr(member, "origin", None): member for member in before.members}
    found = {}
    for at, member in enumerate(after.members):
        if (was := old.get(getattr(member, "origin", None))) is None:
            continue
        moved = {}
        for section in ("powers", "talents", "contacts"):
            moved.update(boosts.moved_keys(dict(r.TEXT_TITLES)[section], was.texts.get(section, []),
                                           member.texts.get(section, [])))
        if moved:
            found[at] = moved
    return found


class MemberEditor(Gtk.Box):
    """El panel de un personaje: su nombre, sus formas, sus datos personales y sus textos."""

    def __init__(self, workshop, number: int, member: r.Member, form_shown: int = 0):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_start=6, margin_end=6)
        self.workshop, self.number = workshop, number
        # qué personaje era al abrir la ficha: lo que le hayas añadido le sigue si cambias el orden
        self.origin: int | None = getattr(member, "origin", None)
        line = Gtk.Box(spacing=8)
        line.append(Gtk.Label(label=_("Personaje")))
        self.name = Gtk.Entry(text=member.name, hexpand=True)
        line.append(self.name)
        self.append(line)
        spanish = Gtk.Box(spacing=8)
        spanish.append(Gtk.Label(label=_("Nombre en español")))
        self.es_name = Gtk.Entry(text=member.es_name, hexpand=True, tooltip_text=_(
            "Es el que se ve en la ficha en español, y también sirve para buscarla"))
        spanish.append(self.es_name)
        self.append(spanish)
        self.append(self._replace_row(member))

        body = column(margin_end=10)
        self.picture = None
        if member.statistics is None:   # sin formas, la imagen es la del personaje
            self.picture = ImageSlot(workshop, member.image)
            body.append(self.picture)
        self.forms_book = Gtk.Notebook(scrollable=True)
        self.forms: list[FormEditor] = []
        for form in member.forms:
            editor = FormEditor(workshop, form, member.image if self.forms else "")
            origins = getattr(member, "form_origins", [])
            editor.origin = origins[len(self.forms)] if len(self.forms) < len(origins) else None
            label = tab_label("", 16)
            name_form_tab(label, editor, len(self.forms))
            # la posición se busca en `self.forms` en el momento (no se fija al crear la pestaña): arrastrarlas
            # para cambiar el orden no deja números viejos en las que no se han tocado desde entonces
            for entry in (editor.name, editor.es_name):
                entry.connect("changed", lambda _e, shown=label, of=editor: name_form_tab(shown, of, self.forms.index(of)))
            self.forms_book.append_page(editor, label)
            self.forms_book.set_tab_reorderable(editor, True)
            self.forms.append(editor)
        self.forms_book.connect("page-reordered", self._form_reordered)
        actions = Gtk.Box(spacing=6)
        if self.forms:
            body.append(self.forms_book)
            self.forms_book.set_current_page(min(form_shown, len(self.forms) - 1))
            actions.append(button(_("+ Otra forma"), lambda: workshop.add_form(number),
                                  _("Otra forma del personaje, con sus características y su gráfico")))
            actions.append(button(_("Quitar esta forma"), lambda: workshop.remove_form(number)))
            actions.append(button("◀", lambda: workshop.shift_form(number, -1), _("Ponerla antes")))
            actions.append(button("▶", lambda: workshop.shift_form(number, 1), _("Ponerla después")))
        else:
            actions.append(button(_("+ Añadir características (gráfico)"), lambda: workshop.add_form(number),
                                  css_classes=["suggested-action"]))
        body.append(actions)

        body.append(Gtk.Label(label=_("Datos personales"), xalign=0, css_classes=["meta-title"]))
        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        present = [label for label, _value in member.background]
        wanted = list(dict.fromkeys([*present, *(label for label in model.LABELS if not (
            label.endswith("Affiliations") and label[:-1] in present))]))
        self.order = present   # el orden en que venían
        self.background, self.background_es = {}, {}
        self.es_given = dict(member.es_background)
        values, spanish_names = dict(member.background), background_names()
        for at, label in enumerate(wanted):
            english, spanish = TextBox(values.get(label, "")), TextBox(member.es_background.get(label, ""))
            name = column(valign=Gtk.Align.START)
            name.set_spacing(0)
            name.append(Gtk.Label(label=spanish_names.get(label, label), xalign=0, wrap=True, max_width_chars=14))
            name.append(Gtk.Label(label=label, xalign=0, wrap=True, max_width_chars=14, css_classes=["dim-label"]))
            grid.attach(name, 0, at, 1, 1)
            grid.attach(both(english, spanish), 1, at, 1, 1)
            self.background[label], self.background_es[label] = english, spanish
        self.form_data = getattr(member, "form_data", {})
        self.form_boxes: dict = {}   # forma -> {dato: (inglés, español, cómo venían)}
        if boosts.distinct(member.forms):
            body.append(self._form_tables(member, wanted, values, spanish_names, grid))
        else:
            body.append(grid)

        self.block_expanders: list[Gtk.Expander] = []
        fold_controls = Gtk.Box(spacing=6)
        fold_controls.append(button(_("Plegar todos los bloques"), lambda: self._fold_blocks(False),
                                    _("Para solo tener a la vista el que vayas a editar")))
        fold_controls.append(button(_("Desplegar todos los bloques"), lambda: self._fold_blocks(True)))
        body.append(fold_controls)
        self.texts: dict[str, list] = {}
        self.block_buttons: dict = {}
        self.block_arrows: dict = {}
        for section, title in model.SECTIONS:
            head = Gtk.Box(spacing=8)
            head.append(Gtk.Label(label=title, xalign=0, hexpand=True, css_classes=["meta-title"]))
            # todo lo que añades lleva un bloque detrás, aunque te lo escribas tú mismo: nunca algo suelto sin texto
            add_labels = {"Powers": _("+ Poder"), "Talents": _("+ Talento"), "Contacts": _("+ Contacto")}
            head.append(button(add_labels.get(title, _("+ bloque")), lambda s=section: workshop.add_block(number, s)))
            body.append(head)
            blocks = []
            for index, ((subtitle, text), (es_title, es_text)) in enumerate(zip(
                    member.texts.get(section, []), model.aligned(member, section), strict=True)):
                frame = column(css_classes=["taller-block"])
                top = Gtk.Box(spacing=6)
                heading = Gtk.Entry(text=subtitle, hexpand=True, placeholder_text=_("Subtítulo (nombre del poder)"))
                es_heading = Gtk.Entry(text=es_title, hexpand=True, placeholder_text=_("Subtítulo en español"))
                top.append(both(heading, es_heading))
                tools = column(valign=Gtk.Align.START)
                order = Gtk.Box(halign=Gtk.Align.CENTER, css_classes=["linked"])
                for step, icon, tip in ((-1, "go-up-symbolic", _("Subir este bloque")),
                                        (1, "go-down-symbolic", _("Bajar este bloque"))):
                    arrow = Gtk.Button(icon_name=pick_icon(icon), tooltip_text=tip,
                                       sensitive=0 <= index + step < len(member.texts[section]))
                    arrow.connect("clicked", lambda _b, s=section, i=index, d=step: workshop.shift_block(number, s, i, d))
                    self.block_arrows[section, index, step] = arrow
                    order.append(arrow)
                tools.append(order)
                again = Gtk.Button(icon_name=pick_icon(*TRANSLATE_ICONS), halign=Gtk.Align.CENTER,
                                   css_classes=["circular", "handbook-edit"],
                                   tooltip_text=_("Volver a traducir este bloque"))
                again.connect("clicked", lambda _b, s=section, i=index: workshop.translate_block(number, s, i))
                tools.append(again)
                tools.append(self._mover(section, index))
                if section in ("powers", "talents") or (section == "contacts" and boosts.distinct(member.forms)):
                    extra = button("", lambda s=section, i=index: workshop.edit_block(number, s, i),
                                   _("Los datos, la mejora, la imagen y la forma de este bloque"))
                    extra.set_label(_block_label(section, workshop.block_has(
                        self.origin, section, [pair[0] for pair in member.texts[section]], index)))
                    self.block_buttons[section, index] = extra
                    tools.append(extra)
                tools.append(button("✕", lambda s=section, i=index: workshop.remove_block(number, s, i),
                                    _("Quitar este bloque")))
                top.append(tools)
                words, es_words = TextBox(text), TextBox(es_text)
                # plegado, para identificarlo basta su título (sin bandera), con la traducción si ya la tiene, como
                # en las filas del índice de personajes: al desplegar vuelve a verse tal cual está ahora (los dos
                # subtítulos, las herramientas y el texto)
                fold_label = Gtk.Label(label=_fold_title(subtitle, es_title), xalign=0, ellipsize=Pango.EllipsizeMode.END)

                def _update_fold(_entry, flabel=fold_label, heading=heading, es_heading=es_heading):
                    flabel.set_text(_fold_title(heading.get_text(), es_heading.get_text()))
                heading.connect("changed", _update_fold)
                es_heading.connect("changed", _update_fold)
                child = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8)
                child.append(top)
                child.append(both(words, es_words))
                expander = Gtk.Expander(label_widget=fold_label, child=child, expanded=True)
                self.block_expanders.append(expander)
                frame.append(expander)
                body.append(frame)
                blocks.append((heading, words, es_heading, es_words))
            self.texts[section] = blocks
        self.scroll = scrolled(body)
        self.append(self.scroll)

    def _form_tables(self, member: r.Member, wanted: list, values: dict, spanish_names: dict, common) -> Gtk.Widget:
        """La tabla de todas las formas y la de cada una, que viene rellena con ella: se guarda solo lo que cambies."""
        stack = Gtk.Stack(vhomogeneous=False)
        stack.add_named(common, "all")
        names = [model.form_label(form.es_name or form.name, at) for at, form in enumerate(member.forms)]
        for form in range(len(names)):
            grid = Gtk.Grid(column_spacing=8, row_spacing=8)
            changed = self.form_data.get(str(form), {})
            boxes = self.form_boxes[str(form)] = {}
            for at, label in enumerate(wanted):
                own = changed.get(label)
                before = ((own.get("en", values.get(label, "")), own.get("es", "")) if own
                          else (values.get(label, ""), member.es_background.get(label, "")))
                english, spanish = TextBox(before[0]), TextBox(before[1])
                grid.attach(Gtk.Label(label=spanish_names.get(label, label), xalign=0, yalign=0, wrap=True,
                                      max_width_chars=14), 0, at, 1, 1)
                grid.attach(both(english, spanish), 1, at, 1, 1)
                boxes[label] = english, spanish, before
            stack.add_named(grid, str(form))
        picker = self.table_picker = Gtk.DropDown.new_from_strings([_("Todas"), *names])
        picker.connect("notify::selected", lambda widget, _p: stack.set_visible_child_name(
            str(widget.get_selected() - 1) if widget.get_selected() else "all"))
        line = Gtk.Box(spacing=8)
        line.append(Gtk.Label(label=_("Tabla de datos personales:")))
        line.append(picker)
        found = column()
        found.append(line)
        found.append(stack)
        return found

    def _read_form_tables(self) -> dict:
        if not self.form_boxes:
            return self.form_data
        found = {}
        for form, boxes in self.form_boxes.items():
            rows = {}
            for label, (english, spanish, before) in boxes.items():
                if (english.text, spanish.text) == before:
                    rows[label] = self.form_data.get(form, {}).get(label, {})
                    continue
                book, written = self.background[label].text, self.background_es[label].text
                own = {}
                if english.text != book:
                    own["en"] = english.text or rpgforms.NOTHING
                if spanish.text and spanish.text != written:
                    own["es"] = spanish.text
                rows[label] = own
            found[form] = rows
        return rpgforms.clean(found)

    def _fold_blocks(self, expanded: bool):
        for expander in self.block_expanders:
            expander.set_expanded(expanded)

    def _form_reordered(self, notebook, _child, _new_position):
        """Arrastrar una pestaña de forma a otro sitio: `self.forms` pasa a llevar ese orden (de ahí sale el que se
        guarda, en `collect()`), y se renumeran las que no tienen nombre propio."""
        self.forms = [notebook.get_nth_page(at) for at in range(notebook.get_n_pages())]
        for at, editor in enumerate(self.forms):
            name_form_tab(notebook.get_tab_label(editor), editor, at)

    def _replace_fields(self) -> list:
        """Lo que es texto tuyo de este personaje en español: sus datos personales y sus bloques. El nombre en
        inglés no se toca: solo su traducción."""
        found = list(self.background_es.values())
        for boxes in self.form_boxes.values():
            found += [spanish for _english, spanish, _before in boxes.values()]
        for blocks in self.texts.values():
            for _heading, _words, es_heading, es_words in blocks:
                found += [es_heading, es_words]
        return found

    def _replace_row(self, member: r.Member) -> Gtk.Widget:
        """Cambiar el nombre en inglés por el que le has puesto en español, en toda la traducción de este personaje
        (datos personales y bloques) y en lo que ya le has añadido; viene con los dos nombres puestos."""
        def apply(old: str, new: str) -> str:
            total = replace_in(self._replace_fields(), old, new)
            added = self.workshop.replace_everywhere(self.number, old, new)
            return _("Cambiado {texts} veces en los textos y {added} en lo que tiene añadido.").format(
                texts=total, added=added)
        row = ReplaceRow(member.name.title(), member.es_name, apply, _(
            "Cambia el nombre en inglés por este, en toda tu traducción al español (datos personales y bloques) y "
            "en lo que ya le has añadido; el texto en inglés no se toca"))
        self.replace_old, self.replace_new, self.replace_button = row.old, row.new, row.button
        return row

    def _mover(self, section: str, index: int):
        menu = Gtk.MenuButton(label=_("Copiar a"), tooltip_text=_("Copia este texto a otro personaje (se queda "
                                                                    "también en este)"))
        names = self.workshop.member_names()
        box = column(margin_top=4, margin_bottom=4, margin_start=4, margin_end=4)
        popover = Gtk.Popover(child=box)
        for target, name in enumerate(names):
            if target != self.number:
                box.append(button(name, lambda t=target, p=popover: (p.popdown(), self.workshop.copy_block(
                    self.number, section, index, t))))
        menu.set_popover(popover)
        menu.set_sensitive(len(names) > 1)
        return menu

    def member(self) -> r.Member:
        order = list(dict.fromkeys([*self.order, *self.background]))
        background = [(label, self.background[label].text) for label in order
                      if label in self.background and (self.background[label].text or label in self.order)]
        texts = {}
        es_texts = {}
        for section, blocks in self.texts.items():
            if blocks:
                texts[section] = [(heading.get_text().strip(), words.text)
                                  for heading, words, _es_heading, _es_words in blocks]
                spanish = [(es_heading.get_text().strip(), es_words.text)
                           for _heading, _words, es_heading, es_words in blocks]
                if any(title or text for title, text in spanish):
                    es_texts[section] = spanish
        es_background = {label: box.text for label, box in self.background_es.items() if box.text}
        forms = [r.Form(editor.name.get_text().strip(), editor.statistics(), editor.picture.name_of_image,
                        editor.es_name.get_text().strip()) for editor in self.forms]
        found = r.Member(self.name.get_text().strip(), forms[0].statistics if forms else None, background, texts,
                         es_background, es_texts, forms[0].name if forms else "", forms[1:],
                         forms[0].image if forms else self.picture.name_of_image, self.es_name.get_text().strip(),
                         forms[0].es_name if forms else "")
        found.origin = self.origin
        found.form_origins = [editor.origin for editor in self.forms]
        found.form_data = self._read_form_tables()
        return found


class Workshop(ViewerMixin, Gtk.Window):
    """`parent`: la ventana de Gnometeca (sus ajustes, y a quien se avisa al guardar)."""

    def __init__(self, parent, index: Path = RPG_INDEX, records: Path = RECORDS_DB, on_saved=None):
        # sin «transient_for»: a una ventana dependiente el escritorio no le deja maximizarse
        super().__init__(title=_("Taller de fichas"), application=parent.get_application() if parent else None)
        self.set_default_size(1800, 980)
        self.parent_window, self.on_saved = parent, on_saved
        self.records = records
        self.block_window: Gtk.Window | None = None
        self.fixes = rpgfixes.Fixes(index)   # si está estropeado, no se abre: nunca se pisa
        if index.exists():
            pristine = index.with_name(index.name + ".antes-del-taller")
            if not pristine.exists():
                shutil.copy2(index, pristine)   # como estaba antes de la primera vez
            shutil.copy2(index, index.with_name(index.name + ".bak"))   # y como estaba al empezar esta
        self.categories: dict[str, str] = {}   # cómo se leía cada ficha, de lo que la aplicación ya ha leído
        books = rpg.Books(index)
        self.entries = books.entries()
        self.current: int | None = None
        self.baseline: r.Record | None = None
        self.editors: list[MemberEditor] = []
        self._load = 0
        self._ocr = Lock()   # de una en una: pulsar muchas fichas seguidas no lanza muchas lecturas a la vez
        self._pending = None
        self._translating: dict = {}   # ficha -> (cuándo empezó, tandas hechas, tandas)
        self._arrived: dict = {}       # ficha -> lo traducido que aún no se ha puesto: [(pedido, valores)]
        self._stop: set = set()
        self._scanning = False
        self._scan_stop = False
        self._scanning = False
        self._scan_stop = False

        left = column(margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        self.search = Gtk.SearchEntry(placeholder_text=_("Buscar ficha o libro"))
        self.search.connect("search-changed", lambda _e: self.refilter())
        self.filter = Gtk.DropDown.new_from_strings(list(filters()))
        self.filter.connect("notify::selected", lambda *_a: self.refilter())
        self.progress = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"])
        self.rows = Gtk.ListBox()
        # al abrir el taller, todos los libros empiezan plegados menos el que estés editando; lo que despliegues o
        # pliegues a mano se recuerda mientras Gnometeca esté abierta
        self.folded: set[str] = vars(parent).setdefault(
            "workshop_folded", {volume.path for volume, _entry in self.entries}) if parent else set()
        self._stubs: set[int] = set()   # la fila que, plegado un libro, solo enseña su rótulo
        self.rows.set_filter_func(self._listed)
        self.rows.set_header_func(self._book_header)   # cada libro, una vez, encima de sus fichas
        self.row_labels, self.row_undo, self.row_edit = [], [], {}
        spanish = books.spanish_names()
        self.books, self.row_names, self.spanish = books, [], []
        for volume, entry in self.entries:
            row = Gtk.ListBoxRow()
            line = Gtk.Box(spacing=6)
            state = Gtk.Label(width_chars=2)
            line.append(state)
            self.spanish.append(spanish(volume, entry))
            title = Gtk.Label(label=self._row_title(entry, self.spanish[-1]), xalign=0, hexpand=True,
                              ellipsize=Pango.EllipsizeMode.END, max_width_chars=30)
            self.row_names.append(title)
            line.append(title)
            line.append(self._rename_tools(len(self.row_names) - 1, entry, line))
            note = Gtk.Label(css_classes=["taller-row-bad"])
            line.append(note)
            row.set_child(line)
            row.set_tooltip_text(entry.name)
            self.rows.append(row)
            self.row_labels.append((state, note))
        self.rows.connect("row-activated", lambda _l, row: self.open_entry(row.get_index()))
        self.list_scroll = scrolled(self.rows)
        for widget in (self.search, self.filter, self.progress, self.list_scroll):
            left.append(widget)
        self.scan_button = button(_("Revisar todas"), self.scan, _(
            "Lee en segundo plano las fichas que aún no se han leído, para saber cuáles tienen problemas. No usa "
            "internet ni ningún modelo. Tarda mucho; puedes detenerlo y seguir otro día"))
        self.scan_note = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"])
        left.append(self.scan_button)
        left.append(self.scan_note)
        files = Gtk.Box(spacing=6, homogeneous=True)
        files.append(button(_("Exportar ZIP…"), self.export_dialog,
                            _("rpg.json con tus correcciones (sin las rutas de tu equipo) y tus imágenes")))
        files.append(button(_("Importar…"), self.import_dialog, _("Trae las correcciones de un ZIP exportado o de otro rpg.json")))
        left.append(files)
        left.set_size_request(340, -1)

        middle = column()
        self.pages = PagesArea()
        middle.append(self.pages)
        middle.append(zoom_bar(self.pages))
        middle.append(Gtk.Label(label=_("Rueda o arrastrar: mover · Mayús + rueda: zoom"), css_classes=["dim-label"],
                                margin_bottom=4))

        right = column(margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        self.title_label = Gtk.Label(label=_("Elige una ficha en la lista"), xalign=0, wrap=True, css_classes=["title-3"])
        self.status = Gtk.Label(xalign=0, wrap=True, selectable=False)
        self.members_bar = Gtk.Box(spacing=6)
        self.members_bar.append(button(_("+ Personaje"), self.add_member))
        self.members_bar.append(button(_("Quitar personaje"), self.remove_member))
        self.members_bar.append(button("◀", lambda: self.shift_member(-1), _("Ponerlo antes")))
        self.members_bar.append(button("▶", lambda: self.shift_member(1), _("Ponerlo después")))
        self.book = Gtk.Notebook(scrollable=True, vexpand=True)
        self.unsaved = Gtk.Box(spacing=8, visible=False)
        self.unsaved.append(Gtk.Label(label=_("Hay cambios sin guardar."), hexpand=True, xalign=0,
                                      css_classes=["taller-bad"]))
        self.unsaved.append(button(_("Guardar"), lambda: self._resolve(True)))
        self.unsaved.append(button(_("Descartar"), lambda: self._resolve(False)))
        self.unsaved.append(button(_("Seguir aquí"), self._stay))
        self.actions = Gtk.Box(spacing=6)
        self.save_button = button(_("Guardar"), lambda: self.save(reviewed=False),
                                  _("Guarda tus cambios (Gnometeca ya los usa); la ficha sigue sin revisar"))
        self.next_button = button(_("Guardar como revisada y siguiente"), lambda: self.save(reviewed=True, advance=True),
                                  css_classes=["suggested-action"])
        self.revert_button = confirm.reset_button(self.ask_revert)
        for widget in (self.save_button, self.next_button, self.revert_button):
            self.actions.append(widget)
        language = Gtk.Box(spacing=6)
        # el mismo botón redondo «文A» de las fichas; el nombre y lo que hace, al pasar el ratón
        self.translate_button = Gtk.Button(icon_name=pick_icon(*TRANSLATE_ICONS), css_classes=["circular", "handbook-edit"],
                                           valign=Gtk.Align.CENTER, tooltip_text=_("Traducir lo que falta"))
        self.translate_button.connect("clicked", lambda _b: self.translate_missing())
        self.stop_button = button(_("Detener"), self.stop_translating, visible=False)
        self.translation = Gtk.Label(xalign=0, wrap=True, hexpand=True, css_classes=["dim-label"])
        self.again_button = Gtk.Button(icon_name=pick_icon("view-refresh-symbolic"),
                                       css_classes=["circular", "handbook-edit"], valign=Gtk.Align.CENTER,
                                       tooltip_text=_("Volver a traducir toda la ficha"))
        self.again_button.connect("clicked", lambda _b: self.retranslate())
        for widget in (self.translate_button, self.again_button, self.stop_button, self.translation):
            language.append(widget)
        self.language_bar = language
        for widget in (self.title_label, self.status, language, self.members_bar, self.book, self.unsaved,
                       self.actions):
            right.append(widget)
        self._enable(False)

        inner = Gtk.Paned(position=700, wide_handle=True)
        inner.set_start_child(middle)
        inner.set_end_child(right)
        inner.set_shrink_end_child(False)
        outer = Gtk.Paned(position=360, wide_handle=True)
        outer.set_start_child(left)
        outer.set_end_child(inner)
        self.set_child(outer)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        self.connect("close-request", self._closing)
        Thread(target=lambda: later(self._cached, model.categories(self.records, self.entries)), daemon=True).start()
        for number in range(len(self.entries)):
            self._mark(number)
        self._count()
        if self.folded:
            self.refilter()
        self._convert_ids()
        self._convert_tipos()

    def show_entry(self, path: str, pages: list[int]):
        """Va a esa ficha: la selecciona en la lista y la abre."""
        for number, (volume, entry) in enumerate(self.entries):
            if volume.path == path and list(entry.pages) == list(pages):
                self.open_entry(number)
                if self.current == number:
                    self.reveal(number)
                return

    # ---- La lista --------------------------------------------------------------------------
    def refilter(self):
        """Vuelve a decidir qué filas se ven. Buscando, los libros plegados enseñan lo que encuentres."""
        searching = bool(self.search.get_text().strip())
        stubs: dict[str, int] = {}
        if not searching:
            for number, (volume, _entry) in enumerate(self.entries):
                if volume.path in self.folded and volume.path not in stubs and self._visible(
                        self.rows.get_row_at_index(number)):
                    stubs[volume.path] = number
        before, self._stubs = self._stubs, set(stubs.values())
        for number in before | self._stubs:
            row = self.rows.get_row_at_index(number)
            stub = number in self._stubs
            row.get_child().set_visible(not stub)
            row.set_selectable(not stub)
            row.set_activatable(not stub)
            (row.add_css_class if stub else row.remove_css_class)("taller-folded")
        self.rows.invalidate_filter()
        self.rows.invalidate_headers()
        if self.current is not None and self.current not in self._stubs:
            self.rows.select_row(self.rows.get_row_at_index(self.current))

    def _listed(self, row) -> bool:
        number = row.get_index()
        if self.entries[number][0].path in self.folded and not self.search.get_text().strip():
            return number in self._stubs
        return self._visible(row)

    def toggle_book(self, path: str):
        self.folded.symmetric_difference_update({path})
        self.refilter()

    def reveal(self, number: int):
        """Deja la lista en esa ficha: despliega su libro, quita lo que la oculte y se desplaza hasta ella."""
        row = self.rows.get_row_at_index(number)
        if not self._visible(row):
            self.search.set_text("")
            self.filter.set_selected(0)
        self.folded.discard(self.entries[number][0].path)
        self.refilter()
        # mientras se coloca la lista, la vista no sigue al foco: al enfocar la fila la mandaba al final o al principio
        view = self.list_scroll.get_child()
        view.set_scroll_to_focus(False)
        self.rows.select_row(row)
        tries = [0]

        def follow():
            view.set_scroll_to_focus(True)   # con las flechas, la lista vuelve a acompañar
            return False

        def scroll():
            # recién abierto el taller la lista aún no tiene tamaño: se insiste hasta que lo tenga
            tries[0] += 1
            ok, bounds = row.compute_bounds(self.rows)
            adjustment = self.list_scroll.get_vadjustment()
            height = adjustment.get_page_size()
            if ok and bounds.get_height() > 0 and height > 0 and adjustment.get_upper() >= bounds.get_y() + bounds.get_height():
                adjustment.set_value(bounds.get_y() - (height - bounds.get_height()) / 3)
                row.grab_focus()
                GLib.timeout_add(500, follow)
                return False
            if tries[0] < 100 and self.current == number:
                return True
            return follow()
        GLib.timeout_add(30, scroll)

    def _state(self, number: int) -> tuple[dict | None, str]:
        volume, entry = self.entries[number]
        fixed = self.fixes.get(volume.path, entry.pages)
        found = self.categories.get(rpgfixes.key(volume.path, volume.size, entry.pages), "")
        return fixed, found

    def _cached(self, found: dict):
        """Lo que la aplicación ya había leído, para marcar los problemas."""
        self.categories.update(found)
        for number in range(len(self.entries)):
            self._mark(number)
        self._count()
        self.refilter()

    def _categorized(self, number: int, found: str):
        volume, entry = self.entries[number]
        self.categories[rpgfixes.key(volume.path, volume.size, entry.pages)] = found
        self._mark(number)
        self._count()

    def scan(self):
        """Lee las fichas pendientes, una detrás de otra y en segundo plano; se puede detener y seguir otro día."""
        if self._scanning:
            self._scan_stop = True
            self.scan_note.set_text(_("Deteniendo… termina la ficha en curso."))
            return
        todo = [number for number, (volume, entry) in enumerate(self.entries)
                if rpgfixes.key(volume.path, volume.size, entry.pages) not in self.categories
                and self.fixes.get(volume.path, entry.pages) is None]
        if not todo:
            self.scan_note.set_text(_("Todas las fichas están leídas."))
            return
        self._scanning, self._scan_stop = True, False
        self.scan_button.set_label(_("Detener la revisión"))

        counter = {"done": 0}
        lock = Lock()

        def read(number: int):
            if self._scan_stop:   # detenido: lo que aún no ha empezado no se lee
                return
            volume, entry = self.entries[number]
            try:
                found = model.category(r.saved(self.records, volume.path, entry.pages, entry.name))
            except (handbook.HandbookError, OSError):
                found = ""
            with lock:
                counter["done"] += 1
                done = counter["done"]
            later(self._scanned, number, found, done, len(todo))

        def run():
            # varias a la vez, sin pasarse: cada ficha ya lanza varios procesos de lectura (ver `scan_workers`)
            with ThreadPoolExecutor(self.scan_workers()) as pool:
                list(pool.map(read, todo))
            later(self._scan_ended)
        Thread(target=run, daemon=True).start()

    @staticmethod
    def scan_workers() -> int:
        """Cuántas fichas se leen a la vez: una por cada seis núcleos, entre una y tres. Cada una ya usa varios procesos."""
        return max(1, min(3, (os.cpu_count() or 2) // 6))

    def _scanned(self, number: int, found: str, done: int, total: int):
        if found:
            self._categorized(number, found)
        self.scan_note.set_text(_("Revisando… {done} de {total}").format(done=done, total=total))
        self.refilter()

    def _scan_ended(self):
        self._scanning = False
        self.scan_button.set_label(_("Revisar todas"))
        self.scan_note.set_text(_("Revisión detenida.") if self._scan_stop else _("Revisión terminada."))
        self._scan_stop = False

    def _mark(self, number: int):
        fixed, found = self._state(number)
        state, note = self.row_labels[number]
        state.set_text("" if fixed is None else "✓" if fixed["reviewed"] else "✎")
        state.set_css_classes(["taller-done"])
        note.set_text("" if fixed and fixed["reviewed"] else marks().get(found, ""))

    @staticmethod
    def _row_title(entry, spanish: list[str]) -> str:
        return " · ".join([handbook.display_name(entry.name), *spanish])

    def book_label(self, path: str) -> str:
        """El libro con el mismo rótulo que en la fila «Versión» de las fichas, el tuyo si se lo has cambiado."""
        found = getattr(self.parent_window, "settings", None) or Settings.load()
        return found.version_labels.get(Path(path).name) or versions.label(path)

    def _book_header(self, row, before):
        path = self.entries[row.get_index()][0].path
        if before is not None and self.entries[before.get_index()][0].path == path:
            row.set_header(None)
            return
        folded = path in self.folded and not self.search.get_text().strip()
        line = Gtk.Box(spacing=6)
        line.append(Gtk.Image(icon_name=pick_icon("pan-end-symbolic" if folded else "pan-down-symbolic")))
        line.append(Gtk.Label(label=self.book_label(path), xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                              css_classes=["heading"]))
        head = Gtk.Button(child=line, css_classes=["flat"], margin_top=4,
                          tooltip_text=Path(path).stem + "\n" + (_("Desplegar") if folded else _("Plegar")))
        head.connect("clicked", lambda _b: self.toggle_book(path))
        row.set_header(head)

    # ---- El nombre de la ficha en el índice --------------------------------------------------
    def _rename_tools(self, number: int, entry, line) -> Gtk.Box:
        """El lápiz de la línea (se ve al pasar por ella) y, si le has cambiado el nombre, el de volver al del libro."""
        tools = Gtk.Box()
        pencil = Gtk.Button(icon_name=pick_icon("document-edit-symbolic"), css_classes=["flat", "taller-rename"],
                            tooltip_text=_("Cambiar el nombre en el índice (F2)"))
        pencil.connect("clicked", lambda _b: self.start_rename(number))
        undo = Gtk.Button(icon_name=pick_icon("edit-undo-symbolic"), css_classes=["flat", "taller-undo"],
                          visible=bool(entry.book_name))
        undo.set_tooltip_text(self._undo_tip(entry))
        undo.connect("clicked", lambda _b: self.rename(number, ""))
        self.row_undo.append(undo)
        tools.append(undo)
        tools.append(pencil)
        return tools

    @staticmethod
    def _undo_tip(entry) -> str:
        return _("Volver al nombre del libro: «{name}»").format(name=handbook.display_name(entry.book_name or entry.name))

    def start_rename(self, number: int):
        """El nombre se convierte en un campo en su propia línea: Intro guarda y Esc cancela."""
        if number in self.row_edit:
            self.row_edit[number].grab_focus()
            return
        title = self.row_names[number]
        field = Gtk.Entry(text=handbook.display_name(self.entries[number][1].name), hexpand=True, width_chars=12)
        self.row_edit[number] = field
        field.connect("activate", lambda e: self.rename(number, e.get_text()))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, value, *_a: value == Gdk.KEY_Escape and (self.end_rename(number) or True))
        field.add_controller(keys)
        title.get_parent().insert_child_after(field, title)
        title.set_visible(False)
        field.grab_focus()

    def end_rename(self, number: int):
        if (field := self.row_edit.pop(number, None)) is not None:
            row = self.rows.get_row_at_index(number)
            self.set_focus(None)
            field.get_parent().remove(field)
            self.row_names[number].set_visible(True)
            row.grab_focus()

    def rename(self, number: int, text: str):
        """Guarda tu nombre para esa ficha (con `text` vacío, vuelve el del libro). Páginas, imágenes y correcciones no
        se mueven."""
        volume, entry = self.entries[number]
        original = entry.book_name or entry.name
        new = " ".join(text.split()).upper()
        if not new and text:   # solo espacios
            return
        if new == handbook.display_name(entry.name).upper():
            self.end_rename(number)
            return
        if new in (original.upper(), handbook.display_name(original).upper()):
            new = ""
        try:
            self.fixes.rename(volume.path, entry.pages, original, new)
        except (rpgfixes.FixesError, OSError) as error:
            self.status.set_text(_("No se ha podido guardar: {error}").format(error=error))
            return
        before = entry.name
        entry.name, entry.book_name = new or original, original if new else ""
        self.end_rename(number)
        # lo que habías elegido a mano para un personaje sigue apuntando a esta ficha
        if any(before in names for names in self.books.chosen.values()):
            self.books.chosen = {key: [entry.name if name == before else name for name in names]
                                 for key, names in self.books.chosen.items()}
            self.books.save()
        self._name_row(number)
        self.row_undo[number].set_visible(bool(entry.book_name))
        self.row_undo[number].set_tooltip_text(self._undo_tip(entry))
        if number == self.current:
            self.title_label.set_text(f"{handbook.display_name(entry.name)} · {self.book_label(volume.path)}")
        self.refilter()
        if self.parent_window is not None:
            self.parent_window._rpg_index = None   # la ventana lo vuelve a leer del disco
        if self.on_saved is not None:
            self.on_saved()

    @staticmethod
    def _name_ident(volume, entry) -> str:
        return f"{Path(volume.path).name}:{entry.pages[0]}:fixed"

    def _name_row(self, number: int):
        """La fila de la lista, con el nombre en español recién guardado."""
        volume, entry = self.entries[number]
        self.spanish[number] = self.books.spanish_names()(volume, entry)
        title = self._row_title(entry, self.spanish[number])
        self.row_names[number].set_text(title)
        self.rows.get_row_at_index(number).set_tooltip_text(" · ".join([entry.name, *self.spanish[number]]))

    def _visible(self, row) -> bool:
        number = row.get_index()
        volume, entry = self.entries[number]
        words = fold(self.search.get_text()).split()   # sin importar mayúsculas ni acentos, en los dos idiomas
        text = fold(" ".join([Path(volume.path).name.split()[0], self.book_label(volume.path), entry.name,
                              *self.spanish[number]]))
        if not all(word in text for word in words):
            return False
        fixed, found = self._state(number)
        done = bool(fixed and fixed["reviewed"])
        return [True, found in ("A", "B", "C", "D") and not done, not done, done,
                fixed is not None][self.filter.get_selected()]

    def _count(self):
        reviewed = sum(1 for entry in self.fixes.entries.values() if entry.get("reviewed"))
        pending = sum(1 for n in range(len(self.entries))
                      if self._state(n)[1] in ("A", "B", "C", "D") and not (self._state(n)[0] or {}).get("reviewed"))
        self.progress.set_text(_("{books} fichas · {reviewed} revisadas · {pending} con problemas por revisar").format(
            books=len(self.entries), reviewed=reviewed, pending=pending))

    # ---- Abrir una ficha -------------------------------------------------------------------
    @property
    def dirty(self) -> bool:
        if self.baseline is None:
            return False
        now = self.collect()   # lo de cada forma no es parte de la ficha: se compara aparte
        return now != self.baseline or ([getattr(m, "form_data", {}) for m in now.members]
                                        != [getattr(m, "form_data", {}) for m in self.baseline.members])

    def _enable(self, on: bool):
        for widget in (self.members_bar, self.actions, self.language_bar):
            widget.set_sensitive(on)

    def open_entry(self, number: int):
        if number == self.current:
            return
        if self.dirty:   # primero se decide qué hacer con lo escrito
            self._pending = lambda: self.open_entry(number)
            self.unsaved.set_visible(True)
            return
        self._close_block()
        self.current, self.baseline = number, None
        if self.entries[number][0].path in self.folded:   # se llega a un libro plegado: se despliega
            self.folded.discard(self.entries[number][0].path)
            self.refilter()
        self._load += 1
        load = self._load
        volume, entry = self.entries[number]
        self.rows.select_row(self.rows.get_row_at_index(number))
        self.title_label.set_text(f"{handbook.display_name(entry.name)} · {self.book_label(volume.path)}")
        self.title_label.set_tooltip_text(Path(volume.path).stem)   # el nombre entero del archivo
        self.status.set_text(_("Leyendo la ficha… La primera vez puede tardar un rato."))
        self.editors = []
        self._clear_book()
        self.pages.show_pages([])
        self._enable(False)

        def pages():
            # solo lo decodificado desde este hilo; la textura la construye «show_pages» ya en el principal
            # (no es seguro hacerlo fuera de él, issue #45: el cuelgue visto al cerrar el Taller)
            found = []
            for page in entry.pages:
                if load != self._load:
                    return
                if (image := rpg.large_page(volume.path, page)) is not None:
                    buffer = io.BytesIO()
                    image.save(buffer, "JPEG", quality=90)
                    found.append(buffer.getvalue())
            later(show_pages, found)

        def show_pages(found):
            if load == self._load and found:
                self.pages.show_pages([Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)) for data in found])
                self.pages.open_at(0)

        def text():
            record = self.fixes.record(volume.path, entry.pages)
            problem = ""
            if record is None:
                with self._ocr:
                    if load != self._load:
                        return
                    try:
                        record = r.saved(self.records, volume.path, entry.pages, entry.name)
                    except handbook.HandbookError as error:
                        record, problem = r.Record(), str(error)
            later(show_text, copy.deepcopy(record), problem)

        def show_text(record, problem):
            if load != self._load:
                return
            for at, member in enumerate(record.members):
                member.origin = at
                member.form_origins = list(range(len(member.forms)))
                member.form_data = self.fixes.form_data(volume.path, entry.pages, at)
            if not record.fixed:
                # las imágenes que pusiste en Gnometeca, a su personaje antes de quitar los vacíos
                rpgfixes.with_images(record, self.fixes.images(volume.path, entry.pages))
                # un personaje vacío que dejó la lectura no se arrastra
                record.members = [m for m in record.members if m.statistics or m.background or m.texts] or [
                    r.Member(handbook.display_name(entry.name).upper())]
            self._known_spanish(record, volume, entry)
            model.read_names(record, translate.Translations(RPG_TRANSLATIONS), self._name_ident(volume, entry))
            self._show(record)
            self.baseline = self.collect()
            self._enable(True)
            fixed, _found = self._state(number)
            if problem:
                self.status.set_text(problem)
            elif fixed:
                self.status.set_text(_("Revisada y guardada.") if fixed["reviewed"] else _("Con cambios guardados."))
            else:
                found = model.category(self.fixes.record(volume.path, entry.pages) or record)
                self.status.set_text(_("Tal como se lee: {problem}.").format(problem=marks()[found]) if marks().get(found)
                                     else _("Tal como se lee."))
                self._categorized(number, model.category(record))
            self._place_translations()   # lo que llegó mientras estabas en otra
            self._translation_status()
        Thread(target=pages, daemon=True).start()
        Thread(target=text, daemon=True).start()

    def _known_spanish(self, record: r.Record, volume, entry):
        """Lo que ya tengas de Gnometeca para esta ficha: lo que corregiste en ella y, en lo recién leído, tus
        traducciones y lo que se repite de una ficha a otra."""
        ident = f"{Path(volume.path).name}:{entry.pages[0]}"
        self.sheet_ident = f"{ident}:fixed" if record.fixed else ident
        model.take_sheet_edits(record, translate.Translations(RPG_TRANSLATIONS), self.sheet_ident)

    # ---- Traducir desde el taller ----------------------------------------------------------
    @property
    def model_name(self) -> str:
        found = getattr(self.parent_window, "settings", None) or Settings.load()
        return found.translate_model or found.assistant_model or PREFERRED_MODEL

    @property
    def with_google(self) -> bool:
        found = getattr(self.parent_window, "settings", None) or Settings.load()
        return found.translator == "google"

    def translate_missing(self):
        if self._can_translate():
            self._request(model.pending(self.collect()))

    def translate_block(self, number: int, section: str, index: int):
        """Vuelve a traducir un bloque. Queda sin guardar."""
        if self._can_translate():
            self._request(model.of_block(self.collect(), number, section, index), again=True)

    def retranslate(self):
        """Toda la ficha de nuevo, previa confirmación. Antes hay que guardar: así cerrar sin guardar la deja como
        estaba y no se pierde nada más."""
        if not self._can_translate():
            return
        if self.dirty:
            self.status.set_text(_("Guarda antes tus cambios: así podrás descartar la traducción nueva sin perderlos."))
            return
        dialog = Gtk.AlertDialog(
            message=_("¿Volver a traducir toda la ficha con {name}?").format(
                name="Google" if self.with_google else self.model_name),
            detail=_("Sustituye todo el español de la ficha, también lo que hayas escrito a mano. Queda sin guardar: si "
                     "no te convence, cierra sin guardar."),
            buttons=[_("Cancelar"), _("Volver a traducir")], cancel_button=0, default_button=0)
        asked = self.current

        def answered(source, result):
            try:
                chosen = source.choose_finish(result)
            except GLib.Error:
                return
            if chosen == 1 and self.current == asked and self._can_translate():
                self._request(model.everything(self.collect()), again=True)
        dialog.choose(self, None, answered)

    def _can_translate(self) -> bool:
        return self.current is not None and self.baseline is not None and self.current not in self._translating

    def _request(self, wanted: list, again: bool = False):
        number = self.current
        if not wanted:
            self.translation.set_text(_("No falta nada por traducir."))
            return
        parts, name = model.chunks(wanted), self.model_name
        google, failed = self.with_google, set()
        names = [member.name for member in self.collect().members if member.name]
        self._translating[number] = (time.monotonic(), 0, len(parts))
        self._stop.discard(number)
        work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "translate"

        def run():
            problem = ""
            for at, part in enumerate(parts):
                if number in self._stop:
                    break
                section = handbook.Section("Ficha", [(label, english) for _where, label, english in part])
                try:
                    found = (gtranslate.translate([section], [n for n in names if n], failed=failed) if google else
                             translate.translate(list(assistant.AGENT_COMMAND), work, [section], name))
                except translate.TranslationError as error:
                    problem = str(error)
                    break
                # lo que Google no devolvió bien sigue pendiente: no se da por traducido el inglés
                got = [(item, value) for item, (_label, value) in zip(part, found[0].fields, strict=True)
                       if item[2] not in failed]
                later(self._translated_part, number, [item for item, _value in got], [value for _item, value in got],
                      at + 1, again)
            later(self._translation_ended, number, problem)
        self._translation_status()
        GLib.timeout_add_seconds(1, self._clock, number)
        Thread(target=run, daemon=True).start()

    def stop_translating(self):
        if self.current in self._translating:
            self._stop.add(self.current)
            self._translation_status()

    def _translated_part(self, number: int, part: list, values: list, done: int, again: bool = False):
        started, _before, total = self._translating[number]
        self._translating[number] = (started, done, total)
        self._arrived.setdefault(number, []).append((part, values, again))
        if number == self.current and self.baseline is not None:
            self._place_translations()
        self._translation_status()

    def _place_translations(self):
        """Pone lo llegado en los huecos de la ficha abierta, sin tocar lo que hayas escrito (salvo lo que has pedido
        volver a traducir). Queda por guardar."""
        arrived = self._arrived.pop(self.current, [])
        if arrived:
            self._change(lambda record: [model.apply_translation(record, part, values, again) for part, values, again in arrived])

    def _translation_ended(self, number: int, problem: str):
        self._translating.pop(number, None)
        self._stop.discard(number)
        self._translation_status()
        if number == self.current:
            if problem:
                self.translation.set_text(_("No se ha podido traducir: {problem}").format(problem=problem))
            else:
                self.translation.set_text(_("Traducción terminada: repásala y guarda."))
        elif number in self._arrived:
            self.status.set_text(_("Ha llegado la traducción de «{name}»: aparecerá al abrirla (no la cierres sin guardarla).").format(
                name=self.entries[number][1].name))

    def _clock(self, number: int) -> bool:
        if number not in self._translating:
            return False
        if number == self.current:
            self._translation_status()
        return True

    def _translation_status(self):
        running = self._translating.get(self.current)
        self.stop_button.set_visible(running is not None)
        self.stop_button.set_sensitive(self.current not in self._stop)
        self.translate_button.set_sensitive(running is None)
        self.again_button.set_sensitive(running is None)
        if running is not None:
            started, done, total = running
            minutes, seconds = divmod(int(time.monotonic() - started), 60)
            what = (_("Deteniendo…") if self.current in self._stop else
                    _("Traduciendo… {done} de {total}").format(done=done, total=total))
            self.translation.set_text(f"{what} · {minutes}:{seconds:02}")
        elif self.baseline is not None:
            left = len(model.pending(self.collect()))
            self.translation.set_text(_("Sin versión en español: {count}").format(count=left) if left else
                                     _("Las dos versiones, completas."))
            self.translate_button.set_tooltip_text(
                _("Traducir lo que falta") + "\n" + (
                    _("Envía a Google solo el texto en inglés que no tiene versión en español (nunca las páginas ni las "
                      "imágenes), para que lo repases") if self.with_google else
                    _("Envía a tu modelo «{model}» solo el texto en inglés que no tiene versión en español (nunca las "
                      "páginas ni las imágenes), para que lo repases").format(model=self.model_name)))

    # ---- El editor -------------------------------------------------------------------------
    def _clear_book(self):
        """Vacía el cuaderno de personajes y oculta sus pestañas: sin páginas, GTK mide la cabecera con ancho
        negativo y avisa («GtkBox (header) reported min width -2»)."""
        while self.book.get_n_pages():
            self.book.remove_page(0)
        self.book.set_show_tabs(False)

    def _show(self, record: r.Record, member: int = 0, form: int = 0):
        self._record = record
        self.editors = []
        self._clear_book()
        for number, found in enumerate(record.members):
            editor = MemberEditor(self, number, found, form if number == member else 0)
            label = tab_label(found.name or _("Personaje {number}").format(number=number + 1), 18)
            editor.name.connect("changed", lambda e, shown=label: name_tab(shown, e.get_text() or _("Personaje"), 18))
            self.book.append_page(editor, label)
            self.editors.append(editor)
        if record.members:
            self.book.set_show_tabs(True)
            self.book.set_current_page(max(0, min(member, len(record.members) - 1)))

    def collect(self) -> r.Record:
        return r.Record([editor.member() for editor in self.editors], fixed=True)

    def member_names(self) -> list[str]:
        return [m.name or _("Personaje {number}").format(number=n) for n, m in enumerate(self._record.members, 1)]

    def _change(self, action, member: int | None = None, form: int | None = None):
        """Aplica `action(ficha)` sobre lo que hay escrito y vuelve a pintar, sin moverse del sitio."""
        at = max(0, self.book.get_current_page()) if member is None else member
        editor = self.editors[at] if at < len(self.editors) else None
        shown = form if form is not None else (max(0, editor.forms_book.get_current_page()) if editor else 0)
        place = editor.scroll.get_vadjustment().get_value() if editor else 0
        record = self.collect()
        action(record)
        self._record = record
        self.set_focus(None)
        self._show(record, at, shown)
        if member is None and 0 <= at < len(self.editors):
            adjustment = self.editors[at].scroll.get_vadjustment()
            GLib.timeout_add(60, lambda: adjustment.set_value(place) or False)

    def add_member(self):
        self._change(lambda rec: rec.members.append(r.Member()), member=len(self.editors))

    def remove_member(self):
        at = self.book.get_current_page()
        if at >= 0 and len(self.editors) > 1:
            self._change(lambda rec: rec.members.pop(at), member=max(0, at - 1))

    def shift_member(self, step: int):
        at = self.book.get_current_page()
        to = at + step
        if 0 <= at < len(self.editors) and 0 <= to < len(self.editors):
            self._change(lambda rec: rec.members.insert(to, rec.members.pop(at)), member=to)

    def add_form(self, number: int):
        def add(record):
            member = record.members[number]
            new = r.Statistics()
            if member.statistics is None:
                member.statistics = new
            else:
                member.others.append(r.Form("", new))
            member.form_origins = [*getattr(member, "form_origins", []), None]
        self._change(add, form=len(self.editors[number].forms))

    def remove_form(self, number: int):
        at = self.editors[number].forms_book.get_current_page()

        def remove(record):
            member = record.members[number]
            forms = member.forms
            kept = [number for number in range(len(member.forms)) if number != at]
            member.form_data = rpgforms.renumbered(getattr(member, "form_data", {}), kept)
            if at < len(getattr(member, "form_origins", [])):
                member.form_origins.pop(at)
            gone = forms.pop(at)
            member.image = forms[0].image if forms else gone.image
            member.statistics = forms[0].statistics if forms else None
            member.form = forms[0].name if forms else ""
            member.es_form = forms[0].es_name if forms else ""
            member.others = forms[1:]
        self._change(remove, form=max(0, at - 1))

    def shift_form(self, number: int, step: int):
        at = self.editors[number].forms_book.get_current_page()
        to = at + step

        def shift(record):
            member = record.members[number]
            forms = member.forms
            if not 0 <= to < len(forms):
                return
            order = list(range(len(forms)))
            order.insert(to, order.pop(at))
            member.form_data = rpgforms.renumbered(getattr(member, "form_data", {}), order)
            origins = getattr(member, "form_origins", [])
            if len(origins) == len(forms):
                origins.insert(to, origins.pop(at))
                member.form_origins = origins
            forms.insert(to, forms.pop(at))
            member.statistics, member.form, member.image, member.es_form = (
                forms[0].statistics, forms[0].name, forms[0].image, forms[0].es_name)
            member.others = forms[1:]
        self._change(shift, form=to)

    def replace_everywhere(self, number: int, old: str, new: str) -> int:
        """Lo que cambia en lo ya guardado de este personaje (sus textos los sustituye el propio editor, con sus
        campos): cuántas veces. Sin nada guardado todavía, no hay nada que tocar aquí."""
        origin = self.editors[number].origin
        if self.current is None or origin is None:
            return 0
        volume, entry = self.entries[self.current]
        store = ElementStore(self.fixes.path, volume.path, entry.pages, entry.name)
        found = [boosts.substitute_text(element, [(old, new)]) for element in store.load(origin)]
        total = sum(count for _element, count in found)
        if total:
            store.save(origin, [element for element, _count in found])
        return total

    # ---- Lo añadido a un poder o talento -------------------------------------------------
    def block_has(self, origin: int | None, section: str, subtitles: list[str], index: int) -> bool:
        if self.current is None or origin is None:
            return False
        volume, entry = self.entries[self.current]
        key = boosts.block_keys(dict(r.TEXT_TITLES)[section], subtitles)[index]
        return (any(element.block == key for element in self.fixes.elements(volume.path, entry.pages, origin))
                or key in self.fixes.belongs(volume.path, entry.pages, origin)
                or key in self.fixes.gear(volume.path, entry.pages, origin))

    def edit_block(self, number: int, section: str, index: int):
        """Sus datos propios, mejora e imagen, en una ventana. Se guardan al momento, sobre la ficha ya guardada."""
        editor = self.editors[number]
        if self.dirty or editor.origin is None:
            self.status.set_text(_("Guarda la ficha antes de añadir datos a un bloque."))
            return
        volume, entry = self.entries[self.current]
        title = dict(r.TEXT_TITLES)[section]
        headings = [row[0].get_text().strip() for row in editor.texts[section]]
        store = ElementStore(self.fixes.path, volume.path, entry.pages, entry.name)
        shown = headings[index] or dict(model.SECTIONS)[section]
        forms = self.baseline.members[number].forms
        names = [model.form_label(form.es_name or form.name, at) for at, form in enumerate(forms)]
        self.block_elements = BlockElements(self.parent_window, store, editor.origin,
                                            boosts.block_keys(title, headings)[index], shown, title,
                                            tuple(names) if boosts.distinct(forms) else ())
        self._close_block()
        # más ancha, con sitio para la imagen en su propia columna (issue #45); sin «transient_for», como el
        # propio Taller (ver su constructor): a una ventana dependiente el escritorio no le deja maximizarse
        window = self.block_window = Gtk.Window(title=shown, application=self.get_application(),
                                                default_width=960, default_height=800, resizable=True)
        window.set_child(scrolled(self.block_elements))
        clicked = editor.block_buttons[section, index]

        def closed(_window):
            has = self.block_has(editor.origin, section, headings, index)
            clicked.set_label(_block_label(section, has))
            self.block_window = None
            return False
        window.connect("close-request", closed)
        window.present()

    def _close_block(self):
        if self.block_window is not None:
            self.block_window.close()

    def add_block(self, number: int, section: str):
        self._change(lambda rec: rec.members[number].texts.setdefault(section, []).append(("", "")))

    def remove_block(self, number: int, section: str, index: int):
        self._change(lambda rec: model.drop_block(rec, number, section, index))

    def shift_block(self, number: int, section: str, index: int, step: int):
        self._change(lambda rec: model.shift_block(rec, number, section, index, step))

    def copy_block(self, number: int, section: str, index: int, target: int):
        self._change(lambda rec: model.copy_block(rec, number, section, index, target))

    # ---- Guardar ---------------------------------------------------------------------------
    def save(self, reviewed: bool, advance: bool = False) -> bool:
        if self.current is None or self.baseline is None:
            return False
        if any(form.wrong for editor in self.editors for form in editor.forms):
            self.status.set_text(_("No se ha guardado: hay características que no se entienden (en rojo)."))
            return False
        volume, entry = self.entries[self.current]
        self._close_block()
        record = self.collect()
        before = self.fixes.get(volume.path, entry.pages)
        checked = reviewed or bool(before and before["reviewed"])
        if checked:   # revisada: las cifras deducidas ya las has comprobado y dejan de llevar «*»
            for statistics in record.statistics:
                for stat in statistics.abilities:
                    stat.deduced = False
        opened = self.baseline
        try:
            if RPG_TRANSLATIONS.exists():   # como estaba antes de integrar en la copia lo corregido en la ficha
                first = RPG_TRANSLATIONS.with_name(RPG_TRANSLATIONS.name + ".antes-de-integrar")
                if not first.exists():
                    shutil.copy2(RPG_TRANSLATIONS, first)   # tal como estaba la primera vez
                shutil.copy2(RPG_TRANSLATIONS, RPG_TRANSLATIONS.with_name(RPG_TRANSLATIONS.name + ".bak"))
            self.fixes.put(volume.path, entry.pages, entry.name, record, checked)
            model.write_names(record, opened, translate.Translations(RPG_TRANSLATIONS), self._name_ident(volume, entry))
            self.fixes.move_elements(volume.path, entry.pages, entry.name,
                                     [getattr(member, "origin", None) for member in record.members])
            self.fixes.follow_blocks(volume.path, entry.pages, entry.name, _moved_blocks(opened, record))
            self.fixes.move_forms(volume.path, entry.pages, entry.name,
                                  {at: member.form_origins for at, member in enumerate(record.members)
                                   if hasattr(member, "form_origins")})
            for at, member in enumerate(record.members):
                self.fixes.set_form_data(volume.path, entry.pages, entry.name, at, getattr(member, "form_data", {}))
            model.forget_sheet_edits(record, translate.Translations(RPG_TRANSLATIONS), self.sheet_ident)
            self.sheet_ident = f"{self.sheet_ident.removesuffix(':fixed')}:fixed"
        except (rpgfixes.FixesError, OSError) as error:
            self.status.set_text(_("No se ha podido guardar: {error}").format(error=error))
            return False
        for at, (editor, member) in enumerate(zip(self.editors, record.members, strict=True)):
            editor.origin = member.origin = at
            member.form_origins = list(range(len(editor.forms)))
            for place, form in enumerate(editor.forms):
                form.origin = place
        self.baseline = record
        if checked:   # lo que se ve parte ya de lo guardado, sin las marcas
            self._change(lambda shown: [setattr(stat, "deduced", False) for statistics in shown.statistics
                                        for stat in statistics.abilities])
            self.baseline = self.collect()
        self.unsaved.set_visible(False)
        self._name_row(self.current)
        self._mark(self.current)
        self._count()
        if self.on_saved is not None:
            self.on_saved()
        self.status.set_text(_("Guardada como revisada.") if reviewed else _("Cambios guardados."))
        if advance:
            self._advance()
        return True

    def _advance(self):
        """La siguiente de la lista, según lo que estés viendo (filtro y búsqueda)."""
        for number in range(self.current + 1, len(self.entries)):
            if self._visible(self.rows.get_row_at_index(number)):
                self.open_entry(number)
                break
        self.refilter()

    def ask_revert(self):
        if self.current is None:
            return
        volume, entry = self.entries[self.current]
        if self.fixes.get(volume.path, entry.pages) is None and not self.dirty:
            self.revert()   # no hay nada tuyo que perder
            return
        confirm.ask(self, _("Se borrarán tus cambios de esta ficha y su marca de revisada: vuelve a lo leído."),
                    self.revert)

    def revert(self):
        if self.current is None:
            return
        number = self.current
        volume, entry = self.entries[number]
        self.fixes.remove(volume.path, entry.pages)
        self._mark(number)
        self._count()
        self.current, self.baseline = None, None
        self.unsaved.set_visible(False)
        self.open_entry(number)

    def _resolve(self, keep: bool):
        if keep and not self.save(reviewed=False):
            return
        if not keep:
            self.baseline = None
        self.unsaved.set_visible(False)
        pending, self._pending = self._pending, None
        if pending:
            pending()

    def _stay(self):
        self.unsaved.set_visible(False)
        self._pending = None
        if self.current is not None:
            self.rows.select_row(self.rows.get_row_at_index(self.current))

    def _closing(self, _window) -> bool:
        if not self.dirty:
            return False
        self._pending = self.close
        self.unsaved.set_visible(True)
        return True

    def _key(self, _controller, value, _code, state) -> bool:
        if value == Gdk.KEY_F2 and (row := self.rows.get_selected_row()) is not None:
            self.start_rename(row.get_index())
            return True
        if state & Gdk.ModifierType.CONTROL_MASK and value in (Gdk.KEY_s, Gdk.KEY_S):
            self.save(reviewed=False)
            return True
        return False

    # ---- Exportar e importar ---------------------------------------------------------------
    def export_dialog(self):
        def chosen(dialog, result):
            try:
                target = dialog.save_finish(result)
            except GLib.Error:
                return
            self.export(Path(target.get_path()))
        Gtk.FileDialog(title=_("Exportar tus correcciones e imágenes"), initial_name="fichas-tsr.zip").save(self, None, chosen)

    def export(self, target: Path):
        if target.resolve() == self.fixes.path.resolve():   # perdería las rutas de tus libros
            self.status.set_text(_("Elige otro sitio: ese es el índice que usa Gnometeca."))
            return
        try:
            pictures = self.fixes.export(target)
        except (rpgfixes.FixesError, OSError) as error:
            self.status.set_text(_("No se ha podido exportar: {error}").format(error=error))
            return
        pending = _(" Ojo: la ficha abierta tiene cambios sin guardar, que no van.") if self.dirty else ""
        self.status.set_text(_("Exportadas {books} fichas y {pictures} imágenes a «{name}».").format(
            books=len(self.fixes.entries), pictures=pictures, name=target.name) + pending)

    def import_dialog(self):
        if self.dirty:
            self.status.set_text(_("Guarda o descarta los cambios de esta ficha antes de importar."))
            return
        json_files = Gtk.FileFilter(name="ZIP o JSON", patterns=["*.zip", "*.json"])
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(json_files)

        def chosen(dialog, result):
            try:
                source = dialog.open_finish(result)
            except GLib.Error:
                return
            self.import_file(Path(source.get_path()))
        Gtk.FileDialog(title=_("Importar correcciones (las repetidas se sustituyen)"), filters=filters).open(
            self, None, chosen)

    def import_file(self, source: Path):
        try:
            new, replaced = self.fixes.merge(source)
        except (rpgfixes.FixesError, OSError) as error:
            self.status.set_text(str(error))
            return
        for number in range(len(self.entries)):
            self._mark(number)
        self._count()
        self.refilter()
        self.status.set_text(_("Importadas: {new} nuevas y {replaced} sustituidas.").format(new=new, replaced=replaced))
        if self.current is not None:
            number, self.current, self.baseline = self.current, None, None
            self.open_entry(number)
        self._convert_ids()
        self._convert_tipos()

    def _convert_ids(self):
        """Si hay poderes, objetos o añadidos con nombre propio de antes de este cambio, los convierte: primero una
        copia de seguridad que no se borra sola, luego, si aceptas, el identificador interno de cada uno."""
        changed = self.fixes.preview_ids()
        if not changed:
            return
        try:
            get_dir = getattr(self.parent_window, "_backup_dir", None)
            folder = get_dir() if get_dir is not None else None
            if folder is not None:
                backup_module.create(folder, backup_module.CONVERT, backup_module.rpg_sources(), version=__version__)
            else:
                self._copy_before_ids()
        except backup_module.BackupError:
            try:
                self._copy_before_ids()
            except OSError:
                self.status.set_text(_("No se ha podido hacer una copia de seguridad: no se convierte nada."))
                return
        except OSError:
            self.status.set_text(_("No se ha podido hacer una copia de seguridad: no se convierte nada."))
            return
        dialog = Gtk.AlertDialog(
            message=_("¿Dar identificador interno a lo que lo necesita?"),
            detail=_("Se va a dar identificador interno, estable aunque lo renombres o lo traduzcas, a {count} "
                     "poderes, objetos y añadidos con nombre propio de tus fichas. Ya tienes una copia de seguridad "
                     "antes de este cambio.").format(count=changed),
            buttons=[_("Más tarde"), _("Convertir")], cancel_button=0, default_button=1)

        def answered(source, result):
            try:
                chosen = source.choose_finish(result)
            except GLib.Error:
                return
            if chosen == 1:
                self.fixes.apply_ids()
                self.status.set_text(_("Identificadores internos añadidos."))
                if self.current is not None:
                    number, self.current, self.baseline = self.current, None, None
                    self.open_entry(number)
        dialog.choose(self, None, answered)

    def _copy_before_ids(self) -> None:
        """Lo que queda si no hay (o falla) una copia de seguridad de verdad: el índice junto a sí mismo, para no
        convertir nada sin haberlo guardado antes."""
        backup = self.fixes.path.with_name(f"{self.fixes.path.name}.antes-de-ids")
        if not backup.exists():
            shutil.copy2(self.fixes.path, backup)

    def _convert_tipos(self):
        """Si hay poderes repartidos en varias entradas de un mismo bloque, con guardas o con datos sueltos de antes
        de este cambio, los convierte: primero una copia de seguridad que no se borra sola, luego, si aceptas, sus
        aspectos (ver issues #36, #37 y #45)."""
        changed = self.fixes.preview_tipos()
        if not changed:
            return
        try:
            get_dir = getattr(self.parent_window, "_backup_dir", None)
            folder = get_dir() if get_dir is not None else None
            if folder is not None:
                backup_module.create(folder, backup_module.CONVERT, backup_module.rpg_sources(), version=__version__)
            else:
                self._copy_before_tipos()
        except backup_module.BackupError:
            try:
                self._copy_before_tipos()
            except OSError:
                self.status.set_text(_("No se ha podido hacer una copia de seguridad: no se convierte nada."))
                return
        except OSError:
            self.status.set_text(_("No se ha podido hacer una copia de seguridad: no se convierte nada."))
            return
        dialog = Gtk.AlertDialog(
            message=_("¿Unificar en un único Poder, con sus aspectos?"),
            detail=_("Se van a fundir los poderes repartidos en varias entradas de un mismo bloque del libro y a "
                     "dar sus aspectos (Ataque, Defensa o Alteración) a {count} poderes y objetos de tus fichas, a "
                     "partir de sus datos. Ya tienes una copia de seguridad antes de este cambio; revisa los "
                     "aspectos propuestos de cada uno después.").format(count=changed),
            buttons=[_("Más tarde"), _("Unificar")], cancel_button=0, default_button=1)

        def answered(source, result):
            try:
                chosen = source.choose_finish(result)
            except GLib.Error:
                return
            if chosen == 1:
                self.fixes.apply_tipos()
                self.status.set_text(_("Poderes unificados y con sus aspectos."))
                if self.current is not None:
                    number, self.current, self.baseline = self.current, None, None
                    self.open_entry(number)
        dialog.choose(self, None, answered)

    def _copy_before_tipos(self) -> None:
        """Lo que queda si no hay (o falla) una copia de seguridad de verdad: el índice junto a sí mismo, para no
        convertir nada sin haberlo guardado antes."""
        backup = self.fixes.path.with_name(f"{self.fixes.path.name}.antes-de-tipos")
        if not backup.exists():
            shutil.copy2(self.fixes.path, backup)


def main() -> int:
    app = Gtk.Application(application_id="io.github.seguidodoblado.Gnometeca.Taller")

    def activate(application):
        window = application.get_active_window()
        if window is None:
            window = Workshop(application)
        window.present()
    app.connect("activate", activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
