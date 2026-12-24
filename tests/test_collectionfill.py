import zipfile

from covers import jpeg, make_cover

from gnometeca.collectionfill import (
    IssueRef,
    Pairing,
    changes_for,
    pair_files,
    resolve_pairing,
    series_issues,
    write_pairings,
)
from gnometeca.comicinfo import read_info
from gnometeca.gcd import GcdHit
from gnometeca.identify import Candidate
from gnometeca.tebeosfera import Issue as TbIssue
from gnometeca.umficha import Ficha, SeriesIssue, Story, UsaRef
from gnometeca.universomarvel import Subpage, UsaInfo


class FakeGcd:
    def __init__(self, numbers, hits):
        self._numbers, self._hits = numbers, hits

    def numbers_of(self, series_id):
        assert series_id == 42
        return self._numbers

    def issue_by_id(self, issue_id):
        return self._hits.get(issue_id)


class FakeMarvel:
    def __init__(self, pages):
        self._pages = pages   # page -> (issues, subpages)
        self.fichas, self.covers = {}, {}
        self.usa_calls = []
        self._usa_result = None

    def listing(self, entry, sub=None):
        return self._pages[sub.page if sub else entry.page]

    def ficha(self, page):
        return self.fichas[page]

    def cover(self, image):
        return self.covers[image]

    def usa_info(self, refs, spanish_page):
        self.usa_calls.append((refs, spanish_page))
        return self._usa_result


class FakeTebeosfera:
    def __init__(self, issues):
        self._issues = issues

    def issues(self, entry):
        return self._issues


class FakeComicVine:
    def __init__(self, items):
        self._items = items
        self.calls = []

    def volume_issues(self, volume_id, limit=100, offset=0):
        assert volume_id == 7
        self.calls.append(offset)
        return self._items[offset:offset + limit], len(self._items)


def test_series_issues_from_gcd_uses_numbers_of_and_normalizes_leading_zeros():
    gcd = FakeGcd([(1, "01"), (2, "02"), (3, "[nn]")], {})
    series = Candidate("Alf", "GCD", series_id=42)
    assert series_issues(series, gcd=gcd) == [IssueRef("1", 1), IssueRef("2", 2), IssueRef("[nn]", 3)]


def test_series_issues_from_marvel_walks_every_subpage():
    first = SeriesIssue("Alf", "1", "esp/alf01.html")
    second = SeriesIssue("Alf", "2", "esp/alf02.html")
    marvel = FakeMarvel({
        "serie/alf.html": ([first], [Subpage("1-100", "serie/alf_1.html")]),
        "serie/alf_1.html": ([second], []),
    })
    series = Candidate("Alf", "Universo Marvel", extra={"index_publisher": "Forum", "section": "",
                                                        "page": "serie/alf.html"})
    assert series_issues(series, marvel=marvel) == [IssueRef("1", first), IssueRef("2", second)]


def test_series_issues_from_tebeosfera():
    tb_issue = TbIssue("1", "numeros/alf_1.html")
    series = Candidate("Alf", "Tebeosfera", extra={"slug": "alf", "title": "Alf", "year": "", "index_publisher": ""})
    assert series_issues(series, tebeosfera=FakeTebeosfera([tb_issue])) == [IssueRef("1", tb_issue)]


def test_series_issues_from_comicvine_normalizes_the_issue_number():
    item = {"issue_number": "07"}
    series = Candidate("Alf", "ComicVine", extra={"volume_id": "7"})
    assert series_issues(series, comicvine=FakeComicVine([item])) == [IssueRef("7", item)]


def test_series_issues_from_comicvine_recorre_todas_las_paginas():
    """ComicVine limita cada consulta a 100 (ignora un `limit` mayor) y ordena el número como texto, no
    numéricamente: con una serie larga (p. ej. 145 números), un número cualquiera puede quedar fuera de la
    primera página si no se recorren todas (issue #63: «Nightwing» #6 no aparecía ni emparejado ni buscando a
    mano, mientras que #1 sí, por quedar antes en ese orden alfabético)."""
    items = [{"issue_number": str(number)} for number in range(1, 146)]
    series = Candidate("Nightwing", "ComicVine", extra={"volume_id": "7"})
    comicvine = FakeComicVine(items)
    found = series_issues(series, comicvine=comicvine)
    assert len(found) == 145
    assert IssueRef("6", items[5]) in found
    assert comicvine.calls == [0, 100]


