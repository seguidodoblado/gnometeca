"""Fuente fichas.universomarvel.com: catálogo de las ediciones españolas de Marvel (Forum/Planeta, Panini, Vértice…).

Es una web personal, sin API ni volcado y con publicidad, así que NO se rastrea entera: aquí solo se descarga el
índice de series (una página por editorial: unas pocas peticiones, con pausa entre ellas y una identificación
honesta) y se guarda en una base local para buscar al escribir. Las fichas de cada ejemplar se pedirán solo cuando
el usuario abra una.
"""
import html
import json
import re
import sqlite3
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlparse

from . import __version__
from .covers import thumbnail_bytes
from .gcd import fold
from .i18n import _
from .personajes import INDEX_PAGE, Character, CharacterRef, parse_character, parse_character_index
from .umficha import (
    PARSER_VERSION,
    Ficha,
    SeriesIssue,
    Story,
    Subpage,
    UsaRef,
    parse_ficha,
    parse_series_page,
    parse_series_subpages,
    split_names,
    subpages_for,
)

CHARACTER_INDEX_AGE = timedelta(days=30)
HOST = "fichas.universomarvel.com"
BASE = f"https://{HOST}/"
# Las editoriales que enlaza la portada de la web (cada una con una página de índice). Salen primero las cuatro que
# licenciaron Marvel en España y después las que la han publicado alguna vez.
PUBLISHERS = {"Forum/Planeta": "forum.html", "Panini": "panini.html", "Vértice": "vertice.html",
              "Bruguera": "bruguera.html", "Manhattan": "manhattan.html", "Ferma": "ferma.html", "Laida": "laida.html",
              "Novaro": "novaro.html", "Montena": "montena.html", "Distrinovel": "distrinovel.html",
              "Surco": "surco.html", "Rasgos": "rasgos.html", "Zinco": "zinco.html", "Norma": "ned.html",
              "Vid": "vid.html", "Sword Studio": "swords.html", "Dolmen": "dolmen.html", "Kraken": "kraken.html",
              "ECC": "ecc.html", "Diábolo": "diabolo.html", "Ediciones Recreativas": "er.html",
              "Dronte": "edronte.html", "Toutain": "toutain.html", "Nueva Frontera": "nfrontera.html",
              "Ediprint": "ediprint.html", "Hitpress": "hitpress.html", "Editorial Valenciana": "edval.html",
              "Ediciones B": "edb.html", "Yermo": "yermo.html", "Cartem": "cartem.html",
              "Producciones Editoriales": "ped.html"}
# Editorial y sello de cada colección (tus dos datos distintos al normalizar): el sello es lo impreso en el ejemplar y
# la editorial quien lo publica. Solo se rellena lo que se sabe con certeza (el nombre que da la propia web a cada
# editorial); el resto se completa a mano al normalizar.
EDITION_BY_PUBLISHER = {"Forum/Planeta": ("Planeta DeAgostini", "Forum"), "Panini": ("Panini Comics", ""),
                        "Vértice": ("Ediciones Vértice", ""), "Bruguera": ("Editorial Bruguera", ""),
                        "Manhattan": ("Ediciones Manhattan", ""), "Ferma": ("Editorial Ferma", ""),
                        "Laida": ("Editorial Laida", ""), "Novaro": ("Editorial Novaro", ""),
                        "Montena": ("Editorial Montena", ""), "Distrinovel": ("Editorial Distrinovel", ""),
                        "Surco": ("Ediciones Surco", ""), "Rasgos": ("Ediciones Rasgos", ""),
                        "Zinco": ("Ediciones Zinco", ""), "Norma": ("Norma Editorial", ""),
                        "Vid": ("Editorial Vid", ""), "Sword Studio": ("Sword Studio", ""),
                        "Dolmen": ("Dolmen Editorial", ""), "Kraken": ("Kraken Editorial", ""),
                        "ECC": ("ECC Ediciones", ""), "Diábolo": ("Diábolo Ediciones", ""),
                        "Ediciones Recreativas": ("Ediciones Recreativas", ""), "Dronte": ("Ediciones Dronte", ""),
                        "Toutain": ("Toutain Editor", ""), "Nueva Frontera": ("Ediciones Nueva Frontera", ""),
                        "Ediprint": ("Ediprint", ""), "Hitpress": ("Hitpress", ""),
                        "Editorial Valenciana": ("Editorial Valenciana", ""), "Ediciones B": ("Ediciones B", ""),
                        "Yermo": ("Yermo Ediciones", ""), "Cartem": ("Cartem Comics", ""),
                        "Producciones Editoriales": ("Producciones Editoriales", "")}
