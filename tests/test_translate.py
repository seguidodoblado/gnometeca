import json
import sys
from pathlib import Path

import pytest

from gnometeca.glossary import canonical, localize, metric, pending
from gnometeca.handbook import Section
from gnometeca.translate import (
    TranslationError,
    Translations,
    fields,
    from_json,
    list_models,
    translate,
    with_edits,
)

ORIGINAL = [Section("Biographical data", [("Real name", "Mar-Vell"), ("Dual identity", "None."),
                                          ("Srigin issue", "MARVEL #18"), ("Rarity", "A rare one")])]
WANTED = [("Real name", "Mar-Vell"), ("Srigin issue", "MARVEL #18"), ("Rarity", "A rare one")]
FAKE = Path(__file__).with_name("fake_acp.py")


def test_what_repeats_is_translated_without_asking_anyone():
    assert pending(ORIGINAL) == WANTED   # «None.» ya se sabe
    assert localize(ORIGINAL) == [Section("Datos biográficos", [
        ("Nombre real", "Mar-Vell"), ("Doble identidad", "Ninguno"), ("Número de origen", "MARVEL #18"),
        ("Rarity", "A rare one")])]   # lo desconocido, en inglés
    assert canonical("Alr speed") == "Air speed" and canonical("Special timitations") == "Special limitations"
    assert canonical("Place of death") == "Place of death" and canonical("Rarity") == "Rarity"


@pytest.mark.parametrize(("label", "value", "shown"), [
    ("Height", "6' 2\"", "1,88 m"), ("Height", "5’ 11”", "1,80 m"), ("Height", "6'", "1,83 m"),
    ("Height", "6' 8\" (as Hulk) 7'", "2,03 m (as Hulk) 2,13 m"), ("Weight", "240 lbs.", "109 kg"),
    ("Weight", "1,040 lbs.", "472 kg"), ("Weight", "8 lbs", "3,6 kg"), ("Weight", "10 tons", "9,1 t"),
    ("Height", "5' 9 1/2\"", "1,77 m"), ("Height", "5' 9 3/4\"", "5' 9 3/4\""), ("Height", "2000'", "2000'"),
    ("Height", "5' 10", "5' 10"), ("Height", "6' 8 '", "6' 8 '"),
    ("Height", "(I) 5' 11\", (II) 5° 10\"", "(I) 5' 11\", (II) 5° 10\""),
    ("Weight", "980 Ibs.", "445 kg"), ("Weight", "(1) 190 1bs.", "(1) 86 kg"),
    ("Weight", "Unrevealed", "Unrevealed"), ("Height", "Variable", "Variable"),
    ("Strength", "can lift 240 lbs.", "can lift 240 lbs."),   # solo la altura y el peso
])
def test_height_and_weight_become_metric(label, value, shown):
    assert metric(label, value) == shown


def test_a_plain_measure_needs_no_translator_and_the_rest_travels_converted():
    record = [Section("Physical description", [("Height", "6' 2\""), ("Weight", "240 lbs. (without armor)")])]
    assert pending(record) == [("Weight", "109 kg (without armor)")]
    assert localize(record)[0].fields == [("Altura", "1,88 m"), ("Peso", "109 kg (without armor)")]
    assert localize(record, ["109 kg (sin armadura)"])[0].fields[1] == ("Peso", "109 kg (sin armadura)")


def test_the_answer_is_accepted_with_text_around_the_list():
    answer = 'Aquí tienes:\n```json\n["Mar-Vell", "MARVEL #18", "Uno raro"]\n```'
    values = from_json(answer, WANTED)
    assert localize(ORIGINAL, values)[0].fields[-1] == ("Rarity", "Uno raro")
    assert localize(ORIGINAL, values)[0].fields[1] == ("Doble identidad", "Ninguno")


@pytest.mark.parametrize("answer", [   # como contestó de verdad un modelo, dos veces seguidas
    [["Mar-Vell", "MARVEL #18", "Uno raro"]],
    [["Mar-Vell"], ["MARVEL #18"], ["Uno raro"]],
    [["Nombre real", "Mar-Vell"], ["Número de origen", "MARVEL #18"], ["Rareza", "Uno raro"]],
])
def test_extra_brackets_around_the_values_are_accepted(answer):
    assert from_json(json.dumps(answer), WANTED) == ["Mar-Vell", "MARVEL #18", "Uno raro"]


