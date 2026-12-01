import os

import pytest

from comic_identify import handbook, rpgrecord

RPG = rpgrecord.Record([rpgrecord.Member(
    "LETHA", rpgrecord.Statistics([rpgrecord.Stat("EX", 20, True)] * 7, health=80, karma=60, resources="GD (10)"),
    [("Real Name", "Hellen")], {"powers": [("", "None.")]})])
SECTIONS = [handbook.Section("Biographical data", [("Real name", "Frank Castle")])]


def counting(monkeypatch, module, name, result):
    calls = []

    def read(*args, **_more):
        calls.append(args)
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(module, name, read)
    return calls


@pytest.mark.parametrize("module, reader, saved, result", [
    (rpgrecord, "read", "saved", RPG), (handbook, "read_record", "saved_record", SECTIONS)])
def test_a_record_is_read_once_and_again_only_if_the_book_or_the_reader_changes(tmp_path, monkeypatch, module, reader,
                                                                                saved, result):
    book, store = tmp_path / "libro.pdf", tmp_path / "records.db"
    book.write_bytes(b"uno")
    calls = counting(monkeypatch, module, reader, result)
    ask = getattr(module, saved)
    assert ask(store, str(book), [3, 4]) == result
    assert ask(store, str(book), [3, 4]) == result and len(calls) == 1   # igual que recién leída, tuplas incluidas
    ask(store, str(book), [5])
    assert len(calls) == 2   # otra ficha
    os.utime(book, ns=(1, 1))
    ask(store, str(book), [3, 4])
    ask(store, str(book), [3, 4])
    assert len(calls) == 3   # el archivo ha cambiado
    monkeypatch.setattr(module, "READER", module.READER + 1)
    ask(store, str(book), [3, 4])
    ask(store, str(book), [3, 4])
    assert len(calls) == 4   # el lector ha cambiado


@pytest.mark.parametrize("module, reader, saved, result", [
    (rpgrecord, "read", "saved", rpgrecord.Record()), (handbook, "read_record", "saved_record", [])])
def test_an_empty_or_failed_reading_is_not_saved(tmp_path, monkeypatch, module, reader, saved, result):
    book, store = tmp_path / "libro.pdf", tmp_path / "records.db"
    book.write_bytes(b"uno")
    calls = counting(monkeypatch, module, reader, result)
    for _again in range(2):
        getattr(module, saved)(store, str(book), [3])
    assert len(calls) == 2
    calls = counting(monkeypatch, module, reader, handbook.HandbookError("falla"))
    for _again in range(2):
        with pytest.raises(handbook.HandbookError):
            getattr(module, saved)(store, str(book), [3])
    assert len(calls) == 2


def test_a_damaged_store_does_not_stop_the_reading(tmp_path, monkeypatch):
    book, store = tmp_path / "libro.pdf", tmp_path / "records.db"
    book.write_bytes(b"uno")
    store.write_bytes(b"esto no es una base de datos")
    counting(monkeypatch, rpgrecord, "read", RPG)
    assert rpgrecord.saved(store, str(book), [3]) == RPG


def test_a_handbook_page_that_cannot_be_read_gives_no_partial_record(tmp_path, monkeypatch):
    monkeypatch.setattr(handbook, "page_image", lambda *_args: None)
    with pytest.raises(handbook.HandbookError):
        handbook.read_record(str(tmp_path / "libro.cbz"), [3])
