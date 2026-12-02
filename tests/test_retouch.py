"""Retocar a mano un recorte: borrar, recuperar y deshacer, sin tocar los colores."""
import pytest
from PIL import Image

from gnometeca import retouch


def make(size=(100, 80)):
    original = Image.new("RGB", size, (200, 30, 40))
    return retouch.Retouch(original, original.convert("RGBA"))


def alpha(work, at):
    return work.image().getpixel(at)[3]


def test_erasing_and_restoring_only_touch_the_transparency():
    work = make()
    work.begin()
    assert work.stroke((20, 40), (60, 40), 5, erase=True) == (15, 35, 67, 47)
    assert alpha(work, (20, 40)) == 0 and alpha(work, (40, 43)) == 0 and alpha(work, (60, 40)) == 0
    assert alpha(work, (40, 52)) == 255 and alpha(work, (80, 40)) == 255          # fuera del pincel, intacto
    work.begin()
    work.stroke((40, 40), (40, 40), 3, erase=False)
    assert work.image().getpixel((40, 40)) == (200, 30, 40, 255)                  # vuelve con su color
    assert alpha(work, (30, 40)) == 0


def test_undo_goes_back_one_stroke_at_a_time():
    work = make()
    assert not work.can_undo and not work.undo()
    work.begin()
    work.stroke((10, 10), (10, 10), 4, erase=True)
    work.begin()
    work.stroke((50, 50), (50, 50), 4, erase=True)
    assert work.undo() and alpha(work, (50, 50)) == 255 and alpha(work, (10, 10)) == 0
    assert work.undo() and alpha(work, (10, 10)) == 255 and not work.can_undo


def test_only_the_last_strokes_can_be_undone():
    work = make()
    for _stroke in range(retouch.UNDO + 5):
        work.begin()
    assert len(work._undo) == retouch.UNDO


def test_a_brush_off_the_picture_does_nothing_and_on_the_edge_is_clipped():
    work = make()
    assert work.stroke((500, 500), (600, 600), 5, erase=True) is None
    assert work.stroke((-3, -3), (-3, -3), 8, erase=True)[:2] == (0, 0) and alpha(work, (0, 0)) == 0


def test_the_cut_and_its_result_must_have_the_same_size():
    with pytest.raises(ValueError):
        retouch.Retouch(Image.new("RGB", (10, 10)), Image.new("RGBA", (11, 10)))


def _half_paper():
    """Mitad papel de escaneo (crema) y mitad tinta roja."""
    original = Image.new("RGB", (100, 80), (250, 246, 236))
    original.paste((200, 30, 40), (50, 0, 100, 80))
    original.paste((250, 246, 236), (95, 0, 100, 80))   # el borde, de papel por los cuatro lados
    return retouch.Retouch(original, original.convert("RGBA"))


def test_only_white_erases_the_paper_under_the_brush_and_nothing_else():
    work = _half_paper()
    work.begin()
    work.stroke((20, 40), (80, 40), 6, erase=True, only_paper=40)
    assert alpha(work, (30, 40)) == 0 and alpha(work, (49, 40)) == 0       # el papel, hasta la línea misma
    assert alpha(work, (50, 40)) == 255 and alpha(work, (75, 40)) == 255   # la tinta, intacta aunque se pase por encima
    assert alpha(work, (30, 60)) == 255                                    # y lo que el pincel no toca


def test_the_white_tolerance_decides_how_far_from_the_paper_still_counts():
    work = make()                                          # todo rojo: el borde no es papel, «blanco» es el blanco puro
    assert list(work.paper) == [255, 255, 255]
    original = Image.new("RGB", (40, 40), (252, 252, 250))
    original.paste((225, 225, 222), (10, 10, 30, 30))      # un cerco gris claro
    work = retouch.Retouch(original, original.convert("RGBA"))
    work.stroke((20, 20), (20, 20), 5, erase=True, only_paper=10)
    assert alpha(work, (20, 20)) == 255
    work.stroke((20, 20), (20, 20), 5, erase=True, only_paper=40)
    assert alpha(work, (20, 20)) == 0


def test_restoring_ignores_only_white():
    work = _half_paper()
    work.stroke((75, 40), (75, 40), 6, erase=True)
    work.stroke((75, 40), (75, 40), 6, erase=False, only_paper=40)
    assert alpha(work, (75, 40)) == 255
