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
    # FE ya no es el suelo (debajo está Nulo, issue #45 revisado): dos pasos abajo llega hasta ahí y no más
    assert boosts.shift(Stat("FE", 2), -2) == Stat("SH0", 0) and boosts.shift(Stat("SH0", 0), -1) == Stat("SH0", 0)
    assert boosts.shift(Stat(), 1) == Stat()


def test_an_element_survives_being_saved_and_nonsense_is_ignored():
    element = boosts.Element("Bola", "talent", text="Una bola", mods={"F": 1}, damage="GD (10)", reach="3 áreas", ammo="10")
    assert boosts.decode(boosts.encode(element)) == element and element.section == "Talents"
    assert boosts.decode({"nombre": 1}) is None and boosts.decode({"name": "x", "mods": {"Z": 1}}).mods == {}


def test_an_effect_on_someone_else_counts_as_a_boost_without_mods():
    # la silla de Khan: controla la mente de otro, no sube ni baja tus propias características
    throne = boosts.Element("Trono de Khan", affects_other="Control mental: Viuda Negra")
    assert throne.boosts and not boosts.Element("Nada").boosts
    assert boosts.decode(boosts.encode(throne)) == throne
    assert boosts.decode({"name": "x", "affects_other": 7}).affects_other == "7"


def test_an_element_may_have_its_own_stats():
    element = boosts.Element("Furgoneta", stats=[("Cuerpo", "GD 10"), ("Plazas", "2")])
    assert boosts.decode(boosts.encode(element)) == element and not element.boosts
    assert "stats" not in boosts.encode(boosts.Element("x"))
    assert boosts.ranked("ex") == Stat("EX", 20) and boosts.ranked("CL 1000 (1000)") == Stat("CL1000", 1000)
    assert boosts.ranked("RM (36)") == Stat("RM", 36) and boosts.ranked("6") is None
    assert boosts.ranked("10") is None and boosts.ranked("dos") is None


def test_an_element_may_have_children_at_any_depth():
    nested = {"name": "x", "block": "k", "children": [{"name": "nope", "block": "k", "children": [
        {"name": "deep"}]}]}
    found = boosts.decode(nested)
    assert len(found.children) == 1
    only = found.children[0]
    assert only.name == "nope" and only.block == "" and [child.name for child in only.children] == ["deep"]
    element = boosts.Element("Rifle", block="k", children=[boosts.Element("Rifle de asalto", level="RM")])
    assert boosts.decode(boosts.encode(element)) == element
    old_key = boosts.decode({"name": "x", "block": "k", "manifestations": [{"name": "nope"}]})
    assert [child.name for child in old_key.children] == ["nope"]   # el campo se llamaba así antes del cambio


def test_an_old_proper_name_becomes_its_first_manifestation():
    old = {"name": "Starship", "block": "k", "title": "Santuario II", "level": "MN",
           "image": "0123456789abcdef.webp", "mods": {"F": 1}}
    found = boosts.decode(old)
    assert found.name == "Starship" and found.block == "k" and found.level == "" and found.image == "" and not found.mods
    manifestation = found.children[0]
    assert (manifestation.name, manifestation.level, manifestation.image, manifestation.mods) == (
        "Santuario II", "MN", "0123456789abcdef.webp", {"F": 1})
    assert manifestation.id and boosts.needs_id(manifestation)
    again = {**old, "title_en": "Sanctuary II"}
    assert boosts.decode(again).children[0].name == "Santuario II"   # con los dos, el español manda
    assert boosts.decode({"name": "a", "title_en": "Only"}).children[0].name == "Only"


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
    manifestation = boosts.Element("Rifle de asalto")   # sin block: un hijo siempre lo necesita
    named = boosts.Element("Rifle", block="Powers/0", children=[manifestation])
    granted = boosts.Element("Rifle", block="Powers/0", grant="yes")   # marcado como poder que otorga
    loose = boosts.Element("Rifle", block="Powers/0")   # dato suelto, sin nombre ni otorgamiento
    assert boosts.needs_id(yours) and boosts.needs_id(manifestation) and boosts.needs_id(granted)
    assert not boosts.needs_id(loose) and not boosts.needs_id(named)


