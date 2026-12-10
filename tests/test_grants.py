from gnometeca import boosts, rpgsummary


def test_a_child_of_an_object_only_grants_a_power_if_you_say_so():
    assert not rpgsummary.grants(boosts.Element("Sentido del peligro", level="MN 75"))   # con nivel, pero sin marcar
    assert not rpgsummary.grants(boosts.Element("Ankh", damage="GD 10"))
    assert not rpgsummary.grants(boosts.Element("Sin nivel"))
    named = boosts.Element("Sentido del peligro", level="MN 75", grant="yes")
    assert rpgsummary.grants(named)
    named.grant = "no"
    assert not rpgsummary.grants(named)
    assert boosts.decode(boosts.encode(boosts.Element("X", default_on=True, grant="yes"))).default_on
    assert boosts.decode({"name": "X", "grant": "quizá", "default_on": "sí"}) == boosts.Element("X")
