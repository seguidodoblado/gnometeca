"""Personajes en la Wikipedia en español (sin interfaz), con su API oficial: una búsqueda por clic, solo cuando se pide.

El texto es CC BY-SA 4.0: se muestra la introducción del artículo, con su enlace y la licencia. La búsqueda de Wikipedia
devuelve a menudo otro personaje, así que solo se da por bueno un artículo cuyo sujeto sea claramente ese nombre."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .covers import thumbnail_bytes
from .gcd import fold
from .i18n import _
from .wikiarticle import WikiPage, parse_article

HOST = "es.wikipedia.org"
API = f"https://{HOST}/w/api.php"
SITE = f"https://{HOST}/"
LICENSE_NAME = "CC BY-SA 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/deed.es"
MIN_INTERVAL = 2.0          # segundos entre peticiones: Wikipedia corta pronto a quien va deprisa
TIMEOUT = 30
MAX_BYTES = 6_000_000       # los artículos largos pasan de 1 MB en HTML
IMAGE_HOSTS = (".wikimedia.org",)
IMAGE_SIDE = 400
CACHE_SECONDS = 30 * 24 * 3600
USER_AGENT = f"gnometeca/{__version__} (https://github.com/seguidodoblado/gnometeca; consultas puntuales)"

_COMICS = re.compile(r"marvel", re.IGNORECASE)
# «Kull de Atlantis… es un personaje ficticio creado por Robert E. Howard»: en los cómics de Marvel pero no de Marvel
_FICTIONAL = re.compile(r"\b(?:es|fue|son) (?:un |una |el |la |unos )?(?:personajes? (?:de ficci[oó]n|ficticios?)|"
                        r"superh[eé]ro)", re.IGNORECASE)
_BEING = re.compile(r"personaje|superh[eé]ro|supervillan|villan|equipo|raza|grupo|mutante|nombre de varios", re.IGNORECASE)


class WikipediaError(Exception):
    """No se pudo consultar Wikipedia."""


@dataclass
class Article:
    title: str
    extract: str       # la introducción, en texto
    url: str


@dataclass
class Found:
    clear: list[Article]       # su sujeto es ese nombre: si es uno solo, se enseña
    possible: list[Article]    # hablan de Marvel pero no está claro que sean él: se dejan elegir


class Fetcher:
    def __init__(self, min_interval: float = MIN_INTERVAL):
        self.min_interval = min_interval
        self._last = float("-inf")

    def get(self, url: str) -> bytes:
        host = urllib.parse.urlparse(url).netloc
        if host != HOST and not host.endswith(IMAGE_HOSTS):
            raise WikipediaError(_("Solo se consulta {HOST}, no «{url}».").format(HOST=HOST, url=url))
        wait = self._last + self.min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                data = response.read(MAX_BYTES + 1)
        except (urllib.error.URLError, OSError) as error:
            raise WikipediaError(_("No se pudo descargar {url}: {error}").format(url=url, error=error)) from error
        finally:
            self._last = time.monotonic()
        if len(data) > MAX_BYTES:
            raise WikipediaError(_("{url} es demasiado grande.").format(url=url))
        return data


def search_url(name: str, free: bool = False) -> str:
    """`free`: se busca tal cual lo que escribas, y con más resultados."""
    limit = 12 if free else 6
    return API + "?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "maxlag": 5, "generator": "search",
        "gsrsearch": name if free else f"{name} Marvel",
        "gsrlimit": limit, "prop": "extracts|info|pageprops", "exintro": 1, "explaintext": 1, "exlimit": limit,
        "inprop": "url", "ppprop": "disambiguation"})


def clean_name(name: str) -> str:
    """El nombre sin lo que va entre paréntesis («(II)», «(flashback)»): Wikipedia no lo escribe así."""
    return re.sub(r"\s*\([^()]*\)", "", name).strip()


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[\"'«»“”\u200b]", "", fold(text)).split())


def _is_subject(name: str, article: Article) -> bool:
    """Si el artículo trata de `name`: es su título o aparece en el sujeto de la primera frase («Northstar o Estrella
    del Norte es…»), no más adelante."""
    wanted = _plain(name)
    if _plain(clean_name(article.title)) == wanted:
        return True
    first = article.extract.split("\n", 1)[0]
    parts = re.split(r"\s(?:es|fue|son)\s", re.sub(r"\([^()]*\)", " ", first), maxsplit=1)
    if len(parts) < 2 or len(parts[0]) > 120:
        return False
    return re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", _plain(parts[0])) is not None


def _own_character(name: str, article: Article) -> bool:
    """Si es sin duda un personaje de ficción que se llama así, aunque su artículo no hable de Marvel: su título empieza
    por el nombre, es su sujeto y la primera frase lo presenta como personaje."""
    wanted, title = _plain(name), _plain(clean_name(article.title))
    return ((title == wanted or title.startswith(wanted + " ")) and _is_subject(name, article)
            and _FICTIONAL.search(article.extract.split("\n", 1)[0]) is not None)


def _mentions(name: str, article: Article) -> bool:
    return re.search(rf"(?<!\w){re.escape(_plain(name))}(?!\w)",
                     _plain(f"{article.title} {article.extract}")) is not None


def parse_results(data: bytes) -> list[tuple[int, Article]]:
    """(puesto, artículo) de cada resultado que sirve: sin las desambiguaciones ni los vacíos."""
    try:
        payload = json.loads(data)
        pages = sorted(payload.get("query", {}).get("pages", {}).values(), key=lambda page: page["index"])
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise WikipediaError(_("La respuesta de Wikipedia no se entiende.")) from error
    if "error" in payload:
        raise WikipediaError(str(payload["error"].get("info", payload["error"])))
    return [(position, Article(page["title"], extract, page.get("fullurl", "")))
            for position, page in enumerate(pages)
            if (extract := page.get("extract", "").strip()) and "disambiguation" not in page.get("pageprops", {})]


def parse_search(data: bytes, name: str) -> Found:
    found, outsiders = Found([], []), []
    for position, article in parse_results(data):
        extract = article.extract
        if not (_COMICS.search(extract) and _BEING.search(extract)):
            # solo el primer resultado de la búsqueda: más abajo, un tocayo ajeno a los cómics es más probable
            if position == 0 and _own_character(name, article):
                outsiders.append(article)
            continue
        (found.clear if _is_subject(name, article) else found.possible).append(article)
    if not found.clear:   # uno de Marvel que sea claramente él tiene preferencia
        found.clear = outsiders
    if named := [article for article in found.possible if _mentions(name, article)]:
        found.possible = named   # habiendo quien lo nombra, los que ni eso sobran
    return found


def article_url(title: str) -> str:
    return API + "?" + urllib.parse.urlencode({
        "action": "parse", "format": "json", "formatversion": 2, "page": title, "prop": "text", "redirects": 1,
        "disableeditsection": 1, "disabletoc": 1, "maxlag": 5})


def parse_response(data: bytes) -> WikiPage:
    try:
        found = json.loads(data)["parse"]
        return parse_article(found["text"], found["title"])
    except (ValueError, KeyError, TypeError) as error:
        raise WikipediaError(_("La respuesta de Wikipedia no se entiende.")) from error


class WikipediaClient:
    """`cache` guarda cada respuesta (con `get_page` y `store_page`) para no repetir la consulta en un mes, y las
    imágenes (con `get_cover` y `store_cover`)."""

    def __init__(self, cache, fetch: Callable[[str], bytes] | None = None):
        self.cache = cache
        self.fetch = Fetcher().get if fetch is None else fetch

    def _cached(self, key: str, url: str, parse):
        known = self.cache.get_page(key)
        if known is not None and time.time() - known[1].timestamp() < CACHE_SECONDS:
            return parse(known[0])
        raw = self.fetch(url)
        result = parse(raw)   # si no se entiende, no se guarda
        self.cache.store_page(key, raw)
        return result

    def article(self, title: str) -> WikiPage:
        """El artículo entero, ya partido en las partes que enseña el panel."""
        return self._cached(f"wikipedia-article:{title}", article_url(title), parse_response)

    def image(self, url: str) -> bytes:
        """La imagen de la ficha lateral, reducida: se descarga una vez y queda en la base local."""
        if (known := self.cache.get_cover(url)) is not None:
            return known
        small = thumbnail_bytes(self.fetch(url), IMAGE_SIDE)
        if small is None:
            raise WikipediaError(_("«{image}» no es una imagen válida.").format(image=url))
        self.cache.store_cover(url, small)
        return small

    def search(self, name: str) -> Found:
        wanted = clean_name(name)
        return self._cached(f"wikipedia:{_plain(wanted)}", search_url(wanted), lambda raw: parse_search(raw, wanted))

    def results(self, text: str) -> list[Article]:
        """Todo lo que da Wikipedia para `text`, sin filtrar: para elegir tú."""
        return self._cached(f"wikipedia-free:{_plain(text)}", search_url(text, True),
                            lambda raw: [article for _position, article in parse_results(raw)])


class Choices:
    """El artículo que elegiste para cada nombre."""

    def __init__(self, path: Path):
        self.path = path
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
            self.known: dict = found if isinstance(found, dict) else {}
        except (OSError, ValueError):
            self.known = {}

    def get(self, name: str) -> Article | None:
        found = self.known.get(_plain(clean_name(name)))
        if isinstance(found, list) and len(found) == 2 and all(isinstance(part, str) for part in found):
            return Article(found[0], "", found[1])
        return None

    def choose(self, name: str, article: Article) -> None:
        self.known[_plain(clean_name(name))] = [article.title, article.url]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps(self.known, ensure_ascii=False), encoding="utf-8")
        draft.replace(self.path)
