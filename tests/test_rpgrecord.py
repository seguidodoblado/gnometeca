"""El texto de una ficha del juego de rol, con líneas inventadas aquí (nada de los libros)."""
from comic_identify import rpgrecord as R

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

