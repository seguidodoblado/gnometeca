"""Lo que añades a una ficha de rol (un poder o un talento, o datos a los que trae el libro) y las mejoras que dan
cuando se aplican (sin interfaz). Las cifras del libro no se tocan: lo mejorado se calcula para enseñarlo."""
import re
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, fields, replace

from . import rpgimages, textsub
from .rpgrecord import ABILITIES, RANKS, Stat, Statistics

# contra qué protege o resiste algo, como lo nombran los libros. Se guardan estas claves, no el texto traducido
GUARD_TYPES = ("physical", "energy", "heat", "cold", "electricity", "radiation", "light", "toxins", "disease", "aging",
               "blunt", "force", "telekinesis", "corrosion", "pressure", "mental", "magic")
GUARD_KINDS = ("protection", "resistance")
# los aspectos de un poder (kind=="power"): qué forma tienen sus datos propios; puede tener varios a la vez
# (issue #45). «gear» no es uno de ellos: es la marca booleana del equipamiento ordinario (`Element.gear`)
TIPOS = ("attack", "defense", "alteration")
# los mismos, y los tipos de daño del juego, como vienen en los libros: para la vista en inglés
GUARD_ENGLISH = ("Physical attacks", "Energy", "Fire or heat", "Cold", "Electricity", "Radiation", "Light or laser",
                 "Toxins and poisons", "Disease", "Aging", "Blunt attacks", "Force attacks", "Telekinetic attacks",
                 "Corrosion or acid", "Pressure or vacuum", "Mental attacks", "Magic")
DAMAGE_ENGLISH = ("Slugfest", "Edged", "Shooting", "Throwing Edged", "Throwing Blunt", "Energy", "Force", "Grappling",
                  "Charging")


