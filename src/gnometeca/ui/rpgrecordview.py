"""La ficha de un personaje del juego de rol: el gráfico de sus características, las tablas (con sus niveles), los datos
y los textos; la traducción cuando se pide y tus correcciones."""
import time
from pathlib import Path
from threading import Thread

from .. import glossary, translate
from ..i18n import _, ngettext, spanish_interface
from ..naming import FLAGS
from ..rpgrecord import (
    ABILITIES,
    HUMAN_STEPS,
    RANKS,
    TEXT_TITLES,
    Member,
    Record,
    Statistics,
    corrected,
    missing_spanish,
    rank_step,
    sections,
    written_spanish,
)
from ..rpgrecord import (
    stat as read_stat,
)
from ..rpgworkshop import form_label
from ..settings import RPG_TRANSLATIONS
from .constants import RANK_PALETTE
from .rpgchart import RankChart
from .uatu import PREFERRED_MODEL
from .widgets import (
    Gdk,
    GLib,
    Gtk,
    MetaTable,
    Pango,
    later,
    meta_cell,
    pick_icon,
    release_focus,
)
from .wrapline import WrapLine

STACKED = 60   # un dato más largo que esto va bajo su etiqueta
SIDE_BY_SIDE = 700   # desde ese ancho, el gráfico y la tabla de características van a la par
RANK_COLORS = len(RANK_PALETTE)   # un color por nivel, hasta Class 5000


def ability_names() -> dict[str, str]:
    return dict(zip(ABILITIES, (_("Lucha"), _("Agilidad"), _("Fuerza"), _("Resistencia"), _("Razón"), _("Intuición"),
                                _("Voluntad")), strict=True))


def rank_name(rank: str) -> str:
    """El nombre del rango en el idioma de la aplicación; en inglés, el de los libros."""
    return {"FE": _("Endeble"), "PR": _("Pobre"), "TY": _("Típico"), "GD": _("Bueno"), "EX": _("Excelente"),
            "RM": _("Notable"), "IN": _("Increíble"), "AM": _("Asombroso"), "MN": _("Monstruoso"),
            "UN": _("Sobrenatural"), "SHX": "Shift X", "SHY": "Shift Y", "SHZ": "Shift Z", "CL1000": "Class 1000",
            "CL3000": "Class 3000", "CL5000": "Class 5000"}.get(rank, "")


# como vienen en los libros: de aquí salen las siglas (no se traducen)
RANK_ENGLISH = {"FE": "Feeble", "PR": "Poor", "TY": "Typical", "GD": "Good", "EX": "Excellent", "RM": "Remarkable",
                "IN": "Incredible", "AM": "Amazing", "MN": "Monstrous", "UN": "Unearthly", "SHX": "Shift X",
                "SHY": "Shift Y", "SHZ": "Shift Z", "CL1000": "Class 1000", "CL3000": "Class 3000",
                "CL5000": "Class 5000"}
ABILITY_ENGLISH = dict(zip(ABILITIES, ("Fighting", "Agility", "Strength", "Endurance", "Reason", "Intuition", "Psyche"),
                           strict=True))


def verdict(statistics: Statistics) -> tuple[str, str]:
    """(qué decir de la comprobación, su estilo)."""
    if statistics.checks:
        return _("✓ Las sumas de salud y karma cuadran."), "taller-good"
    if statistics.unsummable:
        return _("No se puede comprobar: el libro no da una cifra fija de salud o de karma."), "dim-label"
    return _("Revisar: faltan valores o las sumas no cuadran. Compruébalo en la página."), "taller-bad"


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


def _value(text: str, step: int | None = None):
    """`step`: el nivel de la escala, para pintar la celda de su color; sin él, como las demás."""
    color = [f"rank-{min(step, RANK_COLORS)}"] if step else []
    return meta_cell(text, "meta-value", *color, selectable=True, hexpand=True)


