from types import SimpleNamespace

from gnometeca.identify import Candidate
from gnometeca.metaform import (
    SERIES_FIELDS,
    FieldChange,
    candidate_fields,
    describe_info,
    field_change,
    file_changes,
    initial_category,
    initial_country,
    initial_form,
    initial_franchise,
    initial_type,
    is_long_value,
    link_segments,
    merge_values,
    series_changes,
    split_header,
    suggest_fields,
)
from gnometeca.naming import DEFAULT_PATTERN, Values, detect_number, parse_name, render


def test_parse_name_is_the_inverse_of_render_for_the_default_pattern():
    for values in (Values("Punisher: P.O.V.", "", "🇪🇸", "1993", "Forum"),
                   Values("Punisher", "8", "🇪🇸", "2010-2011", "Panini"),
                   Values("Batman", "", "🇺🇸", "1940", ""),
                   Values("Marvels"),
                   Values("Spider-Man - Blue", "", "🇪🇸", "2003", "Forum")):
        parsed = parse_name(render(DEFAULT_PATTERN, values))
        assert (parsed.nombre, parsed.volumen, parsed.bandera, parsed.edicion, parsed.sello) == \
            (values.nombre, values.volumen, values.bandera, values.edicion, values.sello)


def test_parse_name_ignores_the_issue_number_and_keeps_what_it_does_not_understand():
    parsed = parse_name("Capitán Marvel 🇪🇸 (2000-2002) - Forum #05")
    assert (parsed.nombre, parsed.bandera, parsed.edicion, parsed.sello) == \
        ("Capitán Marvel", "🇪🇸", "2000-2002", "Forum")
    assert parse_name("Spider-Man (Ultimate)").nombre == "Spider-Man (Ultimate)"       # no son años: es el nombre
    assert parse_name("Star_Wars_War_Of_The_Bounty_Hunters_#01_Infinity").nombre.startswith("Star_Wars")


def test_detect_number_prefers_the_final_hash_number_of_normalized_names():
    assert detect_number("Punisher Volumen 8 🇪🇸 (2010-2011) - Panini #05") == ("05", False)
    assert detect_number("Batman #12 (2011)") == ("12", False)
    assert detect_number("Star Wars 3 y 4") == ("4", True)


def test_suggestions_from_the_name_and_from_gcd():
    values = Values("Punisher", "8", "🇪🇸", "2010-2011", "Panini")
    assert suggest_fields(values) == {"Series": "Punisher", "Volume": "8", "Year": "2010", "Imprint": "Panini",
                                      "LanguageISO": "es"}
    info = SimpleNamespace(id=1234, publisher="Planeta DeAgostini", issue_count=36)
    fields = suggest_fields(Values("Capitán Marvel", "", "🇪🇸", "2000-2002", "Forum"), "", info)
    assert fields["Web"] == "https://www.comics.org/series/1234/" and fields["Count"] == "36"
    assert fields["Publisher"] == "Planeta DeAgostini" and fields["Year"] == "2000"
    assert suggest_fields(Values("X"), "Panini")["Publisher"] == "Panini"       # lo tecleado gana a GCD
    assert suggest_fields(Values("Punisher", "Marvel Knights"))["Series"] == "Punisher Marvel Knights"


def test_existing_metadata_wins_over_suggestions_and_differences_stay_blank():
    # Year no es un campo de serie (SERIES_FIELDS): es de cada archivo, como el Nº
    infos = [{"Series": "Existente", "Year": "1999", "Publisher": "Forum"}, {"Series": "Existente", "Year": "2000"}]
    texts, baseline = initial_form(infos, {"Series": "Sugerida", "Year": "1990", "Imprint": "Panini", "Volume": "3"})
    assert texts["Series"] == "Existente" and baseline["Series"] == "Existente"        # todos igual: se muestra
    assert texts["Publisher"] == ""                                                    # difieren o solo algunos: vacío
    assert texts["Imprint"] == "Panini" and texts["Volume"] == "3"                     # nadie lo tiene: la sugerencia
    assert set(texts) == set(SERIES_FIELDS)


def test_series_changes_set_typed_values_and_delete_only_what_everyone_had():
    baseline = {"Series": "Existente", "Year": "", "Notes": "vieja"}
    texts = {"Series": "Nueva", "Year": "", "Notes": "", "Publisher": " Forum "}
    assert series_changes(texts, baseline) == {"Series": "Nueva", "Notes": "", "Publisher": "Forum"}
    assert series_changes({"Year": ""}, {"Year": ""}) == {}          # vacío y nadie lo tenía: no se toca


def test_category_is_only_written_when_chosen_and_keeps_other_tags():
    assert initial_category([{"Tags": "Categoría: Series, Otra"}, {"Tags": "Categoría: Series"}]) == "Series"
    assert initial_category([{"Tags": "Categoría: Series"}, {"Tags": ""}]) == ""
    assert file_changes({"Series": "X"}, "", "3", "", "", {}) == {"Series": "X", "Number": "3", "Title": "",
                                                                  "Summary": ""}
    changes = file_changes({"Series": "X"}, "Recopilatorios y clásicos", "05", " Título ", " Resumen ",
                           {"Tags": "Superhéroes"})
    assert changes == {"Series": "X", "Number": "5", "Title": "Título", "Summary": "Resumen",
                       "Tags": "Superhéroes, Categoría: Recopilatorios y clásicos"}
    assert "Number" not in file_changes({}, "", "  ", "", "", {})      # sin número: no se toca el existente
    # vaciar un Nº que el archivo ya tenía lo borra (no se queda como estaba)
    assert file_changes({}, "", "", "", "", {"Number": "3"})["Number"] == ""