@dataclass
class Element:
    name: str
    kind: str = "power"                    # «power», «talent» o «contact»: en qué apartado va si es tuyo
    tipos: list[str] = field(default_factory=list)   # con kind=="power": sus aspectos, de `TIPOS` — qué forma
                                            # tienen sus propios datos; puede tener varios, activarlos no oculta
                                            # los de los demás (issue #45)
    situation: str = ""                    # cuándo se aplica («luna llena»); sin ella, el nombre hace de rótulo
    mods: dict[str, int] = field(default_factory=dict)   # característica (letra) -> niveles que sube o baja
    health: int | None = None              # si la ficha da otra cifra que la calculada, manda la tuya
    karma: int | None = None
    damage: str = ""
    reach: str = ""
    ammo: str = ""
    block: str = ""                        # el poder o talento del libro al que va; sin él, es uno que añades tú
    text: str = ""                         # su descripción, si es tuyo
    damage_type: str = ""                  # una de `DAMAGE_ENGLISH` (su clave) o lo que hayas escrito
    image: str = ""                        # el nombre de su imagen (ver rpgimages), si le has puesto una
    stats: list[tuple[str, str]] = field(default_factory=list)   # las suyas, si las tiene: (dato, valor); con
                                            # kind=="power" no se usa: cada uno es un hijo suyo (ver `children`)
    forms: list[int] = field(default_factory=list)   # de qué formas del personaje es (su puesto); vacío: de todas
    gear: bool = False                     # un poder tuyo marcado como equipamiento
    vehicle: bool = False                  # su naturaleza es un vehículo propio, con Cuerpo, Control, Velocidad y
                                            # Protección (fuera del flujo normal de aspectos; issue #45)
    level: str = ""                        # el nivel del poder u objeto
    material: str = ""                     # la resistencia de su material
    guard_kind: str = ""                   # con tipo=="defense": si protege o resiste («protection»/«resistance»)
    guard_types: list[str] = field(default_factory=list)   # con tipo=="defense": contra qué (claves de `GUARD_TYPES`)
    guard_other: str = ""                  # con tipo=="defense": un tipo que no esté en la lista
    situation_en: str = ""                 # «cuándo se aplica», en inglés
    name_en: str = ""                      # su nombre, en inglés (si lo has traducido)
    text_en: str = ""                      # su descripción, en inglés (si la has traducido)
    labels_en: dict[str, str] = field(default_factory=dict)   # datos tuyos en inglés: «Nivel (Mortales)» -> «Level (Mortals)»
    default_on: bool = False               # la mejora viene activada: lo que el personaje siempre lleva encima
    affects_other: str = ""                # si el efecto no es sobre ti sino sobre otro, a quién y qué le pasa;
                                            # vacío: es sobre ti (los campos de mejora de arriba)
    grant: str = ""                        # en un objeto, si es un poder que da («yes» o «no»; sin decirlo, no lo da)
    id: str = ""                           # para nombrarlo desde fuera sin que le afecte renombrarlo, traducirlo o moverlo
    children: list["Element"] = field(default_factory=list)   # lo que cuelga de este poder u objeto: una variante
                                            # con nombre propio («Santuario II»), una guarda (tipo=="defense"), o un
                                            # dato suelto repartido; sus propios children van con block=""
    by_form: dict[str, dict[str, str]] = field(default_factory=dict)   # valores de este mismo poder distintos en
                                            # cada forma: {forma (su puesto, en texto): {dato: valor}}. Solo lo que
                                            # cambia de una forma a otra; sin nada aquí, un único valor vale para
                                            # todas (lo de siempre). Con algo aquí, una forma sin su propia entrada
                                            # no tiene ese poder (no hay «el valor de por defecto» al que caer)

    @property
    def tipo(self) -> str:
        """Compatibilidad con el selector de un único tipo de hoy, hasta que el formulario tenga interruptores de
        aspecto (issue #45): el primero de sus aspectos, o «» si no tiene ninguno."""
        return self.tipos[0] if self.tipos else ""

    @property
    def is_guard(self) -> bool:
        """Si es una guarda-hija (de la pestaña «Guardas» del bloque, o sin manifestaciones): nunca tiene nombre
        propio. Una manifestación, en cambio, siempre lo tiene, aunque uno de sus aspectos sea Defensa; por eso
        no vale mirar `tipo` para distinguirlas (bug visto al probar a mano: una manifestación con Defensa activa
        se guardaba como guarda del poder principal, issue #45)."""
        return not self.name

    @property
    def label(self) -> str:
        return self.situation or self.name

    @property
    def section(self) -> str:
        """El apartado de la ficha en el que va."""
        for kind, title in (("talent", "Talents"), ("contact", "Contacts")):
            if self.kind == kind or self.block.startswith(f"{title}/"):
                return title
        return "Powers"

    @property
    def switch(self) -> tuple[str, str]:
        """Lo que se activa con un interruptor: los de un mismo sitio y situación van a la vez. Una manifestación no
        tiene bloque: se distingue por su identificador."""
        return self.block or self.id, self.label

    @property
    def boosts(self) -> bool:
        return bool(any(self.mods.values()) or self.health is not None or self.karma is not None
                    or self.affects_other)


def damage_key(text: str, names: Sequence[str] = ()) -> str:
    """La clave de un tipo de daño del juego, su nombre en inglés: de la propia clave, de su nombre en `names` (en el
    mismo orden) o de como se guardaba antes, «Disparo (Shooting)». Lo que no es de la lista, como está."""
    said = text.strip().casefold()
    for key, name in zip(DAMAGE_ENGLISH, names or DAMAGE_ENGLISH, strict=False):
        if said in (key.casefold(), name.casefold()) or said.endswith(f"({key.casefold()})"):
            return key
    return text


def in_view(element: Element, original: bool) -> Element:
    """El elemento como se lee con una bandera u otra: en inglés, su tipo de daño y lo que hayas escrito en inglés,
    y lo mismo en cada uno de sus hijos."""
    children = [in_view(child, original) for child in element.children]
    if original:
        return replace(element, damage_type=damage_key(element.damage_type),
                       situation=element.situation_en or element.situation,
                       name=element.name_en or element.name, text=element.text_en or element.text,
                       stats=[(element.labels_en.get(label, label), value) for label, value in element.stats],
                       children=children)
    return replace(element, children=children)


