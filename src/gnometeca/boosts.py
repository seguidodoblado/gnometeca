"""Lo que añades a una ficha de rol (un poder o un talento, o datos a los que trae el libro) y las mejoras que dan
cuando se aplican (sin interfaz). Las cifras del libro no se tocan: lo mejorado se calcula para enseñarlo."""
import re
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, fields, replace

from . import rpgimages
from .rpgrecord import ABILITIES, RANKS, Stat, Statistics

# contra qué protege o resiste algo, como lo nombran los libros. Se guardan estas claves, no el texto traducido
GUARD_TYPES = ("physical", "energy", "heat", "cold", "electricity", "radiation", "light", "toxins", "disease", "aging",
               "blunt", "force", "corrosion", "pressure", "mental", "magic")
GUARD_KINDS = ("protection", "resistance")
# los mismos, y los tipos de daño del juego, como vienen en los libros: para la vista en inglés
GUARD_ENGLISH = ("Physical attacks", "Energy", "Fire or heat", "Cold", "Electricity", "Radiation", "Light or laser",
                 "Toxins and poisons", "Disease", "Aging", "Blunt attacks", "Force attacks", "Corrosion or acid",
                 "Pressure or vacuum", "Mental attacks", "Magic")
DAMAGE_ENGLISH = ("Slugfest", "Edged", "Shooting", "Throwing Edged", "Throwing Blunt", "Energy", "Force", "Grappling",
                  "Charging")


@dataclass
class Guard:
    kind: str                                         # «protection» o «resistance»
    value: str                                        # el nivel («EX») o lo que escribas
    types: list[str] = field(default_factory=list)    # claves de `GUARD_TYPES`
    other: str = ""                                   # un tipo que no esté en la lista


@dataclass
class Element:
    name: str
    kind: str = "power"                    # «power», «talent» o «contact»: en qué apartado va si es tuyo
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
    stats: list[tuple[str, str]] = field(default_factory=list)   # las suyas, si las tiene: (dato, valor)
    forms: list[int] = field(default_factory=list)   # de qué formas del personaje es (su puesto); vacío: de todas
    guards: list[Guard] = field(default_factory=list)   # sus protecciones y resistencias
    gear: bool = False                     # un poder tuyo marcado como equipamiento
    level: str = ""                        # el nivel del poder u objeto
    material: str = ""                     # la resistencia de su material
    title: str = ""                        # en lo añadido a un bloque del libro, su nombre propio («Santuario II»)
    title_en: str = ""                     # y en inglés («Sanctuary II»); sin uno de los dos, vale el otro
    situation_en: str = ""                 # «cuándo se aplica», en inglés
    labels_en: dict[str, str] = field(default_factory=dict)   # datos tuyos en inglés: «Nivel (Mortales)» -> «Level (Mortals)»
    default_on: bool = False               # la mejora viene activada: lo que el personaje siempre lleva encima
    grant: str = ""                        # en un objeto, si es un poder que da («yes» o «no»; sin decirlo, ver `grants`)
    id: str = ""                           # para nombrarlo desde fuera sin que le afecte renombrarlo, traducirlo o moverlo

    @property
    def label(self) -> str:
        return self.situation or self.title or self.title_en or self.name

    @property
    def section(self) -> str:
        """El apartado de la ficha en el que va."""
        for kind, title in (("talent", "Talents"), ("contact", "Contacts")):
            if self.kind == kind or self.block.startswith(f"{title}/"):
                return title
        return "Powers"

    @property
    def switch(self) -> tuple[str, str]:
        """Lo que se activa con un interruptor: los de un mismo sitio y situación van a la vez."""
        return self.block, self.label

    @property
    def boosts(self) -> bool:
        return bool(any(self.mods.values()) or self.health is not None or self.karma is not None)


def damage_key(text: str, names: Sequence[str] = ()) -> str:
    """La clave de un tipo de daño del juego, su nombre en inglés: de la propia clave, de su nombre en `names` (en el
    mismo orden) o de como se guardaba antes, «Disparo (Shooting)». Lo que no es de la lista, como está."""
    said = text.strip().casefold()
    for key, name in zip(DAMAGE_ENGLISH, names or DAMAGE_ENGLISH, strict=False):
        if said in (key.casefold(), name.casefold()) or said.endswith(f"({key.casefold()})"):
            return key
    return text


def in_view(element: Element, original: bool) -> Element:
    """El elemento como se lee con una bandera u otra: su nombre propio y, en inglés, su tipo de daño y lo que hayas
    escrito en inglés."""
    if original:
        return replace(element, title=element.title_en or element.title, damage_type=damage_key(element.damage_type),
                       situation=element.situation_en or element.situation,
                       stats=[(element.labels_en.get(label, label), value) for label, value in element.stats])
    return replace(element, title=element.title or element.title_en)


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
        found = Element(**{key: value for key, value in data.items() if key in known})
        found.mods = {letter: int(steps) for letter, steps in found.mods.items() if letter in ABILITIES and steps}
        for name in ("health", "karma"):
            value = getattr(found, name)
            setattr(found, name, None if value is None else int(value))
        for name in ("name", "kind", "situation", "damage", "damage_type", "reach", "ammo", "block", "text", "level",
                     "material", "title",
                     "title_en", "situation_en", "grant", "id"):
            setattr(found, name, str(getattr(found, name)))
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
        found.guards = [guard for row in found.guards if (guard := _guard(row)) is not None]
    except (TypeError, ValueError, AttributeError):
        return None
    return found


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def needs_id(element: Element) -> bool:
    """Si es de lo que necesita identificador interno: lo tuyo (sin bloque), lo añadido con nombre propio, o lo que
    marcas explícitamente como un poder que otorga un objeto. Un dato suelto sin nombre ni otorgamiento no lo necesita."""
    return not element.block or bool(element.title or element.title_en) or element.grant == "yes"


def assign_ids(elements: Sequence[Element]) -> tuple[list[Element], int]:
    """Los mismos elementos, con identificador interno los que lo necesiten y no lo tengan ya. (lista, cuántos ha
    dado de nuevo)."""
    given = [replace(element, id=new_id()) if needs_id(element) and not element.id else element
             for element in elements]
    return given, sum(1 for before, after in zip(elements, given, strict=True) if before.id != after.id)


def _guard(data) -> Guard | None:
    kind = data.get("kind")
    if kind not in GUARD_KINDS:
        return None
    return Guard(kind, str(data.get("value", "")), [key for key in data.get("types", []) if key in GUARD_TYPES],
                 str(data.get("other", "")))


def ranked(value: str) -> Stat | None:
    """«EX», «ex 20» o «CL1000 (1000)»: el nivel y su cifra. None si no se dice el nivel, y se enseña como está escrito:
    una cifra suelta («10» puntos de daño, 14 rondas) es una cantidad, aunque coincida con la de un nivel."""
    text = value.strip()
    found = re.fullmatch(r"(CL\s?\d{4}|[A-Za-z]{2,3})\s*\(?\s*(\d*)\s*\)?", text, re.IGNORECASE)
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
