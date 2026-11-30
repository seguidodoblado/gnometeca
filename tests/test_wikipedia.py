import json

import pytest

from comic_identify.universomarvel import UniversoMarvelIndex
from comic_identify.wikiarticle import parse_article
from comic_identify.wikipedia import (
    Fetcher,
    WikipediaClient,
    WikipediaError,
    clean_name,
    parse_search,
)


def response(*pages):
    return json.dumps({"query": {"pages": {str(n): {"index": n, "title": title, "extract": extract,
                                                   "fullurl": f"https://es.wikipedia.org/wiki/{n}", **extra}
                                          for n, (title, extract, extra) in enumerate(pages, 1)}}}).encode()


def titles(name, *pages):
    found = parse_search(response(*pages), name)
    return [a.title for a in found.clear], [a.title for a in found.possible]


def test_an_article_is_clear_only_when_its_subject_is_that_name():
    hero = "es un superhéroe ficticio de Marvel Comics."
    assert titles("Sasquatch", ("Sasquatch (cómic)", f"Sasquatch {hero}", {})) == (["Sasquatch (cómic)"], [])
    assert titles("Estrella del Norte", ("Northstar", f"Northstar o Estrella del Norte\u200b {hero}", {})) == (
        ["Northstar"], [])
    assert titles("Rick Jones", ("Rick Jones", f'Richard "Rick" Jones {hero}', {}))[0] == ["Rick Jones"]
    # Wikipedia responde con otro personaje que lo nombra más adelante: no es él, solo se ofrece
    assert titles("Kid Colt", ("Rawhide Kid", f"El Rawhide Kid {hero} Se cruzó con Kid Colt.", {})) == (
        [], ["Rawhide Kid"])


def test_a_character_from_outside_marvel_is_found_when_it_is_clearly_him():
    intro = "Kull de Atlantis o Kull el Conquistador es un personaje ficticio creado por Robert E. Howard."
    kull = ("Kull de Atlantis", intro, {})
    kraken = ("Kraken (Marvel Comics)", "Kraken es un nombre compartido por varios personajes en Marvel Comics.", {})
    assert titles("Kull", kull, kraken) == (["Kull de Atlantis"], ["Kraken (Marvel Comics)"])
    # ni una película, ni un tocayo que no es un personaje, ni uno que no sale el primero
    film = ("Kull el Conquistador", "Kull el Conquistador es una película sobre un personaje de Howard.", {})
    person = ("Kull", "Kull es un biosemiólogo estonio.", {})
    assert titles("Kull", film) == titles("Kull", person) == ([], [])
    assert titles("Kull", kraken, kull)[0] == []


def test_suggestions_that_never_name_him_are_dropped_when_some_do():
    kraken = ("Kraken", "Kraken es un personaje de Marvel Comics.", {})
    rival = ("Thulsa", "Thulsa es un villano de Marvel enemigo de Kull.", {})
    assert titles("Kull", kraken, rival)[1] == ["Thulsa"]
    assert titles("Kull", kraken)[1] == ["Kraken"]   # si ninguno lo nombra, se ofrecen igual


def test_disambiguation_pages_and_articles_not_about_marvel_beings_are_dropped():
    assert titles("Aurora", ("Aurora", "Aurora puede referirse a un personaje de Marvel.",
                             {"pageprops": {"disambiguation": ""}}),
                  ("Aurora (mitología)", "Aurora es la diosa romana del amanecer.", {}),
                  ("ALF", "ALF es una telecomedia estadounidense.", {})) == ([], [])


def test_an_empty_answer_finds_nothing_and_a_broken_one_is_an_error():
    assert parse_search(b'{"batchcomplete":""}', "X").clear == []
    for broken in (b"<html>", b'{"error":{"info":"maxlag"}}'):
        with pytest.raises(WikipediaError):
            parse_search(broken, "X")


def test_each_name_is_searched_once_and_without_its_parentheses(tmp_path):
    asked = []

    def fetch(url):
        asked.append(url)
        return response(("Puck (cómic)", "Puck es un superhéroe de Marvel Comics.", {}))

    client = WikipediaClient(UniversoMarvelIndex(tmp_path / "um.db"), fetch)
    assert clean_name("Capitán Marvel (II) (flashback)") == "Capitán Marvel"
    for name in ("Puck", "Puck (flashback)"):
        assert [a.title for a in client.search(name).clear] == ["Puck (cómic)"]
    assert len(asked) == 1 and "gsrsearch=Puck+Marvel" in asked[0]


ARTICLE = """<div class="mw-parser-output"><div class="hatnote">No confundir</div>
<table class="infobox"><tbody><tr><th colspan="2">Puck</th></tr>
<tr><td colspan="2"><a href="/wiki/Archivo:P.jpg"><img src="//thumb.wikimedia.org/p.jpg" width="250"></a></td></tr>
<tr><th>Creado por</th><td><style>.x{}</style>John Byrne<sup class="reference">[1]</sup><br>Otro</td></tr>
<tr><th colspan="2">Universo</th></tr><tr><th>Raza</th><td>Humano</td></tr>
<tr><th colspan="2">[editar]</th></tr></tbody></table>
<p>Puck es un <b>superhéroe</b> (<i>ficticio</i> ).</p>
<div class="mw-heading mw-heading2"><h2>Poderes</h2></div><h3>Fuerza</h3><p>Mucha.</p><ul><li>Salta</li></ul>
<h3>Vacío</h3><table class="wikitable"><tr><td>tabla</td></tr></table>
<h2>Referencias</h2><p>no</p><ol class="references"><li>no</li></ol></div>"""


def test_an_article_keeps_its_infobox_lead_and_sections_without_the_web_only_parts():
    page = parse_article(ARTICLE, "Puck")
    assert page.image == "https://thumb.wikimedia.org/p.jpg"
    assert page.image_page == "https://es.wikipedia.org/wiki/Archivo:P.jpg"
    assert page.facts[:3] == [("Creado por", "John Byrne\nOtro"), ("", "Universo"), ("Raza", "Humano")]
    assert page.lead == [("p", "Puck es un superhéroe (ficticio).")]
    assert [(s.title, s.blocks) for s in page.sections] == [
        ("Poderes", [("h", "Fuerza"), ("p", "Mucha."), ("li", "Salta")])]


def test_the_article_is_asked_once_and_images_only_come_from_wikimedia(tmp_path):
    asked = []

    def fetch(url):
        asked.append(url)
        return json.dumps({"parse": {"title": "Puck", "text": ARTICLE}}).encode()

    client = WikipediaClient(UniversoMarvelIndex(tmp_path / "um.db"), fetch)
    assert client.article("Puck").title == client.article("Puck").title == "Puck"
    assert len(asked) == 1 and "action=parse" in asked[0]
    with pytest.raises(WikipediaError):
        Fetcher(0).get("https://wikimedia.org.example.com/x.jpg")