def test_series_issues_from_a_resolved_comicvine_issue_candidate():
    """«Metadatos colección» parte de un candidato ya resuelto (el único con número), no de la serie sin elegir
    número: antes el volumen solo quedaba en ese candidato de serie y se perdía al resolver un número (issue #63:
    sin él, ComicVine no podía volver a listar ningún número y todo quedaba sin emparejar)."""
    from gnometeca.identify import comicvine_issue_candidate

    issue = comicvine_issue_candidate({"issue_number": "7", "volume": {"id": 7, "name": "Alf"}})
    item = {"issue_number": "07"}
    assert series_issues(issue, comicvine=FakeComicVine([item])) == [IssueRef("7", item)]


def test_pair_files_matches_unique_numbers_and_sets_aside_the_rest(tmp_path):
    issues = [IssueRef("1", 10), IssueRef("2", 20), IssueRef("3", 30)]
    one = tmp_path / "Alf 01.cbz"
    two = tmp_path / "Alf 02.cbz"
    repeated_a = tmp_path / "Alf 03 (a).cbz"
    repeated_b = tmp_path / "Alf 03 (b).cbz"
    no_number = tmp_path / "Alf especial.cbz"
    unknown = tmp_path / "Alf 99.cbz"
    for path in (one, two, repeated_a, repeated_b, no_number, unknown):
        path.touch()

    paired, unmatched = pair_files([one, two, repeated_a, repeated_b, no_number, unknown], issues)

    assert {(p.path, p.number, p.ref) for p in paired} == {(one, "1", 10), (two, "2", 20)}
    assert set(unmatched) == {repeated_a, repeated_b, no_number, unknown}


def test_resolve_pairing_from_gcd_has_no_cover_similarity():
    hit = GcdHit(series="Alf", publisher="Forum", years="1988", number="1", issue_id=99, series_id=42)
    gcd = FakeGcd([], {99: hit})
    series = Candidate("Alf", "GCD", series_id=42)
    pairing = Pairing(path=None, number="1", ref=99)

    candidate = resolve_pairing(series, pairing, gcd=gcd)

    assert candidate is not None and candidate.number == "1" and candidate.similarity is None


def test_resolve_pairing_from_gcd_returns_none_when_the_issue_is_missing():
    gcd = FakeGcd([], {})
    pairing = Pairing(path=None, number="1", ref=123)

    assert resolve_pairing(Candidate("Alf", "GCD", series_id=42), pairing, gcd=gcd) is None


def test_resolve_pairing_from_marvel_compares_the_files_own_cover(tmp_path):
    cover = jpeg(make_cover(1))
    comic = tmp_path / "Alf 01.cbz"
    with zipfile.ZipFile(comic, "w") as archive:
        archive.writestr("01.jpg", cover)

    issue = SeriesIssue("Alf", "1", "esp/alf01.html")
    marvel = FakeMarvel({})
    marvel.fichas["esp/alf01.html"] = Ficha(title="Alf nº 1", cover_image="portada.jpg")
    marvel.covers["portada.jpg"] = cover   # la misma portada: debe salir una similitud alta

    series = Candidate("Alf", "Universo Marvel", extra={"index_publisher": "Forum", "section": "",
                                                        "page": "serie/alf.html"})
    pairing = Pairing(path=comic, number="1", ref=issue)

    candidate = resolve_pairing(series, pairing, marvel=marvel)

    assert candidate is not None and candidate.similarity is not None and candidate.similarity > 0.9


