import json
import zipfile
from pathlib import Path

import pytest
from conftest import make_cover
from PIL import Image

from gnometeca import backup, handbook, rpg, rpgfixes, rpgimages, rpgworkshop, settings, translate
from gnometeca import rpgrecord as R


def setup(folder):
    folder.mkdir(exist_ok=True)
    book = folder / "MU1.pdf"
    book.write_bytes(b"uno")
    where = folder / "rpg.json"
    books = rpg.Books(where)
    books.add(handbook.Volume(str(book), 3, 1, [handbook.Entry("THOR", [3])]))
    books.save()
    return str(book), where


def picture(folder, seed=1, size=(600, 900)):
    path = folder / f"mia{seed}.png"
    make_cover(seed, size).save(path, "PNG")
    return path


def test_a_picture_is_copied_small_once_and_only_by_its_own_name(tmp_path):
    _book, where = setup(tmp_path / "a")
    source = picture(tmp_path, 1, (3000, 4500))
    before = source.read_bytes()
    name = rpgimages.add(where, source)
    assert rpgimages.add(where, source) == name and len(list(rpgimages.folder(where).iterdir())) == 1
    assert source.read_bytes() == before
    from PIL import Image
    assert max(Image.open(rpgimages.path(where, name)).size) == rpgimages.SIDE
    assert rpgimages.path(where, "../rpg.json") is None and rpgimages.path(where, "/etc/passwd") is None
    (tmp_path / "no.png").write_text("no soy una imagen")
    with pytest.raises(rpgimages.ImageError):
        rpgimages.add(where, tmp_path / "no.png")


def test_each_form_has_its_picture_or_the_main_one_and_they_survive_everything(tmp_path):
    book, where = setup(tmp_path / "a")
    main, frog = rpgimages.add(where, picture(tmp_path, 1)), rpgimages.add(where, picture(tmp_path, 2))
    fixes = rpgfixes.Fixes(where)
    fixes.set_image(book, [3], "THOR", 0, 0, main)   # sin ficha corregida
    assert fixes.record(book, [3]) is None and fixes.get(book, [3]) is None
    images = fixes.images(book, [3])
    assert rpgimages.choose(images, 0, 3) == main and rpgimages.choose(images, 1, 0) == ""
    fixes.set_image(book, [3], "THOR", 0, 3, frog)
    assert rpgimages.choose(fixes.images(book, [3]), 0, 3) == frog
    record = rpgfixes.with_images(R.Record([R.Member("THOR", R.Statistics(), form="A", others=[
        R.Form("B", R.Statistics())])]), {"0:0": main, "0:1": frog})
    fixes.put(book, [3], "THOR", record, reviewed=True)
    saved = json.loads(where.read_text())["volumes"][0]["entries"][0]
    assert saved["images"] == {"0:0": main, "0:1": frog} and '"image"' not in json.dumps(saved["record"])
    assert fixes.record(book, [3]) == record
    rpg.Books(where).save()   # la aplicación guarda su índice
    assert fixes.images(book, [3]) == saved["images"]
    fixes.remove(book, [3])   # volver a lo leído no quita las imágenes
    assert fixes.record(book, [3]) is None and fixes.images(book, [3]) == saved["images"]
    fixes.set_image(book, [3], "THOR", 0, 0, "")
    fixes.set_image(book, [3], "THOR", 0, 1, "")
    assert "images" not in where.read_text()