@pytest.mark.parametrize("answer", [
    [["Mar-Vell", "MARVEL #18"]],                    # envuelta, pero le falta uno
    [["Mar-Vell"], ["MARVEL #19"], ["Uno raro"]],    # envueltos, con otro número
    [["a", "b", "c"], ["d"], ["e"]],
    ["Mar-Vell", "MARVEL #18"],                      # falta uno
    ["Mar-Vell", "MARVEL #19", "Uno raro"],          # otro número de ejemplar
    ["Mar-Vell", "MARVEL #18", ""],                  # un dato que se pierde
    {"a": 1},
])
def test_an_answer_that_changes_the_record_is_refused(answer):
    for text in (json.dumps(answer), "no puedo"):
        with pytest.raises(TranslationError):
            from_json(text, WANTED)


def command(tmp_path) -> list[str]:
    return [sys.executable, str(FAKE), "--log", str(tmp_path / "acp.log")]


def test_only_what_is_missing_travels_with_the_chosen_model(tmp_path):
    found = translate(command(tmp_path), tmp_path / "work", ORIGINAL, "opencode/deepseek-v4.1-flash-free",
                      login_shell=False, timeout=30)
    assert found[0].title == "Datos biográficos"
    assert found[0].fields[-1] == ("Rarity", "A RARE ONE")   # el agente de mentira «traduce» a mayúsculas
    log = (tmp_path / "acp.log").read_text()
    assert log.index("session/set_config_option") < log.index("session/prompt")
    assert '"type": "image"' not in log and "resource_link" not in log
    assert "Dual identity" not in log and "Biographical data" not in log


def test_a_record_with_nothing_missing_asks_nobody(tmp_path):
    known = [Section("Physical description", [("Eyes", "Blue")])]
    assert translate(["/no/existe"], tmp_path / "work", known, "x") == [Section("Descripción física", [("Ojos", "Azul")])]


def test_nothing_is_sent_without_the_model_and_a_permission_request_stops_it(tmp_path):
    with pytest.raises(TranslationError, match="no/existe"):
        translate(command(tmp_path), tmp_path / "work", ORIGINAL, "no/existe", login_shell=False, timeout=30)
    assert "session/prompt" not in (tmp_path / "acp.log").read_text()
    asking = [Section("A", [("B", "pide permiso")])]
    with pytest.raises(TranslationError, match="permiso"):
        translate(command(tmp_path), tmp_path / "work", asking, "fake/default", login_shell=False, timeout=30)
    assert '"outcome"' not in (tmp_path / "acp.log").read_text()   # ni concedido ni denegado


def test_the_models_are_listed_without_sending_anything(tmp_path):
    assert list_models(command(tmp_path), tmp_path / "work", login_shell=False, timeout=30) == [
        "fake/default", "opencode/deepseek-v4.1-flash-free"]
    assert "session/prompt" not in (tmp_path / "acp.log").read_text()


def test_translated_values_are_kept(tmp_path):
    path = tmp_path / "es.json"
    spanish = localize(ORIGINAL, ["Mar-Vell", "MARVEL #18", "Uno raro"])
    Translations(path).store(ORIGINAL, spanish)
    assert Translations(path).get(ORIGINAL) == spanish
    assert "Ninguno" not in path.read_text() and Translations(path).get([Section("Otra", [])]) is None


def test_your_corrections_win_and_survive_a_new_translation(tmp_path):
    path = tmp_path / "es.json"
    automatic = localize(ORIGINAL)
    typed = dict.fromkeys(fields(ORIGINAL), "")
    typed.update({name: value for name, (_label, value) in zip(fields(ORIGINAL), automatic[0].fields, strict=True)})
    typed["Biographical data/Srigin issue"] = "MARVEL #19"
    Translations(path).edit("ALF:1", ORIGINAL, automatic, typed)
    assert Translations(path).edits("ALF:1") == {"Biographical data/Srigin issue": "MARVEL #19"}   # solo lo cambiado

    spanish = localize(ORIGINAL, ["Mar-Vell", "MARVEL #18", "Uno raro"])
    Translations(path).store(ORIGINAL, spanish)   # traducir de nuevo no las pisa
    shown = with_edits(ORIGINAL, Translations(path).get(ORIGINAL), Translations(path).edits("ALF:1"))
    assert [value for _label, value in shown[0].fields][2:] == ["MARVEL #19", "Uno raro"]

    typed = {"Biographical data/Srigin issue": "MARVEL #18"}   # dejarlo como estaba lo olvida
    Translations(path).edit("ALF:1", ORIGINAL, spanish, typed)
    assert Translations(path).edits("ALF:1") == {} and Translations(path).get(ORIGINAL) == spanish


