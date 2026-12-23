from pathlib import Path

from gnometeca.collection import SeriesReport, build_series, ranges, series_of, shelf

FOLDER = "/c/Capitán Marvel 🇪🇸 [1999-2001] - Forum"


def row(name, series="", volume="", number="", count=None, category="", tagged=0, folder=FOLDER, comic_format="", gaps=""):
    return (f"{folder}/{name}", series, volume, number, count, category, tagged, comic_format, gaps)


def test_ranges_groups_consecutive_numbers_and_truncates():
    assert ranges([3, 7, 13, 14, 15, 36]) == "3, 7, 13-15, 36"
    assert ranges([]) == "" and ranges([5]) == "5"
    long = ranges(list(range(2, 400, 2)))
    assert long.endswith("…") and len(long) <= 112


def test_untagged_files_in_a_normalized_folder_use_the_number_in_their_name():
    rows = [row(f"Capitán Marvel 🇪🇸 [1999-2001] - Forum #{n:02d}.cbz") for n in (1, 2, 4, 7)]
    (report,) = build_series(rows)
    assert report.name == "Capitán Marvel 🇪🇸 [1999-2001] - Forum" and report.files == 4 and report.tagged == 0
    assert report.owned == [1, 2, 4, 7] and report.count is None
    assert report.missing == [3, 5, 6] and report.status == "incompleta"       # huecos entre los que hay


def test_gaps_are_counted_per_field_across_the_whole_series():
    rows = [row("a.cbz", "S", "", "1", 2, "", 1, gaps="Summary,Writer"),
            row("b.cbz", "S", "", "2", 2, "", 1, gaps="Summary")]
    (report,) = build_series(rows)
    assert report.gaps == {"Summary": 2, "Writer": 1}


def test_gap_numbers_say_which_issues_are_missing_each_field():
    """No basta con el recuento («Resumen 1/33»): hace falta saber cuál de los números es, sin abrirlos uno a uno
    (issue #63)."""
    rows = [row("a.cbz", "S", "", "1", 3, "", 1, gaps="Summary,Writer"),
            row("b.cbz", "S", "", "2", 3, "", 1),
            row("c.cbz", "S", "", "3", 3, "", 1, gaps="Summary")]
    (report,) = build_series(rows)
    assert report.gap_numbers == {"Summary": [1, 3], "Writer": [1]}


def test_gap_numbers_keep_annual_and_extra_apart_from_the_regular_issue():
    """Un Annual o un Extra pueden compartir número con la grapa regular: si al Annual le falta un campo, no debe
    parecer que es la grapa (ya completa) la que tiene el hueco (issue #63)."""
    rows = [row("a.cbz", "S", "", "1", 2, "", 1),                                   # grapa #1, completa
            row("a Annual.cbz", "S", "", "1", 2, "", 1, comic_format="Annual", gaps="Summary"),
            row("b.cbz", "S", "", "2", 2, "", 1, comic_format="Extra", gaps="Summary")]
    (report,) = build_series(rows)
    assert report.gap_numbers == {}
    assert report.annual_gap_numbers == {"Summary": [1]}
    assert report.extra_gap_numbers == {"Summary": [2]}


def test_the_count_from_the_metadata_defines_the_expected_total():
    rows = [row(f"x{n}.cbz", "Capitán Marvel", "", str(n), 6, "Series", 1) for n in (1, 2, 3)]
    (report,) = build_series(rows)
    assert report.count == 6 and report.missing == [4, 5, 6] and report.category == "Series"
    assert report.tagged == 3 and report.status == "incompleta"
    full = build_series([row(f"x{n}.cbz", "S", "", str(n), 3, "", 1) for n in (1, 2, 3)])[0]
    assert full.missing == [] and full.status == "completa"
    open_ended = build_series([row(f"x{n}.cbz", "S", "", str(n), None, "", 1) for n in (1, 2, 3)])[0]
    assert open_ended.status == "sin total"


def test_numbers_beyond_the_count_are_strays_and_a_zero_issue_counts():
    report = build_series([row(f"x{n}.cbz", "S", "", str(n), 2, "", 1) for n in (0, 1, 2, 5)])[0]
    assert report.strays == [5] and report.total == 2 and report.missing == [] and report.status == "completa"
    assert build_series([row("a.cbz", "S", "", "1", 2, "", 1)])[0].missing == [2]


def test_duplicates_and_non_integer_numbers_are_reported_separately():
    rows = [row("a.cbz", "S", "", "1", 3, "", 1), row("b.cbz", "S", "", "1", 3, "", 1),
            row("c.cbz", "S", "", "Annual 1", 3, "", 1), row("d.cbz", "S", "", "2", 3, "", 1),
            row("e.cbz", "S", "", "3", 3, "", 1)]
    (report,) = build_series(rows)
    assert report.duplicated == [1] and report.other == 1 and report.missing == [] and report.files == 5


