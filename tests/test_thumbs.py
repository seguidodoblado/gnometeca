"""Miniaturas guardadas: se dibujan una vez y se rehacen si cambia el libro."""
import os

from PIL import Image

from gnometeca import thumbs


def renderer(calls, color="red"):
    def render(path, page):
        calls.append((path, page))
        return Image.new("RGB", (800, 1100), color)
    return render


def test_the_page_is_drawn_once_and_then_comes_from_the_cache(tmp_path):
    book = tmp_path / "libro.pdf"
    book.write_bytes(b"%PDF")
    calls = []
    first = thumbs.get(tmp_path / "cache", str(book), 3, (104, 146), renderer(calls))
    again = thumbs.get(tmp_path / "cache", str(book), 3, (104, 146), renderer(calls))
    assert len(calls) == 1 and first.size == again.size and first.width <= 104 and first.height <= 146
    assert (next((tmp_path / "cache").glob("*.jpg")).stat().st_size) < 20_000
    thumbs.get(tmp_path / "cache", str(book), 4, (104, 146), renderer(calls))   # otra página, otra miniatura
    assert len(calls) == 2


def test_a_changed_book_is_drawn_again(tmp_path):
    book = tmp_path / "libro.pdf"
    book.write_bytes(b"%PDF")
    calls = []
    thumbs.get(tmp_path / "cache", str(book), 1, (104, 146), renderer(calls))
    book.write_bytes(b"%PDF-1.7 distinto")
    os.utime(book, (1, 1))
    thumbs.get(tmp_path / "cache", str(book), 1, (104, 146), renderer(calls))
    assert len(calls) == 2


def test_nothing_is_kept_for_a_missing_book_or_a_page_that_cannot_be_drawn(tmp_path):
    calls = []
    assert thumbs.get(tmp_path / "cache", str(tmp_path / "no.pdf"), 1, (104, 146), renderer(calls)) is not None
    assert thumbs.get(tmp_path / "cache", str(tmp_path / "no.pdf"), 1, (104, 146), lambda *_a: None) is None
    assert not (tmp_path / "cache").exists()


def test_a_broken_or_unwritable_cache_never_hides_the_page(tmp_path):
    book = tmp_path / "libro.pdf"
    book.write_bytes(b"%PDF")
    blocked = tmp_path / "es-un-fichero"
    blocked.write_text("x")
    assert thumbs.get(blocked, str(book), 1, (104, 146), renderer([])) is not None
    calls = []
    thumbs.get(tmp_path / "cache", str(book), 1, (104, 146), renderer(calls))
    next((tmp_path / "cache").glob("*.jpg")).write_bytes(b"roto")
    assert thumbs.get(tmp_path / "cache", str(book), 1, (104, 146), renderer(calls)) is not None and len(calls) == 2
