from comic_identify.catalogview import character_markup, marvel_view
from comic_identify.personajes import (
    CharacterRef,
    match_character,
    parse_character,
    parse_character_index,
    resolve_character,
)
from comic_identify.umficha import parse_ficha, split_characters
from comic_identify.universomarvel import UniversoMarvelClient, UniversoMarvelIndex

URL = "https://fichas.universomarvel.com/personajes/index.html"
INDEX_HTML = b"""<meta charset="UTF-8"><div class="barra-letras"><a href="#A">A</a></div><div class="indice-lista">
<a href="aala.html">Aala</a> <a href="kyrie.html">Aala (Kyrie)</a> <a href="aaron.html">Aaron Stack</a>
<a href="aaron.html">X-51 (Aaron Stack)</a> <a href="ant.html">Ant-Man (Henry Pym)</a></div>"""
CHARACTER_HTML = b"""<meta charset="UTF-8"><div class="titulo-personaje">Aaron Stack</div>
<div class="imagen-personaje"><img src="imagenes/a1.jpg" alt="Aaron"></div>
<div class="info"><p><strong>Especie:</strong> Androide</p></div>
<div class="info"><p><strong>Biograf\xc3\xada:</strong></p><p>Uno</p><p>Dos</p></div>
<p>Los personajes son propiedad de Marvel Comics. Ficha generada mediante inteligencia artificial.</p>"""


def index():
    return parse_character_index(INDEX_HTML.decode(), URL)


def pages(name):
    return [ref.page.rsplit("/", 1)[-1] for ref in match_character(name, index())]


def test_only_clear_names_are_matched_and_ambiguous_ones_offer_every_ficha():
    assert pages("Aaron Stack") == ["aaron.html"] and pages("henry pym") == ["ant.html"]
    assert pages("Ant-Man (Henry Pym)") == ["ant.html"] and pages("Ant-Man (Scott Lang)") == []
    assert pages("Aala") == ["aala.html", "kyrie.html"]
    assert pages("Aaron Stack (flashback)") == ["aaron.html"] and pages("Aala (sólo voz)") == pages("Aala")
    assert pages("Aaron") == [] and pages("Willie Tanner") == [] and pages("") == []
    assert match_character("Aaron Stack", index())[0] == CharacterRef("Aaron Stack", "personajes/aaron.html")


def test_a_character_ficha_keeps_its_data_and_the_web_notice():
    character = parse_character(CHARACTER_HTML.decode(), URL)
    assert (character.title, character.facts) == ("Aaron Stack", [("Especie", "Androide")])
    assert character.images == [("personajes/imagenes/a1.jpg", "Aaron")]
    assert [(s.title, s.paragraphs) for s in character.sections] == [("Biograf\xeda", ["Uno", "Dos"])]
    assert "inteligencia artificial" in character.notice


def test_a_hyphen_inside_parentheses_does_not_split_a_character():
    assert split_characters("Alf - Aborrecedor (Hitler - clon) - Ant-Man") == ["Alf", "Aborrecedor (Hitler - clon)",
                                                                           "Ant-Man"]
    assert split_characters("-") == []


def test_usa_stories_bring_their_characters_and_spanish_editions_to_the_panel():
    html = """<table><tr><th>"Uno"</th></tr><tr><th>Equipo Creativo</th></tr>
<tr><th>Protagonistas</th><td><i>Aaron Stack - Nadie</i></td></tr><tr><th>Enemigos</th><td>-</td></tr>
<tr><td><table><tr><th>Ediciones Espa\xf1olas</th></tr><tr><td><li><a href="../esp/a1.html">A vol.1 #1</a></li></td></tr>
</table></td></tr></table>"""
    ficha = parse_ficha(html, "https://fichas.universomarvel.com/usa/a1.html")
    assert ficha.stories[0].characters == {"Protagonistas": ["Aaron Stack", "Nadie"]}
    view = marvel_view(ficha)
    assert [(line.text, line.url) for line in view.sections[0].lines] == [
        ("Publicado en Espa\xf1a: A vol.1 #1", "https://fichas.universomarvel.com/esp/a1.html")]
    markup = character_markup(["Aaron Stack", "Aala", "<Nadie>"], {}, index(), lambda t: t.replace("<", "&lt;"))
    assert markup == ('<a href="pj:personajes/aaron.html|Aaron Stack">Aaron Stack</a> · <a href="pj?:Aala">Aala</a> · '
                      '<a href="wiki:&lt;Nadie>">&lt;Nadie></a>')


def test_the_client_asks_for_each_character_page_only_once(tmp_path):
    asked = []

    def fetch(url):
        asked.append(url.rsplit("/", 1)[-1])
        return INDEX_HTML if url.endswith("index.html") else CHARACTER_HTML

    client = UniversoMarvelClient(UniversoMarvelIndex(tmp_path / "um.db"), fetch)
    for _again in range(2):
        assert len(client.characters()) == 5 and client.character("personajes/aaron.html").title == "Aaron Stack"
    assert asked == ["index.html", "aaron.html"]


def test_a_single_protagonist_two_names_joined_by_y_and_the_links_of_the_web_are_read():
    base = "https://fichas.universomarvel.com/personajes/"
    html = f"""<table><tr><th>"Uno"</th></tr><tr><th>Equipo Creativo</th></tr>
<TR><TH><SMALL>Protagonista</SMALL></TH><TD><I><SMALL><I>Capa</I> y <I>Puñal</I></SMALL></I></TD></TR>
<TR><TH>Personajes Secundarios</TH><TD><I><I>Padre Delgado</I> - Detective <A HREF="{base}79">Brigid O'Rielly</A></I></TD></TR>
<TR><TH>Enemigos</TH><TD><i>Ortega y Gasset - <A HREF="{base}steve_rogers.html">Capitán América</A></i></TD></TR></table>"""
    story = parse_ficha(html, "https://fichas.universomarvel.com/usa/a1.html").stories[0]
    assert story.characters == {"Protagonista": ["Capa", "Puñal"],
                                "Personajes Secundarios": ["Padre Delgado", "Detective Brigid O'Rielly"],
                                "Enemigos": ["Ortega y Gasset", "Capitán América"]}
    assert story.character_links == {"Detective Brigid O'Rielly": ["Brigid O'Rielly", "personajes/79"],
                                     "Capitán América": ["Capitán América", "personajes/steve_rogers.html"]}


def test_the_link_of_the_web_decides_the_version_and_dead_numeric_links_only_name_the_character():
    direct = resolve_character("Aala", ["Aala", "personajes/kyrie.html"], index())
    assert [ref.page for ref in direct.pages] == ["personajes/kyrie.html"]
    dead = resolve_character("Detective Brigid", ["Brigid", "personajes/79"], index())
    assert (dead.query, dead.pages) == ("Brigid", [])
    renamed = resolve_character("Doctor Aaron Stack", ["Aaron Stack", "personajes/5"], index())
    assert [ref.page for ref in renamed.pages] == ["personajes/aaron.html"]
