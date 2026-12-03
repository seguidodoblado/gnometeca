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


def rows(items: Sequence[tuple[str, str, Sequence]], levels: Sequence[str] = ("Nivel",),
         materials: Sequence[str] = ("Resistencia del material",), damages: Sequence[str] = ("Daño",)) -> list[Row]:
    """`items`: (clave, nombre, sus elementos). Una fila por cada elemento con datos (las variantes, aparte) y, si
    ninguno tiene, una con solo el nombre. `levels`, `materials` y `damages`: cómo se llaman los datos sueltos que también valen."""
    found = []
    for key, name, elements in items:
        filled = [row for element in elements for row in _element_rows(key, name, element, levels, materials, damages)]
        found += filled or [Row(key, name)]
    return found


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
        for guard in (guard for element in elements for guard in element.guards):
            against = [(kind, "") for kind in guard.types] + ([("", guard.other)] if guard.other else [])
            for kind, other in against or [("", "")]:
                row = found.setdefault((kind, other.lower()), Defense(kind, other))
                setattr(row, guard.kind, better(getattr(row, guard.kind), guard.value))
                if (key, name) not in row.origins:
                    row.origins.append((key, name))
    order = {kind: at for at, kind in enumerate(boosts.GUARD_TYPES)}
    return sorted(found.values(), key=lambda row: (order.get(row.kind, len(order) + (not row.other)), row.other.lower()))
