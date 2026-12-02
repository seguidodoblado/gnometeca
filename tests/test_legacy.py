"""La migración desde cuando la aplicación se llamaba Comic Identify."""
import os

import pytest

from gnometeca import backup, legacy


@pytest.fixture
def home(tmp_path, monkeypatch):
    for variable, folder in (("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache")):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(variable, str(tmp_path / folder))
    return tmp_path


def _old_install(home):
    config = home / "config" / "comic-identify"
    data = home / "data" / "comic-identify"
    cache = home / "cache" / "comic-identify"
    for folder in (config, data / "rpg-images", cache / "webkit"):
        folder.mkdir(parents=True)
    (config / "config.json").write_text('{"api_key": "secreta"}')
    (config / "config.json").chmod(0o600)
    (data / "rpg.json").write_text('{"books": []}')
    (data / "rpg-images" / "a.png").write_bytes(b"png")
    (cache / "webkit" / "x").write_text("cache")


def test_the_old_folders_move_with_everything_inside_and_the_same_permissions(home):
    _old_install(home)
    notes = legacy.migrate()
    assert len(notes) == 3 and all("->" in note for note in notes)
    assert not (home / "config" / "comic-identify").exists()
    assert (home / "config" / "gnometeca" / "config.json").read_text() == '{"api_key": "secreta"}'
    assert (home / "config" / "gnometeca" / "config.json").stat().st_mode & 0o777 == 0o600   # la clave sigue protegida
    assert (home / "data" / "gnometeca" / "rpg.json").read_text() == '{"books": []}'
    assert (home / "data" / "gnometeca" / "rpg-images" / "a.png").read_bytes() == b"png"
    assert (home / "cache" / "gnometeca" / "webkit" / "x").read_text() == "cache"


def test_a_second_run_does_nothing(home):
    _old_install(home)
    legacy.migrate()
    assert legacy.migrate() == []


def test_with_nothing_old_nothing_is_created(home):
    assert legacy.migrate() == []
    assert not any((home / folder / "gnometeca").exists() for folder in ("config", "data", "cache"))


def test_if_the_new_folder_already_exists_nothing_is_mixed_or_overwritten(home):
    _old_install(home)
    (home / "data" / "gnometeca").mkdir()
    (home / "data" / "gnometeca" / "rpg.json").write_text("lo nuevo")
    notes = legacy.migrate()
    assert any("ya existe" in note for note in notes)
    assert (home / "data" / "gnometeca" / "rpg.json").read_text() == "lo nuevo"
    assert (home / "data" / "comic-identify" / "rpg.json").read_text() == '{"books": []}'   # la antigua, intacta
    assert (home / "config" / "gnometeca" / "config.json").is_file()   # y lo demás sí se mueve


def test_a_failure_moving_is_reported_and_loses_nothing(home, monkeypatch):
    _old_install(home)

    def broken(_old, _new):
        raise PermissionError("sin permiso")
    monkeypatch.setattr(os, "rename", broken)
    notes = legacy.migrate()
    assert len(notes) == 3 and all("no se pudo mover" in note for note in notes)
    assert (home / "data" / "comic-identify" / "rpg.json").is_file()


def test_backups_made_with_the_old_name_are_still_listed_and_restored(tmp_path):
    folder = tmp_path / "datos"
    folder.mkdir()
    source = folder / "rpg.json"
    source.write_text('{"books": ["thor"]}')
    sources = {"rpg.json": source}
    made = backup.create(tmp_path / "copias", backup.MANUAL, sources)
    old = made.with_name(made.name.replace(backup.PREFIX, backup.LEGACY_PREFIX))
    made.rename(old)   # como la dejó la versión que se llamaba Comic Identify
    assert [info.path for info in backup.list_backups(tmp_path / "copias")] == [old]
    source.write_text("estropeado")
    result = backup.restore(old, sources)
    assert result.restored == ["rpg.json"] and source.read_text() == '{"books": ["thor"]}'
