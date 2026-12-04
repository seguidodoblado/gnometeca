"""Las versiones de un personaje: cada libro o actualización en que sale, con un rótulo corto «año · volumen o tema»
sacado del nombre del archivo (sin interfaz). El rótulo se puede cambiar; el nombre entero se ve al pasar el ratón."""
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

# los Gamer's Handbook no llevan el año en el nombre: por su código de catálogo
_CATALOG = {"6878": 1988, "6881": 1988, "6883": 1988, "6884": 1988, "6887": 1989, "6894": 1990, "6903": 1991,
            "6909": 1992}
_YEAR = re.compile(r"(?<!\d)(19[5-9]\d|20\d\d)(?!\d)")
_CODE = re.compile(r"TSR\s*(\d{4})", re.IGNORECASE)
_VOLUME = re.compile(r"(?<![a-z])(?:volume|volumen|vol\.?|v|tomo)\s*0*(\d{1,2})(?!\d)", re.IGNORECASE)
_UPDATE = re.compile(r"(?<![a-z])update(?![a-z])", re.IGNORECASE)
_NOISE = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|(?<![a-z])(?:reduced|the|official|handbook|marvel|universe|of|all[- ]new|"
                    r"ghotmu|ohotmu|tsr\s*\d{4}|mu\d)(?![a-z])", re.IGNORECASE)
TOPIC = 22      # letras del tema, para que la fila no se haga interminable


def year(path: str) -> int | None:
    name = Path(path).stem
    code = _CODE.search(name)
    if code and code[1] in _CATALOG:
        return _CATALOG[code[1]]
    found = _YEAR.search(name)
    return int(found[1]) if found else None


def _detail(name: str) -> str:
    if _UPDATE.search(name):
        return "Update"
    if found := _VOLUME.search(name):
        return f"Vol. {found[1]}"
    topic = " ".join(_YEAR.sub(" ", _NOISE.sub(" ", name.replace("_", " "))).split()).strip(" -–·.,")
    return topic if len(topic) <= TOPIC else topic[:TOPIC - 1].rstrip() + "…"


def label(path: str) -> str:
    name = Path(path).stem
    parts = [str(found)] if (found := year(path)) else []
    if detail := _detail(name):
        parts.append(detail)
    return " · ".join(parts) or name[:TOPIC]


def order(path: str) -> tuple:
    """De la más antigua a la más reciente; sin año, al final. Dentro de un año, volúmenes antes que actualizaciones."""
    name = Path(path).stem
    volume = _VOLUME.search(name)
    return (year(path) or 9999, bool(_UPDATE.search(name)), int(volume[1]) if volume else 99, name.lower())


def labels(found: Sequence[tuple[str, str]], custom: Mapping[str, str]) -> list[str]:
    """Un rótulo por (archivo, nombre de la ficha). `custom`: nombre de archivo -> el que le has puesto. Si salen
    fichas con nombres distintos (o dos del mismo libro), el nombre va detrás para distinguirlas; si aun así coinciden,
    un número."""
    shown = [custom.get(Path(path).name) or label(path) for path, _name in found]
    distinct = len({name for _path, name in found}) > 1
    repeated = {text for text in shown if shown.count(text) > 1}
    named = [f"{text} · {name}" if distinct or text in repeated else text
             for text, (_path, name) in zip(shown, found, strict=True)]
    # dos que ni así se distinguen (dos trajes del mismo personaje en un libro): numeradas, en su orden
    return [f"{text} ({named[:at + 1].count(text)})" if named.count(text) > 1 else text
            for at, text in enumerate(named)]
