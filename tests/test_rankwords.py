from gnometeca import rankwords, textsub


def said(text, found):
    return [(text[start:end], code) for start, end, code in found]


def test_english_ranks_are_capitalized_like_in_the_books():
    text = "Amazing protection, good aim and Shift-X or Class 1000 energy."
    assert said(text, rankwords.english(text)) == [("Amazing", "AM"), ("Shift-X", "SHX"), ("Class 1000", "CL1000")]


def test_spanish_common_words_need_the_original_or_a_context():
    original = "Amazing protection and Good rank resistance. Shift Y and CL1000."
    text = "Protección asombrosa, un buen plan, resistencia de rango bueno. Cambio Y y clase 1.000; un tipo normal."
    assert said(text, rankwords.spanish(text, original)) == [
        ("asombrosa", "AM"), ("buen", "GD"), ("bueno", "GD"), ("Cambio Y", "SHY"), ("clase 1.000", "CL1000")]


def test_a_material_next_to_a_rank_word_counts_as_context_even_without_the_original_capitalized():
    # el original del libro a veces no pone el rango en mayúscula ahí (no es él quien lo confirma): basta con que
    # vaya pegado a «material», igual que con «rango», «nivel» o «intensidad»
    original = "Armed with weapons of monstrous intensity. The helmet is a monstrous material."
    text = "Armado con armas de intensidad Monstruosa. El casco es un material monstruoso."
    assert said(text, rankwords.spanish(text, original)) == [("Monstruosa", "MN"), ("monstruoso", "MN")]


def test_spanish_text_of_your_own():
    text = "Una fuerza monstruosa y un buen ojo; intensidad pobre."
    assert said(text, rankwords.spanish(text)) == [("monstruosa", "MN"), ("pobre", "PR")]


def test_replace_whole_words_keeping_capitals():
    assert textsub.replace("PUNISHER: the Punisher's van, not Punishers.", "punisher", "Castigador") == (
        "CASTIGADOR: the Castigador's van, not Punishers.", 2)
    assert textsub.replace("Nada", "", "x") == ("Nada", 0)


def test_how_a_marked_rank_is_written_and_colored():
    assert rankwords.written("MONSTRUOSA", "MN", True) == "Monstruosa"
    assert rankwords.written("Shift-X", "SHX", True) == "Divino X"
    assert rankwords.written("CL 1.000", "CL1000", True) == "Cósmico 1000"
    assert rankwords.written("Shift X", "SHX", False) == "Shift X"
    assert rankwords.readable("#4527a0", True) != "#4527a0" and rankwords.readable("#ffe14d", False) != "#ffe14d"
