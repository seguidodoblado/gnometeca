"""Personajes en ComicVine (sin interfaz): buscarlos, su ficha partida en apartados, lo que elegiste y los trozos en que
se traduce. Cada consulta se hace solo cuando se pide, con tu clave, y se guarda para no repetirla en un mes. La clave
nunca forma parte de lo que se guarda."""
import json
import re
import time
import urllib.parse
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from .comicvine import ComicVineClient, ComicVineError
from .covers import thumbnail_bytes
from .gcd import fold
from .i18n import _

SITE = "https://comicvine.gamespot.com/"
IMAGE_HOST = "gamespot.com"
MARVEL = "Marvel"
MIN_INTERVAL = 1.0          # segundos entre peticiones: ComicVine bloquea a quien va deprisa
CACHE_SECONDS = 30 * 24 * 3600
IMAGE_SIDE = 400
PORTRAIT_SIDE = 600         # la de la ficha, al doble de lo que ocupa: se ve nítida en pantallas escaladas
LARGE_SIDE = 1600           # y la que se abre en grande
CHUNK = 5000                # caracteres por petición de traducción: una historia entera no cabe en una
_BLOCK_TAGS = {"p": "p", "li": "li", "h3": "h", "h4": "h", "h5": "h"}
_SKIPPED = {"table", "figure", "figcaption", "script", "style"}


@dataclass
class Hit:
    ident: int
    name: str
    real_name: str = ""
    publisher: str = ""
    aliases: list[str] = field(default_factory=list)
    deck: str = ""
    appearances: int = 0
    image: str = ""
    url: str = ""
    large: str = ""     # la misma imagen con más detalle, para la ficha y para verla en grande


@dataclass
class Section:
    title: str                      # vacío: lo que va antes del primer apartado
    blocks: list[tuple[str, str]] = field(default_factory=list)   # («p», «li», «h» o «img», texto o url)


@dataclass
class IssueHit:
    ident: int
    series: str
    number: str = ""
    name: str = ""
    date: str = ""
    url: str = ""
    cover: str = ""


@dataclass
class Character:
    hit: Hit
    first_appearance: str = ""
    powers: list[str] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)


class _Description(HTMLParser):
    """La descripción de ComicVine: cada «h2» abre un apartado; fuera tablas y pies de imagen."""

    def __init__(self):
        super().__init__()
        self.sections = [Section("")]
        self._kind = ""
        self._text: list[str] = []
        self._skip = 0

    def _close(self):
        text = " ".join("".join(self._text).split())
        if text and self._kind == "h2":
            self.sections.append(Section(text))
        elif text:
            self.sections[-1].blocks.append((self._kind or "p", text))
        self._kind, self._text = "", []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            # se cuela aunque esté en un <figure> (que sigue sin dejar pasar su <figcaption>): en su sitio exacto,
            # como en la web
            if src := dict(attrs).get("src"):
                self._close()
                self.sections[-1].blocks.append(("img", src))
            return
        if tag in _SKIPPED:
            self._skip += 1
        elif not self._skip and (tag == "h2" or tag in _BLOCK_TAGS):
            self._close()
            self._kind = "h2" if tag == "h2" else _BLOCK_TAGS[tag]
        elif not self._skip and tag == "br":
            self._text.append(" ")

    def handle_endtag(self, tag):
        if tag in _SKIPPED:
            self._skip = max(0, self._skip - 1)
        elif not self._skip and (tag == "h2" or tag in _BLOCK_TAGS):
            self._close()

    def handle_data(self, data):
        if not self._skip:
            self._text.append(data)

    def result(self) -> list[Section]:
        self.close()
        self._close()
        return [section for section in self.sections if section.blocks]


def parse_description(html: str) -> list[Section]:
    parser = _Description()
    parser.feed(html or "")
    found = parser.result()
    # los poderes, lo primero: es lo que más ayuda a reconocer a alguien; el resto, en el orden de la web
    return sorted(found, key=lambda section: not section.title.lower().startswith("powers"))