def distinct(forms: Sequence) -> bool:
    """Si hay formas con características distintas: solo entonces tiene sentido decir de cuál es cada cosa."""
    def figures(statistics):
        return ([(stat.rank, stat.number) for stat in statistics.abilities], statistics.health, statistics.karma,
                statistics.resources, statistics.popularity)
    return any(figures(form.statistics) != figures(forms[0].statistics) for form in forms[1:])


def of_form(chosen: Sequence[int], form: int | None) -> bool:
    """Si algo marcado para `chosen` es de la forma `form`. Sin marcar es de todas; sin forma, no se filtra."""
    return not chosen or form is None or form in chosen


def marked(chosen: Sequence[int], total: int) -> list[int]:
    """Cómo se guarda una marca: todas o ninguna es lo mismo que no marcar."""
    found = sorted({at for at in chosen if 0 <= at < total})
    return [] if len(found) == total else found


def renumbered(chosen: Sequence[int], origins: Sequence[int | None]) -> list[int]:
    """La marca cuando cambian las formas: `origins`, el puesto que tenía antes cada una de ahora (None si es nueva).
    Lo que era solo de formas quitadas vuelve a ser de todas."""
    return marked([now for now, before in enumerate(origins) if before in chosen], len(origins))


# los datos de un poder que pueden tener un valor distinto por forma, en vez de uno solo para todas
BY_FORM_FIELDS = ("level", "material", "damage", "reach", "ammo", "guard_kind", "guard_types", "guard_other")


def value_for_form(element: Element, name: str, form: int | None) -> str:
    """El valor de `name` (uno de `BY_FORM_FIELDS`) tal como se ve en la forma `form`: el de siempre, si el poder no
    se ha diferenciado por forma (o no hay forma que mirar); si se ha diferenciado, el propio de esa forma, o nada
    si esa forma no tiene uno (no cae a ningún valor «por defecto»)."""
    if not element.by_form or form is None:
        return getattr(element, name)
    return element.by_form.get(str(form), {}).get(name, "")


def in_form_by_values(element: Element, form: int | None) -> bool:
    """Si un poder diferenciado por forma (`by_form`) pertenece a la forma `form`: tiene algo propio ahí. Sin
    diferenciar, o sin forma que mirar, no se filtra por esto (pertenece a todas, como siempre)."""
    return not element.by_form or form is None or str(form) in element.by_form


def substitute_text(element: Element, pairs: Sequence[tuple[str, str]]) -> tuple[Element, int]:
    """Cambia esas palabras, enteras y sin distinguir mayúsculas, en su texto y su «cuándo se aplica» (y, si es tuyo,
    sin bloque, también su nombre), y en sus hijos; (el elemento con los cambios, cuántos)."""
    def changed(target, names) -> tuple[dict, int]:
        total, made = 0, {}
        for name in names:
            value = getattr(target, name)
            for old, new in pairs:
                value, count = textsub.replace(value, old, new)
                total += count
            made[name] = value
        return made, total
    made, total = changed(element, ("text", "situation") if element.block else ("name", "text", "situation"))
    children = []
    for child in element.children:
        child_made, count = changed(child, ("name", "text", "situation"))
        children.append(replace(child, **child_made))
        total += count
    if children:
        made["children"] = children
    return replace(element, **made), total


def renumbered_by_form(by_form: dict[str, dict[str, str]], origins: Sequence[int | None]) -> dict[str, dict[str, str]]:
    """`by_form` cuando cambian las formas: mismo `origins` que `renumbered`. Lo de una forma quitada se pierde."""
    before_of = {str(before): str(now) for now, before in enumerate(origins) if before is not None}
    return {before_of[form]: values for form, values in by_form.items() if form in before_of}


def manifestation_forms(parent_forms: Sequence[int], own_forms: Sequence[int]) -> list[int]:
    """Las formas de una manifestación (issue #45): las suyas, si caen todas dentro de las que tenga su poder
    (vacías: de todas, así que cualquier propia vale); si no tiene ninguna propia que valga, hereda las del poder
    tal cual."""
    if own_forms:
        valid = sorted(form for form in own_forms if not parent_forms or form in parent_forms)
        if valid:
            return valid
    return list(parent_forms)


