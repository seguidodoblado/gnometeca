"""Portadas sintéticas para las pruebas (las de lógica y las de la interfaz)."""
import io
import random

from PIL import Image, ImageDraw


def make_cover(seed: int, size=(600, 900)) -> Image.Image:
    """Portada sintética: fondo degradado con formas y bloques de color aleatorios pero fijos."""
    rng = random.Random(seed)
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    top, bottom = [tuple(rng.randrange(256) for _ in range(3)) for _ in range(2)]
    for y in range(size[1]):
        t = y / size[1]
        draw.line([(0, y), (size[0], y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    for _ in range(12):
        x, y = rng.randrange(size[0] - 50), rng.randrange(size[1] - 50)
        w, h = rng.randrange(40, 300), rng.randrange(40, 300)
        draw.rectangle([x, y, x + w, y + h], fill=tuple(rng.randrange(256) for _ in range(3)))
    return image


def jpeg(image: Image.Image, quality=60) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()