# cómo firma cada una su ficha (el final del título: «… nº 1 - Forum»); la que no esté aquí se usa tal cual
PUBLISHER_BY_SITE = {"Forum": "Forum/Planeta", "Panini": "Panini", "Vértice": "Vértice"}
SCHEMA_VERSION = 1
MIN_INTERVAL = 1.5          # segundos entre peticiones: es un servidor pequeño
TIMEOUT = 20
MAX_BYTES = 5_000_000
COVER_SIDE = 500          # lado mayor, en píxeles, de las portadas que se guardan
USER_AGENT = f"gnometeca/{__version__} (herramienta personal de catalogación; consultas puntuales)"
# `series` se rehace al volver a descargar el índice; lo demás (números y fichas ya consultados) se conserva siempre.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS series (id INTEGER PRIMARY KEY, publisher TEXT, section TEXT, title TEXT, folded TEXT,
                                   page TEXT, UNIQUE (publisher, title, page));
CREATE TABLE IF NOT EXISTS series_issues (series_page TEXT, position INTEGER, group_title TEXT, label TEXT, page TEXT,
                                          PRIMARY KEY (series_page, position));
CREATE TABLE IF NOT EXISTS series_subpages (series_page TEXT, position INTEGER, label TEXT, page TEXT,
                                            PRIMARY KEY (series_page, position));
