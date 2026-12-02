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