def test_assign_ids_only_touches_what_needs_it_and_keeps_existing_ones():
    yours = boosts.Element("Bola")
    loose = boosts.Element("Rifle", block="Powers/0")
    already = boosts.Element("Colt", block="Powers/1", children=[boosts.Element("Colt plateado")],
                             id="abc123abc123")
    given, count = boosts.assign_ids([yours, loose, already])
    assert count == 2   # su propio id y el de su hijo
    assert given[0].id and given[1].id == "" and given[2].id == "abc123abc123" and given[2].children[0].id
    again, count_again = boosts.assign_ids(given)
    assert count_again == 0 and again == given


def test_powers_split_across_several_entries_of_the_same_block_get_fused_into_one():
    level = boosts.Element("", block="Powers/0", level="EX 20")
    picture = boosts.Element("", block="Powers/0", image="vuelo.png")
    loose = boosts.Element("", block="Powers/0", stats=[("En atmosfera planetaria", "AM 50")])
    given, count = boosts.migrate_tipos([level, picture, loose])
    assert count == 2   # la fusión, y darle sus aspectos (su hijo del dato suelto no se cuenta aparte)
    assert len(given) == 1
    fused = given[0]
    assert fused.level == "EX 20" and fused.image == "vuelo.png" and fused.tipos == ["alteration"] and not fused.stats
    assert fused.children == [boosts.Element("En atmosfera planetaria", kind="power", tipos=["alteration"], level="AM 50")]


def test_a_real_conflict_between_two_split_entries_is_not_guessed_and_they_stay_apart():
    first = boosts.Element("", block="Powers/0", level="EX 20")
    second = boosts.Element("", block="Powers/0", level="RM 30")   # dos niveles distintos: no se sabe cuál es
    given, count = boosts.migrate_tipos([first, second])
    assert count == 2   # no se funden, pero cada uno recibe aspecto igualmente
    assert len(given) == 2 and {tuple(element.tipos) for element in given} == {("alteration",)}


def test_tipo_is_inferred_from_what_the_power_already_has():
    attack = boosts.Element("Garras", damage="RM 30")
    defense = boosts.Element("Piel", children=[boosts.Element("", tipos=["defense"], guard_kind="protection", level="GD 10")])
    gear = boosts.Element("Casco", gear=True)   # «gear» ya no es un aspecto: sin otros datos, cae en alteración
    alteration = boosts.Element("Conciencia Cósmica", mods={"R": 2})
    given, count = boosts.migrate_tipos([attack, defense, gear, alteration])
    assert count == 4
    assert [element.tipos for element in given] == [["attack"], ["defense"], ["alteration"], ["alteration"]]
    assert given[2].gear   # la marca booleana se conserva, aparte de sus aspectos


def test_migrate_tipos_leaves_what_already_has_a_tipo_alone():
    done = boosts.Element("Garras", tipos=["attack"], damage="RM 30")
    given, count = boosts.migrate_tipos([done])
    assert count == 0 and given == [done]


def test_a_power_mixing_concepts_keeps_every_aspect_it_has_data_for():
    # Mjolnir: Ataque (lo lanzas) y Alteración (te da vuelo y controla el clima) a la vez (issue #45)
    mjolnir = boosts.Element("Mjolnir", damage="RM 30", mods={"F": 2})
    given, count = boosts.migrate_tipos([mjolnir])
    assert count == 1 and given[0].tipos == ["attack", "alteration"]


def test_migrating_adds_a_missing_aspect_without_dropping_the_one_already_chosen():
    hammer = boosts.Element("Mjolnir", tipos=["attack"], damage="RM 30", mods={"F": 2})
    given, count = boosts.migrate_tipos([hammer])
    assert count == 1 and given[0].tipos == ["attack", "alteration"]


