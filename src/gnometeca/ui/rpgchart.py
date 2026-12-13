"""El gráfico de estrella de las siete características (FASERIP)."""
import math

from ..rpgrecord import ABILITIES, HUMAN_STEPS, RANKS, Statistics, rank_step
from .constants import RANK_PALETTE
from .widgets import GLib, Gtk, gi

gi.require_version("PangoCairo", "1.0")
from gi.repository import PangoCairo

CHART_WIDTH, CHART_HEIGHT = 330, 290
PAD = 5   # a los lados del nivel, dentro de su color
FILL = 0.88   # casi opaco, para que cada franja se reconozca en la leyenda y se intuya la rejilla


def level_color(step: int) -> tuple[float, float, float]:
    """El color de la leyenda para el anillo `step` (desde 1)."""
    code = RANK_PALETTE[min(step, len(RANK_PALETTE)) - 1][0]
    return tuple(int(code[at:at + 2], 16) / 255 for at in (1, 3, 5))


def level_text(stat) -> str:
    """«EX 20»; en los Class, la cifra ya va en el nombre («CL5000») y repetirla ensancharía la etiqueta para nada. En
    «Beyond» no hay cifra real que mostrar: si lleva la de relleno (`RANKS["BY"]`), se omite igual."""
    if (stat.rank.startswith("CL") or stat.rank == "BY") and stat.number == RANKS.get(stat.rank):
        return stat.rank
    return f"{stat.rank} {stat.number if stat.number is not None else ''}".rstrip()


def spoke(index: int, ratio: float, center_x: float, center_y: float, radius: float) -> tuple[float, float]:
    """El punto a `ratio` (0 a 1) del radio en la punta `index`; la primera, arriba."""
    angle = -math.pi / 2 + 2 * math.pi * index / len(ABILITIES)
    return center_x + radius * ratio * math.cos(angle), center_y + radius * ratio * math.sin(angle)


def label_corner(tip_x: float, tip_y: float, side_x: float, side_y: float, wide: float, tall: float) -> tuple[float, float]:
    """La esquina de la etiqueta de una punta: su centro, hacia fuera en la dirección del radio, tan lejos que el
    recuadro queda a 6 px de la punta (lo que mide el recuadro en esa dirección, más el margen)."""
    reach = abs(side_x) * wide / 2 + abs(side_y) * tall / 2 + 6
    return tip_x + side_x * reach - wide / 2, tip_y + side_y * reach - tall / 2


def rounded(cr, x: float, y: float, width: float, height: float, corner: float = 4):
    for center_x, center_y, start in ((x + width - corner, y + corner, -0.5), (x + width - corner, y + height - corner, 0),
                                      (x + corner, y + height - corner, 0.5), (x + corner, y + corner, 1)):
        cr.arc(center_x, center_y, corner, start * math.pi, (start + 0.5) * math.pi)
    cr.close_path()


