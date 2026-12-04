"""Las unidades del alcance y de la munición (sin interfaz). Se guarda la unidad y no la palabra («area:3»,
«shot:20/clip», «rank:UN», «touch:»), así se lee en cada idioma; lo que no encaja se queda como lo escribiste."""
import re
from dataclasses import dataclass

from .i18n import _, ngettext, spanish_interface
from .rpgrecord import RANKS

REACH = ("area", "mile", "foot", "lightyear", "rank", "touch", "same_area", "sight", "interplanetary",
         "intergalactic", "unlimited")
AMMO = ("shot", "burst", "arrow", "bolt", "bullet", "shell", "pellet", "dart", "rocket", "grenade", "charge",
        "unlimited")
BARE = ("touch", "same_area", "sight", "interplanetary", "intergalactic", "unlimited")   # no llevan cantidad
_WORDS = {   # cómo se puede haber escrito cada una, en los dos idiomas
    "area": r"[aá]reas?", "mile": r"miles?|millas?", "foot": r"foot|feet|pies?",
    "lightyear": r"light[ -]?years?|años?[ -]luz", "shot": r"shots?|rounds?|disparos?", "burst": r"bursts?|r[aá]fagas?",
    "arrow": r"arrows?|flechas?", "bolt": r"bolts?|virotes?", "bullet": r"bullets?|balas?",
    "shell": r"shells?|cartuchos?", "pellet": r"pellets?|perdig[oó]n(?:es)?", "dart": r"darts?|dardos?",
    "rocket": r"rockets?|cohetes?", "grenade": r"grenades?|granadas?", "charge": r"charges?|cargas?",
    "touch": r"touch|al tacto|tacto|toque", "same_area": r"same area|(?:en la )?misma [aá]rea",
    "sight": r"line[ -]of[ -]sight|l[ií]nea de visi[oó]n", "interplanetary": r"interplanetar(?:y|io)",
    "intergalactic": r"intergal(?:actic|áctico)", "unlimited": r"unlimited|ilimitad[oa]"}
_MAGNITUDES = {"M": r"million|mill[oó]n(?:es)?", "B": r"billion|mil millones"}
_NUMBER = re.compile(r"(\d+(?:[.,]\d+)*)(?:\s*(mil millones|billion|million|mill[oó]n(?:es)?|[MB])(?![a-z]))?", re.IGNORECASE)
_CLIP = re.compile(r"\s*(?:/clip|por cargador|per clip)$", re.IGNORECASE)


@dataclass(frozen=True)
class Measure:
    kind: str              # de `REACH` o `AMMO`
    amount: str = ""       # «3», «2.5B»; en «rank», las siglas del nivel
    clip: bool = False     # por cargador


def amount(text: str) -> str | None:
    """«2,5 mil millones» -> «2.5B»; «20,000» o «20.000» -> «20000». None si no es una cantidad."""
    found = _NUMBER.fullmatch(text.strip())
    if not found:
        return None
    digits = found[1]
    if re.fullmatch(r"\d{1,3}(?:([.,])\d{3})(?:\1\d{3})*", digits) and not found[2]:
        digits = re.sub(r"[.,]", "", digits)
    elif len(re.findall(r"[.,]", digits)) > 1:
        return None
    size = found[2] or ""
    code = size.upper() if size.upper() in _MAGNITUDES else next(
        (code for code, words in _MAGNITUDES.items() if re.fullmatch(words, size, re.IGNORECASE)), "")
    return digits.replace(",", ".") + code


