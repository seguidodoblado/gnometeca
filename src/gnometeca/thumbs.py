"""Las miniaturas de las páginas de tus fichas, guardadas para no volver a dibujarlas del PDF cada vez (sin interfaz).

Son caché: pesan unos pocos KB cada una, no entran en las copias de seguridad y se pueden borrar cuando se quiera. Si el
libro cambia (tamaño o fecha), se dibuja otra."""
import hashlib
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from PIL import Image


def _target(folder: Path, path: str, page: int, room: tuple[int, int]) -> Path | None:
    try:
        status = Path(path).stat()
    except OSError:
        return None
    key = f"{path}|{status.st_size}|{status.st_mtime_ns}|{page}|{room[0]}x{room[1]}"
    return folder / f"{hashlib.sha256(key.encode()).hexdigest()[:24]}.jpg"


def get(folder: Path, path: str, page: int, room: tuple[int, int],
        render: Callable[[str, int], Image.Image | None]) -> Image.Image | None:
    """La miniatura de esa página, reducida para caber en `room`. `render` dibuja la página cuando no está guardada;
    None si no se puede. Un fallo de la caché nunca impide verla."""
    target = _target(folder, path, page, room)
    if target is not None:
        with suppress(OSError, ValueError), Image.open(target) as saved:
            return saved.convert("RGB")
    image = render(path, page)
    if image is None:
        return None
    image = image.convert("RGB")
    image.thumbnail(room)
    if target is not None:
        with suppress(OSError, ValueError):
            target.parent.mkdir(parents=True, exist_ok=True)
            draft = target.with_suffix(".tmp")
            image.save(draft, "JPEG", quality=90)
            draft.replace(target)
    return image
