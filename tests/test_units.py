import pytest

from gnometeca import units


@pytest.mark.parametrize("written, kinds, saved", [
    ("3 áreas", units.REACH, "area:3"), ("1 área", units.REACH, "area:1"), ("7", units.REACH, "area:7"),
    ("500 años luz", units.REACH, "lightyear:500"), ("2,5 mil millones de millas", units.REACH, "mile:2.5B"),
    ("20,000 miles", units.REACH, "mile:20000"), ("UN", units.REACH, "rank:UN"), ("al tacto", units.REACH, "touch:"),
    ("10", units.AMMO, "shot:10"), ("20 shots per clip", units.AMMO, "shot:20/clip"),
    ("shot:20/clip", units.AMMO, "shot:20/clip"), ("5 virotes", units.AMMO, "bolt:5")])
def test_what_was_written_by_hand_is_recognised(written, kinds, saved):
    assert units.encode(units.parse(written, kinds)) == saved


def test_what_does_not_fit_stays_as_written():
    for text in ("Regresa a quien la lanza", "5 (25 en ráfaga)", "area:muchas", "rank:ZZ", "3 áreas de radio"):
        assert units.parse(text, units.REACH) is None and units.shown(text, units.REACH) == text


def test_it_is_read_in_the_language_of_the_application():
    assert units.shown("mile:2.5B", units.REACH) == "2,5 mil millones de millas"
    assert units.shown("area:1", units.REACH) == "1 área"
    assert units.shown("shot:20/clip", units.AMMO) == "20 disparos por cargador"
    assert units.shown("rank:UN", units.REACH, str.lower) == "un"