def test_the_zip_takes_the_pictures_to_another_computer_and_nothing_else(tmp_path):
    book, where = setup(tmp_path / "a")
    theirs, friend = setup(tmp_path / "b")
    name = rpgimages.add(where, picture(tmp_path))
    rpgimages.add(where, picture(tmp_path, 7))   # esta no la usa ninguna ficha
    rpgfixes.Fixes(where).set_image(book, [3], "THOR", 0, 0, name)
    package = tmp_path / "para-un-amigo.zip"
    assert rpgfixes.Fixes(where).export(package) == 1
    with zipfile.ZipFile(package) as zipped:
        assert sorted(zipped.namelist()) == ["rpg-images/" + name, "rpg.json"]
        assert str(tmp_path) not in zipped.read("rpg.json").decode()
    with zipfile.ZipFile(package, "a") as zipped:
        zipped.writestr("rpg-images/../../fuera.png", b"x")
        zipped.writestr("rpg-images/0000000000000000.png", b"no es lo que dice su nombre")
    assert rpgfixes.Fixes(friend).merge(package) == (1, 0)
    assert rpgimages.path(friend, name) is not None and rpgfixes.Fixes(friend).images(theirs, [3]) == {"0:0": name}
    assert [p.name for p in rpgimages.folder(friend).iterdir()] == [name]
    assert not (tmp_path / "fuera.png").exists() and not (tmp_path / "b" / "fuera.png").exists()


def test_backups_keep_the_pictures_and_bring_them_back_where_they_are_missing(tmp_path, monkeypatch):
    book, where = setup(tmp_path / "datos")
    monkeypatch.setattr(settings, "RPG_INDEX", where)
    for attribute in ("CONFIG_FILE", "LIBRARY_DB", "GCD_DB", "UNIVERSOMARVEL_DB", "TEBEOSFERA_DB", "RENAME_LOG",
                      "METADATA_LOG", "GCSTAR_LOG", "HANDBOOK_INDEX", "HANDBOOK_TRANSLATIONS", "RPG_TRANSLATIONS",
                      "COMICVINE_CHOICES", "COMICVINE_TRANSLATIONS"):
        monkeypatch.setattr(settings, attribute, tmp_path / "datos" / f"no-{attribute}")
    name = rpgimages.add(where, picture(tmp_path))
    rpgfixes.Fixes(where).set_image(str(book), [3], "Hulk", 0, 0, name)   # solo se copian las que usa una ficha
    archive = backup.create(tmp_path / "copias", backup.MANUAL)
    stored = rpgimages.path(where, name)
    content = stored.read_bytes()
    stored.unlink()
    restored = backup.restore(archive)
    assert f"rpg-images/{name}" in restored.restored and rpgimages.path(where, name).read_bytes() == content
    assert not list(Path(stored.parent).glob("*.restaurando"))


def test_older_pictures_become_webp_and_the_records_point_to_the_new_ones(tmp_path):
    index = tmp_path / "rpg.json"
    old = "0123456789abcdef.png"
    rpgimages.folder(index).mkdir()
    Image.effect_noise((300, 300), 40).convert("RGBA").save(rpgimages.folder(index) / old)
    index.write_text(json.dumps({"volumes": [], "kept": {"libro": {"images": {"0:0": old}}}}))
    count, saved = rpgimages.to_webp(index)
    new = json.loads(index.read_text())["kept"]["libro"]["images"]["0:0"]
    assert count == 1 and saved > 0 and new.endswith(".webp") and rpgimages.path(index, new)
    assert rpgimages.unused(index) == [rpgimages.folder(index) / old]   # la original queda, para la papelera
    assert old in index.with_name("rpg.json.antes-de-webp").read_text()
    assert rpgimages.to_webp(index) == (0, 0)


def test_a_spanish_name_finds_the_record_in_the_game_and_in_the_handbook(tmp_path):
    _book, where = setup(tmp_path / "datos")
    books = rpg.Books(where)
    assert books.find(["Dios del Trueno"]) == []
    saved = translate.Translations(where.with_name("rpg-es.json"))
    saved.set_member_name("MU1.pdf:3:0", "Dios del Trueno")
    # puesto sobre lo leído, vale también para la ficha corregida; y al revés
    assert saved.member_name("MU1.pdf:3:fixed:0") == "Dios del Trueno"
    assert [entry.name for _v, entry in books.find(["dios del trueno"])] == ["THOR"]
    assert books.suggest("trúeno") == ["THOR"] and books.suggest("tho") == ["THOR"]
    saved.set_member_name("MU1.pdf:3:fixed:0", "")
    assert books.find(["Dios del Trueno"]) == [] and not saved.names()

    guide = handbook.Handbook(tmp_path / "handbook.json")
    guide.add(handbook.Volume("a.cbz", 1, 1, [handbook.Entry("ABSORBING MAN", [4, 5])]))
    translate.Translations(tmp_path / "handbook-es.json").set_name("ABSORBING MAN:4,5", "Hombre Absorbente")
    assert [entry.name for _v, entry in guide.find(["Hombre Absorbente"])] == ["ABSORBING MAN"]
    assert guide.suggest("absorbente") == ["ABSORBING MAN"]