def test_a_role_goes_directly_in_format_not_in_the_batch_fields():
    # el rol (Annual, Extra…) es por archivo, va directo a Format, no a Tags ni al lote
    changes = file_changes({"Series": "X"}, "", "1", "", "", {}, role="Annual")
    assert changes["Format"] == "Annual"
    assert "Format" not in file_changes({"Series": "X"}, "", "1", "", "", {})   # sin rol: no se toca
    # vaciar un rol que el archivo ya tenía lo borra (no se queda como estaba), igual que con el Nº
    assert file_changes({}, "", "1", "", "", {"Format": "Annual"})["Format"] == ""


def test_type_franchise_and_country_are_written_only_when_chosen_and_the_other_level_is_cleared():
    assert initial_type([{"Tags": "Tipo: Americano"}, {"Tags": "Tipo: Americano"}]) == "Americano"
    assert initial_type([{"Tags": "Tipo: Americano"}, {"Tags": ""}]) == ""
    assert initial_franchise([{"Tags": "Tipo: Americano, Franquicia: Marvel"}]) == "Marvel"
    assert initial_country([{"Tags": "Tipo: Europeo, País: Francia"}]) == "Francia"
    # sin elegir Tipo (NO_TYPE): no se toca Tags aunque haya Franquicia o País de sobra
    assert "Tags" not in file_changes({"Series": "X"}, "", "3", "", "", {"Tags": "Superhéroes"})
    # Americano: se escribe la franquicia elegida y se borra cualquier país que hubiera (ya no aplica)
    changes = file_changes({"Series": "X"}, "", "3", "", "", {"Tags": "País: Francia"},
                           kind="Americano", franchise="Marvel", country="")
    assert changes["Tags"] == "Tipo: Americano, Franquicia: Marvel"
    # Europeo: al revés, se borra la franquicia y se escribe el país
    changes = file_changes({"Series": "X"}, "", "3", "", "", {"Tags": "Franquicia: DC"},
                           kind="Europeo", franchise="", country="Francia")
    assert changes["Tags"] == "Tipo: Europeo, País: Francia"
    # Japonés: no tiene nivel propio, así que ni franquicia ni país se escriben
    changes = file_changes({"Series": "X"}, "", "3", "", "", {"Tags": "Franquicia: Marvel, País: Francia"},
                           kind="Japonés", franchise="Marvel", country="Francia")
    assert changes["Tags"] == "Tipo: Japonés"


def test_merge_values_prefers_the_normalized_name_and_falls_back_to_gcd_then_typed_title():
    gcd = Values("Capitán Marvel", "", "🇪🇸", "2000-2002", "Forum")
    normalized = parse_name("Capitán Marvel 🇪🇸 (1999-2001) - Panini")
    merged = merge_values(normalized, gcd)
    assert (merged.sello, merged.edicion) == ("Panini", "1999-2001")   # el nombre gana
    raw = parse_name("Capitan marvel 1-20")
    assert merge_values(raw, gcd).nombre == "Capitán Marvel"                                             # sin normalizar: GCD
    assert merge_values(raw, None, "Capitán Marvel").nombre == "Capitán Marvel"                          # o lo tecleado
    assert merge_values(raw, None, "").nombre == "Capitan marvel 1-20"
    assert merge_values(parse_name("Batman - El regreso"), gcd).nombre == "Capitán Marvel"     # « - texto» no es un sello


def test_describe_info_orders_translates_and_groups_the_date_and_category():
    info = {"Notes": "Contenido original: 1999", "Series": "Capitán Marvel", "Number": "5", "Year": "2000", "Month": "3",
            "Tags": "Superhéroes, Categoría: Series", "Publisher": "Planeta", "Imprint": "Forum", "Writer": "Autor",
            "Extra": "x", "Title": "", "Web": " https://www.comics.org/series/1/ "}
    assert describe_info(info) == [
        ("Serie", "Capitán Marvel"), ("Nº", "5"), ("Notas", "Contenido original: 1999"), ("Fecha", "2000-03"),
        ("Guion", "Autor"), ("Editorial", "Planeta"), ("Sello", "Forum"), ("Categoría", "Series"),
        ("Etiquetas", "Superhéroes"), ("Web", "https://www.comics.org/series/1/"), ("Extra", "x")]
    assert describe_info({}) == [] and describe_info({"Tags": "Categoría: OGN y OneShots"}) == [("Categoría", "OGN y OneShots")]
    assert describe_info({"Year": "2000", "Day": "7"}) == [("Fecha", "2000")]        # un día suelto no significa nada
    assert describe_info({"Year": "2000", "Month": "3", "Day": "7"}) == [("Fecha", "2000-03-07")]
    assert describe_info({"Month": "3"}) == []