def renumbered_row(row: dict, origins: Sequence[int | None]) -> dict:
    """Una fila tal como se guarda (ver `decode`), con sus formas, las de `by_form` y las de sus manifestaciones (a
    cualquier profundidad) renumeradas al cambiar las formas del personaje (ver `renumbered`); las manifestaciones,
    además, saneadas para seguir dentro de las que le queden al poder (ver `manifestation_forms`)."""
    changed = dict(row)
    forms = row.get("forms") or []
    if forms:
        forms = renumbered(forms, origins)
        changed["forms"] = forms
    if row.get("by_form"):
        changed["by_form"] = renumbered_by_form(row["by_form"], origins)
    if row.get("children"):
        changed["children"] = [_sanitized_row_forms(renumbered_row(child, origins), forms)
                               for child in row["children"]]
    return changed


def _sanitized_row_forms(row: dict, parent_forms: Sequence[int]) -> dict:
    forms = manifestation_forms(parent_forms, row.get("forms") or [])
    changed = dict(row)
    if forms:
        changed["forms"] = forms
    else:
        changed.pop("forms", None)
    return changed


def block_keys(title: str, subtitles: Sequence[str]) -> list[str]:
    """Cómo se reconoce cada bloque de un apartado («Powers», «Talents»): por su título o, si no tiene, por su puesto."""
    keys: list[str] = []
    for at, subtitle in enumerate(subtitles):
        key = f"{title}/{subtitle if subtitle and subtitle != title else at}"
        keys.append(f"{key}#{at}" if key in keys else key)
    return keys


def moved_keys(title: str, before: Sequence[tuple[str, str]], after: Sequence[tuple[str, str]]) -> dict[str, str]:
    """Al corregir los bloques (título, texto) de un apartado: a qué clave pasa cada una. Se sigue al bloque por su
    título; si lo has cambiado, por su texto; y si cambiaste las dos cosas sin añadir ni quitar, por su puesto."""
    old = block_keys(title, [subtitle for subtitle, _text in before])
    new = block_keys(title, [subtitle for subtitle, _text in after])
    named = [subtitle if subtitle != title else "" for subtitle, _text in before]
    found: dict[str, str] = {}
    for at, key in enumerate(old):   # con el título repetido solo el texto dice cuál es cuál
        if named[at] and named.count(named[at]) > 1:
            same = [new[to] for to, block in enumerate(after) if block == before[at] and new[to] not in found.values()]
            if same:
                found[key] = same[0]
    for at, key in enumerate(old):
        if named[at] and key not in found and key in new and key not in found.values():
            found[key] = key
    for at, key in enumerate(old):
        if key in found:
            continue
        taken = set(found.values())
        same = [new[to] for to, block in enumerate(after) if block[1] == before[at][1] and new[to] not in taken]
        if same:
            found[key] = same[0]
        elif len(old) == len(new) and new[at] not in taken:
            found[key] = new[at]
    return {key: to for key, to in found.items() if key != to}


def encode(element: Element) -> dict:
    return {key: value for key, value in asdict(element).items() if value not in ("", None, {}, []) and value is not False}