CREATE TABLE IF NOT EXISTS series_fetched (series_page TEXT PRIMARY KEY, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS fichas (page TEXT PRIMARY KEY, fetched_at TEXT, parser_version INTEGER, html BLOB,
                                   data TEXT, barcode TEXT);
CREATE TABLE IF NOT EXISTS covers (image TEXT PRIMARY KEY, fetched_at TEXT, data BLOB);
CREATE TABLE IF NOT EXISTS pages (page TEXT PRIMARY KEY, fetched_at TEXT, html BLOB);
CREATE INDEX IF NOT EXISTS fichas_barcode ON fichas (barcode) WHERE barcode <> '';
"""
_SECTION_OR_OPTION = re.compile(r"<H2[^>]*>(.*?)</H2>|<option([^>]*)>(.*?)</option>", re.DOTALL | re.IGNORECASE)
_VALUE = re.compile(r'value\s*=\s*["\']([^"\']*)["\']', re.IGNORECASE)
_CHARSET = re.compile(rb'charset\s*=\s*["\']?([\w-]+)', re.IGNORECASE)
_TAGS = re.compile(r"<[^>]+>")


class UniversoMarvelError(Exception):
    """No se pudo descargar o leer el índice."""


@dataclass(frozen=True)
class Entry:
    publisher: str
    section: str        # «Series Regulares y Limitadas», «Especiales», «Formato Bolsillo»…
    title: str          # «Alpha Flight vol.1»
    page: str           # ruta relativa a la web: «aphff_v1.html» (o «esp/alertap.html» si es una ficha suelta)

    @property
    def url(self) -> str:
        return urljoin(BASE, self.page)

    @property
    def is_single_issue(self) -> bool:
        """Una ficha suelta (un especial, un número único) y no la página de una serie con su lista de números."""
        return self.page.startswith("esp/")


_VOLUME = re.compile(r"^(?P<name>.+?)\s+vol\.?\s*(?P<volume>\d+)\b\s*(?P<rest>.*)$", re.IGNORECASE)
_TITLE_NUMBER = re.compile(r"^(?P<series>.+?\s+vol\.?\s*\d+)\s+n[º°o]\s*\.?\s*(?P<number>\S.*)$", re.IGNORECASE)


def split_volume(title: str) -> tuple[str, str]:
    """«Spiderman vol.2» -> («Spiderman», «2»); sin «vol.N», (título, «»). El volumen 1 se deja vacío: solo importa
    cuando hay un reinicio de numeración."""
    match = _VOLUME.match(title.strip())
    if not match or match.group("rest").strip():
        return title.strip(), ""
    return match.group("name").strip(), "" if match.group("volume") == "1" else match.group("volume")


def ficha_page(url: str) -> str:
    """La ruta relativa («esp/amalgambwagshif11.html») si `url` es la ficha de un ejemplar español de la web, y si no, vacío."""
    parsed = urlparse(url or "")
    if parsed.hostname != HOST or not re.fullmatch(r"/esp/[^/]+\.html", parsed.path):
        return ""
    return parsed.path.lstrip("/")


def split_ficha_title(title: str) -> tuple[str, str]:
    """«Spiderman vol.1 nº 301» -> («Spiderman vol.1», «301»); si no tiene número, (título, «»)."""
    match = _TITLE_NUMBER.match(title.strip())
    return (match.group("series").strip(), match.group("number").strip()) if match else (title.strip(), "")


def decode(data: bytes) -> str:
    """El texto de una página. La web declara ISO-8859-1 en unas páginas y nada en otras, pero en todas usa el € y las
    comillas de Windows-1252 (como hace un navegador con ese «ISO-8859-1»), que es lo que se lee."""
    match = _CHARSET.search(data[:2048])
    declared = match.group(1).decode("ascii", "replace").lower() if match else ""
    charset = "cp1252" if declared in ("", "iso-8859-1", "latin-1", "latin1", "windows-1252") else declared
    try:
        return data.decode(charset, errors="replace")
    except LookupError:
        return data.decode("cp1252", errors="replace")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub("", text))).strip()


def parse_index(data: bytes, publisher: str) -> list[Entry]:
    """Las series que lista la página de una editorial: cada `<option value="página.html">Título</option>`, con la
    sección (`<H2>`) bajo la que aparece. Se ignoran los que no llevan una página `.html` propia."""
    section, found, seen = "", [], set()
    for match in _SECTION_OR_OPTION.finditer(decode(data)):
        if match.group(1) is not None:
            section = _clean(match.group(1))
            continue
        value = _VALUE.search(match.group(2))
        title = _clean(match.group(3))
        if not value or not title or not value.group(1).lower().endswith(".html"):
            continue
        entry = Entry(publisher, section, title, value.group(1).strip())
        if (entry.title, entry.page) not in seen:
            seen.add((entry.title, entry.page))
            found.append(entry)
    return found


class Fetcher:
    """Descarga páginas de la web con pausa entre peticiones; nunca sale de su servidor."""

    def __init__(self, min_interval: float = MIN_INTERVAL):
        self.min_interval = min_interval
        self._last = float("-inf")   # aún no hubo petición: la primera no espera (monotonic arranca con el equipo)

    def get(self, url: str) -> bytes:
        if urlparse(url).netloc != HOST:
            raise UniversoMarvelError(_("Solo se consulta {HOST}, no «{url}».").format(HOST=HOST, url=url))
        wait = self._last + self.min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                data = response.read(MAX_BYTES + 1)
        except (urllib.error.URLError, OSError) as error:
            raise UniversoMarvelError(_("No se pudo descargar {url}: {error}").format(url=url, error=error)) from error
        finally:
            self._last = time.monotonic()
        if len(data) > MAX_BYTES:
            raise UniversoMarvelError(_("{url} es demasiado grande.").format(url=url))
        return data


def build_index(target: Path, publishers: dict[str, str] | None = None, fetch: Callable[[str], bytes] | None = None,
                progress: Callable[[str], None] = lambda _message: None) -> int:
    """Descarga las páginas de las editoriales y guarda sus series en `target`; devuelve cuántas. Todo se descarga
    antes de tocar la base y se sustituye en una sola transacción: si algo falla (o una página viene vacía), el
    índice anterior sigue igual. Las fichas ya consultadas no se tocan."""
    publishers = PUBLISHERS if publishers is None else publishers
    fetch = Fetcher().get if fetch is None else fetch
    entries: list[Entry] = []
    for number, (publisher, page) in enumerate(publishers.items(), 1):
        progress(_("Descargando el índice de {publisher} ({number}/{len})…").format(publisher=publisher, number=number, len=len(publishers)))
        found = parse_index(fetch(urljoin(BASE, page)), publisher)
        if not found:
            raise UniversoMarvelError(_("La página de {publisher} no trae ninguna serie: ¿ha cambiado la web?").format(publisher=publisher))
        entries += found
    # una serie repetida en una página de la web cuenta una vez (la base no admite dos iguales)
    entries = list({(e.publisher, e.title, e.page): e for e in entries}.values())
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(target)) as db:
        db.executescript(_SCHEMA)
        with db:
            db.execute("DELETE FROM series")
            db.executemany("INSERT INTO series (publisher, section, title, folded, page) VALUES (?, ?, ?, ?, ?)",
                           [(e.publisher, e.section, e.title, fold(e.title), e.page) for e in entries])
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return len(entries)


def _ficha_from_json(text: str) -> Ficha:
    data = json.loads(text)
    data["stories"] = [Story(**{**story, "usa": [UsaRef(**ref) for ref in story.get("usa", [])]})
                       for story in data.get("stories", [])]
    return Ficha(**data)


def _like(token: str) -> str:
    return "%" + token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class UniversoMarvelIndex:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)   # p. ej. ComicVine, sin índice local propio que ya la cree

    def is_ready(self) -> bool:
        if not self.path.exists():
            return False
        try:
            with closing(sqlite3.connect(self.path)) as db:
                return db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        except sqlite3.DatabaseError:
            return False

    def issues_of(self, series_page: str) -> list[SeriesIssue] | None:
        """Los números de una página de serie ya consultada; None si aún no se ha descargado."""
        with closing(sqlite3.connect(self.path)) as db:
            if not db.execute("SELECT 1 FROM series_fetched WHERE series_page = ?", (series_page,)).fetchone():
                return None
            return [SeriesIssue(*row) for row in db.execute(
                "SELECT group_title, label, page FROM series_issues WHERE series_page = ? ORDER BY position",
                (series_page,))]

    def subpages_of(self, series_page: str) -> list[Subpage]:
        with closing(sqlite3.connect(self.path)) as db:
            return [Subpage(*row) for row in db.execute(
                "SELECT label, page FROM series_subpages WHERE series_page = ? ORDER BY position", (series_page,))]

    def store_issues(self, series_page: str, issues: list[SeriesIssue], subpages: list[Subpage] = ()) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM series_issues WHERE series_page = ?", (series_page,))
            db.execute("DELETE FROM series_subpages WHERE series_page = ?", (series_page,))
            db.executemany("INSERT INTO series_subpages VALUES (?, ?, ?, ?)",
                           [(series_page, n, sub.label, sub.page) for n, sub in enumerate(subpages)])
            db.executemany("INSERT INTO series_issues VALUES (?, ?, ?, ?, ?)",
                           [(series_page, n, i.group, i.label, i.page) for n, i in enumerate(issues)])
            db.execute("INSERT OR REPLACE INTO series_fetched VALUES (?, ?)",
                       (series_page, datetime.now().astimezone().isoformat(timespec="seconds")))

    def get_ficha(self, page: str) -> Ficha | None:
        """La ficha guardada de esa página; si se leyó con una versión anterior del lector, se vuelve a leer del HTML
        original guardado (sin volver a pedirlo a la web)."""
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT parser_version, html, data FROM fichas WHERE page = ?", (page,)).fetchone()
            if row is None:
                return None
            version, packed, data = row
            if version == PARSER_VERSION:
                return _ficha_from_json(data)
            ficha = parse_ficha(decode(zlib.decompress(packed)), urljoin(BASE, page))
            with db:
                db.execute("UPDATE fichas SET parser_version = ?, data = ?, barcode = ? WHERE page = ?",
                           (PARSER_VERSION, json.dumps(asdict(ficha), ensure_ascii=False), ficha.barcode, page))
            return ficha

    def store_ficha(self, page: str, raw: bytes, ficha: Ficha) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO fichas VALUES (?, ?, ?, ?, ?, ?)",
                       (page, datetime.now().astimezone().isoformat(timespec="seconds"), PARSER_VERSION,
                        zlib.compress(raw), json.dumps(asdict(ficha), ensure_ascii=False), ficha.barcode))

    def get_cover(self, image: str) -> bytes | None:
        """La portada guardada de una ficha (ruta relativa a la web, «esp/portadas/x.jpg»); None si aún no está."""
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(_SCHEMA)   # las bases creadas con una versión anterior no tienen esta tabla
            row = db.execute("SELECT data FROM covers WHERE image = ?", (image,)).fetchone()
            return row[0] if row else None

    def store_cover(self, image: str, data: bytes) -> None:
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(_SCHEMA)
            with db:
                db.execute("INSERT OR REPLACE INTO covers VALUES (?, ?, ?)",
                           (image, datetime.now().astimezone().isoformat(timespec="seconds"), data))

    def get_page(self, page: str) -> tuple[bytes, datetime] | None:
        """El HTML guardado de una página que se lee al vuelo (las de personajes) y cuándo se descargó."""
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(_SCHEMA)
            row = db.execute("SELECT html, fetched_at FROM pages WHERE page = ?", (page,)).fetchone()
        return (zlib.decompress(row[0]), datetime.fromisoformat(row[1])) if row else None

    def store_page(self, page: str, raw: bytes) -> None:
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(_SCHEMA)
            with db:
                db.execute("INSERT OR REPLACE INTO pages VALUES (?, ?, ?)",
                           (page, datetime.now().astimezone().isoformat(timespec="seconds"), zlib.compress(raw)))

    def by_barcode(self, code: str) -> list[str]:
        """Páginas de las fichas ya guardadas con ese código de barras (solo dígitos)."""
        digits = re.sub(r"\D", "", code)
        if not digits:
            return []
        with closing(sqlite3.connect(self.path)) as db:
            return [row[0] for row in db.execute("SELECT page FROM fichas WHERE barcode = ?", (digits,))]

    def counts(self) -> dict[str, int]:
        """Series por editorial."""
        with closing(sqlite3.connect(self.path)) as db:
            return dict(db.execute("SELECT publisher, COUNT(*) FROM series GROUP BY publisher ORDER BY publisher"))

    def search(self, text: str, limit: int = 30, publisher: str = "") -> list[Entry]:
        """Series cuyo título contiene todas las palabras de `text` (sin tildes ni mayúsculas); «spider man» también
        encuentra «Spiderman». `publisher` acota por editorial (contiene). Primero los que empiezan por lo escrito."""
        tokens = re.findall(r"\w+", fold(text))[:6]
        if not tokens:
            return []
        variants = [tokens]
        if len(tokens) >= 2:
            variants.append([tokens[0] + tokens[1], *tokens[2:]])
        wanted = fold(publisher.strip())
        found: dict[tuple[str, str, str], tuple[int, int, Entry]] = {}
        with closing(sqlite3.connect(self.path)) as db:
            for variant in variants:
                clause = " AND ".join("folded LIKE ? ESCAPE '\\'" for _term in variant)
                rows = db.execute(f"SELECT publisher, section, title, page, folded FROM series WHERE {clause}",
                                  [_like(t) for t in variant]).fetchall()
                for pub, section, title, page, folded in rows:
                    if wanted and wanted not in fold(pub):
                        continue
                    starts = 0 if folded.startswith(variant[0]) else 1
                    found.setdefault((pub, title, page), (starts, len(title), Entry(pub, section, title, page)))
        return [item[2] for item in sorted(found.values(), key=lambda item: item[:2])][:limit]


# Créditos de las fichas USA -> campo de ComicInfo (el argumento cuenta como guion; la rotulación se toma de la ficha
# española, que es la del ejemplar que tienes, no la del original)
STORY_ROLES = ("Argumento", "Guión", "Guion", "Lápiz", "Lápices", "Tinta", "Tintas", "Color", "Colores")
USA_CREDITS = {"Writer": ("Guión", "Guion", "Argumento"), "Penciller": ("Lápiz", "Lápices"),
               "Inker": ("Tinta", "Tintas"), "Colorist": ("Color", "Colores")}


@dataclass
class UsaInfo:
    credits: dict[str, str]     # campo de ComicInfo -> nombres separados por coma
    years: list[int]            # años de portada de los originales consultados
    missing: list[str]          # originales cuya ficha no se pudo leer (enlace roto, sin red…)
    approximate: list[str]      # originales en los que no se pudo saber qué historias son las de este ejemplar
    story_lines: list[str]      # una línea por historia USA: «- «Título» (Serie #N): Guión X · Lápiz Y · Tinta Z · Color W»
    summary: str = ""           # la sinopsis de esas historias, para el campo Resumen (vacío si la ficha no la trae)


class UniversoMarvelClient:
    """Consulta bajo demanda: cada página se descarga una sola vez y queda en la base local."""

    def __init__(self, index: UniversoMarvelIndex, fetch: Callable[[str], bytes] | None = None):
        self.index = index
        self.fetch = Fetcher().get if fetch is None else fetch

    def _load(self, key: str, url: str, title: str, refresh: bool = False,
              allow_empty: bool = False) -> tuple[list[SeriesIssue], list[Subpage]]:
        """Los números (o, en series largas, las subpáginas por rangos) de una página de serie; se descarga una vez."""
        if not refresh and (known := self.index.issues_of(key)) is not None:
            return known, self.index.subpages_of(key)
        html = decode(self.fetch(url))
        issues = parse_series_page(html, url)
        subpages = [] if issues else parse_series_subpages(html, url)
        if not issues and not subpages and not allow_empty:
            raise UniversoMarvelError(_("La página de «{title}» no trae ningún número: ¿ha cambiado la web?").format(title=title))
        self.index.store_issues(key, issues, subpages)
        return issues, subpages

    def series_issues(self, entry: Entry, refresh: bool = False) -> list[SeriesIssue]:
        """Los números que lista directamente la página de la serie (una entrada que ya es una ficha suelta, como un
        especial, es su único número). Las series largas los reparten en subpáginas: ver `find_issue`."""
        if entry.is_single_issue:
            return [SeriesIssue(entry.title, "", entry.page)]
        return self._load(entry.page, entry.url, entry.title, refresh)[0]

    def listing(self, entry: Entry, sub: Subpage | None = None) -> tuple[list[SeriesIssue], list[Subpage]]:
        """Lo que enseña la página de una colección, o la de uno de sus rangos (que puede no listar ningún número)."""
        if sub is not None:
            return self._load(sub.page, urljoin(BASE, sub.page), entry.title, allow_empty=True)
        return self._load(entry.page, entry.url, entry.title)

    def find_issue(self, entry: Entry, number: str) -> SeriesIssue | None:
        """El número `number` de la serie («07» y «7» son el mismo); en un especial suelto, el único que hay. Si la
        serie reparte sus números por rangos, solo se descarga la subpágina cuyo rango lo contiene."""
        if entry.is_single_issue:
            return self.series_issues(entry)[0]
        wanted = number.strip().lstrip("0") or number.strip()

        def match(issues):
            return next((i for i in issues if i.label.strip().lstrip("0") == wanted), None)
        issues, subpages = self._load(entry.page, entry.url, entry.title)
        if hit := match(issues):
            return hit
        for sub in subpages_for(subpages, number):
            # una subpágina puede listar los números sin ficha (solo un listado): se guarda vacía y no hay «nº»
            if hit := match(self._load(sub.page, urljoin(BASE, sub.page), entry.title, allow_empty=True)[0]):
                return hit
        return None

    def characters(self) -> list[CharacterRef]:
        """El índice de personajes: se descarga una vez y se renueva pasado un mes (la web lo va ampliando)."""
        known = self.index.get_page(INDEX_PAGE)
        if known is not None and datetime.now().astimezone() - known[1] < CHARACTER_INDEX_AGE:
            return parse_character_index(decode(known[0]), BASE + INDEX_PAGE)
        try:
            raw = self.fetch(BASE + INDEX_PAGE)
        except UniversoMarvelError:
            if known is None:
                raise
            raw = known[0]   # sin red vale el guardado
        found = parse_character_index(decode(raw), BASE + INDEX_PAGE)
        if not found:
            raise UniversoMarvelError(_("El índice de personajes no se entiende: ¿ha cambiado la web?"))
        self.index.store_page(INDEX_PAGE, raw)
        return found

    def character(self, page: str) -> Character:
        known = self.index.get_page(page)
        raw = known[0] if known else self.fetch(urljoin(BASE, page))
        character = parse_character(decode(raw), urljoin(BASE, page))
        if not character.title or not (character.facts or character.sections):
            raise UniversoMarvelError(_("La ficha de ese personaje no se entiende: ¿ha cambiado la web?"))
        if not known:
            self.index.store_page(page, raw)
        return character

    def cover(self, image: str, refresh: bool = False) -> bytes:
        """La portada de una ficha (ruta relativa a la web), reducida a `COVER_SIDE` px: se descarga una vez y queda
        en la base local. Para la huella y la miniatura no hace falta más, y las originales (~200 KB) engordarían
        la base y cada copia de seguridad."""
        if not refresh and (known := self.index.get_cover(image)) is not None:
            return known
        small = thumbnail_bytes(self.fetch(urljoin(BASE, image)), COVER_SIDE)
        if small is None:
            raise UniversoMarvelError(_("«{image}» no es una imagen válida.").format(image=image))
        self.index.store_cover(image, small)
        return small

    def ficha(self, page: str, refresh: bool = False) -> Ficha:
        if not refresh and (known := self.index.get_ficha(page)) is not None:
            return known
        url = urljoin(BASE, page)
        raw = self.fetch(url)
        ficha = parse_ficha(decode(raw), url)
        if not ficha.title:
            raise UniversoMarvelError(_("«{page}» no parece una ficha: ¿ha cambiado la web?").format(page=page))
        self.index.store_ficha(page, raw, ficha)
        return ficha

    def usa_info(self, refs: list[tuple[str, str]], spanish_page: str,
                 progress: Callable[[str], None] = lambda _message: None) -> UsaInfo:
        """Guion, lápiz, tinta y color de los originales USA que recoge un ejemplar español. De cada ficha USA solo
        cuentan las historias que enlazan a `spanish_page` (un número USA trae varias y el español puede recoger solo
        alguna); si ninguna lo hace se usan todas y se avisa en `approximate`. Un original que no se pueda leer no
        impide los demás. Cada ficha USA se descarga una vez y queda en la base."""
        names: dict[str, dict[str, None]] = {field: {} for field in USA_CREDITS}
        years: dict[int, None] = {}
        missing, approximate, story_lines, synopses, matched = [], [], [], [], 0
        unique: dict[str, str] = {}
        for page, text in refs:   # cada original una vez, en el orden en que aparece
            unique.setdefault(page, text)
        wanted = list(unique.items())
        for number, (page, text) in enumerate(wanted, 1):
            progress(_("Consultando la ficha USA «{text}» ({number}/{len})…").format(text=text, number=number, len=len(wanted)))
            try:
                ficha = self.ficha(page)
            except UniversoMarvelError:
                missing.append(text)
                continue
            stories = [story for story in ficha.stories if spanish_page in story.spanish]
            if not stories:
                approximate.append(text)
                stories = ficha.stories
            if ficha.year:
                years.setdefault(ficha.year, None)
            matched += len(stories)
            for story in stories:
                if story.synopsis:
                    synopses.append((story.title, story.synopsis))
                shown = " · ".join(f"{role} {', '.join(split_names(story.credits[role]))}" for role in STORY_ROLES
                                   if split_names(story.credits.get(role, "")))
                if shown:   # el desglose que los campos, con una sola lista por rol, no pueden dar
                    story_lines.append(f"- «{story.title}» ({text}): {shown}")
                for field, roles in USA_CREDITS.items():
                    for role in roles:
                        for name in split_names(story.credits.get(role, "")):
                            names[field].setdefault(name, None)
        # una sola historia: su sinopsis tal cual; varias: cada una con su título, en un solo párrafo (el Resumen del
        # diálogo es de una línea)
        summary = synopses[0][1] if matched == 1 and synopses else " ".join(f"«{title}»: {text}" for title, text in synopses)
        return UsaInfo({field: ", ".join(found) for field, found in names.items()}, sorted(years), missing,
                       approximate, story_lines, summary)
