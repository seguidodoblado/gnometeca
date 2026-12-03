"""Lo que se puede proponer para un poder leyendo su texto en inglés del libro (sin interfaz, sin red y sin modelos).
Prefiere quedarse corto: es una propuesta que revisas antes de guardar."""
import re
from dataclasses import dataclass, field

_RANKS = {"feeble": "FE", "poor": "PR", "typical": "TY", "good": "GD", "excellent": "EX", "remarkable": "RM",
          "incredible": "IN", "amazing": "AM", "monstrous": "MN", "unearthly": "UN", "shift x": "SHX",
          "shift y": "SHY", "shift z": "SHZ", "class 1000": "CL1000", "class 3000": "CL3000", "class 5000": "CL5000"}
# los niveles van con mayúscula en los libros: «good» en minúscula es la palabra corriente
_RANK = "(" + "|".join(name.title().replace("Shift ", "Shift[ -]") for name in _RANKS) + r")(?:\s*\(\d+\))?"
TYPES = ("blunt", "edged", "shooting", "throwing edged", "throwing blunt", "energy", "force", "grappling", "charging")
_TYPE = r"((?i:throwing edged|throwing blunt|edged throwing|blunt throwing|blunt|slugfest|edged|shooting|energy|force|grappling|charging))"
_NUMBERS = dict(zip(("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), range(1, 11),
                    strict=True))
_COUNT = r"(\d+|" + "|".join(_NUMBERS) + ")"
_ABILITIES = dict(zip(("Fighting", "Agility", "Strength", "Endurance", "Reason", "Intuition", "Psyche"), "FASERIP",
                      strict=True))


@dataclass
class Proposal:
    damage: str = ""               # «EX» si el libro dice el nivel; «5» si da los puntos
    burst: str = ""                # los puntos en ráfaga
    damage_type: int | None = None   # su puesto en `TYPES`
    reach: int | None = None       # en áreas
    ammo: int | None = None        # disparos
    protection: str = ""           # niveles
    resistance: str = ""
    material: str = ""
    level: str = ""                # el nivel del poder, cuando no se dice de qué
    mods: dict[str, int] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self != Proposal()


def _first(text: str, *patterns: str, flags: int = 0) -> re.Match | None:
    """Lo que antes aparezca en el texto de entre esas formas de decirlo."""
    found = [match for pattern in patterns if (match := re.search(pattern, text, flags))]
    return min(found, key=lambda match: match.start()) if found else None


def _word(match: re.Match | None) -> str:
    return next((part for part in match.groups() if part), "") if match else ""


def _count(match: re.Match | None) -> int | None:
    word = _word(match).lower()
    return None if not word else _NUMBERS.get(word) or int(word)


def _code(name: str) -> str:
    return _RANKS[name.lower().replace("-", " ")]


def _rank(text: str, what: str) -> str:
    """El nivel dicho junto a `what`: «Amazing protection», «protection of Amazing rank»."""
    found = _first(text, _RANK + r"(?:\s+(?i:material strength and|body|physical|edged|blunt|energy|force|throwing|shooting)){0,2}\s+(?i:" + what + ")",
                   r"(?i:" + what + r")(?:\s+(?:is|of))?\s+(?:up to\s+)?" + _RANK)
    return _code(_word(found)) if found else ""


def propose(english: str) -> Proposal:
    text = " ".join(english.split())
    found = Proposal()
    found.damage = _rank(text, "damage")
    if points := _first(text, r"(?i:\bdamage)[\s:]*(\d+)\b", r"\b(\d+)\s*(?i:points?\s+(?:of\s+)?damage)"):
        found.damage = _word(points)
    if burst := re.search(r"\(\s*(\d+)\s*(?:points?\s+)?(?:for|per|in|on)\s+(?:a\s+)?burst", text, re.IGNORECASE):
        found.burst = burst[1]
    kind = _first(text, _TYPE + r"\s+(?i:damage)\b", r"(?i:\bdamage\s+is)\s+" + _TYPE)
    if kind and not re.search(r"(?i:against|from|to)\s+(?:\w+\s+){0,3}$", text[:kind.start()]):   # protege de él
        word = kind[1].lower()
        word = {"slugfest": "blunt", "edged throwing": "throwing edged", "blunt throwing": "throwing blunt"}.get(word, word)
        found.damage_type = TYPES.index(word)
    found.reach = _count(_first(text, r"\brange[\s:]+(?:of\s+|is\s+)?" + _COUNT + r"\b",
                                r"\b" + _COUNT + r"[\s-]+area[\s-]+range\b", flags=re.IGNORECASE))
    found.ammo = _count(_first(text, r"\brounds?[\s:]+(\d+)\b", r"\b(\d+)\s+(?:rounds|shots|charges)\b", flags=re.IGNORECASE))
    found.protection = _rank(text, "protection") or _rank(text, "body armou?r")
    found.resistance = _rank(text, "resistance")
    found.material = _rank(text, "material strength")
    measured = found.damage or found.protection or found.resistance or found.material
    if not measured and (rank := re.search(r"\b" + _RANK, text)):
        found.level = _code(rank[1])
    for sentence in re.split(r"(?<=[.;])\s+", text):
        shifts = re.findall(r"([+\-–—])\s?(\d)\s?CS\b", sentence)
        if len(shifts) == 1 and "FEAT" not in sentence:   # en una tirada no cambia la característica
            sign, steps = shifts[0]
            for name, letter in _ABILITIES.items():
                if name in sentence:
                    found.mods[letter] = int(steps) if sign == "+" else -int(steps)
    return found
