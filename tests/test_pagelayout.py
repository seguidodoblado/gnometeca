import pytest

from comic_identify import pagelayout as layout
from comic_identify import rpg

SIZES = [(1000, 1400), (900, 1300), (1000, 1400)]


def test_pages_are_stacked_and_centred():
    assert layout.content(SIZES, 0.5) == (500, 700 + 650 + 700 + 2 * layout.GAP)
    assert layout.origin(SIZES, 0.5, 0, 800) == (150, 0)
    assert layout.origin(SIZES, 0.5, 1, 800) == (175, 700 + layout.GAP)
    assert layout.fit_width(SIZES, 500) == 0.5


@pytest.mark.parametrize("pointer", [(400, 300), (200, 80), (610, 590)])
@pytest.mark.parametrize("scroll", [(0, 900), (0, 2000)])
def test_what_is_under_the_mouse_stays_there_when_zooming(pointer, scroll):
    view = (800, 600)
    before = layout.locate(SIZES, 1.0, view[0], scroll[0] + pointer[0], scroll[1] + pointer[1])
    moved = layout.zoomed_scroll(SIZES, 1.0, 1.6, view, scroll, pointer)
    after = layout.locate(SIZES, 1.6, view[0], moved[0] + pointer[0], moved[1] + pointer[1])
    assert after[0] == before[0] and after[2] == pytest.approx(before[2], abs=0.01)
    if moved[0] > 0:   # si no hay nada que desplazar en horizontal, la página sigue centrada
        assert after[1] == pytest.approx(before[1], abs=0.01)


def test_zooming_never_scrolls_past_the_edges():
    for new in (0.08, 0.3, 4.0):
        x, y = layout.zoomed_scroll(SIZES, 1.0, new, (800, 600), (200, 3500), (700, 500))
        wide, tall = layout.content(SIZES, new)
        assert 0 <= x <= max(0, wide - 800) and 0 <= y <= max(0, tall - 600)
    assert layout.clamp(9) == layout.MAX_ZOOM and layout.clamp(0) == layout.MIN_ZOOM


def test_the_first_books_go_before_the_updates():
    names = ["MU8 TSR6909 GHotMU 1992 Update Reduced.pdf", "MU2 TSR6881 GHotMU Volume 2 Reduced.pdf",
             "MU5 TSR6887 GHotMU 1989 Update Reduced.pdf", "MU1 TSR6878 GHotMU Volume 1 Reduced.pdf",
             "MU6 TSR6894 GHotMU 1990 Update Reduced.pdf"]
    assert [name.split()[0] for name in sorted(names, key=rpg.book_order)] == ["MU1", "MU2", "MU5", "MU6", "MU8"]
    plain = ["1990 Update.pdf", "Volume 10.pdf", "Volume 2.pdf", "1989 update.pdf"]
    assert sorted(plain, key=rpg.book_order) == ["Volume 2.pdf", "Volume 10.pdf", "1989 update.pdf", "1990 Update.pdf"]


def test_a_saved_index_is_put_in_order_too(tmp_path):
    from comic_identify import handbook
    old = handbook.Handbook(tmp_path / "rpg.json")   # como se guardaba: por la primera ficha de cada libro
    for name, first in (("1989 Update.pdf", "AARDWOLF"), ("Volume 1.pdf", "ZEUS")):
        old.add(handbook.Volume(f"/libros/{name}", 1, 1, [handbook.Entry(first, [1]), handbook.Entry("THOR", [2])]))
    old.save()
    assert old.volumes[0].path.endswith("Update.pdf")
    books = rpg.Books(tmp_path / "rpg.json")
    assert [volume.path.rsplit("/", 1)[1] for volume, _entry in books.find(["Thor"])] == ["Volume 1.pdf",
                                                                                         "1989 Update.pdf"]


def test_the_window_takes_the_shape_of_what_it_shows():
    room = (1700, 900)
    plate = layout.view_size([(3200, 2090)], 0, room, 24, 460)   # una lámina apaisada: ancha y sin hueco debajo
    assert plate[0] > plate[1] and plate[1] == pytest.approx((plate[0] - 24) * 2090 / 3200, abs=2)
    page = layout.view_size([(2000, 3200)], 0, room, 24, 460)    # una página sola: entera, y la ventana estrecha
    assert page[1] == 900 and page[0] == pytest.approx(900 * 2000 / 3200 + 24, abs=2)
    several = layout.view_size([(2000, 3200)] * 4, 0, room, 24, 460)
    assert several == page                                       # con más, el mismo ancho y todo el alto
    assert layout.view_size([(300, 2000)], 0, room, 24, 460)[0] == 460   # nunca más estrecha que sus botones
    assert layout.view_size([(5000, 1000)], 0, (400, 900), 24, 460)[0] == 400
