"""La ficha de un personaje del juego de rol: el gráfico de sus características, las tablas (con sus niveles), los datos
y los textos; la traducción cuando se pide y tus correcciones."""
import time
from pathlib import Path
from threading import Thread

from .. import boosts, glossary, rpgfill, rpgfixes, rpgimages, translate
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
from ..rpgworkshop import form_label, stats_key
from ..settings import RPG_TRANSLATIONS
from . import confirm
from .constants import RANK_PALETTE
from .handbook import LARGE_SIDE, Sheet
from .pageviewer import PageViewer
from .rpgchart import RankChart
from .rpgmedia import accept_drop, image_filters, texture_from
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


ELEMENT_ROOM = (280, 180)   # lo más que ocupa en la ficha la imagen de un objeto o un poder
DETAIL = 3                  # y con cuántos puntos por cada uno se prepara, para que se vea nítida


def _element_image(found: Path) -> Gtk.Widget | None:
    """La imagen en su sitio, sin estirarla nunca: se prepara con más detalle del que ocupa."""
    texture = texture_from(found, (ELEMENT_ROOM[0] * DETAIL, ELEMENT_ROOM[1] * DETAIL))
    return None if texture is None else Sheet(texture, ELEMENT_ROOM)
BOOSTING = ("Powers", "Talents")
KEYED = (*BOOSTING, "Contacts")   # los apartados a cuyos bloques se les puede marcar la forma, y añadir los tuyos   # los apartados cuyos bloques admiten mejoras


def _changes(element) -> list[tuple[str, str]]:
    names = ability_names()
    found = [(names[letter], f"{steps:+d}CS") for letter, steps in element.mods.items()]
    return found + [(label, str(value)) for label, value in ((_("Salud"), element.health), (_("Karma"), element.karma))
                    if value is not None]


def _details(element) -> list[tuple[str, str]]:
    return [(label, value) for label, value in ((_("Daño"), element.damage), (_("Tipo"), element.damage_type),
                                                (_("Alcance"), element.reach),
                                                (_("Munición"), element.ammo)) if value]


def _level_input(value: str, hint: str):
    """Un dato propio: su nivel, si lo es, elegido en la lista, y la cifra (o lo que quieras escribir). Manda la lista:
    escribir una cifra no elige nivel. Devuelve la casilla, de la que `_level_value` saca lo que se guarda, y el
    conjunto."""
    ranks = ["", *RANKS]
    found = boosts.ranked(value)
    choice = Gtk.DropDown.new_from_strings(
        [f"{rank_name(code)} ({RANKS[code]})" if code else _("(sin nivel)") for code in ranks])
    choice.set_selected(ranks.index(found.rank) if found else 0)
    entry = Gtk.Entry(text=str(found.number) if found else value, placeholder_text=hint, hexpand=True, width_chars=7)

    def typed(_entry):
        text = entry.get_text().strip()
        if text and not text.isdigit():   # con letras no es la cifra de un nivel
            choice.set_selected(0)

    def chosen(_choice, _property):
        code, text = ranks[choice.get_selected()], entry.get_text().strip()
        # una cifra suya (36 en Notable) se respeta; la corriente de otro nivel, no
        if code and (not text.isdigit() or int(text) in {number for other, number in RANKS.items() if other != code}):
            entry.set_text(str(RANKS[code]))
    entry.connect("changed", typed)
    choice.connect("notify::selected", chosen)
    entry.level = choice
    line = Gtk.Box(spacing=4)
    line.append(choice)
    line.append(entry)
    return entry, line


def _level_value(entry) -> str:
    ranks = ["", *RANKS]
    code, text = ranks[entry.level.get_selected()], entry.get_text().strip()
    return f"{code} {text}" if code and text.isdigit() else code or text


def damage_types() -> tuple[str, ...]:
    """Las columnas de ataque de la tabla del juego, con su nombre en inglés, que es como vienen en los libros."""
    return (_("Contundente (Slugfest)"), _("Cortante (Edged)"), _("Disparo (Shooting)"),
            _("Arrojadiza cortante (Throwing Edged)"), _("Arrojadiza contundente (Throwing Blunt)"),
            _("Energía (Energy)"), _("Fuerza (Force)"), _("Presa (Grappling)"), _("Embestida (Charging)"))


class ElementStore:
    """Los elementos de una ficha, en tu índice de los libros."""

    def __init__(self, index, path: str, pages, name: str):
        self.index, self.path, self.pages, self.name = index, path, list(pages), name

    def load(self, member: int) -> list:
        try:
            return rpgfixes.Fixes(self.index).elements(self.path, self.pages, member)
        except rpgfixes.FixesError:
            return []

    def belongs(self, member: int) -> dict:
        try:
            return rpgfixes.Fixes(self.index).belongs(self.path, self.pages, member)
        except rpgfixes.FixesError:
            return {}

    def set_belongs(self, member: int, block: str, forms: list) -> None:
        rpgfixes.Fixes(self.index).set_belongs(self.path, self.pages, self.name, member, block, forms)

    def save(self, member: int, elements: list) -> None:
        rpgfixes.Fixes(self.index).set_elements(self.path, self.pages, self.name, member, elements)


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


