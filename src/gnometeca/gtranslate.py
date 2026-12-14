"""Traducir con Google sin clave (sin interfaz): la misma petición que hace la web de translate.google.com. No es una API
publicada: Google puede cambiarla o frenar a quien pide mucho. Solo viaja el texto de la ficha, y solo cuando se pide.

La forma de la petición y de la respuesta sigue la del proveedor de Google de Dialect (https://dialectapp.org,
© Mufeed Ali y Rafael Mardojai CM, GPL-3.0 o posterior)."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence

from .glossary import localize, pending
from .handbook import Section
from .i18n import _
from .translate import TranslationError

HOST = "https://translate.google.com"
RPC = "MkEWBc"
LIMIT = 1800        # caracteres por petición: la web no admite mucho más
PAUSE = 0.4         # segundos entre peticiones, para no atosigar
TIMEOUT = 30
_ISSUE = re.compile(r"#\d+")


def parse(body: str) -> str:
    """El texto traducido que hay en la respuesta."""
    try:
        start = body.index('[["wrb.fr"')
        data = json.loads(json.JSONDecoder().raw_decode(body, start)[0][0][2])
        try:
            parts = [part[0] for part in data[1][0][0][5]]
        except TypeError:
            parts = [data[1][0][1][0]]
        found = ""
        for part in parts:
            if found and part and not part.isspace() and not found[-1].isspace():
                found += " "
            found += part
    except (ValueError, TypeError, IndexError, KeyError, AttributeError) as error:
        raise TranslationError(_("Google ha contestado algo que no se entiende: puede que haya cambiado su servicio. "
                                 "Puedes elegir tu asistente en Ajustes → Asistente.")) from error
    return found


def request(text: str, opener: Callable = urllib.request.urlopen) -> str:
    """Un trozo de inglés, en español."""
    inner = json.dumps([[text, "en", "es", True], [None]], separators=(",", ":"))
    form = urllib.parse.urlencode({"f.req": json.dumps([[[RPC, inner, None, "generic"]]], separators=(",", ":"))})
    query = urllib.parse.urlencode({"rpcids": RPC, "rt": "c"})
    asked = urllib.request.Request(
        f"{HOST}/_/TranslateWebserverUi/data/batchexecute?{query}", data=form.encode(),
        headers={"User-Agent": "Mozilla/5.0 (compatible; Gnometeca)", "Referer": HOST,
                 "Content-Type": "application/x-www-form-urlencoded;charset=utf-8"})
    try:
        with opener(asked, timeout=TIMEOUT) as answer:
            body = answer.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise TranslationError(_("Google no admite más peticiones desde tu conexión por ahora: prueba más tarde o "
                                     "elige tu asistente en Ajustes → Asistente.")) from error
        raise TranslationError(_("Google no ha respondido: {error}").format(error=error)) from error
    except (OSError, UnicodeError) as error:
        raise TranslationError(_("Google no ha respondido: {error}").format(error=error)) from error
    return parse(body)


def protect(text: str, names: Sequence[str]) -> tuple[str, list[str]]:
    """Cambia los nombres y los números de ejemplar por marcas que el traductor no toca."""
    kept: list[str] = []
    wanted = [rf"\b{re.escape(name)}\b" for name in sorted(set(names), key=len, reverse=True) if name.strip()]

    def mark(found) -> str:
        kept.append(found[0])
        return f"XQ{len(kept) - 1}X"
    return re.sub("|".join([*wanted, _ISSUE.pattern]), mark, text), kept


def restore(text: str, kept: Sequence[tuple[int, str]]) -> str | None:
    """Cada marca (su número y su original), de vuelta. None si falta alguna."""
    for number, original in kept:
        text, found = re.subn(rf"XQ\s*{number}\s*X", lambda _m, word=original: word, text, flags=re.IGNORECASE)
        if not found:
            return None
    return text


def _mark_numbers(piece: str) -> list[int]:
    """Los números de las marcas «XQnX» que contiene un trozo, en el orden en que aparecen."""
    return [int(number) for number in re.findall(r"XQ(\d+)X", piece)]


def pieces(text: str, limit: int = LIMIT) -> list[str]:
    """Un texto largo, en trozos que se pueden pedir: cortado entre frases y, si no hay, entre palabras."""
    found = []
    while len(text) > limit:
        at = max(text.rfind(mark, 0, limit) for mark in (". ", "! ", "? "))
        at = at + 1 if at > 0 else text.rfind(" ", 0, limit)
        at = at if at > 0 else limit
        found.append(text[:at].strip())
        text = text[at:].strip()
    return [*found, text]


def _batches(texts: Sequence[str]) -> list[list[int]]:
    found: list[list[int]] = []
    length = 0
    for number, text in enumerate(texts):
        if not found or length + len(text) + 1 > LIMIT:
            found.append([])
            length = 0
        found[-1].append(number)
        length += len(text) + 1
    return found


def capitalized(english: str, spanish: str) -> str:
    """Google devuelve a veces la primera palabra en minúscula: si el inglés empieza en mayúscula, el español también."""
    first, mine = (next((at for at, char in enumerate(text) if char.isalpha()), None) for text in (english, spanish))
    if first is None or mine is None or not english[first].isupper() or not spanish[mine].islower():
        return spanish
    return spanish[:mine] + spanish[mine].upper() + spanish[mine + 1:]


def _translate_pieces(short: Sequence[str], ask: Callable[[str], str], pause: float) -> list[str]:
    """Cada trozo (ya partido por `pieces`), tal cual vuelve de pedirlo: sin capitalizar ni reconstruir. Van varios
    por petición; si no vuelven tantas líneas, de uno en uno."""
    asked = [0]

    def once(text: str) -> str:
        if asked[0]:
            time.sleep(pause)
        asked[0] += 1
        return ask(text)
    done: list[str] = [""] * len(short)
    for batch in _batches(short):
        lines = [line.strip() for line in once("\n".join(short[n] for n in batch)).split("\n") if line.strip()]
        if len(lines) != len(batch):
            lines = [once(short[n]).strip() for n in batch]
        for number, line in zip(batch, lines, strict=True):
            done[number] = line
    return done


def translate_texts(texts: Sequence[str], ask: Callable[[str], str] = request, pause: float = PAUSE) -> list[str]:
    """Cada texto (de una línea), traducido. Van varios por petición; si no vuelven tantas líneas, de uno en uno."""
    short = [piece for text in texts for piece in pieces(" ".join(text.split()))]
    done = [capitalized(piece, line) for piece, line in zip(short, _translate_pieces(short, ask, pause), strict=True)]
    found, at = [], 0
    for text in texts:
        count = len(pieces(" ".join(text.split())))
        found.append(" ".join(done[at:at + count]))
        at += count
    return found


def translate(sections: Sequence[Section], names: Sequence[str] = (), ask: Callable[[str], str] | None = None,
              pause: float = PAUSE, failed: set[str] | None = None) -> list[Section]:
    """La ficha en español, como `translate.translate`. `names`: los nombres propios que no se traducen. Si una frase
    vuelve sin su marca, solo ella se queda en inglés (no todo el campo), y el campo entero se apunta en `failed`."""
    wanted = pending(list(sections))
    if not wanted:
        return localize(list(sections))
    names = [form for name in names for form in (name, name.title())]
    marked = [protect(value, names) for _label, value in wanted]
    per_entry = [pieces(" ".join(text.split())) for text, _kept in marked]
    short = [piece for entry_pieces in per_entry for piece in entry_pieces]
    translated = _translate_pieces(short, ask or request, pause)
    values, at = [], 0
    for (_label, value), (_text, kept), entry_pieces in zip(wanted, marked, per_entry, strict=True):
        restored, lost = [], False
        for original, answer in zip(entry_pieces, translated[at:at + len(entry_pieces)], strict=True):
            piece_kept = [(number, kept[number]) for number in _mark_numbers(original)]
            found = restore(answer, piece_kept)
            if found is None:
                lost = True
                restored.append(restore(original, piece_kept))   # su inglés legible, sin marcas
            else:
                restored.append(capitalized(original, found))
        at += len(entry_pieces)
        values.append(" ".join(restored))
        if lost and failed is not None:
            failed.add(value)
    return localize(list(sections), values)
