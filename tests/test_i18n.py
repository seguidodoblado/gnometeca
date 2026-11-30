import ast
import gettext
import os
import string
import subprocess
import sys
from pathlib import Path

import pytest

from comic_identify import i18n
from comic_identify.i18n import _, ngettext

ROOT = Path(__file__).resolve().parent.parent
MO = i18n.LOCALE_DIR / "en" / "LC_MESSAGES" / f"{i18n.DOMAIN}.mo"
needs_catalog = pytest.mark.skipif(not MO.exists(), reason="Falta compilar po/en.po (ver po/README.md)")


def english():
    return gettext.translation(i18n.DOMAIN, localedir=str(i18n.LOCALE_DIR), languages=["en"])


def test_spanish_is_the_source_language_and_needs_no_catalog():
    assert _("Sin resultados.") == "Sin resultados."
    assert ngettext("{count} archivo", "{count} archivos", 3) == "{count} archivos"


@needs_catalog
def test_english_catalog_translates():
    translation = english()
    assert translation.gettext("Sin resultados.") == "No results."
    assert translation.gettext("Cancelar") == "Cancel"
    assert translation.gettext("Ajustes") == "Settings"


@needs_catalog
def test_english_plural_forms():
    translation = english()
    assert translation.ngettext("{count} archivo", "{count} archivos", 1) == "{count} file"
    assert translation.ngettext("{count} archivo", "{count} archivos", 2) == "{count} files"


def placeholders(text):
    return {name for _literal, name, _spec, _conv in string.Formatter().parse(text) if name}


@needs_catalog
def test_translations_keep_the_placeholders_of_the_original():
    """Si el inglés perdiera un {nombre}, .format() fallaría en pleno uso."""
    translation = english()
    for message in ("Renombrado: {target_name} → {new_name}", "No se pudo copiar «{name}»: {error}",
                    "{changes_count} archivo(s) se renombran · {sum} ya tienen ese nombre · {sum_2} sin tocar"):
        translated = translation.gettext(message)
        assert translated != message
        assert placeholders(translated) == placeholders(message)


@needs_catalog
def test_cli_help_follows_the_language_of_the_environment():
    env = {**os.environ, "LANGUAGE": "en", "LC_ALL": "C.UTF-8", "PYTHONPATH": str(i18n.LOCALE_DIR.parents[1])}
    done = subprocess.run([sys.executable, "-m", "comic_identify", "--help"], capture_output=True, text=True, env=env, check=False)
    assert done.returncode == 0 and "opens the application" in done.stdout


def test_spanish_help_is_the_default_in_tests():
    env = {**os.environ, "LANGUAGE": "es", "PYTHONPATH": str(i18n.LOCALE_DIR.parents[1])}
    done = subprocess.run([sys.executable, "-m", "comic_identify", "--help"], capture_output=True, text=True, env=env, check=False)
    assert done.returncode == 0 and "abre la aplicación" in done.stdout


def test_el_idioma_elegido_se_guarda_y_uno_desconocido_se_ignora(tmp_path):
    from comic_identify.settings import Settings
    path = tmp_path / "config.json"
    assert Settings.load(path).language is None
    Settings(language="en").save(path)
    assert Settings.load(path).language == "en"
    path.write_text('{"language": "klingon"}', encoding="utf-8")
    assert Settings.load(path).language is None


def test_no_translatable_text_hides_inside_an_f_string():
    """`xgettext` no lee lo que hay dentro de una f-string: ese texto se quedaría sin traducir sin que nada avise."""
    hidden = []
    for path in (ROOT / "src").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.JoinedStr):
                hidden += [f"{path.name}:{call.lineno}" for call in ast.walk(node) if isinstance(call, ast.Call)
                           and isinstance(call.func, ast.Name) and call.func.id in ("_", "ngettext")]
    assert not hidden
