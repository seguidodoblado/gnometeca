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

    @property
    def empty(self) -> bool:
        return not (self.level or self.damage or self.damage_type or self.reach or self.ammo or self.material)


def _loose(element, labels: Sequence[str]) -> list[tuple[str, str]]:
    """Los datos sueltos que se llaman como una de `labels`, con o sin aclaración: «Nivel», «Nivel (Mortales)».
    (aclaración, valor)."""
    found = []
    for label, value in element.stats:
        for wanted in labels:
            if label == wanted:
                found.append(("", value))
                break
            if label.startswith(f"{wanted} (") and label.endswith(")"):
                found.append((label[len(wanted) + 2:-1], value))
                break
    return found


def _element_rows(key: str, name: str, element, levels: Sequence[str], materials: Sequence[str],
                  damages: Sequence[str]) -> list[Row]:
    loose = _loose(element, levels)
    level = element.level or next((value for note, value in loose if not note), "")
    material = element.material or next((value for note, value in _loose(element, materials) if not note), "")
    harm = _loose(element, damages)
    damage = element.damage or next((value for note, value in harm if not note), "")
    main = Row(key, name, level, damage, element.damage_type, element.reach, element.ammo, material)
    if not level and not loose and element.guards:   # sin nivel propio: el mayor de lo que protege o resiste
        main.from_guards = list(dict.fromkeys((guard.kind, guard.value) for guard in element.guards if guard.value))
        main.level = reduce(better, (value for _kind, value in main.from_guards), "")
    noted = [Row(key, f"{name} ({note})", value) for note, value in loose if note]
    noted += [Row(key, f"{name} ({note})", damage=value) for note, value in harm if note]
    if noted and not (main.level or main.damage or main.damage_type or main.reach or main.ammo or main.material):
        return noted
    return [*([] if main.empty else [main]), *noted]


def grants(element, levels: Sequence[str] = ("Nivel",)) -> bool:
    """Si, dentro de un objeto, es un poder que este da: lo que tiene nombre propio y nivel de poder, salvo que digas
    otra cosa."""
    if element.grant:
        return element.grant == "yes"
    return bool((element.title or element.title_en) and (element.level or any(
        not note for note, _value in _loose(element, levels))))


def rows(items: Sequence[tuple[str, str, Sequence]], levels: Sequence[str] = ("Nivel",),
         materials: Sequence[str] = ("Resistencia del material",), damages: Sequence[str] = ("Daño",)) -> list[Row]:
    """`items`: (clave, nombre, sus elementos). Una fila por cada elemento con datos (las variantes, aparte) y, si
    ninguno tiene, una con solo el nombre. `levels`, `materials` y `damages`: cómo se llaman los datos sueltos que también valen."""
    found = []
    for key, name, elements in items:
        filled = [row for element in elements
                  for row in _element_rows(key, element.title or name, element, levels, materials, damages)]
        found += filled or [Row(key, next((element.title for element in elements if element.title), name))]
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
    """None si no lo es: hacen falta al menos dos de cuerpo, control y velocidad (un «Control» suelto no basta)."""
    values = []
    for wanted in labels:
        found = _loose(element, wanted)
        values.append(found[0][1] if len(found) == 1 and not found[0][0] else
                      "\n".join(f"{value} ({note})" if note else value for note, value in found))
    return Vehicle(key, element.title or name, *values) if sum(map(bool, values[:3])) >= 2 else None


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
    """Protecciones y resistencias agrupadas por contra qué; de cada una, la mayor."""
    found: dict[tuple[str, str], Defense] = {}
    for key, name, elements in items:
        for element, guard in ((one, each) for one in elements for each in one.guards):
            against = [(kind, "") for kind in guard.types] + ([("", guard.other)] if guard.other else [])
            for kind, other in against or [("", "")]:
                row = found.setdefault((kind, other.lower()), Defense(kind, other))
                setattr(row, guard.kind, better(getattr(row, guard.kind), guard.value))
                origin = (key, element.title or name)
                if origin not in row.origins:
                    row.origins.append(origin)
    order = {kind: at for at, kind in enumerate(boosts.GUARD_TYPES)}
    return sorted(found.values(), key=lambda row: (order.get(row.kind, len(order) + (not row.other)), row.other.lower()))
