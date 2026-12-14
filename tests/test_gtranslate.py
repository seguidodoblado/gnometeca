import io
import json
import re
import urllib.error

import pytest

from gnometeca import gtranslate
from gnometeca.handbook import Section
from gnometeca.translate import TranslationError


def body(*sentences: str) -> str:
    inner = json.dumps([None, [[[None, None, None, None, None, [[s, [s]] for s in sentences]]]]])
    return ")]}'\n\n123\n" + json.dumps([["wrb.fr", "MkEWBc", inner, None, None, None, "generic"]]) + "\n25\n[]\n"


def test_the_answer_is_read_and_the_request_carries_only_the_text():
    sent = []

    def opener(request, timeout):
        sent.append(request)
        return io.BytesIO(body("Hola.", "Adiós.").encode())
    assert gtranslate.request("Hello. Bye.", opener) == "Hola. Adiós."
    assert sent[0].full_url.startswith("https://translate.google.com/") and b"Hello" in sent[0].data
    with pytest.raises(TranslationError):
        gtranslate.parse("<html>Sorry</html>")


def test_a_refusal_is_explained():
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 429, "Too Many", None, None)
    with pytest.raises(TranslationError, match="más tarde"):
        gtranslate.request("Hello", opener)


def test_names_and_issue_numbers_come_back_as_they_were():
    asked = []

    def ask(text):
        asked.append(text)
        return "\n".join("ES " + line for line in text.split("\n"))
    sections = [Section("Ficha", [("p", "Abomination fought Hulk in #12."), ("p", "He is strong.")])]
    found = gtranslate.translate(sections, ["Abomination"], ask, 0)
    assert [value for _label, value in found[0].fields] == ["ES Abomination fought Hulk in #12.", "ES He is strong."]
    assert len(asked) == 1 and "Abomination" not in asked[0] and "#12" not in asked[0]
    lost = gtranslate.translate(sections, ["Abomination"], lambda text: "nada\nnada", 0)
    assert lost[0].fields[0][1] == "Abomination fought Hulk in #12."   # sin sus marcas, se queda en inglés


def test_a_long_field_keeps_the_pieces_that_translate_and_loses_only_the_one_that_does_not():
    # un campo largo, partido en dos trozos: el segundo trae un nombre cuya marca Google «pierde» al responder
    long_field = "Odin rules Asgard. " * 95 + "Loki watches quietly."
    sections = [Section("Ficha", [("p", long_field)])]

    def ask(text):
        out = text.replace("rules Asgard", "gobierna Asgard").replace("watches quietly", "observa en silencio")
        if "observa en silencio" in out:   # simula la marca de Loki perdida en la respuesta de ese trozo
            out = re.sub(r"XQ\d+X\s*observa en silencio", "observa en silencio", out)
        return out
    failed: set[str] = set()
    found = gtranslate.translate(sections, ["Odin", "Loki"], ask, 0, failed=failed)
    value = found[0].fields[0][1]
    assert "gobierna Asgard" in value and "Odin" in value   # el primer trozo sí se tradujo
    assert "Loki watches quietly." in value   # el segundo, al perder su marca, se queda en su inglés legible
    assert "XQ" not in value   # nunca una marca sin resolver visible
    assert failed == {long_field}


def test_long_and_joined_answers_are_asked_piece_by_piece():
    asked = []

    def joined(text):
        asked.append(text)
        return text.replace("\n", " ").upper()
    assert gtranslate.translate_texts(["one", "two"], joined, 0) == ["ONE", "TWO"] and len(asked) == 3
    long = "A sentence here. " * 300
    parts = gtranslate.pieces(long.strip())
    assert all(len(part) <= gtranslate.LIMIT and part.endswith(".") for part in parts)
    assert gtranslate.translate_texts([long], str.upper, 0) == [long.strip().upper()]


def test_a_first_word_google_leaves_in_lower_case_is_capitalized():
    assert gtranslate.capitalized("The hero.", "el héroe.") == "El héroe."
    assert gtranslate.capitalized('"He" flies.', "«él» vuela.") == "«Él» vuela."
    assert gtranslate.capitalized("and then", "y entonces") == "y entonces"
    assert gtranslate.capitalized("100", "100") == "100"
    assert gtranslate.translate_texts(["A man."], lambda _text: "un hombre.", 0) == ["Un hombre."]
