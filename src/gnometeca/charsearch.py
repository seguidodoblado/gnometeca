"""Buscar un personaje por su nombre en lo que ya tienes: el índice de personajes de Universo Marvel guardado, tu Official
Handbook y tus libros del juego de rol (sin interfaz y sin red)."""
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .handbook import display_name, key
from .personajes import CharacterRef

MIN_LETTERS = 2
LIMIT = 40


@dataclass
class Found:
    name: str
    marvel: list[CharacterRef] = field(default_factory=list)   # sus fichas de Universo Marvel
    handbook: list[str] = field(default_factory=list)          # sus nombres en el índice de tu Handbook
    rpg: list[str] = field(default_factory=list)               # y en el de tus libros del juego de rol
    spanish: list[str] = field(default_factory=list)           # los nombres en español que le has puesto


def search(text: str, marvel: Sequence[CharacterRef] = (), handbook: Sequence[str] = (),
           rpg: Sequence[str] = (), limit: int = LIMIT,
           spanish: Mapping[str, Sequence[str]] | None = None) -> list[Found]:
    """Los personajes cuyo nombre contiene `text`, juntando en uno los que se llaman igual en varias fuentes (sin contar
    lo que va entre paréntesis ni «The»). Primero el que se llama así, luego los que empiezan y al final el resto."""
    wanted = key(text)
    known: dict[str, dict[str, None]] = {}   # nombre en inglés -> los tuyos, que valen para todas las fuentes
    for raw_name, names_ in (spanish or {}).items():
        for part in raw_name.split(" / "):
            known.setdefault(key(part), {}).update(dict.fromkeys(names_))
    if len(wanted) < MIN_LETTERS:
        return []
    found: dict[str, Found] = {}
    ranks: dict[str, int] = {}

    def add(raw: str, shown: str) -> Found | None:
        """`raw` es el nombre completo: se busca en cada uno de sus nombres («A / B») y también entre paréntesis."""
        parts = [part for part in raw.split(" / ") if key(part)]
        if not parts:
            return None
        keys = [key(piece) for part in parts for piece in (part, *re.findall(r"\(([^()]*)\)", part))]
        ident = key(parts[0])
        yours = list(known.get(ident, ()))
        keys += [key(name) for name in yours]
        ranked = [0 if name == wanted else 1 if name.startswith(wanted) else 2 for name in keys if wanted in name]
        if not ranked:
            return None
        ranks[ident] = min(ranked + [ranks.get(ident, 2)])
        return found.setdefault(ident, Found(shown, spanish=yours))

    for ref in marvel:
        if (hit := add(ref.name, re.sub(r"\s*\([^()]*\)", "", ref.name.split(" / ")[0]).strip() or ref.name)) and (
                ref.page not in {other.page for other in hit.marvel}):
            hit.marvel.append(ref)
    for names, where in ((handbook, "handbook"), (rpg, "rpg")):
        for name in names:
            if (hit := add(name, display_name(re.sub(r"\s*\([^()]*\)", "", name).strip() or name))) is not None and (
                    name not in getattr(hit, where)):
                getattr(hit, where).append(name)
    order = sorted(found, key=lambda ident: (ranks[ident], found[ident].name.lower()))
    return [found[ident] for ident in order[:limit]]
