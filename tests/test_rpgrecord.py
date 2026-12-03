"""El texto de una ficha del juego de rol, con líneas inventadas aquí (nada de los libros)."""
from gnometeca import rpgrecord as R

HERO = ["STATISTICS", "F AM(50)", "A EX(20)", "Ss GD(10)", "E EX(20)", "R TY(6)", "| EX(20)", "P TY(6)",
        "Health: 100", "Karma: 32", "Resources: PR(4)", "Popularity: 7", "BACKGROUND", "Real Name: Ana Pru-",
        "eba", "Occupation: Tester", "KNOWN POWERS", "Sight: She sees", "far away.", "Talents: Testing.",
        "HISTORY", "A long story."]


def test_a_record_is_split_in_its_parts_and_its_sums_check():
    record = R.parse(HERO)
    member, = record.members
    stats = member.statistics
    assert [(s.rank, s.number) for s in stats.abilities][:3] == [("AM", 50), ("EX", 20), ("GD", 10)]
    assert (stats.health, stats.karma, stats.resources) == (100, 32, "PR(4)") and stats.checks and record.reliable
    assert member.background == [("Real Name", "Ana Prueba"), ("Occupation", "Tester")]
    assert member.texts["powers"] == [("Sight", "She sees far away.")]
    assert member.texts["talents"] == [("", "Testing.")] and member.texts["history"] == [("", "A long story.")]


def test_a_misread_number_comes_from_the_sum_only_when_there_is_no_doubt():
    wrong = [line.replace("E EX(20)", "E EX(80)") for line in HERO]
    stats = R.parse(wrong).statistics[0]
    assert stats.abilities[3] == R.Stat("EX", 20, True) and stats.checks
    two = [line.replace("E EX(20)", "E EX(80)").replace("A EX(20)", "A EX(70)") for line in HERO]
    assert not R.parse(two).statistics[0].checks        # dos dudosos: no se adivina
    lost = [line for line in HERO if not line.startswith("Ss ")]
    stats = R.parse(lost).statistics[0]                  # una línea perdida no descoloca las demás
    assert stats.abilities[3].number == 20 and stats.abilities[2] == R.Stat() and not stats.checks
    assert R.stat("TY (50)") == R.Stat("", 50)           # el rango y la cifra se contradicen
    varies = [line.replace("Karma: 32", "Karma: Varies") for line in HERO]
    stats = R.parse(varies).statistics[0]
    assert stats.unsummable and not stats.checks


def test_a_group_is_split_by_member_and_a_mix_is_not_trusted():
    second = ["TATTER-", "DEMALION", *HERO[:13], "Real Name: Otro"]
    record = R.parse(["ANA PRUEBA", *HERO[:15], *second])
    assert [member.name for member in record.members] == ["ANA PRUEBA", "TATTERDEMALION"] and record.reliable
    assert record.members[1].background == [("Real Name", "Otro")]
    assert not R.parse([*HERO[:15], "Real Name: Otra"]).reliable                # dos veces el mismo dato
    assert not R.parse([*HERO[:12], *HERO[:12]]).reliable                       # dos bloques sin nombre


def test_the_strips_of_low_confidence_keep_the_statistics():
    def tsv(*words):
        return "\n".join(["cabecera", *("\t".join(["5", "1", "1", "1", str(line), "1", "0", "0", "0", "0", str(conf),
                                                    word]) for line, conf, word in words)])
    assert R.lines_from(tsv((1, 80, "E"), (1, 30, "RM(80)"), (2, 20, "ruido"), (2, 25, "dibujo"))) == ["E RM(80)"]


def test_texts_go_as_sections_and_your_corrections_go_on_top():
    member = R.parse(HERO).members[0]
    assert [(section.title, [label for label, _value in section.fields]) for section in R.sections(member)] == [
        ("Background", ["Real Name", "Occupation"]), ("Powers", ["Sight"]), ("Talents", ["Talents"]),
        ("History", ["History"])]
    fixed = R.corrected(member.statistics, {"A": "RM 30", "P": " ", "health": "110"})
    assert fixed.abilities[1] == R.Stat("RM", 30) and fixed.abilities[6] == R.Stat() and fixed.health == 110
    assert member.statistics.abilities[1] == R.Stat("EX", 20) and member.statistics.health == 100
    assert [R.rank_step(stat) for stat in (R.Stat("FE", 2), R.Stat("UN", 100), R.Stat("CL5000", 5000), R.Stat())] == [
        1, 10, 16, None]



def _block(*extra):
    return ["STATISTICS", *(f"{letter} EX(20)" for letter in "FASERIP"), "Health: 80", "Karma: 60", *extra]


