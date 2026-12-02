"""Los niveles en palabras de los Omnibus y Master Edition («Superhuman Class 100», «Godlike»): en qué escalón de su
escala cae un valor. Solo cuando dice un nivel y nada más: lo dudoso («Unrevealed, possibly…», varias formas, restos de
la lectura) se deja como texto."""
import re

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
