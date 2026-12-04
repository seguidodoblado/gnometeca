from gnometeca import boosts, rpgsummary


def test_each_filled_element_is_a_row_and_empty_powers_keep_their_name():
    hammer = boosts.Element("a", level="EX", damage="UN")
    found = rpgsummary.rows([("k", "Mjolnir", [hammer, boosts.Element("b")]), ("j", "Telepathy", [])])
    assert [(row.name, row.level, row.damage, row.empty) for row in found] == [
        ("Mjolnir", "EX", "UN", False), ("Telepathy", "", "", True)]


def test_defenses_are_grouped_by_what_they_stop_and_keep_the_highest():
    skin = boosts.Element("s", guards=[boosts.Guard("resistance", "TY", ["energy"]),
                                       boosts.Guard("resistance", "EX", ["physical"])])
    hammer = boosts.Element("h", guards=[boosts.Guard("protection", "AM", ["energy"]),
                                         boosts.Guard("resistance", "RM", ["energy"], "vacío")])
    found = rpgsummary.defenses([("a", "Skin", [skin]), ("b", "Hammer", [hammer])])
    assert [(row.kind, row.other, row.protection, row.resistance) for row in found] == [
        ("physical", "", "", "EX"), ("energy", "", "AM", "RM"), ("", "vacío", "", "RM")]
    assert found[1].origins == [("a", "Skin"), ("b", "Hammer")]
    assert rpgsummary.better("mucho", "FE") == "FE" and rpgsummary.better("EX", "mucho") == "EX"


def test_levels_written_as_loose_stats_count_too():
    telepathy = boosts.Element("t", stats=[("Nivel (Vigilantes)", "CL5000"), ("Nivel (Mortales)", "UN")])
    flight = boosts.Element("f", reach="3", stats=[("Nivel", "AM"), ("Niveles", "no")])
    found = rpgsummary.rows([("t", "Telepatía", [telepathy]), ("f", "Vuelo", [flight])])
    assert [(row.name, row.level, row.reach) for row in found] == [
        ("Telepatía (Vigilantes)", "CL5000", ""), ("Telepatía (Mortales)", "UN", ""), ("Vuelo", "AM", "3")]


def test_without_a_level_of_its_own_a_power_shows_its_highest_guard():
    guards = [boosts.Guard("protection", "EX", ["mental"]), boosts.Guard("resistance", "UN", ["aging"])]
    bare = boosts.Element("b", guards=guards)
    own = boosts.Element("o", level="FE", guards=guards)
    noted = boosts.Element("n", stats=[("Nivel (Mortales)", "AM")], guards=guards)
    found = rpgsummary.rows([("b", "Sonda", [bare]), ("o", "Propio", [own]), ("n", "Notas", [noted])])
    assert [(row.name, row.level) for row in found] == [("Sonda", "UN"), ("Propio", "FE"), ("Notas (Mortales)", "AM")]
    assert found[0].from_guards == [("protection", "EX"), ("resistance", "UN")] and not found[1].from_guards


def test_what_has_a_name_of_its_own_is_listed_by_it():
    ship = boosts.Element("Starship", block="k", title="Santuario II", level="MN",
                          guards=[boosts.Guard("protection", "MN", ["physical"])])
    drawn = boosts.Element("Starship", block="j", title="Santuario I", image="a.webp")
    found = rpgsummary.rows([("k", "Starship", [ship]), ("j", "Starship", [drawn])])
    assert [(row.key, row.name) for row in found] == [("k", "Santuario II"), ("j", "Santuario I")]
    assert rpgsummary.defenses([("k", "Starship", [ship])])[0].origins == [("k", "Santuario II")]
    assert boosts.decode(boosts.encode(ship)) == ship and ship.label == "Santuario II"


def test_vehicles_have_their_own_table_with_their_figures():
    labels = (("Cuerpo", "Body"), ("Control",), ("Velocidad",), ("Protección",))
    ship = boosts.Element("Starship", title="Santuario II", stats=[("Cuerpo", "MN"), ("Control", "MN"),
                                                                  ("Velocidad", "CL3000"), ("Protección", "MN")])
    tank = boosts.Element("Tank", damage="IN", stats=[("Body", "RM"), ("Velocidad (barro)", "PR"), ("Control", "TY")])
    mind = boosts.Element("Mind", stats=[("Control", "EX")])
    found, rest = rpgsummary.vehicles([("s", "Starship", [ship]), ("t", "Tank", [tank]), ("m", "Mind", [mind])], labels)
    assert [(one.name, one.body, one.control, one.speed, one.protection) for one in found] == [
        ("Santuario II", "MN", "MN", "CL3000", "MN"), ("Tank", "RM", "TY", "PR (barro)", "")]
    assert [key for key, _name, _elements in rest] == ["t", "m"]   # el tanque, además, por su daño


def test_the_english_view_reads_names_and_damage_types_in_english():
    ship = boosts.Element("Starship", title="Santuario II", title_en="Sanctuary II", damage_type="Disparo (Shooting)")
    assert (boosts.in_view(ship, True).title, boosts.in_view(ship, True).damage_type) == ("Sanctuary II", "Shooting")
    assert boosts.in_view(ship, False).title == "Santuario II"
    assert boosts.in_view(boosts.Element("a", title_en="Only"), False).title == "Only"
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
