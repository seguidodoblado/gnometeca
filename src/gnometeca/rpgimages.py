"""Tus imágenes para las fichas del juego de rol (sin interfaz). Se guardan en `rpg-images/`, junto a `rpg.json`, y cada
ficha del índice apunta a las suyas: «personaje:forma» -> nombre del archivo.

El nombre sale del contenido, así que la misma imagen no se guarda dos veces, y solo se admiten nombres con esa forma:
lo que diga un índice ajeno nunca se usa como ruta."""
import hashlib
import io
import json
import re
from collections.abc import Iterable
from pathlib import Path

from PIL import Image, ImageOps

from .i18n import _

FOLDER = "rpg-images"
SIDE = 2000                       # el lado mayor: de sobra para verla en grande
QUALITY = 90                      # WebP: pesa unas seis veces menos que PNG y en un escaneo no se nota
MAX_BYTES = 40_000_000
_NAME = re.compile(r"[0-9a-f]{16}\.(webp|png|jpg)")   # png y jpg: las guardadas antes de pasar a WebP


class ImageError(Exception):
    """No se pudo usar la imagen."""


def valid(name: str) -> bool:
    return isinstance(name, str) and _NAME.fullmatch(name) is not None


def folder(index: Path) -> Path:
    return index.parent / FOLDER


def path(index: Path, name: str) -> Path | None:
    """La imagen `name`, si es un nombre válido y el archivo está."""
    if not valid(name):
        return None
    found = folder(index) / name
    return found if found.is_file() else None


def _encode(data: bytes, label: str) -> tuple[bytes, str]:
    try:
        with Image.open(io.BytesIO(data)) as opened:
            opened.load()
            image = ImageOps.exif_transpose(opened)
            transparent = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
            image = image.convert("RGBA" if transparent else "RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise ImageError(_("«{image}» no es una imagen válida.").format(image=label)) from error
    image.thumbnail((SIDE, SIDE))
    return _webp(image), "webp"


def _webp(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    # `exact`: bajo lo transparente se conservan los colores, y al retocarla se puede recuperar
    image.save(buffer, "WEBP", quality=QUALITY, method=6, exact=True)
    return buffer.getvalue()


def _name(data: bytes, suffix: str = "webp") -> str:
    return f"{hashlib.sha256(data).hexdigest()[:16]}.{suffix}"


def add(index: Path, source: Path) -> str:
    """Guarda una copia de `source` (reducida si es enorme; tu archivo no se toca) y devuelve su nombre."""
    try:
        if source.stat().st_size > MAX_BYTES:
            raise ImageError(_("«{image}» no es una imagen válida.").format(image=source.name))
        data = source.read_bytes()
    except OSError as error:
        raise ImageError(_("«{image}» no es una imagen válida.").format(image=source.name)) from error
    encoded, suffix = _encode(data, source.name)
    name = _name(encoded, suffix)
    store(index, name, encoded)
    return name


def add_image(index: Path, image: Image.Image, label: str = "extracción") -> str:
    """Guarda una imagen que sale de la propia aplicación (un recorte de tus páginas, por ejemplo), con su transparencia
    si la tiene, y devuelve su nombre."""
    raw = io.BytesIO()
    image.save(raw, "PNG")
    encoded, suffix = _encode(raw.getvalue(), label)
    name = _name(encoded, suffix)
    store(index, name, encoded)
    return name


def store(index: Path, name: str, data: bytes) -> None:
    target = folder(index) / name
    if target.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    draft = target.with_suffix(".tmp")
    draft.write_bytes(data)
    draft.replace(target)


def checked(name: str, data: bytes) -> bool:
    """Si lo que llega de fuera es de verdad esa imagen: nombre válido, su contenido y que se pueda abrir."""
    if not valid(name) or len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest()[:16] != name[:16]:
        return False
    try:
        with Image.open(io.BytesIO(data)) as opened:
            opened.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False
    return True


def referenced(index: Path, others: Iterable[Path] = ()) -> set[str] | None:
    """Los nombres de imagen que menciona el índice `index` (y los `others` que existan). None si no se puede saber
    (falta el índice o alguno no se entiende): entonces ninguna imagen se puede dar por sobrante."""
    found: set[str] = set()
    for at, source in enumerate((index, *others)):
        try:
            text = source.read_text(encoding="utf-8")
            json.loads(text)
        except FileNotFoundError:
            if at == 0:
                return None
            continue
        except (OSError, ValueError):
            return None
        found.update(match.group(0) for match in _NAME.finditer(text))
    return found


def unused(index: Path, others: Iterable[Path] = ()) -> list[Path] | None:
    """Las imágenes guardadas que ya no usa ninguna ficha (None si no se puede saber)."""
    used = referenced(index, others)
    if used is None:
        return None
    return [found for found in sorted(folder(index).glob("*"))
            if valid(found.name) and found.name not in used and found.is_file()]


def older(index: Path, others: Iterable[Path] = ()) -> list[Path]:
    """Las imágenes en uso que siguen en PNG o JPEG."""
    used = referenced(index, others) or set()
    return [found for name in sorted(used) if not name.endswith(".webp") and (found := path(index, name)) is not None]


def to_webp(index: Path, others: Iterable[Path] = ()) -> tuple[int, int]:
    """Pasa a WebP las imágenes en uso que aún no lo están, si así pesan menos, y apunta las fichas a las nuevas. Las
    originales no se borran (quedan sin usar) y de cada índice se guarda antes una copia. (cuántas, bytes de menos)."""
    changes, saved = {}, 0
    for found in older(index, others):
        try:
            with Image.open(found) as opened:
                opened.load()
                image = opened.convert("RGBA" if opened.mode in ("RGBA", "LA", "PA", "P") else "RGB")
            data = _webp(image)
            before = found.stat().st_size
            if len(data) >= before:
                continue
            name = _name(data)
            store(index, name, data)
        except (OSError, ValueError, Image.DecompressionBombError):
            continue   # esa se queda como está
        changes[found.name] = name
        saved += before - len(data)
    if changes:
        for source in (index, *others):
            if not source.is_file():
                continue
            text = source.read_text(encoding="utf-8")
            new = _NAME.sub(lambda match: changes.get(match.group(0), match.group(0)), text)
            if new != text:
                source.with_name(source.name + ".antes-de-webp").write_text(text, encoding="utf-8")
                draft = source.with_name(source.name + ".tmp")
                draft.write_text(new, encoding="utf-8")
                draft.replace(source)
    return len(changes), saved


def slot(member: int, form: int) -> str:
    return f"{member}:{form}"


def choose(images: dict[str, str], member: int, form: int) -> str:
    """La de esa forma; si no tiene, la principal del personaje (la de su primera forma)."""
    return images.get(slot(member, form)) or images.get(slot(member, 0)) or ""