def decode(data) -> Element | None:
    """None si no se entiende: viene de un archivo que puede ser de otro."""
    try:
        known = {f.name for f in fields(Element)}
        legacy_title = str(data.get("title", "") or data.get("title_en", "")).strip()
        raw_children = data.get("children", data.get("manifestations", []))   # «manifestations»: de antes del cambio
        raw_guards = data.get("guards", [])   # de antes de que una guarda fuera un hijo más
        found = Element(**{key: value for key, value in data.items() if key in known})
        found.mods = {letter: int(steps) for letter, steps in found.mods.items() if letter in ABILITIES and steps}
        for name in ("health", "karma"):
            value = getattr(found, name)
            setattr(found, name, None if value is None else int(value))
        for name in ("name", "kind", "situation", "damage", "damage_type", "reach", "ammo", "block", "text",
                     "level", "material", "guard_kind", "guard_other", "situation_en", "affects_other", "grant", "id"):
            setattr(found, name, str(getattr(found, name)))
        raw_tipos = data.get("tipos", data.get("tipo", []))   # «tipo»: de antes de los aspectos (issue #45)
        if isinstance(raw_tipos, str):
            raw_tipos = [raw_tipos] if raw_tipos else []
        found.tipos = [key for key in dict.fromkeys(raw_tipos) if isinstance(key, str) and key in TIPOS]
        found.vehicle = found.vehicle is True
        if found.guard_kind not in GUARD_KINDS:
            found.guard_kind = ""
        found.damage_type = damage_key(found.damage_type)
        if not rpgimages.valid(found.image):   # lo que diga un índice ajeno nunca se usa como ruta
            found.image = ""
        found.stats = [(str(label), str(value)) for label, value in found.stats]
        found.labels_en = {str(label): str(said) for label, said in found.labels_en.items() if said}
        found.forms = [int(at) for at in found.forms]
        found.gear = found.gear is True
        found.default_on = found.default_on is True
        if found.grant not in ("yes", "no"):
            found.grant = ""
        found.guard_types = [key for key in found.guard_types if key in GUARD_TYPES]
        found.by_form = _clean_by_form(found.by_form)
        children = [replace(made, block="") for row in raw_children if (made := decode(row)) is not None]
        found.children = [*children, *(made for row in raw_guards if (made := _guard_child(row)) is not None)]
        if legacy_title and not children:   # de antes de las manifestaciones: el «Nombre propio» llevaba sus datos
            migrated = replace(found, name=legacy_title, block="", kind="power", forms=[], gear=False, grant="",
                               id=new_id(), text="")   # también sus datos, mejora, imagen y guardas ya convertidas
            found = replace(found, situation="", mods={}, health=None, karma=None, damage="", reach="", ammo="",
                           damage_type="", image="", stats=[], tipos=[], level="", material="", guard_kind="",
                           guard_types=[], guard_other="", situation_en="", labels_en={}, default_on=False,
                           affects_other="", children=[migrated])
        found.children = [replace(child, forms=manifestation_forms(found.forms, child.forms))
                         for child in found.children]
    except (TypeError, ValueError, AttributeError):
        return None
    return found


def _clean_by_form(by_form) -> dict[str, dict[str, str]]:
    """Solo formas con número válido y datos de `BY_FORM_FIELDS` con texto; filas y formas vacías, fuera."""
    if not isinstance(by_form, dict):
        return {}
    found = {}
    for form, values in by_form.items():
        if not str(form).isdigit() or not isinstance(values, dict):
            continue
        row = {name: str(value) for name, value in values.items() if name in BY_FORM_FIELDS and str(value).strip()}
        if row:
            found[str(form)] = row
    return found


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def needs_id(element: Element) -> bool:
    """Si es de lo que necesita identificador interno: lo tuyo (sin bloque, como un hijo), o lo que marcas
    explícitamente como un poder que otorga un objeto. Un dato suelto sin nombre ni otorgamiento no lo necesita."""
    return not element.block or element.grant == "yes"


def assign_ids(elements: Sequence[Element]) -> tuple[list[Element], int]:
    """Los mismos elementos, con identificador interno los que lo necesiten y no lo tengan ya (también sus hijos, a
    cualquier profundidad). (lista, cuántos ha dado de nuevo)."""
    given, total = [], 0
    for element in elements:
        children, count = assign_ids(element.children)
        if count:
            element = replace(element, children=children)
        if needs_id(element) and not element.id:
            element = replace(element, id=new_id())
            count += 1
        given.append(element)
        total += count
    return given, total