def test_the_first_character_takes_the_name_of_the_entry_and_keeps_its_history():
    lines = [R.NEW_PAGE, *_block("BACKGROUND", "Real Name: Thor"), "BETA RAY THOR",
             *_block("BACKGROUND", "Real Name: Beta Ray Bill"), "ROLE-PLAYING NOTES", "A noble warrior.",
             R.NEW_PAGE, "HISTORY", "Thor is the son of Odin."]
    record = R.parse(lines, "THOR")
    thor, bill = record.members
    assert record.reliable and (thor.name, bill.name) == ("THOR", "BETA RAY THOR")
    assert thor.texts["history"] == [("", "Thor is the son of Odin.")] and "history" not in bill.texts


def test_a_history_in_the_middle_of_a_page_or_in_a_group_stays_with_whoever_it_follows():
    middle = [R.NEW_PAGE, *_block("TALENTS", "Some."), "BETA RAY THOR", *_block(), "HISTORY", "His own."]
    assert R.parse(middle, "THOR").members[1].texts["history"] == [("", "His own.")]
    group = [R.NEW_PAGE, "AUNTIE FREEZE", *_block("TALENTS", "Some."), "LETHA", *_block(), R.NEW_PAGE, "HISTORY", "Hers."]
    record = R.parse(group, "GRAPPLERS")
    assert [m.name for m in record.members] == ["AUNTIE FREEZE", "LETHA"]
    assert record.members[1].texts["history"] == [("", "Hers.")]


def _words(rows, labels=True, right=()):
    """Una página de mentira: cada fila de valores a 46 puntos de la anterior, con sus columnas a 290; debajo, «Health»
    y compañía. `right`: texto corriente de otra columna, a media altura entre filas."""
    from gnometeca.rpgtables import Word
    found = []
    for at, row in enumerate(rows):
        for column, value in enumerate(row):
            rank, number = value.split(" ")
            y = 400 + 46 * at + column   # no salen clavadas a la misma altura
            found.append(Word(490 + 290 * column, y, 40, 40, rank))
            found.append(Word(538 + 290 * column, y, 60, 40, number))
    found += [Word(1400 + 90 * n, 423 + 46 * n, 80, 40, "texto") for n in range(len(right))]
    below = 400 + 46 * len(rows)
    for at, (label, values) in enumerate(labels or []):
        found.append(Word(214, below + 46 * at, 110, 34, label))
        found += [Word(490 + 290 * column, below + 46 * at, 50, 40, value) for column, value in enumerate(values)]
    return found


def test_a_table_with_several_forms_is_read_column_by_column():
    from gnometeca import rpgtables
    from gnometeca.rpgtables import Word
    rows = [["UN (100)", "RM (30)"], *[["EX (20)", "TY (6)"]] * 6]
    words = _words(rows, [("Health:", ["160", "48"]), ("Karma:", ["60", "18"]), ("Resources:", ["so", "PR (4)"]),
                          ("Popularity:", ["50", "so"])], right=range(7))
    words += [Word(490, 340, 150, 40, "Original"), Word(780, 296, 90, 40, "Hela-"), Word(780, 340, 110, 40, "Cursed"),
              Word(214, 280, 220, 40, "STATISTICS:")]
    table = rpgtables.tables(words)
    assert len(table) == 1
    first, second = table[0].columns
    assert (first.name, second.name) == ("Original", "Hela-Cursed")
    assert first.abilities == ["UN (100)", *["EX (20)"] * 6] and second.abilities[0] == "RM (30)"
    assert (first.health, second.health, first.resources, second.resources, second.popularity) == (
        "160", "48", "", "PR (4)", "")   # lo que no tiene forma de dato queda vacío
    left, top, right, bottom = table[0].box
    assert left <= 214 and 280 < top <= 296 and right >= 878 and bottom >= 400 + 46 * 10


def test_ordinary_pages_and_records_side_by_side_are_not_tables():
    from gnometeca import rpgtables
    from gnometeca.rpgtables import Word
    one = _words([["EX (20)"]] * 7, [("Health:", ["80"])])
    assert rpgtables.tables(one) == []
    side = _words([["EX (20)", "TY (6)"]] * 7, [("Health:", ["80"])])
    side.append(Word(700, 400 + 46 * 7, 110, 34, "Health:"))   # cada ficha con el suyo
    assert rpgtables.tables(side) == []


