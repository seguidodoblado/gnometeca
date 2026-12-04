from gnometeca import cvcharacters, cvpowers
from gnometeca.handbook import Section


def test_the_powers_line_is_saved_with_a_capital_on_each_one():
    english = [Section("ComicVine", [("li", "Powers: Adaptive, Flight, Longevity."), ("p", "He flies, fast.")])]
    spanish = [Section("ComicVine", [("li", "Poderes: Adaptativo, vuelo, longevidad."), ("p", "Vuela, rápido.")])]
    found = cvcharacters.tidy_powers(english, spanish)[0].fields
    assert found == [("li", "Poderes: Adaptativo, Vuelo, Longevidad"), ("p", "Vuela, rápido.")]


def test_powers_go_by_family_with_the_translated_name():
    english = cvpowers.split("Powers: Telepathy, Flight, Super Strength, Something New")
    found = cvpowers.grouped(english, ["Telepatía", "Vuelo", "Superfuerza", "Algo nuevo"])
    assert found == [("body", [("Superfuerza", "Super Strength")]), ("mind", [("Telepatía", "Telepathy")]),
                     ("movement", [("Vuelo", "Flight")]), ("other", [("Algo nuevo", "Something New")])]


def test_a_translation_with_another_count_does_not_mix_them_up():
    assert cvpowers.grouped(["Flight", "Magic"], ["Vuelo"]) == [("other", [("Vuelo", "Vuelo")])]


def test_no_power_is_in_two_families():
    names = [name for group in cvpowers.GROUPS.values() for name in group]
    assert len(names) == len(set(names))
