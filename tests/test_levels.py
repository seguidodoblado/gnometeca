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