def _text_table(pairs: list, extra=None, after=None, skip=()):
    """Un apartado de texto en tabla: cada subtítulo (el nombre de un poder) a la izquierda y lo que dice a la derecha;
    lo que no lleva subtítulo, a todo el ancho."""
    table = MetaTable()
    for at, (subtitle, value) in enumerate(pairs):
        if at in skip:
            continue
        below = extra(at) if extra is not None else None   # `extra(puesto)`: lo que va debajo del bloque
        if subtitle and below is not None:   # a todo el ancho: su nombre y debajo, con lo añadido, lo que dice
            table.full(meta_cell(subtitle, "meta-key"))
        elif subtitle and value:
            key = meta_cell(subtitle, "meta-key")
            key.set_width_chars(8)
            key.set_max_width_chars(12)   # la descripción se lleva casi todo el ancho
            table.full_row(key, _value(value))
        elif subtitle or value:
            table.full(_value(value) if value else meta_cell(subtitle, "meta-key"))
        if below is not None:
            table.full(below)
    if after is not None:   # `after(tabla)`: filas de más al final
        after(table)
    table.grid.set_margin_top(6)
    return table.grid


class RecordView(Gtk.Box):
    switchable = True   # las mejoras se pueden aplicar: hay características a la vista

    """La ficha entera de una entrada. `window` es la ventana (ajustes y trabajos en marcha); `ident` reconoce la ficha
    para tus correcciones, aunque la página se lea otro día de otra forma. Con varios personajes o formas, un
    desplegable para elegir cuál se ve."""

    def __init__(self, window, record: Record, ident: str, on_shown=None, on_name=None, side=None, second=None,
                 elements=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.window, self.ident = window, ident
        self.on_shown = on_shown   # se le dice qué personaje y forma se ven (para tu imagen)
        self.on_name = on_name     # y el nombre en español de ese personaje (vacío si no lo has puesto), y si ves el original
        self.fixed = record.fixed
        self.elements = elements   # dónde se guarda lo que añades (ver `ElementStore`); sin él, no se ofrece
        self.applied: set[tuple[str, str]] = set()   # las mejoras activadas (ver `Element.switch`)
        self.element_form: tuple[str, int] | None = None   # el que se edita: (poder o talento, puesto; -1: nuevo)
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
        self.applied, self.element_form = set(), None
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
        return stats_key(self.member_ident, form)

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
        release_focus(self.texts)   # en ancho es otra columna, fuera de la vista: ahí están los poderes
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
        mine = self.elements.load(self.positions[self.index]) if self.elements is not None else []
        self.mine, self.blocks = mine, self._block_keys()
        self.english = original
        self.form_choices = (self.form_names(forms, spanish is not None and not self.original)
                             if self.elements is not None and boosts.distinct(forms) else [])
        self.shown_form = self.form if self.form_choices else None
        self.belongs = self.elements.belongs(self.positions[self.index]) if self.form_choices else {}
        self.form_menus: dict = {}
        self.others: dict = {}
        self.applied &= {element.switch for element in mine if element.boosts}
        active = [element for element in mine if element.boosts and element.switch in self.applied and self._here(element)]
        self.switches: list = []
        self.block_buttons: dict = {}
        self.add_buttons: dict = {}
        self.pictures: list = []
        unboosted = None
        if statistics is not None and active:
            unboosted, statistics = statistics, boosts.apply(statistics, active)
            versus = versus or unboosted
        if statistics is not None:
            chart = RankChart(statistics, ability_names(), versus)
            self.chart = chart
            inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=4)
            drawing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            drawing.append(chart_with_scale(chart, statistics))
            if unboosted is not None and versus is unboosted:
                drawing.append(_text(_("En color, con {what}; en línea discontinua (┄), sin mejoras.").format(
                    what=", ".join(dict.fromkeys(f"«{element.label}»" for element in active))), "rank-caption"))
            elif versus is not None:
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
        if self.elements is not None:
            self.element_problem = _text("", "warning")
            self.element_problem.set_visible(False)
            self.texts.append(self.element_problem)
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

    # ---- Tus elementos y sus mejoras ----------------------------------------------------
    def _later_redraw(self):
        GLib.idle_add(lambda: self.redraw() and False)   # fuera del aviso: al redibujar se quita lo que se ha pulsado

    def _book_text(self, key: str) -> str:
        """El texto en inglés de ese poder o talento, con lo que hayas corregido."""
        for section in self.english:
            keys = self.blocks.get(section.title, [])
            if key in keys:
                return section.fields[keys.index(key)][1]
        return ""

    def _fill_button(self, text: str) -> Gtk.Widget:
        """«Rellenar desde el texto» y lo que dice al terminar. Solo escribe en el formulario, y en lo que esté vacío."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        said = _text("", "dim-label")
        said.set_visible(False)
        button = self.fill_button = Gtk.Button(label=_("Rellenar desde el texto"), halign=Gtk.Align.START, tooltip_text=_(
            "Propone datos leyendo el texto en inglés del libro, en tu equipo. Revísalos antes de guardar"))

        def fill(_button):
            count = self._fill_from(rpgfill.propose(text))
            said.set_text(ngettext("{count} dato propuesto: revísalo antes de guardar.",
                                   "{count} datos propuestos: revísalos antes de guardar.", count).format(count=count)
                          if count else _("No he encontrado nada más que proponer en el texto."))
            said.set_visible(True)
        button.connect("clicked", fill)
        box.append(button)
        box.append(said)
        return box

    def _fill_from(self, found) -> int:
        fields, count = self.element_fields, 0
        ranks = ["", *RANKS]

        def put(entry, value: str):
            if value in RANKS:
                entry.level.set_selected(ranks.index(value))
            else:
                entry.set_text(value)
        damage = fields["damage"]
        if found.damage and not _level_value(damage):
            put(damage, _("{points} ({burst} en ráfaga)").format(points=found.damage, burst=found.burst)
                if found.burst else found.damage)
            count += 1
        wanted = [("damage_type", "" if found.damage_type is None else damage_types()[found.damage_type]),
                  ("reach", "" if found.reach is None else ngettext("{count} área", "{count} áreas",
                                                                     found.reach).format(count=found.reach)),
                  ("ammo", "" if found.ammo is None else ngettext("{count} disparo", "{count} disparos",
                                                                   found.ammo).format(count=found.ammo))]
        for name, value in wanted:
            if value and not fields[name].get_text().strip():
                fields[name].set_text(value)
                count += 1
        present = {label.get_text().strip() for label, _value, _line in self.stat_rows}
        for label, rank in ((_("Nivel"), found.level), (_("Protección"), found.protection),
                            (_("Resistencia al daño"), found.resistance),
                            (_("Resistencia del material"), found.material)):
            if rank and label not in present:
                self.add_stat_row(label)
                put(self.stat_rows[-1][1], rank)
                count += 1
        for letter, steps in found.mods.items():
            if not fields[letter].get_value_as_int():
                fields[letter].set_value(steps)
                count += 1
        # lo propuesto tiene que verse para revisarlo
        if _level_value(fields["damage"]) or self.stat_rows or any(
                fields[name].get_text().strip() for name, _value in wanted):
            self.part_checks["data"].set_active(True)
        if any(fields[letter].get_value_as_int() for letter in found.mods):
            self.part_checks["boost"].set_active(True)
        return count

    # ---- De qué forma es cada cosa --------------------------------------------------------
    def _block_here(self, key: str) -> bool:
        return boosts.of_form(self.belongs.get(key, []), self.shown_form)

    def _here(self, element) -> bool:
        """Si es de la forma que se ve: ni él ni su bloque están marcados para otras."""
        if not self.form_choices:
            return True
        return boosts.of_form(element.forms, self.shown_form) and self._block_here(element.block)

    def _form_note(self, forms: list) -> Gtk.Widget:
        names = ", ".join(self.form_choices[at] for at in forms if at < len(self.form_choices))
        return _text(_("Forma: {names}").format(names=names), "dim-label")

    def _form_checks(self, forms: list) -> tuple[Gtk.Widget, list]:
        """Una casilla por forma. Ninguna marcada es lo mismo que todas."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        checks = [Gtk.CheckButton(label=name, active=at in forms) for at, name in enumerate(self.form_choices)]
        for check in checks:
            box.append(check)
        box.append(_text(_("Sin marcar ninguna, vale para todas."), "dim-label"))
        return box, checks

    def _form_menu(self, key: str) -> Gtk.Widget:
        """«Forma» de un bloque del libro; se guarda al cerrar la lista."""
        before = self.belongs.get(key, [])
        box, checks = self._form_checks(before)
        popover = Gtk.Popover(child=box)

        def apply(*_args):
            chosen = boosts.marked([at for at, check in enumerate(checks) if check.get_active()], len(checks))
            if chosen == before:
                return
            try:
                self.elements.set_belongs(self.positions[self.index], key, chosen)
            except (rpgfixes.FixesError, OSError) as error:
                self.element_problem.set_text(_("No se ha podido guardar: {error}").format(error=error))
                self.element_problem.set_visible(True)
                return
            self._later_redraw()
        popover.connect("closed", apply)
        self.form_menus[key] = checks, apply
        return Gtk.MenuButton(label=_("Forma"), popover=popover, css_classes=["flat"],
                              tooltip_text=_("De qué formas del personaje es"))

    def _other_forms(self, section: str, count: int, child: Gtk.Widget) -> Gtk.Widget:
        """Lo que es de otras formas: plegado y, al abrirlo, atenuado."""
        child.add_css_class("other-form")
        title = ngettext("{count} de otra forma", "{count} de otras formas", count).format(count=count)
        fold = f"{section}:others"
        expander = Gtk.Expander(label=title, child=child, expanded=self.folds.get(fold, False))
        expander.connect("notify::expanded", lambda widget, _p: self.folds.__setitem__(fold, widget.get_expanded()))
        self.others[section] = expander
        return expander

    def _block_keys(self) -> dict[str, list[str]]:
        """Cómo se reconoce cada poder y talento: por su apartado y su título tal como se leyeron del libro (o su puesto,
        si no tiene), que no cambian al traducir ni al corregir."""
        found = {}
        for section in self.raw:
            if section.title not in KEYED:
                continue
            found[section.title] = boosts.block_keys(section.title, [label for label, _value in section.fields])
        return found

    def _switch(self, element) -> Gtk.Widget:
        switch = Gtk.Switch(active=element.switch in self.applied, valign=Gtk.Align.CENTER,
                            tooltip_text=_("Aplicar esta mejora a las características"))

        def toggled(widget, _property, wanted=element.switch):
            (self.applied.add if widget.get_active() else self.applied.discard)(wanted)
            self._later_redraw()
        switch.connect("notify::active", toggled)
        self.switches.append(switch)
        return switch

    def _element_card(self, mine: list, at: int, key: str | None = None) -> Gtk.Widget | None:
        """Lo de un elemento, en dos tablas aparte: sus datos propios, si los tiene, y lo que mejora al personaje, con
        el interruptor en su título. Con `key`, la primera lleva además cómo editarlo y quitarlo (a los tuyos les va
        junto a su nombre)."""
        element = mine[at]
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        buttons = [] if key is None else self._element_buttons(mine, at, key)

        def heading(table, title: str, *more):
            top = Gtk.Box(spacing=4, css_classes=["meta-cell", "meta-heading"], hexpand=True)
            top.append(Gtk.Label(label=title, xalign=0, hexpand=True, wrap=True, max_width_chars=24))
            for part in (*more, *buttons):
                top.append(part)
            buttons.clear()
            table.head(top)
        # (rótulo, valor, si es un nivel): el alcance y la munición son cantidades
        own = [(label, value, True) for label, value in element.stats]
        own += [(label, value, label == _("Daño")) for label, value in _details(element)]
        if own:
            table = MetaTable()
            heading(table, _("Datos"))
            for label, value, level in own:
                found = boosts.ranked(value) if level else None
                table.row(label, _value(_shown_stat(found), rank_step(found)) if found else _value(value),
                          wrap_label=True)
            card.append(table.grid)
        if element.boosts:
            table = MetaTable()
            heading(table, element.situation or _("Mejora al personaje"),
                    *([self._switch(element)] if self.switchable and self._here(element) else []))
            for label, value in _changes(element):
                table.row(label, _value(value))
            card.append(table.grid)
        if buttons:   # solo tiene imagen: no hay tabla en cuyo título ponerlos
            line = Gtk.Box(spacing=2, halign=Gtk.Align.END)
            for button in buttons:
                line.append(button)
            card.append(line)
        return card if card.get_first_child() is not None else None

    def _element_picture(self, element) -> Gtk.Widget | None:
        """Su imagen en pequeño; al pulsarla, en grande."""
        found = rpgimages.path(self.elements.index, element.image) if element.image else None
        picture = _element_image(found) if found is not None else None
        if picture is None:
            return None
        button = Gtk.Button(child=picture, css_classes=["media-card"],
                            halign=Gtk.Align.CENTER, tooltip_text=_("Ver la imagen en grande"))
        button.set_cursor_from_name("zoom-in")

        def large(_button):
            def load():
                full = texture_from(found, (LARGE_SIDE, LARGE_SIDE))
                return [full] if full is not None else []
            self.window.page_viewer = PageViewer(self.window, element.name, self.window._screen_room(), load)
        button.connect("clicked", large)
        self.pictures.append(button)
        return button

    def _image_editor(self, name: str) -> Gtk.Widget:
        """La imagen de lo que se edita: un archivo tuyo (se puede arrastrar) o un recorte de las páginas del PDF."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        preview = Gtk.Box(halign=Gtk.Align.CENTER)
        problem = _text("", "warning")
        problem.set_visible(False)
        self.element_image = name
        remove = Gtk.Button(label=_("Quitar imagen"))

        def show(new: str):
            self.element_image = new
            while (child := preview.get_first_child()) is not None:
                preview.remove(child)
            found = rpgimages.path(self.elements.index, new) if new else None
            if found is not None and (picture := _element_image(found)) is not None:
                preview.append(picture)
            remove.set_visible(bool(new))
            problem.set_visible(False)

        def failed(message: str):
            problem.set_text(message)
            problem.set_visible(True)

        def use(source: Path):
            def run():   # en un hilo: puede ser grande
                try:
                    later(show, rpgimages.add(self.elements.index, source))
                except (rpgimages.ImageError, OSError) as error:
                    later(failed, str(error))
            Thread(target=run, daemon=True).start()
        self.use_element_image = use

        def choose(_button):
            def chosen(dialog, result):
                try:
                    found = dialog.open_finish(result)
                except GLib.Error:
                    return
                if found.get_path() is not None:
                    use(Path(found.get_path()))
            Gtk.FileDialog(title=_("Imagen del objeto o poder"), filters=image_filters()).open(self.get_root(), None,
                                                                                              chosen)

        def extract(_button):
            from .extractor import ImageExtractor
            store = self.elements
            self.window.extractor = ImageExtractor(self.window, store.path, store.pages, store.name, show, store.index)
            self.window.extractor.present()
        buttons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=4, max_children_per_line=3)
        pick = Gtk.Button(label=_("Elegir imagen…"), tooltip_text=_("o arrastra un archivo aquí"))
        pick.connect("clicked", choose)
        cut = Gtk.Button(label=_("Extraer del PDF"), tooltip_text=_(
            "Extraer una imagen de las páginas del PDF: arrastras un rectángulo sobre la figura"))
        cut.connect("clicked", extract)
        remove.connect("clicked", lambda _b: show(""))
        for button in (pick, cut, remove):
            buttons.append(button)
        box.append(preview)
        box.append(buttons)
        box.append(problem)
        accept_drop(box, use)
        show(name)
        return box

    def _block_extra(self, key: str, title: str, section: str, titled: bool = True,
                     text: str = "") -> Gtk.Widget:
        """Bajo un bloque del libro: lo que le has añadido (con su interruptor, si mejora algo), de qué formas es y el
        botón para añadir (a los contactos no se les añaden datos)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["meta-cell", "meta-value"],
                      hexpand=True)
        mine = self.mine
        here = self._block_here(key)
        if not here:
            box.append(self._form_note(self.belongs[key]))
        attached = [at for at, element in enumerate(mine) if element.block == key]
        # en un bloque de esta forma, lo que has marcado para otras va aparte
        away = [at for at in attached if here and not boosts.of_form(mine[at].forms, self.shown_form)
                and self.element_form != (key, at)]
        shown = [at for at in attached if at not in away]
        for at in shown:   # primero las imágenes y, debajo, lo que dice el libro
            if self.element_form != (key, at) and (picture := self._element_picture(mine[at])) is not None:
                box.append(picture)
        if text:
            box.append(_text(text, "element-text"))
        for at in shown:
            if self.element_form == (key, at):
                box.append(self._element_editor(mine, at, key, title, section))
                continue
            if self.form_choices and mine[at].forms and (self.shown_form is None or not self._here(mine[at])):
                box.append(self._form_note(mine[at].forms))
            if (card := self._element_card(mine, at, key)) is not None:
                box.append(card)
        if away:
            others = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for at in away:
                others.append(self._form_note(mine[at].forms))
                for part in (self._element_picture(mine[at]), self._element_card(mine, at, key)):
                    if part is not None:
                        others.append(part)
            box.append(self._other_forms(key, len(away), others))
        if self.element_form == (key, -1):
            box.append(self._element_editor(mine, -1, key, title, section))
            return box
        bar = Gtk.Box(spacing=4, halign=Gtk.Align.END)
        if self.form_choices:
            bar.append(self._form_menu(key))
        if self.element_form is None and titled and section != "Contacts":
            add = Gtk.Button(icon_name=pick_icon("list-add-symbolic"), css_classes=["flat"],
                             tooltip_text=_("Añadir datos, imagen o una mejora a «{name}»").format(name=title))
            add.connect("clicked", lambda _b: self._open_element((key, -1)))
            self.block_buttons[key] = add
            bar.append(add)
        if bar.get_first_child() is not None:
            box.append(bar)
        return box

    def _element_buttons(self, mine: list, at: int, key: str) -> list:
        edit = Gtk.Button(icon_name=pick_icon("document-edit-symbolic"), css_classes=["flat"], valign=Gtk.Align.START,
                          tooltip_text=_("Editar este elemento"))
        edit.connect("clicked", lambda _b: self._open_element((key, at)))
        drop = Gtk.Button(icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), css_classes=["flat"],
                          valign=Gtk.Align.START, tooltip_text=_("Quitar este elemento"))
        drop.connect("clicked", lambda _b: self._drop_element(mine, at))
        return [edit, drop]

    def _own(self, section: str) -> list[int]:
        """Los puestos de lo que has añadido a ese apartado (y lo de un poder que ya no se llama igual: no se pierde)."""
        present = {key for keys in self.blocks.values() for key in keys}
        return [at for at, element in enumerate(self.mine)
                if element.block not in present and element.section == section]

    def _own_away(self, section: str) -> list[int]:
        """De lo tuyo en ese apartado, lo que es de otras formas."""
        return [at for at in self._own(section)
                if not self._here(self.mine[at]) and self.element_form != ("", at)]

    def _own_rows(self, table, section: str, away: bool = False):
        """Al final del apartado: lo tuyo, como un bloque más, y el botón para añadir otro. Con `away`, solo lo de otras
        formas, sin botón."""
        mine, marker = self.mine, f"+{section}"
        others = self._own_away(section)
        for at in others if away else [at for at in self._own(section) if at not in others]:
            element = mine[at]
            if self.element_form == ("", at):
                table.full(self._element_editor(mine, at, section=section))
                continue
            top = Gtk.Box(spacing=4, css_classes=["meta-cell", "meta-key"], hexpand=True)
            top.append(Gtk.Label(label=element.name, xalign=0, hexpand=True, wrap=True, max_width_chars=28))
            for button in self._element_buttons(mine, at, ""):
                top.append(button)
            table.full(top)
            parts = [self._form_note(element.forms) if away else None, self._element_picture(element),
                     _text(element.text, "element-text") if element.text else None,
                     self._element_card(mine, at)]
            if any(part is not None for part in parts):
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["meta-cell", "meta-value"],
                              hexpand=True)
                for part in parts:
                    if part is not None:
                        box.append(part)
                table.full(box)
        if away:
            return
        if self.element_form == (marker, -1):
            table.full(self._element_editor(mine, -1, section=section))
        elif self.element_form is None:
            labels = {"Powers": _("+ Añadir poder"), "Talents": _("+ Añadir talento"), "Contacts": _("+ Añadir contacto")}
            add = Gtk.Button(label=labels[section],
                             halign=Gtk.Align.START, css_classes=["flat"])
            add.connect("clicked", lambda _b: self._open_element((marker, -1)))
            self.add_buttons[section] = add
            table.full(add)

    def _open_element(self, which: tuple[str, int] | None):
        self.element_form = which
        self._later_redraw()

    def _keep_elements(self, elements: list) -> bool:
        """Guarda los elementos; si no se puede, lo dice junto a ellos y no se pierde lo escrito."""
        try:
            self.elements.save(self.positions[self.index], elements)
        except (rpgfixes.FixesError, OSError) as error:
            self.element_problem.set_text(_("No se ha podido guardar: {error}").format(error=error))
            self.element_problem.set_visible(True)
            return False
        self._later_redraw()
        return True

    def _drop_element(self, mine: list, number: int):
        def drop():
            self.element_form = None
            self._keep_elements(mine[:number] + mine[number + 1:])
        confirm.ask(self, _("Se quitará «{name}» de esta ficha.").format(name=mine[number].name), drop,
                    _("¿Quitar este elemento?"), _("Quitar"))

    def _type_input(self, value: str) -> Gtk.Widget:
        """El tipo de daño: lo que escribas, o uno de los del juego elegido en la lista."""
        line = Gtk.Box(spacing=4)
        entry = self.element_fields["damage_type"] = Gtk.Entry(
            text=value, placeholder_text=_("Tipo (opcional)"), hexpand=True, width_chars=12)
        menu = Gtk.MenuButton(icon_name="pan-down-symbolic", tooltip_text=_("Los tipos de daño del juego"))
        choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        popover = Gtk.Popover(child=choices)
        self.type_choices: list = []
        for name in damage_types():
            choice = Gtk.Button(label=name, css_classes=["flat"])
            choice.connect("clicked", lambda _b, wanted=name: (entry.set_text(wanted), popover.popdown()))
            self.type_choices.append(choice)
            choices.append(choice)
        menu.set_popover(popover)
        line.append(entry)
        line.append(menu)
        return line

    def _stats_editor(self, stats: list) -> Gtk.Widget:
        """Los datos propios de un objeto o un poder, cada uno con su nivel: las filas que quieras, o las de un
        vehículo de golpe."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.stat_rows: list = []

        def add(label: str = "", value: str = ""):
            line = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            top = Gtk.Box(spacing=4)
            name = Gtk.Entry(text=label, placeholder_text=_("Dato (p. ej. Ataque de presa)"), hexpand=True,
                             width_chars=12)
            worth, level = _level_input(value, _("Cifra"))
            drop = Gtk.Button(icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), css_classes=["flat"],
                              tooltip_text=_("Quitar este dato"))
            row = (name, worth, line)
            drop.connect("clicked", lambda _b: (self.stat_rows.remove(row), rows.remove(line)))
            for part in (name, drop):
                top.append(part)
            line.append(top)
            line.append(level)
            self.stat_rows.append(row)
            rows.append(line)
        for label, value in stats:
            add(label, value)
        self.add_stat_row = add
        more = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=4, max_children_per_line=3)
        vehicle = (_("Cuerpo"), _("Control"), _("Velocidad"), _("Protección"))
        self.add_stats: dict = {}
        for which, title, labels in (("one", _("+ Dato"), ("",)),
                                     ("abilities", _("+ Características"), tuple(ability_names().values())),
                                     ("vehicle", _("+ Vehículo"), vehicle),
                                     ("level", _("+ Nivel"), (_("Nivel"),)),
                                     ("protection", _("+ Protección"), (_("Protección"),)),
                                     ("resistance", _("+ Resistencia"), (_("Resistencia al daño"),))):
            button = self.add_stats[which] = Gtk.Button(label=title)
            button.connect("clicked", lambda _b, found=labels: [add(label) for label in found])
            more.append(button)
        box.append(rows)
        box.append(more)
        return box

    def _element_editor(self, mine: list, number: int, key: str = "", title: str = "",
                        section: str = "") -> Gtk.Widget:
        """Con `key`, lo que se añade a un poder o talento del libro: su nombre ya se sabe. Sin él, uno tuyo."""
        element = mine[number] if number >= 0 else boosts.Element(
            title, {"Talents": "talent", "Contacts": "contact"}.get(section, "power"), block=key)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        fields = self.element_fields = {}

        def entry(name: str, value, hint: str, where: Gtk.Box = box):
            fields[name] = Gtk.Entry(text="" if value is None else str(value), placeholder_text=hint, hexpand=True,
                                     width_chars=12)
            where.append(fields[name])
        if not key:
            entry("name", element.name, _("Nombre"))
            words = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=4, bottom_margin=4,
                                 left_margin=8, right_margin=8, css_classes=["meta-cell", "meta-edit"])
            words.get_buffer().set_text(element.text)
            fields["text"] = words.get_buffer()
            box.append(Gtk.Label(label=_("Descripción (opcional)"), xalign=0, css_classes=["dim-label"]))
            box.append(Gtk.Frame(child=words))
        if key and (english := self._book_text(key)):
            box.append(self._fill_button(english))
        self.element_forms: list = []
        if self.form_choices:
            box.append(Gtk.Label(label=_("Forma"), xalign=0, css_classes=["heading"]))
            chooser, self.element_forms = self._form_checks(element.forms)
            box.append(chooser)
        checks = self.part_checks = {}

        def part(name: str, label: str, filled) -> Gtk.Box:
            """Un trozo del formulario, plegado hasta que lo marcas (o ya con lo suyo). Plegarlo no borra nada."""
            check = checks[name] = Gtk.CheckButton(label=label, active=bool(filled), css_classes=["heading"])
            inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=bool(filled))
            check.bind_property("active", inside, "visible")
            box.append(check)
            box.append(inside)
            return inside
        part("image", _("Imagen"), element.image).append(self._image_editor(element.image))
        data = part("data", _("Datos"), element.stats or element.damage_type or _details(element))
        damage, level = _level_input(element.damage, _("Daño (opcional)"))
        fields["damage"] = damage
        data.append(level)
        data.append(self._type_input(element.damage_type))
        entry("reach", element.reach, _("Alcance (opcional)"), data)
        entry("ammo", element.ammo, _("Munición (opcional)"), data)
        data.append(self._stats_editor(element.stats))
        boost = part("boost", _("Mejora al personaje"), element.boosts or element.situation
                     or element.health is not None or element.karma is not None)
        entry("situation", element.situation, _("Cuándo se aplica (opcional)"), boost)
        boost.append(Gtk.Label(label=_("Niveles que sube o baja (CS)"), xalign=0, css_classes=["dim-label"]))
        grid = Gtk.Grid(column_spacing=8, row_spacing=4)
        for at, letter in enumerate(ABILITIES):
            spin = fields[letter] = Gtk.SpinButton.new_with_range(-9, 9, 1)
            spin.set_value(element.mods.get(letter, 0))
            grid.attach(Gtk.Label(label=ability_names()[letter], xalign=0), 0, at, 1, 1)
            grid.attach(spin, 1, at, 1, 1)
        boost.append(grid)
        entry("health", element.health, _("Salud, si no es la calculada"), boost)
        entry("karma", element.karma, _("Karma, si no es el calculado"), boost)
        if (section or element.section) == "Contacts":   # un contacto no lleva datos ni mejora a nadie
            for name in ("data", "boost"):
                checks[name].set_active(False)
                checks[name].set_visible(False)
        buttons = Gtk.Box(spacing=8)
        keep = self.keep_element = Gtk.Button(label=_("Guardar"), css_classes=["suggested-action"])

        def save(_button):
            def text(name):
                return fields[name].get_text().strip()

            def number_in(name):
                return int(text(name)) if text(name).isdigit() else None
            if not key and not text("name"):
                fields["name"].grab_focus()
                return
            made = boosts.Element(
                element.name if key else text("name"),
                {"Talents": "talent", "Contacts": "contact"}.get(section or element.section, "power"), text("situation"),
                {letter: fields[letter].get_value_as_int() for letter in ABILITIES if fields[letter].get_value_as_int()},
                number_in("health"), number_in("karma"), _level_value(damage), text("reach"), text("ammo"),
                key, "" if key else fields["text"].get_text(*fields["text"].get_bounds(), False).strip(),
                stats=[(label.get_text().strip(), _level_value(value)) for label, value, _line in self.stat_rows
                 if label.get_text().strip() and _level_value(value)], image=self.element_image,
                damage_type=text("damage_type"),
                forms=boosts.marked([at for at, check in enumerate(self.element_forms) if check.get_active()],
                                    len(self.element_forms)) if self.element_forms else element.forms)
            if key and not (made.boosts or made.stats or made.image or _details(made)):   # nada que añadir a ese bloque
                checks["data"].set_active(made.section != "Contacts")
                damage.grab_focus()
                return
            changed = [*mine, made] if number < 0 else [*mine[:number], made, *mine[number + 1:]]
            if self._keep_elements(changed):
                self._open_element(None)
        keep.connect("clicked", save)
        cancel = Gtk.Button(label=_("Cancelar"))
        cancel.connect("clicked", lambda _b: self._open_element(None))
        buttons.append(keep)
        buttons.append(cancel)
        box.append(buttons)
        return box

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

    def _removed(self, source) -> set[int]:
        """Los bloques de ese apartado que has dejado sin texto: no se enseñan (editando siguen, para rehacerlos).
        Si les has añadido datos, se quedan."""
        gone = self._saved().emptied(self.member_ident, self.raw, spanish=not self.original)
        if not gone:
            return set()
        names = translate.fields(self.raw)
        start = sum(len(section.fields) for section in self.raw[:next(
            at for at, section in enumerate(self.raw) if section.title == source.title)])
        keys = self.blocks.get(source.title, []) if self.elements is not None else []
        used = {element.block for element in self.mine} if self.elements is not None else set()
        return {at for at in range(len(source.fields))
                if names[start + at] in gone and not (at < len(keys) and keys[at] in used)}

    def _append_sections(self, original: list, shown: list):
        """Los datos personales en una tabla; cada apartado de texto, plegable. Los rótulos salen del original, que es lo
        que no cambia al traducir."""
        titles = {title: section_names()[name] for name, title in TEXT_TITLES}
        labels = background_names()
        order = ["Background", *(title for _name, title in TEXT_TITLES)]
        present = {source.title for source in original}
        lacking = [title for title in KEYED if title not in present] if self.elements is not None else []

        def empty(until: int):
            """Poderes o talentos que el personaje no trae: el apartado, en su sitio, para añadirle los tuyos."""
            while lacking and order.index(lacking[0]) < until:
                title = lacking.pop(0)
                table = MetaTable()
                self._own_rows(table, title)
                table.grid.set_margin_top(6)
                body = table.grid
                if away := self._own_away(title):
                    rest = MetaTable()
                    self._own_rows(rest, title, away=True)
                    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                    body.append(table.grid)
                    body.append(self._other_forms(title, len(away), rest.grid))
                self.texts.append(self._fold(titles[title], body, bool(self._own(title))
                                             or self.element_form == (f"+{title}", -1)))
        for source, section in zip(original, shown, strict=True):
            empty(order.index(source.title))
            if source.title == "Background":
                table = MetaTable()
                for (label, _old), (_name, value) in zip(source.fields, section.fields, strict=True):
                    if len(value) > STACKED:
                        table.stacked(labels.get(label, label), _value(value))
                    else:
                        table.row(labels.get(label, label), _value(value or "—"), wrap_label=True)
                self.texts.append(self._fold(_("Datos personales"), table.grid, True))
                continue
            extra = None
            if self.elements is not None and source.title in self.blocks:
                def extra(at, keys=self.blocks[source.title], book=source.fields, fields=section.fields,
                          name=source.title):
                    # un párrafo sin título presenta lo que se desglosa debajo: no se le añade nada (pero puede ser de
                    # una forma); a los contactos solo se les marca la forma
                    titled = book[at][0] not in ("", name)
                    bare = name == "Contacts" or not titled
                    if bare and not self.form_choices and all(element.block != keys[at] for element in self.mine):
                        return None
                    return self._block_extra(keys[at], fields[at][0] if titled else titles[name], name, titled,
                                             fields[at][1] if titled else "")
            after = None
            if self.elements is not None and source.title in KEYED:
                def after(table, name=source.title):
                    self._own_rows(table, name)
            pairs = [("" if subtitle == source.title else (name if self.fixed and not self.original else subtitle),
                      value)
                     for (subtitle, _old), (name, value) in zip(source.fields, section.fields, strict=True)]
            removed = self._removed(source)
            away = {at for at, block in enumerate(self.blocks.get(source.title, []) if extra else [])
                    if not self._block_here(block) and at not in removed}
            body = _text_table(pairs, extra, after, removed | away)
            if extra and (away or self._own_away(source.title)):
                def rest(table, name=source.title):
                    self._own_rows(table, name, away=True)
                group = _text_table(pairs, extra, rest, set(range(len(pairs))) - away)
                whole = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                whole.append(body)
                whole.append(self._other_forms(source.title, len(away) + len(self._own_away(source.title)), group))
                body = whole
            self.texts.append(self._fold(titles[source.title], body, source.title in KEYED))
        empty(len(order))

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
        stats = [self._stats_ident(at) for at in range(max(1, len(member.forms)))]
        idents = [self.member_ident, *stats]
        texts = (len(saved.original_edits(self.member_ident)) + sum(len(saved.edits(ident)) for ident in idents))
        keys = [self.member_ident, *(saved.form_key(self.member_ident, at) for at in range(len(member.forms)))]
        named = any(saved.member_name(key) for key in keys)

        def restore():
            again = self._saved()
            again.forget_original_edits(self.member_ident)
            for ident in idents:
                again.forget_edits(ident)
            for key in keys:
                again.set_member_name(key, "")
            self._set_editing(False)
        lost = []
        if texts:
            lost.append(ngettext("{count} dato corregido", "{count} datos corregidos", texts).format(count=texts))
        if named:
            lost.append(_("los nombres en español"))
        if lost:
            detail = _("Se borrará de esta ficha, en los dos idiomas: {what}.").format(what=", ".join(lost))
            box.append(confirm.reset_button(lambda: confirm.ask(box, detail, restore)))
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


class BlockElements(RecordView):
    """Lo añadido a un solo poder o talento, con el mismo formulario que en la ficha: para el taller."""
    switchable = False   # aquí no se ve el gráfico

    def __init__(self, window, store: ElementStore, member: int, key: str, title: str, section: str, english: str = "",
                 forms: tuple = ()):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                         margin_start=10, margin_end=10)
        self.window, self.elements, self.key, self.title, self.section = window, store, key, title, section
        self.positions, self.index = [member], 0
        self.applied, self.element_form, self.folds = set(), None, {}
        self.text, self.form_choices, self.shown_form = english, list(forms), None
        self.redraw()

    def redraw(self):
        release_focus(self)
        while (child := self.get_first_child()) is not None:
            self.remove(child)
        self.mine, self.blocks = self.elements.load(self.positions[0]), {self.section: [self.key]}
        self.switches, self.block_buttons, self.add_buttons, self.pictures = [], {}, {}, []
        self.belongs = self.elements.belongs(self.positions[0]) if self.form_choices else {}
        self.form_menus, self.others = {}, {}
        self.element_problem = _text("", "warning")
        self.element_problem.set_visible(False)
        self.append(self.element_problem)
        if marked := self.belongs.get(self.key):
            self.append(self._form_note(marked))
        self.append(self._block_extra(self.key, self.title, self.section))

    def _book_text(self, key: str) -> str:
        return self.text
