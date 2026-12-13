"""Dónde cae un valor de la ficha en las tres escalas del juego (corriente, divina y cósmica): una fila de marcas,
una por nivel, con una efigie sobre el valor típico y otra sobre el tuyo, en la escala donde le toque a cada uno; las
otras dos escalas se enseñan atenuadas, solo para que se note lo lejos que queda el resto (issue #45). Se despliega
bajo la banda del dato (a su mismo ancho, sin salirse de la ficha) al pulsarla, en vez de tener que leer aparte la
tabla de «Escala de valores»."""
import math

from ..i18n import _
from ..rpgrecord import RANKS
from .rpgchart import level_color, rounded
from .widgets import GLib, Gtk, gi

gi.require_version("PangoCairo", "1.0")
from gi.repository import PangoCairo

TIERS = (
    ("corriente", ("SH0", "FE", "PR", "TY", "GD", "EX", "RM", "IN", "AM", "MN", "UN")),
    ("divina", ("SHX", "SHY", "SHZ")),
    ("cosmica", ("CL1000", "CL3000", "CL5000", "BY")),
)
_TIER_OF = {rank: name for name, ranks in TIERS for rank in ranks}
# hasta dónde llega cada efigie por encima de su base (y=0), a escala 1: para dejar sitio a su rótulo por encima sin
# que se solapen (bug visto al probarlo a mano: «Excelente»/«Típico» pisaban el dibujo)
_TOP_REACH = {"divina": 56, "cosmica": 56, "corriente": 40}


def _tier_name(tier: str) -> str:
    return {"corriente": _("Corriente"), "divina": _("Divina"), "cosmica": _("Cósmica")}[tier]

STEP = 26        # px entre dos marcas seguidas de la misma escala
GAP = 40         # px entre una escala y la siguiente
MARGIN = 24
TRACK_Y = 96     # desde arriba, dónde va la línea de marcas
HEIGHT = 158
CAPTION_GAP = 24  # entre lo más alto de una efigie y el rótulo que lleva encima: que respiren, no que se toquen
PILL_PAD_Y = 3    # relleno vertical del fondo de un rótulo, a cada lado de su texto
PILL_GAP = 6      # entre el rótulo del típico y el del valor, cuando van los dos en la misma escala


def tier_of(rank: str) -> str | None:
    """A qué escala pertenece («corriente», «divina» o «cosmica»); None si no se reconoce el rango."""
    return _TIER_OF.get(rank)


def rank_scope(rank: str) -> str:
    """Hasta dónde llega un nivel, en pocas palabras. Es un resumen orientativo nuestro, no el texto de los libros."""
    return {"SH0": _("Nulo: no hay facultad que valga la pena medir."),
            "FE": _("Muy por debajo de lo normal en una persona."),
            "PR": _("Algo por debajo de la media."),
            "TY": _("Lo normal en una persona adulta."),
            "GD": _("Por encima de la media: alguien en forma o preparado."),
            "EX": _("Propio de un atleta o de un experto."),
            "RM": _("Excepcional: al nivel de los mejores del mundo."),
            "IN": _("En el límite de lo humano, o ya más allá."),
            "AM": _("Claramente sobrehumano."),
            "MN": _("Sobrehumano a gran escala: pocos llegan."),
            "UN": _("Poder de otro mundo, que roza lo divino."),
            "SHX": _("El primer escalón por encima de lo sobrenatural: poder propio de seres de otro plano o de dioses "
                     "menores."),
            "SHY": _("Poder divino: el de los grandes dioses y de quienes se les acercan."),
            "SHZ": _("El techo de lo que un solo ser puede hacer sin salir de la escala de los dioses; por encima solo "
                     "quedan los cósmicos."),
            "CL1000": _("Poder capaz de alterar un planeta entero."),
            "CL3000": _("Poder capaz de afectar a un sistema estelar o a una galaxia."),
            "CL5000": _("El máximo: poder capaz de remodelar el universo."),
            "BY": _("Más allá de toda medida: sin límite conocido, por encima de cualquier otro nivel.")}.get(
                rank, "")


