"""Los datos personales de cada forma (sin interfaz). La tabla del libro es la de todas; de cada forma solo se guarda lo
que cambias en ella: {dato (rótulo del libro): {«en»: …, «es»: …}}."""
from collections.abc import Sequence

from . import glossary

NOTHING = "—"   # el dato no existe en esa forma


def shown(label: str, common: str, changed: dict | None, spanish: bool) -> str:
    """Lo que se ve de ese dato en una forma. `common`: el de la tabla del libro, ya en el idioma que se mira."""
    if not changed:
        return common
    english, written = changed.get("en", ""), changed.get("es", "")
    if not spanish:
        return english or written or common
    if written:
        return written
    return (glossary.resolved(label, english) or english) if english else common


def edited(before: dict, prefill: str, typed: str, common: str, language: str) -> dict:
    """Lo que queda guardado de un dato de una forma al editar su tabla en un idioma («en» o «es»). `prefill`: cómo
    venía la casilla; `common`: lo que queda en la tabla del libro."""
    text = typed or NOTHING
    if text == (prefill or NOTHING):   # sin tocar: sigue como estaba (y, si no tenía cambio, al libro)
        return before
    if text == (common or NOTHING):
        return {}
    found = {**before, language: text}
    if language == "en":
        found.pop("es", None)   # su traducción ya no vale
    return found


def pending(forms: dict) -> list[tuple[str, str, str]]:
    """Lo escrito en inglés para alguna forma que aún no tiene español: (forma, dato, texto)."""
    return [(form, label, value["en"]) for form, rows in forms.items() for label, value in rows.items()
            if value.get("en") not in (None, "", NOTHING) and not value.get("es")
            and not glossary.resolved(label, value["en"])]


def renumbered(forms: dict, origins: Sequence[int | None]) -> dict:
    """Cuando cambian las formas: `origins`, el puesto que tenía antes cada una de ahora (None si es nueva)."""
    return {str(now): forms[str(before)] for now, before in enumerate(origins) if str(before) in forms}


def clean(data) -> dict:
    """Lo que se entienda de lo guardado, que puede venir de un archivo de otro."""
    if not isinstance(data, dict):
        return {}
    found = {}
    for form, rows in data.items():
        if isinstance(rows, dict):
            kept = {str(label): {key: str(text) for key, text in value.items() if key in ("en", "es") and text}
                    for label, value in rows.items() if isinstance(value, dict)}
            if kept := {label: value for label, value in kept.items() if value}:
                found[str(form)] = kept
    return found