class RankChart(Gtk.DrawingArea):
    """Un anillo por rango. Lo que no se ha podido leer no se dibuja como cero: la punta lleva «?» y el polígono la
    salta."""

    def __init__(self, statistics: Statistics, names: dict[str, str], versus: Statistics | None = None):
        super().__init__(content_width=CHART_WIDTH, content_height=CHART_HEIGHT, halign=Gtk.Align.CENTER)
        self.steps = [rank_step(stat) for stat in statistics.abilities]
        # la forma con la que se compara, en línea discontinua; la escala da cabida a las dos
        self.versus = [rank_step(stat) for stat in versus.abilities] if versus is not None else []
        self.rings = max([HUMAN_STEPS, *(step for step in [*self.steps, *self.versus] if step)])
        self.labels = [f"{names[letter]}\n{level_text(stat)}" if step else f"{names[letter]}\n?"
                       for letter, stat, step in zip(ABILITIES, statistics.abilities, self.steps, strict=True)]
        self.set_tooltip_text(", ".join(label.replace("\n", " ") for label in self.labels))
        self.set_draw_func(self._draw)

    def _draw(self, _area, cr, width, height):
        ink = self.get_color()
        center_x, center_y = width / 2, height / 2 + 6
        radius = self._fitted_radius(width, height, center_x, center_y)
        def outline(ratios):
            for index, ratio in ratios:
                point = spoke(index, ratio, center_x, center_y, radius)
                (cr.line_to if cr.has_current_point() else cr.move_to)(*point)
            cr.close_path()

        known = [(index, step) for index, step in enumerate(self.steps) if step]
        if known:   # la figura, pintada por franjas con la forma de los anillos: cada una, del color de su nivel
            cr.save()
            cr.new_path()
            outline([(index, step / self.rings) for index, step in known])
            cr.clip()
            cr.push_group()
            for ring in range(self.rings, 0, -1):   # de fuera adentro, cada una tapa el centro de la anterior
                cr.new_path()
                outline([(index, ring / self.rings) for index in range(len(ABILITIES))])
                cr.set_source_rgb(*level_color(ring))
                cr.fill()
            cr.pop_group_to_source()
            cr.paint_with_alpha(FILL)
            cr.restore()
        cr.new_path()
        cr.set_line_width(1)
        for ring in range(1, self.rings + 1):
            outline([(index, ring / self.rings) for index in range(len(ABILITIES))])
            strong = ring in (HUMAN_STEPS, self.rings)   # el borde y, si hay algo más allá, «Unearthly»
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.45 if strong else 0.16)
            cr.stroke()
        for index in range(len(ABILITIES)):
            cr.move_to(center_x, center_y)
            cr.line_to(*spoke(index, 1, center_x, center_y, radius))
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.22)
            cr.stroke()
        if known:   # el contorno, con el color del texto; cada punta, del color de su nivel
            outline([(index, step / self.rings) for index, step in known])
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.85)
            cr.set_line_width(1.5)
            cr.stroke()
            for index, step in known:
                cr.arc(*spoke(index, step / self.rings, center_x, center_y, radius), 4.5, 0, 2 * math.pi)
                cr.set_source_rgb(*level_color(step))
                cr.fill_preserve()
                cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.95)
                cr.stroke()
        if other := [(index, step) for index, step in enumerate(self.versus) if step]:
            outline([(index, step / self.rings) for index, step in other])
            path = cr.copy_path()
            cr.new_path()
            cr.set_dash([6, 4])
            for color, line in (((0, 0, 0), 4.5), ((1, 1, 1), 2)):   # con borde: se ve sobre cualquier color y tema
                cr.append_path(path)
                cr.set_source_rgb(*color)
                cr.set_line_width(line)
                cr.stroke()
            cr.set_dash([])
            cr.set_line_width(1)
        self.badges = []   # dónde ha quedado el nivel de cada punta: (x, y, ancho, alto) o None
        for index, text in enumerate(self.labels):   # con la letra del escritorio, y centradas en su lado
            name, _newline, level = text.partition("\n")
            step = self.steps[index]
            top_line, bottom_line = (self._small(part) for part in (name, level))
            (name_wide, name_tall), (level_wide, level_tall) = top_line.get_pixel_size(), bottom_line.get_pixel_size()
            wide, tall = max(name_wide, level_wide + 2 * PAD), name_tall + level_tall + 2
            x, y = spoke(index, 1, center_x, center_y, radius)
            side_x, side_y = (x - center_x) / radius, (y - center_y) / radius
            left, top = label_corner(x, y, side_x, side_y, wide, tall)
            left, top = min(max(left, 0), width - wide), min(max(top, 0), height - tall)
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.95)
            cr.move_to(left + (wide - name_wide) / 2, top)
            PangoCairo.show_layout(cr, top_line)
            badge = (left + (wide - level_wide) / 2 - PAD, top + name_tall + 1, level_wide + 2 * PAD, level_tall)
            self.badges.append(badge if step else None)
            if step:   # el nivel, sobre el color que le toca en la leyenda
                cr.new_path()
                rounded(cr, *badge)
                cr.set_source_rgb(*level_color(step))
                cr.fill()
                light = RANK_PALETTE[min(step, len(RANK_PALETTE)) - 1][1]
                cr.set_source_rgb(*((1, 1, 1) if light else (0, 0, 0)))
            cr.move_to(left + (wide - level_wide) / 2, top + name_tall + 1)
            PangoCairo.show_layout(cr, bottom_line)

    def _fitted_radius(self, width: float, height: float, center_x: float, center_y: float) -> float:
        """El radio más grande con el que caben todas las etiquetas dentro del cuadro sin tapar la figura: se miden y se
        van encogiendo hasta que cada una queda entera, fuera del gráfico, en vez de empujarla hacia dentro."""
        sizes = []
        for text in self.labels:
            name, _newline, level = text.partition("\n")
            (name_wide, name_tall), (level_wide, level_tall) = (self._small(part).get_pixel_size()
                                                                 for part in (name, level))
            sizes.append((max(name_wide, level_wide + 2 * PAD), name_tall + level_tall + 2))
        radius = min(width / 2 - 20, height / 2 - 20)
        while radius > 30:
            fits = True
            for index, (wide, tall) in enumerate(sizes):
                x, y = spoke(index, 1, center_x, center_y, radius)
                side_x, side_y = (x - center_x) / radius, (y - center_y) / radius
                left, top = label_corner(x, y, side_x, side_y, wide, tall)
                if left < 0 or top < 0 or left + wide > width or top + tall > height:
                    fits = False
                    break
            if fits:
                return radius
            radius -= 1
        return 30.0

    def _small(self, text: str):
        layout = self.create_pango_layout(None)
        layout.set_markup(f'<span size="small">{GLib.markup_escape_text(text)}</span>', -1)
        return layout
