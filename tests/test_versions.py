from gnometeca import versions


def test_the_label_comes_from_the_file_name():
    assert versions.label("/x/MU3 TSR6883 GHotMU Volume 3 Reduced.pdf") == "1988 · Vol. 3"
    assert versions.label("/x/MU6 TSR6894 GHotMU 1990 Update Reduced.pdf") == "1990 · Update"
    assert versions.label("/x/Omnibus v01 (2024).cbr") == "2024 · Vol. 1"
    assert versions.label("/x/All-New Official Handbook Avengers 2005.cbz") == "2005 · Avengers"
    assert versions.label("/x/Un libro.pdf") == "Un libro"


def test_versions_go_from_oldest_to_newest_and_stay_apart():
    books = ["/x/MU5 TSR6887 GHotMU 1989 Update.pdf", "/x/MU2 TSR6881 Volume 2.pdf", "/x/MU1 TSR6878 Volume 1.pdf"]
    assert [versions.label(path) for path in sorted(books, key=versions.order)] == [
        "1988 · Vol. 1", "1988 · Vol. 2", "1989 · Update"]
    two = [(books[1], "Black Knight I"), (books[1], "Black Knight II")]
    assert versions.labels(two, {}) == ["1988 · Vol. 2 · Black Knight I", "1988 · Vol. 2 · Black Knight II"]
    assert versions.labels([(books[2], "Thor")], {"MU1 TSR6878 Volume 1.pdf": "El primero"}) == ["El primero"]
