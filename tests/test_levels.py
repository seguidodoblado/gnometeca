from gnometeca import levels


def test_a_clean_level_falls_on_its_rung():
    assert levels.read("Strength", "Superhuman Class 100") == ("strength", 10, False)
    assert levels.read("Intelligence", "Above normal.") == ("intelligence", 4, False)
    assert levels.read("Flight speed", "Warp speed") == ("flight", 11, False)
    assert levels.read("Durability", "Demi-godlike regenerative") == ("durability", 7, True)


def test_doubtful_values_stay_as_text():
    for label, value in (("Flight speed", "Unrevealed, possibly escape velocity"), ("Speed", "Variable"),
                         ("Stamina", '("Thor" form) Godlike'), ("Strength", "(normal) Athlete, (full moon) Enhanced"),
                         ("Fighting skills", "Normal"), ("Agility", "Godlike")):
        assert levels.read(label, value) is None, value


def test_variants_and_unrevealed_levels_can_be_drawn_too():
    found = levels.parse("Strength", "(normal) Athlete, (under full moon) Enhanced human")
    assert (found.step, found.variants) == (2, (("under full moon", 4),))
    assert levels.parse("Strength", "Normal, (augmented) Peak human").variants == (("augmented", 3),)
    assert levels.parse("Agility", "Unrevealed").unknown
    guessed = levels.parse("Flight speed", "Unrevealed, possibly escape velocity")
    assert guessed.guess and levels.SCALES["flight"][guessed.step] == "escape velocity"
    assert levels.parse("Speed", "Potentially orbital velocity (if they choose to)").guess
    for doubtful in ("Variable", '("Thor" form) Superhuman', "Athlete stretch fabric", "Normal, Athlete"):
        assert levels.parse("Strength", doubtful) is None
    assert levels.situations("(normal) Atleta, (con luna llena) Mejorado", 1) == ["con luna llena"]
