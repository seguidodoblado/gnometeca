from pathlib import Path

import pytest
from test_translate import command

from gnometeca import layouts, textlayout, translate

PROSE = " ".join(f"Esta es la frase número {n} y cuenta algo del Dr. Extraño sin ninguna marca de lista." for n in range(1, 10))
MODEL = "fake/default"


def test_sentences_keep_abbreviations_whole():
    assert len(textlayout.sentences(PROSE)) == 9 and textlayout.wants_help(PROSE)


def test_a_plan_only_says_where_to_cut():
    found = textlayout.planned(PROSE, [[2, "t"], [4, "l"], [6, "l"], [8, "p"]])
    assert [(b.item, bool(b.bold)) for b in found] == [(False, False), (False, True), (False, False), (True, False),
                                                       (True, False), (False, False)]
    assert " ".join(PROSE[b.start:b.end] for b in found) == PROSE


@pytest.mark.parametrize("plan", [[], [[1, "p"]], [[99, "p"]], [[2, "x"]], [[2, "p"], [2, "l"]], [["2", "p"]], "no"])
def test_a_wrong_or_empty_plan_leaves_the_text(plan):
    assert textlayout.planned(PROSE, plan) == []


def test_what_you_keep_is_applied_only_while_the_text_is_the_same(tmp_path):
    kept = layouts.Layouts(tmp_path / "layouts.json")
    blocks = textlayout.planned(PROSE, [[4, "p"]])
    kept.update({PROSE: blocks})
    again = layouts.Layouts(tmp_path / "layouts.json")
    assert again.get(PROSE) == blocks and again.get(PROSE + " Más.") == []
    again.update({}, forget=[PROSE])
    assert layouts.Layouts(tmp_path / "layouts.json").get(PROSE) == []


def test_saved_cuts_that_would_lose_words_are_ignored():
    assert layouts._checked("uno dos tres", [[0, 3, False, 0], [8, 12, False, 0]]) == []


def test_the_assistant_gets_numbered_sentences_and_answers_with_numbers(tmp_path, monkeypatch):
    asked = []

    def answer(_command, _work, prompt, *_args):
        asked.append(prompt)
        return "Claro: [[[1, \"p\"], [5, \"p\"]]]"
    monkeypatch.setattr(translate, "ask", answer)
    found = layouts.arrange([], tmp_path, [PROSE], MODEL)
    assert len(found[PROSE]) == 2 and '[5, "Esta es la frase número 5' in asked[0]
    monkeypatch.setattr(translate, "ask", lambda *_args: "No sé")
    with pytest.raises(translate.TranslationError):
        layouts.arrange([], tmp_path, [PROSE], MODEL)


def test_a_permission_request_stops_it(tmp_path):
    with pytest.raises(translate.TranslationError, match="maquetación"):
        layouts.arrange(command(tmp_path), Path(tmp_path / "work"), [PROSE + " Esto pide permiso."], MODEL,
                        login_shell=False, timeout=30)


def test_very_long_records_go_in_several_requests_and_what_arrived_is_kept(tmp_path, monkeypatch):
    long = [PROSE + f" Texto {n}." for n in range(3)]
    assert [len(group) for group in layouts.batches(long, len(long[0]) * 2)] == [2, 1]
    monkeypatch.setattr(layouts, "BATCH", 1)
    monkeypatch.setattr(layouts, "batches", lambda texts: [[text] for text in texts])
    answers = iter(['[[[5, "p"]]]', "No sé"])
    monkeypatch.setattr(translate, "ask", lambda *_args: next(answers))
    why = []
    assert list(layouts.arrange([], tmp_path, long, MODEL, failed=why.append)) == [long[0]] and why
