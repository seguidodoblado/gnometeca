import json
import zipfile
from pathlib import Path

import pytest

from gnometeca import boosts, handbook, rpg, rpgfixes
from gnometeca import rpgrecord as R
from gnometeca import rpgworkshop as model

RECORD = R.Record([R.Member("", R.Statistics([R.Stat("EX", 20)] * 7, 80, 60), [("Real Name", "A")],
                            {"powers": [("P", "words")]}), R.Member("B", R.Statistics())])


def book(folder, name="MU1.pdf", data=b"uno"):
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(data)
    return str(path)


def volume(path, *pages):
    return handbook.Volume(path, Path(path).stat().st_size, 1, [
        handbook.Entry(f"F{page}", [page]) for page in pages])


def index(where, *volumes):
    books = rpg.Books(where)
    for item in volumes:
        books.add(item)
    books.save()
    return books


def test_a_fix_is_inserted_in_its_entry_of_the_index(tmp_path):
    mine = book(tmp_path / "mio")
    where = tmp_path / "rpg.json"
    index(where, volume(mine, 3, 5))
    fixes = rpgfixes.Fixes(where)
    fixes.put(mine, [3], "F3", RECORD, reviewed=True)
    saved = json.loads(where.read_text())
    first, second = saved["volumes"][0]["entries"]
    assert first["record"]["members"] and first["reviewed"] and "record" not in second
    assert sorted(path.name for path in tmp_path.glob("*.json")) == ["rpg.json"]   # ningún archivo aparte
    found = rpgfixes.Fixes(where).record(mine, [3])
    assert found == RECORD and found.fixed and found.reliable and not RECORD.reliable
    assert rpg.Books(where).entries()[0][1].record is not None   # y el índice se sigue leyendo
    assert fixes.record(mine, [5]) is None
    with pytest.raises(rpgfixes.FixesError):
        fixes.put(mine, [99], "no está", RECORD, reviewed=True)
    Path(mine).write_bytes(b"otro escaneo")
    assert fixes.record(mine, [3]) is None   # con otro archivo no se aplica
    Path(mine).write_bytes(b"uno")
    fixes.remove(mine, [3])
    assert "record" not in where.read_text()


def test_the_application_saving_its_index_never_loses_the_fixes(tmp_path):
    mine, other = book(tmp_path / "mio"), book(tmp_path / "mio", "MU2.pdf", b"dos")
    where = tmp_path / "rpg.json"
    index(where, volume(mine, 3))
    application = rpg.Books(where)   # abierta antes de corregir: no sabe nada del arreglo
    rpgfixes.Fixes(where).put(mine, [3], "F3", RECORD, reviewed=True)
    application.choose("thor", "F3")
    assert rpgfixes.Fixes(where).record(mine, [3]) == RECORD
    application.add(volume(other, 4))   # añadir otro libro
    application.save()
    application.add(volume(mine, 3))    # volver a leer el mismo
    application.save()
    assert rpgfixes.Fixes(where).record(mine, [3]) == RECORD
    application.volumes = [v for v in application.volumes if v.path != mine]   # quitarlo
    application.save()
    assert "kept" in json.loads(where.read_text()) and len(rpg.Books(where).volumes) == 1
    application.add(volume(mine, 3))    # y recuperarlo
    application.save()
    data = json.loads(where.read_text())
    assert "kept" not in data and rpgfixes.Fixes(where).record(mine, [3]) == RECORD


