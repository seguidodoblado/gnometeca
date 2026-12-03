"""Google Imágenes, navegado por ti: la dirección de la búsqueda y la descarga de la única imagen que elijas (sin
interfaz). No se leen ni se recorren sus resultados."""
import base64
import binascii
import hashlib
import io
import urllib.parse
import urllib.request
from pathlib import Path

from .i18n import _

SEARCH = "https://www.google.com/search"
MAX_BYTES = 20 * 1024 * 1024
AGENT = "Mozilla/5.0 (X11; Linux x86_64) Gnometeca"
_KINDS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".png", "BMP": ".png"}


class ImageSearchError(Exception):
    """La imagen elegida no se pudo traer."""


def search_url(query: str) -> str:
    return SEARCH + "?" + urllib.parse.urlencode({"udm": "2", "q": query.strip()})


def _read(uri: str, opener) -> bytes:
    if uri.startswith("data:"):   # las miniaturas vienen dentro de la propia página
        head, comma, body = uri.partition(",")
        if not comma or not head.startswith("data:image/") or ";base64" not in head:
            raise ImageSearchError(_("Eso no es una imagen que se pueda guardar."))
        if len(body) > MAX_BYTES * 4 // 3:
            raise ImageSearchError(_("La imagen es demasiado grande."))
        return base64.b64decode(urllib.parse.unquote(body), validate=False)
    if urllib.parse.urlsplit(uri).scheme not in ("http", "https"):
        raise ImageSearchError(_("Eso no es una imagen que se pueda guardar."))
    request = urllib.request.Request(uri, headers={"User-Agent": AGENT, "Accept": "image/*"})
    with opener(request, timeout=30) as answer:
        data = answer.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ImageSearchError(_("La imagen es demasiado grande."))
    return data


def fetch(uri: str, folder: Path, opener=urllib.request.urlopen) -> Path:
    """Trae la imagen de `uri` a `folder` y devuelve su ruta, tras comprobar que de verdad es una imagen."""
    try:
        data = _read(uri, opener)
        from PIL import Image
        with Image.open(io.BytesIO(data)) as opened:
            ending = _KINDS.get(opened.format or "")
            if ending is None:
                raise ImageSearchError(_("Ese formato de imagen no se admite."))
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / (hashlib.sha256(data).hexdigest()[:16] + ending)
            if opened.format in ("GIF", "BMP"):
                opened.convert("RGBA").save(target, "PNG")
            else:
                opened.verify()
                target.write_bytes(data)
    except (OSError, ValueError, binascii.Error, SyntaxError) as error:
        raise ImageSearchError(_("No se pudo traer la imagen: {error}").format(error=error)) from error
    return target
