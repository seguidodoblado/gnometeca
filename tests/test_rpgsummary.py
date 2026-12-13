from gnometeca import boosts, rpgsummary


def guard(kind: str, value: str, types=(), other: str = "") -> boosts.Element:
    return boosts.Element("", tipos=["defense"], guard_kind=kind, level=value, guard_types=list(types),
                          guard_other=other)


def test_each_filled_element_is_a_row_and_empty_powers_keep_their_name():
    hammer = boosts.Element("a", level="EX", damage="UN")
    found = rpgsummary.rows([("k", "Mjolnir", [hammer, boosts.Element("b")]), ("j", "Telepathy", [])])
    assert [(row.name, row.level, row.damage, row.empty) for row in found] == [
        ("Mjolnir", "EX", "UN", False), ("Telepathy", "", "", True)]


def test_defenses_are_grouped_by_what_they_stop_and_keep_the_highest():
    skin = boosts.Element("s", children=[guard("resistance", "TY", ["energy"]), guard("resistance", "EX", ["physical"])])
    hammer = boosts.Element("h", children=[guard("protection", "AM", ["energy"]),
                                           guard("resistance", "RM", ["energy"], "vacío")])
    found = rpgsummary.defenses([("a", "Skin", [skin]), ("b", "Hammer", [hammer])])
    assert [(row.kind, row.other, row.protection, row.resistance) for row in found] == [
        ("physical", "", "", "EX"), ("energy", "", "AM", "RM"), ("", "vacío", "", "RM")]
    assert found[1].origins == [("a", "Skin"), ("b", "Hammer")]
    assert rpgsummary.better("mucho", "FE") == "FE" and rpgsummary.better("EX", "mucho") == "EX"


def test_a_guard_with_no_guard_kind_is_ignored_instead_of_crashing():
    skin = boosts.Element("s", children=[guard("", "", []), guard("protection", "MN", ["physical"])])
    found = rpgsummary.defenses([("a", "Skin", [skin])])
    assert [(row.kind, row.protection) for row in found] == [("physical", "MN")]


def test_a_power_with_its_own_by_form_values_is_marked_as_varying_by_form():
    # el chip de la ficha lo marca (issue #45): no es igual en todas las formas
    blast = boosts.Element("b", by_form={"0": {"damage": "RM 30"}, "1": {"damage": "SHX 150"}})
    plain = boosts.Element("p", level="EX")
    found = rpgsummary.rows([("k", "Blast", [blast]), ("j", "Plain", [plain])])
    assert [(row.name, row.varies_by_form) for row in found] == [("Blast", True), ("Plain", False)]


def test_levels_written_as_loose_stats_count_too():
    telepathy = boosts.Element("t", stats=[("Nivel (Vigilantes)", "CL5000"), ("Nivel (Mortales)", "UN")])
    flight = boosts.Element("f", reach="3", stats=[("Nivel", "AM"), ("Niveles", "no")])
    found = rpgsummary.rows([("t", "Telepatía", [telepathy]), ("f", "Vuelo", [flight])])
    assert [(row.name, row.level, row.reach) for row in found] == [
        ("Telepatía (Vigilantes)", "CL5000", ""), ("Telepatía (Mortales)", "UN", ""), ("Vuelo", "AM", "3")]


def test_without_a_level_of_its_own_a_power_shows_its_highest_guard():
    guards = [guard("protection", "EX", ["mental"]), guard("resistance", "UN", ["aging"])]
    bare = boosts.Element("b", children=guards)
    own = boosts.Element("o", level="FE", children=guards)
    noted = boosts.Element("n", stats=[("Nivel (Mortales)", "AM")], children=guards)
    found = rpgsummary.rows([("b", "Sonda", [bare]), ("o", "Propio", [own]), ("n", "Notas", [noted])])
    assert [(row.name, row.level) for row in found] == [("Sonda", "UN"), ("Propio", "FE"), ("Notas (Mortales)", "AM")]
    assert found[0].from_guards == [("protection", "EX"), ("resistance", "UN")] and not found[1].from_guards


def test_what_has_a_name_of_its_own_is_listed_by_it():
    manifestation = boosts.Element("Santuario II", level="MN", children=[guard("protection", "MN", ["physical"])])
    ship = boosts.Element("Starship", block="k", children=[manifestation])
    drawn = boosts.Element("Starship", block="j", children=[boosts.Element("Santuario I", image="a.webp")])
    found = rpgsummary.rows([("k", "Starship", [ship]), ("j", "Starship", [drawn])])
    assert [(row.key, row.name) for row in found] == [("k", "Starship"), ("j", "Starship")]
    assert [child.name for row in found for child in row.children] == ["Santuario II", "Santuario I"]
    assert rpgsummary.defenses([("k", "Starship", [ship])])[0].origins == [("k", "Santuario II")]
    assert boosts.decode(boosts.encode(ship)) == ship and ship.children[0].label == "Santuario II"


