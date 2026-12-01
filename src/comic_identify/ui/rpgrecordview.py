"""La ficha de un personaje del juego de rol: el gráfico de sus características, las tablas (con sus niveles), los datos
y los textos; la traducción cuando se pide y tus correcciones."""
import time
from pathlib import Path
from threading import Thread

from .. import assistant, glossary, translate
from ..i18n import _, ngettext, spanish_interface
from ..naming import FLAGS
from ..rpgrecord import (
    ABILITIES,
    RANKS,
    TEXT_TITLES,
    Member,
    Record,
    Statistics,
    corrected,
    sections,
)
from ..settings import RPG_TRANSLATIONS
from .rpgchart import RankChart
from .uatu import PREFERRED_MODEL
from .widgets import GLib, Gtk, MetaTable, Pango, icon_button, later, meta_cell

STACKED = 60   # un dato más largo que esto va bajo su etiqueta


def ability_names() -> dict[str, str]:
    return dict(zip(ABILITIES, (_("Lucha"), _("Agilidad"), _("Fuerza"), _("Resistencia"), _("Razón"), _("Intuición"),
                                _("Voluntad")), strict=True))


def rank_name(rank: str) -> str:
    """El nombre del rango en el idioma de la aplicación; en inglés, el de los libros."""
    return {"FE": _("Endeble"), "PR": _("Pobre"), "TY": _("Típico"), "GD": _("Bueno"), "EX": _("Excelente"),
            "RM": _("Notable"), "IN": _("Increíble"), "AM": _("Asombroso"), "MN": _("Monstruoso"),
            "UN": _("Sobrenatural"), "SHX": "Shift X", "SHY": "Shift Y", "SHZ": "Shift Z", "CL1000": "Class 1000",
            "CL3000": "Class 3000", "CL5000": "Class 5000"}.get(rank, "")


def verdict(statistics: Statistics) -> tuple[str, str]:
    """(qué decir de la comprobación, su estilo)."""
    if statistics.checks:
        return _("✓ Las sumas de salud y karma cuadran."), "success"
    if statistics.unsummable:
        return _("No se puede comprobar: el libro no da una cifra fija de salud o de karma."), "dim-label"
    return _("Revisar: faltan valores o las sumas no cuadran. Compruébalo en la página."), "warning"


def section_names() -> dict[str, str]:
    return {"powers": _("Poderes"), "talents": _("Talentos"), "contacts": _("Contactos"),
            "roleplaying": _("Interpretación"), "history": _("Historia"), "notes": _("Notas")}


def background_names() -> dict[str, str]:
    return {"Real Name": _("Nombre real"), "Occupation": _("Ocupación"), "Legal Status": _("Situación legal"),
            "Identity": _("Identidad"), "Other Known Aliases": _("Otros alias"),
            "Place of Birth": _("Lugar de nacimiento"), "Marital Status": _("Estado civil"),
            "Known Relatives": _("Parientes conocidos"), "Base of Operations": _("Base de operaciones"),
            "Past Group Affiliations": _("Grupos anteriores"), "Past Group Affiliation": _("Grupos anteriores"),
            "Present Group Affiliations": _("Grupo actual"), "Present Group Affiliation": _("Grupo actual"),
            "Group Affiliation": _("Grupo")}


def _text(text: str, style: str = ""):
    return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True,
                     max_width_chars=40, css_classes=[style] if style else [])


def _value(text: str):
    return meta_cell(text, "meta-value", selectable=True, hexpand=True)


def _statistics_table(statistics: Statistics):
    table = MetaTable()
    table.head(meta_cell(_("Características"), "meta-heading"))
    names = ability_names()
    for letter, stat in zip(ABILITIES, statistics.abilities, strict=True):
        if stat.number is None and not stat.rank:
            shown = _("No se ha podido leer")
        else:
            shown = " · ".join(part for part in (rank_name(stat.rank) or _("Rango por revisar"),
                                                 f"{stat.rank} {stat.number}".strip() if stat.number is not None
                                                 else stat.rank) if part)
            if stat.deduced:
                shown += " *"
        table.row(names[letter], _value(shown))
    for label, value in ((_("Salud"), statistics.health), (_("Karma"), statistics.karma),
                         (_("Recursos"), statistics.resources), (_("Popularidad"), statistics.popularity)):
        if value not in (None, ""):
            table.row(label, _value(str(value)))
    return table.grid


def scale_legend(rings: int) -> str:
    """Qué es cada anillo del gráfico, de dentro afuera."""
    return _("Anillos, de dentro afuera: {ranks}").format(ranks=" · ".join(
        f"{number} {rank_name(rank)}" for number, rank in enumerate(list(RANKS)[:rings], 1)))


