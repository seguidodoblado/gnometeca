"""Lectura de los Gamer's Handbook del juego de rol: sin los libros, con páginas dibujadas aquí."""
import shutil

import pytest
from PIL import Image, ImageDraw

from gnometeca import rpg, rpgindex
from gnometeca.handbook import Handbook, HandbookError


@pytest.mark.parametrize("read, name", [
    ("| ABSORBING MAN", "ABSORBING MAN"), ("— — AIR-WALKER", "AIR-WALKER"), ("WARLOCK, ADAM", "WARLOCK, ADAM"),
    ("‘ADDITIONAL NOTES For SERPENT SOCIETY", "SERPENT SOCIETY"), ("DDITIONAL NOTES FOR CODE BLUE", "CODE BLUE"),
    ("CAPTAIN AMERICA [Original]", "CAPTAIN AMERICA (ORIGINAL)"), ("HUMAN TORCH Il", "HUMAN TORCH II"),
    ("DEVIL DINOSAUR & MOON-BOY", "DEVIL DINOSAUR & MOON-BOY"), ("SIF", "SIF"),
    ("", ""), ("ee -- 7", ""), ("tho ahilitv ta ranair", ""), ("| —", "")])
def test_the_title_is_cleaned_and_noise_is_not_a_name(read, name):
    assert rpg.clean_title(read) == name


def test_each_record_reaches_the_next_one_in_the_contents():
    assert [(entry.name, entry.pages) for entry in rpg.entries_from({5: "Ego", 3: "Eel", 11: "Fixer"}, 20)] == [
        ("EEL", [3, 4]), ("EGO", [5, 6, 7, 8, 9, 10]), ("FIXER", [11, 12])]
    assert rpg.gaps([3, 5, 11], 14) == [7, 9]            # los saltos de más de dos páginas, solo las impares
    assert rpg.gaps([7, 9], 14) == [3, 5, 11]            # y lo que quede antes y después


def test_a_contents_line_gives_names_and_pages():
    assert rpgindex.pairs("Arcanna .3 Puck . .69") == [("Arcanna", 3), ("Puck", 69)]
    assert rpgindex.pairs("Hodge, Cameron ... 33 Sif. A7") == [("Hodge, Cameron", 33), ("Sif", 47)]
    assert rpgindex.pairs("ISBN 0-88038-540-5") == [] == rpgindex.pairs("Volume 7")
    assert rpgindex.readable("Cassidy, Sean (Banshee)") and not rpgindex.readable("a ee I a Bits")
    assert rpgindex.spaced("DoctorDoom") == "Doctor Doom" and rpgindex.spaced("McCoy") == "McCoy"
    assert rpgindex.suspicious("sgardians") and not rpgindex.suspicious("Asgardians")


@pytest.mark.parametrize("read, name", [
    ("Destiny!", "Destiny I"), ("SHIELD!", "SHIELD I"), ("Carrion |", "Carrion I"), ("Hobgoblin ll", "Hobgoblin II"),
    ("Mirage Il", "Mirage II"), ("Ghost Rider Ill", "Ghost Rider III"), ("Hyperion|, Il", "Hyperion I, II"),
    ("Talismanlandll", "Talisman I and II"), ("Master Manlandll", "Master Man I and II"),
    ("Baron Zemo (land Ill)", "Baron Zemo (I and III)"), ("Red Skull", "Red Skull"), ("Novall", "Novall")])
def test_roman_numerals_read_from_the_contents(read, name):
    assert rpgindex.romans(read) == name


def test_short_and_capital_names_are_kept_and_a_year_is_not_a_page():
    assert all(rpgindex.readable(name) for name in ("SHIELD II", "SHIELD I", "S’ym", "AIM", "HYDRA"))
    assert not rpgindex.readable("AS A LS HE) BENS We")
    assert rpgindex.pairs('Spirit of "76. .221 YoungGods. .251') == [("Spirit of ’76", 221), ("YoungGods", 251)]
    assert rpgindex.pairs("Carrion |. .83 SHIELD |. .197") == [("Carrion I", 83), ("SHIELD I", 197)]
    assert rpgindex.suspicious("Novall") and rpgindex.suspicious("WHeadlok") and not rpgindex.suspicious("Cable")


def test_a_strip_that_is_part_of_the_previous_record_does_not_split_it():
    assert rpg._part_of("ZODIAC", "ZODIAC, ANDROID") and rpg._part_of("ZODIAC, HUMAN", "ZODIAC, ANDROID")
    assert rpg._part_of("WRECKER AND WRECKING CREW", "WRECKER")
    assert not rpg._part_of("HOBGOBLIN", "HOBGOBLIN II") and not rpg._part_of("DOCTOR DOOM", "DOCTOR DRUID")


def test_both_cuts_are_joined_and_numbers_out_of_order_corrected():
    left = ["Adversary", "Alchemy", "Atom", "Bloodstone", "Boxer", "Bullseye", "Carrion", "Chemistro", "Cloud"]
    right = ["Gladiator", "Goldbug", "Griffin", "Growth", "Hammer", "Harkness", "Headlok", "Hela", "Hodge"]
    numbers = [21, 23, 25, 27, 29, 31, 83, 35, 37]        # «33» leído como «83»
    cut = [f"{a} .{n} {b} .{97 + 2 * at}" for at, (a, b, n) in enumerate(zip(left, right, numbers, strict=True))]
    whole = [cut[0].replace("Adversary", "Adversaryy")]   # lo que dice el corte entero manda; el resto, del partido
    found = rpgindex.contents([(whole, cut)], 130)
    assert found.names[21] == "Adversaryy" and found.names[35] == "Chemistro" and found.names[33] == "Carrion"
    assert 83 not in found.names and found.names[97] == "Gladiator" and 34 not in found.names