def _merge(elements: Sequence[Element]) -> tuple[Element, bool]:
    """Varios de tus elementos con el mismo bloque del libro, fundidos en uno: lo que tenga cualquiera de ellos
    (imagen, nivel, material, daño...), sus hijos y sus datos sueltos juntos. True si hay un conflicto real (dos
    valores distintos de imagen, nivel, material o daño): entonces no se funden, para no adivinar cuál es el bueno.

    Si no son todos de las mismas formas (p. ej. el mismo poder, repartido en una entrada por forma, cada una con su
    propio nivel suelto), sus datos sueltos no se mezclan en uno: cada uno se convierte ya en un hijo con la forma de
    donde viene, para no acabar enseñando el nivel de una forma como si fuera también el de otra."""
    if any(len({value for one in elements if (value := getattr(one, name))}) > 1
           for name in ("image", "level", "material", "damage")):
        return elements[0], True
    base = elements[0]
    for other in elements[1:]:
        for name in ("name", "situation", "image", "level", "material", "damage", "damage_type", "reach", "ammo",
                     "text", "id"):
            if not getattr(base, name) and getattr(other, name):
                base = replace(base, **{name: getattr(other, name)})
    children = [child for one in elements for child in one.children]
    if len({tuple(sorted(one.forms)) for one in elements}) > 1:
        children += [Element(name=label, kind="power", tipos=["alteration"], level=value, forms=one.forms)
                     for one in elements for label, value in one.stats]
        stats = []
    else:
        stats = [pair for one in elements for pair in one.stats]
    return replace(base, children=children, stats=stats), False


def infer_tipos(element: Element) -> list[str]:
    """Qué aspectos convienen a un poder según sus propios datos (heurística usada al migrar uno de antes de la
    issue #45, o como aspectos de partida al elegirlos en su formulario): con una guarda, de defensa; con datos de
    ataque, de ataque; con mejora propia (mods, salud, karma o que afecte a otro), de alteración. Puede convenirle
    más de uno a la vez (p. ej. Mjolnir: Ataque y Alteración); ninguno si no hay ninguna pista."""
    found = []
    if any("defense" in child.tipos for child in element.children):
        found.append("defense")
    if element.damage or element.damage_type or element.reach or element.ammo:
        found.append("attack")
    if element.mods or element.health is not None or element.karma is not None or element.affects_other:
        found.append("alteration")
    return found


def infer_tipo(element: Element) -> str:
    """Compatibilidad con el selector de un único tipo de hoy (issue #45): el primer aspecto que convenga, o
    «alteration» si no hay ninguna pista (el caso base de la issue #37)."""
    return next(iter(infer_tipos(element)), "alteration")


_VEHICLE_BODY = ("Cuerpo", "Body")
_VEHICLE_CONTROL = ("Control",)
_VEHICLE_SPEED = ("Velocidad", "Speed")
_VEHICLE_PROTECTION = ("Protección", "Protection")


def _vehicle_indexes(stats: Sequence[tuple[str, str]]) -> set[int]:
    """Las posiciones de `stats` que son el desglose de un vehículo (Cuerpo, Control, Velocidad y, si la hay,
    Protección): solo si hay al menos dos de los tres primeros, igual que exige `rpgsummary._vehicle` para
    reconocer uno. Se quedan en `stats` (de ahí los lee el botón «+ Vehículo» y `rpgsummary._vehicle`), no se
    convierten en hijos."""
    names = (_VEHICLE_BODY, _VEHICLE_CONTROL, _VEHICLE_SPEED, _VEHICLE_PROTECTION)
    if sum(any(label in group for label, _ in stats) for group in names[:3]) < 2:
        return set()
    return {at for at, (label, _value) in enumerate(stats) if any(label in group for group in names)}


def _assign_tipo(element: Element) -> Element:
    """El mismo poder, con los aspectos que le falten por tener (los que ya tenía, más los que convenga por
    heurística: nunca se quita uno que ya tuviera, issue #45), su vehículo explícito si se reconoce por sus datos,
    y sus datos sueltos de `stats` convertidos en hijos (también en sus propios hijos) — salvo el desglose de un
    vehículo, que se queda en `stats` (ver `_vehicle_indexes`)."""
    children = [_assign_tipo(child) if child.kind == "power" else child for child in element.children]
    vehicle_marks = _vehicle_indexes(element.stats)
    kept = [pair for at, pair in enumerate(element.stats) if at in vehicle_marks]
    loose = [pair for at, pair in enumerate(element.stats) if at not in vehicle_marks]
    extra = [Element(name=label, kind="power", tipos=["alteration"], level=value) for label, value in loose]
    children = [*children, *extra]
    detected = infer_tipos(replace(element, children=children))
    tipos = list(dict.fromkeys([*element.tipos, *detected])) if element.tipos else (detected or ["alteration"])
    vehicle = element.vehicle or bool(vehicle_marks)
    return replace(element, tipos=tipos, stats=kept, children=children, vehicle=vehicle)