def _global_index(rank: str) -> int:
    return list(RANKS).index(rank) + 1


class ScaleStrip(Gtk.DrawingArea):
    """Las tres escalas en fila, con una marca por nivel: a color donde cae el valor (con su efigie y la del
    típico, si es otra escala distinta), atenuadas donde no entra."""

    def __init__(self, value_rank: str, value_label: str, typical_rank: str = "TY", typical_label: str = ""):
        self.value_rank, self.value_label = value_rank, value_label
        self.typical_rank, self.typical_label = typical_rank, typical_label
        widths = [(len(ranks) - 1) * STEP for _name, ranks in TIERS]
        width = MARGIN * 2 + sum(widths) + GAP * (len(TIERS) - 1)
        super().__init__(content_width=width, content_height=HEIGHT)
        self.set_draw_func(self._draw)

    def _tier_origin(self, tier_index: int) -> float:
        x = MARGIN
        for at, (_name, ranks) in enumerate(TIERS):
            if at == tier_index:
                return x
            x += (len(ranks) - 1) * STEP + GAP
        return x

    def _draw(self, _area, cr, _width, _height):
        ink = self.get_color()
        for at, (tier, ranks) in enumerate(TIERS):
            origin = self._tier_origin(at)
            width = (len(ranks) - 1) * STEP
            active = tier_of(self.value_rank) == tier
            cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.3 if active else 0.12)
            cr.set_line_width(2)
            cr.move_to(origin, TRACK_Y)
            cr.line_to(origin + width, TRACK_Y)
            cr.stroke()
            alpha = 1.0 if active else 0.4
            for index, rank in enumerate(ranks):
                x = origin + index * STEP
                marked = active and rank in (self.typical_rank, self.value_rank)
                cr.arc(x, TRACK_Y, 5 if marked else 3, 0, 2 * math.pi)
                cr.set_source_rgba(*level_color(_global_index(rank)), alpha)
                cr.fill()
            if active:
                value_x = origin + ranks.index(self.value_rank) * STEP
                if self.typical_rank in ranks and self.typical_rank != self.value_rank:
                    # tan cerca del valor que sus rótulos se podrían montar (bug visto al probarlo): el típico va
                    # siempre más alto, lo bastante para que sus rótulos no se toquen sea cual sea su ancho de texto
                    typical_x = origin + ranks.index(self.typical_rank) * STEP
                    value_pill_top = self._pill_top(tier_of(self.value_rank), 1.0)
                    self._mark(cr, typical_x, ink, self.typical_rank, self.typical_label, big=False,
                              below_y=value_pill_top)
                self._mark(cr, value_x, ink, self.value_rank, self.value_label, big=True)
            else:
                self._ghost(cr, origin + width / 2, tier)
            self._caption(cr, origin + width / 2, TRACK_Y + 26, _tier_name(tier), ink, 0.95 if active else 0.55)

    def _pill_top(self, kind: str, scale: float) -> float:
        """El borde superior que tendría el rótulo de una marca, sin dibujarlo: para que otro rótulo se calcule por
        encima sin tocarlo, sea cual sea el ancho de su texto (bug visto al probarlo: se montaban un poco)."""
        top = TRACK_Y - 2 - _TOP_REACH[kind] * scale
        return top - CAPTION_GAP - PILL_PAD_Y

    def _text_size(self, text: str, bold: bool) -> tuple[int, int]:
        layout = self.create_pango_layout(None)
        markup = f"<b>{GLib.markup_escape_text(text)}</b>" if bold else GLib.markup_escape_text(text)
        layout.set_markup(f'<span size="x-small">{markup}</span>', -1)
        return layout.get_pixel_size()

    def _mark(self, cr, x: float, ink, rank: str, label: str, big: bool, below_y: float | None = None):
        kind = tier_of(rank) if big else "corriente"   # el típico siempre es corriente: no hace falta su propia forma
        scale = 1.0 if big else 0.6
        color = level_color(_global_index(rank))
        cr.save()
        cr.translate(x, TRACK_Y - 2)
        self._effigy(cr, scale, color, kind)
        cr.restore()
        top = TRACK_Y - 2 - _TOP_REACH[kind] * scale   # lo más alto que llega la efigie: el rótulo va encima, sin tocarla
        y = top - CAPTION_GAP
        if below_y is not None:   # que el borde de abajo de este rótulo no llegue a tocar el de `below_y`
            _wide, tall = self._text_size(label, big)
            y = min(y, below_y - PILL_GAP - tall - PILL_PAD_Y)
        self._caption(cr, x, y, label, ink, 1.0, bold=big, pill_color=color)

    def _ghost(self, cr, x: float, tier: str):
        ranks = dict(TIERS)[tier]
        color = level_color(_global_index(ranks[len(ranks) // 2]))
        cr.save()
        cr.translate(x, TRACK_Y - 2)
        self._effigy(cr, 0.85, color, tier, alpha=0.4)
        cr.restore()

    def _star(self, cr, cx: float, cy: float, outer: float, points: int, inner_ratio: float):
        """Una estrella de `points` puntas, centrada en `(cx, cy)`: el estallido de energía de la efigie cósmica."""
        for i in range(points * 2):
            angle = i * math.pi / points - math.pi / 2
            radius = outer if i % 2 == 0 else outer * inner_ratio
            px, py = cx + radius * math.cos(angle), cy + radius * math.sin(angle)
            (cr.move_to if i == 0 else cr.line_to)(px, py)
        cr.close_path()

    def _effigy(self, cr, scale: float, color: tuple, kind: str, alpha: float = 1.0):
        red, green, blue = color
        cr.save()
        cr.scale(scale, scale)
        cr.set_source_rgba(red, green, blue, alpha)
        if kind == "divina":
            cr.set_line_width(2)
            cr.arc(0, -43, 13, 0, 2 * math.pi)
            cr.stroke()
            cr.arc(0, -43, 8, 0, 2 * math.pi)
            cr.fill()
            rounded(cr, -12, -34, 24, 34, 12)
            cr.fill()
        elif kind == "cosmica":
            bright = tuple(component + (1 - component) * 0.6 for component in (red, green, blue))
            self._star(cr, 0, -43, 13, 8, 0.45)   # el estallido cósmico, del mismo alcance que el halo divino
            cr.fill_preserve()
            # un borde más claro que el relleno: sin él, apagada (poca alfa) casi no se distinguía de la de divina
            cr.set_source_rgba(*bright, alpha)
            cr.set_line_width(1)
            cr.stroke()
            cr.arc(0, -43, 5, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(red, green, blue, alpha)
            rounded(cr, -12, -34, 24, 34, 12)
            cr.fill()
        else:
            cr.arc(0, -33, 7, 0, 2 * math.pi)
            cr.fill()
            rounded(cr, -9, -26, 18, 26, 9)
            cr.fill()
        cr.restore()

    def _caption(self, cr, x: float, y: float, text: str, ink, alpha: float, bold: bool = False,
                pill_color: tuple | None = None):
        if not text:
            return
        layout = self.create_pango_layout(None)
        markup = f"<b>{GLib.markup_escape_text(text)}</b>" if bold else GLib.markup_escape_text(text)
        layout.set_markup(f'<span size="x-small">{markup}</span>', -1)
        wide, tall = layout.get_pixel_size()
        if pill_color is not None:
            pad_x, pad_y = 6, PILL_PAD_Y
            cr.set_source_rgba(*pill_color, 0.25)
            rounded(cr, x - wide / 2 - pad_x, y - pad_y, wide + pad_x * 2, tall + pad_y * 2,
                   (tall + pad_y * 2) / 2)
            cr.fill()
        cr.set_source_rgba(ink.red, ink.green, ink.blue, alpha)
        cr.move_to(x - wide / 2, y)
        PangoCairo.show_layout(cr, layout)


def wrap(widget: Gtk.Widget, value_rank: str, value_label: str, typical_rank: str = "TY",
        typical_label: str = "") -> Gtk.Widget:
    """`widget` (la banda con rango que ya se ve), envuelto para que pulsarla despliegue debajo, a su mismo ancho,
    dónde cae en las tres escalas del juego (issue #45), sin tener que leer aparte la tabla de rangos. Sin un rango
    reconocido, `widget` tal cual.

    Quien llama tiene que sacar `.scale_revealer` (un `Gtk.Revealer`, sin padre todavía) y colocarlo como su propia
    fila, a todo el ancho, justo debajo de la banda: así se despliega ocupando el mismo ancho que las bandas de
    poder, en vez de abrirse en un popover que puede salirse del margen de la ficha.

    Envuelve en vez de poner el gesto directamente en `widget`: es un `Gtk.Label` con `selectable=True` (para poder
    copiar el dato), y su propio gesto de selección de texto se queda con el clic antes de que llegue al nuestro. Ni
    con el gesto en el propio `Gtk.Label` en fase de captura, ni con el gesto en este `Gtk.Box` que lo envuelve en
    fase normal, bastaba (bug visto al probarlo a mano las dos veces: no pasaba nada al pulsar) porque el gesto
    interno del `Label` corre en su fase de «target», antes de que a este `Box` le toque en «bubble». Por eso el
    gesto de este `Box` va en fase de captura (antes que el del `Label`) y reclama la secuencia nada más empezar el
    clic (`set_state(CLAIMED)`), para que el `Label` no se la quede. Sus clases CSS (el color del nivel) se copian
    aquí para que se vea igual, sin quitárselas a `widget` (de ahí lo buscan por ellas, como el propio «title-chip»).
    Por la misma razón hace falta un segundo apaño con el cursor: un `Label` seleccionable trae su propio control de
    ratón, que en cada movimiento vuelve a poner el cursor de texto encima del nuestro (puesto una sola vez al
    construirlo no basta: se veía el de texto en cuanto se movía el ratón, bug visto al probarlo a mano). Por eso aquí
    se le añade a `widget` un `Gtk.EventControllerMotion` propio, que lo vuelve a poner de mano en cada aviso de
    movimiento: como se añade después del suyo, es el que manda al final."""
    if tier_of(value_rank) is None:
        return widget
    row = Gtk.Box(hexpand=widget.get_hexpand(), vexpand=widget.get_vexpand(), halign=widget.get_halign(),
                  valign=widget.get_valign())
    widget.set_halign(Gtk.Align.FILL)
    widget.set_valign(Gtk.Align.FILL)
    for name in widget.get_css_classes():
        row.add_css_class(name)
    row.set_cursor_from_name("pointer")
    widget.set_cursor_from_name("pointer")
    keep_pointer = Gtk.EventControllerMotion()
    keep_pointer.connect("enter", lambda *_args: widget.set_cursor_from_name("pointer"))
    keep_pointer.connect("motion", lambda *_args: widget.set_cursor_from_name("pointer"))
    widget.add_controller(keep_pointer)
    row.append(widget)

    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=6, margin_bottom=10,
                      margin_start=4, margin_end=4)
    content.append(ScaleStrip(value_rank, value_label, typical_rank, typical_label))
    if text := rank_scope(value_rank):   # la misma frase de «Escala de valores»: no una nueva. Al lado en una ficha
        content.append(Gtk.Label(label=text, xalign=0, wrap=True, hexpand=True,   # ancha sobraría sitio; aquí, debajo
                                 css_classes=["rank-caption"]))
    revealer = Gtk.Revealer(child=content, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, hexpand=True)
    row.scale_revealer = revealer

    def toggle(*_args):
        revealer.set_reveal_child(not revealer.get_reveal_child())
    row.open_scale_strip = toggle   # para las pruebas: sin simular un clic de verdad
    click = Gtk.GestureClick()
    click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    click.connect("pressed", lambda gesture, *_args: gesture.set_state(Gtk.EventSequenceState.CLAIMED))
    click.connect("released", toggle)
    row.add_controller(click)
    return row