def test_annuals_have_their_own_numbering_and_do_not_collide_with_regular_issues():
    rows = [row("a.cbz", "S", "", "1", 3, "", 1), row("b.cbz", "S", "", "2", 3, "", 1),
            row("c.cbz", "S", "", "1", 3, "", 1, comic_format="Annual"),       # mismo número que a.cbz, pero Annual
            row("e #018-1 Annual 02.cbz", "S", "", "", 3, "", 0)]             # sin Format ni Number: se adivina del nombre
    (report,) = build_series(rows)
    assert report.owned == [1, 2] and not report.duplicated           # el Annual no cuenta como repetido del nº 1
    assert report.annual_owned == [1, 2]
    assert report.annual_paths == {1: f"{FOLDER}/c.cbz", 2: f"{FOLDER}/e #018-1 Annual 02.cbz"}
    assert f"{FOLDER}/e #018-1 Annual 02.cbz" not in report.paths.values()


def test_extras_have_their_own_space_and_can_repeat_their_number():
    # «#700-1»..«#700-5»: contenido extra del mismo ejemplar #700, marcado a mano con Rol=Extra. Aparte, como los
    # Annual, pero sin deduplicar: las 5 partes se deben poder ver, no solo la primera
    rows = [row(f"x{n}.cbz", "S", "", "700", 3, "", 1, comic_format="Extra") for n in range(1, 6)]
    (report,) = build_series(rows)
    assert not report.owned and not report.duplicated and not report.annual_owned
    assert report.extras == [(700, f"{FOLDER}/x1.cbz"), (700, f"{FOLDER}/x2.cbz"), (700, f"{FOLDER}/x3.cbz"),
                             (700, f"{FOLDER}/x4.cbz"), (700, f"{FOLDER}/x5.cbz")]
    with_regular = build_series([*rows, row("regular.cbz", "S", "", "700", 3, "", 1)])[0]
    assert with_regular.owned == [700] and not with_regular.duplicated   # tampoco choca con el ejemplar regular
    assert len(with_regular.extras) == 5


def test_untagged_files_in_a_loose_folder_do_not_form_a_series():
    loose = [row(f"Algo {n}.cbz", folder="/c/00 - Por colocar") for n in (1, 5, 9)]
    assert build_series(loose) == []
    tagged = [row("a.cbz", "Serie X", "", "1", 2, "", 1, folder="/c/00 - Por colocar")]
    assert [r.name for r in build_series(tagged)] == ["Serie X"]          # con metadatos sí, esté donde esté


def test_series_are_split_by_folder_and_volume_and_sorted_naturally():
    rows = [row("a.cbz", "Batman", "10", "1", 1, "", 1), row("b.cbz", "Batman", "2", "1", 1, "", 1),
            row("c.cbz", "Batman", "2", "1", 1, "", 1, folder="/otra")]
    assert [(r.name, r.folder) for r in build_series(rows)] == [
        ("Batman Volumen 2", FOLDER), ("Batman Volumen 2", "/otra"), ("Batman Volumen 10", FOLDER)]
    assert isinstance(build_series(rows)[0], SeriesReport)


def test_without_a_total_only_the_holes_between_owned_numbers_count():
    (report,) = build_series([row(f"x{n}.cbz", "S", "", str(n), None, "", 1) for n in (16, 17, 19)])
    assert report.missing == [18] and report.starts_at == 16 and report.status == "incompleta"
    with_count = build_series([row(f"x{n}.cbz", "S", "", str(n), 20, "", 1) for n in (16, 17, 19)])[0]
    assert with_count.missing == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 18, 20]      # con total, todo lo que falta
    assert with_count.starts_at == 16
    assert build_series([row("a.cbz", "S", "", "1", None, "", 1)])[0].starts_at is None


def test_a_normalized_folder_without_metadata_and_repeated_numbers_is_a_mix_of_series():
    names = ["Judgment Day 1", "Judgment Day 2", "Avengers 1", "X-Men 2", "X-Men 3"]
    (report,) = build_series([row(f"{n}.cbz") for n in names])
    assert report.mixed and report.status == "mezcla" and report.missing == [] and report.duplicated == [1, 2]
    tagged = build_series([row(f"{n}.cbz", "Judgment Day", "", str(i), 5, "", 1) for i, n in enumerate(names, 1)])
    assert not tagged[0].mixed and tagged[0].missing == []


