from gnometeca import boosts, rpgsummary


def test_inside_an_object_a_named_power_with_a_level_is_given_unless_you_say_otherwise():
    named = boosts.Element("Ankh", level="MN 75", title="Sentido del peligro")
    assert rpgsummary.grants(named)
    assert not rpgsummary.grants(boosts.Element("Ankh", damage="GD 10"))
    assert not rpgsummary.grants(boosts.Element("Ankh", title="Sin nivel"))
    named.grant = "no"
    assert not rpgsummary.grants(named)
    assert boosts.decode(boosts.encode(boosts.Element("X", default_on=True, grant="yes"))).default_on
    assert boosts.decode({"name": "X", "grant": "quizá", "default_on": "sí"}) == boosts.Element("X")