def test_file_changes_adds_the_counted_pages_and_one_issue_extras_without_overriding_anything():
    from gnometeca.metaform import file_changes
    changes = file_changes({"Series": "X"}, "", "3", "T", "", {}, pages=24, extra={"GTIN": " 977000559000400001 ",
                                                                                     "Title": "otro", "Empty": ""})
    assert changes["PageCount"] == "24" and changes["GTIN"] == "977000559000400001"
    assert changes["Title"] == "T"                               # lo que ya hay en el formulario manda sobre `extra`
    assert "Empty" not in changes
    assert "PageCount" not in file_changes({}, "", "", "", "", {}, pages=0)   # un archivo sin páginas legibles: no se inventa
    assert "GTIN" not in file_changes({}, "", "", "", "", {})


def test_append_block_goes_below_existing_notes_once():
    from gnometeca.metaform import append_block
    block = "Contenido USA:\n- A #1: https://x/usa/a.html\nComentarios de la edici\xf3n:\n- Algo"
    once = append_block("Contenido original: 1985-1986", block)
    assert once == "Contenido original: 1985-1986\n" + block                   # debajo, en l\xednea aparte
    assert append_block(once, block) == once                                  # elegir la misma ficha otra vez no duplica
    assert append_block("", block) == block and append_block("  ", block) == block
    assert append_block("Mi nota", "") == "Mi nota" and append_block("", "") == ""
    assert append_block("Mi nota\n" + block + "\nY otra cosa mía", block).count("Contenido USA:") == 1


def test_format_is_not_a_batch_field_its_the_per_file_role():
    from gnometeca.metaform import SERIES_FIELDS
    assert "Format" not in SERIES_FIELDS


def test_link_segments_shorten_urls_keeping_the_text():
    url = "https://fichas.universomarvel.com/usa/alf101.html"
    assert link_segments(f"- Alf Vol.1 #1: {url}") == [("- ", ""), ("Alf Vol.1 #1", url)]
    assert link_segments("https://www.comics.org/series/1/") == [("comics.org", "https://www.comics.org/series/1/")]
    assert link_segments(f"Ver {url}.") == [("Ver ", ""), ("fichas.universomarvel.com", url), (".", "")]
    assert link_segments("Contenido original: 1986-1990") == [("Contenido original: 1986-1990", "")]


def test_is_long_value_looks_at_the_shortened_text():
    assert not is_long_value("https://www.comics.org/series/123456789012345678901234567890/")
    assert is_long_value("uno\ndos") and is_long_value("x" * 41) and not is_long_value("Alf")


def test_split_header_gathers_series_issue_and_publication():
    info = {"Series": "Alf", "Number": "1", "Count": "11", "Volume": "1", "Publisher": "Forum", "Year": "1988",
            "Month": "3", "Notes": "x"}
    assert split_header(info) == ("Alf", "#1 de 11 · Vol. 1", "Forum · 1988-03", {"Notes": "x"})
    assert split_header({"Series": "Alf", "Count": "11"}) == ("Alf", "", "", {"Count": "11"})
    assert split_header({"Number": "1"}) == ("", "", "", {"Number": "1"})
    brands = {"Series": "Alf", "Publisher": "Marvel", "Imprint": "Comics Forum"}
    assert split_header(brands) == ("Alf", "", "Comics Forum (Marvel)", {})
    assert split_header({**brands, "Imprint": "MARVEL"})[2] == "MARVEL"
    assert split_header({"Series": "Alf", "Imprint": "Forum"})[2] == "Forum"


def test_field_change_tells_new_values_from_replaced_ones_across_files():
    files = [({"Year": "1990"}, {"Year": "1991", "Publisher": "Forum", "Writer": ""}),
             ({"Year": "1991", "Writer": "Ana"}, {"Year": "1991", "Publisher": "Forum", "Writer": ""})]
    assert field_change("Year", files) == FieldChange(0, 1, ("1990",))
    assert field_change("Publisher", files) == FieldChange(2, 0, ())
    assert field_change("Writer", files) == FieldChange(0, 1, ("Ana",))   # borrar también es cambiar
    assert field_change("Genre", files) == FieldChange()


def test_candidate_fields_from_comicvine_single_file_carries_the_issue_title_and_summary():
    """El título de la historia (y el resumen) son del ejemplar, no de toda la serie: aquí viene de
    `candidate.extra`, no de los campos de ComicInfo repartidos por lote (issue #63: antes el título de ComicVine
    se perdía, tanto al etiquetar un solo archivo como en «Metadatos colección»)."""
    candidate = Candidate("Nightwing #2", "ComicVine", number="2",
                          extra={"Title": "Better Than Batman Part 1", "Summary": "Un resumen.", "Writer": "Tim Seeley"})

    extra, per_issue, _publisher, _notice, _warning = candidate_fields(candidate, True)

    assert per_issue["Title"] == "Better Than Batman Part 1"
    assert per_issue["Summary"] == "Un resumen."
    assert extra["Writer"] == "Tim Seeley"
