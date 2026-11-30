import sqlite3

from comic_identify.marvelview import ficha_facts, grouped, neighbours, story_heading
from comic_identify.universomarvel import (
    _SCHEMA,
    Entry,
    Ficha,
    SeriesIssue,
    Story,
    UniversoMarvelClient,
    UniversoMarvelIndex,
)

ISSUES = [SeriesIssue("A", "1", "esp/a1.html"), SeriesIssue("A", "2", "esp/a2.html"),
          SeriesIssue("B", "1", "esp/b1.html")]


def test_issues_are_grouped_by_their_table_in_page_order():
    assert [(title, [i.page for i in found]) for title, found in grouped(ISSUES)] == [
        ("A", ["esp/a1.html", "esp/a2.html"]), ("B", ["esp/b1.html"])]
    assert grouped([]) == []


def test_neighbours_stop_at_both_ends_and_ignore_a_page_outside_the_list():
    assert neighbours(ISSUES, "esp/a1.html") == (None, ISSUES[1])
    assert neighbours(ISSUES, "esp/a2.html") == (ISSUES[0], ISSUES[2])
    assert neighbours(ISSUES, "esp/b1.html") == (ISSUES[1], None)
    assert neighbours(ISSUES, "esp/otra.html") == (None, None)


def test_facts_and_story_headings_only_show_what_the_ficha_has():
    assert ficha_facts(Ficha()) == []
    assert ficha_facts(Ficha(date_text="1988", pages=36, price_text="140 ptas.")) == ["1988", "36 págs.", "140 ptas."]
    assert story_heading(Story("Uno", "22 págs."), 1) == "Uno (22 págs.)"
    assert story_heading(Story(""), 2) == "Historia 2"


def test_listing_reads_a_collection_page_once(tmp_path):
    asked = []

    def fetch(url):
        asked.append(url)
        return b'<table><caption>ALF</caption><tr><td><a href="esp/alff101.html">1</a></td></tr></table>'

    index = UniversoMarvelIndex(tmp_path / "um.db")
    client = UniversoMarvelClient(index, fetch)
    with sqlite3.connect(index.path) as db:
        db.executescript(_SCHEMA)
    entry = Entry("Forum", "", "Alf vol.1", "alff_v1.html")
    for _again in range(2):
        issues, subpages = client.listing(entry)
        assert [(i.group, i.label, i.page) for i in issues] == [("ALF", "1", "esp/alff101.html")] and subpages == []
    assert len(asked) == 1
