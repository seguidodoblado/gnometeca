import pytest
from test_translate import command

from gnometeca import quota, translate

ERROR = 'level=ERROR run={run} message="Failed to drain Session" cause="AI.Error: Free usage limit reached."\n'
BOOT = 'level=INFO run={run} message="location services booted" directory={folder} workspaceID=undefined\n'


def append(path, text):
    with path.open("a") as log:
        log.write(text)


def test_only_what_is_new_and_from_your_folder_counts(tmp_path):
    log, work = tmp_path / "opencode.log", tmp_path / "work"
    append(log, BOOT.format(run="a1", folder=work) + ERROR.format(run="a1"))
    watch = quota.Watch(work, log)
    assert not watch.exhausted()   # eso ya estaba
    append(log, BOOT.format(run="b2", folder=f"{work}-otra") + ERROR.format(run="b2"))
    assert not watch.exhausted()   # otro programa
    append(log, BOOT.format(run="c3", folder=work))
    assert not watch.exhausted()
    append(log, ERROR.format(run="c3").replace("\n", " small=true\n"))
    assert not watch.exhausted()   # un encargo accesorio
    line = ERROR.format(run="c3")
    append(log, line[:40])
    assert not watch.exhausted()   # a medio escribir
    append(log, line[40:])
    assert watch.exhausted() and not watch.exhausted()
    log.write_text(BOOT.format(run="d4", folder=work) + ERROR.format(run="d4"))   # se ha vuelto a empezar
    assert watch.exhausted()


def test_without_a_log_nothing_is_said(tmp_path):
    assert not quota.Watch(tmp_path, tmp_path / "no").exhausted()


def test_a_question_without_quota_ends_at_once_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    with pytest.raises(translate.TranslationError) as error:
        translate.ask(command(tmp_path), tmp_path / "work", "Hola, sin cuota", "fake/default", login_shell=False,
                      timeout=30)
    assert str(error.value) == quota.message()