def test_the_forms_go_to_their_character_and_each_one_is_checked():
    from gnometeca import rpgtables
    record = R.parse([R.NEW_PAGE, "STATISTICS", "TALENTS", "A.", "BETA RAY THOR", *_block()], "THOR")
    good = rpgtables.Column("Original", ["EX (20)"] * 7, "80", "60", "", "50")
    wrong = rpgtables.Column("Hela-Cursed", ["TY (6)"] * 7, "200", "18", "PR (4)", "—10")
    R.add_forms(record, [R.form_from(good), R.form_from(wrong)])
    thor, bill = record.members
    assert [form.name for form in thor.forms] == ["Original", "Hela-Cursed"] and len(bill.forms) == 1
    assert thor.forms[0].statistics.checks and not thor.forms[1].statistics.checks
    assert thor.forms[1].statistics.popularity == "—10"
    assert R._decode(R._encode(record)) == record


def test_a_speck_of_the_scan_does_not_hide_a_heading():
    record = R.parse(["BACKGROUND", "Past Group Affiliations: Avengers", "(0 KNOWN POWERS:", "Invulnerability: Much.",
                      "falents: Medicine.", "He has TALENTS in plenty"])
    member = record.members[0]
    assert member.background == [("Past Group Affiliations", "Avengers")]
    assert member.texts["powers"] == [("Invulnerability", "Much.")]
    assert member.texts["talents"] == [("", "Medicine. He has TALENTS in plenty")]


def test_health_and_karma_written_in_one_line_go_to_each_form_in_turn():
    from gnometeca import rpgtables
    from gnometeca.rpgtables import Word
    words = _words([["GD (10)", "TY (6)"]] * 7, [])
    below = 400 + 46 * 7
    for at, text in enumerate(["Health: I: 40; II: 24", "Karma: |: 30; II: 18", "Resources: RM(30)", "Popularity: 0"]):
        x = 214
        for word in text.split():
            wide = 18 * len(word)
            words.append(Word(x if x == 214 else max(x, 490), below + 46 * at, wide, 34, word))
            x = max(x, 400) + wide + 14 if x == 214 else max(x, 490) + wide + 14
    words.append(Word(520, 355, 20, 36, "ul"))
    first, second = rpgtables.tables(words)[0].columns
    assert (first.health, second.health, first.karma, second.karma) == ("40", "24", "30", "18")
    assert first.resources == second.resources == "RM(30)" and first.popularity == second.popularity == "0"
    assert first.name == second.name == ""
    assert R.form_from(first).statistics.checks and R.form_from(second).statistics.checks


def test_the_spanish_written_by_hand_goes_over_the_english_and_says_what_is_missing():
    member = R.Member("THOR", background=[("Real Name", "Thor"), ("Occupation", "Warrior")],
                      texts={"powers": [("Flight", "He flies."), ("", "More.")], "history": [("", "Born.")]})
    assert R.missing_spanish(member) == 6   # los dos datos, los tres textos y el subtítulo
    member.es_background = {"Occupation": "Guerrero", "Real Name": "Thor"}
    member.es_texts = {"powers": [("Vuelo", "Vuela."), ("", "")]}
    shown = {section.title: section.fields for section in R.written_spanish(member, R.sections(member))}
    assert shown["Background"] == [("Real Name", "Thor"), ("Occupation", "Guerrero")]
    assert shown["Powers"] == [("Vuelo", "Vuela."), ("Powers", "More.")]
    assert shown["History"] == [("History", "Born.")]
    assert R.missing_spanish(member) == 2
    record = R.Record([member])
    assert R._decode(R._encode(record)) == record


def tsv(*lines):
    rows = ["header"]
    for number, words in enumerate(lines):
        rows += ["\t".join(["5", "1", "1", "1", str(number), str(at), "0", "0", "1", "1", str(confidence), word])
                 for at, (word, confidence) in enumerate(words)]
    return "\n".join(rows)


def test_a_smudge_before_the_heading_does_not_lose_the_statistics():
    found = R.lines_from(tsv([("~—", 0), ("STATISTICS", 46)], [("Ss", 20), ("CL5000", 20)]))
    assert found == ["~— STATISTICS", "Ss CL5000"]
    record = R.parse(["-.STATISTICS", "F CL5000", "A RM (30)"])
    assert [(a.rank, a.number) for a in record.members[0].statistics.abilities[:2]] == [("CL5000", 5000), ("RM", 30)]


def test_a_sentence_ending_in_a_label_word_does_not_open_that_datum():
    record = R.parse(["BACKGROUND", "Legal Status: On a visa in his civilian", "identity.",
                              "identity: Secret"])
    assert record.members[0].background == [("Legal Status", "On a visa in his civilian identity."),
                                            ("Identity", "Secret")]
    assert record.reliable
