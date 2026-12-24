from dataclasses import replace

import pytest

from gnometeca.identify import Candidate
from gnometeca.naming import (
    DEFAULT_PATTERN,
    VARIABLES,
    Values,
    check_pattern,
    flag_for,
    folder_default,
    render,
    sanitize,
    suggest_values,
)


def test_examples_from_estructura_md():
    # «Título 🇪🇸 (1993) - Forum»
    assert render(DEFAULT_PATTERN, Values("Punisher: P.O.V.", "", "🇪🇸", "1993", "Forum")) == \
        "Punisher: P.O.V. 🇪🇸 (1993) - Forum"
    # con volumen (un número suelto se escribe «Volumen 8»)
    assert render(DEFAULT_PATTERN, Values("Punisher", "8", "🇪🇸", "2010-2011", "Panini")) == \
        "Punisher Volumen 8 🇪🇸 (2010-2011) - Panini"


def test_empty_parts_leave_no_stray_separators():
    assert render(DEFAULT_PATTERN, Values("Batman", "", "🇺🇸", "1940", "")) == "Batman 🇺🇸 (1940)"   # sin sello ni « - »
    assert render(DEFAULT_PATTERN, Values("Marvels")) == "Marvels"                                        # solo el nombre
    assert render(DEFAULT_PATTERN, Values("X", "", "", "1990 - 1992", "Forum")) == "X (1990-1992) - Forum"   # espacios


def test_sello_and_editorial_are_each_dropped_independently_without_stray_dashes():
    """Ambos son tramos « - {…}» opcionales del patrón por defecto: que falte uno no debe dejar un guion suelto
    ni afectar al otro, esté en el orden que esté."""
    values = Values("Capitán Marvel", "", "🇪🇸", "2000-2002")
    assert render(DEFAULT_PATTERN, values) == "Capitán Marvel 🇪🇸 (2000-2002)"                 # ninguno de los dos
    assert render(DEFAULT_PATTERN, replace(values, sello="Forum")) == \
        "Capitán Marvel 🇪🇸 (2000-2002) - Forum"                                                # solo sello
    assert render(DEFAULT_PATTERN, replace(values, editorial="Planeta DeAgostini")) == \
        "Capitán Marvel 🇪🇸 (2000-2002) - Planeta DeAgostini"                                   # solo editorial (el hueco del sello no deja "- -")
    assert render(DEFAULT_PATTERN, replace(values, sello="Forum", editorial="Planeta DeAgostini")) == \
        "Capitán Marvel 🇪🇸 (2000-2002) - Forum - Planeta DeAgostini"                           # los dos
    # un valor que contenga literalmente " - " no se confunde con el separador de tramos del patrón (se divide
    # el propio patrón, no el resultado ya sustituido)
    assert render(DEFAULT_PATTERN, Values("Spider-Man - Blue", "", "🇪🇸", "2003", "Forum")) == \
        "Spider-Man - Blue 🇪🇸 (2003) - Forum"


def test_the_folder_pattern_is_the_file_one_without_the_number():
    assert folder_default("{nombre} #{numero} ({edicion}) - {sello}") == "{nombre} ({edicion}) - {sello}"
    assert folder_default(DEFAULT_PATTERN) == DEFAULT_PATTERN


def test_custom_pattern_with_the_issue_number():
    values = Values("Capitán Marvel", "", "🇪🇸", "2000-2002", "Forum", "001", editorial="Planeta DeAgostini")
    assert render("{nombre} {numero} {bandera} ({edicion}) - {sello}", values) == \
        "Capitán Marvel 001 🇪🇸 (2000-2002) - Forum"
    assert render("{bandera} {nombre} #{numero}", values) == "🇪🇸 Capitán Marvel #001"
    assert "editorial" in VARIABLES   # disponible para quien quiera incluirla en su propio patrón
    assert render("{nombre} ({editorial} - {sello})", values) == "Capitán Marvel (Planeta DeAgostini - Forum)"


def test_pattern_validation():
    check_pattern(DEFAULT_PATTERN)
    with pytest.raises(ValueError, match=r"\{titulo\}"):
        check_pattern("{titulo} {nombre}")
    with pytest.raises(ValueError, match="llave"):
        check_pattern("{nombre} {")
    with pytest.raises(ValueError):
        render("{inventada}", Values("x"))


def test_sanitize_and_flags():
    assert sanitize("  AC/DC: 1/2 . ") == "AC-DC: 1-2"
    assert flag_for("es") == "🇪🇸" and flag_for("US") == "🇺🇸" and flag_for("mx") == "" and flag_for("") == ""


def test_suggestions_from_candidates():
    gcd = Candidate("Capitán Marvel #1", "GCD", series="Capitán Marvel", number="1", year="2000",
                    publisher="Planeta DeAgostini", brand="Forum; Marvel Comics", country="es", years="2000–2002")
    suggested = suggest_values(gcd)
    assert (suggested.nombre, suggested.bandera, suggested.edicion, suggested.sello, suggested.numero) == \
        ("Capitán Marvel", "🇪🇸", "2000", "Forum", "1")
    assert suggested.editorial == "Planeta DeAgostini"

    american = Candidate("X #1", "GCD", series="X", year="1990", country="us")
    assert suggest_values(american).bandera == "🇺🇸"
    assert suggest_values(Candidate("S", "GCD", series="S", country="mx", years="1980–1990")).bandera == ""
    assert suggest_values(Candidate("S", "GCD", series="S", country="es", years="1980–1990")).edicion == "1980-1990"

    cv = Candidate("Right Series #7", "ComicVine", series="Right Series", number="7", year="1991")
    assert (suggest_values(cv).bandera, suggest_values(cv).edicion) == ("🇺🇸", "1991")
    assert suggest_values(Candidate("Mi Cómic 001", "Colección")).nombre == "Mi Cómic 001"


def test_without_edition_years_the_name_is_simply_left_without_them():
    assert render(DEFAULT_PATTERN, Values("Capitán Marvel", "", "🇪🇸", "", "Forum")) == "Capitán Marvel 🇪🇸 - Forum"
