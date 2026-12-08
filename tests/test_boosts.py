from gnometeca import boosts
from gnometeca.rpgrecord import Stat, Statistics


def moon_knight() -> Statistics:
    numbers = [("RM", 30), ("EX", 20), ("EX", 20), ("EX", 20), ("GD", 10), ("EX", 20), ("RM", 30)]
    return Statistics([Stat(rank, number) for rank, number in numbers], 90, 60)


def test_boosts_raise_ranks_and_recompute_health_without_touching_the_book():
    base = moon_knight()
    moon = boosts.Element("Power Boost", situation="Luna llena", mods={"F": 1, "A": 1, "S": 1, "E": 1})
    found = boosts.apply(base, [moon])
    assert [stat.rank for stat in found.abilities[:4]] == ["IN", "RM", "RM", "RM"]
    assert (found.health, found.karma) == (130, 60) and base.health == 90 and base.abilities[0].rank == "RM"


def test_boosts_add_up_may_be_negative_and_your_figure_wins():
    two = [boosts.Element("a", mods={"R": 1}), boosts.Element("b", mods={"R": 1, "I": -3}, health=7)]
    found = boosts.apply(moon_knight(), two)
    assert found.abilities[4].rank == "RM" and found.abilities[5].rank == "PR"
    assert found.karma == 60 + 20 - 16 and found.health == 7
    assert boosts.shift(Stat("FE", 2), -2) == Stat("FE", 2) and boosts.shift(Stat(), 1) == Stat()


def test_an_element_survives_being_saved_and_nonsense_is_ignored():
    element = boosts.Element("Bola", "talent", text="Una bola", mods={"F": 1}, damage="GD (10)", reach="3 áreas", ammo="10")
    assert boosts.decode(boosts.encode(element)) == element and element.section == "Talents"
    assert boosts.decode({"nombre": 1}) is None and boosts.decode({"name": "x", "mods": {"Z": 1}}).mods == {}


def test_an_element_may_have_its_own_stats():
    element = boosts.Element("Furgoneta", stats=[("Cuerpo", "GD 10"), ("Plazas", "2")])
    assert boosts.decode(boosts.encode(element)) == element and not element.boosts
    assert "stats" not in boosts.encode(boosts.Element("x"))
    assert boosts.ranked("ex") == Stat("EX", 20) and boosts.ranked("CL 1000 (1000)") == Stat("CL1000", 1000)
    assert boosts.ranked("RM (36)") == Stat("RM", 36) and boosts.ranked("6") is None
    assert boosts.ranked("10") is None and boosts.ranked("dos") is None


def test_only_a_well_formed_image_name_is_kept():
    assert boosts.decode({"name": "x", "image": "0123456789abcdef.webp"}).image == "0123456789abcdef.webp"
    assert boosts.decode({"name": "x", "image": "../../secreto.png"}).image == ""


def test_what_you_added_follows_its_block_when_you_move_it():
    before = [("Rifle", "r"), ("Colt", "c"), ("Revolver", "v")]
    assert boosts.moved_keys("Powers", before, [before[0], before[2], before[1]]) == {}   # con título, la clave no cambia
    loose = [("", "uno"), ("", "dos")]
    assert boosts.moved_keys("Powers", loose, loose[::-1]) == {"Powers/0": "Powers/1", "Powers/1": "Powers/0"}
    twins = [("Gun", "a"), ("Gun", "b")]
    assert boosts.moved_keys("Powers", twins, twins[::-1]) == {"Powers/Gun": "Powers/Gun#1",
                                                             "Powers/Gun#1": "Powers/Gun"}


def test_what_you_added_follows_its_block_when_you_correct_it():
    before = [("", "intro"), ("Rifle", "range 5. Revolver: range 3"), ("Colt", "range 3")]
    renamed = [("", "intro"), ("Rifle Browning", "range 5. Revolver: range 3"), ("Colt", "range 3")]
    assert boosts.moved_keys("Powers", before, renamed) == {"Powers/Rifle": "Powers/Rifle Browning"}
    split = [("", "intro"), ("Rifle", "range 5."), ("Revolver", "range 3"), ("Colt", "range 3")]
    assert boosts.moved_keys("Powers", before, split) == {}
    both = [("", "intro"), ("M1", "other"), ("Colt", "range 3")]
    assert boosts.moved_keys("Powers", before, both) == {"Powers/Rifle": "Powers/M1"}


def test_the_internal_id_is_a_short_hex_string():
    assert len(boosts.new_id()) == 12 and boosts.new_id() != boosts.new_id()


def test_what_needs_an_internal_id():
    yours = boosts.Element("Bola")   # sin block: siempre lo necesita
    named = boosts.Element("Rifle", block="Powers/0", title="Rifle de asalto")   # con Nombre propio
    granted = boosts.Element("Rifle", block="Powers/0", grant="yes")   # marcado como poder que otorga
    loose = boosts.Element("Rifle", block="Powers/0")   # dato suelto, sin nombre ni otorgamiento
    assert boosts.needs_id(yours) and boosts.needs_id(named) and boosts.needs_id(granted)
    assert not boosts.needs_id(loose)


def test_assign_ids_only_touches_what_needs_it_and_keeps_existing_ones():
    yours = boosts.Element("Bola")
    loose = boosts.Element("Rifle", block="Powers/0")
    already = boosts.Element("Colt", block="Powers/1", title="Colt plateado", id="abc123abc123")
    given, count = boosts.assign_ids([yours, loose, already])
    assert count == 1
    assert given[0].id and given[1].id == "" and given[2].id == "abc123abc123"
    again, count_again = boosts.assign_ids(given)
    assert count_again == 0 and again == given
