import io
import zipfile

import pytest
from PIL import Image, ImageDraw

from comic_identify.handbook import (
    Handbook,
    HandbookError,
    clean_header,
    header_band,
    key,
    page_image,
    query_names,
    read_volume,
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