def parse(text: str, kinds: tuple) -> Measure | None:
    """Lo guardado, o lo escrito a mano antes de que hubiera unidades. None: es texto libre. `kinds`: `REACH` o `AMMO`."""
    text = text.strip()
    clip = bool(kinds == AMMO and _CLIP.search(text))
    if clip:
        text = _CLIP.sub("", text)
    kind, colon, rest = text.partition(":")
    if colon and kind in kinds:
        if kind == "rank":
            return Measure(kind, rest) if rest in RANKS else None
        if kind in BARE:
            return Measure(kind, "", clip) if not rest else None
        return Measure(kind, found, clip) if (found := amount(rest)) else None
    if "rank" in kinds and text in RANKS:
        return Measure("rank", text)
    for kind in kinds:
        if kind in BARE and re.fullmatch(_WORDS[kind], text, re.IGNORECASE):
            return Measure(kind, "", clip)
        said = kind in _WORDS and kind not in BARE and re.fullmatch(
            rf"(.+?)\s*(?:de\s+)?(?<![a-záéíóú])(?:{_WORDS[kind]})", text, re.IGNORECASE)
        if said and (found := amount(said[1])):
            return Measure(kind, found, clip)
    if found := amount(text):   # una cifra a secas: áreas o disparos
        return Measure(kinds[0], found, clip)
    return None


def encode(measure: Measure) -> str:
    return f"{measure.kind}:{measure.amount}" + ("/clip" if measure.clip else "")


def names() -> dict[str, str]:
    """El rótulo de cada unidad, para elegirla."""
    return {"area": _("Áreas"), "mile": _("Millas"), "foot": _("Pies"), "lightyear": _("Años luz"),
            "rank": _("Nivel de poder"), "touch": _("Al tacto"), "same_area": _("Misma área"),
            "sight": _("Línea de visión"), "interplanetary": _("Interplanetario"),
            "intergalactic": _("Intergaláctico"), "unlimited": _("Ilimitado"), "shot": _("Disparos"),
            "burst": _("Ráfagas"), "arrow": _("Flechas"), "bolt": _("Virotes"), "bullet": _("Balas"),
            "shell": _("Cartuchos"), "pellet": _("Perdigones"), "dart": _("Dardos"), "rocket": _("Cohetes"),
            "grenade": _("Granadas"), "charge": _("Cargas")}


def written(value: str) -> str:
    """La cantidad como se escribe en el idioma de la aplicación."""
    size = value[-1] if value[-1:] in _MAGNITUDES else ""
    digits = value[:-1] if size else value
    whole, dot, rest = digits.partition(".")
    spanish = spanish_interface()
    if len(whole) > 3:
        whole = f"{int(whole):,}".replace(",", "." if spanish else ",")
    said = whole + (("," if spanish else ".") + rest if dot else "")
    if size:
        said += " " + (_("millones") if size == "M" else _("mil millones"))
    return said


def shown(text: str, kinds: tuple, rank=str) -> str:
    """Como se lee; el texto libre, tal cual. `rank`: cómo se enseña un nivel por sus siglas."""
    measure = parse(text, kinds)
    if measure is None:
        return text
    if measure.kind == "rank":
        return rank(measure.amount)
    if measure.kind in BARE:
        said = names()[measure.kind]
    else:
        count = 1 if measure.amount == "1" else 2
        number = written(measure.amount)
        if measure.amount[-1:] in _MAGNITUDES and spanish_interface():
            number += " de"
        said = {
            "area": ngettext("{n} área", "{n} áreas", count), "mile": ngettext("{n} milla", "{n} millas", count),
            "foot": ngettext("{n} pie", "{n} pies", count),
            "lightyear": ngettext("{n} año luz", "{n} años luz", count),
            "shot": ngettext("{n} disparo", "{n} disparos", count),
            "burst": ngettext("{n} ráfaga", "{n} ráfagas", count),
            "arrow": ngettext("{n} flecha", "{n} flechas", count),
            "bolt": ngettext("{n} virote", "{n} virotes", count), "bullet": ngettext("{n} bala", "{n} balas", count),
            "shell": ngettext("{n} cartucho", "{n} cartuchos", count),
            "pellet": ngettext("{n} perdigón", "{n} perdigones", count),
            "dart": ngettext("{n} dardo", "{n} dardos", count),
            "rocket": ngettext("{n} cohete", "{n} cohetes", count),
            "grenade": ngettext("{n} granada", "{n} granadas", count),
            "charge": ngettext("{n} carga", "{n} cargas", count)}[measure.kind].format(n=number)
    return said + (" " + _("por cargador") if measure.clip else "")
