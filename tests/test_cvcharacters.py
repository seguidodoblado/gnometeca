import json
from datetime import datetime
from typing import ClassVar

from comic_identify import cvcharacters as cv
from comic_identify.universomarvel import UniversoMarvelIndex


def hit(ident, name, publisher="Marvel", aliases="", **more):
    return {"id": ident, "name": name, "publisher": {"name": publisher}, "aliases": aliases, **more}


def hits(*items):
    return [cv.parse_hit(item) for item in items]


def test_only_a_single_marvel_name_or_alias_opens_without_asking():
    found = hits(hit(1, "Aguila", "DC Comics"), hit(2, "Letha"), hit(3, "Other"))
    assert cv.clear_match(found, "Letha").ident == 2
    # dos de Marvel que se llaman así (uno por su alias): hay que elegir, aunque uno salga antes o aparezca más
    titania = hits(hit(1, "Titania", count_of_issue_appearances=391), hit(2, "Lascivious", aliases="Titania\nDavida"))
    assert cv.clear_match(titania, "Titania") is None
    aguila = hits(hit(1, "Aguila"), hit(2, "El Águila"))
    assert cv.clear_match(aguila, "Aguila") is None
    assert cv.clear_match(hits(hit(1, "Sentry", "Valiant")), "Sentry") is None
    assert cv.clear_match(hits(hit(1, "Rick Jones")), "Marvel Boy") is None


def test_marvel_goes_first_without_losing_the_rest():
    marvel, others = cv.ordered(hits(hit(1, "A", "DC Comics"), hit(2, "B"), {"id": 3, "name": "C", "publisher": None}))
    assert [h.ident for h in marvel] == [2] and [h.ident for h in others] == [1, 3]


def test_the_description_is_split_into_sections_with_powers_first():
    html = ("<p>Antes</p><h2>Origin</h2><p>Nació <a href='/x'>aquí</a>.</p><figure><figcaption>pie</figcaption>"
            "</figure><h3>Detalle</h3><ul><li>uno</li></ul><table><tr><td><p>tabla</p></td></tr></table>"
            "<h2>Vacío</h2><h2>Powers and Abilities</h2><p>Vuela.</p>")
    found = cv.parse_description(html)
    assert [section.title for section in found] == ["Powers and Abilities", "", "Origin"]
    assert found[2].blocks == [("p", "Nació aquí."), ("h", "Detalle"), ("li", "uno")]


def test_a_long_story_is_cut_between_blocks():
    blocks = [("p", "a" * 30), ("p", "b" * 30), ("p", "c" * 90), ("p", "d")]
    parts = cv.chunks(blocks, 70)
    assert [len(part) for part in parts] == [2, 1, 1] and [block for part in parts for block in part] == blocks


class Client:
    calls: ClassVar[list] = []

    def __init__(self, key):
        self.key = key

    def search_characters(self, text):
        Client.calls.append(text)
        return [hit(7, "Letha", real_name="Hellen", image={"small_url": "https://comicvine.gamespot.com/a.jpg"})]

    def character(self, ident):
        Client.calls.append(ident)
        return hit(ident, "Letha", description="<h2>Origin</h2><p>x</p>", powers=[{"name": "Agility"}],
                   first_appeared_in_issue={"name": "Blood", "issue_number": "9"})


def test_answers_are_cached_without_the_key(tmp_path):
    Client.calls = []
    cache = UniversoMarvelIndex(tmp_path / "comicvine.db")
    service = cv.ComicVineCharacters(cache, Client, interval=0)
    for _again in range(2):
        assert service.search("clave-secreta", "Letha")[0].real_name == "Hellen"
        found = service.character("clave-secreta", 7)
    assert Client.calls == ["Letha", 7]
    assert found.first_appearance == "Blood (#9)" and found.powers == ["Agility"]
    raw, when = cache.get_page("search:letha")
    assert isinstance(when, datetime) and b"clave-secreta" not in raw and json.loads(raw)


def test_images_only_come_from_comicvine(tmp_path):
    service = cv.ComicVineCharacters(UniversoMarvelIndex(tmp_path / "c.db"), Client, interval=0)
    for url in ("http://comicvine.gamespot.com/a.jpg", "https://evilgamespot.com/a.jpg", "file:///etc/passwd", ""):
        assert service.image("k", url) is None


def test_the_choice_is_remembered(tmp_path):
    cv.Choices(tmp_path / "c.json").choose("El Águila", 5)
    assert cv.Choices(tmp_path / "c.json").get("Aguila") == 5
    assert cv.Choices(tmp_path / "c.json").get("Letha") is None
