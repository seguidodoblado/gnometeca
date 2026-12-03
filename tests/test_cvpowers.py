from gnometeca import cvcharacters
from gnometeca.handbook import Section


def test_the_powers_line_is_saved_with_a_capital_on_each_one():
    english = [Section("ComicVine", [("li", "Powers: Adaptive, Flight, Longevity."), ("p", "He flies, fast.")])]
    spanish = [Section("ComicVine", [("li", "Poderes: Adaptativo, vuelo, longevidad."), ("p", "Vuela, rápido.")])]
    found = cvcharacters.tidy_powers(english, spanish)[0].fields
    assert found == [("li", "Poderes: Adaptativo, Vuelo, Longevidad"), ("p", "Vuela, rápido.")]