def test_untagged_files_join_the_only_tagged_series_of_their_folder():
    rows = [row("a.cbz", "Capitán Marvel", "", "1", 4, "", 1), row("b.cbz", "Capitán Marvel", "", "2", 4, "", 1),
            row("Capitán Marvel 🇪🇸 [1999-2001] - Forum #03.cbz")]
    (report,) = build_series(rows)
    assert report.name == "Capitán Marvel 🇪🇸 [1999-2001] - Forum" and report.files == 3 and report.tagged == 2
    assert report.owned == [1, 2, 3] and report.missing == [4]
    two = build_series([*rows[:2], row("c.cbz", "Otra", "", "1", 1, "", 1), rows[2]])
    assert sorted(r.name for r in two) == sorted(["Capitán Marvel", "Otra", "Capitán Marvel 🇪🇸 [1999-2001] - Forum"])


def test_an_isolated_number_far_from_the_run_is_a_stray_not_eighty_holes():
    numbers = [*range(1, 47), 129]                                  # El Castigador con un Spiderman #129 dentro
    (report,) = build_series([row(f"Capitán Marvel 🇪🇸 [1999-2001] - Forum #{n:03d}.cbz") for n in numbers])
    assert report.strays == [129] and report.missing == [] and report.total == 46 and not report.sparse
    holes = build_series([row(f"Capitán Marvel 🇪🇸 [1999-2001] - Forum #{n:03d}.cbz") for n in (*range(1, 20), 22, 129)])[0]
    assert holes.strays == [129] and holes.missing == [20, 21]      # los huecos reales siguen saliendo


def test_scattered_numbers_without_a_total_are_not_reported_as_gaps():
    rows = [row(f"Capitán Marvel 🇪🇸 [1999-2001] - Forum #{n:03d}.cbz") for n in (64, 87, 116, 130)]
    (report,) = build_series(rows)
    assert report.sparse and report.missing == [] and report.status == "sin total" and report.starts_at == 64
    tagged = build_series([row(f"x{n}.cbz", "S", "", str(n), 200, "", 1) for n in (64, 87, 116)])[0]
    assert not tagged.sparse and tagged.missing[0] == 1          # con total sí: falta casi todo, y se dice


def test_no_volume_and_volume_one_are_the_same_series_but_later_volumes_are_not():
    folder = "/c/Amalgam Volumen 1 🇪🇸 [1996-1997] - Forum"
    rows = [row(f"a{n}.cbr", "Amalgam", "1" if n <= 5 else "", str(n), 24, "Series", 1, folder=folder)
            for n in range(1, 25)]
    (report,) = build_series(rows)
    assert (report.name, report.files, report.missing) == (folder.rsplit("/", 1)[1], 24, [])
    loose = [row(f"x{n}.cbz", "S", volume, str(n), 4, "", 1, folder="/c/Sueltos") for n, volume in
             ((1, ""), (2, "1"), (3, "2"))]
    assert sorted((r.name, r.files) for r in build_series(loose)) == [("S Volumen 1", 2), ("S Volumen 2", 1)]
    other = [row("a.cbz", "S", "", "1", 1, "", 1, folder="/c/Uno"), row("b.cbz", "S", "1", "1", 1, "", 1, folder="/c/Dos")]
    assert len(build_series(other)) == 2   # en carpetas distintas no se juntan


def test_tagging_a_series_does_not_shorten_its_name_when_it_owns_its_normalized_folder():
    tagged = [row("a.cbz", "Capitán Marvel", "1", "1", 1, "", 1)]
    assert build_series(tagged)[0].name == build_series([row("a #1.cbz")])[0].name == FOLDER.rsplit("/", 1)[1]
    shared = [*tagged, row("b.cbz", "Otra", "", "1", 1, "", 1)]
    assert sorted(r.name for r in build_series(shared)) == ["Capitán Marvel Volumen 1", "Otra"]
    assert build_series([row("a.cbz", "Marvel Premiere", "1", "1", 1, "", 1, folder="/c/Sueltos")])[0].name == (
        "Marvel Premiere Volumen 1")


def test_a_file_knows_its_series_and_which_numbers_are_there():
    rows = [(f"/c/Thor/Thor {n:03}.cbz", "Thor", "1", str(n), 6, "", 1, "", "") for n in (1, 2, 5)]
    rows.append(("/c/Thor/Thor 002 bis.cbz", "Thor", "1", "2", 6, "", 1, "", ""))
    report = series_of(build_series(rows), Path("/c/Thor/Thor 005.cbz"))
    assert report.number_of["/c/Thor/Thor 005.cbz"] == 5 and report.paths[5] == "/c/Thor/Thor 005.cbz"
    assert shelf(report, 5) == [1, 2, 3, 4, 5, 6] and report.missing == [3, 4, 6] and report.duplicated == [2]
    assert 3 not in report.paths
    assert series_of(build_series(rows), Path("/otra/x.cbz")) is None
    long = build_series([(f"/c/L/L {n}.cbz", "L", "1", str(n), 500, "", 1, "", "") for n in range(1, 501)])[0]
    assert shelf(long, 300, 200) == list(range(200, 400)) and shelf(long, 500, 200)[-1] == 500
    assert shelf(long, None, 200)[0] == 1

