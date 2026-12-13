"""La ficha de un personaje del juego de rol: el gráfico de sus características, las tablas (con sus niveles), los datos
y los textos; la traducción cuando se pide y tus correcciones."""
import time
from dataclasses import replace
from pathlib import Path
from threading import Thread

from .. import (
    boosts,
    glossary,
    handbook,
    rankwords,
    rpgfixes,
    rpgforms,
    rpgimages,
    rpgsummary,
    textlayout,
    translate,
    units,
)
from ..i18n import _, ngettext, reading_in_english, spanish_interface
from ..naming import FLAGS
from ..rpgrecord import (
    ABILITIES,
    HUMAN_STEPS,
    RANKS,
    TEXT_TITLES,
    Member,
    Record,
    Stat,
    Statistics,
    corrected,
    missing_spanish,
    rank_step,
    sections,
    subtitles,
    untitled,
    with_titles,
    written_spanish,
)
from ..rpgrecord import (
    stat as read_stat,
)
from ..rpgworkshop import form_label, stats_key
from ..settings import RPG_TRANSLATIONS
from . import confirm, layoutbar, unitinput
from .constants import RANK_PALETTE, WORKSHOP_ICONS
from .handbook import LARGE_SIDE, Sheet
from .pageviewer import PageViewer
from .rpgchart import RankChart, level_text
from .rpgmedia import accept_drop, image_bytes_from, image_filters, texture_from
from .rpgscale import rank_scope
from .rpgscale import wrap as wrap_scale_strip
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
    theme_state,
)
from .wrapline import WrapLine

STACKED = 60   # un dato más largo que esto va bajo su etiqueta
SIDE_BY_SIDE = 700   # desde ese ancho, el gráfico y la tabla de características van a la par
GAINED, LOST = "#2ea043", "#e5484d"   # lo que gana o pierde la forma con la que se compara
RANK_COLORS = len(RANK_PALETTE)   # un color por nivel, hasta Class 5000


def ability_names() -> dict[str, str]:
    return dict(zip(ABILITIES, (_("Lucha"), _("Agilidad"), _("Fuerza"), _("Resistencia"), _("Razón"), _("Intuición"),
                                _("Voluntad")), strict=True))


def rank_name(rank: str) -> str:
    """El nombre del rango en el idioma de la aplicación; en inglés, el de los libros."""
    return {"SH0": _("Nulo"), "FE": _("Endeble"), "PR": _("Pobre"), "TY": _("Típico"), "GD": _("Bueno"),
            "EX": _("Excelente"), "RM": _("Notable"), "IN": _("Increíble"), "AM": _("Asombroso"),
            "MN": _("Monstruoso"), "UN": _("Sobrenatural"), "SHX": _("Divino X"), "SHY": _("Divino Y"),
            "SHZ": _("Divino Z"), "CL1000": _("Cósmico 1000"), "CL3000": _("Cósmico 3000"),
            "CL5000": _("Cósmico 5000"), "BY": _("Más allá")}.get(rank, "")


# como vienen en los libros: de aquí salen las siglas (no se traducen)
RANK_ENGLISH = {"SH0": "Shift 0", "FE": "Feeble", "PR": "Poor", "TY": "Typical", "GD": "Good", "EX": "Excellent",
                "RM": "Remarkable", "IN": "Incredible", "AM": "Amazing", "MN": "Monstrous", "UN": "Unearthly",
                "SHX": "Shift X", "SHY": "Shift Y", "SHZ": "Shift Z", "CL1000": "Class 1000", "CL3000": "Class 3000",
                "CL5000": "Class 5000", "BY": "Beyond"}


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


def _long_value(text: str):
    """La celda de un texto de la ficha, maquetado si lo pide."""
    made = _value(text)
    if marked := layoutbar.laid(text):
        made.set_markup(marked)
    return made


def _description(text: str, original: str | None = None):
    """La descripción de un poder, en cursiva, maquetada y con cada nivel que nombra en negrita y en su color.
    `original`: el inglés del libro; None si lo que se enseña ya está en inglés."""
    found = rankwords.english(text)
    in_spanish = original is not None and spanish_interface()
    if in_spanish:   # lo que aún no está traducido sigue en inglés
        found = sorted({*found, *rankwords.spanish(text, original)})
    label = _text(text, "element-text")
    label.set_margin_top(8)
    label.set_margin_bottom(8)
    spans, at = [], 0
    for start, end, code in found:
        if start < at or not (rank := boosts.ranked(code)) or not (step := rank_step(rank)):
            continue
        color = rankwords.readable(RANK_PALETTE[min(step, RANK_COLORS) - 1][0], theme_state["dark"])
        word = rankwords.written(text[start:end], code, in_spanish)
        spans.append((start, end, f'<span foreground="{color}"><b>{_markup(word)}</b></span>'))
        at = end
    if marked := layoutbar.laid(text, spans):
        label.set_markup(marked)
    return label


def _value(text: str, step: int | None = None):
    """`step`: el nivel de la escala, para pintar la celda de su color; sin él, como las demás."""
    color = [f"rank-{min(step, RANK_COLORS)}"] if step else []
    return meta_cell(text, "meta-value", *color, selectable=True, hexpand=True)


def _shown_stat(stat) -> str:
    if stat.number is None and not stat.rank:
        return _("No se ha podido leer")
    return " · ".join(part for part in (rank_name(stat.rank) or _("Rango por revisar"), level_text(stat)) if part)


def _book_stat(stat) -> str:
    """Para ver al pasar el ratón: con el nombre del rango, el que trae el libro."""
    name = rank_name(stat.rank)
    book = RANK_ENGLISH.get(stat.rank, "")
    if not book or book == name:
        return _shown_stat(stat)
    return " · ".join((name, book, level_text(stat)))


def _stat_value(text: str, step: int | None, *stats):
    """Una celda de nivel; al pasar el ratón, cada rango de `stats` con el nombre que trae el libro."""
    made = _value(text, step)
    if any(stat is not None and _book_stat(stat) != _shown_stat(stat) for stat in stats):
        made.set_tooltip_text("\n┄ ".join(_book_stat(stat) for stat in stats if stat is not None))
    return made


ELEMENT_ROOM = (240, 240)   # lo que ocupa en la ficha la imagen de un objeto o un poder: todas igual
DETAIL = 3                  # y con cuántos puntos por cada uno se prepara, para que se vea nítida


def _element_image(found: Path) -> Gtk.Widget | None:
    """La imagen en su hueco, el mismo para todas, sin deformarla: se prepara con más detalle del que ocupa."""
    texture = texture_from(found, (ELEMENT_ROOM[0] * DETAIL, ELEMENT_ROOM[1] * DETAIL))
    return None if texture is None else Sheet(texture, ELEMENT_ROOM, fill=True)


def _no_picture() -> Gtk.Widget:
    """El hueco de la imagen cuando no tiene: del mismo tamaño que una, para que editar y quitar queden siempre en
    el mismo sitio aunque no haya ninguna."""
    label = Gtk.Label(label=_("Sin imagen"), css_classes=["dim-label"], halign=Gtk.Align.CENTER,
                      valign=Gtk.Align.CENTER, width_request=ELEMENT_ROOM[0], height_request=ELEMENT_ROOM[1])
    return Gtk.Frame(child=label, halign=Gtk.Align.CENTER)
BOOSTING = ("Powers", "Talents")
KEYED = (*BOOSTING, "Contacts")   # los apartados a cuyos bloques se les puede marcar la forma, y añadir los tuyos   # los apartados cuyos bloques admiten mejoras


def _boosts_self(element) -> bool:
    """Si es de lo que se puede aplicar a las propias características: un efecto sobre otro no se aplica a ti."""
    return element.boosts and not element.affects_other


def _changes(element) -> list[tuple[str, str]]:
    """Lo que hace el efecto: sobre ti (los CS, salud y karma) o, si es sobre otro, su propio texto libre."""
    if element.affects_other:
        return [(_("Afecta a"), element.affects_other)]
    names = ability_names()
    found = [(names[letter], f"{steps:+d}CS") for letter, steps in element.mods.items()]
    return found + [(label, str(value)) for label, value in ((_("Salud"), element.health), (_("Karma"), element.karma))
                    if value is not None]


def _rank_label(code: str) -> str:
    return f"{rank_name(code)} · {code}"


def _with_scale_strip(widget: Gtk.Widget, stat) -> Gtk.Widget:
    """`widget` (el dato con rango que ya se ve, en la banda propia de un poder), para que pulsarlo despliegue debajo
    dónde cae en las tres escalas del juego (issue #45), sin tener que leer la tabla de «Escala de valores» aparte.
    Sin rango, `widget` tal cual. Solo en esa banda propia: en el chip de la cabecera no (se pidió quitarlo de ahí),
    que además se solapaba con las efigies al no tener sitio para desplegarse a su mismo ancho."""
    if stat is None:
        return widget
    return wrap_scale_strip(widget, stat.rank, _shown_stat(stat), typical_label=_rank_label("TY"))


def _measure(name: str, value: str) -> str:
    """El alcance o la munición como se leen (ver `units`)."""
    return units.shown(value, units.REACH if name == "reach" else units.AMMO, _rank_label)


def _details(element) -> list[tuple[str, str]]:
    return [(label, value) for label, value in ((_("Daño"), element.damage), (_("Tipo"), damage_name(element.damage_type)),
                                                (_("Alcance"), _measure("reach", element.reach)),
                                                (_("Munición"), _measure("ammo", element.ammo))) if value]


def _level_input(value: str, hint: str):
    """Un dato propio: su nivel, si lo es, elegido en la lista, y la cifra (o lo que quieras escribir). Manda la lista:
    escribir una cifra no elige nivel. La lista nombra el nivel: la cifra va en su casilla. Devuelve la casilla, de la que `_level_value` saca lo que se guarda, y el
    conjunto."""
    ranks = ["", *RANKS]
    found = boosts.ranked(value)
    # sin nivel elegido, la fila se deja vacía: no hace falta decirlo (issue #45)
    choice = Gtk.DropDown.new_from_strings([rank_name(code) if code else "" for code in ranks])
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
    """Las columnas de ataque de la tabla del juego, en el orden de sus claves (`boosts.DAMAGE_ENGLISH`)."""
    names = (_("Contundente (Slugfest)"), _("Cortante (Edged)"), _("Disparo (Shooting)"),
             _("Arrojadiza cortante (Throwing Edged)"), _("Arrojadiza contundente (Throwing Blunt)"),
             _("Energía (Energy)"), _("Fuerza (Force)"), _("Presa (Grappling)"), _("Embestida (Charging)"))
    # el inglés entre paréntesis no se enseña: va al pasar el ratón
    return tuple(name.removesuffix(f" ({key})") for name, key in zip(names, boosts.DAMAGE_ENGLISH, strict=True))


def damage_name(value: str) -> str:
    """Un tipo de daño como se lee: el de su clave, en el idioma que toque; lo que escribiste tú, como está."""
    key = boosts.damage_key(value)
    return damage_types()[boosts.DAMAGE_ENGLISH.index(key)] if key in boosts.DAMAGE_ENGLISH else value


def damage_tip(value: str) -> str:
    """«Disparo · Shooting», con el nombre del libro; nada si no es de la lista."""
    key = boosts.damage_key(value)
    return " · ".join(dict.fromkeys((damage_name(key), key))) if key in boosts.DAMAGE_ENGLISH else ""


def guard_types(english: bool = False) -> dict[str, str]:
    """Contra qué se protege o resiste, en el idioma de la aplicación (o en inglés), por su clave."""
    if english:
        return dict(zip(boosts.GUARD_TYPES, boosts.GUARD_ENGLISH, strict=True))
    return dict(zip(boosts.GUARD_TYPES, (
        _("Físico"), _("Energía"), _("Fuego o calor"), _("Frío"), _("Electricidad"), _("Radiación"),
        _("Luz o láser"), _("Toxinas y venenos"), _("Enfermedades"), _("Envejecimiento"), _("Golpes contundentes"),
        # «Cinética»: no es la característica Fuerza, es el daño de un poder de ese tipo (telequinesis, campos de
        # fuerza...); «Telequinesis» aparte, como su propio tipo, no fundido con el anterior (issue #45)
        _("Cinética"), _("Telequinesis"), _("Corrosión o ácido"), _("Presión o vacío"), _("Mental"), _("Magia")),
        strict=True))


def guard_type_hints() -> dict[str, str]:
    """Una frase de qué es cada tipo de `guard_types()`: la leyenda de la casilla, para no confundir los que se
    parecen (Físico/Golpes contundentes, Cinética/Telequinesis...) (issue #45)."""
    return dict(zip(boosts.GUARD_TYPES, (
        _("Daño físico de contacto en general: golpes, cortes, disparos"),
        _("Energía genérica, cuando no encaja en una de las concretas de abajo"),
        _("Fuego, llamas o calor intenso"), _("Frío extremo"), _("Descargas eléctricas"),
        _("Radiación (nuclear, cósmica...)"), _("Luz muy intensa o un láser"),
        _("Venenos y sustancias tóxicas"), _("Enfermedades, infecciones"), _("Envejecimiento forzado"),
        _("Solo impacto o concusión (puñetazos, porrazos, caídas); no cubre cortes ni disparos"),
        _("El daño de un poder de tipo Fuerza (campos o golpes de energía cinética); no es tu característica "
          "Fuerza"),
        _("Ataques telequinéticos: mover o golpear con la mente, sin tocarlo"),
        _("Corrosión o ácido"), _("Presión, vacío o profundidad (altitud, el espacio, el fondo del mar...)"),
        _("Ataques psíquicos o mentales, no físicos"), _("Magia o hechizos")), strict=True))


def guard_names() -> dict[str, str]:
    return {"protection": _("Protección"), "resistance": _("Resistencia")}


def tipo_names() -> dict[str, str]:
    """Cómo se llama cada tipo de poder en el selector de hoy: los aspectos de `boosts.TIPOS` y, aparte (ya no es
    uno de ellos desde la issue #45), «Equipamiento»."""
    names = dict(zip(boosts.TIPOS, (_("Ataque"), _("Defensa"), _("Alteración")), strict=True))
    names["gear"] = _("Equipamiento")
    return names


def tipo_short_names() -> dict[str, str]:
    """Su rótulo corto, junto al icono en la cabecera de un poder (`_tipo_buttons`): nunca solo el icono, sin
    texto (issue #45)."""
    names = dict(zip(boosts.TIPOS, (_("At"), _("Def"), _("Alt")), strict=True))
    names["gear"] = _("Eq")
    return names


# el icono de cada tipo, para marcarlo si lo tiene
TIPO_ICONS = {"attack": ("weather-storm-symbolic", "dialog-warning-symbolic"),
             "defense": ("security-high-symbolic", "channel-secure-symbolic"),
             "alteration": ("starred-symbolic", "view-refresh-symbolic"),
             "gear": ("package-x-generic-symbolic", "applications-utilities-symbolic")}


def _guard_other_label(other: str, english: bool = False) -> str:
    """Lo que escribiste a mano como «otro tipo»: si coincide con uno de la lista (p. ej. de antes de que ese tipo
    tuviera su propia casilla), se traduce igual que ellos; si no, se queda tal cual lo escribiste."""
    if not other:
        return other
    match = next((key for key, name in guard_types().items() if name.casefold() == other.casefold()), None)
    return guard_types(english)[match] if match else other