def test_migrating_a_vehicles_own_stats_keeps_them_as_stats_not_as_manifestations():
    ship = boosts.Element("Sanctuary II", gear=True,
                           stats=[("Cuerpo", "MN 75"), ("Control", "CL3000"), ("Velocidad", "CL3000")])
    given, count = boosts.migrate_tipos([ship])
    assert count == 1   # solo marcarlo: sus datos de vehículo no se cuentan como convertidos en hijos
    migrated = given[0]
    assert migrated.vehicle and migrated.tipos == ["alteration"] and not migrated.children
    assert migrated.stats == [("Cuerpo", "MN 75"), ("Control", "CL3000"), ("Velocidad", "CL3000")]


def test_migrating_a_power_split_one_entry_per_form_keeps_each_level_tagged_to_its_own_form():
    here = boosts.Element("Teleport", block="Powers/Teleport", stats=[("Nivel", "UN 100")], forms=[0])
    there = boosts.Element("Teleport", block="Powers/Teleport", stats=[("Nivel", "SHX 150")], forms=[1])
    given, count = boosts.migrate_tipos([here, there])
    assert count == 2   # la fusión, y darle tipo
    assert len(given) == 1
    fused = given[0]
    assert not fused.stats
    assert [(child.name, child.level, child.forms) for child in fused.children] == [
        ("Nivel", "UN 100", [0]), ("Nivel", "SHX 150", [1])]


def test_migrating_a_loose_stat_alongside_a_single_vehicle_label_still_becomes_a_manifestation():
    gadget = boosts.Element("Cinturón", gear=True, stats=[("Control", "CL1000"), ("Alcance", "10 m")])
    given, count = boosts.migrate_tipos([gadget])
    assert count == 1
    migrated = given[0]
    assert not migrated.stats   # un solo dato de vehículo (Control) no basta: no hay vehículo que reconocer
    assert [child.name for child in migrated.children] == ["Control", "Alcance"]


def test_without_by_form_the_value_and_the_form_are_as_always():
    power = boosts.Element("Skin", level="EX")
    assert boosts.value_for_form(power, "level", 1) == "EX"
    assert boosts.value_for_form(power, "level", None) == "EX"
    assert boosts.in_form_by_values(power, 1) is True
    assert boosts.in_form_by_values(power, None) is True


def test_with_by_form_a_form_without_its_own_entry_has_nothing_there():
    power = boosts.Element("Skin", level="EX", by_form={"0": {"level": "MN 75"}, "1": {"level": "AM 50"}})
    assert boosts.value_for_form(power, "level", 0) == "MN 75"
    assert boosts.value_for_form(power, "level", 1) == "AM 50"
    assert boosts.value_for_form(power, "level", 2) == ""   # ni rastro: no cae al «EX» compartido
    assert boosts.in_form_by_values(power, 0) is True
    assert boosts.in_form_by_values(power, 2) is False
    assert boosts.value_for_form(power, "level", None) == "EX"   # sin forma que mirar, el de siempre


def test_decoding_sanitizes_by_form_dropping_unknown_fields_and_empty_rows():
    found = boosts.decode({"name": "Skin", "by_form": {
        "0": {"level": "MN 75", "unknown": "x", "guard_types": "physical"},
        "1": {"level": ""}, "not-a-form": {"level": "AM"}, "2": "not-a-dict"}})
    assert found.by_form == {"0": {"level": "MN 75", "guard_types": "physical"}}


def test_renumbering_by_form_follows_its_forms_and_drops_removed_ones():
    by_form = {"0": {"level": "MN 75"}, "1": {"level": "AM 50"}}
    assert boosts.renumbered_by_form(by_form, [1, None]) == {"0": {"level": "AM 50"}}


def test_decoding_sanitizes_a_manifestations_forms_to_fit_inside_its_powers():
    # una manifestación con una forma que su poder no tiene no puede quedar fuera de sus formas (issue #45)
    found = boosts.decode({"name": "Skin", "forms": [0, 1], "children": [
        {"name": "Piel de dios", "forms": [1, 2]}, {"name": "Siempre", "forms": []}]})
    assert [child.forms for child in found.children] == [[1], [0, 1]]


def test_decoding_a_manifestation_with_no_valid_form_inherits_its_powers_forms():
    found = boosts.decode({"name": "Skin", "forms": [0, 1], "children": [{"name": "Fuera", "forms": [5]}]})
    assert found.children[0].forms == [0, 1]
