"""El gráfico de estrella de las siete características (FASERIP)."""
import math

from ..rpgrecord import ABILITIES, HUMAN_STEPS, Statistics, rank_step
from .widgets import Gtk, gi

gi.require_version("PangoCairo", "1.0")
from gi.repository import PangoCairo

CHART_WIDTH, CHART_HEIGHT = 330, 290
_BLUE = (0.20, 0.52, 0.89)


def spoke(index: int, ratio: float, center_x: float, center_y: float, radius: float) -> tuple[float, float]:
    """El punto a `ratio` (0 a 1) del radio en la punta `index`; la primera, arriba."""
    angle = -math.pi / 2 + 2 * math.pi * index / len(ABILITIES)
    return center_x + radius * ratio * math.cos(angle), center_y + radius * ratio * math.sin(angle)


class RankChart(Gtk.DrawingArea):
    """Un anillo por rango. Lo que no se ha podido leer no se dibuja como cero: la punta lleva «?» y el polígono la
    salta."""

    def __init__(self, statistics: Statistics, names: dict[str, str]):
        super().__init__(content_width=CHART_WIDTH, content_height=CHART_HEIGHT, halign=Gtk.Align.CENTER)
        self.steps = [rank_step(stat) for stat in statistics.abilities]
        self.rings = max([HUMAN_STEPS, *(step for step in self.steps if step)])
        self.labels = [f"{names[letter]}\n{stat.rank} {stat.number if stat.number is not None else ''}".rstrip()
                       if step else f"{names[letter]}\n?"
                       for letter, stat, step in zip(ABILITIES, statistics.abilities, self.steps, strict=True)]
        self.set_tooltip_text(", ".join(label.replace("\n", " ") for label in self.labels))
        self.set_draw_func(self._draw)

    def _draw(self, _area, cr, width, height):
        ink = self.get_color()
        center_x, center_y = width / 2, height / 2 + 6
        radius = max(30.0, min(width / 2 - 78, height / 2 - 40))
        cr.set_line_width(1)
        for ring in range(1, self.rings + 1):
            for index in range(len(ABILITIES) + 1):
                point = spoke(index % len(ABILITIES), ring / self.rings, center_x, center_y, radius)
                (cr.line_to if index else cr.move_to)(*point)
            strong = ring in (HUMAN_STEPS, self.rings)   # el borde y, si hay algo más allá, «Unearthly»
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.45 if strong else 0.16)
            cr.stroke()
        for index in range(len(ABILITIES)):
            cr.move_to(center_x, center_y)
            cr.line_to(*spoke(index, 1, center_x, center_y, radius))
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.22)
            cr.stroke()
        points = [spoke(index, step / self.rings, center_x, center_y, radius)
                  for index, step in enumerate(self.steps) if step]
        if points:
            cr.move_to(*points[0])
            for point in points[1:]:
                cr.line_to(*point)
            cr.close_path()
            cr.set_source_rgba(*_BLUE, 0.35)
            cr.fill_preserve()
            cr.set_source_rgba(*_BLUE, 1)
            cr.set_line_width(2)
            cr.stroke()
            for point in points:
                cr.arc(*point, 3.2, 0, 2 * math.pi)
                cr.fill()
        cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.95)
        for index, text in enumerate(self.labels):   # con la letra del escritorio, y centradas en su lado
            layout = self.create_pango_layout(None)
            layout.set_markup(f'<span size="small">{text}</span>', -1)
            layout.set_alignment(1)   # centrado
            wide, tall = layout.get_pixel_size()
            x, y = spoke(index, 1, center_x, center_y, radius)
            side_x, side_y = (x - center_x) / radius, (y - center_y) / radius
            left = min(max(x - wide / 2 + side_x * (wide / 2 + 6), 0), width - wide)
            top = min(max(y - tall / 2 + side_y * (tall / 2 + 6), 0), height - tall)
            cr.move_to(left, top)
            PangoCairo.show_layout(cr, layout)
