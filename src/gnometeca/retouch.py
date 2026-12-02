"""Retocar a mano un recorte (sin interfaz): borrar o recuperar con un pincel, y deshacer.

Solo se toca la transparencia. Los colores son siempre los de tu página, así que lo que recuperas vuelve tal como
estaba, aunque antes se hubiera borrado con el fondo."""
import numpy as np
from PIL import Image, ImageDraw

from . import imagecut

UNDO = 30    # trazos que se pueden deshacer
LIGHT = 150  # si el borde del recorte es más oscuro que esto, no es papel: «solo blanco» usa el blanco puro


class Retouch:
    def __init__(self, original: Image.Image, result: Image.Image):
        """`original`: el recorte tal cual; `result`: el mismo, con la transparencia de partida (mismo tamaño)."""
        if original.size != result.size:
            raise ValueError("el recorte y su resultado no miden lo mismo")
        self.colors = np.asarray(original.convert("RGB")).copy()
        self.alpha = np.asarray(result.convert("RGBA"))[..., 3].copy()
        self._undo: list[np.ndarray] = []
        paper = imagecut.paper_color(original)
        self.paper = paper if paper.min() >= LIGHT else np.array([255, 255, 255])   # lo que cuenta como «blanco»

    @property
    def size(self) -> tuple[int, int]:
        return self.colors.shape[1], self.colors.shape[0]

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    def begin(self) -> None:
        """Empieza un trazo: lo que se pinte hasta el siguiente se deshace de una vez."""
        self._undo.append(self.alpha.copy())
        del self._undo[:-UNDO]

    def stroke(self, start: tuple[float, float], end: tuple[float, float], radius: float, erase: bool,
               only_paper: int | None = None) -> tuple[int, int, int, int] | None:
        """Pinta de `start` a `end` (en píxeles del recorte) con un pincel redondo. Devuelve la zona cambiada
        (izquierda, arriba, derecha, abajo), o None si cae fuera. `only_paper`: al borrar, solo lo que se parece al
        papel (hasta esa tolerancia): la tinta y los colores no se tocan aunque pases por encima."""
        radius = max(radius, 0.5)
        wide, tall = self.size
        left = max(int(min(start[0], end[0]) - radius), 0)
        top = max(int(min(start[1], end[1]) - radius), 0)
        right = min(int(max(start[0], end[0]) + radius) + 2, wide)
        bottom = min(int(max(start[1], end[1]) + radius) + 2, tall)
        if left >= right or top >= bottom:
            return None
        mask = Image.new("L", (right - left, bottom - top), 0)
        draw = ImageDraw.Draw(mask)
        a, b = (start[0] - left, start[1] - top), (end[0] - left, end[1] - top)
        draw.line([a, b], fill=255, width=max(1, round(radius * 2)))
        for x, y in (a, b):   # puntas redondas
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
        painted = np.asarray(mask) > 0
        if erase and only_paper is not None:
            colors = self.colors[top:bottom, left:right].astype(np.int16)
            painted = painted & (np.abs(colors - self.paper).max(axis=2) <= only_paper)
        self.alpha[top:bottom, left:right][painted] = 0 if erase else 255
        return left, top, right, bottom

    def undo(self) -> bool:
        if not self._undo:
            return False
        self.alpha = self._undo.pop()
        return True

    def image(self) -> Image.Image:
        return Image.fromarray(np.dstack([self.colors, self.alpha]), "RGBA")