def _shown_stat(stat) -> str:
    if stat.number is None and not stat.rank:
        return _("No se ha podido leer")
    return " · ".join(part for part in (rank_name(stat.rank) or _("Rango por revisar"),
                                        f"{stat.rank} {stat.number}".strip() if stat.number is not None
                                        else stat.rank) if part)


def _statistics_table(statistics: Statistics, versus: Statistics | None = None, heading: bool = True):
    """Con `versus`, cada dato distinto lleva debajo el de la forma con la que se compara. `heading`: el título dentro de
    la tabla; si ya va en el apartado plegable que la contiene, sobra."""
    table = MetaTable()
    if heading:
        table.head(meta_cell(_("Características"), "meta-heading"))
    names = ability_names()
    for at, (letter, stat) in enumerate(zip(ABILITIES, statistics.abilities, strict=True)):
        shown = _shown_stat(stat)
        if stat.deduced:
            shown += " *"
        other = versus.abilities[at] if versus is not None else None
        if other is not None and (other.rank, other.number) != (stat.rank, stat.number):
            shown += f"\n┄ {_shown_stat(other)}"
        table.row(names[letter], _value(shown, rank_step(stat)))
    for field, label in (("health", _("Salud")), ("karma", _("Karma")), ("resources", _("Recursos")),
                         ("popularity", _("Popularidad"))):
        value = getattr(statistics, field)
        other = getattr(versus, field) if versus is not None else None
        if value not in (None, "") or other not in (None, ""):
            shown = "—" if value in (None, "") else str(value)
            if other not in (None, "") and other != value:
                shown += f"\n┄ {other}"
            # los recursos son un rango («GD (10)»); las demás, cifras sueltas
            ranked = read_stat(str(value)) if field == "resources" and value else None
            table.row(label, _value(shown, rank_step(ranked) if ranked else None))
    return table.grid


def rank_scope(rank: str) -> str:
    """Hasta dónde llega un nivel, en pocas palabras. Es un resumen orientativo nuestro, no el texto de los libros."""
    return {"FE": _("Muy por debajo de lo normal en una persona."),
            "PR": _("Algo por debajo de la media."),
            "TY": _("Lo normal en una persona adulta."),
            "GD": _("Por encima de la media: alguien en forma o preparado."),
            "EX": _("Propio de un atleta o de un experto."),
            "RM": _("Excepcional: al nivel de los mejores del mundo."),
            "IN": _("En el límite de lo humano, o ya más allá."),
            "AM": _("Claramente sobrehumano."),
            "MN": _("Sobrehumano a gran escala: pocos llegan."),
            "UN": _("Poder de otro mundo, que roza lo divino."),
            "SHX": _("El primer escalón por encima de lo sobrenatural: poder propio de seres de otro plano o de dioses "
                     "menores."),
            "SHY": _("Poder divino: el de los grandes dioses y de quienes se les acercan."),
            "SHZ": _("El techo de lo que un solo ser puede hacer sin salir de la escala de los dioses; por encima solo "
                     "quedan los cósmicos."),
            "CL1000": _("Poder capaz de alterar un planeta entero."),
            "CL3000": _("Poder capaz de afectar a un sistema estelar o a una galaxia."),
            "CL5000": _("El máximo: poder capaz de remodelar el universo.")}.get(rank, "")


def scale_table():
    """La leyenda del gráfico: los 16 niveles con su color, su nombre y su alcance, en tres grupos. Se enseñan todos,
    aunque el personaje no llegue tan lejos."""
    table = MetaTable()
    groups = {1: _("Escala corriente"), HUMAN_STEPS + 1: _("Más allá de la escala corriente"),
              HUMAN_STEPS + 4: _("Escala cósmica")}
    for number, (rank, value) in enumerate(RANKS.items(), 1):
        if number in groups:
            table.full(meta_cell(groups[number], "meta-title"))
        name, english = rank_name(rank), RANK_ENGLISH[rank]
        code = f"{rank} {value}" if english == name else f"{english} · {rank} {value}"   # de dónde sale la sigla
        key = meta_cell(f"{number} · {name}\n{code}", "meta-key", "rank-key",
                        f"rank-{min(number, RANK_COLORS)}")
        table.full_row(key, meta_cell(rank_scope(rank), "meta-value", "rank-scope", hexpand=True))
    table.grid.add_css_class("rank-table")
    return table.grid