def test_the_exported_index_has_no_paths_and_works_with_the_same_book_elsewhere(tmp_path):
    mine, theirs = book(tmp_path / "mio"), book(tmp_path / "amigo")
    where, friend = tmp_path / "rpg.json", tmp_path / "amigo" / "rpg.json"
    index(where, volume(mine, 3))
    rpgfixes.Fixes(where).put(mine, [3], "F3", RECORD, reviewed=True)
    rpgfixes.Fixes(where).export(tmp_path / "para-un-amigo.json")
    # lo pone en su carpeta de datos y añade sus PDF
    with zipfile.ZipFile(tmp_path / "para-un-amigo.json") as zipped:
        friend.write_bytes(zipped.read("rpg.json"))
    books = rpg.Books(friend)
    books.add(volume(theirs, 3))
    books.save()
    assert rpgfixes.Fixes(friend).record(theirs, [3]) == RECORD
    # o los importa sobre el índice que ya tiene
    own = tmp_path / "otro.json"
    index(own, volume(theirs, 3))
    assert rpgfixes.Fixes(own).merge(tmp_path / "para-un-amigo.json") == (1, 0)
    assert rpgfixes.Fixes(own).record(theirs, [3]) == RECORD


@pytest.mark.parametrize("text", ["esto no es json", "[]", "{}",
                                  '{"volumes": [], "kept": {"k": {"record": {}, "name": "x", "reviewed": true}}}'])
def test_a_damaged_index_is_never_overwritten_by_the_fixes(tmp_path, text):
    path = tmp_path / "rpg.json"
    path.write_text(text)
    with pytest.raises(rpgfixes.FixesError):
        rpgfixes.Fixes(path)
    assert path.read_text() == text
    books = rpg.Books(path)   # la aplicación, al guardar encima, deja antes una copia
    books.save()
    assert (tmp_path / "rpg.json.ilegible").read_text() == text


@pytest.mark.parametrize("typed, rank, number", [
    ("rm", "RM", 30), ("EX 25", "EX", 25), ("ex(20)", "EX", 20), ("Gd (10)", "GD", 10), ("75", "MN", 75),
    ("33", "", 33), ("shift x", "SHX", 150), ("shy 200", "SHY", 200), ("cl1000", "CL1000", 1000),
    ("class 3000", "CL3000", 3000), ("", "", None)])
def test_what_you_type_for_an_ability(typed, rank, number):
    assert model.parse_ability(typed) == R.Stat(rank, number)
    assert model.parse_ability(model.ability_text(R.Stat(rank, number))) == R.Stat(rank, number)


def test_nonsense_is_not_accepted():
    for typed in ("zz", "excelente", "rm treinta", "ex 20 30"):
        assert model.parse_ability(typed) is None


def test_sums_and_categories():
    good, text = model.sum_report(R.Statistics([R.Stat("EX", 20)] * 7, 80, 60))
    assert good and "Salud 80 ✓" in text
    good, text = model.sum_report(R.Statistics([R.Stat("EX", 20)] * 7, 70, None))
    assert not good and "✗ (suman 80)" in text and "suman 60" in text
    assert model.points("3,250") == (3250, False) and model.points("Varies") == (None, True)
    assert model.category(RECORD) == "A" and model.category(R.Record()) == "B"


def test_a_text_can_be_copied_to_another_character():
    record = R._decode(json.loads(json.dumps(R._encode(RECORD))))
    model.copy_block(record, 0, "powers", 0, 1)
    assert record.members[0].texts["powers"] == [("P", "words")]
    assert record.members[1].texts["powers"] == [("P", "words")]


def test_slider_steps_and_spanish_pieces():
    assert model.slider_text(6, "") == "RM 30" and model.slider_text(10, "un 120") == "UN 120"
    assert model.slider_text(0, "RM 30") == "" and model.slider_step("zz") == 0 and model.slider_step("rm") == 6
    record = R.Record([R.Member("A", background=[("Occupation", "None")], texts={"powers": [("Flight", "x" * 40)]})])
    wanted = model.pending(record)
    assert [english for _where, _label, english in wanted] == ["None", "Flight", "x" * 40]
    model.prefill(record.members[0])
    assert record.members[0].es_background == {"Occupation": "Ninguno"}
    assert [len(part) for part in model.chunks(model.pending(record), 20)] == [1, 1]
    wanted = model.pending(record)
    record.members[0].texts["powers"][0] = ("Flight", "changed")   # el inglés ha cambiado entretanto
    assert model.apply_translation(record, wanted, ["Vuelo", "texto"]) == 1
    assert record.members[0].es_texts["powers"] == [("Vuelo", "")]


