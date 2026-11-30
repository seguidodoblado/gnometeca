import sqlite3
import urllib.error

from comic_identify import tebeosfera as tb
from comic_identify.catalogview import (
    Collection,
    GcdSheet,
    chunks,
    failure_kind,
    gcd_issue_id,
    gcd_issues,
    gcd_page,
    gcd_view,
    group_originals,
    grouped,
    main_tab_label,
    marvel_view,
    neighbours,
    tebeosfera_issues,
    tebeosfera_view,
)
from comic_identify.gcd import GcdHit, GcdStory, IssueDetails
from comic_identify.tbficha import TbFicha
from comic_identify.universomarvel import (
    _SCHEMA,
    Entry,
    Ficha,
    SeriesIssue,
    Story,
    UniversoMarvelClient,
    UniversoMarvelIndex,
    UsaRef,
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


def test_the_marvel_view_only_shows_what_the_ficha_has():
    assert marvel_view(Ficha()).facts == [] and marvel_view(Ficha()).sections == []
    view = marvel_view(Ficha(title="Alf vol.1 nº 1", date_text="1988", pages=36, price_text="140 ptas.",
                             stories=[Story("Uno", "22 págs.", {"Guión": "A"}, [UsaRef("Alf #1", "usa/a.html")]),
                                      Story("")]))
    assert view.facts == [("Fecha", "1988"), ("Páginas", "36"), ("Precio", "140 ptas.")]
    assert [s.title for s in view.sections] == ["Uno (22 págs.)", "Historia 2"]
    assert [(line.label, line.text, line.url) for line in view.sections[0].lines] == [
        ("Guión", "A", ""), ("Original", "Alf #1", "https://fichas.universomarvel.com/usa/a.html")]


def test_each_original_gets_one_tab_and_the_mixed_usa_format_is_split():
    refs = [UsaRef("Alf #1", "usa/a.html"), UsaRef("Alf #2", "usa/b.html")]
    view = marvel_view(Ficha(stories=[Story("A", usa=refs), Story("B", usa=refs[:1])]))
    assert view.originals == [("Alf #1", "usa/a.html"), ("Alf #2", "usa/b.html")]
    assert main_tab_label(marvel_view(Ficha(title="Alf vol.1 nº 1", publisher="Forum"))) == "Forum nº 1"
    assert main_tab_label(marvel_view(Ficha(title="Un especial", publisher="Panini"))) == "Panini"
    mixed = marvel_view(Ficha(format="Grapa, 1.00 $, Editor, Sid Jacobson"))
    assert mixed.facts == [("Precio", "1.00 $"), ("Formato", "Grapa"), ("Edición", "Sid Jacobson")]
    assert marvel_view(Ficha(format="Tomo tapa blanda")).facts == [("Formato", "Tomo tapa blanda")]


def test_the_tebeosfera_view_gathers_title_publisher_and_only_the_sections_with_data():
    assert tebeosfera_view(TbFicha(series="Alf")).sections == []
    view = tebeosfera_view(TbFicha(series="Alf", number="1", count=11, imprint="Forum", publisher="Planeta",
                                   group="Planeta", year=1988, month=9, issue_title="Hola",
                                   credits={"Writer": "A"}, other_credits={"Supervisor": "B"}, genres=["Humor", "TV"]))
    assert (view.title, view.heading, view.publisher) == ("Alf #1 (de 11)", "Hola", "Forum · Planeta")
    assert view.facts == [("Fecha", "septiembre de 1988")]
    assert [(s.title, [(line.label, line.text) for line in s.lines]) for s in view.sections] == [
        ("Créditos", [("Guion", "A"), ("Supervisor", "B")]), ("Géneros", [("", "Humor, TV")])]


def test_tebeosfera_keeps_only_the_main_data_next_to_the_cover():
    view = tebeosfera_view(TbFicha(series="Alf", year=1988, pages=36, size="26 x 17 cm", city="Barcelona",
                                   legal_deposit="B. 1-88", credits={"CoverArtist": "C", "Writer": "A"}))
    assert [label for label, _value in view.facts] == ["Fecha", "Páginas"] and view.cover_credit == "C"
    assert [(s.title, [line.label for line in s.lines]) for s in view.sections] == [
        ("Créditos", ["Guion"]), ("Datos de la edición", ["Tamaño", "Ciudad", "Depósito legal"])]


def test_originals_are_grouped_by_series_and_the_unnumbered_ones_go_last():
    originals = [("Strange Tales vol.2 #1", "a"), ("Marvel Graphic Novel: Predator", "b"),
                 ("Cloak and Dagger vol.2 #1", "c"), ("Strange Tales vol.2 #2", "d"),
                 ("Cloak And Dagger vol.2 #2", "e")]
    assert [(name, [(short, page) for short, _full, page in issues]) for name, issues in group_originals(originals)] == [
        ("Strange Tales vol.2", [("#1", "a"), ("#2", "d")]),
        ("Cloak and Dagger vol.2", [("#1", "c"), ("#2", "e")]), ("", [("Marvel Graphic Novel: Predator", "b")])]
    assert group_originals([]) == []


def test_long_collections_are_split_in_ranges_and_short_ones_are_not():
    issues = tebeosfera_issues([tb.Issue(str(n), f"numeros/a_{n}.html") for n in range(1, 251)]
                               + [tb.Issue("variante_2", "numeros/a_variante_2.html")])
    assert issues[-1].label == "variante 2"
    assert chunks(issues[:100]) == ([], {})
    subpages, found = chunks(issues)
    assert [s.label for s in subpages] == ["1 – 100", "101 – 200", "201 – variante 2"]
    assert [issue for s in subpages for issue in found[s.page]] == issues


def test_previous_and_next_cross_ranges_only_where_every_issue_is_known():
    everything, part = ISSUES, ISSUES[:1]
    for site, expected in (("Tebeosfera", everything), ("Universo Marvel", part)):
        collection = Collection(site, None, everything, [], "tramo:0", part)
        assert collection.listed == part and collection.walkable == expected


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


def test_a_missing_page_and_a_timeout_are_told_apart_from_other_failures():
    def wrapped(cause):
        error = RuntimeError("x")
        error.__cause__ = cause
        return error

    not_found = urllib.error.HTTPError("u", 404, "Not Found", None, None)
    assert failure_kind(wrapped(not_found)) == "missing"
    for cause in (TimeoutError("read"), urllib.error.URLError(TimeoutError("connect"))):
        assert failure_kind(wrapped(cause)) == "timeout"
    assert failure_kind(wrapped(urllib.error.URLError("sin red"))) == "" and failure_kind(RuntimeError("x")) == ""


def test_gcd_issues_and_sheet_say_when_there_is_nothing_annotated():
    assert [(i.label, i.page) for i in gcd_issues([(5, "1"), (9, "[nn]")])] == [("1", "issue/5/"), ("s/n", "issue/9/")]
    assert gcd_issue_id(gcd_page(123)) == 123
    hit = GcdHit("Alf", "Forum", "1988–1989", "1", date="1988-09-00", issue_id=5, country="es", brand="Comics Forum")
    view = gcd_view(GcdSheet(hit, None))
    assert (view.title, view.publisher) == ("Alf #1", "Comics Forum · Forum")
    assert view.facts == [("Fecha", "1988-09"), ("Serie", "Alf (1988–1989)"), ("País", "ES")]
    assert [s.title for s in view.sections] == ["Historias y créditos"]
    stories = [GcdStory(is_cover=True, credits={"pencils": "A"}), GcdStory("Uno", credits={"script": "B"},
                                                                          inherited=True, characters="Alf")]
    view = gcd_view(GcdSheet(hit, IssueDetails(price="140 ESP", key_date="1988-09-00"), stories))
    assert view.facts[:2] == [("Fecha", "1988-09"), ("Precio", "140 ESP")]
    assert [(s.title, [line.text for line in s.lines]) for s in view.sections] == [
        ("Portada", ["A"]),
        ("Uno", ["B", "Créditos de la historia original que reimprime.", "Alf"])]
    assert [line.label for line in view.sections[1].lines] == ["Guion", "", "Personajes"]