def _plain(text: str, style: str = ""):
    """Un párrafo que no se puede seleccionar: el que sí, al abrirse la ventana recibe el foco y sale todo marcado."""
    return Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=60, css_classes=[style] if style else [])


def _markup(text: str) -> str:
    return GLib.markup_escape_text(text)


def sums_table(statistics: Statistics | None = None):
    """De dónde salen la salud y el karma; con `statistics`, las cuentas de esa ficha."""
    names = ability_names()
    table = MetaTable()
    for title, letters, total in ((_("Salud"), ABILITIES[:4], statistics.health if statistics else None),
                                  (_("Karma"), ABILITIES[4:], statistics.karma if statistics else None)):
        parts = []   # los sumandos en negrita; la palabra inglesa y su letra, entre paréntesis y en cursiva
        for letter in letters:
            part = f"<b>{_markup(names[letter])}</b>"
            if names[letter] != ABILITY_ENGLISH[letter]:
                part += f" <i>({_markup(ABILITY_ENGLISH[letter])}, {letter})</i>"
            parts.append(part)
        text = " + ".join(parts)
        numbers = ([statistics.abilities[ABILITIES.index(letter)].number for letter in letters]
                   if statistics else [None])
        if all(number is not None for number in numbers):
            line = f"{' + '.join(f'<b>{number}</b>' for number in numbers)} = <b>{sum(numbers)}</b>"
            if total is not None and total != sum(numbers):
                line += " " + _markup(_("(la ficha dice {total})")).format(total=total)
            text += "\n" + _markup(_("En esta ficha: {sum}")).format(sum=line)
        cell = meta_cell("", "meta-value", hexpand=True)
        cell.set_markup(text)
        table.row(title, cell)
    return table.grid


class ScaleWindow(Gtk.Window):
    """La ayuda de las características: cómo se calculan salud y karma, y la escala entera con sus nombres."""

    def __init__(self, parent, rings: int, statistics: Statistics | None = None):
        super().__init__(title=_("Escala de valores"), transient_for=parent, default_width=640, default_height=720)
        content = self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=14,
                                         margin_bottom=14, margin_start=14, margin_end=14)
        content.append(_plain(_("Cómo se calculan la salud y el karma"), "heading"))
        content.append(sums_table(statistics))
        content.append(_plain(_("Se suman los valores de cada característica."), "dim-label"))
        content.append(_plain(_("La escala"), "heading"))
        content.append(_plain(_("Hay {levels} niveles. El gráfico dibuja {rings} anillos, del 1 en el centro hacia fuera, "
                                "y se amplía solo si el personaje llega más lejos de «Sobrenatural».").format(
            levels=len(RANKS), rings=rings), "dim-label"))
        content.append(scale_table())
        self.set_child(Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, value, *_a: self.close() or True if value == Gdk.KEY_Escape else False)
        self.add_controller(keys)


def chart_with_scale(chart: RankChart, statistics: Statistics | None = None) -> Gtk.Widget:
    """El gráfico con un ⓘ en su esquina, como los de Ajustes, que abre la ayuda en su propia ventana: se puede tener
    al lado de la ficha, y ni la empuja ni la tapa."""
    overlay = Gtk.Overlay(child=chart, halign=Gtk.Align.CENTER)
    button = Gtk.Button(icon_name=pick_icon("dialog-information-symbolic"), halign=Gtk.Align.END,
                        valign=Gtk.Align.START, tooltip_text=_("Escala de valores"), has_frame=False)

    def open_help(_button):
        root = button.get_root()
        if (previous := getattr(root, "scale_window", None)) is not None:
            previous.close()   # una sola, y con las cifras de lo que se está viendo
        root.scale_window = ScaleWindow(root, chart.rings, statistics)
        root.scale_window.present()
    button.connect("clicked", open_help)
    overlay.add_overlay(button)
    overlay.scale_button = button
    return overlay


