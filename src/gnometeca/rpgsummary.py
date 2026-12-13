"""El resumen de la sección de poderes: qué va en las tablas de poderes, equipamiento y defensa (sin interfaz). Solo con
lo que hay rellenado."""
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import reduce

from . import boosts


@dataclass
class Row:
    key: str          # para ir a su bloque
    name: str
    level: str = ""
    damage: str = ""
    damage_type: str = ""
    reach: str = ""
    ammo: str = ""
    material: str = ""
    from_guards: list[tuple[str, str]] = field(default_factory=list)   # sin nivel propio: (clase, valor) de donde sale

    note: str = ""    # bajo su nombre: lo que otorga un objeto, o por cuál se tiene un poder
    children: list["Row"] = field(default_factory=list)   # sus manifestaciones, sangradas debajo
    varies_by_form: bool = False   # un chip discreto lo marca: no es igual en todas las formas (issue #45)

    @property
    def empty(self) -> bool:
        # con datos solo por forma (ninguno en la casilla única), no está vacía: tiene los suyos (issue #45)
        return not (self.level or self.damage or self.damage_type or self.reach or self.ammo or self.material
                   or self.varies_by_form)


def _loose_pairs(pairs: Sequence[tuple[str, str]], labels: Sequence[str]) -> list[tuple[str, str]]:
    """Los datos de `pairs` que se llaman como una de `labels`, con o sin aclaración: «Nivel», «Nivel (Mortales)».
    (aclaración, valor)."""
    found = []
    for label, value in pairs:
        for wanted in labels:
            if label == wanted:
                found.append(("", value))
                break
            if label.startswith(f"{wanted} (") and label.endswith(")"):
                found.append((label[len(wanted) + 2:-1], value))
                break
    return found


def _loose(element, labels: Sequence[str]) -> list[tuple[str, str]]:
    """Los datos sueltos de `element.stats` que se llaman como una de `labels` (ver `_loose_pairs`)."""
    return _loose_pairs(element.stats, labels)


def _element_rows(key: str, name: str, element, levels: Sequence[str], materials: Sequence[str],
                  damages: Sequence[str]) -> list[Row]:
    loose = _loose(element, levels)
    level = element.level or next((value for note, value in loose if not note), "")
    material = element.material or next((value for note, value in _loose(element, materials) if not note), "")
    harm = _loose(element, damages)
    damage = element.damage or next((value for note, value in harm if not note), "")
    main = Row(key, name, level, damage, element.damage_type, element.reach, element.ammo, material,
              varies_by_form=bool(element.by_form))
    guards = [child for child in element.children if child.is_guard]
    if not level and not loose and guards:   # sin nivel propio: el mayor de lo que protege o resiste
        main.from_guards = list(dict.fromkeys((guard.guard_kind, guard.level) for guard in guards if guard.level))
        main.level = reduce(better, (value for _kind, value in main.from_guards), "")
    noted = [Row(key, f"{name} ({note})", value) for note, value in loose if note]
    noted += [Row(key, f"{name} ({note})", damage=value) for note, value in harm if note]
    if noted and not (main.level or main.damage or main.damage_type or main.reach or main.ammo or main.material):
        return noted
    return [*([] if main.empty else [main]), *noted]


def grants(element) -> bool:
    """Si una manifestación es un poder que da el objeto que la lleva: solo si lo has marcado tú (sin heurística —
    un nivel propio no basta, lo mismo vale para un dato estructural del objeto, como una columna de vehículo)."""
    return element.grant == "yes"


def _manifestation_row(key: str, manifestation, levels: Sequence[str], materials: Sequence[str],
                       damages: Sequence[str]) -> Row:
    """Su fila en el resumen: sale aunque no tenga cifras, a diferencia de un elemento suelto."""
    found = _element_rows(key, manifestation.name, manifestation, levels, materials, damages)
    return found[0] if found else Row(key, manifestation.name)


def rows(items: Sequence[tuple[str, str, Sequence]], levels: Sequence[str] = ("Nivel",),
         materials: Sequence[str] = ("Resistencia del material",), damages: Sequence[str] = ("Daño",)) -> list[Row]:
    """`items`: (clave, nombre, sus elementos). Una fila por cada elemento con datos (las variantes, aparte) y, si
    ninguno tiene, una con solo el nombre; sus manifestaciones cuelgan de la primera. `levels`, `materials` y
    `damages`: cómo se llaman los datos sueltos que también valen."""
    found = []
    for key, name, elements in items:
        filled = [row for element in elements
                  for row in _element_rows(key, name, element, levels, materials, damages)]
        parent = filled or [Row(key, name)]
        children = [_manifestation_row(key, manifestation, levels, materials, damages)
                    for element in elements for manifestation in element.children if not manifestation.is_guard]
        if children:
            parent[0].children.extend(children)
        found += parent
    return found


@dataclass
class Vehicle:
    key: str
    name: str
    body: str = ""
    control: str = ""
    speed: str = ""
    protection: str = ""