def test_the_dot_leaders_are_erased_but_not_a_lone_dot():
    sheet = Image.new("L", (400, 100), 255)
    draw = ImageDraw.Draw(sheet)
    draw.rectangle((20, 30, 80, 60), fill=0)             # una «letra»
    for x in range(100, 300, 20):
        draw.rectangle((x, 55, x + 4, 59), fill=0)       # la hilera
    draw.rectangle((350, 20, 354, 24), fill=0)           # el punto de una «i»
    clean = rpgindex.without_leaders(sheet)
    assert clean.getpixel((50, 45)) == 0 and clean.getpixel((352, 22)) == 0
    assert all(clean.getpixel((x + 2, 57)) == 255 for x in range(100, 300, 20))


def strip(background, ink=None, border=False) -> Image.Image:
    image = Image.new("RGB", (1000, 100), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 20, 940, 90), fill=background)
    if border:
        draw.line((938, 20, 938, 90), fill="black", width=4)
    if ink:
        draw.rectangle((600, 40, 640, 70), fill=ink)
        draw.rectangle((660, 40, 700, 70), fill=ink)
    return image


@pytest.mark.parametrize("background, ink", [
    ((250, 235, 40), "black"), ((190, 190, 190), "black"), ((230, 110, 20), "black"), ((0, 150, 220), "black"),
    ((60, 20, 130), "white")])                       # la franja morada lleva las letras en blanco
def test_only_the_lettering_of_a_strip_of_any_colour_reaches_the_reader(background, ink):
    image = strip(background, ink, border=True)
    assert rpg.has_band(image)
    letters = rpg.band_letters(image, 100)
    assert letters.size == (161, 91)                 # los dos «signos» y su margen: ni fondo, ni papel, ni raya
    assert letters.histogram()[0] == 2 * 41 * 31
    assert rpg.read_title(image, lambda _image: "THOR") == "THOR"
    asked = []
    assert rpg.read_title(strip(background, border=True), lambda image: asked.append(1) or "RUIDO") == ""
    assert not asked and not rpg.has_band(Image.new("RGB", (1000, 100), "white"))


def test_a_page_tesseract_cannot_read_does_not_stop_the_book():
    def broken(_image):
        raise HandbookError("SIGFPE")
    assert rpg.read_title(strip((250, 235, 40), "black"), broken) == ""


@pytest.mark.skipif(shutil.which("pdftoppm") is None or shutil.which("pdfinfo") is None, reason="sin poppler-utils")
def test_a_pdf_is_indexed_from_its_contents_and_only_the_doubts_look_at_the_strips(tmp_path):
    def page(band=False, rows=0):
        image = Image.new("RGB", (1210, 1599), "white")
        draw = ImageDraw.Draw(image)
        if band:
            draw.rectangle((80, 30, 1180, 98), fill=(250, 235, 40))
            draw.rectangle((900, 48, 1100, 78), fill="black")
        for row in range(rows):                          # doce renglones de «índice»
            draw.rectangle((100, 300 + 60 * row, 500 + 30 * row, 314 + 60 * row), fill="black")
        return image
    pages = [page(), page(rows=12), page()] + [page(band=True) for _ in range(27)]
    book = tmp_path / "MU1.pdf"
    pages[0].save(book, "PDF", resolution=150, save_all=True, append_images=pages[1:])
    listed = [f"Hero {letter} .{number}" for letter, number in zip(
        "ABCDEFGHIJKL", [3, 5, 7, 9, 11, 13, 17, 19, 21, 23, 25, 27], strict=True)]

    def reader(image):    # los renglones se leen a la vez: cada uno se reconoce por su largo (al doble, a 300 ppp)
        return listed[round((image.width - 876) / 60)]
    asked, steps = [], []

    def titles(_image):
        asked.append(1)
        return "THOR"                                    # la página 15, que el índice no ha dado
    volume = rpg.read_volume(book, lambda done, total: steps.append((done, total)),
                             reader=reader, titles=titles)
    assert [(entry.name, entry.pages) for entry in volume.entries][5:7] == [("HERO F", [13, 14]), ("THOR", [15, 16])]
    assert len(asked) == 1 and steps[-1][0] == steps[-1][1] == 3    # dos hojas de índice y una sola franja
    assert rpg.page_image(str(book), 3).size[0] > 1000 and rpg.page_image(str(book), 40) is None
    index = Handbook(tmp_path / "rpg.json")
    index.add(volume)
    index.save()
    assert [entry.name for _volume, entry in Handbook(tmp_path / "rpg.json").find(["Thor"])] == ["THOR"]
    with pytest.raises(HandbookError):
        rpg.read_volume(book, reader=lambda _image: "", titles=titles)


def test_the_known_slip_of_the_printed_contents_is_undone_only_when_read_exactly_so():
    assert rpg.without_errata({79: "Moon Knight", 81: "Moondragon", 83: "Moonstone"}) == {
        79: "Moondragon", 81: "Moon Knight", 83: "Moonstone"}
    for right in ({79: "Moondragon", 81: "Moon Knight"}, {5: "Moon Knight", 7: "Moondragon"}, {79: "Moon Knight"}):
        assert rpg.without_errata(right) == right