def test_resolve_pairing_from_marvel_fills_in_the_rest_of_the_creative_team_from_the_usa_original(tmp_path):
    """La ficha española solo trae traducción y rotulación: guion, lápiz, tinta y color salen de seguir el enlace
    al original USA de cada historia, igual que al etiquetar un solo archivo con «Metadatos» (issue #63)."""
    comic = tmp_path / "Alf 01.cbz"
    with zipfile.ZipFile(comic, "w") as archive:
        archive.writestr("01.jpg", jpeg(make_cover(1)))

    issue = SeriesIssue("Alf", "1", "esp/alf01.html")
    marvel = FakeMarvel({})
    marvel.fichas["esp/alf01.html"] = Ficha(title="Alf nº 1", stories=[
        Story("Una historia", credits={"Traducción": "Salvador Dulcet"}, usa=[UsaRef("Alf #1", "usa/alf001.html")])])
    marvel._usa_result = UsaInfo({"Writer": "Stan Lee", "Penciller": "Jack Kirby", "Inker": "", "Colorist": ""}, [], [], [],
                                 ["- «Una historia» (Alf #1): Guion Stan Lee"], "Mr. Fantástico convoca al equipo.")

    series = Candidate("Alf", "Universo Marvel", extra={"index_publisher": "Forum", "section": "",
                                                        "page": "serie/alf.html"})
    pairing = Pairing(path=comic, number="1", ref=issue)

    candidate = resolve_pairing(series, pairing, marvel=marvel)

    assert marvel.usa_calls == [([("usa/alf001.html", "Alf #1")], "esp/alf01.html")]
    assert (candidate.extra["Writer"], candidate.extra["Penciller"]) == ("Stan Lee", "Jack Kirby")
    assert candidate.extra["Translator"] == "Salvador Dulcet"   # lo de la ficha española no se pierde
    assert candidate.extra["Summary"] == "Mr. Fantástico convoca al equipo."
    assert "- «Una historia» (Alf #1): Guion Stan Lee" in candidate.extra["NotesBlock"]


def test_changes_for_takes_number_year_title_and_summary_from_the_resolved_candidate(tmp_path):
    comic = tmp_path / "Alf 01.cbz"
    with zipfile.ZipFile(comic, "w") as archive:
        archive.writestr("01.jpg", jpeg(make_cover(1)))
    candidate = Candidate("Alf nº 1", "Universo Marvel", number="1", year="1988", publisher="Forum",
                          extra={"Volume": "1", "Title": "La llegada", "GTIN": "1234", "Summary": "Llega Alf."})
    pairing = Pairing(path=comic, number="1", ref=None)

    changes = changes_for(pairing, candidate)

    assert (changes["Number"], changes["Year"], changes["Title"]) == ("1", "1988", "La llegada")
    assert (changes["Volume"], changes["GTIN"], changes["PageCount"]) == ("1", "1234", "1")
    assert changes["Summary"] == "Llega Alf."


def test_changes_for_takes_series_publisher_and_imprint_from_the_resolved_candidate(tmp_path):
    """Aquí no hay nombre de archivo que analizar para la cabecera (a diferencia de «Escribir metadatos» de un solo
    archivo): serie, editorial y sello salen de la propia ficha ya resuelta (issue #63: antes la editorial se
    descartaba del todo y la serie no se ponía nunca)."""
    comic = tmp_path / "Alf 01.cbz"
    with zipfile.ZipFile(comic, "w") as archive:
        archive.writestr("01.jpg", jpeg(make_cover(1)))
    candidate = Candidate("Alf #1", "Universo Marvel", series="Alf", number="1", year="1988",
                          publisher="Planeta DeAgostini", brand="Forum", extra={"Volume": "1"})
    pairing = Pairing(path=comic, number="1", ref=None)

    changes = changes_for(pairing, candidate)

    assert (changes["Series"], changes["Publisher"], changes["Imprint"]) == ("Alf", "Planeta DeAgostini", "Forum")


def test_write_pairings_writes_every_resolved_pairing_as_one_batch(tmp_path):
    log = tmp_path / "log.jsonl"
    comic1, comic2 = tmp_path / "Alf 01.cbz", tmp_path / "Alf 02.cbz"
    for comic in (comic1, comic2):
        with zipfile.ZipFile(comic, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(1)))
    resolved = [(Pairing(comic1, "1"), Candidate("Alf nº 1", "GCD", number="1", year="1988")),
                (Pairing(comic2, "2"), Candidate("Alf nº 2", "GCD", number="2", year="1988"))]

    result = write_pairings(resolved, log)

    assert set(result.written) == {comic1, comic2}
    assert read_info(comic1)["Number"] == "1" and read_info(comic2)["Number"] == "2"
