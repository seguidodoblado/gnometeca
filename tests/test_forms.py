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


def test_guards_become_defense_children_and_keep_their_type_keys_ignoring_unknown_ones():
    made = boosts.Element("Skin", children=[boosts.Element("", tipos=["defense"], guard_kind="resistance", level="EX",
                                                            guard_types=["heat", "cold"], guard_other="vacío")])
    assert boosts.decode(boosts.encode(made)).children == made.children
    odd = {"name": "x", "guards": [{"kind": "resistance", "value": "EX", "types": ["heat", "nope"]}, {"kind": "?"}]}
    assert boosts.decode(odd).children == [boosts.Element("", tipos=["defense"], guard_kind="resistance", level="EX",
                                                           guard_types=["heat"])]


def test_a_form_table_only_keeps_what_you_change():
    from gnometeca import rpgforms
    assert rpgforms.edited({}, "Soltero", "Soltero", "Soltero", "es") == {}
    assert rpgforms.edited({}, "Soltero", "Casado", "Soltero", "es") == {"es": "Casado"}
    assert rpgforms.edited({"es": "Casado"}, "Casado", "Soltero", "Soltero", "es") == {}
    assert rpgforms.edited({}, "Soltero", "", "Soltero", "es") == {"es": rpgforms.NOTHING}
    assert rpgforms.edited({"es": "x"}, "x", "Married", "Single", "en") == {"en": "Married"}
    assert rpgforms.shown("Marital Status", "Soltero", None, True) == "Soltero"
    assert rpgforms.shown("Occupation", "Médico", {"es": "Herrero"}, False) == "Herrero"
    assert rpgforms.renumbered({"1": {"a": {}}, "2": {"b": {}}}, [0, 2]) == {"1": {"b": {}}}
    assert rpgforms.clean({"0": {"a": {"en": "x", "odd": "y"}}, "1": "no"}) == {"0": {"a": {"en": "x"}}}
