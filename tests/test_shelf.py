from gnometeca.shelf import (
    UNPLACED,
    GroupCount,
    category_counts,
    rows_from,
    series_for,
    subgroup_counts,
    subgroup_of,
    type_counts,
)

# (ruta, serie, volumen, número, total, categoría, ¿con metadatos?, formato, huecos, tipo, franquicia, país)
RAW = [
    ("/c/Marvel/Thor 1.cbz", "Thor", "", "1", 2, "Series", 1, "", "", "Americano", "Marvel", ""),
    ("/c/Marvel/Thor 2.cbz", "Thor", "", "2", 2, "Series", 1, "", "", "Americano", "Marvel", ""),
    ("/c/DC/Batman 1.cbz", "Batman", "", "1", 1, "Series", 1, "", "", "Americano", "DC", ""),
    ("/c/FR/Asterix 1.cbz", "Astérix", "", "1", None, "Series", 1, "", "", "Europeo", "", "Francia"),
    ("/c/Japon/Naruto 1.cbz", "Naruto", "", "1", None, "Series", 1, "", "", "Japonés", "", ""),
    ("/c/sueltos/suelto.cbz", "", "", "", None, "", 0, "", "", "", "", ""),   # sin Tipo: Por colocar
]


def test_rows_from_keeps_order_and_wraps_each_tuple():
    rows = rows_from(RAW)
    assert len(rows) == len(RAW)
    assert rows[0].series == "Thor" and rows[0].kind == "Americano" and rows[0].franchise == "Marvel"


def test_subgroup_of_depends_on_kind():
    rows = rows_from(RAW)
    assert subgroup_of(rows[0]) == "Marvel"            # Americano -> franquicia
    assert subgroup_of(rows[3]) == "Francia"            # Europeo -> país
    assert subgroup_of(rows[4]) == ""                   # Japonés: sin nivel propio
    assert subgroup_of(rows[5]) == ""                   # sin Tipo


def test_type_counts_orders_types_first_and_unplaced_last():
    counts = type_counts(rows_from(RAW))
    assert counts == [GroupCount("Americano", 3), GroupCount("Europeo", 1), GroupCount("Japonés", 1),
                      GroupCount(UNPLACED, 1)]


def test_subgroup_counts_only_for_that_kind():
    rows = rows_from(RAW)
    assert subgroup_counts(rows, "Americano") == [GroupCount("DC", 1), GroupCount("Marvel", 2)]
    assert subgroup_counts(rows, "Europeo") == [GroupCount("Francia", 1)]
    assert subgroup_counts(rows, "Japonés") == []   # sin nivel propio


def test_category_counts_narrows_by_kind_and_subgroup():
    rows = rows_from(RAW)
    assert category_counts(rows, "Americano", "Marvel") == [GroupCount("Series", 2)]
    assert category_counts(rows, "Americano", None) == [GroupCount("Series", 3)]


def test_category_counts_orders_like_the_numbered_folders_not_alphabetically():
    # «Eventos y crossovers» iría antes que «Series» en orden alfabético; aquí debe ir después, como en la
    # carpeta numerada (04 frente a 01). Lo que no sea del vocabulario fijo (aquí no hay, pero por si acaso) iría
    # al final, también alfabético entre sí.
    rows = rows_from([
        ("/c/Marvel/Crossover 1.cbz", "Crossover", "", "1", None, "Eventos y crossovers", 1, "", "", "Americano",
         "Marvel", ""),
        ("/c/Marvel/Thor 1.cbz", "Thor", "", "1", None, "Series", 1, "", "", "Americano", "Marvel", ""),
    ])
    assert category_counts(rows, "Americano", "Marvel") == [GroupCount("Series", 1),
                                                            GroupCount("Eventos y crossovers", 1)]


def test_series_for_reuses_build_series_and_unplaced_skips_every_level():
    rows = rows_from(RAW)
    reports = series_for(rows, "Americano", "Marvel", "Series")
    assert [r.name for r in reports] == ["Thor"]
    assert reports[0].owned == [1, 2]
    # «Por colocar»: el archivo sin Tipo no tiene nombre de serie ni carpeta normalizada, así que no forma serie,
    # pero tampoco se cuela en ningún otro nivel
    assert series_for(rows, UNPLACED) == []
    assert series_for(rows, "Japonés") and series_for(rows, "Japonés")[0].name == "Naruto"
