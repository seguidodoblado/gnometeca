"""Traducciones con gettext: el idioma fuente es el español; el resto, en po/*.po.

El dominio se liga a esta carpeta al importar el módulo, de modo que `_()` ya funciona en las
constantes de módulo; `install()` solo ajusta el locale del proceso (para los textos propios de
GTK) y se llama una vez al arrancar. El idioma sale del sistema o de `$LANGUAGE`.
"""
from __future__ import annotations

import gettext
import locale
import threading
from contextlib import contextmanager
from pathlib import Path

DOMAIN = "gnometeca"
LOCALE_DIR = Path(__file__).parent

gettext.bindtextdomain(DOMAIN, str(LOCALE_DIR))


def install() -> None:
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass  # locale del sistema no instalado: seguimos con el idioma por defecto (es)
    gettext.bindtextdomain(DOMAIN, str(LOCALE_DIR))
    gettext.textdomain(DOMAIN)


_reading = threading.local()   # por hilo: lo que traduzca otro mientras tanto no cambia


@contextmanager
def reading_in_english(active: bool = True):
    """Mientras dura, `_()` responde en inglés sea cual sea el idioma de la aplicación: para una ficha vista en su
    original. Con `active` en falso, vuelve al de la aplicación (lo que se edita)."""
    before = getattr(_reading, "english", None)
    _reading.english = gettext.translation(DOMAIN, str(LOCALE_DIR), languages=["en"], fallback=True) if active else None
    try:
        yield
    finally:
        _reading.english = before


def _(message: str) -> str:
    if english := getattr(_reading, "english", None):
        return english.gettext(message)
    return gettext.dgettext(DOMAIN, message)


def ngettext(singular: str, plural: str, count: int) -> str:
    if english := getattr(_reading, "english", None):
        return english.ngettext(singular, plural, count)
    return gettext.dngettext(DOMAIN, singular, plural, count)


def spanish_interface() -> bool:
    """Si la aplicación se ve en español, el idioma fuente: es lo que pasa cuando no hay traducción que aplicar."""
    return gettext.find(DOMAIN, str(LOCALE_DIR)) is None
