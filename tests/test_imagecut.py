"""Recortar una figura de una página y quitarle el fondo, conservando su interior."""
import numpy as np
from PIL import Image, ImageDraw

from gnometeca import imagecut

PAPER = (250, 248, 240)


def figure(gap: bool = False, noise: int = 0) -> Image.Image:
    """Una figura de línea sobre papel: contorno negro y el interior del mismo color que el papel (como un traje blanco)."""
    image = Image.new("RGB", (120, 160), PAPER)
    draw = ImageDraw.Draw(image)
    draw.ellipse((20, 20, 100, 140), outline=(0, 0, 0), width=4, fill=PAPER)
    if gap:   # un hueco de dos píxeles en el contorno, arriba del todo
        draw.rectangle((58, 17, 61, 26), fill=PAPER)
    if noise:
        pixels = np.asarray(image, dtype=np.int16)
        rng = np.random.default_rng(1)
        pixels = np.clip(pixels + rng.integers(-noise, noise + 1, pixels.shape), 0, 255)
        image = Image.fromarray(pixels.astype(np.uint8))
    return image


def alpha(image: Image.Image, at: tuple[int, int]) -> int:
    return image.getchannel("A").getpixel(at)


def test_the_background_goes_but_the_inside_of_the_figure_stays():
    """Lo que hace «Color a alfa»: borrar todo el blanco, también el de dentro. Aquí solo el que toca el borde."""
    result = imagecut.remove_background(figure())
    assert result.mode == "RGBA"
    assert alpha(result, (2, 2)) == 0 and alpha(result, (117, 157)) == 0          # el fondo, fuera
    assert alpha(result, (60, 80)) > 250                                           # el interior, conservado
    assert alpha(result, (21, 80)) >= 240                                          # y el contorno (con el borde suave)
    assert result.getpixel((60, 80))[:3] == PAPER                                  # con su color: no se ha tocado


def test_a_gap_in_the_outline_leaks_unless_the_ink_is_thickened_first():
    leaking = imagecut.remove_background(figure(gap=True), close=0)
    assert alpha(leaking, (60, 80)) < 5                                            # sin cerrar, el borrado entra por el hueco
    closed = imagecut.remove_background(figure(gap=True), close=2)
    assert alpha(closed, (60, 80)) > 250 and alpha(closed, (2, 2)) == 0            # cerrando, el interior se salva


def test_scanner_noise_in_the_paper_is_still_background():
    result = imagecut.remove_background(figure(noise=6))
    assert alpha(result, (2, 2)) == 0 and alpha(result, (60, 6)) == 0 and alpha(result, (60, 80)) > 250


def test_a_high_tolerance_eats_pale_ink_and_a_low_one_keeps_a_grey_halo():
    image = figure()
    ImageDraw.Draw(image).line((5, 5, 5, 40), fill=(200, 200, 190), width=2)       # un trazo pálido, apartado de la figura
    assert alpha(imagecut.remove_background(image, tolerance=10), (5, 20)) > 200   # tolerancia baja: se queda
    assert alpha(imagecut.remove_background(image, tolerance=90), (5, 20)) == 0    # alta: se confunde con el papel


def test_the_cut_uses_fractions_of_the_page_and_never_leaves_it():
    page = Image.new("RGB", (200, 400), "white")
    assert imagecut.pixels((0.5, 0.25, 1.0, 0.75), page.size) == (100, 100, 100, 200)
    assert imagecut.clamp_box((1.4, -0.2, 0.3, 0.5)) == (0.3, 0.0, 1.0, 0.5)       # ordenada y dentro de la página
    assert imagecut.cut(page, (0.5, 0.25, 1.0, 0.75)).size == (100, 200)
    assert imagecut.big_enough((0.0, 0.0, 0.5, 0.5), page.size)
    assert not imagecut.big_enough((0.1, 0.1, 0.12, 0.3), page.size)               # un clic suelto no es una figura


def test_trim_leaves_only_the_figure_and_a_small_margin():
    result = imagecut.trim(imagecut.remove_background(figure()), margin=2)
    assert 80 < result.width < 90 and 120 < result.height < 130                    # la elipse de 80 x 120, más el margen
    blank = Image.new("RGBA", (30, 30), (0, 0, 0, 0))
    assert imagecut.trim(blank).size == (30, 30)                                   # sin nada que recortar, no se toca


def test_a_big_scan_is_processed_in_reasonable_time():
    import time
    page = Image.new("RGB", (700, 900), PAPER)
    ImageDraw.Draw(page).ellipse((100, 100, 600, 800), outline=(0, 0, 0), width=6)
    began = time.time()
    imagecut.remove_background(page)
    assert time.time() - began < 6    # la vista previa se rehace al mover el control: no puede tardar una eternidad
