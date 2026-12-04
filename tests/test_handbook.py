import io
import zipfile

import pytest
from PIL import Image, ImageDraw

from gnometeca.handbook import (
    Entry,
    Handbook,
    HandbookError,
    Volume,
    clean_header,
    display_name,
    entries_from,
    header_band,
    key,
    lines_from,
    page_image,
    parse_record,
    query_names,
    read_volume,
    text_columns,
)


def jpeg(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG")
    return buffer.getvalue()


def data_page(mark: int) -> bytes:
    """Una página de datos inventada: apaisada, con la franja negra; el ancho de su «nombre» dice cuál es."""
    image = Image.new("RGB", (1500, 1000), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 50, 1500, 90), fill="black")
    draw.rectangle((60, 60, 60 + mark * 100, 80), fill="white")
    return jpeg(image)


def figure_page() -> bytes:
    image = Image.new("RGB", (1000, 1500), "white")   # tumbada: más alta que ancha
    ImageDraw.Draw(image).rectangle((0, 0, 200, 1500), fill="red")   # la «cabeza», a la izquierda
    return jpeg(image)


NAMES = {1: "ALF Il |", 2: "DRAKE, FRANK", 3: "~ y."}


def fake_reader(band) -> str:
    dark = sum(1 for x in range(band.width) if band.getpixel((x, band.height // 2)) < 128)
    return NAMES[round(dark * 2 / 100)]


@pytest.fixture
def book(tmp_path):
    path = tmp_path / "handbook.cbz"
    pages = [figure_page(), data_page(1), data_page(1), figure_page(), data_page(2), figure_page(), data_page(3)]
    with zipfile.ZipFile(path, "w") as archive:
        for number, data in enumerate(pages):
            archive.writestr(f"p{number:03}.jpg", data)
    return path


def test_only_data_pages_have_a_header_band():
    assert header_band(data_page(2)) is not None
    assert header_band(figure_page()) is None
    assert header_band(jpeg(Image.new("RGB", (1500, 1000), "white"))) is None and header_band(b"no") is None


def test_the_read_name_is_cleaned_and_junk_is_dropped():
    assert clean_header("BLACK KNIGHT Il\n") == "BLACK KNIGHT II"
    assert clean_header("COTTONMOUTH Ul |") == "COTTONMOUTH II"
    assert clean_header("MALEKITH THe ACCURSED") == "MALEKITH THE ACCURSED"
    assert clean_header("ARCHANGEL oO") == "ARCHANGEL"
    assert clean_header("BARON BLOOD 1") == clean_header("BARON BLOOD |") == "BARON BLOOD I"
    assert clean_header("! FOXFIRE") == "FOXFIRE" and clean_header("GOLIATH :") == "GOLIATH"
    for junk in ("~ y.", "bal i:", "ee", "a.m i", "", "= SB Bea B BB ease me Um wT"):
        assert clean_header(junk) == ""


def test_a_volume_is_indexed_with_its_figures_and_rotated(book):
    steps = []
    volume = read_volume(book, lambda done, total: steps.append((done, total)), fake_reader)
    assert [(e.name, e.pages, e.figure) for e in volume.entries] == [
        ("ALF II", [1, 2], 0), ("DRAKE, FRANK", [4], 3)]
    assert steps[-1] == (7, 7) and volume.current
    upright = page_image(str(book), 0, upright=True)
    assert upright.size == (1500, 1000) and upright.getpixel((750, 50))[1] < 100   # la cabeza, arriba
    assert page_image(str(book), 0).size == (1000, 1500) and page_image(str(book), 99) is None
    book.write_bytes(book.read_bytes() + b" ")
    assert not volume.current


def test_a_file_without_records_is_refused(tmp_path):
    path = tmp_path / "otro.cbz"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.jpg", figure_page())
    with pytest.raises(HandbookError):
        read_volume(path, reader=fake_reader)


def test_names_are_matched_exactly_never_by_likeness_and_choices_are_remembered(book, tmp_path):
    index = Handbook(tmp_path / "handbook.json")
    index.add(read_volume(book, reader=fake_reader))
    index.save()
    index = Handbook(tmp_path / "handbook.json")

    def found(*queries):
        return [entry.name for _volume, entry in index.find(queries)]
    assert found("Alf") == found("alf ii") == ["ALF II"]
    assert found("Frank Drake") == found("Nadie", "Frank Drake") == ["DRAKE, FRANK"]
    assert found("Frank Drak") == [] and index.suggest("Frank Drak") == ["DRAKE, FRANK"]
    assert index.suggest("dra") == ["DRAKE, FRANK"] and index.suggest("") == []
    index.choose("Estrella del Norte", "ALF II")
    assert [e.name for _v, e in Handbook(tmp_path / "handbook.json").find(["Estrella del Norte"])] == ["ALF II"]


def test_queries_come_from_every_part_of_a_title():
    assert query_names("Aaron Stack / Hombre Máquina") == ["Aaron Stack", "Hombre Máquina"]
    assert query_names("Ant-Man (Henry Pym)", "ant man") == ["Ant-Man", "Henry Pym"]
    assert key("The Thing") == key("Thing") and key("DRAKE, FRANK") == key("Frank Drake")


def tsv(*lines) -> str:
    """Como la salida de tesseract: (confianza, texto) por línea."""
    rows = ["level\tpage\tblock\tpar\tline\tword\tl\tt\tw\th\tconf\ttext"]
    for number, (confidence, text) in enumerate(lines):
        rows += [f"5\t1\t1\t1\t{number}\t{n}\t0\t0\t1\t1\t{confidence}\t{word}" for n, word in enumerate(text.split())]
    return "\n".join(rows)


def test_the_drawing_is_left_out_of_the_read_lines():
    assert lines_from(tsv((95, "Eyes: Blue"), (30, "we \\ N W ="))) == ["Eyes: Blue"]


def test_titles_keep_their_hyphen_unless_the_word_is_written_whole_elsewhere():
    record = parse_record(["Real name: Mar-Vell", "Height: 6", "Weight: 1", "Eyes: x", "First appearance: SUPER-",
                           "HEROES #18; CAPTAIN MARVEL #1; CAP-", "TAIN MAR-", "VEL #2"])
    assert dict(record[-1].fields)["First appearance"] == "SUPER-HEROES #18; CAPTAIN MARVEL #1; CAPTAIN MARVEL #2"


def test_the_record_is_split_into_sections_and_fields():
    record = parse_record([
        "BIOGRAPHICAL DATA", "Real name: Alf", "Place of birth: City on the", "planet Melmac: south",
        "Extent of education: military train-", "ing", "Height: 3'", "Intelligence: Above normal",
        "Strength: (without nega-bands) human,", "(with nega-", "bands) more", "Design and manufacture of parapher-",
        "nalia: Melmac", "First appearance: ALF SUPER-", "HEROES #18"])
    assert [(s.title, [label for label, _v in s.fields]) for s in record] == [
        ("Biographical data", ["Real name", "Place of birth", "Extent of education"]),
        ("Physical description", ["Height"]),
        ("Powers and abilities", ["Intelligence", "Strength", "Design and manufacture of paraphernalia"]),
        ("Bibliography", ["First appearance"])]
    values = {label: value for s in record for label, value in s.fields}
    assert values["Place of birth"] == "City on the planet Melmac: south"   # dos puntos a media línea no cortan
    assert values["Extent of education"] == "military training"
    assert values["Strength"].endswith("(with nega-bands) more")
    assert parse_record(["Un apéndice", "sin datos"]) == []


def test_a_data_page_is_split_in_its_columns():
    image = Image.new("RGB", (3000, 2000), "white")
    draw = ImageDraw.Draw(image)
    for top in (150, 1750):
        draw.rectangle((0, top, 3000, top + 70), fill="black")
    for left in (150, 850, 1550, 2250):
        for line in range(300, 1600, 40):
            draw.rectangle((left, line, left + 620, line + 20), fill="black")
    assert [column.width for column in text_columns(image)] == [677] * 4
    assert text_columns(Image.new("RGB", (3000, 2000), "white")) == []


def test_an_illustration_over_the_gutter_does_not_merge_two_columns():
    image = Image.new("RGB", (3000, 2000), "white")
    draw = ImageDraw.Draw(image)
    for top in (150, 1750):
        draw.rectangle((0, top, 3000, top + 70), fill="black")
    for left in (150, 850, 1550, 2250):
        for line in range(300, 1600, 40):
            draw.rectangle((left, line, left + 620, line + 20), fill="black")
    draw.rectangle((850, 250, 2170, 900), fill="black")   # cruza el hueco entre la segunda y la tercera
    widths = [column.width for column in text_columns(image)]
    assert len(widths) == 4 and max(widths) - min(widths) < 20


@pytest.mark.parametrize("name, shown", [
    ("CAPTAIN MARVEL II", "Captain Marvel II"), ("THOR II", "Thor II"), ("UNION JACK III", "Union Jack III"),
    ("PHANTOM RIDER IV", "Phantom Rider IV"), ("CAPTAIN MARVEL I", "Captain Marvel I"), ("THOR", "Thor"),
    ("SPIDER-WOMAN II", "Spider-Woman II"), ("MS. MARVEL II", "Ms. Marvel II"), ("DIAMOND LIL", "Diamond Lil"),
    ("JACK O' LANTERN II", "Jack O' Lantern II"), ("DEVIL'S SLAYER", "Devil's Slayer"), ("VIPER", "Viper")])
def test_names_are_shown_with_their_roman_numerals(name, shown):
    assert display_name(name) == shown



def test_a_character_can_be_marked_as_without_a_record(tmp_path):
    index = Handbook(tmp_path / "handbook.json")
    index.add(Volume("libro.pdf", 1, 1.0, [Entry("CAPTAIN MARVEL", [1])]))
    index.choose_none("Genis-Vell")
    again = Handbook(tmp_path / "handbook.json")
    assert again.without(["Genis-Vell", "Captain Marvel"]) and again.find(["Genis-Vell", "Captain Marvel"]) == []
    again.forget(["Genis-Vell"])
    assert not again.without(["Genis-Vell"]) and again.find(["Genis-Vell", "Captain Marvel"])


def test_a_second_plate_and_a_record_that_starts_again_is_another_version():
    headers = ["", "WOLVERINE", "", "WOLVERINE", "", "X-MEN ROSTER", "", "X-MEN ROSTER"]
    found = entries_from(headers, lambda page: page == 3)
    assert [(e.name, e.pages, e.figure) for e in found] == [
        ("WOLVERINE", [1], 0), ("WOLVERINE", [3], 2), ("X-MEN ROSTER", [5, 7], 4)]
