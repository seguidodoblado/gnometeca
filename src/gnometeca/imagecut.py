"""Recortar una figura de una página y quitarle el fondo (sin interfaz).

Quitar el fondo no es borrar todo el blanco, que dejaría también sin traje y sin piel a una figura de línea: es borrar
el color del papel **que se conecta con el borde del recorte**. Lo que queda dentro del contorno, aunque sea del mismo
color que el papel, se conserva. Para que una línea con algún hueco no deje escapar el borrado hacia dentro, antes de
buscar el fondo se engruesa un poco la tinta, y después se deshace ese engrosado para no comer el contorno."""
from collections.abc import Sequence

import numpy as np
from PIL import Image, ImageFilter

TOLERANCE = 40      # cuánto puede alejarse un color del papel y seguir siendo fondo (0 a 255)
MAX_TOLERANCE = 120
MIN_SIDE = 12       # un recorte más pequeño que esto (en píxeles) no es una figura


def clamp_box(box: Sequence[float]) -> tuple[float, float, float, float]:
    """Una caja en fracciones de la página (x0, y0, x1, y1), ordenada y dentro de ella."""
    x0, y0, x1, y1 = (min(max(float(value), 0.0), 1.0) for value in box)
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def pixels(box: Sequence[float], size: tuple[int, int]) -> tuple[int, int, int, int]:
    """La caja, en píxeles de una imagen de ese tamaño: (x, y, ancho, alto)."""
    x0, y0, x1, y1 = clamp_box(box)
    left, top = round(x0 * size[0]), round(y0 * size[1])
    return left, top, max(1, round(x1 * size[0]) - left), max(1, round(y1 * size[1]) - top)


def big_enough(box: Sequence[float], size: tuple[int, int]) -> bool:
    return min(pixels(box, size)[2:]) >= MIN_SIDE


def cut(image: Image.Image, box: Sequence[float]) -> Image.Image:
    """Lo que hay dentro de la caja (fracciones de la página)."""
    left, top, wide, tall = pixels(box, image.size)
    return image.crop((left, top, left + wide, top + tall))


def paper_color(image: Image.Image) -> np.ndarray:
    """El color del papel: el que más hay en el borde del recorte (la mediana de sus píxeles)."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    return np.median(border, axis=0)


def _reached(candidate: np.ndarray) -> np.ndarray:
    """Los píxeles candidatos a fondo que se conectan con el borde (de arriba, abajo, izquierda o derecha)."""
    tall, wide = candidate.shape
    flat = bytearray(candidate.astype(np.uint8).tobytes())   # 1: candidato; 2: ya alcanzado
    stack = []
    for at in [*range(wide), *range((tall - 1) * wide, tall * wide), *range(0, tall * wide, wide),
               *range(wide - 1, tall * wide, wide)]:
        if flat[at] == 1:
            flat[at] = 2
            stack.append(at)
    last = tall * wide
    while stack:
        at = stack.pop()
        column = at % wide
        for near, allowed in ((at - 1, column > 0), (at + 1, column < wide - 1), (at - wide, at >= wide),
                              (at + wide, at + wide < last)):
            if allowed and flat[near] == 1:
                flat[near] = 2
                stack.append(near)
    return np.frombuffer(bytes(flat), dtype=np.uint8).reshape(tall, wide) == 2


def _filter(mask: np.ndarray, kind, size: int) -> np.ndarray:
    return np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).filter(kind(size))) > 127


def remove_background(image: Image.Image, tolerance: int = TOLERANCE, close: int = 2) -> Image.Image:
    """La imagen con el fondo transparente. `close`: píxeles que se engruesa la tinta para tapar huecos del contorno
    (0, sin cerrar nada); con un contorno muy abierto, subirlo."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    ink = np.abs(rgb - paper_color(image)).max(axis=2) > tolerance   # lo que no es papel
    thick = _filter(ink, ImageFilter.MaxFilter, 2 * close + 1) if close else ink
    outside = _reached(~thick)
    keep = ~outside
    if close:   # se deshace el engrosado, para que el borrado no se quede lejos del contorno
        keep = _filter(keep, ImageFilter.MinFilter, 2 * close + 1)
    keep |= ink   # y nunca se pierde un trazo
    alpha = Image.fromarray(keep.astype(np.uint8) * 255).filter(ImageFilter.GaussianBlur(0.7))   # borde suave
    result = image.convert("RGBA")
    result.putalpha(alpha)
    return result


def trim(image: Image.Image, margin: int = 2) -> Image.Image:
    """Recortada al contenido (lo que no es transparente), con un pequeño margen."""
    box = image.getchannel("A").point(lambda value: 255 if value > 16 else 0).getbbox()
    if box is None:
        return image
    left, top, right, bottom = box
    return image.crop((max(left - margin, 0), max(top - margin, 0),
                       min(right + margin, image.width), min(bottom + margin, image.height)))
