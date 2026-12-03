from gnometeca import rpgrecord as r
from gnometeca import rpgworkshop, translate


def test_what_you_corrected_on_the_sheet_reaches_the_workshop_and_is_then_forgotten(tmp_path):
    record = r.Record([r.Member("THOR", texts={"powers": [("Derringer", "rank 2"), ("Colt", "range 3")]})])
    saved = translate.Translations(tmp_path / "es.json")
    original = r.sections(record.members[0])
    saved.edit_original("MU1:3:0", original, {"Powers/Derringer": "", "Powers/Colt": "range 4"})
    saved.edit("MU1:3:0", original, original, {"Powers/Colt": "alcance 4"})
    rpgworkshop.take_sheet_edits(record, saved, "MU1:3")
    member = record.members[0]
    assert member.texts["powers"] == [("Colt", "range 4")]
    assert member.es_texts["powers"][0][1] == "alcance 4"
    rpgworkshop.forget_sheet_edits(record, saved, "MU1:3")
    assert not saved.original_edits("MU1:3:0") and not saved.edits("MU1:3:0")
    record.fixed = True   # lo que cambies después sobre tu copia, también llega
    saved.edit("MU1:3:fixed:0", r.sections(member), r.sections(member), {"Powers/Colt": "alcance 5"})
    rpgworkshop.take_sheet_edits(record, saved, "MU1:3:fixed")
    assert record.members[0].es_texts["powers"][0][1] == "alcance 5"
