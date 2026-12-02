from gnometeca import reflist


def test_a_list_of_appearances_is_split_into_entries_without_losing_words():
    text = ("Apariciones destacadas: INCREÍBLE HULK #194-196 (revivido por Doc Samson; derrotado); "
            "INCREÍBLE HULK ANUAL #15 (cuerpo atomizado); luego desapareció; WEST COAST AVENGERS #25 (derrotado); "
            "y Solo Avengers #12 (atacó).")
    intro, entries = reflist.split(text)
    assert intro == "Apariciones destacadas:"
    assert [ref for ref, _said in entries] == ["INCREÍBLE HULK #194-196", "INCREÍBLE HULK ANUAL #15",
                                               "WEST COAST AVENGERS #25", "Solo Avengers #12"]
    assert entries[0][1] == "(revivido por Doc Samson; derrotado)"      # ese «;» no va seguido de un cómic
    assert entries[1][1] == "(cuerpo atomizado); luego desapareció"


def test_a_parenthesis_the_scan_never_closed_does_not_stop_the_split():
    _intro, entries = reflist.split("HULK #1 (mal leído; HULK #2 (bien); HULK #3")
    assert [ref for ref, _said in entries] == ["HULK #1", "HULK #2", "HULK #3"]


def test_ordinary_text_is_left_alone():
    assert reflist.split("Nació en Zagreb; luchó contra Hulk; murió.") is None
    assert reflist.split("Debutó en TALES TO ASTONISH #90 (1967).") is None