def test_repeated_labels_have_their_own_name():
    assert fields([Section("A", [("Note", "x"), ("Note", "y")])]) == ["A/Note", "A/Note/2"]


def test_a_reply_that_corrects_itself_gives_its_first_good_list():
    wanted = [("Real name", "Frank"), ("History", "SPIDER-MAN #129 (met him)")]
    good = '[["Frank"], ["SPIDER-MAN #129 (lo conoció)"]]'
    twice = good + "\n\nHe cometido un error de formato. Aquí está corregido:\n\n" + good
    assert from_json(twice, wanted) == ["Frank", "SPIDER-MAN #129 (lo conoció)"]
    bad_first = '["todo en una sola cadena [con corchetes] #129"]\nCorregido:\n["Frank", "SPIDER-MAN #129 (visto)"]'
    assert from_json(bad_first, wanted) == ["Frank", "SPIDER-MAN #129 (visto)"]
    with pytest.raises(TranslationError):
        from_json('["Frank", "sin el número"]\n["Solo uno"]', wanted)



def _sections():
    from gnometeca.handbook import Section
    return [Section("Background", [("Real Name", "Emil Blonsky"), ("Occupation", "Spy")]),
            Section("Powers", [("Leaping", "Great leaps")])]


def test_the_spanish_name_is_kept_per_record_and_emptying_it_forgets_it(tmp_path):
    store = Translations(tmp_path / "es.json")
    assert store.name("x:1") == ""
    store.set_name("x:1", "  Abominación ")
    assert Translations(tmp_path / "es.json").name("x:1") == "Abominación"   # recortado y en disco
    assert Translations(tmp_path / "es.json").name("otra:2") == ""
    store.set_name("x:1", "")
    assert Translations(tmp_path / "es.json").name("x:1") == ""
    assert "names" in store.known and "x:1" not in store.known["names"]


def test_english_corrections_apply_before_everything_and_only_store_what_differs(tmp_path):
    store = Translations(tmp_path / "es.json")
    read = _sections()
    store.edit_original("x:1", read, {"Background/Real Name": "Emil Blonsky", "Background/Occupation": "Spy, criminal"})
    assert store.original_edits("x:1") == {"Background/Occupation": "Spy, criminal"}   # lo igual no se guarda
    fixed = with_edits(read, read, store.original_edits("x:1"))
    assert fixed[0].fields == [("Real Name", "Emil Blonsky"), ("Occupation", "Spy, criminal")]
    assert read[0].fields[1] == ("Occupation", "Spy")   # lo leído no se toca
    assert Translations.key(fixed) != Translations.key(read)   # el inglés cambió: se traduce de nuevo
    store.edit_original("x:1", read, {"Background/Occupation": "Spy"})   # volver a lo leído lo quita
    assert store.original_edits("x:1") == {}
    store.edit_original("x:1", read, {"Background/Occupation": "Otro"})
    store.forget_original_edits("x:1")
    assert Translations(tmp_path / "es.json").original_edits("x:1") == {}


def test_your_spanish_corrections_survive_an_english_correction(tmp_path):
    """Las correcciones en español van por dato y ficha, no por el texto leído: corregir el inglés no las pierde."""
    store = Translations(tmp_path / "es.json")
    read = _sections()
    store.edit("x:1", read, read, {"Powers/Leaping": "Saltos enormes"})
    store.edit_original("x:1", read, {"Background/Occupation": "Spy, criminal"})
    fixed = with_edits(read, read, store.original_edits("x:1"))
    shown = with_edits(fixed, fixed, store.edits("x:1"))
    assert dict(shown[1].fields)["Leaping"] == "Saltos enormes" and dict(shown[0].fields)["Occupation"] == "Spy, criminal"