def _guard_against(types: list, other: str, english: bool = False) -> str:
    names = guard_types(english)
    other = _guard_other_label(other, english)
    return ", ".join([*(names[key] for key in types), *([other] if other else [])])


def _guard_label(guard, english: bool = False) -> str:
    """El rótulo de una guarda (un hijo con tipo=="defense"): si protege o resiste, sin el detalle de contra qué
    (va aparte, en un desplegable con `_guard_hint`: con muchos tipos marcados, no alarga la fila ni el título)."""
    return guard_names()[guard.guard_kind] if guard.guard_kind else ""


def _guard_hint(guard, english: bool = False) -> str:
    """Contra qué protege o resiste esta guarda, para el desplegable junto a su rótulo."""
    return _guard_against(guard.guard_types, guard.guard_other, english).lower()


def _guard_hint_button(hint: str) -> Gtk.Widget | None:
    """El desplegable («bombilla») con contra qué protege o resiste, si lo tiene."""
    if not hint:
        return None
    return Gtk.MenuButton(icon_name=pick_icon("dialog-information-symbolic"), has_frame=False,
                          popover=Gtk.Popover(child=Gtk.Label(label=hint, wrap=True, max_width_chars=30)),
                          valign=Gtk.Align.CENTER, tooltip_text=_("Contra qué"))


def _guard_key_cell(label: str, hint: str, *styles: str, wrap_label: bool = False) -> Gtk.Widget:
    """La celda del rótulo de una fila: con el botón del desplegable al lado, si tiene contra qué."""
    if not hint:
        cell = meta_cell(label, "meta-key", *styles)
        cell.set_wrap(wrap_label)
        return cell
    box = Gtk.Box(spacing=4, css_classes=["meta-cell", "meta-key", *styles])
    box.append(Gtk.Label(label=label, xalign=0, hexpand=True, wrap=True, max_width_chars=10))
    box.append(_guard_hint_button(hint))
    return box


def _poder_label(element, english: bool = False) -> str:
    """Su nombre a mostrar: el que tiene, o si es una guarda sin nombre propio, lo que protege o resiste."""
    return element.label or (_guard_label(element, english) if element.is_guard else element.label)


def _element_rank(element):
    """El primer nivel con rango de sus propios datos (el código no cambia con el idioma): colorea su marco y, aunque
    esté plegada, la cabecera de su pliegue."""
    values = [value for _label, value in element.stats] + [element.level, element.material, element.damage]
    values += [guard.level for guard in element.children if guard.is_guard]
    for value in values:
        if value and (found := boosts.ranked(value)):
            return found
    return None


def _element_accent(element) -> int | None:
    found = _element_rank(element)
    return rank_step(found) if found else None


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

    def gear(self, member: int) -> set:
        try:
            return rpgfixes.Fixes(self.index).gear(self.path, self.pages, member)
        except rpgfixes.FixesError:
            return set()

    def set_gear(self, member: int, block: str, on: bool) -> None:
        rpgfixes.Fixes(self.index).set_gear(self.path, self.pages, self.name, member, block, on)

    def form_data(self, member: int) -> dict:
        try:
            return rpgfixes.Fixes(self.index).form_data(self.path, self.pages, member)
        except rpgfixes.FixesError:
            return {}

    def set_form_data(self, member: int, forms: dict) -> None:
        rpgfixes.Fixes(self.index).set_form_data(self.path, self.pages, self.name, member, forms)

    def save(self, member: int, elements: list) -> None:
        rpgfixes.Fixes(self.index).set_elements(self.path, self.pages, self.name, member, elements)


def _gain(mine, other) -> str:
    """Lo que se gana o se pierde al pasar a la otra cifra: en niveles (CS) si las dos dicen el suyo, o en puntos si son
    cifras sueltas. Con su color, en marcado; vacío si no hay diferencia que contar."""
    if mine is not None and other is not None and hasattr(mine, "rank"):
        first, second = rank_step(mine), rank_step(other)
        steps, unit = (second - first if first and second else 0), " CS"
    else:
        try:
            steps, unit = int(str(other).strip()) - int(str(mine).strip()), ""
        except ValueError:
            return ""
    if not steps:
        return ""
    return f'<span foreground="{GAINED if steps > 0 else LOST}"><b>{steps:+d}{unit}</b></span> '


def _versus(gain: str, text: str, step: int | None = None, lead: str = "") -> Gtk.Label:
    """Lo de la forma con la que se compara, bajo lo de la que se ve: antes del nivel, lo que se gana o se pierde."""
    made = _value("")
    said = _markup(text)
    if step:
        color, light = RANK_PALETTE[min(step, RANK_COLORS) - 1]
        said = f'<span background="{color}" foreground="{"white" if light else "black"}"> {said} </span>'
    made.set_markup(gain + (_markup(lead) + " " if lead else "") + said)
    made.add_css_class("versus-value")
    return made


def _compared(top: Gtk.Widget, below: Gtk.Widget) -> Gtk.Box:
    both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
    top.set_vexpand(True)
    both.append(top)
    both.append(below)
    return both


def _statistics_table(statistics: Statistics, versus: Statistics | None = None, heading: bool = True,
                      boosted: bool = False):
    """Con `versus`, cada dato distinto lleva debajo el de la forma con la que se compara. `heading`: el título dentro de
    la tabla; si ya va en el apartado plegable que la contiene, sobra. `boosted`: `versus` es lo de antes de las mejoras,
    así que se cuenta lo que han hecho ellas, no lo que se perdería al volver."""
    table = MetaTable()
    if heading:
        table.head(meta_cell(_("Características"), "meta-heading"))
    names = ability_names()
    lead = _("antes:") if boosted else ""

    def gain(mine, other) -> str:
        return _gain(other, mine) if boosted else _gain(mine, other)
    for at, (letter, stat) in enumerate(zip(ABILITIES, statistics.abilities, strict=True)):
        shown = _shown_stat(stat)
        if stat.deduced:
            shown += " *"
        other = versus.abilities[at] if versus is not None else None
        if other is not None and (other.rank, other.number) == (stat.rank, stat.number):
            other = None
        made = _stat_value(shown, rank_step(stat), stat)
        if other is not None:
            below = _versus(gain(stat, other), _shown_stat(other), rank_step(other), lead)
            below.set_tooltip_text(_book_stat(other))
            made = _compared(made, below)
        table.row(names[letter], made)
    for field, label in (("health", _("Salud")), ("karma", _("Karma")), ("resources", _("Recursos")),
                         ("popularity", _("Popularidad"))):
        value = getattr(statistics, field)
        other = getattr(versus, field) if versus is not None else None
        if value not in (None, "") or other not in (None, ""):
            if other == value:
                other = None
            # los recursos son un rango («GD (10)») y se escriben como las características; las demás, cifras sueltas
            found, rest = (boosts.ranked(str(item)) if field == "resources" and item else None for item in (value, other))
            shown = "—" if value in (None, "") else _shown_stat(found) if found else str(value)
            ranked = read_stat(str(value)) if field == "resources" and value else None
            made = _stat_value(shown, rank_step(ranked) if ranked else None, found)
            if other not in (None, ""):
                won = gain(found, rest) if field == "resources" else gain(value, other)
                made = _compared(made, _versus(won, _shown_stat(rest) if rest else str(other),
                                               rank_step(rest) if rest else None, lead))
            table.row(label, made)
    return table.grid


def scale_table():
    """La leyenda del gráfico: los 16 niveles con su color, su nombre y su alcance, en tres grupos. Se enseñan todos,
    aunque el personaje no llegue tan lejos."""
    table = MetaTable()
    groups = {1: _("Escala corriente"), HUMAN_STEPS + 1: _("Escala Divina"),
              HUMAN_STEPS + 4: _("Escala cósmica")}
    for number, (rank, value) in enumerate(RANKS.items(), 1):
        if number in groups:
            table.full(meta_cell(groups[number], "meta-title"))
        name, english = rank_name(rank), RANK_ENGLISH[rank]
        short = level_text(Stat(rank, value))
        # el nombre en inglés, si es de ayuda, va al pasar el ratón, no en la propia celda (issue #45)
        key = meta_cell(f"{number} · {name}\n{short}", "meta-key", "rank-key", f"rank-{min(number, RANK_COLORS)}",
                        tooltip_text=english if english != name else "")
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
        parts = [f"<b>{_markup(names[letter])}</b>" for letter in letters]   # los sumandos, en negrita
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


def _text_table(pairs: list, extra=None, after=None, skip=(), merged=frozenset()):
    """Un apartado de texto en tabla: cada subtítulo (el nombre de un poder) a la izquierda y lo que dice a la derecha;
    lo que no lleva subtítulo, a todo el ancho. `merged`: puestos cuyo título ya viene dentro de lo que pone
    `extra(puesto)` (la propia cabecera de su pliegue), así que aquí no se repite."""
    table = MetaTable()
    for at, (subtitle, value) in enumerate(pairs):
        if at in skip:
            continue
        below = extra(at) if extra is not None else None   # `extra(puesto)`: lo que va debajo del bloque
        if at in merged:   # su título ya va dentro de `below`: la cabecera, coloreada, de su propio pliegue
            pass
        elif subtitle and below is not None:   # a todo el ancho: su nombre y, debajo, lo añadido
            table.full(meta_cell(subtitle, "meta-key"))
        elif subtitle and value:
            key = meta_cell(subtitle, "meta-key")
            key.set_width_chars(8)
            key.set_max_width_chars(12)   # la descripción se lleva casi todo el ancho
            table.full_row(key, _long_value(value))
        elif subtitle or value:
            table.full(_long_value(value) if value else meta_cell(subtitle, "meta-key"))
        if below is not None:
            table.full(below)
    if after is not None:   # `after(tabla)`: filas de más al final
        after(table)
    table.grid.set_margin_top(6)
    return table.grid


