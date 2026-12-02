"""Lo ya leído de las fichas de tus libros, para no repetir el OCR: cada ficha se lee la primera vez que la abres y
queda guardada. Solo se vuelve a leer si cambia el archivo (tamaño o fecha) o si cambia el lector: al mejorar cómo se
interpreta una ficha se sube su `READER`, porque el libro es el mismo pero el resultado no."""
import json
import sqlite3
from collections.abc import Callable, Sequence
from contextlib import closing
from pathlib import Path
from threading import Lock

_SCHEMA = ("CREATE TABLE IF NOT EXISTS records (kind TEXT, path TEXT, pages TEXT, reader INTEGER, size INTEGER, "
           "mtime INTEGER, data TEXT, PRIMARY KEY (kind, path, pages))")
_LOCK = Lock()


def _stamp(path: str) -> tuple[int, int] | None:
    try:
        status = Path(path).stat()
    except OSError:
        return None
    return status.st_size, status.st_mtime_ns


class _Unread(Exception):
    """No está guardada (para `peek`)."""


def peek(store: Path, kind: str, reader: int, path: str, pages: Sequence[int], decode: Callable[[object], object]):
    """La ficha guardada de esas páginas, si la hay y vale; None si habría que leerla."""
    def unread():
        raise _Unread
    try:
        return cached(store, kind, reader, path, pages, unread, lambda _result: None, decode)
    except _Unread:
        return None


def cached(store: Path, kind: str, reader: int, path: str, pages: Sequence[int], read: Callable[[], object],
           encode: Callable[[object], object], decode: Callable[[object], object]):
    """La ficha guardada de esas páginas o, si no vale, lo que devuelva `read()`, que se guarda. No se guarda una
    lectura que falle (su error sale de aquí), que no saque nada (`encode` devuelve vacío) ni la de un archivo que ha
    cambiado mientras se leía. Si la base no se puede usar, se lee como si no existiera."""
    stamp = _stamp(path)
    where = (kind, path, ",".join(map(str, pages)))
    if stamp is not None:
        try:
            with _LOCK, closing(sqlite3.connect(store)) as db:
                db.execute(_SCHEMA)
                row = db.execute("SELECT data FROM records WHERE kind = ? AND path = ? AND pages = ? AND reader = ? "
                                 "AND size = ? AND mtime = ?", (*where, reader, *stamp)).fetchone()
            if row:
                return decode(json.loads(row[0]))
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            pass
    result = read()
    data = encode(result)
    if data and stamp is not None and _stamp(path) == stamp:
        try:
            store.parent.mkdir(parents=True, exist_ok=True)
            with _LOCK, closing(sqlite3.connect(store)) as db, db:
                db.execute(_SCHEMA)
                db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (*where, reader, *stamp, json.dumps(data, ensure_ascii=False)))
        except (sqlite3.Error, OSError):
            pass   # sin guardar, la ficha vale igual: se volverá a leer
    return result


def read_all(store: Path, kind: str, reader: int) -> list[tuple[str, int, str, object]]:
    """Lo ya guardado de ese tipo y de esta versión del lector: (ruta, tamaño del archivo, páginas, datos). Sirve para
    saber cómo se leyó cada ficha sin volver a leerla. Una base que no se puede usar no da nada."""
    try:
        with _LOCK, closing(sqlite3.connect(store)) as db:
            db.execute(_SCHEMA)
            rows = db.execute("SELECT path, size, pages, data FROM records WHERE kind = ? AND reader = ?",
                              (kind, reader)).fetchall()
        return [(path, size, pages, json.loads(data)) for path, size, pages, data in rows]
    except (sqlite3.Error, OSError, ValueError):
        return []
