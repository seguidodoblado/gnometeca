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