class RecordView(Gtk.Box):
    switchable = True   # las mejoras se pueden aplicar: hay características a la vista
    reorderable = False
    editable = False    # si se puede editar/añadir/quitar un elemento aquí: solo en el Taller (`BlockElements`).
                        # en la ficha normal solo se traduce y se maqueta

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
        self.seeded: set[tuple[str, str]] = set()    # las que ya se activaron solas
        self.element_form: tuple[str, int] | None = None   # el que se edita: (poder o talento, puesto; -1: nuevo)
        self.manifestation_form: tuple[str, int, int] | None = None   # la que se edita: (poder, puesto, su puesto; -1: nueva)
        self.original, self.problem = False, ""
        self.wide = False   # a la par con Características (ver `_set_wide_mode`): con dos columnas, no antes
        self.folds: dict[str, bool] = {}   # qué apartados dejas abiertos o cerrados, solo mientras dure esta ficha
        self.section_folds: list = []
        self.manifestation_folds: list = []
        self.block_folds: list = []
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

    def _set_wide_mode(self, mode: str):
        """Lo llama el `RecordLayout` de fuera cada vez que mide: con dos columnas (`mode == "wide"`), Datos
        personales se va con Características, a la izquierda, en vez de a la derecha con el resto."""
        wide = mode == "wide"
        if wide != self.wide:
            self.wide = wide
            self._later_redraw()   # no en medio de la propia medida del `RecordLayout`

    def _picked(self, picker, _property):
        self.index, self.problem = picker.get_selected(), ""
        self.form, self.versus = 0, None
        self.applied, self.seeded, self.element_form, self.manifestation_form = set(), set(), None, None
        self.redraw()

    def _form_picked(self, picker, _property):
        self.form = picker.get_selected()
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
        """Con la bandera del original, la ficha en inglés, rótulos incluidos; los controles, no."""
        shown: list = []
        kept = layoutbar.kept()
        with reading_in_english(self.original), \
                textlayout.using(layoutbar.lookup(self.window, kept), shown):
            self._draw()
        if shown:
            icons, below = layoutbar.controls(self.window, self, list(dict.fromkeys(shown)), kept, self._redraw_seen)
            after = self.edit_button
            for made in icons:
                self.actions_bar.insert_child_after(made, after)
                after = made
            if below is not None:
                self.controls.append(below)

    def _redraw_seen(self):
        """Puede que ahora se vea otra vista de la misma ficha."""
        view = self.window._rpg_view or self
        view.redraw()

    def _draw(self):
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
        self.titles, self.titles_pending = {}, []
        if spanish_interface() and original:
            automatic = saved.get(original)
            complete = automatic is not None or not glossary.pending(original)
            automatic = automatic or glossary.localize(original)
            self.titles = saved.titles(original)
            self.titles_pending = untitled(member, original, self.titles)
            automatic = with_titles(original, automatic, self.titles)
            by_hand = bool(member.es_background or member.es_texts)
            if by_hand:   # lo escrito a mano en la ficha corregida manda; si está todo, no hay nada que pedir
                automatic = written_spanish(member, automatic)
                complete = complete or not missing_spanish(member)
            spanish = translate.with_edits(original, automatic, saved.edits(self.member_ident))
        # sin interfaz en español no hay traducción, pero tus correcciones valen igual
        own = translate.with_edits(original, original, saved.edits(self.member_ident))
        shown = self.shown = original if self.original else spanish if spanish is not None else own
        forms = member.forms
        self.form = min(self.form, max(0, len(forms) - 1))
        with reading_in_english(False):   # lo de fuera de la ficha no cambia de idioma
            if self.on_shown is not None:
                self.on_shown(self.positions[self.index], self.form)
            if self.on_name is not None:
                self.on_name(saved.member_name(self.member_ident), self.original or spanish is None)
        read_statistics = forms[self.form].statistics if forms else None
        statistics = read_statistics
        if statistics is not None and not self.original:
            statistics = corrected(statistics, saved.edits(self.stats_ident))
        self.form_choices = (self.form_names(forms, spanish is not None and not self.original)
                             if self.elements is not None and boosts.distinct(forms) else [])
        self.shown_form = self.form if self.form_choices else None
        self.belongs = self.elements.belongs(self.positions[self.index]) if self.form_choices else {}
        self.others: dict = {}
        self.block_boxes: dict = {}
        self.section_folds = []
        self.manifestation_folds = []
        self.block_folds = []
        self.summary: dict = {}
        self.summary_links: dict = {}
        self.form_data = self.elements.form_data(self.positions[self.index]) if self.form_choices else {}
        self.form_pending = rpgforms.pending(self.form_data) if spanish is not None and not self.original else []
        self.main_pending = not complete
        if len(forms) > 1:
            names = self.form_names(forms, spanish is not None and not self.original)
            with reading_in_english(False):   # los selectores son controles de la aplicación
                self.form_picker = self._form_row(_("Forma:"), names, self.form, self._form_picked)
                others = [number for number in range(len(forms)) if number != self.form]
                self.versus_picker = self._form_row(
                    _("Comparar con:"), [_("Ninguna"), *(names[number] for number in others)],
                    others.index(self.versus) + 1 if self.versus in others else 0, self._versus_picked)
        # lo que escribiste en una ficha corregida se rehace en el taller, bloque a bloque: aquí no se toca
        done = complete and not self.form_pending and not self.titles_pending
        again = (done and saved.get(original) is not None and not (member.es_background or member.es_texts))
        self._append_actions(original, spanish is not None, done, again)   # arriba: los apartados van seguidos
        versus = None
        if self.versus is not None and self.versus < len(forms):
            versus = forms[self.versus].statistics
            if not self.original:
                versus = corrected(versus, saved.edits(self._stats_ident(self.versus)))
        mine = self.elements.load(self.positions[self.index]) if self.elements is not None else []
        self.mine, self.blocks = mine, self._block_keys()
        self.english = original
        # también las manifestaciones (element.children), no solo los poderes de primer nivel: si no, su interruptor
        # se enseña en Características (ver `_boost_switches`) pero nunca llega a aplicarse ni a conservarse
        everyone = [part for element in mine for part in (element, *element.children)]
        for element in everyone:   # lo que viene activado, la primera vez que se ve; si lo apagas, apagado se queda
            if _boosts_self(element) and element.default_on and element.switch not in self.seeded:
                self.seeded.add(element.switch)
                self.applied.add(element.switch)
        self.applied &= {element.switch for element in everyone if _boosts_self(element)}
        active = [element for element in everyone if _boosts_self(element) and element.switch in self.applied and self._here(element)]
        self.switches: list = []
        self.block_buttons: dict = {}
        self.pictures: list = []
        unboosted = None
        if statistics is not None and active:
            unboosted, statistics = statistics, boosts.apply(statistics, active)
            versus = versus or unboosted
        if statistics is not None:
            chart = RankChart(statistics, ability_names(), versus)
            self.chart = chart
            inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=4)
            if (quick := self._boost_switches()) is not None:
                inside.append(quick)
            drawing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            drawing.append(chart_with_scale(chart, statistics))
            if unboosted is not None and versus is unboosted:
                drawing.append(_text(_("En color, con {what}; en línea discontinua (┄), sin mejoras.").format(
                    what=", ".join(dict.fromkeys(f"«{boosts.in_view(element, self.original).label}»" for element in active))), "rank-caption"))
            elif versus is not None:
                shown_names = self.form_names(forms, spanish is not None and not self.original)
                drawing.append(_text(_("En color, «{shown}»; en línea discontinua (┄), «{other}».").format(
                    shown=shown_names[self.form], other=shown_names[self.versus]),
                    "rank-caption"))
            numbers = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
            numbers.append(_statistics_table(statistics, versus, heading=False,
                                             boosted=unboosted is not None and versus is unboosted))
            message, style = verdict(statistics)
            numbers.append(_text(message, style))
            if any(stat.deduced for stat in statistics.abilities):
                numbers.append(_text(_("* La cifra no se leyó bien: sale de la suma del juego y coincide con su "
                                      "rango."), "dim-label"))
            inside.append(WrapLine(drawing, numbers, SIDE_BY_SIDE))   # a la par si caben
            self.holder.append(self._fold(_("Características"), inside, True, "statistics"))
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
        if folds := [*self.section_folds, *self.manifestation_folds, *self.block_folds]:
            self.actions_bar.append(self._fold_all_button(folds))

    # ---- Tus elementos y sus mejoras ----------------------------------------------------
    def _later_redraw(self):
        GLib.idle_add(lambda: self.redraw() and False)   # fuera del aviso: al redibujar se quita lo que se ha pulsado

    def _book_name(self, key: str) -> str:
        """El nombre en inglés de ese poder, talento u objeto del libro; vacío si es un párrafo sin título."""
        for section in self.english:
            keys = self.blocks.get(section.title, [])
            if key in keys:
                label = section.fields[keys.index(key)][0]
                return "" if label == section.title else label
        return ""

    def _show_editor_part(self, name: str) -> None:
        """Pasa a esa pestaña del formulario de un elemento, abierto en este momento: al elegir un Tipo, o al
        proponer datos leyendo el texto del libro."""
        page = self._editor_pages.get(name) if hasattr(self, "_editor_pages") else None
        if page is not None:
            self.editor_notebook.set_current_page(page)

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

    def _form_chooser(self, forms: list) -> tuple[Gtk.MenuButton, list]:
        """El botón redondo de la forma: «Todas» o las que marques. Resaltado cuando no es de todas."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        every = Gtk.CheckButton(label=_("Todas"), active=not forms)
        checks = [Gtk.CheckButton(label=name, active=at in forms) for at, name in enumerate(self.form_choices)]
        for check in (every, *checks):
            box.append(check)
        button = Gtk.MenuButton(icon_name=pick_icon("avatar-default-symbolic", "system-users-symbolic"),
                                popover=Gtk.Popover(child=box), css_classes=["circular"], valign=Gtk.Align.CENTER)
        syncing = []

        def say():
            names = ", ".join(self.form_choices[at] for at, check in enumerate(checks) if check.get_active())
            button.set_tooltip_text(_("Forma: {names}").format(names=names or _("Todas")))
            if names:
                button.add_css_class("form-marked")
            else:
                button.remove_css_class("form-marked")

        def toggled(check):
            if syncing:
                return
            syncing.append(True)
            if check is every:
                for other in checks:
                    other.set_active(False)
            every.set_active(not any(other.get_active() for other in checks))
            syncing.clear()
            say()
        for check in (every, *checks):
            check.connect("toggled", toggled)
        say()
        button.every = every
        return button, checks


    def _keep_mark(self, save):
        try:
            save()
        except (rpgfixes.FixesError, OSError) as error:
            self.element_problem.set_text(_("No se ha podido guardar: {error}").format(error=error))
            self.element_problem.set_visible(True)
            return
        self._later_redraw()

    def _found_tipos(self, elements: list) -> set[str]:
        """Qué tipos (de `boosts.TIPOS`) tienen estos elementos o sus hijos, aunque no lo tengan puesto todavía (se
        infiere, como en el selector de su formulario); con varios aspectos a la vez (Mjolnir: Ataque y Alteración),
        se cuentan todos, no solo el primero (issue #45). Lo marcado como equipamiento a mano antes de este cambio
        (`element.gear`) también cuenta como «gear», aunque sus aspectos sean otros (p. ej. un arma de Ataque)."""
        everyone = [child for element in elements for child in (element, *element.children)]
        found = {kind for child in everyone for kind in (child.tipos or boosts.infer_tipos(child))}
        if any(child.gear for child in everyone):
            found.add("gear")
        return found

    @reading_in_english(False)   # controles: en el idioma de la aplicación
    def _tipo_buttons(self, elements: list, small: bool = False) -> list[Gtk.Widget]:
        """Un chip (icono y un rótulo corto) por cada tipo (Ataque/Defensa/Alteración/Equipamiento), siempre los
        cuatro, de solo lectura: su estado (acentuado o apagado) viene del Tipo elegido en el formulario, no se
        marca a mano. Nunca solo el icono, sin texto (issue #45). `small` los encoge, para ponerlos junto al
        título sin gastar una fila aparte."""
        found = self._found_tipos(elements)
        names, short = tipo_names(), tipo_short_names()
        buttons = []
        for kind, icons in TIPO_ICONS.items():
            classes = ["tipo-marked" if kind in found else "tipo-unmarked", "tipo-chip"]
            image = Gtk.Image.new_from_icon_name(pick_icon(*icons))
            image.set_pixel_size(12 if small else 16)
            child = Gtk.Box(spacing=3, valign=Gtk.Align.CENTER)
            child.append(image)
            child.append(Gtk.Label(label=short[kind], css_classes=["tipo-chip-label"]))
            button = Gtk.Button(child=child, tooltip_text=names[kind], valign=Gtk.Align.CENTER,
                                css_classes=[*classes, "tipo-mini"] if small else classes)
            buttons.append(button)
        return buttons

    @reading_in_english(False)   # controles: en el idioma de la aplicación
    def _fold_all_button(self, folds: list) -> Gtk.Widget:
        """Plegar o desplegar de golpe todos los apartados y lo que cuelga de ellos (otras formas, manifestaciones):
        redondo, como sus compañeros de la barra, y con el icono de lo que va a pasar (lo contrario de cómo está)."""
        button = Gtk.Button(css_classes=["circular", "handbook-edit"], valign=Gtk.Align.CENTER)

        def refresh():
            opening = not all(expander.get_expanded() for expander in folds)
            button.set_icon_name(pick_icon("view-fullscreen-symbolic") if opening
                                 else pick_icon("view-restore-symbolic"))
            button.set_tooltip_text(_("Desplegar todo") if opening else _("Plegar todo"))

        def toggle(_button):
            opening = not all(expander.get_expanded() for expander in folds)
            for expander in folds:
                expander.set_expanded(opening)
            refresh()
        button.connect("clicked", toggle)
        refresh()
        return button

    def _other_forms(self, section: str, count: int, child: Gtk.Widget) -> Gtk.Widget:
        """Lo que es de otras formas: plegado y, al abrirlo, atenuado."""
        child.add_css_class("other-form")
        title = ngettext("{count} de otra forma", "{count} de otras formas", count).format(count=count)
        fold = f"{section}:others"
        expander = Gtk.Expander(label=title, child=child, expanded=self.folds.get(fold, False))
        expander.connect("notify::expanded", lambda widget, _p: self.folds.__setitem__(fold, widget.get_expanded()))
        self.section_folds.append(expander)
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

    def _block_titles(self) -> dict[str, str]:
        """El título de cada bloque tal como se ve ahora (traducido o corregido), por su clave: `Element.name` se
        queda con el que tenía al crearse (el del libro, en inglés) y no seguía las traducciones posteriores; un
        nombre que coincide en los dos idiomas (Mjolnir) no delataba el problema, pero otro (Belt of Strength) sí.
        La clave se calcula sobre el subtítulo original (`self.blocks`, de `self.raw`), nunca sobre el ya traducido:
        si no, la propia traducción del subtítulo cambia la clave y deja de encontrar nada (bug visto al probarlo:
        «Belt of Strength» -> «Powers/Cinturón de fuerza», que ya no es `element.block`)."""
        found = {}
        for section in self.shown:
            keys = self.blocks.get(section.title)
            if keys is None:
                continue
            for key, (label, _value) in zip(keys, section.fields, strict=True):
                found[key] = label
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

    def _boost_switches(self) -> Gtk.Widget | None:
        """Todas las mejoras de la forma que se ve, juntas sobre las características: el mismo interruptor que en cada
        poder y en cada una de sus manifestaciones."""
        everyone = [part for element in self.mine for part in (element, *element.children)]
        found = {element.switch: element for element in everyone if _boosts_self(element) and self._here(element)}
        if not found:
            return None
        titles = self._block_titles()
        box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=12, row_spacing=4,
                                    max_children_per_line=4, css_classes=["cv-powers", "quick-boosts"])
        for element in found.values():
            seen = boosts.in_view(element, self.original)
            # el título de un bloque del libro se traduce aparte (pestaña Traducción): `seen.label` se queda con el
            # que tenía el elemento al crearse si no se busca aquí (issue #45)
            label = titles.get(element.block, seen.label) if element.block else seen.label
            row = Gtk.Box(spacing=6)
            row.append(self._switch(element))
            row.append(Gtk.Label(label=label, xalign=0, wrap=True, max_width_chars=30))
            box.append(row)
        return box

    def _element_card(self, mine: list, at: int, key: str | None = None, buttons: list | None = None,
                      framed: bool = True) -> Gtk.Widget | None:
        """Lo de un elemento, en dos tablas aparte: sus datos propios, si los tiene, y lo que mejora al personaje, con
        el interruptor en su título. Con `key`, la primera lleva además cómo editarlo y quitarlo (a los tuyos les va
        junto a su nombre); con `buttons`, esos en vez de los de `key`. Con `framed=False`, sin su propio marco de
        color (porque ya lo pone quien la envuelve, como una manifestación)."""
        element = mine[at]
        seen = boosts.in_view(element, self.original)   # solo para leerlo: lo que se activa sigue siendo `element`
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        buttons = list(buttons) if buttons is not None else ([] if key is None else self._element_buttons(mine, at, key))

        def heading(table, title: str, *more):
            top = Gtk.Box(spacing=4, css_classes=["meta-cell", "meta-heading"], hexpand=True)
            top.append(Gtk.Label(label=title, xalign=0, hexpand=True, wrap=True, max_width_chars=24))
            for part in more:
                top.append(part)
            table.head(top)
        # (rótulo, valor, si es un nivel, contra qué si es una guarda): el alcance y la munición son cantidades
        own = [(label, value, True, "") for label, value in seen.stats]
        own += [(label, value, True, "") for label, value in ((_("Nivel"), element.level),
                                                          (_("Resistencia del material"), element.material)) if value]
        own += [(label, value, label == _("Daño"), "") for label, value in _details(seen)]
        own += [(_guard_label(guard, self.original), guard.level, True, _guard_hint(guard, self.original))
               for guard in element.children if guard.is_guard and self._here(guard)]
        accent = _element_accent(element)   # el nivel que colorea el marco de la tarjeta
        if own:
            table = MetaTable()
            for label, value, level, hint in own:
                found = boosts.ranked(value) if level else None
                step = rank_step(found) if found else None
                if self.original and label:   # «Cuerpo» y demás, guardados en tu idioma: en inglés, si se conocen
                    label = _(label)
                made = _stat_value(_shown_stat(found), step, found) if found else _value(value)
                if label == _("Tipo") and (tip := damage_tip(seen.damage_type)):
                    made.set_tooltip_text(tip)
                made = _with_scale_strip(made, found)
                classes = (f"rank-{min(step, RANK_COLORS)}",) if step else ()
                if hint:
                    table.full_row(_guard_key_cell(label, hint, *classes), made)
                else:
                    table.row(label, made, wrap_label=True, classes=classes)
                if (revealer := getattr(made, "scale_revealer", None)) is not None:
                    table.full(revealer)   # a todo el ancho: lo mismo que ocupan las dos celdas de la banda
            card.append(table.grid)
        if element.boosts:
            table = MetaTable()
            heading(table, seen.situation or _("Efecto"),
                    *([self._switch(element)] if self.switchable and _boosts_self(element) and self._here(element)
                      else []))
            for label, value in _changes(element):
                table.row(label, _value(value))
            card.append(table.grid)
        empty_card = card.get_first_child() is None
        if buttons and self.reorderable and empty_card:   # en el taller, con título: que se sepa qué se mueve
            table = MetaTable()
            heading(table, _("Imagen"), *buttons)
            card.prepend(table.grid)
        elif buttons:   # sin cabecera «Datos»: el lápiz va en su propia línea, no dentro de una tabla
            line = Gtk.Box(spacing=2, halign=Gtk.Align.END)
            for button in buttons:
                line.append(button)
            card.prepend(line)
        if accent and framed:
            card.add_css_class("element-card")
            card.add_css_class(f"rank-{min(accent, RANK_COLORS)}")
        return card if card.get_first_child() is not None else None

    def _with_buttons(self, picture: Gtk.Widget, buttons: list) -> Gtk.Widget:
        """La imagen con cómo editarla y quitarla a su derecha, sin taparla: se ve de qué son los botones."""
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.START)
        for button in buttons:
            button.remove_css_class("flat")
            button.add_css_class("circular")
            side.append(button)
        line = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        line.append(picture)
        line.append(side)
        return line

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
                # solo los bytes: la textura la construye PageViewer al volver al hilo principal (issue #45)
                data = image_bytes_from(found, (LARGE_SIDE, LARGE_SIDE))
                return [data] if data is not None else []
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
        remove = Gtk.Button(icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), css_classes=["flat"],
                           tooltip_text=_("Quitar imagen"))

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

        def edit_picture(source: Path):
            from .extractor import ImageExtractor
            store = self.elements
            self.window.extractor = ImageExtractor(self.window, store.path, store.pages, store.name, show,
                                                    store.index, picture=source)
            self.window.extractor.present()

        def choose(_button):
            def chosen(dialog, result):
                try:
                    found = dialog.open_finish(result)
                except GLib.Error:
                    return
                if found.get_path() is not None:
                    edit_picture(Path(found.get_path()))
            Gtk.FileDialog(title=_("Imagen del objeto o poder"), filters=image_filters()).open(self.get_root(), None,
                                                                                              chosen)

        def extract(_button):
            from .extractor import ImageExtractor
            store = self.elements
            self.window.extractor = ImageExtractor(self.window, store.path, store.pages, store.name, show, store.index)
            self.window.extractor.present()
        buttons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=4, max_children_per_line=4)
        pick = Gtk.Button(icon_name=pick_icon("document-open-symbolic"), css_classes=["flat"],
                          tooltip_text=_("Elegir imagen… (o arrastra un archivo aquí)"))
        pick.connect("clicked", choose)
        cut = Gtk.Button(icon_name=pick_icon("edit-cut-symbolic"), css_classes=["flat"], tooltip_text=_(
            "Extraer del PDF: arrastras un rectángulo sobre la figura, en sus páginas"))
        cut.connect("clicked", extract)
        remove.connect("clicked", lambda _b: show(""))
        for button in (pick, cut, remove):
            buttons.append(button)
        box.append(preview)
        box.append(buttons)
        box.append(problem)
        accept_drop(box, edit_picture)
        show(name)
        return box

    def _block_stats(self, key: str) -> list:
        """Los datos con rango de los tuyos en ese bloque que son de la forma que se ve (puede haber más de uno, por
        ejemplo una imagen suelta y, aparte, sus datos): uno o varios chips para el título de su pliegue. Lo de otra
        forma no cuenta: ya va aparte, plegado bajo «de otra forma»."""
        found = []
        for element in self.mine:
            if element.block == key and self._here(element):
                found += self._element_stats(element)
        return found

    def _block_title(self, title: str, stat, extra: list[Gtk.Widget] | None = None) -> Gtk.Widget:
        """El título de un poder u objeto: ya es la cabecera de su pliegue, coloreado del todo si tiene nivel (con su
        chip, visible aunque esté plegado: no hace falta abrirlo para verlo). `extra` (los iconos de tipo, pequeños)
        va al final de la misma línea, para no gastar una fila aparte. El chip va junto a esos iconos, al final: el
        hueco elástico es entre el título y ese grupo, no entre el chip y los iconos."""
        step = rank_step(stat) if stat else None
        classes = ["meta-cell", "meta-key"] + (["block-title", f"rank-{min(step, RANK_COLORS)}"] if step else [])
        box = Gtk.Box(spacing=8, hexpand=True, css_classes=classes)
        box.append(Gtk.Label(label=title, xalign=0, wrap=True, max_width_chars=28))
        if extra:
            box.append(Gtk.Box(hexpand=True))   # el hueco que sobre, aquí y no entre el chip y los iconos
        if stat:
            chip = Gtk.Label(label=_shown_stat(stat), css_classes=["title-chip"], valign=Gtk.Align.CENTER)
            box.append(chip)
        if extra:
            for widget in extra:
                box.append(widget)
        return box

    def _block_extra(self, key: str, title: str, section: str, titled: bool = True,
                     text: str = "", english: str = "") -> Gtk.Widget:
        """Bajo un bloque del libro: lo que le has añadido (con su interruptor, si mejora algo), de qué formas es y el
        botón para añadir (a los contactos no se les añaden datos)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["meta-cell", "meta-value"],
                      hexpand=True)
        self.block_boxes[key] = box
        mine = self.mine
        here = self._block_here(key)
        if not here:
            box.append(self._form_note(self.belongs[key]))
        attached = [at for at, element in enumerate(mine) if element.block == key]
        # en un bloque de esta forma, lo que has marcado para otras va aparte
        away = [at for at in attached if here and not boosts.of_form(mine[at].forms, self.shown_form)
                and self.element_form != (key, at)]
        shown = [at for at in attached if at not in away]
        pictured = set()   # con imagen (o su hueco): editar/quitar van con ella, no otra vez bajo sus datos
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=8)   # aire bajo el título de su pliegue
        # un mismo poder u objeto del libro puede estar repartido en varios de los tuyos (uno con el nivel, otro con
        # una imagen suelta...): sus manifestaciones son UNAS solas, no una lista y un botón «+ Manifestación» por
        # cada uno de ellos; también de ahí cuelga el hueco de la imagen cuando no tiene ninguna
        manifestation_host = next((at for at in shown if mine[at].children), shown[0] if shown else None)
        for at in [] if self.reorderable else shown:   # primero las imágenes y, debajo, lo que dice el libro
            if self.element_form != (key, at) and (picture := self._element_picture(mine[at])) is not None:
                picture = self._with_buttons(picture, self._element_buttons(mine, at, key))
                pictured.add(at)
                body.append(picture)
        # sin ninguna imagen: editar y quitar quedan igualmente a su lado, en un hueco del mismo tamaño
        if (not self.reorderable and not pictured and section == "Powers" and manifestation_host is not None
                and self.element_form != (key, manifestation_host)):
            picture = self._with_buttons(_no_picture(), self._element_buttons(mine, manifestation_host, key))
            pictured.add(manifestation_host)
            body.append(picture)
        if text:
            body.append(_description(text, None if self.original else english))
        editing = False
        for at in shown:
            if self.element_form == (key, at):
                body.append(self._element_editor(mine, at, key, title, section))
                editing = True
                continue
            if self.form_choices and mine[at].forms and (self.shown_form is None or not self._here(mine[at])):
                body.append(self._form_note(mine[at].forms))
            card_buttons = [] if at in pictured else None
            if (card := self._element_card(mine, at, key, buttons=card_buttons)) is not None:
                if self.reorderable and (picture := self._element_picture(mine[at])) is not None:
                    card.append(picture)   # en el taller, cada imagen con lo suyo
                body.append(card)
        if (section == "Powers" and manifestation_host is not None and self.element_form != (key, manifestation_host)
                and (extra := self._manifestations(key, manifestation_host, mine[manifestation_host])) is not None):
            body.append(extra)
        if away:
            others = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for at in away:
                others.append(self._form_note(mine[at].forms))
                for part in (self._element_picture(mine[at]), self._element_card(mine, at, key)):
                    if part is not None:
                        others.append(part)
            body.append(self._other_forms(key, len(away), others))
        if self.element_form == (key, -1):
            body.append(self._element_editor(mine, -1, key, title, section))
            box.append(body)
            return box
        if section == "Powers" and body.get_first_child() is not None:
            fold_id = f"block:{key}"
            stats = self._block_stats(key)
            force_open = editing or (self.manifestation_form is not None and self.manifestation_form[0] == key)
            if titled:   # el propio título, coloreado, ya es la cabecera del pliegue: no hace falta un «Detalles» aparte
                extra = self._tipo_buttons([element for element in mine if element.block == key], small=True)
                fold_label = self._title_with_stats(title, stats, extra)
            else:
                rank = max((stat for _label, stat, _hint in stats), key=rank_step, default=None)
                with reading_in_english(False):   # rótulo del pliegue: control de la aplicación, no dato traducible
                    fold_label = self._fold_label(_("Detalles"), rank_step(rank) if rank else None)
            expander = Gtk.Expander(label_widget=fold_label, child=body, css_classes=["power-fold"],
                                    expanded=force_open or self.folds.get(fold_id, True))
            expander.connect("notify::expanded",
                             lambda widget, _p, fid=fold_id: self.folds.__setitem__(fid, widget.get_expanded()))
            self.block_folds.append(expander)
            box.append(expander)
        elif body.get_first_child() is not None:
            box.append(body)
        bar = Gtk.Box(spacing=4, halign=Gtk.Align.END)
        # con un Poder ya empezado, todo se pone editando el que hay (el formulario nuevo, con su Tipo), no
        # añadiendo otro suelto al mismo bloque: este «+» es solo para el primero (en el taller, reordenable, sigue
        # haciendo falta para separar un dato suelto en otro de los tuyos)
        if (self.editable and self.element_form is None and titled and section != "Contacts"
                and (section != "Powers" or self.reorderable or not attached)):
            with reading_in_english(False):
                tip = _("Añadir datos, imagen o una mejora a «{name}»").format(name=title)
            add = Gtk.Button(icon_name=pick_icon("list-add-symbolic"), css_classes=["flat"], tooltip_text=tip)
            add.connect("clicked", lambda _b: self._open_element((key, -1)))
            self.block_buttons[key] = add
            bar.append(add)
        if bar.get_first_child() is not None:
            box.append(bar)
        return box

    @reading_in_english(False)   # controles: en el idioma de la aplicación
    def _element_buttons(self, mine: list, at: int, key: str) -> list:
        if not self.editable:   # en la ficha normal solo se traduce y se maqueta: se edita desde el Taller
            return []
        edit = Gtk.Button(icon_name=pick_icon("document-edit-symbolic"), css_classes=["flat"], valign=Gtk.Align.START,
                          tooltip_text=_("Editar este elemento"))
        edit.connect("clicked", lambda _b: self._open_element((key, at)))
        drop = Gtk.Button(icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), css_classes=["flat"],
                          valign=Gtk.Align.START, tooltip_text=_("Quitar este elemento"))
        drop.connect("clicked", lambda _b: self._drop_element(mine, at))
        return [*self._element_arrows(mine, at), edit, drop]

    def _element_arrows(self, mine: list, at: int) -> list:
        """Subir y bajar, si hay otro elemento en el mismo sitio con quien cambiarse."""
        element = mine[at]
        peers = [other for other in range(len(mine))
                 if mine[other].block == element.block and self._here(mine[other]) == self._here(element)]
        if not self.reorderable or len(peers) < 2:
            return []
        found, where = [], peers.index(at)
        for step, icon, tip in ((-1, "go-up-symbolic", _("Subir este elemento")),
                                (1, "go-down-symbolic", _("Bajar este elemento"))):
            arrow = Gtk.Button(icon_name=pick_icon(icon), css_classes=["flat"], valign=Gtk.Align.START,
                               tooltip_text=tip, sensitive=0 <= where + step < len(peers))
            if 0 <= where + step < len(peers):
                arrow.connect("clicked", lambda _b, other=peers[where + step]: self._swap_elements(mine, at, other))
            found.append(arrow)
        return found

    def _swap_elements(self, mine: list, one: int, other: int):
        elements = list(mine)
        elements[one], elements[other] = elements[other], elements[one]
        self.element_form = None
        self._keep_elements(elements)

    def _own(self, section: str) -> list[int]:
        """Los puestos de lo que has añadido a ese apartado (y lo de un poder que ya no se llama igual: no se pierde)."""
        present = {key for keys in self.blocks.values() for key in keys}
        return [at for at, element in enumerate(self.mine)
                if element.block not in present and element.section == section]

    def _own_away(self, section: str) -> list[int]:
        """De lo tuyo en ese apartado, lo que es de otras formas."""
        return [at for at in self._own(section)
                if not self._here(self.mine[at]) and self.element_form != ("", at)]

    def _element_stats(self, element) -> list[tuple[str, object, str]]:
        """(rótulo, nivel, contra qué si es una guarda) de cada dato propio con rango, en el orden en que salen en
        su tarjeta: para el chip (o varios) de un título."""
        seen = boosts.in_view(element, self.original)
        candidates = [(label, value, "") for label, value in seen.stats]
        candidates += [(label, value, "") for label, value in ((_("Nivel"), element.level),
                                                            (_("Resistencia del material"), element.material),
                                                            (_("Daño"), element.damage)) if value]
        candidates += [(_guard_label(guard, self.original), guard.level, _guard_hint(guard, self.original))
                       for guard in element.children if guard.is_guard and self._here(guard)]
        found = []
        for label, value, hint in candidates:
            if value and (stat := boosts.ranked(value)):
                found.append((_(label) if self.original and label else label, stat, hint))
        return found

    def _title_with_stats(self, title: str, labelled: list, extra: list[Gtk.Widget] | None = None) -> Gtk.Widget:
        """El título de algo con datos propios (un poder del libro, Protección, Resistencia, Vehículos, una
        manifestación...): un solo chip, del color de su nivel, si solo tiene uno. Con varios a la vez (un
        vehículo, una tabla de surf con resistencia/control/velocidad) no hay un único color que valga para
        todos: el título se queda sin teñir y cada dato lleva su propia banda, del color de su propio nivel, una
        debajo de otra — y se ven aunque esté plegada, porque van en la cabecera de su pliegue. `extra` (los iconos
        de tipo) va al final de la línea del título, como con un solo dato."""
        if len(labelled) <= 1:
            return self._block_title(title, labelled[0][1] if labelled else None, extra)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["meta-cell", "meta-key", "block-title"])
        head = Gtk.Box(spacing=8, margin_bottom=4)
        head.append(Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
        for widget in extra or []:
            head.append(widget)
        box.append(head)
        table = MetaTable()
        for label, stat, hint in labelled:
            step = rank_step(stat)
            classes = (f"rank-{min(step, RANK_COLORS)}",) if step else ()
            chip = _stat_value(_shown_stat(stat), step, stat)   # el mismo rótulo que el chip de un solo dato
            chip.remove_css_class("meta-value")
            for name in classes:
                chip.remove_css_class(name)
            chip.add_css_class("title-chip")
            chip.set_halign(Gtk.Align.END)
            chip.set_hexpand(True)
            cell = Gtk.Box(hexpand=True, css_classes=["meta-cell", "meta-value", *classes])
            cell.append(chip)
            table.full_row(_guard_key_cell(label, hint, *classes), cell)
        box.append(table.grid)
        return box

    def _multi_title(self, title: str, element, extra: list[Gtk.Widget] | None = None) -> Gtk.Widget:
        return self._title_with_stats(title, self._element_stats(element), extra)

    def _own_title(self, element, extra: list[Gtk.Widget] | None = None) -> Gtk.Widget:
        return self._multi_title(boosts.in_view(element, self.original).name, element, extra)

    def _own_rows(self, table, section: str, away: bool = False):
        """Al final del apartado: lo tuyo, como un bloque más (todo lo nuevo se añade con un bloque, nunca suelto). Con
        `away`, solo lo de otras formas."""
        mine = self.mine
        others = self._own_away(section)
        for at in others if away else [at for at in self._own(section) if at not in others]:
            element = mine[at]
            if self.element_form == ("", at):
                table.full(self._element_editor(mine, at, section=section))
                continue
            buttons = self._element_buttons(mine, at, "")
            seen_text = boosts.in_view(element, self.original).text
            parts = [self._form_note(element.forms) if away else None, self._element_picture(element),
                     _description(seen_text, None if self.original else "") if seen_text else None,
                     self._element_card(mine, at, buttons=buttons)]
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["meta-cell", "meta-value"],
                           hexpand=True)
            for part in parts:
                if part is not None:
                    body.append(part)
            if section == "Powers" and (extra := self._manifestations("", at, element)) is not None:
                body.append(extra)
            if body.get_first_child() is None:
                continue
            self.block_boxes[f"own:{at}"] = body
            if away or section != "Powers":
                table.full(body)
                continue
            fold_id = f"own:{at}"
            force_open = self.manifestation_form is not None and self.manifestation_form[:2] == ("", at)
            fold_label = self._own_title(element, self._tipo_buttons([element], small=True))
            expander = Gtk.Expander(label_widget=fold_label, child=body, css_classes=["power-fold"],
                                    expanded=force_open or self.folds.get(fold_id, True))
            expander.connect("notify::expanded",
                             lambda widget, _p, fid=fold_id: self.folds.__setitem__(fid, widget.get_expanded()))
            self.block_folds.append(expander)
            table.full(expander)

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

    def _open_manifestation(self, which: tuple[str, int, int] | None):
        self.manifestation_form = which
        self._later_redraw()

    def _keep_manifestations(self, key: str, at: int, changed: list) -> bool:
        """Guarda las manifestaciones de ese poder u objeto, dentro de él, sin tocar sus guardas (se editan aparte,
        en «Datos»)."""
        mine = self.mine
        guards = [child for child in mine[at].children if child.is_guard]
        parent = replace(mine[at], children=[*changed, *guards])
        ok = self._keep_elements([*mine[:at], parent, *mine[at + 1:]])
        if ok:
            self._open_manifestation(None)
        return ok

    def _drop_manifestation(self, key: str, at: int, manifestations: list, number: int):
        def drop():
            self.manifestation_form = None
            self._keep_manifestations(key, at, manifestations[:number] + manifestations[number + 1:])
        confirm.ask(self, _("Se quitará «{name}» de esta ficha.").format(name=manifestations[number].name), drop,
                    _("¿Quitar esta manifestación?"), _("Quitar"))

    @reading_in_english(False)   # controles: en el idioma de la aplicación
    def _manifestation_buttons(self, key: str, at: int, manifestations: list, number: int) -> list:
        if not self.editable:   # en la ficha normal solo se traduce y se maqueta: se edita desde el Taller
            return []
        edit = Gtk.Button(icon_name=pick_icon("document-edit-symbolic"), css_classes=["flat"], valign=Gtk.Align.START,
                          tooltip_text=_("Editar esta manifestación"))
        edit.connect("clicked", lambda _b: self._open_manifestation((key, at, number)))
        drop = Gtk.Button(icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), css_classes=["flat"],
                          valign=Gtk.Align.START, tooltip_text=_("Quitar esta manifestación"))
        drop.connect("clicked", lambda _b: self._drop_manifestation(key, at, manifestations, number))
        return [edit, drop]

    def _fold_label(self, text: str, accent: int | None) -> Gtk.Widget:
        """El rótulo de un pliegue, con una franja de su color si tiene nivel: se ve aunque esté plegado."""
        box = Gtk.Box(spacing=6)
        if accent:
            box.append(Gtk.Box(css_classes=["rank-stripe", f"rank-{min(accent, RANK_COLORS)}"]))
        box.append(Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=28))
        return box

    def _manifestation_fold(self, fold_id: str, manifestation, child: Gtk.Widget) -> Gtk.Widget:
        """Cada manifestación, plegada de serie (como `_other_forms`): su propio título, coloreado del todo, es ya
        su pliegue."""
        # con sus propios chips de tipo, como el título de un bloque o de lo tuyo (issue #45): una manifestación
        # también tiene sus aspectos, y conviene verlos sin desplegarla
        label = self._multi_title(_poder_label(boosts.in_view(manifestation, self.original), self.original),
                                  manifestation, self._tipo_buttons([manifestation], small=True))
        expander = Gtk.Expander(label_widget=label, child=child, expanded=self.folds.get(fold_id, False))
        expander.connect("notify::expanded", lambda widget, _p: self.folds.__setitem__(fold_id, widget.get_expanded()))
        self.manifestation_folds.append(expander)
        return expander

    @reading_in_english(False)   # controles: en el idioma de la aplicación
    def _manifestations(self, key: str, at: int, element) -> Gtk.Widget | None:
        """Las manifestaciones de ese poder u objeto, con el botón para añadir una (sus guardas, aparte, se editan en
        «Datos»: no salen aquí). Lo que es de otra forma va aparte, igual que con los tuyos de un bloque."""
        manifestations = [child for child in element.children if not child.is_guard]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=12)

        def commit(changed, key=key, at=at):
            return self._keep_manifestations(key, at, changed)

        def fold(number: int, manifestation) -> Gtk.Widget:
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8)   # aire bajo su título
            # editar/quitar van junto a la imagen (o a su hueco, si no tiene), como en un bloque: así se ve que no
            # son solo para la imagen, sino para la manifestación entera (issue #45)
            picture = self._element_picture(manifestation) or _no_picture()
            buttons = self._manifestation_buttons(key, at, manifestations, number)
            card = self._element_card(manifestations, number, framed=False)
            seen_text = boosts.in_view(manifestation, self.original).text
            parts = [self._with_buttons(picture, buttons) if buttons else picture,
                     _description(seen_text, None if self.original else "") if seen_text else None,
                     card]
            for part in parts:
                if part is not None:
                    inner.append(part)
            if accent := _element_accent(manifestation):   # el marco de color envuelve toda la manifestación
                inner.add_css_class("element-card")
                inner.add_css_class(f"rank-{min(accent, RANK_COLORS)}")
            return self._manifestation_fold(f"manifestation:{key}:{at}:{number}", manifestation, inner)
        away = [number for number, manifestation in enumerate(manifestations)
                if not boosts.of_form(manifestation.forms, self.shown_form)
                and self.manifestation_form != (key, at, number)]
        for number, manifestation in enumerate(manifestations):
            if number in away:
                continue
            if self.manifestation_form == (key, at, number):
                box.append(self._element_editor(manifestations, number, key="", section=element.section,
                                                commit=commit, object_key=key))
                continue
            box.append(fold(number, manifestation))
        if away:
            others = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for number in away:
                others.append(self._form_note(manifestations[number].forms))
                others.append(fold(number, manifestations[number]))
            box.append(self._other_forms(f"manifestation:{key}:{at}", len(away), others))
        if self.manifestation_form == (key, at, -1):
            box.append(self._element_editor(manifestations, -1, key="", section=element.section,
                                            commit=commit, object_key=key))
        elif self.editable and self.manifestation_form is None:
            add = Gtk.Button(label=_("+ Manifestación"), halign=Gtk.Align.START, css_classes=["flat"])
            add.connect("clicked", lambda _b: self._open_manifestation((key, at, -1)))
            box.append(add)
        return box if box.get_first_child() is not None else None

    def _type_input(self, value: str) -> Gtk.Widget:
        """El tipo de daño: lo que escribas, o uno de los del juego elegido en la lista."""
        line = Gtk.Box(spacing=4)
        entry = self.element_fields["damage_type"] = Gtk.Entry(
            text=damage_name(value), placeholder_text=_("Tipo (opcional)"), hexpand=True, width_chars=12)
        menu = Gtk.MenuButton(icon_name="pan-down-symbolic", tooltip_text=_("Los tipos de daño del juego"))
        choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        popover = Gtk.Popover(child=choices)
        self.type_choices: list = []
        for name, key in zip(damage_types(), boosts.DAMAGE_ENGLISH, strict=True):
            choice = Gtk.Button(label=name, css_classes=["flat"], tooltip_text=damage_tip(key))
            choice.connect("clicked", lambda _b, wanted=name: (entry.set_text(wanted), popover.popdown()))
            self.type_choices.append(choice)
            choices.append(choice)
        menu.set_popover(popover)
        line.append(entry)
        line.append(menu)
        return line

    def _guards_editor(self, guards: list) -> tuple[Gtk.Widget, object]:
        """Las protecciones y resistencias: cada una, su nivel y contra qué (varios a la vez). Cada una es un hijo
        con tipo=="defense"."""
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.guard_rows: list = []

        def add(kind: str, guard=None):
            guard = guard or boosts.Element("", tipos=["defense"], guard_kind=kind)
            line = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            top = Gtk.Box(spacing=4)
            top.append(Gtk.Label(label=guard_names().get(kind, _("Sin concretar")), xalign=0, hexpand=True))
            drop = Gtk.Button(icon_name=pick_icon("user-trash-symbolic", "edit-delete-symbolic"), css_classes=["flat"],
                              tooltip_text=_("Quitar este dato"))
            top.append(drop)
            worth, level = _level_input(guard.level, _("Cifra"))
            choices = Gtk.Grid(column_spacing=12, row_spacing=2)
            hints = guard_type_hints()
            checks = {key: Gtk.CheckButton(label=name, active=key in guard.guard_types, tooltip_text=hints[key])
                      for key, name in guard_types().items()}
            for at, check in enumerate(checks.values()):
                choices.attach(check, at % 2, at // 2, 1, 1)
            other = Gtk.Entry(text=guard.guard_other, placeholder_text=_("Otro tipo (opcional)"), width_chars=12)
            said = Gtk.Label(xalign=0, wrap=True, max_width_chars=40)
            menu = Gtk.MenuButton(child=said, popover=Gtk.Popover(child=choices), tooltip_text=_("Contra qué"))

            def say(*_args):
                said.set_text(_guard_against([key for key, check in checks.items() if check.get_active()], "")
                              or _("Contra qué (opcional)"))
            for check in checks.values():
                check.connect("toggled", say)
            say()
            for part in (top, level, menu, other):
                line.append(part)
            row = (kind, worth, checks, other)
            self.guard_rows.append(row)
            drop.connect("clicked", lambda _b: (self.guard_rows.remove(row), rows.remove(line)))
            rows.append(line)
        for guard in guards:
            add(guard.guard_kind, guard)
        return rows, add

    def _read_guards(self) -> list:
        return [boosts.Element("", tipos=["defense"], guard_kind=kind, level=_level_value(worth),
                               guard_types=[key for key, check in checks.items() if check.get_active()],
                               guard_other=other.get_text().strip())
                for kind, worth, checks, other in self.guard_rows if _level_value(worth)]

    def _stats_editor(self, stats: list, english: dict | None = None) -> Gtk.Widget:
        """Los datos propios de un objeto o un poder, cada uno con su nivel: las filas que quieras. Vía libre para lo
        que no tenga su propio campo (issue #37: «todo se puede rellenar a mano»)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.stat_rows: list = []
        self.stat_english: dict = {}   # casilla del dato -> la de su nombre en inglés
        # los rótulos que la aplicación ya sabe decir en inglés no necesitan casilla
        known = {"", _("Cuerpo"), _("Control"), _("Velocidad"), _("Protección"), _("Daño"), _("Nivel"),
                 _("Resistencia del material"), *ability_names().values()}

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
            said = self.stat_english[name] = Gtk.Entry(
                text=(english or {}).get(label, ""), placeholder_text=_("El dato en inglés (opcional)"), width_chars=12,
                visible=label not in known)
            name.connect("changed", lambda entry, other=said: other.set_visible(entry.get_text().strip() not in known))
            line.append(said)
            self.stat_rows.append(row)
            rows.append(line)
        for label, value in stats:
            add(label, value)
        self.add_stat_row = add
        more = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=4, row_spacing=4,
                           max_children_per_line=3, homogeneous=True)
        self.add_stats: dict = {}
        for which, title, labels in (("one", _("+ Dato"), ("",)),
                                     ("abilities", _("+ Características"), tuple(ability_names().values())),
                                     # el desglose de un vehículo no es más que datos propios con su rótulo ya puesto
                                     ("vehicle", _("+ Vehículo"), (_("Cuerpo"), _("Control"), _("Velocidad")))):
            button = self.add_stats[which] = Gtk.Button(label=title)
            button.connect("clicked", lambda _b, found=labels: [add(label) for label in found])
            more.append(button)
        self.add_stats["vehicle"].set_visible(False)   # solo con tipo «Equipamiento» (lo decide el editor)
        box.append(rows)
        box.append(Gtk.Separator(margin_top=4))
        box.append(Gtk.Label(label=_("Añadir"), xalign=0, css_classes=["dim-label"]))
        box.append(more)
        return box

    @reading_in_english(False)   # lo que se rellena, en el idioma de la aplicación: así se guardan los rótulos
    def _element_editor(self, mine: list, number: int, key: str = "", title: str = "",
                        section: str = "", commit=None, object_key: str | None = None) -> Gtk.Widget:
        """Con `key`, lo que se añade a un poder o talento del libro: su nombre ya se sabe. Sin él, uno tuyo (también
        una manifestación, con `key=""`). Con `commit`, cómo guardar en vez de `self._keep_elements` (una
        manifestación, dentro de su elemento); `object_key`, de qué objeto puede ser un poder que da (por defecto,
        `key`)."""
        object_key = key if object_key is None else object_key
        element = mine[number] if number >= 0 else boosts.Element(
            title, {"Talents": "talent", "Contacts": "contact"}.get(section, "power"), block=key)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        fields = self.element_fields = {}
        self.element_key, self.element_heading = key, title
        is_contacts = (section or element.section) == "Contacts"   # sin datos ni mejora: solo nombre, forma, imagen
        notebook = self.editor_notebook = Gtk.Notebook(vexpand=True)
        pages = self._editor_pages = {}

        def add_page(name: str, label: str, filled=False, attach: bool = True) -> Gtk.Box:
            """Una pestaña del formulario: su contenido se construye siempre (lo necesita `save()`), pero con
            `attach=False` (un contacto, sin datos ni mejora) no se añade al cuaderno: no tiene sentido verla."""
            inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=10, margin_bottom=10,
                             margin_start=10, margin_end=10)
            if attach:
                pages[name] = notebook.get_n_pages()
                notebook.append_page(inside, Gtk.Label(label=f"{label} ✓" if filled else label))
            return inside
        general = add_page("general", _("General"))
        # nombre, forma y aspectos a la izquierda; la imagen en su propia columna a la derecha, no apilada debajo
        # de todo lo demás (issue #45)
        general.set_orientation(Gtk.Orientation.HORIZONTAL)
        general.set_spacing(16)
        general_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        general_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        general.append(general_left)
        general.append(general_right)
        general = general_left

        def entry(name: str, value, hint: str, where: Gtk.Box = general):
            fields[name] = Gtk.Entry(text="" if value is None else str(value), placeholder_text=hint, hexpand=True,
                                     width_chars=12)
            where.append(fields[name])
        if not key:
            entry("name", element.name, _("Nombre"))
            # con una altura mínima: vacía, sin ella se queda casi sin verse (issue #45)
            words = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=4, bottom_margin=4,
                                 left_margin=8, right_margin=8, height_request=80, vexpand=False,
                                 css_classes=["meta-cell", "meta-edit"])
            words.get_buffer().set_text(element.text)
            fields["text"] = words.get_buffer()
            general.append(Gtk.Label(label=_("Descripción (opcional)"), xalign=0, css_classes=["dim-label"]))
            general.append(Gtk.Frame(child=words))
        self.element_forms: list = []
        # también en el nivel principal del poder, no solo en sus manifestaciones: un poder puede ser exclusivo de
        # algunas formas (p. ej. «Detección de ilusiones», que no tiene el Dr. Donald Blake). Restringir las formas
        # aquí oculta el elemento entero en las demás, con sus manifestaciones (boosts.of_form()); es lo que se
        # quiere cuando el poder entero falta en una forma, no una manifestación suelta (issue #45)
        if self.form_choices:
            line = Gtk.Box(spacing=8)
            line.append(Gtk.Label(label=_("Forma"), xalign=0, css_classes=["heading"]))
            chooser, self.element_forms = self._form_chooser(element.forms)
            line.append(chooser)
            general.append(line)
        is_power = (section or element.section) == "Powers"
        self.tipo_buttons: dict = {}
        if is_power:
            # interruptores independientes, no excluyentes: un poder puede tener varios aspectos a la vez
            # (Mjolnir: Ataque y Alteración), activar uno no apaga los demás (issue #45). Sin ninguno marcado de
            # serie: mejor que al usuario se le olvide marcar uno que no al revés, que se le quede en Alteración
            # sin serlo
            current_tipos = set(element.tipos) or set(boosts.infer_tipos(element))
            tipo_line = Gtk.Box(spacing=8)
            tipo_line.append(Gtk.Label(label=_("Aspectos"), xalign=0, css_classes=["heading"]))
            linked = Gtk.Box(css_classes=["linked"])
            for kind in boosts.TIPOS:
                button = Gtk.ToggleButton(label=tipo_names()[kind], active=kind in current_tipos)
                self.tipo_buttons[kind] = button
                linked.append(button)
            tipo_line.append(linked)
            # «gear» no es uno de los aspectos (ver boosts.TIPOS): es la marca aparte de un poder tuyo marcado
            # como equipamiento, pero el formulario tiene que poder ponerla y quitarla igual que las demás (issue #45)
            self.gear_check = Gtk.CheckButton(label=tipo_names()["gear"], active=element.gear)
            tipo_line.append(self.gear_check)
            general.append(tipo_line)
        else:
            self.gear_check = None
        own_guards = [child for child in element.children if child.is_guard]
        general_right.append(Gtk.Label(label=_("Imagen"), xalign=0, css_classes=["heading"]))
        general_right.append(self._image_editor(element.image))
        data = add_page("data", _("Datos"), not is_contacts and bool(
            element.stats or own_guards or element.level or element.material or element.by_form
            or element.damage_type or _details(element)), attach=not is_contacts)
        # el nivel y el material tienen su casilla; si los tenías como datos sueltos, pasan a ella
        loose = {_("Nivel"): "level", _("Resistencia del material"): "material"}
        values = {"level": element.level, "material": element.material}
        stats = []
        for label, value in element.stats:
            if (name := loose.get(label)) and not values[name]:
                values[name] = value
            else:
                stats.append((label, value))
        # cada dato en su línea, con el rótulo delante y las casillas alineadas
        form = Gtk.Grid(column_spacing=10, row_spacing=6)
        ranks = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        tagged_rows: list[tuple[Gtk.Widget, tuple]] = []

        def row(caption: str, widget: Gtk.Widget, tipos: tuple = ()):
            """Una línea de «Datos»: si el formulario es de un poder, solo se enseña con alguno de `tipos` activo
            («» si es de todos). Activar un aspecto no oculta las líneas de los demás: varios pueden verse a la
            vez (issue #45)."""
            at = len(captions)
            label = Gtk.Label(label=caption, xalign=0, wrap=True, max_width_chars=11, css_classes=["dim-label"])
            captions.append(label)
            widget.set_hexpand(True)
            form.attach(label, 0, at, 1, 1)
            form.attach(widget, 1, at, 1, 1)
            tagged_rows.append((label, tipos))
            tagged_rows.append((widget, tipos))
        captions: list = []
        # en un poder de un personaje con formas, lo que suele variar entre formas es el nivel, el material, el
        # daño, el alcance o la munición; «Igual en todas las formas» alterna entre la casilla única y una
        # columna por forma, igual para el poder y para cada manifestación (issue #45)
        relevant_forms = ([at for at in element.forms if at < len(self.form_choices)] or
                          list(range(len(self.form_choices)))) if is_power and self.form_choices else []
        self.same_in_all_forms = None
        self.by_form_fields: dict[str, dict[int, Gtk.Widget]] = {}
        self.single_widgets: dict[str, Gtk.Widget] = {}
        self.by_form_boxes: dict[str, Gtk.Widget] = {}
        if relevant_forms:
            self.same_in_all_forms = Gtk.CheckButton(label=_("Igual en todas las Formas del personaje"),
                                                      active=not element.by_form)
            data.append(self.same_in_all_forms)

        def by_form_box(name: str, make_widget) -> Gtk.Widget:
            box = Gtk.Box(spacing=10)
            per_form: dict[int, Gtk.Widget] = {}
            for at in relevant_forms:
                column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                column.append(Gtk.Label(label=self.form_choices[at], xalign=0, css_classes=["dim-label"]))
                entry, display = make_widget(boosts.value_for_form(element, name, at))
                column.append(display)
                per_form[at] = entry
                box.append(column)
            self.by_form_fields[name] = per_form
            return box

        def cell_for(name: str, single_widget: Gtk.Widget, make_widget) -> Gtk.Widget:
            if not relevant_forms:
                return single_widget
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            cell.append(single_widget)
            columns = by_form_box(name, make_widget)
            cell.append(columns)
            self.single_widgets[name] = single_widget
            self.by_form_boxes[name] = columns
            return cell
        for name, caption, value in (("level", _("Nivel"), values["level"]),
                                     ("material", _("Resistencia del material"), values["material"]),
                                     ("damage", _("Daño"), element.damage)):
            fields[name], line = _level_input(value, _("Cifra"))
            ranks.add_widget(fields[name].level)

            def make_level(text):
                entry, entry_line = _level_input(text, _("Cifra"))
                ranks.add_widget(entry.level)
                return entry, entry_line
            row(caption, cell_for(name, line, make_level),
                () if name == "level" else ("attack",) if name == "damage" else ("defense",))
        damage = fields["damage"]
        row(_("Tipo de daño"), self._type_input(element.damage_type), ("attack",))
        for name, kinds, caption, value in (("reach", units.REACH, _("Alcance"), element.reach),
                                            ("ammo", units.AMMO, _("Munición"), element.ammo)):
            fields[name] = unitinput.UnitInput(kinds, value, _("Cantidad"), _rank_label)

            def make_unit(text, _kinds=kinds):
                widget = unitinput.UnitInput(_kinds, text, _("Cantidad"), _rank_label)
                return widget, widget
            row(caption, cell_for(name, fields[name], make_unit), ("attack",))
        data.append(form)
        guards, self.add_guard = self._guards_editor(own_guards)
        guard_section = add_page("guards", _("Guardas"), bool(own_guards), attach=commit is None and not is_contacts)
        guard_section.append(guards)
        add_guards = Gtk.Box(spacing=8)
        for kind, label in (("protection", _("+ Protección")), ("resistance", _("+ Resistencia"))):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _b, wanted=kind: self.add_guard(wanted))
            add_guards.append(button)
        guard_section.append(add_guards)
        self.manifestation_guard = None
        self.guard_kind_buttons: dict = {}
        self.guard_type_checks: dict = {}
        if commit is not None:
            # una manifestación de Defensa es ella misma una guarda (su «Nivel» ya está arriba, siempre visible);
            # no se le añaden guardas-hijas (eso es cosa del bloque principal, no de una manifestación)
            manifestation_guard = self.manifestation_guard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            kind_line = Gtk.Box(css_classes=["linked"])
            for kind, button_label in guard_names().items():
                button = Gtk.ToggleButton(label=button_label, active=kind == (element.guard_kind or "protection"),
                                          group=next(iter(self.guard_kind_buttons.values()), None))
                self.guard_kind_buttons[kind] = button
                kind_line.append(button)
            manifestation_guard.append(kind_line)
            choices = Gtk.Grid(column_spacing=12, row_spacing=2)
            hints = guard_type_hints()
            self.guard_type_checks = {
                key: Gtk.CheckButton(label=name, active=key in element.guard_types, tooltip_text=hints[key])
                for key, name in guard_types().items()}
            for at, check in enumerate(self.guard_type_checks.values()):
                choices.attach(check, at % 2, at // 2, 1, 1)
            manifestation_guard.append(choices)
            entry("guard_other", element.guard_other, _("Otro tipo (opcional)"), manifestation_guard)
            # aparte de lo numérico de combate de arriba: es su propia guarda, no un dato suelto (issue #45)
            data.append(Gtk.Separator())
            data.append(Gtk.Label(label=_("Guarda propia"), xalign=0, css_classes=["heading"]))
            data.append(manifestation_guard)
        # aparte: los que no tienen su propia casilla, con su etiqueta en inglés si la llevan (issue #45)
        data.append(Gtk.Separator())
        data.append(Gtk.Label(label=_("Otros datos"), xalign=0, css_classes=["heading"]))
        data.append(self._stats_editor(stats, element.labels_en))
        self.add_stats["vehicle"].set_visible(is_power)   # ya no depende de ningún aspecto (issue #45)
        boost = add_page("boost", _("Efecto"), not is_contacts and bool(
            element.boosts or element.situation or element.health is not None or element.karma is not None),
            attach=not is_contacts)
        entry("situation", element.situation, _("Cuándo se aplica (opcional)"), boost)
        traduccion = add_page("translation", _("Traducción"),
                              bool(element.situation_en or element.name_en or element.text_en),
                              attach=not is_contacts or not key)
        if not key:
            entry("name_en", element.name_en, _("Nombre, en inglés (opcional)"), traduccion)
            text_en = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=4, bottom_margin=4,
                                   left_margin=8, right_margin=8, height_request=80, vexpand=False,
                                   css_classes=["meta-cell", "meta-edit"])
            text_en.get_buffer().set_text(element.text_en)
            fields["text_en"] = text_en.get_buffer()
            traduccion.append(Gtk.Label(label=_("Descripción, en inglés (opcional)"), xalign=0,
                                        css_classes=["dim-label"]))
            traduccion.append(Gtk.Frame(child=text_en))
        entry("situation_en", element.situation_en, _("Cuándo se aplica, en inglés (opcional)"), traduccion)
        # a quién afecta: a ti (los campos de siempre) o a otro (solo un texto libre, sin aplicarse a tus propias
        # características: no hay otro personaje que trackear en la ficha)
        on_self = Gtk.ToggleButton(label=_("Personaje"), active=not element.affects_other)
        on_other = Gtk.ToggleButton(label=_("Afecta a otro"), active=bool(element.affects_other), group=on_self)
        self.affects_buttons = {"self": on_self, "other": on_other}
        target_line = Gtk.Box(css_classes=["linked"])
        target_line.append(on_self)
        target_line.append(on_other)
        boost.append(target_line)
        self_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        other_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        # con una transición visible al cambiar de modo, no solo dos cajas que se esconden y enseñan de golpe
        mode_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=150,
                               vhomogeneous=False)
        mode_stack.add_named(self_box, "self")
        mode_stack.add_named(other_box, "other")
        mode_stack.set_visible_child_name("other" if element.affects_other else "self")
        on_self.connect("toggled", lambda b: b.get_active() and mode_stack.set_visible_child_name("self"))
        on_other.connect("toggled", lambda b: b.get_active() and mode_stack.set_visible_child_name("other"))
        boost.append(mode_stack)
        self_box.append(Gtk.Label(label=_("Niveles que sube o baja (CS)"), xalign=0, css_classes=["dim-label"]))
        grid = Gtk.Grid(column_spacing=8, row_spacing=4)
        for at, letter in enumerate(ABILITIES):
            spin = fields[letter] = Gtk.SpinButton.new_with_range(-9, 9, 1)
            spin.set_value(element.mods.get(letter, 0))
            grid.attach(Gtk.Label(label=ability_names()[letter], xalign=0), 0, at, 1, 1)
            grid.attach(spin, 1, at, 1, 1)
        self_box.append(grid)
        lasting = self.default_check = Gtk.CheckButton(
            label=_("Activada de serie"), active=element.default_on,
            tooltip_text=_("Para lo que el personaje siempre lleva encima: al abrir la ficha ya está aplicada"))
        self_box.append(lasting)
        entry("health", element.health, _("Salud, si no es la calculada"), self_box)
        entry("karma", element.karma, _("Karma, si no es el calculado"), self_box)
        entry("affects_other", element.affects_other, _("A quién y qué le pasa"), other_box)
        self.grant_check = None
        if object_key and "gear" in self._found_tipos([el for el in self.mine if el.block == object_key]):
            self.grant_check = Gtk.CheckButton(
                label=_("Es un poder que da el objeto"), active=rpgsummary.grants(element),
                tooltip_text=_("Sale también entre los poderes, con el nombre del objeto"))
            general.append(self.grant_check)
        if is_power:
            def active_tipos() -> set:
                return {kind for kind, button in self.tipo_buttons.items() if button.get_active()}

            def show_rows(*_args):
                """Qué filas de «Datos» se enseñan según los aspectos activos: activar uno no oculta las de los
                demás (issue #45). La pestaña «Guardas» (las guardas-hijas del bloque principal), y la propia de
                una manifestación, solo con Defensa activa."""
                active = active_tipos()
                for widget, tipos in tagged_rows:
                    widget.set_visible(not tipos or bool(active & set(tipos)))
                if self.manifestation_guard is not None:
                    self.manifestation_guard.set_visible("defense" in active)
                guard_section.set_visible("defense" in active)
                if self.same_in_all_forms is not None:
                    uniform = self.same_in_all_forms.get_active()
                    for widget in self.single_widgets.values():
                        widget.set_visible(uniform)
                    for widget in self.by_form_boxes.values():
                        widget.set_visible(not uniform)

            def attack_filled() -> bool:
                by_form_filled = any(
                    (_level_value(entry) if name == "damage" else entry.get_text().strip())
                    for name in ("damage", "reach", "ammo") for entry in self.by_form_fields.get(name, {}).values())
                return bool(_level_value(fields["damage"]) or fields["damage_type"].get_text().strip()
                           or fields["reach"].get_text().strip() or fields["ammo"].get_text().strip()
                           or by_form_filled)

            def defense_filled() -> bool:
                if self.guard_rows:
                    return True
                return self.manifestation_guard is not None and bool(
                    element.guard_types or element.guard_other or element.guard_kind)
            has_data = {"attack": attack_filled, "defense": defense_filled, "alteration": lambda: False}

            def clear_data(kind: str) -> None:
                """Lo que se quita al confirmar que se apaga un aspecto con datos (issue #45): nunca en silencio,
                y nunca por apagar otro distinto (Efecto no se toca nunca: no es uno de estos aspectos)."""
                if kind == "attack":
                    fields["damage"].set_text("")
                    fields["damage"].level.set_selected(0)
                    fields["damage_type"].set_text("")
                    fields["reach"].set_text("")
                    fields["ammo"].set_text("")
                    for name in ("damage", "reach", "ammo"):
                        for entry in self.by_form_fields.get(name, {}).values():
                            if name == "damage":
                                entry.set_text("")
                                entry.level.set_selected(0)
                            else:
                                entry.set_text("")
                elif kind == "defense":
                    while (child := guards.get_first_child()) is not None:
                        guards.remove(child)
                    self.guard_rows.clear()
                    if self.manifestation_guard is not None:
                        for check in self.guard_type_checks.values():
                            check.set_active(False)
                        fields["guard_other"].set_text("")

            def tipo_toggled(button: Gtk.ToggleButton, kind: str) -> None:
                """Al activar un aspecto se abre la parte que le corresponde. Al apagar uno con datos, se pide
                confirmación antes de quitarlos: nunca se descartan en silencio (issue #45)."""
                if button.get_active():
                    show_rows()
                    self._show_editor_part("boost" if kind == "alteration" else "data")
                    return
                if not has_data[kind]():
                    show_rows()
                    return
                dialog = Gtk.AlertDialog(
                    message=_("¿Apagar «{aspect}»?").format(aspect=tipo_names()[kind]),
                    detail=_("Tiene datos propios: si apagas este aspecto, se quitan."),
                    buttons=[_("Cancelar"), _("Apagar")], cancel_button=0, default_button=0)

                def answered(source, result):
                    try:
                        chosen = source.choose_finish(result)
                    except GLib.Error:
                        chosen = 0
                    if chosen == 1:
                        clear_data(kind)
                    else:
                        button.set_active(True)
                    show_rows()
                # self es el Box del formulario, no una ventana: el diálogo quiere su raíz (bug visto al
                # probar a mano: «dialog.choose» exige un Gtk.Window, issue #45)
                root = self.get_root()
                dialog.choose(root if isinstance(root, Gtk.Window) else None, None, answered)
            for kind, button in self.tipo_buttons.items():
                button.connect("toggled", tipo_toggled, kind)
            if self.same_in_all_forms is not None:
                self.same_in_all_forms.connect("toggled", show_rows)
            show_rows()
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
            other_children = [child for child in element.children if not child.is_guard]
            on_self = self.affects_buttons["self"].get_active()   # «Personaje»: los campos de siempre; si no, el texto
            chosen_tipos = active_tipos() if is_power else set(element.tipos)
            is_own_guard = "defense" in chosen_tipos and self.manifestation_guard is not None
            # con «Igual en todas las formas» apagado, la casilla única no vale (no hay un valor de por defecto
            # al que caer: una forma sin su propia entrada no tiene ese dato) y se guarda `by_form` en su lugar
            uniform = self.same_in_all_forms is None or self.same_in_all_forms.get_active()
            by_form: dict = {}
            if not uniform:
                for name, per_form in self.by_form_fields.items():
                    for at, entry in per_form.items():
                        value = _level_value(entry) if name in ("level", "material", "damage") \
                            else entry.get_text().strip()
                        if value:
                            by_form.setdefault(str(at), {})[name] = value
            made = boosts.Element(
                name=element.name if key else text("name"),
                kind={"Talents": "talent", "Contacts": "contact"}.get(section or element.section, "power"),
                tipos=sorted(chosen_tipos, key=boosts.TIPOS.index),
                # apagada la Defensa de una manifestación, su guarda propia no se guarda (se apagó a propósito,
                # con confirmación; ver `tipo_toggled`), no se queda con la de antes
                guard_kind=next((kind for kind, button in self.guard_kind_buttons.items() if button.get_active()),
                                "") if is_own_guard else "",
                guard_types=[key for key, check in self.guard_type_checks.items() if check.get_active()]
                           if is_own_guard else [],
                guard_other=text("guard_other") if is_own_guard else "",
                situation=text("situation"),
                mods={letter: fields[letter].get_value_as_int() for letter in ABILITIES
                     if fields[letter].get_value_as_int()} if on_self else {},
                health=number_in("health") if on_self else None,
                karma=number_in("karma") if on_self else None, damage=_level_value(damage) if uniform else "",
                reach=text("reach") if uniform else "", ammo=text("ammo") if uniform else "", block=key,
                text="" if key else fields["text"].get_text(*fields["text"].get_bounds(), False).strip(),
                name_en="" if key else text("name_en"),
                text_en="" if key else fields["text_en"].get_text(*fields["text_en"].get_bounds(), False).strip(),
                stats=[(label.get_text().strip(), _level_value(value)) for label, value, _line in self.stat_rows
                 if label.get_text().strip() and _level_value(value)], image=self.element_image,
                damage_type=boosts.damage_key(text("damage_type"), damage_types()),
                gear=self.gear_check.get_active() if self.gear_check is not None else element.gear,
                vehicle=element.vehicle,
                level=_level_value(fields["level"]) if uniform else "",
                material=_level_value(fields["material"]) if uniform else "", by_form=by_form,
                forms=boosts.marked([at for at, check in enumerate(self.element_forms) if check.get_active()],
                                    len(self.element_forms)) if self.element_forms else element.forms,
                situation_en=text("situation_en"), default_on=lasting.get_active() if on_self else False,
                affects_other=text("affects_other") if not on_self else "", grant=element.grant,
                labels_en={label.get_text().strip(): said for label, _value_, _line in self.stat_rows
                           if label.get_text().strip() and self.stat_english[label].get_visible()
                           and (said := self.stat_english[label].get_text().strip())},
                id=element.id or boosts.new_id(), children=[*other_children, *self._read_guards()])
            if key and not (made.boosts or made.stats or any(c.is_guard for c in made.children)
                            or made.level or made.material or made.by_form or made.gear
                            or made.image or other_children or _details(made)):   # nada que añadir a ese bloque
                if made.section != "Contacts":
                    self._show_editor_part("data")
                damage.grab_focus()
                return
            if self.grant_check is not None:
                made.grant = "yes" if self.grant_check.get_active() else "no"
            changed = [*mine, made] if number < 0 else [*mine[:number], made, *mine[number + 1:]]
            if commit is not None:
                commit(changed)
            elif self._keep_elements(changed):
                self._open_element(None)
        keep.connect("clicked", save)
        cancel = Gtk.Button(label=_("Cancelar"))
        cancel.connect("clicked", lambda _b: (self._open_manifestation(None) if commit is not None
                                              else self._open_element(None)))
        buttons.append(keep)
        buttons.append(cancel)
        # las manifestaciones de un poder ya guardado (no al crearlo: todavía no existe), con su propia pestaña, y
        # no fuera de esta ventana: evita que el bloque las repita (`_block_extra`/`_own_rows` ya se callan cuando
        # el elemento que se edita es el que las enseñaba)
        if commit is None and number >= 0 and is_power and not is_contacts:
            has_manifestations = any(not child.is_guard for child in element.children)
            manifestations_tab = add_page("manifestations", _("Manifestaciones"), has_manifestations)
            if (extra := self._manifestations(key, number, element)) is not None:
                manifestations_tab.append(extra)
        box.append(notebook)
        box.append(buttons)
        return box

    @reading_in_english(False)   # controles: en el idioma de la aplicación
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
        # toda la edición pasa por el taller: aquí solo el icono que lo abre, del mismo tamaño que sus vecinos
        self.edit_button = Gtk.Button(icon_name=pick_icon(*WORKSHOP_ICONS),
                                      css_classes=["circular", "handbook-edit", "suggested-action"],
                                      valign=Gtk.Align.CENTER, tooltip_text=_("Editar") + ": " + _(
                                          "corrige a mano esta ficha en el taller"))
        if self.elements is not None:
            self.edit_button.connect("clicked",
                                     lambda _b: self.window._open_workshop(self.elements.path, self.elements.pages))
        bar.append(self.edit_button)
        waiting = None
        if translatable and (again or not complete) and not self.original:
            translator, waiting = self._translate_button(original, again)
            bar.append(translator)
        self.controls.append(bar)
        self.actions_bar = bar
        if waiting is not None:
            self.controls.append(waiting)

    def _in_form(self, element):
        """El elemento como se ve en la Forma actual: sus hijos de otra Forma (una manifestación o una guarda
        marcadas a una) no cuentan aquí, aunque el elemento en sí se enseñe (sus hijos de todas, o de la que se
        mira, se quedan). Con una forma elegida, el nivel, el material, el daño, el alcance y la munición son los
        de esa forma si tiene `by_form` propio (issue #45): sin forma elegida («Todas»), se dejan como están."""
        kept = [self._in_form(child) for child in element.children if boosts.of_form(child.forms, self.shown_form)]
        changed = {"children": kept}
        if self.shown_form is not None and element.by_form:
            for name in ("level", "material", "damage", "reach", "ammo"):
                changed[name] = boosts.value_for_form(element, name, self.shown_form)
        return replace(element, **changed)

    # ---- El resumen de los poderes ------------------------------------------------------
    def _summary_data(self, source=None, fields=()) -> tuple[dict, dict]:
        """Lo que lista el resumen de la forma que se ve: (tabla -> filas, bloque -> su título en el libro)."""
        mine = [(at, self._in_form(boosts.in_view(element, self.original)))
               for at, element in enumerate(self.mine) if self._here(element)]
        powers, gear, named = [], [], {}
        keys = self.blocks.get("Powers", []) if source is not None else []
        removed = self._removed(source) if source is not None else set()
        for at, key in enumerate(keys):
            title = source.fields[at][0]
            if title in ("", source.title) or at in removed or not self._block_here(key):
                continue
            named[key] = fields[at][0]
            elements = [element for _at, element in mine if element.block == key]
            (gear if "gear" in self._found_tipos(elements) else powers).append((key, fields[at][0], elements))
        for at, element in mine:
            if element.block not in keys and element.section == "Powers":
                (gear if "gear" in self._found_tipos([element]) else powers).append((f"own:{at}", element.name, [element]))
        guarding = [*powers, *gear]
        listed = {id(element) for _key, _name, elements in guarding for element in elements}
        for _at, element in mine:   # lo que protege desde un talento o un párrafo sin título también cuenta
            if any(child.is_guard for child in element.children) and id(element) not in listed:
                guarding.append((element.block, element.name or named.get(element.block, ""), [element]))
        loose = {"levels": tuple(dict.fromkeys((_("Nivel"), "Nivel", "Rank", "Level"))),
                 "materials": tuple(dict.fromkeys((_("Resistencia del material"), "Resistencia del material", "Material strength"))),
                 "damages": tuple(dict.fromkeys((_("Daño"), "Daño", "Damage")))}
        wheels = tuple(tuple(dict.fromkeys(names)) for names in (
            (_("Cuerpo"), "Cuerpo", "Body"), (_("Control"), "Control"), (_("Velocidad"), "Velocidad", "Speed"),
            (_("Protección"), "Protección", "Protection")))
        # lo que da un objeto: sus manifestaciones que son un poder van también con los poderes, y bajo el objeto se
        # dice qué otorga
        given, notes = [], {}
        for at, (key, name, elements) in enumerate(gear):
            if key.startswith("own:"):
                continue
            granted = {(id(element), id(manifestation)) for element in elements
                      for manifestation in element.children
                      if not manifestation.is_guard and rpgsummary.grants(manifestation)}
            said = [manifestation.name for element in elements for manifestation in element.children
                   if (id(element), id(manifestation)) in granted]
            said += [f"{label} {value}" for element in elements if element.boosts for label, value in _changes(element)]
            if said:
                notes[key] = _("otorga: {what}").format(what=" · ".join(said))
            for element in elements:
                for manifestation in element.children:
                    if (id(element), id(manifestation)) in granted:
                        for row in rpgsummary.rows([(key, manifestation.name, [manifestation])], **loose):
                            row.note = _("por: {name}").format(name=name)
                            given.append(row)
            if granted:
                gear[at] = (key, name, [replace(element, children=[
                    manifestation for manifestation in element.children
                    if (id(element), id(manifestation)) not in granted]) for element in elements])
        flown, powers = rpgsummary.vehicles(powers, wheels, **loose)
        driven, gear = rpgsummary.vehicles(gear, wheels, **loose)
        carried = rpgsummary.rows(gear, **loose)
        for row in carried:
            row.note = notes.pop(row.key, "")
        found = {"powers": [*rpgsummary.rows(powers, **loose), *given], "defense": rpgsummary.defenses(guarding),
                 "gear": carried, "vehicles": [*flown, *driven]}
        return {name: rows for name, rows in found.items() if rows}, named

    def _summary(self, source=None, fields=()) -> Gtk.Widget | None:
        """Arriba de «Poderes»: los poderes, las defensas, el equipamiento y los vehículos, de la forma que se ve; al
        comparar con otra, bajo cada cifra distinta, la de esa."""
        data, named = self._summary_data(source, fields)
        other = None
        if self.versus is not None and self.shown_form is not None:
            self.shown_form = self.versus
            try:
                other, theirs = self._summary_data(source, fields)
            finally:
                self.shown_form = self.form
            named = {**theirs, **named}
        self.summary.update(data)
        self.summary_versus: list = []   # (tabla, fila, columna, lo de la otra forma)
        columns = (("level", _("Nivel")), ("material", _("Material")), ("damage", _("Daño")),
                   ("reach", _("Alcance")), ("ammo", _("Munición")))
        parts = (("body", _("Cuerpo")), ("control", _("Control")), ("speed", _("Velocidad")),
                 ("protection", _("Protección")))
        types, names = guard_types(self.original), guard_names()

        def cells(row):
            found = {name: getattr(row, name) for name, _title in columns}
            if row.damage_type:
                found["damage"] = (row.damage, damage_name(row.damage_type))
                said = _book_stat(ranked) if (ranked := boosts.ranked(row.damage)) else ""
                found["damage_tip"] = "\n".join(part for part in (said, damage_tip(row.damage_type)) if part)
            if row.from_guards:   # al pasar el ratón, cada valor y de qué es
                found["level_tip"] = " · ".join(
                    f"{names[kind]}: {_book_stat(ranked) if (ranked := boosts.ranked(value)) else value}"
                    for kind, value in row.from_guards)
            if row.note:
                found["note"] = row.note
            if row.children:   # sus manifestaciones, ya con la misma forma que una fila
                found["children"] = [named_row(child) for child in row.children]
            if row.varies_by_form:   # chip discreto: no es igual en todas las formas (issue #45)
                found["varies"] = True
            return found

        def named_row(row):
            return [(row.key, row.name)], cells(row)

        def defense_row(row):
            return ([("", types.get(row.kind) or _guard_other_label(row.other, self.original) or _("Sin concretar"))],
                    {"protection": row.protection, "resistance": row.resistance, "origin": row.origins})
        tables = (
            ("powers", _("Poderes"), tuple(c for c in columns if c[0] != "material"), named_row,
             lambda row: (row.key, row.name), {"always": ("level", "damage", "reach")}),
            ("defense", _("Defensa"), (("protection", names["protection"]), ("resistance", names["resistance"]),
                                       ("origin", _("Origen"))), defense_row,
             lambda row: (row.kind, row.other.lower()), {"first": _("Contra")}),
            ("gear", _("Equipamiento"), columns, named_row, lambda row: (row.key, row.name), {}),
            ("vehicles", _("Vehículos"), parts,
             lambda row: ([(row.key, row.name)], {part: getattr(row, part) for part, _caption in parts}),
             lambda row: (row.key, row.name), {}),
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        shown_names = self.form_choices
        for table, title, wanted, made, identity, options in tables:
            here = data.get(table, [])
            if other is None:
                if here:
                    box.append(self._summary_table(title, wanted, [made(row) for row in here], named=named, **options))
                continue
            rows = []
            for row, twin in rpgsummary.paired(here, other.get(table, []), identity):
                first, values = made(row or twin)
                theirs = made(twin)[1] if twin is not None else {}
                if row is None:
                    values = {name: value if name == "origin" else "" for name, value in values.items()}
                note = (_("solo en «{form}»").format(form=shown_names[self.versus]) if row is None else
                        _("solo en «{form}»").format(form=shown_names[self.form]) if twin is None else "")
                differ = {}
                for name, _caption in wanted:
                    if name == "origin":
                        continue
                    mine, its = values.get(name, ""), theirs.get(name, "")
                    if row is None and its:
                        differ[name] = its
                    elif row is not None and twin is not None and mine != its:
                        differ[name] = its or "—"
                self.summary_versus += [(table, first[0][1], name, value) for name, value in differ.items()]
                rows.append((first, {**values, "versus": differ,
                                     "note": "\n".join(filter(None, (values.get("note", ""), note)))}))
            if rows:
                box.append(self._summary_table(title, wanted, rows, named=named, **options))
        if box.get_first_child() is None:
            return None
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, css_classes=["power-summary"])
        head = Gtk.Box(spacing=4)
        head.append(Gtk.Label(label=_("Resumen de poderes"), xalign=0, hexpand=True, css_classes=["meta-title"]))
        frame.append(head)
        if other is not None:
            frame.append(_text(_("Debajo, lo que cambia en «{other}», con los niveles (CS) que gana o pierde.").format(other=shown_names[self.versus]),
                               "rank-caption"))
        box.set_margin_top(0)
        frame.append(box)
        return frame

    def _summary_table(self, title: str, columns: tuple, rows: list, first: str = "", always: tuple = (),
                       named: dict | None = None) -> Gtk.Widget:
        """Cada fila: ([(clave, nombre)], {columna: valor}). Las columnas sin nada no salen, salvo las de `always`. Al
        comparar, en "versus" va lo distinto de la otra forma y en "note", si la fila es de una sola."""
        used = [(name, caption) for name, caption in columns
                if name in always or any(values.get(name) or name in values.get("versus", ()) for _first, values in rows)]
        grid = Gtk.Grid(css_classes=["meta-table"])

        def cell(widget, column: int, line: int, span: int = 1):
            if not line:
                widget.add_css_class("meta-first")
            grid.attach(widget, column, line, span, 1)

        def caption(text: str, *styles: str):
            made = meta_cell(text, *styles)
            made.set_width_chars(4)
            made.set_max_width_chars(14)
            return made
        cell(caption(title, "meta-heading", "meta-head"), 0, 0, len(used) + 1)
        line = 1
        if used:
            cell(caption(first, "meta-key"), 0, line)
            for column, (_name, text) in enumerate(used, 1):
                cell(caption(text, "meta-key"), column, line)
            line += 1

        named = named or {}

        def names_box(found: list) -> Gtk.Widget:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            for key, name in found:
                # sin `width_chars` mínimo: si no, un nombre corto deja hueco antes del chip de al lado (plegado)
                text = Gtk.Label(label=name, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                 max_width_chars=18)
                if key not in self.block_boxes_wanted():
                    box.append(text)
                    continue
                button = Gtk.Button(child=text, css_classes=["flat", "summary-link"], tooltip_text=_(
                    "Ir a «{name}»").format(name=named.get(key) or name))   # con nombre propio, aquí se ve el del libro
                button.connect("clicked", lambda _b, wanted=key: self._go_to(wanted))
                self.summary_links[key] = button
                box.append(button)
            return box

        def links(found: list, note: str = "", toggle: Gtk.Widget | None = None, indent: bool = False,
                  varies: bool = False) -> Gtk.Widget:
            # sin triángulo: todos los nombres empiezan igual de a la izquierda, con o sin manifestaciones; el
            # propio chip con su número (a la derecha del nombre) es el que pliega y despliega
            inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["meta-cell", "meta-value"], hexpand=True,
                             margin_start=12 if indent else 0)
            if toggle is not None or varies:
                top = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
                top.append(names_box(found))
                if varies:   # chip discreto: no es igual en todas las formas (issue #45)
                    mark = Gtk.Image.new_from_icon_name(pick_icon("object-flip-horizontal-symbolic",
                                                                  "view-refresh-symbolic"))
                    mark.set_pixel_size(12)
                    mark.set_tooltip_text(_("Cambia según la forma"))
                    top.append(mark)
                if toggle is not None:
                    top.append(toggle)
                inside.append(top)
            else:
                inside.append(names_box(found))
            if note:
                inside.append(Gtk.Label(label=note, xalign=0, wrap=True, max_width_chars=18,
                                        css_classes=["rank-caption"]))
            return inside

        def figure(name: str, value, against=None) -> Gtk.Widget:
            """`against`: si es lo de la otra forma, la cifra de la que se ve."""
            value, kind = value if isinstance(value, tuple) else (value, "")
            found = boosts.ranked(value) if name not in ("reach", "ammo") else None
            if name == "reach" and (said := units.parse(value, units.REACH)) and said.kind == "rank":
                found = boosts.ranked(said.amount)   # un alcance dado como nivel: de su color
            shown = (level_text(found) if found else
                     _measure(name, value) if name in ("reach", "ammo") else value)   # corto: el nombre, al pasar
            text = "\n".join(part for part in (shown, kind) if part)
            if against is None:
                made = _value(text, rank_step(found) if found else None)
            else:
                mine = against[0] if isinstance(against, tuple) else against
                before = boosts.ranked(mine) if name not in ("reach", "ammo") else None
                gain = _gain(before, found) if before and found else ""
                made = _versus(gain, text, rank_step(found) if found else None)
            if found:
                made.set_tooltip_text(_book_stat(found))
            made.set_width_chars(5)
            made.set_max_width_chars(13)
            if against is not None and found:   # «+1 CS UN 100», en una línea: partido no se lee
                made.set_wrap(False)
            return made
        def row_cells(names, values, toggle=None, indent=False):
            nonlocal line
            found_cells = [links(names, values.get("note", ""), toggle, indent, varies=bool(values.get("varies")))]
            cell(found_cells[0], 0, line)
            for column, (name, _text) in enumerate(used, 1):
                value = values.get(name, "")
                if name == "origin":
                    made = links(value)
                else:
                    differs = values.get("versus", {}).get(name)
                    if values.get("note") and differs is not None and not value:
                        value = "—"
                    made = figure(name, value)
                    if tip := values.get(f"{name}_tip"):
                        made.set_tooltip_text(tip)
                    if differs is not None:
                        made = _compared(made, figure(name, differs, values.get(name, "")))
                cell(made, column, line)
                found_cells.append(made)
            line += 1
            return found_cells
        for names, values in rows:
            children = values.get("children") or []
            toggle = None
            if children:
                toggle = Gtk.ToggleButton(label=f"+{len(children)}", css_classes=["flat", "count-badge"],
                                          valign=Gtk.Align.CENTER,
                                          tooltip_text=_("Plegar o desplegar las manifestaciones"))
            row_cells(names, values, toggle)
            for child_names, child_values in children:
                for widget in row_cells(child_names, child_values, indent=True):
                    widget.set_visible(False)
                    toggle.bind_property("active", widget, "visible")
        return grid

    def block_boxes_wanted(self) -> set[str]:
        """A qué se puede ir desde el resumen: los bloques de poderes y talentos y lo tuyo."""
        keys = {key for section in BOOSTING for key in self.blocks.get(section, [])}
        return keys | {f"own:{at}" for at, element in enumerate(self.mine) if element.section in BOOSTING}

    def _go_to(self, key: str):
        target = self.block_boxes.get(key)
        if target is None:
            return
        for fold in self.section_folds:   # plegado, su contenido no cuelga de él: se mira por dentro
            inside = fold.get_child()
            if inside is not None and (target is inside or target.is_ancestor(inside)):
                fold.set_expanded(True)
        parent = target.get_parent()
        while parent is not None:   # se abre lo que lo tenga plegado
            if isinstance(parent, Gtk.Expander):
                parent.set_expanded(True)
            parent = parent.get_parent()

        def scroll():
            scroller = target.get_ancestor(Gtk.ScrolledWindow)
            if scroller is not None and (inside := scroller.get_child()) is not None:
                inside = inside.get_child() if isinstance(inside, Gtk.Viewport) else inside
                done, bounds = target.compute_bounds(inside)
                if done:
                    scroller.get_vadjustment().set_value(max(0, bounds.get_y() - 40))
            return False
        GLib.timeout_add(60, scroll)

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

        placed: dict = {}   # apartado -> su plegable: se ponen al final, en el orden de la ficha
        top: list = []      # el resumen de poderes, fuera de su apartado: a la vista

        def empty(until: int):
            """Poderes o talentos que el personaje no trae: el apartado, en su sitio, para añadirle los tuyos."""
            while lacking and order.index(lacking[0]) < until:
                title = lacking.pop(0)
                table = MetaTable()
                self._own_rows(table, title)
                table.grid.set_margin_top(6)
                body = table.grid
                summary = self._summary() if title == "Powers" else None
                if away := self._own_away(title):
                    rest = MetaTable()
                    self._own_rows(rest, title, away=True)
                    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                    body.append(table.grid)
                    body.append(self._other_forms(title, len(away), rest.grid))
                if summary is not None:
                    top.append(summary)
                placed[title] = self._fold(titles[title], body, self.element_form == (f"+{title}", -1), title)
        for source, section in zip(original, shown, strict=True):
            empty(order.index(source.title))
            if source.title == "Background":
                table = MetaTable()
                changed = self.form_data.get(str(self.form), {})
                for (label, _old), (_name, value) in zip(source.fields, section.fields, strict=True):
                    value = rpgforms.shown(label, value, changed.get(label), not self.original)
                    if len(value) > STACKED:
                        table.stacked(labels.get(label, label), _value(value))
                    else:
                        table.row(labels.get(label, label), _value(value or "—"), wrap_label=True)
                placed[source.title] = self._fold(_("Datos personales"), table.grid, False, source.title)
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
                                             fields[at][1] if titled else "", book[at][1])
            after = None
            if self.elements is not None and source.title in KEYED:
                def after(table, name=source.title):
                    self._own_rows(table, name)
            merged = set()
            if self.elements is not None and source.title == "Powers" and source.title in self.blocks:
                # el título de un poder u objeto ya lo pone su propio pliegue (coloreado, con su nivel): aquí no se
                # repite
                merged = {at for at, (label, _old) in enumerate(source.fields) if label not in ("", source.title)}
            pairs = [("" if subtitle == source.title else
                      (name if not self.original and (self.fixed or subtitle in self.titles) else subtitle),
                      value)
                     for (subtitle, _old), (name, value) in zip(source.fields, section.fields, strict=True)]
            removed = self._removed(source)
            away = {at for at, block in enumerate(self.blocks.get(source.title, []) if extra else [])
                    if not self._block_here(block) and at not in removed}
            body = _text_table(pairs, extra, after, removed | away, merged)
            if extra and (away or self._own_away(source.title)):
                def rest(table, name=source.title):
                    self._own_rows(table, name, away=True)
                group = _text_table(pairs, extra, rest, set(range(len(pairs))) - away, merged)
                whole = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                whole.append(body)
                whole.append(self._other_forms(source.title, len(away) + len(self._own_away(source.title)), group))
                body = whole
            if source.title == "Powers" and self.elements is not None and (
                    summary := self._summary(source, section.fields)) is not None:
                top.append(summary)
            placed[source.title] = self._fold(titles[source.title], body, False, source.title)
        empty(len(order))
        for widget in top:
            self.texts.append(widget)
        if self.wide:   # a dos columnas: estos, bajo Características; los poderes reparten mejor a la derecha
            for title in ("Background", "Talents", "Contacts", "Role-playing notes", "History"):
                if title in placed:
                    self.holder.append(placed.pop(title))
        # los poderes, tras su resumen y plegados; luego, los apartados cortos
        first = ("Powers", "Background", "Talents", "Contacts")
        for title in sorted(placed, key=lambda found: first.index(found) if found in first else len(first)):
            self.texts.append(placed[title])

    def _fold(self, title: str, child, expanded: bool, key: str):
        """Un apartado plegable, con su título. Lo que abres o cierras se recuerda aunque la ficha se redibuje (al
        traducir o al editar)."""
        label = Gtk.Label(label=title, xalign=0, hexpand=True, css_classes=["meta-title"], margin_top=2, margin_bottom=2)
        expander = Gtk.Expander(label_widget=label, child=child, expanded=self.folds.get(key, expanded))
        expander.connect("notify::expanded", lambda widget, _p: self._folded(key, widget.get_expanded()))
        self.section_folds.append(expander)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(Gtk.Separator())
        box.append(expander)
        return box

    def _folded(self, key: str, expanded: bool):
        """Solo mientras dure esta ficha abierta: sin memoria entre sesiones ni entre personajes, para que siempre
        se abra con el mismo aspecto (Características a la vista, lo demás plegado)."""
        self.folds[key] = expanded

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

            names = [member.name for member in self.members if member.name]
            translator, failed = window._translation_job(model, names), set()
            headed = window._translation_job(model, names, failed)
            wanted, position = list(self.form_pending), self.positions[self.index]
            main = self.main_pending or again
            headings = subtitles(original) if again else list(self.titles_pending)

            def run():
                found, forms, named, problem = None, [], {}, ""
                try:
                    if main:
                        found = translator(work, original)
                    if headings:
                        made = headed(work, [handbook.Section("Ficha", [("Nombre de un poder o subtítulo", text)
                                                                             for text in headings])])
                        named = {text: value for text, (_name, value) in zip(headings, made[0].fields, strict=True)
                                 if text not in failed}   # lo que Google no devolvió bien sigue pendiente
                    if wanted:
                        made = translator(work, [handbook.Section("Background", [(label, text)
                                                                                for _form, label, text in wanted])])
                        forms = [(form, label, value) for (form, label, _text), (_name, value)
                                 in zip(wanted, made[0].fields, strict=True)]
                except translate.TranslationError as error:
                    problem = str(error)
                later(self._translated, job, original, found, problem, position, forms, named)
            Thread(target=run, daemon=True).start()
        button.connect("clicked", go)
        return button, None

    def _translated(self, job: str, original: list, found: list | None, problem: str, position: int = 0,
                    forms: list | None = None, titles: dict | None = None):
        self.window._rpg_jobs.pop(job, None)
        if titles:
            self._saved().store_titles(original, titles)
        if found is not None:
            self._saved().store(original, found)   # aunque ya mires otra cosa
        if forms:
            data = self.elements.form_data(position)
            for form, label, value in forms:
                if label in data.get(form, {}):
                    data[form][label]["es"] = value
            self._keep_mark(lambda: self.elements.set_form_data(position, data))
        # puede que ahora se vea otra vista de la misma ficha (saliste y volviste)
        view = self.window._rpg_view or self
        if translate.Translations.key(sections(view.members[view.index])) == job:
            view.problem = problem
            view.redraw()