def parse_hit(data: dict) -> Hit:
    image = data.get("image") or {}
    return Hit(int(data["id"]), str(data.get("name") or "").strip(), str(data.get("real_name") or "").strip(),
               str((data.get("publisher") or {}).get("name") or ""),
               [line.strip() for line in str(data.get("aliases") or "").splitlines() if line.strip()],
               str(data.get("deck") or "").strip(), int(data.get("count_of_issue_appearances") or 0),
               str(image.get("small_url") or image.get("thumb_url") or ""), str(data.get("site_detail_url") or ""),
               str(image.get("super_url") or image.get("screen_url") or image.get("medium_url")
                   or image.get("small_url") or ""))


def parse_issue(data: dict) -> IssueHit:
    volume = data.get("volume") or {}
    cover = str((data.get("image") or {}).get("small_url") or "")
    return IssueHit(int(data["id"]), str(volume.get("name") or "").strip(), str(data.get("issue_number") or ""),
                    str(data.get("name") or "").strip(), str(data.get("cover_date") or ""),
                    str(data.get("site_detail_url") or ""), cover)


def parse_character(data: dict) -> Character:
    first = data.get("first_appeared_in_issue") or {}
    appeared = str(first.get("name") or "").strip()
    if number := str(first.get("issue_number") or "").strip():
        appeared = f"{appeared} (#{number})" if appeared else f"#{number}"
    return Character(parse_hit(data), appeared,
                     [str(power.get("name")) for power in data.get("powers") or [] if power.get("name")],
                     parse_description(str(data.get("description") or "")))


def name_key(name: str) -> str:
    """Para comparar nombres: sin acentos, signos, lo que va entre paréntesis ni el artículo («El Águila» → «aguila»)."""
    plain = re.sub(r"\([^()]*\)", " ", fold(name)).strip()
    return re.sub(r"[^a-z0-9]", "", re.sub(r"^(the|el|la|los|las) ", "", plain))


def ordered(hits: Sequence[Hit], publisher: str = MARVEL) -> tuple[list[Hit], list[Hit]]:
    """Los de Marvel y los demás, cada grupo en el orden de ComicVine."""
    return ([hit for hit in hits if hit.publisher == publisher],
            [hit for hit in hits if hit.publisher != publisher])


def clear_match(hits: Sequence[Hit], name: str) -> Hit | None:
    """El que se puede abrir sin preguntar: el único de Marvel que se llama así o tiene ese alias. Ser el primero o el
    que más aparece no basta."""
    wanted = name_key(name)
    found = [hit for hit in ordered(hits)[0] if wanted and wanted in {name_key(n) for n in (hit.name, *hit.aliases)}]
    return found[0] if len(found) == 1 else None


def tidy_powers(original: Sequence, translated: Sequence) -> list:
    """La traducción antes de guardarla: la línea de poderes es una lista, y cada uno empieza en mayúscula y sin punto
    final (los traductores los devuelven en minúscula tras cada coma)."""
    found = []
    for source, section in zip(original, translated, strict=True):
        fields = []
        for (kind, english), (label, spanish) in zip(source.fields, section.fields, strict=True):
            title, colon, rest = spanish.partition(":")
            if kind == "li" and english.startswith("Powers: ") and colon:
                names = (name.strip().rstrip(".").strip() for name in rest.split(","))
                spanish = f"{title}: " + ", ".join(name[0].upper() + name[1:] for name in names if name)
            fields.append((label, spanish))
        found.append(type(section)(section.title, fields))
    return found


def chunks(blocks: Sequence[tuple[str, str]], size: int = CHUNK) -> list[list[tuple[str, str]]]:
    """Los bloques en grupos que se pueden traducir de una vez, sin partir ninguno."""
    found: list[list[tuple[str, str]]] = []
    length = 0
    for kind, text in blocks:
        if not found or length + len(text) > size:
            found.append([])
            length = 0
        found[-1].append((kind, text))
        length += len(text)
    return found


