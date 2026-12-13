"""Dónde se nombra un nivel de poder en la descripción de un poder, en inglés o en español (sin interfaz).

Muchas son palabras corrientes («bueno», «normal»): en un texto traducido solo cuentan si el original nombra ese nivel
o si van junto a «rango», «intensidad», «material» y similares."""
import colorsys
import re

# los nombres de nivel tal como vienen en los libros, en inglés: de aquí sale su sigla
_RANKS = {"feeble": "FE", "poor": "PR", "typical": "TY", "good": "GD", "excellent": "EX", "remarkable": "RM",
          "incredible": "IN", "amazing": "AM", "monstrous": "MN", "unearthly": "UN", "shift x": "SHX",
          "shift y": "SHY", "shift z": "SHZ", "class 1000": "CL1000", "class 3000": "CL3000", "class 5000": "CL5000",
          "beyond": "BY"}
# lo que significa casi siempre un nivel y lo que también se dice de cualquier cosa
_SPANISH = {"FE": r"endebles?", "MN": r"monstruos[oa]s?", "UN": r"sobrenatural(?:es)?|ultraterren[oa]s?",
            "AM": r"asombros[oa]s?", "IN": r"incre[ií]bles?", "RM": r"notables?", "EX": r"excelentes?"}
_COMMON = {"FE": r"d[ée]bil(?:es)?|floj[oa]s?", "PR": r"pobres?|deficientes?", "TY": r"t[íi]pic[oa]s?|normal(?:es)?",
           "GD": r"buen[oa]s?|buen", "RM": r"extraordinari[oa]s?|destacables?", "AM": r"sorprendentes?|impresionantes?",
           # «más allá» es una frase corriente: solo cuenta si el original ya decía «Beyond», o junto a «rango»/«nivel»
           "BY": r"m[áa]s all[áa]"}
_SHIFT = r"(?:shift|cambio|turno|desplazamiento|divino)[ -]?"
_CLASS = r"(?:class|clase|c[óo]smico|CL)[ -]?"
_CONTEXT = r"(?:rango|nivel|intensidad|material)(?:\s+(?:de|es|era))?\s+$"
_AFTER = r"^\s+(?:rango|nivel|intensidad|material)\b"
_BOOK = "|".join(name.title() for name in _RANKS if " " not in name)


def _numbered() -> list[tuple[str, str]]:
    found = [("SH0", rf"{_SHIFT}0")]
    found += [(f"SH{letter}", rf"{_SHIFT}{letter}") for letter in "XYZ"]
    found += [(f"CL{number}", rf"{_CLASS}{number[0]}\.?{number[1:]}") for number in ("1000", "3000", "5000")]
    return found


def written(word: str, code: str, in_spanish: bool) -> str:
    """Cómo se escribe al destacarlo: con mayúscula inicial y, en español, los Shift como «Divino» y los Class como
    «Cósmico». En inglés, como venga."""
    if not in_spanish:
        return word
    if code == "SH0":   # «Nulo», no «Divino»: es el extremo de abajo, no de la escala divina (issue #45 revisado)
        return "Nulo"
    if code.startswith("SH"):
        return f"Divino {code[-1]}"
    if code.startswith("CL"):
        return f"Cósmico {code[2:]}"
    return word[:1].upper() + word[1:].lower()


_DARK_BACKGROUND = 0x24 / 255   # gris del fondo de la ventana en modo oscuro (sRGB, los tres canales iguales)
_MIN_CONTRAST = 4.5             # WCAG AA para texto normal


def _channel(part: float) -> float:
    return part / 12.92 if part <= 0.03928 else ((part + 0.055) / 1.055) ** 2.4


def _luminance(r: float, g: float, b: float) -> float:
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def _contrast(one: float, other: float) -> float:
    one, other = max(one, other), min(one, other)
    return (one + 0.05) / (other + 0.05)


_DARK_BACKGROUND_LUMINANCE = _luminance(_DARK_BACKGROUND, _DARK_BACKGROUND, _DARK_BACKGROUND)


def readable(color: str, dark: bool) -> str:
    """El color de un nivel para usarlo de letra: con el contraste justo para leerse (aclarado sobre fondo oscuro,
    oscurecido sobre claro), sin aclarar de más uno que ya se lee bien (un rojo oscuro no debe acabar rosa)."""
    hue, light, saturation = colorsys.rgb_to_hls(*(int(color[at:at + 2], 16) / 255 for at in (1, 3, 5)))
    if not dark:
        light = min(light, 0.36)
    elif _contrast(_luminance(*colorsys.hls_to_rgb(hue, light, saturation)), _DARK_BACKGROUND_LUMINANCE
                   ) < _MIN_CONTRAST:
        lo, hi = light, 1.0   # el mínimo que alcanza el contraste, no un aclarado fijo para todos
        for _ in range(20):
            mid = (lo + hi) / 2
            luminance = _luminance(*colorsys.hls_to_rgb(hue, mid, saturation))
            if _contrast(luminance, _DARK_BACKGROUND_LUMINANCE) >= _MIN_CONTRAST:
                hi = mid
            else:
                lo = mid
        light = hi
    return "#" + "".join(f"{round(part * 255):02x}" for part in colorsys.hls_to_rgb(hue, light, saturation))


def english(text: str) -> list[tuple[int, int, str]]:
    """En un texto en inglés, donde van con mayúscula como en los libros. (desde, hasta, nivel)."""
    found = [(m.start(), m.end(), _RANKS[m[0].lower()]) for m in re.finditer(rf"\b(?:{_BOOK})\b", text)]
    for code, pattern in _numbered():
        found += [(m.start(), m.end(), code) for m in re.finditer(rf"\b(?i:{pattern})\b", text)]
    return sorted(found)


def spanish(text: str, original: str = "") -> list[tuple[int, int, str]]:
    """En un texto en español; `original`, el inglés del que sale, si lo hay."""
    said = {code for _start, _end, code in english(original)}
    found = []
    for code, pattern in _numbered():
        found += [(m.start(), m.end(), code) for m in re.finditer(rf"(?i)\b(?:{pattern})\b", text)]
    for words, common in ((_SPANISH, False), (_COMMON, True)):
        for code, pattern in words.items():
            for m in re.finditer(rf"(?i)\b(?:{pattern})\b", text):
                near = re.search(rf"(?i){_CONTEXT}", text[:m.start()]) or re.search(rf"(?i){_AFTER}", text[m.end():])
                if near or (code in said if original else not common):
                    found.append((m.start(), m.end(), code))
    return sorted(found)
