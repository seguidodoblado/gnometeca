from gnometeca import boosts, rpgrecord


def forms(*ranks):
    return [rpgrecord.Form("", rpgrecord.Statistics([rpgrecord.Stat(rank, 10)] * 7, 40, 30)) for rank in ranks]


def test_marking_only_makes_sense_when_the_forms_differ():
    assert not boosts.distinct(forms("GD")) and not boosts.distinct(forms("GD", "GD"))
    assert boosts.distinct(forms("GD", "EX"))


def test_a_mark_for_every_form_or_none_is_no_mark():
    assert boosts.marked([2, 0], 3) == [0, 2] and boosts.marked([0, 1], 2) == [] and boosts.marked([9], 2) == []
    assert boosts.of_form([], 1) and boosts.of_form([1], 1) and not boosts.of_form([0], 1) and boosts.of_form([0], None)


def test_marks_follow_their_forms():
    assert boosts.renumbered([2], [0, 2]) == [1]
    assert boosts.renumbered([1], [0, 2]) == []   # su forma ya no está: vuelve a ser de todas
    assert boosts.renumbered([0], [0, 1, None]) == [0]


def test_contacts_of_your_own_go_to_their_section():
    assert boosts.Element("Frigga", "contact").section == "Contacts"
    assert boosts.decode({"name": "x", "forms": ["1"]}).forms == [1]
