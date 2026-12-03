import base64
import io

import pytest
from PIL import Image

from gnometeca import imagesearch


def picture(kind: str) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (12, 8), "red").save(data, kind)
    return data.getvalue()


def test_the_search_goes_to_google_images_with_your_words():
    assert imagesearch.search_url(" Uatu & co ") == "https://www.google.com/search?udm=2&q=Uatu+%26+co"


def test_a_thumbnail_inside_the_page_and_a_web_image_are_both_fetched(tmp_path):
    inline = "data:image/jpeg;base64," + base64.b64encode(picture("JPEG")).decode()
    assert imagesearch.fetch(inline, tmp_path).suffix == ".jpg"
    asked = []

    def opener(request, timeout):
        asked.append(request.full_url)
        return io.BytesIO(picture("GIF"))
    assert imagesearch.fetch("https://example.org/a.gif", tmp_path, opener).suffix == ".png" and asked


@pytest.mark.parametrize("uri", ["file:///etc/passwd", "data:text/html;base64,AAAA", "https://example.org/no"])
def test_anything_that_is_not_an_image_is_refused(tmp_path, uri):
    with pytest.raises(imagesearch.ImageSearchError):
        imagesearch.fetch(uri, tmp_path, lambda _request, timeout: io.BytesIO(b"<html>"))
    assert not list(tmp_path.glob("*"))
