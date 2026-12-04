import re

from gnometeca import textlayout


def said(text):
    return [(("• " if b.item else "") + text[b.start:b.end], text[b.start:b.start + b.bold])
            for b in textlayout.blocks(text)]


def words(text):
    return re.findall(r"\w+", text)


PADDING = " Y sigue contando cosas hasta que el texto es lo bastante largo para partirlo." * 4


def test_a_list_with_dashes_gets_one_item_each_with_its_name_in_bold():
    text = ("Usa estos conjuros: - Alteración: Apariencia (P), como una ilusión - menor. - Levitación (P): como el "
            "Poder. - Silencio: impide hablar." + PADDING)
    found = said(text)
    assert [lead for _text, lead in found] == ["", "Alteración: Apariencia (P)", "Levitación (P):", "Silencio:"]
    assert found[1][0] == "• Alteración: Apariencia (P), como una ilusión - menor."
    assert words(" ".join(part for part, _lead in found)) == words(text)


def test_bullets_of_the_book_mark_a_list_wherever_they_are():
    text = "Su martillo tiene 50 • Retorno: vuelve solo • Vuelo: le lleva lejos." + PADDING
    assert [lead for _text, lead in said(text)] == ["", "Retorno:", "Vuelo:"]


def test_appearances_go_one_per_line_without_cutting_inside_parentheses():
    text = "; ".join(f"MARVEL SPOTLIGHT #{n} (en Nueva York; luchó contra alguien muy peligroso)" for n in range(1, 7))
    blocks = textlayout.blocks(text)
    assert len(blocks) == 6 and all(b.item and not b.bold for b in blocks)


def test_named_powers_start_their_own_paragraph():
    text = "Tiene dos. Escudo (O): le protege de todo. Rayo (U): dispara lejos." + PADDING
    assert [lead for _text, lead in said(text)] == ["", "Escudo (O):", "Rayo (U):"]


def test_plain_prose_short_texts_and_your_own_breaks_are_left_alone():
    assert textlayout.blocks("Prosa; sin marcas; ni números; ninguna." + PADDING) == []
    assert textlayout.blocks("Uno: - Dos. - Tres.") == []
    assert textlayout.blocks("Lista: - Uno.\n- Dos." + PADDING) == []
