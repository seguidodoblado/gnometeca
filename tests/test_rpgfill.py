from gnometeca import rpgfill


def test_a_firearm_gives_range_damage_burst_and_rounds():
    found = rpgfill.propose("Range 5, damage 5(25 for burst), rounds 34")
    assert (found.reach, found.damage, found.burst, found.ammo) == (5, "5", "25", 34) and not found.level
    assert rpgfill.propose("Range 7 areas; 10 points damage, rounds 10").damage == "10"


def test_ranks_are_taken_with_what_they_measure():
    found = rpgfill.propose("His skin gives him Amazing protection against physical and energy attacks. He has "
                            "Unearthly resistance to cold.")
    assert (found.protection, found.resistance, found.damage, found.damage_type) == ("AM", "UN", "", None)
    sword = rpgfill.propose("It does Remarkable Edged damage at a range of one area.")
    assert (sword.damage, sword.damage_type, sword.reach) == ("RM", 1, 1)
    dart = rpgfill.propose("These weapons can cause Good Edged Throwing damage.")
    assert (dart.damage, rpgfill.TYPES[dart.damage_type], dart.level) == ("GD", "throwing edged", "")
    assert rpgfill.propose("Jack has Remarkable body armor.").protection == "RM"
    plate = rpgfill.propose("Remarkable Material Strength and protection against Physical Attacks.")
    assert (plate.material, plate.protection) == ("RM", "RM")
    assert rpgfill.propose("She has Excellent flight.").level == "EX"
    assert rpgfill.propose("He runs at Shift-X speed.").level == "SHX"
    assert not rpgfill.propose("He is a good man.")


def test_column_shifts_only_when_they_change_the_abilities():
    found = rpgfill.propose("While the moon is up, his Fighting, Agility, Strength, and Endurance ranks increase by +1CS.")
    assert found.mods == {"F": 1, "A": 1, "S": 1, "E": 1}
    assert rpgfill.propose("He must make an Endurance FEAT at -2CS.").mods == {}