def migrate_tipos(elements: Sequence[Element]) -> tuple[list[Element], int]:
    """Los mismos elementos tuyos, con los poderes repartidos en varias entradas de un mismo bloque del libro
    fundidos en uno, y con sus aspectos y su vehículo, si lo es, los que no los tenían ya asignados (y sus datos
    sueltos convertidos en hijos). (lista, cuántos ha tocado)."""
    groups: dict[str, list[int]] = {}
    for at, element in enumerate(elements):
        if element.kind == "power" and element.block:
            groups.setdefault(element.block, []).append(at)
    fused: dict[int, Element] = {}
    dropped: set[int] = set()
    touched = 0
    for positions in groups.values():
        if len(positions) < 2:
            continue
        made, conflict = _merge([elements[at] for at in positions])
        if conflict:
            continue
        fused[positions[0]] = made
        dropped |= set(positions[1:])
        touched += 1
    result = []
    for at, element in enumerate(elements):
        if at not in dropped:
            result.append(fused.get(at, element))
    final = []
    for element in result:
        made = _assign_tipo(element) if element.kind == "power" else element
        if made != element:
            touched += 1
        final.append(made)
    return final, touched


def _guard_child(data) -> Element | None:
    """Una guarda tal como se guardaba antes de ser un hijo más: convertida a uno, de tipo «defense»."""
    kind = data.get("kind")
    if kind not in GUARD_KINDS:
        return None
    return Element(name="", kind="power", tipos=["defense"], guard_kind=kind, level=str(data.get("value", "")),
                   guard_types=[key for key in data.get("types", []) if key in GUARD_TYPES],
                   guard_other=str(data.get("other", "")))


def ranked(value: str) -> Stat | None:
    """«EX», «ex 20» o «CL1000 (1000)»: el nivel y su cifra. None si no se dice el nivel, y se enseña como está escrito:
    una cifra suelta («10» puntos de daño, 14 rondas) es una cantidad, aunque coincida con la de un nivel."""
    text = value.strip()
    found = re.fullmatch(r"(CL\s?\d{4}|SH0|[A-Za-z]{2,3})\s*\(?\s*(\d*)\s*\)?", text, re.IGNORECASE)
    rank = found[1].upper().replace(" ", "") if found else ""
    return Stat(rank, int(found[2]) if found[2] else RANKS[rank]) if rank in RANKS else None


def shift(stat: Stat, steps: int) -> Stat:
    """El rango tantos niveles más arriba (o abajo), con su cifra corriente. Sin rango conocido, se queda como está."""
    ranks = list(RANKS)
    if not steps or stat.rank not in RANKS:
        return stat
    rank = ranks[max(0, min(len(ranks) - 1, ranks.index(stat.rank) + steps))]
    return stat if rank == stat.rank else Stat(rank, RANKS[rank])


def apply(statistics: Statistics, elements: Sequence[Element]) -> Statistics:
    """Las características con esos elementos aplicados. Las mejoras sobre una misma se suman; la salud y el karma
    cambian lo que cambien sus características, salvo que un elemento diga su cifra."""
    total = {letter: sum(element.mods.get(letter, 0) for element in elements) for letter in ABILITIES}
    abilities = [shift(stat, total[letter]) for letter, stat in zip(ABILITIES, statistics.abilities, strict=True)]
    result = replace(statistics, abilities=abilities)
    for name, part in (("health", slice(0, 4)), ("karma", slice(4, 7))):
        value = getattr(statistics, name)
        if value is not None:
            value += sum((new.number or 0) - (old.number or 0)
                         for new, old in zip(abilities[part], statistics.abilities[part], strict=True))
        for element in elements:
            if getattr(element, name) is not None:
                value = getattr(element, name)
        setattr(result, name, value)
    return result