def test_marks_of_blocks_and_forms_never_empty_the_index(tmp_path):
    """Con una marca de Equipamiento o de forma guardada, el índice dejaba de leerse y la aplicación salía sin libros."""
    mine = book(tmp_path / "mio")
    where = tmp_path / "rpg.json"
    index(where, volume(mine, 3, 5))
    fixes = rpgfixes.Fixes(where)
    fixes.set_belongs(mine, [3], "F3", 0, "Powers/A", [1])
    fixes.set_gear(mine, [3], "F3", 0, "Powers/A", True)
    fixes.set_form_data(mine, [3], "F3", 0, {"Original": {"Occupation": {"en": "King", "es": "Rey"}}})
    kept = [fixes.belongs(mine, [3], 0), fixes.gear(mine, [3], 0), fixes.form_data(mine, [3], 0)]
    assert all(kept)
    books = rpg.Books(where)
    assert [entry.name for _volume, entry in books.entries()] == ["F3", "F5"]
    books.save()   # y guardar el índice no las pierde
    assert [fixes.belongs(mine, [3], 0), fixes.gear(mine, [3], 0), fixes.form_data(mine, [3], 0)] == kept
    data = json.loads(where.read_text())
    data["volumes"][0]["entries"][1]["algo_nuevo"] = 1   # un campo de una versión posterior
    where.write_text(json.dumps(data))
    assert len(rpg.Books(where).entries()) == 2


def test_old_elements_get_an_internal_id_once_you_apply_the_previewed_conversion(tmp_path):
    mine = book(tmp_path / "mio")
    where = tmp_path / "rpg.json"
    index(where, volume(mine, 3))
    fixes = rpgfixes.Fixes(where)
    named = boosts.Element("Rifle", block="Powers/0", children=[boosts.Element("Rifle de asalto")])
    loose = boosts.Element("Rifle", block="Powers/0")
    yours = boosts.Element("Bola")
    fixes.set_elements(mine, [3], "F3", 0, [named, loose, yours])
    assert fixes.preview_ids() == 2   # probar sobre una copia no toca los datos: su manifestación y lo tuyo
    assert fixes.elements(mine, [3], 0) == [named, loose, yours]
    assert fixes.apply_ids() == 2
    after = fixes.elements(mine, [3], 0)
    assert after[0].children[0].id and after[2].id and not after[0].id and not after[1].id
    assert fixes.preview_ids() == 0 and fixes.apply_ids() == 0   # ya convertido: no vuelve a tocar nada


def test_old_block_splits_get_fused_and_typed_once_you_apply_the_previewed_conversion(tmp_path):
    mine = book(tmp_path / "mio")
    where = tmp_path / "rpg.json"
    index(where, volume(mine, 3))
    fixes = rpgfixes.Fixes(where)
    level = boosts.Element("Vuelo", block="Powers/0", level="EX 20")
    picture = boosts.Element("Vuelo", block="Powers/0", image="0123456789abcdef.png")
    attack = boosts.Element("Garras", damage="RM 30")
    fixes.set_elements(mine, [3], "F3", 0, [level, picture, attack])
    assert fixes.preview_tipos() == 3   # probar sobre una copia no toca los datos: funde el bloque y da tipo a todo
    assert fixes.elements(mine, [3], 0) == [level, picture, attack]
    assert fixes.apply_tipos() == 3
    after = fixes.elements(mine, [3], 0)
    assert len(after) == 2   # «level» y «picture» ya son uno solo
    assert after[0].level == "EX 20" and after[0].image == "0123456789abcdef.png" and after[0].tipo == "alteration"
    assert after[1].tipo == "attack"
    assert fixes.preview_tipos() == 0 and fixes.apply_tipos() == 0   # ya convertido: no vuelve a tocar nada