class RecordView(Gtk.Box):
    """La ficha entera de una entrada. `window` es la ventana (ajustes y trabajos en marcha); `ident` reconoce la ficha
    para tus correcciones, aunque la página se lea otro día de otra forma. Con varios personajes o formas, un
    desplegable para elegir cuál se ve."""

    def __init__(self, window, record: Record, ident: str):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.window, self.ident = window, ident
        self.original, self.editing, self.problem = False, False, ""
        self.members = [member for member in record.members if member.statistics or member.background or member.texts]
        self.index = 0
        if not record.reliable:
            self.append(_text(_("En esta ficha de grupo no se ha podido separar con seguridad lo de cada personaje: "
                                "abajo tienes sus páginas."), "warning"))
            return
        if not self.members:
            self.append(_text(_("No se ha podido leer el texto de esta ficha: abajo tienes sus páginas."),
                              "dim-label"))
            return
        self.append(_text(_("Leído de la página con reconocimiento de texto: puede tener erratas."), "dim-label"))
        if len(self.members) > 1:
            self.picker = Gtk.DropDown.new_from_strings(
                [member.name.title() or _("Personaje {number}").format(number=number)
                 for number, member in enumerate(self.members, 1)])
            self.picker.connect("notify::selected", self._picked)
            self.append(self.picker)
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.append(self.holder)
        self.redraw()

    def _picked(self, picker, _property):
        self.index, self.editing, self.problem = picker.get_selected(), False, ""
        self.redraw()

    @property
    def member_ident(self) -> str:
        return f"{self.ident}:{self.index}"

    def _saved(self) -> translate.Translations:
        return translate.Translations(RPG_TRANSLATIONS)

    # ---- Lo que se enseña ----------------------------------------------------------------
    def redraw(self):
        while (child := self.holder.get_first_child()) is not None:
            self.holder.remove(child)
        member: Member = self.members[self.index]
        saved = self._saved()
        original = sections(member)
        spanish, complete, automatic = None, False, None
        if spanish_interface() and original:
            automatic = saved.get(original)
            complete = automatic is not None or not glossary.pending(original)
            automatic = automatic or glossary.localize(original)
            spanish = translate.with_edits(original, automatic, saved.edits(self.member_ident))
        # sin interfaz en español no hay traducción, pero tus correcciones valen igual
        own = translate.with_edits(original, original, saved.edits(self.member_ident))
        shown = original if self.original else spanish if spanish is not None else own
        base = automatic if automatic is not None else original
        statistics = member.statistics
        if statistics is not None and not self.original:
            statistics = corrected(statistics, saved.edits(f"{self.member_ident}:stats"))
        if self.editing:
            self._show_editor(member, original, base, shown, statistics)
            return
        if statistics is not None:
            chart = RankChart(statistics, ability_names())
            self.chart = chart
            self.holder.append(chart)
            self.holder.append(_text(scale_legend(chart.rings), "dim-label"))
            self.holder.append(_statistics_table(statistics))
            message, style = verdict(statistics)
            self.holder.append(_text(message, style))
            if any(stat.deduced for stat in statistics.abilities):
                self.holder.append(_text(_("* La cifra no se leyó bien: sale de la suma del juego y coincide con su "
                                           "rango."), "dim-label"))
        self._append_actions(original, spanish is not None, complete)
        if self.problem:
            self.holder.append(_text(_("No se ha podido traducir: {problem}").format(problem=self.problem),
                                     "warning"))
        self._append_sections(original, shown)
        notes = []
        if spanish is not None and not self.original:
            if not complete:
                notes.append(_("Los textos siguen en inglés hasta que pidas su traducción."))
            elif glossary.pending(original):
                notes.append(_("La traducción la ha hecho tu asistente y puede no ser fiel."))
        corrections = 0 if self.original else (len(saved.edits(self.member_ident))
                                               + len(saved.edits(f"{self.member_ident}:stats")))
        if corrections:
            notes.append(ngettext("Con {count} dato corregido por ti.", "Con {count} datos corregidos por ti.",
                                  corrections).format(count=corrections))
        if notes:
            self.holder.append(_text(" ".join(notes), "dim-label"))

    def _append_actions(self, original: list, translatable: bool, complete: bool):
        bar = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        if translatable:
            box = Gtk.Box(css_classes=["linked"])
            first = Gtk.ToggleButton(label=FLAGS["es"], active=not self.original, tooltip_text=_("En español"))
            second = Gtk.ToggleButton(label=FLAGS["us"], active=self.original, group=first,
                                      tooltip_text=_("Original"))
            for button, wanted in ((first, False), (second, True)):
                button.add_css_class("handbook-flag")
                button.connect("clicked", lambda _b, w=wanted: self._language(w))
                box.append(button)
            bar.append(box)
        if not self.original:
            self.edit_button = icon_button(("document-edit-symbolic",), _("Editar"), css_classes=["handbook-edit"],
                                           tooltip_text=_("Corrige a mano lo que se haya leído o traducido mal"))
            self.edit_button.connect("clicked", lambda _b: self._set_editing(True))
            bar.append(self.edit_button)
        self.holder.append(bar)
        if translatable and not complete and not self.original:
            self.holder.append(self._translate_button(original))

    def _append_sections(self, original: list, shown: list):
        """Los datos personales en una tabla; cada apartado de texto, plegable. Los rótulos salen del original, que es lo
        que no cambia al traducir."""
        titles = {title: section_names()[name] for name, title in TEXT_TITLES}
        labels = background_names()
        for source, section in zip(original, shown, strict=True):
            if source.title == "Background":
                table = MetaTable()
                table.head(meta_cell(_("Datos personales"), "meta-heading"))
                for (label, _old), (_name, value) in zip(source.fields, section.fields, strict=True):
                    if len(value) > STACKED:
                        table.stacked(labels.get(label, label), _value(value))
                    else:
                        table.row(labels.get(label, label), _value(value or "—"), wrap_label=True)
                self.holder.append(table.grid)
                continue
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6)
            for (subtitle, _old), (_name, value) in zip(source.fields, section.fields, strict=True):
                if subtitle != source.title:
                    body.append(_text(subtitle, "heading"))
                if value:
                    body.append(_text(value, "char-text"))
            self.holder.append(Gtk.Expander(label=titles[source.title], child=body,
                                            expanded=source.title in ("Powers", "Talents", "Contacts")))

    def _language(self, original: bool):
        self.original = original
        self.redraw()

    # ---- Traducir, solo cuando lo pides --------------------------------------------------
    def _translate_button(self, original: list):
        window = self.window
        name = window.settings.shown_name
        model = window.settings.translate_model or window.settings.assistant_model or PREFERRED_MODEL
        job = translate.Translations.key(original)
        button = Gtk.Button(label=_("Traducir con {name}").format(name=name), halign=Gtk.Align.CENTER, tooltip_text=_(
            "Envía al modelo «{model}» de tu asistente los datos y textos de este personaje que siguen en inglés (no "
            "las páginas). La traducción se guarda en tu equipo").format(model=model))
        self.translate_button = button
        if job in window._rpg_jobs:   # en marcha, aunque hayas salido y vuelto: no se pide dos veces
            self._waiting(button, job, name)
            return button

        def go(_button):
            if job in window._rpg_jobs:
                return
            window._rpg_jobs[job] = time.monotonic()
            self.problem = ""
            self.redraw()
            work = Path(GLib.get_user_cache_dir()) / "comic-identify" / "translate"

            def run():
                try:
                    found, problem = translate.translate(list(assistant.AGENT_COMMAND), work, original, model), ""
                except translate.TranslationError as error:
                    found, problem = None, str(error)
                later(self._translated, job, original, found, problem)
            Thread(target=run, daemon=True).start()
        button.connect("clicked", go)
        return button

    def _waiting(self, button, job: str, name: str):
        """El botón, apagado y con el tiempo que lleva: tarda, y así se ve que sigue en marcha."""
        jobs = self.window._rpg_jobs

        def tick() -> bool:
            if job not in jobs:
                return False
            seconds = int(time.monotonic() - jobs[job])
            button.set_label(_("{name} está traduciendo… {time}").format(name=name,
                                                                          time=f"{seconds // 60}:{seconds % 60:02}"))
            return button.get_parent() is not None or seconds == 0
        button.set_sensitive(False)
        tick()
        GLib.timeout_add_seconds(1, tick)

    def _translated(self, job: str, original: list, found: list | None, problem: str):
        self.window._rpg_jobs.pop(job, None)
        if found is not None:
            self._saved().store(original, found)   # aunque ya mires otra cosa
        # puede que ahora se vea otra vista de la misma ficha (saliste y volviste); mientras editas no se redibuja
        view = self.window._rpg_view or self
        if translate.Translations.key(sections(view.members[view.index])) == job and not view.editing:
            view.problem = problem
            view.redraw()

    # ---- Tus correcciones ----------------------------------------------------------------
    def _set_editing(self, editing: bool):
        self.editing = editing
        self.redraw()

    def _show_editor(self, member: Member, original: list, base: list, shown: list, statistics):
        ranks = ["", *RANKS]
        self.stat_fields: dict = {}
        self.text_fields: dict = {}
        self.holder.append(self._editor_buttons(member, original, base))
        if statistics is not None:
            table = MetaTable()
            table.head(meta_cell(_("Características"), "meta-heading"))
            names = ability_names()
            for letter, stat in zip(ABILITIES, statistics.abilities, strict=True):
                line = Gtk.Box(spacing=6, css_classes=["meta-cell"], hexpand=True)
                rank = Gtk.DropDown.new_from_strings(
                    [f"{rank_name(code)} ({code})" if code else _("(sin rango)") for code in ranks])
                rank.set_selected(ranks.index(stat.rank) if stat.rank in ranks else 0)
                number = Gtk.Entry(text="" if stat.number is None else str(stat.number), width_chars=5,
                                   max_width_chars=5, input_purpose=Gtk.InputPurpose.DIGITS)
                line.append(rank)
                line.append(number)
                self.stat_fields[letter] = (rank, number)
                table.row(names[letter], line)
            for name, label, value in (("health", _("Salud"), statistics.health),
                                       ("karma", _("Karma"), statistics.karma),
                                       ("resources", _("Recursos"), statistics.resources),
                                       ("popularity", _("Popularidad"), statistics.popularity)):
                entry = Gtk.Entry(text="" if value is None else str(value), hexpand=True, width_chars=8,
                                  css_classes=["meta-cell", "meta-edit"])
                self.stat_fields[name] = entry
                table.row(label, entry)
            self.holder.append(table.grid)
        keys = iter(translate.fields(original))
        labels = background_names()
        titles = {title: section_names()[name] for name, title in TEXT_TITLES}
        for source, section in zip(original, shown, strict=True):
            table = MetaTable()
            table.head(meta_cell(_("Datos personales") if source.title == "Background" else titles[source.title],
                                 "meta-heading"))
            for (label, _old), (_name, value) in zip(source.fields, section.fields, strict=True):
                cell = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, hexpand=True, top_margin=4, bottom_margin=4,
                                    left_margin=8, right_margin=8, accepts_tab=False,
                                    css_classes=["meta-cell", "meta-edit"])
                cell.get_buffer().set_text(value)
                self.text_fields[next(keys)] = cell
                table.stacked(titles.get(label, labels.get(label, label)), cell)
            self.holder.append(table.grid)
        self.holder.append(self._editor_buttons(member, original, base))

    def _editor_buttons(self, member: Member, original: list, base: list):
        box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        keep = Gtk.Button(label=_("Guardar cambios"), css_classes=["suggested-action"])
        keep.connect("clicked", lambda _b: self._save_edits(member, original, base))
        self.save_button = keep
        cancel = Gtk.Button(label=_("Cancelar"))
        cancel.connect("clicked", lambda _b: self._set_editing(False))
        box.append(keep)
        box.append(cancel)
        saved = self._saved()
        if saved.edits(self.member_ident) or saved.edits(f"{self.member_ident}:stats"):
            undo = Gtk.Button(label=_("Quitar mis correcciones"), tooltip_text=_(
                "Vuelve a lo leído y traducido automáticamente"))

            def restore(_button):
                again = self._saved()
                again.forget_edits(self.member_ident)
                again.forget_edits(f"{self.member_ident}:stats")
                self._set_editing(False)
            undo.connect("clicked", restore)
            box.append(undo)
        return box

    def _save_edits(self, member: Member, original: list, base: list):
        saved = self._saved()
        typed = {}
        for name, view in self.text_fields.items():
            buffer = view.get_buffer()
            typed[name] = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()
        if typed:
            saved.edit(self.member_ident, original, base, typed)
        if member.statistics is not None and self.stat_fields:
            ranks, read, edits = ["", *RANKS], member.statistics, {}
            for at, letter in enumerate(ABILITIES):
                rank, number = self.stat_fields[letter]
                value = f"{ranks[rank.get_selected()]} {number.get_text().strip()}"
                old = read.abilities[at]
                if value != f"{old.rank} {'' if old.number is None else old.number}":
                    edits[letter] = value
            for name in ("health", "karma", "resources", "popularity"):
                value, old = self.stat_fields[name].get_text().strip(), getattr(read, name)
                if value != ("" if old is None else str(old)):
                    edits[name] = value
            saved.replace_edits(f"{self.member_ident}:stats", edits)
        self._set_editing(False)
