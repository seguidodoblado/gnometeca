"""Cambiar una palabra o un nombre por otro en un texto (sin interfaz)."""
import re


def replace(text: str, old: str, new: str) -> tuple[str, int]:
    """Solo palabras enteras, sin distinguir mayúsculas; donde estaba todo en mayúsculas, sigue así. (texto, cuántas)."""
    old = old.strip()
    if not old:
        return text, 0

    def put(found: re.Match) -> str:
        return new.upper() if found[0].isupper() and len(found[0]) > 1 else new
    return re.subn(rf"(?<!\w){re.escape(old)}(?!\w)", put, text, flags=re.IGNORECASE)