def _text_table(pairs: list):
    """Un apartado de texto en tabla: cada subtítulo (el nombre de un poder) a la izquierda y lo que dice a la derecha;
    lo que no lleva subtítulo, a todo el ancho."""
    table = MetaTable()
    for subtitle, value in pairs:
        if subtitle and value:
            key = meta_cell(subtitle, "meta-key")
            key.set_width_chars(8)
            key.set_max_width_chars(12)   # la descripción se lleva casi todo el ancho
            table.full_row(key, _value(value))
        elif subtitle or value:
            table.full(_value(value) if value else meta_cell(subtitle, "meta-key"))
    table.grid.set_margin_top(6)
    return table.grid


class RecordView(Gtk.Box):
    """La ficha entera de una entrada. `window` es la ventana (ajustes y trabajos en marcha); `ident` reconoce la ficha
    para tus correcciones, aunque la página se lea otro día de otra forma. Con varios personajes o formas, un
    desplegable para elegir cuál se ve."""

    def __init__(self, window, record: Record, ident: str, on_shown=None, on_name=None, side=None, second=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.window, self.ident = window, ident
        self.on_shown = on_shown   # se le dice qué personaje y forma se ven (para tu imagen)
        self.on_name = on_name     # y el nombre en español de ese personaje (vacío si no lo has puesto), y si ves el original
        self.fixed = record.fixed
        self.original, self.editing, self.problem = False, False, ""
        self.folds: dict[str, bool] = {}   # qué apartados has abierto o cerrado
        self.members = [member for member in record.members if member.statistics or member.background or member.texts]
        # su puesto en la ficha entera, que es con el que se guardan las imágenes
        self.positions = [at for at, member in enumerate(record.members)
                          if member.statistics or member.background or member.texts]
        self.index = 0
        self.form = 0   # cuál de sus formas se ve
        self.versus: int | None = None   # con cuál se compara en el gráfico
        if not record.reliable:
            self.append(_text(_("No se ha podido separar con seguridad la información de esta ficha. Compruébala en "
                                "el PDF de arriba."), "warning"))
            return
        if not self.members:
            self.append(_text(_("No se ha podido leer el texto de esta ficha. Compruébala en el PDF de arriba."),
                              "dim-label"))
            return
        # arriba, los selectores y los botones: en `side` (junto a la imagen) si lo hay
        self.top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        (side if side is not None else self).append(self.top)
        self.top.append(_text(_("Ficha revisada y corregida a mano.") if record.fixed else
                          _("Leído de la página con reconocimiento de texto: puede tener erratas."), "dim-label"))
        if len(self.members) > 1:
            self.picker = Gtk.DropDown.new_from_strings(
                [member.name.title() or _("Personaje {number}").format(number=number)
                 for number, member in enumerate(self.members, 1)])
            self.picker.connect("notify::selected", self._picked)
            self.top.append(self.picker)
        self.controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.top.append(self.controls)
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.append(self.holder)
        # los textos, aparte: en ancho van al lado de las características
        self.texts = second if second is not None else self.holder
        self.redraw()

    def _picked(self, picker, _property):
        self.index, self.editing, self.problem = picker.get_selected(), False, ""
        self.form, self.versus = 0, None
        self.redraw()

    def _form_picked(self, picker, _property):
        self.form, self.editing = picker.get_selected(), False
        if self.versus == self.form:
            self.versus = None
        GLib.idle_add(lambda: self.redraw() and False)   # fuera del aviso: al redibujar se quita el propio desplegable

    def _versus_picked(self, picker, _property):
        others = [number for number in range(len(self.members[self.index].forms)) if number != self.form]
        chosen = picker.get_selected()
        self.versus = others[chosen - 1] if chosen else None
        GLib.idle_add(lambda: self.redraw() and False)

    def _stats_ident(self, form: int) -> str:
        return f"{self.member_ident}:stats" + (f":{form}" if form else "")

    @property
    def stats_ident(self) -> str:
        """Con qué se guardan tus correcciones de las características que se ven: la primera forma, como siempre."""
        return self._stats_ident(self.form)

    def form_names(self, forms: list, spanish: bool) -> list[str]:
        saved = self._saved()
        return [form_label((spanish and saved.member_name(saved.form_key(self.member_ident, at))) or form.name, at)
                for at, form in enumerate(forms)]

    def _form_row(self, label: str, names: list[str], selected: int, changed):
        row = Gtk.Box(spacing=8)
        row.append(Gtk.Label(label=label, xalign=0))
        picker = Gtk.DropDown.new_from_strings(names)
        picker.set_hexpand(True)
        picker.set_selected(selected)
        picker.connect("notify::selected", changed)
        row.append(picker)
        self.controls.append(row)
        return picker

    @property
    def member_ident(self) -> str:
        return f"{self.ident}:{self.index}"

    def _saved(self) -> translate.Translations:
        return translate.Translations(RPG_TRANSLATIONS)

    # ---- Lo que se enseña ----------------------------------------------------------------
    def redraw(self):
        release_focus(self)
        release_focus(self.controls)
        for box in dict.fromkeys((self.holder, self.texts, self.controls)):
            while (child := box.get_first_child()) is not None:
                box.remove(child)
        member: Member = self.members[self.index]
        saved = self._saved()
        self.raw = sections(member)   # lo leído del libro, sin tus correcciones del inglés
        fixed = saved.original_edits(self.member_ident)
        original = translate.with_edits(self.raw, self.raw, fixed) if fixed else self.raw
        spanish, complete, automatic = None, False, None
        if spanish_interface() and original:
            automatic = saved.get(original)
            complete = automatic is not None or not glossary.pending(original)
            automatic = automatic or glossary.localize(original)
            by_hand = bool(member.es_background or member.es_texts)
            if by_hand:   # lo escrito a mano en la ficha corregida manda; si está todo, no hay nada que pedir
                automatic = written_spanish(member, automatic)
                complete = complete or not missing_spanish(member)
            spanish = translate.with_edits(original, automatic, saved.edits(self.member_ident))
        # sin interfaz en español no hay traducción, pero tus correcciones valen igual
        own = translate.with_edits(original, original, saved.edits(self.member_ident))
        shown = original if self.original else spanish if spanish is not None else own
        base = automatic if automatic is not None else original
        forms = member.forms
        self.form = min(self.form, max(0, len(forms) - 1))
        if self.on_shown is not None:
            self.on_shown(self.positions[self.index], self.form)
        if self.on_name is not None:
            self.on_name(saved.member_name(self.member_ident), self.original or spanish is None)
        read_statistics = forms[self.form].statistics if forms else None
        statistics = read_statistics
        if statistics is not None and not self.original:
            statistics = corrected(statistics, saved.edits(self.stats_ident))
        if len(forms) > 1:
            names = self.form_names(forms, spanish is not None and not self.original)
            self.form_picker = self._form_row(_("Forma:"), names, self.form, self._form_picked)
            if not self.editing:
                others = [number for number in range(len(forms)) if number != self.form]
                self.versus_picker = self._form_row(
                    _("Comparar con:"), [_("Ninguna"), *(names[number] for number in others)],
                    others.index(self.versus) + 1 if self.versus in others else 0, self._versus_picked)
        if self.editing:
            self._show_editor(member, original, base, shown, statistics)
            return
        # lo que escribiste en una ficha corregida se rehace en el taller, bloque a bloque: aquí no se toca
        again = (complete and saved.get(original) is not None and not (member.es_background or member.es_texts))
        self._append_actions(original, spanish is not None, complete, again)   # arriba: los apartados van seguidos
        versus = None
        if self.versus is not None and self.versus < len(forms):
            versus = forms[self.versus].statistics
            if not self.original:
                versus = corrected(versus, saved.edits(self._stats_ident(self.versus)))
        if statistics is not None:
            chart = RankChart(statistics, ability_names(), versus)
            self.chart = chart
            inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=4)
            drawing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            drawing.append(chart_with_scale(chart, statistics))
            if versus is not None:
                shown_names = self.form_names(forms, spanish is not None and not self.original)
                drawing.append(_text(_("En color, «{shown}»; en línea discontinua (┄), «{other}».").format(
                    shown=shown_names[self.form], other=shown_names[self.versus]),
                    "rank-caption"))
            numbers = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
            numbers.append(_statistics_table(statistics, versus, heading=False))
            message, style = verdict(statistics)
            numbers.append(_text(message, style))
            if any(stat.deduced for stat in statistics.abilities):
                numbers.append(_text(_("* La cifra no se leyó bien: sale de la suma del juego y coincide con su "
                                      "rango."), "dim-label"))
            inside.append(WrapLine(drawing, numbers, SIDE_BY_SIDE))   # a la par si caben
            self.holder.append(self._fold(_("Características"), inside, True))
        if self.problem:
            self.texts.append(_text(_("No se ha podido traducir: {problem}").format(problem=self.problem),
                                     "warning"))
        self._append_sections(original, shown)
        notes = []
        if spanish is not None and not self.original:
            if not complete:
                notes.append(_("Los textos siguen en inglés hasta que pidas su traducción."))
            elif glossary.pending(original) and missing_spanish(member):
                notes.append(_("Traducción automática: puede no ser fiel."))
        corrections = 0 if self.original else (len(saved.edits(self.member_ident))
                                               + len(saved.edits(self.stats_ident)))
        if corrections:
            notes.append(ngettext("Con {count} dato corregido por ti.", "Con {count} datos corregidos por ti.",
                                  corrections).format(count=corrections))
        if notes:
            self.texts.append(_text(" ".join(notes), "dim-label"))

    def _append_actions(self, original: list, translatable: bool, complete: bool, again: bool = False):
        bar = Gtk.Box(spacing=12, halign=Gtk.Align.START)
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
        self.edit_button = self.window._round_edit_button()
        self.edit_button.connect("clicked", lambda _b: self._set_editing(True))
        bar.append(self.edit_button)
        waiting = None
        if translatable and (again or not complete) and not self.original:
            translator, waiting = self._translate_button(original, again)
            bar.append(translator)
        self.controls.append(bar)
        if waiting is not None:
            self.controls.append(waiting)

    def _append_sections(self, original: list, shown: list):
        """Los datos personales en una tabla; cada apartado de texto, plegable. Los rótulos salen del original, que es lo
        que no cambia al traducir."""
        titles = {title: section_names()[name] for name, title in TEXT_TITLES}
        labels = background_names()
        for source, section in zip(original, shown, strict=True):
            if source.title == "Background":
                table = MetaTable()
                for (label, _old), (_name, value) in zip(source.fields, section.fields, strict=True):
                    if len(value) > STACKED:
                        table.stacked(labels.get(label, label), _value(value))
                    else:
                        table.row(labels.get(label, label), _value(value or "—"), wrap_label=True)
                self.texts.append(self._fold(_("Datos personales"), table.grid, True))
                continue
            pairs = [("" if subtitle == source.title else (name if self.fixed and not self.original else subtitle),
                      value)
                     for (subtitle, _old), (name, value) in zip(source.fields, section.fields, strict=True)]
            self.texts.append(self._fold(titles[source.title], _text_table(pairs),
                                          source.title in ("Powers", "Talents", "Contacts")))

    def _fold(self, title: str, child, expanded: bool):
        """Un apartado plegable, con su título. Lo que abres o cierras se recuerda aunque la ficha se redibuje (al
        traducir o al editar)."""
        label = Gtk.Label(label=title, xalign=0, hexpand=True, css_classes=["meta-title"], margin_top=2, margin_bottom=2)
        expander = Gtk.Expander(label_widget=label, child=child, expanded=self.folds.get(title, expanded))
        expander.connect("notify::expanded", lambda widget, _p: self.folds.__setitem__(title, widget.get_expanded()))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(Gtk.Separator())
        box.append(expander)
        return box

    def _language(self, original: bool):
        self.original = original
        self.redraw()

    # ---- Traducir, solo cuando lo pides --------------------------------------------------
    def _translate_button(self, original: list, again: bool = False):
        window = self.window
        model = window.settings.translate_model or window.settings.assistant_model or PREFERRED_MODEL
        job = translate.Translations.key(original)
        tip = (_("Envía a Google los datos y textos de este personaje que siguen en inglés (no las páginas). La "
                 "traducción se guarda en tu equipo") if window.settings.translator == "google" else _(
            "Envía al modelo «{model}» de tu asistente los datos y textos de este personaje que siguen en inglés (no "
            "las páginas). La traducción se guarda en tu equipo").format(model=model))
        button = window._round_translate_button(tip, again)
        self.translate_button = button
        if job in window._rpg_jobs:   # en marcha, aunque hayas salido y vuelto: no se pide dos veces
            return button, window._show_translating(button, window._rpg_jobs, job)

        def go(_button):
            if job in window._rpg_jobs:
                return
            window._rpg_jobs[job] = time.monotonic()
            self.problem = ""
            self.redraw()
            work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "translate"

            translator = window._translation_job(model, [member.name for member in self.members if member.name])

            def run():
                try:
                    found, problem = translator(work, original), ""
                except translate.TranslationError as error:
                    found, problem = None, str(error)
                later(self._translated, job, original, found, problem)
            Thread(target=run, daemon=True).start()
        button.connect("clicked", go)
        return button, None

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
        self.name_field = None
        self.holder.append(self._editor_buttons(member, original, base))
        if not self.original:   # el nombre en español y las características son de la vista en español
            row = Gtk.Box(spacing=8)
            self.name_field = Gtk.Entry(text=self._saved().member_name(self.member_ident), hexpand=True,
                                        placeholder_text=_("Nombre en español"))
            row.append(Gtk.Label(label=_("Nombre en español"), xalign=0))
            row.append(self.name_field)
            self.holder.append(row)
        if statistics is not None and not self.original:
            table = MetaTable()
            table.head(meta_cell(_("Características"), "meta-heading"))
            names = ability_names()
            for letter, stat in zip(ABILITIES, statistics.abilities, strict=True):
                line = Gtk.Box(spacing=6, css_classes=["meta-cell"], hexpand=True)
                rank = Gtk.DropDown.new_from_strings(
                    [rank_name(code) or code if code else _("(sin rango)") for code in ranks])   # el nombre ya es único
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
        mine = (saved.original_edits(self.member_ident) if self.original else
                saved.edits(self.member_ident) or saved.edits(self.stats_ident) or saved.member_name(self.member_ident))
        if mine:
            undo = Gtk.Button(label=_("Quitar mis correcciones"), tooltip_text=(
                _("Vuelve a lo leído del libro") if self.original else
                _("Vuelve a lo leído y traducido automáticamente")))

            def restore(_button):
                again = self._saved()
                if self.original:
                    again.forget_original_edits(self.member_ident)
                else:
                    again.forget_edits(self.member_ident)
                    again.forget_edits(self.stats_ident)
                    again.set_member_name(self.member_ident, "")
                    for at in range(len(member.forms)):
                        again.set_member_name(again.form_key(self.member_ident, at), "")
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
        if self.original:   # corriges el inglés leído: se guarda lo que difiere del libro
            saved.edit_original(self.member_ident, self.raw, typed)
            self._set_editing(False)
            return
        if typed:
            saved.edit(self.member_ident, original, base, typed)
        if self.name_field is not None:
            saved.set_member_name(self.member_ident, self.name_field.get_text())
        if member.statistics is not None and self.stat_fields:
            ranks, read, edits = ["", *RANKS], member.forms[self.form].statistics, {}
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
            saved.replace_edits(self.stats_ident, edits)
        self._set_editing(False)