class ComicVineCharacters:
    """`cache` guarda las respuestas (`get_page`, `store_page`) y las imágenes (`get_cover`, `store_cover`)."""

    def __init__(self, cache, client: Callable[[str], ComicVineClient] = ComicVineClient,
                 interval: float = MIN_INTERVAL):
        self.cache, self._client, self.interval = cache, client, interval
        self._last = float("-inf")

    def _wait(self):
        pause = self._last + self.interval - time.monotonic()
        if pause > 0:
            time.sleep(pause)
        self._last = time.monotonic()

    def _cached(self, key: str, fetch: Callable[[], object], parse):
        known = self.cache.get_page(key)
        if known is not None and time.time() - known[1].timestamp() < CACHE_SECONDS:
            return parse(json.loads(known[0]))
        self._wait()
        raw = fetch()
        try:
            result = parse(raw)   # si no se entiende, no se guarda
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise ComicVineError(_("Respuesta de ComicVine no válida.")) from error
        self.cache.store_page(key, json.dumps(raw).encode())
        return result

    def search(self, api_key: str, text: str) -> list[Hit]:
        query = " ".join(text.split())
        return self._cached(f"search:{query.lower()}", lambda: self._client(api_key).search_characters(query),
                            lambda raw: [parse_hit(item) for item in raw])

    def character(self, api_key: str, ident: int) -> Character:
        return self._cached(f"character:{ident}", lambda: self._client(api_key).character(ident), parse_character)

    def issues(self, api_key: str, character_id: int, offset: int = 0,
              limit: int = 100) -> tuple[list[IssueHit], int]:
        """Una página del listado de cómics en los que sale, con el total."""
        # «v3»: fuerza a descartar lo que se cacheó filtrando /issues/ por personaje (ni «character» ni
        # «character_credits» son campos admitidos ahí: el filtro se ignoraba sin avisar y daba el listado
        # entero sin filtrar). Ahora se piden los números por su identificador, los que trae el propio personaje.
        return self._cached(
            f"character-issues-v3:{character_id}:{offset}:{limit}",
            lambda: self._client(api_key).character_issues(character_id, limit, offset),
            lambda raw: ([parse_issue(item) for item in raw[0]], raw[1]))

    def volume_issues(self, api_key: str, volume_id: int, offset: int = 0,
                      limit: int = 100) -> tuple[list[IssueHit], int]:
        """Una página del índice de números de una serie, con el total."""
        return self._cached(
            f"volume-issues:{volume_id}:{offset}:{limit}",
            lambda: self._client(api_key).volume_issues(volume_id, limit, offset),
            lambda raw: ([parse_issue(item) for item in raw[0]], raw[1]))

    def image(self, api_key: str, url: str, side: int = IMAGE_SIDE) -> bytes | None:
        """Reducida y guardada. Solo de los servidores de ComicVine, y sin enviarles la clave."""
        parts = urllib.parse.urlparse(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or not (host == IMAGE_HOST or host.endswith("." + IMAGE_HOST)):
            return None
        stored = url if side == IMAGE_SIDE else f"{url}#{side}"
        if (known := self.cache.get_cover(stored)) is not None:
            return known
        self._wait()
        small = thumbnail_bytes(self._client(api_key).download(url), side)
        if small is not None:
            self.cache.store_cover(stored, small)
        return small


class Choices:
    """El personaje de ComicVine que elegiste para cada nombre."""

    def __init__(self, path: Path):
        self.path = path
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
            self.known: dict = found if isinstance(found, dict) else {}
        except (OSError, ValueError):
            self.known = {}

    def get(self, name: str) -> int | None:
        found = self.known.get(name_key(name))
        return found if isinstance(found, int) else None

    def choose(self, name: str, ident: int) -> None:
        self.known[name_key(name)] = ident
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps(self.known), encoding="utf-8")
        draft.replace(self.path)
