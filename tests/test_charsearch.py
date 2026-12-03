from gnometeca.charsearch import search
from gnometeca.personajes import CharacterRef


def test_a_character_is_one_row_with_every_source_that_has_it():
    marvel = [CharacterRef("Punisher (Frank Castle)", "personajes/punisher.html"),
              CharacterRef("Punisher (2099)", "personajes/punisher2099.html"),
              CharacterRef("Aaron Stack / Hombre Máquina", "personajes/aaron.html")]
    found = search("punish", marvel, ["PUNISHER", "PUNISHER 2099"], ["PUNISHER", "PUNISHER'S ARSENAL"])
    assert [hit.name for hit in found] == ["Punisher", "Punisher 2099", "Punisher's Arsenal"]
    first = found[0]
    assert [ref.page for ref in first.marvel] == ["personajes/punisher.html", "personajes/punisher2099.html"]
    assert first.handbook == ["PUNISHER"] and first.rpg == ["PUNISHER"]
    assert found[1].handbook == ["PUNISHER 2099"] and not found[1].rpg


def test_it_matches_other_names_and_what_is_in_brackets_exact_first():
    marvel = [CharacterRef("Aaron Stack / Hombre Máquina", "a.html"), CharacterRef("Punisher (Frank Castle)", "p.html")]
    assert [hit.name for hit in search("maquina", marvel)] == ["Aaron Stack"]
    assert [hit.name for hit in search("castle", marvel)] == ["Punisher"]
    assert [hit.name for hit in search("thor", rpg=["BETA THOR", "THORAN", "THOR", "THOR II"])] == [
        "Thor", "Thor II", "Thoran", "Beta Thor"]
    assert search("t", rpg=["THOR"]) == [] == search("  ", marvel)
    assert len(search("hero", rpg=[f"HERO {n}" for n in range(60)])) == 40


def test_your_spanish_names_find_the_character_in_every_source():
    found = search("caballero lu", handbook=["MOON KNIGHT"], rpg=["MOON KNIGHT", "THOR"],
                   spanish={"MOON KNIGHT": ["Caballero Luna"]})
    assert [(hit.handbook, hit.rpg, hit.spanish) for hit in found] == [
        (["MOON KNIGHT"], ["MOON KNIGHT"], ["Caballero Luna"])]
    assert search("moon", rpg=["MOON KNIGHT"])[0].spanish == []
