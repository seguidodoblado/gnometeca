"""Las relaciones de apariciones de los Handbooks («HULK #194-196 (…); HULK #270 (…); …») partidas en una por entrada,
para leerlas sin perderse (sin interfaz). La señal es un «;» seguido de un título con su número de cómic."""
import re

_NUMBER = r"#\s?\d+(?:\s?[-–]\s?#?\d+)?"
_UPPER = "A-ZÁÉÍÓÚÜÑ"
# tras un «;»: el título (aunque la traducción lo haya dejado en minúsculas) y su número, sin paréntesis de por medio
_NEXT = re.compile(rf";\s*(?:(?:y|and)\s+)?(?=[{_UPPER}0-9][^;()#]{{0,60}}?{_NUMBER})")
_ENTRY = re.compile(rf"([^;()#]{{1,60}}?{_NUMBER})\s*(.*)", re.DOTALL)
# la primera no tiene «;» delante y puede venir detrás de una frase: se reconoce por el título en mayúsculas
_FIRST = re.compile(rf"(?<![\w-])(?:[{_UPPER}0-9][{_UPPER}0-9'’&:.,!?/\-]*\s+)*[{_UPPER}][{_UPPER}0-9'’&:.,!?/\-]*\s+"
                    rf"(?:(?:VOL|Vol)\.\s*\d+\s*)?{_NUMBER}")


def split(text: str) -> tuple[str, list[tuple[str, str]]] | None:
    """(lo que va antes, [(título y número, lo que dice)]). None si no hay ningún «;» seguido de un cómic. No se pierde
    ni se cambia ninguna palabra."""
    head, *rest = [part.strip() for part in _NEXT.split(text)]
    if not rest:
        return None
    entries = [(found[1].strip(), found[2].strip()) for found in map(_ENTRY.match, rest) if found]
    if first := _FIRST.search(head):
        return head[:first.start()].strip(), [(first[0], head[first.end():].strip()), *entries]
    return head, entries