def test_spanish_names_follow_their_character_and_stay_out_of_the_record(tmp_path):
    saved = translate.Translations(tmp_path / "rpg-es.json")
    two = R.Record([R.Member("A", background=[("Height", "1")], es_name="Uno"),
                    R.Member("B", background=[("Height", "2")], es_name="Dos")])
    rpgworkshop.write_names(two, R.Record(), saved, "x.pdf:1:fixed")
    one = R.Record([R.Member("B", background=[("Height", "2")], es_name="Dos")])
    rpgworkshop.write_names(one, two, saved, "x.pdf:1:fixed")
    assert saved.member_name("x.pdf:1:0") == "Dos" and not saved.member_name("x.pdf:1:fixed:1")
    book, where = setup(tmp_path / "datos")
    rpgfixes.Fixes(where).put(book, [3], "THOR", two, True)
    assert "es_name" not in where.read_text() and "Dos" not in where.read_text()


def test_each_form_has_its_spanish_name_and_is_offered_for_translation(tmp_path):
    saved = translate.Translations(tmp_path / "rpg-es.json")

    def thor(first="", second=""):
        return R.Record([R.Member("THOR", R.Statistics(), others=[R.Form("Hela-Cursed", R.Statistics(), es_name=second)],
                                  es_form=first)])
    wanted = [item for item in rpgworkshop.pending(thor()) if item[0][1] == "form"]
    assert [english for _where, _label, english in wanted] == ["Hela-Cursed"]
    record = thor()
    assert rpgworkshop.apply_translation(record, wanted, ["Maldito por Hela"]) == 1
    assert record.members[0].forms[1].es_name == "Maldito por Hela"
    rpgworkshop.write_names(record, thor(), saved, "x.pdf:1:fixed")
    again = thor()
    rpgworkshop.read_names(again, saved, "x.pdf:1")   # vale sobre lo leído y sobre la ficha corregida
    assert again.members[0].others[0].es_name == "Maldito por Hela" and not again.members[0].es_name
    one = R.Record([R.Member("THOR", R.Statistics())])
    rpgworkshop.write_names(one, record, saved, "x.pdf:1:fixed")   # quitada la forma, su nombre se olvida
    assert not saved.names()
    book, where = setup(tmp_path / "datos")
    rpgfixes.Fixes(where).put(book, [3], "THOR", record, True)
    assert "es_name" not in where.read_text() and "Maldito" not in where.read_text()
    translate.Translations(where.with_name("rpg-es.json")).set_name("MU1.pdf:3:0#1", "Maldito por Hela")
    assert rpg.Books(where).find(["Maldito por Hela"]) == []   # no es un nombre del personaje
    assert rpgworkshop.form_label("", 0) == "Base" and rpgworkshop.form_label("", 1).endswith("2")


def test_a_block_or_the_whole_record_can_be_translated_again():
    def record():
        return R.Record([R.Member("A", texts={"powers": [("Flight", "He flies.")], "history": [("", "Born.")]},
                                  es_texts={"powers": [("Vuelo", "mal")], "history": [("", "Nacido.")]})])
    one = record()
    assert not rpgworkshop.pending(one) and len(rpgworkshop.everything(one)) == 3
    wanted = rpgworkshop.of_block(one, 0, "powers", 0)
    assert [english for _where, _label, english in wanted] == ["Flight", "He flies."]
    assert one == record()   # pedirlo no borra nada: si falla, queda lo de antes
    assert rpgworkshop.apply_translation(one, wanted, ["Volar", "Vuela."], True) == 2
    assert one.members[0].es_texts == {"powers": [("Volar", "Vuela.")], "history": [("", "Nacido.")]}