def test_vehicles_have_their_own_table_with_their_figures():
    labels = (("Cuerpo", "Body"), ("Control",), ("Velocidad",), ("Protección",))
    ship = boosts.Element("Starship", stats=[("Cuerpo", "MN"), ("Control", "MN"),
                                             ("Velocidad", "CL3000"), ("Protección", "MN")])
    tank = boosts.Element("Tank", damage="IN", stats=[("Body", "RM"), ("Velocidad (barro)", "PR"), ("Control", "TY")])
    mind = boosts.Element("Mind", stats=[("Control", "EX")])
    found, rest = rpgsummary.vehicles([("s", "Santuario II", [ship]), ("t", "Tank", [tank]), ("m", "Mind", [mind])], labels)
    assert [(one.name, one.body, one.control, one.speed, one.protection) for one in found] == [
        ("Santuario II", "MN", "MN", "CL3000", "MN"), ("Tank", "RM", "TY", "PR (barro)", "")]
    assert [key for key, _name, _elements in rest] == ["t", "m"]   # el tanque, además, por su daño


def test_a_migrated_vehicle_is_told_apart_by_its_children_once_it_is_marked_as_one():
    # tras la migración (`boosts.migrate_tipos`), Cuerpo/Control/Velocidad ya no van en `stats`: son hijos
    labels = (("Cuerpo", "Body"), ("Control",), ("Velocidad",), ("Protección",))
    board = boosts.Element("Surfboard", vehicle=True, children=[
        boosts.Element("Cuerpo", tipos=["alteration"], level="MN"), boosts.Element("Control", tipos=["alteration"], level="MN"),
        boosts.Element("Velocidad", tipos=["alteration"], level="CL3000")])
    gadget = boosts.Element("Gadget", vehicle=True, children=[boosts.Element("Munición", tipos=["alteration"], level="5")])
    # un hijo que se llame igual por casualidad, pero sin ser un vehículo, no cuenta como columna de vehículo
    not_gear = boosts.Element("Poder", tipos=["alteration"], children=[
        boosts.Element("Cuerpo", tipos=["alteration"], level="MN"), boosts.Element("Control", tipos=["alteration"], level="MN")])
    found, rest = rpgsummary.vehicles(
        [("b", "Tabla de surf", [board]), ("g", "Gadget", [gadget]), ("p", "Poder", [not_gear])], labels)
    assert [(one.name, one.body, one.control, one.speed) for one in found] == [("Tabla de surf", "MN", "MN", "CL3000")]
    assert [key for key, _name, _elements in rest] == ["g", "p"]   # el gadget por su munición; el poder no es vehículo


def test_the_english_view_reads_damage_types_in_english_and_recurses_into_manifestations():
    manifestation = boosts.Element("Santuario II", situation_en="Sanctuary II applies", situation="Santuario II")
    ship = boosts.Element("Starship", damage_type="Disparo (Shooting)", children=[manifestation])
    seen = boosts.in_view(ship, True)
    assert seen.damage_type == "Shooting" and seen.children[0].situation == "Sanctuary II applies"
    assert boosts.in_view(ship, False).children[0].situation == "Santuario II"
    assert boosts.damage_key("rayos raros") == "rayos raros" and boosts.damage_key("shooting") == "Shooting"
    assert boosts.damage_key("Disparo", ("Contundente", "Cortante", "Disparo")) == "Shooting"
    assert boosts.decode({"name": "a", "damage_type": "Energía (Energy)"}).damage_type == "Energy"   # lo de antes
    assert boosts.decode(boosts.encode(ship)).damage_type == "Shooting" and len(boosts.GUARD_ENGLISH) == len(boosts.GUARD_TYPES)


def test_rows_of_two_forms_are_paired_by_name_and_then_by_block():
    def identity(row):
        return row
    here = [("Powers/A", "Armor"), ("Powers/B", "Beam"), ("own:1", "Cube")]
    there = [("Powers/B", "Psionic beam"), ("Powers/A", "Armor"), ("own:1", "Other"), ("Powers/C", "New")]
    assert rpgsummary.paired(here, there, identity) == [
        (here[0], there[1]), (here[1], there[0]), (here[2], None), (None, there[2]), (None, there[3])]