class BlockElements(RecordView):
    """Lo añadido a un solo poder o talento, con el mismo formulario que en la ficha: para el taller."""
    switchable = False   # aquí no se ve el gráfico
    reorderable = True   # el orden se cambia solo desde el taller
    original = False     # y siempre en el idioma de la aplicación
    editable = True      # el taller sí es donde se edita/añade/quita un elemento

    def __init__(self, window, store: ElementStore, member: int, key: str, title: str, section: str,
                 forms: tuple = ()):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                         margin_start=10, margin_end=10)
        self.window, self.elements, self.key, self.title, self.section = window, store, key, title, section
        self.positions, self.index = [member], 0
        self.applied, self.seeded, self.element_form, self.folds, self.section_folds = set(), set(), None, {}, []
        self.manifestation_form, self.manifestation_folds, self.block_folds = None, [], []
        self.form_choices, self.shown_form = list(forms), None
        self.redraw()

    def redraw(self):
        release_focus(self)
        while (child := self.get_first_child()) is not None:
            self.remove(child)
        self.mine, self.blocks = self.elements.load(self.positions[0]), {self.section: [self.key]}
        self.switches, self.block_buttons, self.pictures = [], {}, []
        self.belongs = self.elements.belongs(self.positions[0]) if self.form_choices else {}
        self.block_boxes = {}
        self.others = {}
        self.block_folds, self.manifestation_folds = [], []
        self.element_problem = _text("", "warning")
        self.element_problem.set_visible(False)
        self.append(self.element_problem)
        if marked := self.belongs.get(self.key):
            self.append(self._form_note(marked))
        self.append(self._block_extra(self.key, self.title, self.section))

    def _book_name(self, key: str) -> str:
        return "" if self.title == self.section else self.title