def _vehicle(key: str, name: str, element, labels: Sequence[Sequence[str]]) -> Vehicle | None:
    """None si no lo es: hacen falta al menos dos de cuerpo, control y velocidad (un «Control» suelto no basta).
    Antes de ser una naturaleza explícita, esto iba en `element.stats`; ya migrado, cada uno es un hijo con su
    rótulo por nombre (de ahí el `element.vehicle`: un hijo de otra cosa, aunque se llame igual por casualidad, no
    cuenta)."""
    pairs = element.stats or ([(child.name, child.level) for child in element.children if not child.is_guard]
                              if element.vehicle else [])
    values = []
    for wanted in labels:
        found = _loose_pairs(pairs, wanted)
        values.append(found[0][1] if len(found) == 1 and not found[0][0] else
                      "\n".join(f"{value} ({note})" if note else value for note, value in found))
    return Vehicle(key, name, *values) if sum(map(bool, values[:3])) >= 2 else None


def vehicles(items: Sequence[tuple[str, str, Sequence]], labels: Sequence[Sequence[str]],
             **loose) -> tuple[list[Vehicle], list]:
    """Los vehículos, y `items` sin lo que ya queda dicho en su tabla. `labels`: cómo se llaman el cuerpo, el control, la
    velocidad y la protección. Uno con nivel, daño o alcance sigue además donde estaba."""
    found, rest = [], []
    for key, name, elements in items:
        made = [(element, _vehicle(key, name, element, labels)) for element in elements]
        mine = [vehicle for _element, vehicle in made if vehicle is not None]
        if not mine:
            rest.append((key, name, elements))
            continue
        found += mine
        kept = [element for element, _vehicle_ in made if any(not row.empty for row in rows([("", "", [element])], **loose))]
        if kept:
            rest.append((key, name, kept))
    return found, rest


def paired(here: Sequence, there: Sequence, identity) -> list[tuple]:
    """Las filas de dos formas, emparejadas para compararlas: primero por `identity(fila)` y lo que sobre del mismo
    bloque (la primera parte de la identidad), en orden: puede llamarse distinto en cada una. Lo que solo tiene una va
    con None al otro lado, y lo que solo tiene la otra, al final."""
    left = list(there)
    found = []
    for row in here:
        twin = next((other for other in left if identity(other) == identity(row)), None)
        if twin is not None:
            left.remove(twin)
        found.append([row, twin])
    for pair in found:
        block = identity(pair[0])[0]
        if (pair[1] is None and "/" in block
                and (twin := next((other for other in left if identity(other)[0] == block), None)) is not None):
            left.remove(twin)
            pair[1] = twin
    return [*(tuple(pair) for pair in found), *((None, other) for other in left)]


@dataclass
class Defense:
    kind: str                      # clave de `boosts.GUARD_TYPES`; «» sin concretar o el que escribiste
    other: str = ""
    protection: str = ""
    resistance: str = ""
    origins: list[tuple[str, str]] = field(default_factory=list)   # (clave, nombre) de donde sale


def better(first: str, second: str) -> str:
    """La mayor de dos defensas. Una escrita sin nivel solo gana a no tener ninguna."""
    if not first or not second:
        return first or second
    one, two = boosts.ranked(first), boosts.ranked(second)
    if two is None:
        return first
    return second if one is None or (two.number or 0) > (one.number or 0) else first


def defenses(items: Sequence[tuple[str, str, Sequence]]) -> list[Defense]:
    """Protecciones y resistencias agrupadas por contra qué; de cada una, la mayor. También las de sus hijos (una
    manifestación, un vehículo...), con el nombre de cada uno."""
    found: dict[tuple[str, str], Defense] = {}
    for key, name, elements in items:
        parts = [(element, name) for element in elements] + [
            (child, child.name) for element in elements for child in element.children if not child.is_guard]
        # lo que protege o resiste puede ser una guarda-hija sin nombre (`is_guard`) o una manifestación con
        # Defensa activa, que lleva su propia «Guarda propia» puesta en ella misma, no en un hijo (issue #45)
        guards = ((one, label, candidate) for one, label in parts
                 for candidate in (one, *(child for child in one.children if child.is_guard)))
        for _part, part_name, guard in guards:
            if guard.guard_kind not in boosts.GUARD_KINDS:   # dato incompleto (p. ej. una manifestación rota): se ignora
                continue
            against = [(kind, "") for kind in guard.guard_types] + ([("", guard.guard_other)] if guard.guard_other else [])
            for kind, other in against or [("", "")]:
                row = found.setdefault((kind, other.lower()), Defense(kind, other))
                setattr(row, guard.guard_kind, better(getattr(row, guard.guard_kind), guard.level))
                origin = (key, part_name)
                if origin not in row.origins:
                    row.origins.append(origin)
    order = {kind: at for at, kind in enumerate(boosts.GUARD_TYPES)}
    return sorted(found.values(), key=lambda row: (order.get(row.kind, len(order) + (not row.other)), row.other.lower()))
