"""Los niveles en palabras de los Omnibus y Master Edition («Superhuman Class 100», «Godlike»): en qué escalón de su
escala cae un valor. Solo cuando dice un nivel y nada más: lo dudoso («Unrevealed, possibly…», varias formas, restos de
la lectura) se deja como texto."""
import re
from dataclasses import dataclass

_BODY = ("below normal", "normal", "athlete", "peak human", "enhanced human", "superhuman", "metahuman")
_MOVES = ("subsonic", "speed of sound", "supersonic", "orbital velocity", "escape velocity", "sub-light speed",
          "light speed", "warp speed")

SCALES = {
    "intelligence": ("non-sentient", "learning impaired", "below normal", "normal", "above normal", "gifted", "genius",
                     "extraordinary genius", "superhuman", "immeasurable"),
    "strength": ("below normal", "normal", "athlete", "peak human", "enhanced human", "superhuman class 10",
                 "superhuman class 25", "superhuman class 50", "superhuman class 75", "superhuman class 90",
                 "superhuman class 100", "incalculable"),
    "speed": ("below normal", "normal", "athlete", "peak human", "enhanced human", "superhuman", *_MOVES),
    "flight": ("hover only", "directed hovering", "natural winged", "artificial winged", *_MOVES),
    "stamina": (*_BODY, "demi-godlike", "godlike", "immeasurable"),
    "durability": (*_BODY, "demi-godlike", "godlike", "totally indestructible"),
    "agility": _BODY,
    "reflexes": _BODY,
}
LABELS = {"Intelligence": "intelligence", "Strength": "strength", "Speed": "speed", "Flight speed": "flight",
          "Air speed": "flight", "Stamina": "stamina", "Durability": "durability", "Agility": "agility",
          "Reflexes": "reflexes"}
# los de velocidad se escriben con y sin la coletilla
_ALIASES = {"orbital": "orbital velocity", "escape": "escape velocity", "sub-light": "sub-light speed",
            "light": "light speed", "warp": "warp speed"}
_REGENERATIVE = re.compile(r" ?(\(r\)|\(regenerative\)|regenerative)$")


def read(label: str, value: str) -> tuple[str, int, bool] | None:
    """(escala, escalón desde 0, si además se regenera), o None si el valor no es un nivel limpio de esa etiqueta."""
    scale = LABELS.get(label)
    if scale is None:
        return None
    word = " ".join(value.lower().split()).rstrip(".")
    regenerates = scale == "durability" and bool(_REGENERATIVE.search(word))
    if regenerates:
        word = _REGENERATIVE.sub("", word)
    steps = SCALES[scale]
    if word not in steps:
        word = _ALIASES.get(word, word)
    return (scale, steps.index(word), regenerates) if word in steps else None


def chosen_step(label: str, picked: int | None) -> tuple[str, int] | None:
    """(escala, escalón) de lo que elegiste para esa etiqueta, o None si no tiene escala o el escalón no cabe en ella."""
    scale = LABELS.get(label)
    if scale is None or picked is None or not 0 <= picked < len(SCALES[scale]):
        return None
    return scale, picked


_UNKNOWN = ("unrevealed", "unknown")
_GUESS = re.compile(r"^(?:(?:unrevealed|unknown),? )?(?:possibly|presumably|potentially|probably) (.+?)(?: \([^()]*\))?$")
# «(normal) Athlete, (under full moon) Enhanced human»; lo normal puede ir sin paréntesis delante
_PART = re.compile(r"\s*(?:\(([^()]+)\))?\s*([^(),;]+)")


@dataclass(frozen=True)
class Level:
    scale: str
    step: int | None = None          # el normal; None si no se sabe
    regenerates: bool = False
    variants: tuple[tuple[str, int], ...] = ()   # (situación, escalón)
    unknown: bool = False            # el libro no lo revela
    guess: bool = False              # `step` es solo una suposición del libro


def _variants(label: str, value: str) -> Level | None:
    parts, at = [], 0
    while at < len(value):
        found = _PART.match(value, at)
        if not found or not (level := read(label, found[2])):
            return None
        parts.append(((found[1] or "").strip(), level))
        at = found.end()
        if at < len(value):
            if value[at] not in ",;":
                return None
            at += 1
    if len(parts) < 2:
        return None
    normal = [at for at, (name, _level) in enumerate(parts) if name.lower() in ("", "normal")]
    if len(normal) != 1 or any(not name for number, (name, _level) in enumerate(parts) if number != normal[0]):
        return None
    scale, step, regenerates = parts[normal[0]][1]
    return Level(scale, step, regenerates, tuple((name, level[1]) for number, (name, level) in enumerate(parts)
                                                 if number != normal[0]))


def parse(label: str, value: str) -> Level | None:
    """Todo lo que se puede dibujar de un valor: un nivel, sus variantes según la situación, o que no se revela."""
    scale = LABELS.get(label)
    if scale is None:
        return None
    if found := read(label, value):
        return Level(*found)
    plain = " ".join(value.split()).rstrip(".")
    if plain.lower() in _UNKNOWN:
        return Level(scale, unknown=True)
    if (guessed := _GUESS.match(plain.lower())) and (found := read(label, guessed[1])):
        return Level(scale, found[1], found[2], guess=True)
    return _variants(label, plain)


def situations(value: str, count: int) -> list[str]:
    """Los nombres entre paréntesis de las variantes de `value` (el valor ya traducido), sin el de lo normal; vacío si
    no salen tantos como `count`."""
    found = [name.strip() for name in re.findall(r"\(([^()]+)\)", value) if name.strip().lower() != "normal"]
    return found if len(found) == count else []
