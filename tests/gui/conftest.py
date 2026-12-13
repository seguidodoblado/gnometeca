"""Andamiaje de las pruebas de interfaz. La primera parte vale para cualquier proyecto GTK 4; la segunda sustituye
los accesos de Gnometeca al exterior (red, programas, navegador, Google) y prepara su ventana."""
import logging
import os
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
import pytest
from covers import jpeg, make_cover
from fakes import GCS
from gi.repository import GLib, Gtk

from gnometeca import gcstar, gtranslate, settings
from gnometeca.ui import confirm
from gnometeca.ui import window as window_module

# --- Genérico ----------------------------------------------------------------


def pump(condition=lambda: False, timeout: float = 15, what: str = ""):
    """Hace girar el bucle de GTK hasta que se cumpla `condition`."""
    context = GLib.MainContext.default()
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            pytest.fail(f"Se agotó el tiempo esperando: {what}")
        if not context.iteration(False):
            time.sleep(0.01)


def settle():
    """Espera a los hilos de trabajo y despacha lo que hayan dejado para la interfaz."""
    pump(lambda: threading.active_count() == 1, what="que terminen los hilos")
    context = GLib.MainContext.default()
    for _ in range(200):
        if not context.iteration(False):
            break


def open_folds(view):
    """Los apartados de una ficha vienen plegados de serie, salvo Características (issue #45): para que una prueba
    pueda leer su contenido sin tener que desplegarlo uno a uno."""
    for fold in view.section_folds:
        fold.set_expanded(True)


def all_of(widget, kind, found=None) -> list:
    found = [] if found is None else found
    if isinstance(widget, kind):
        found.append(widget)
    child = widget.get_first_child()
    while child is not None:
        all_of(child, kind, found)
        child = child.get_next_sibling()
    return found


def chat_texts(widget, found=None) -> list[str]:
    found = [] if found is None else found
    if isinstance(widget, window_module.Gtk.Label):
        found.append(widget.get_text())
    child = widget.get_first_child()
    while child is not None:
        chat_texts(child, found)
        child = child.get_next_sibling()
    return found


def labels(widget) -> list:
    found = [widget] if isinstance(widget, window_module.Gtk.Label) else []
    child = widget.get_first_child()
    while child is not None:
        found += labels(child)
        child = child.get_next_sibling()
    return found


def images(widget) -> list:
    found = [widget] if isinstance(widget, window_module.Gtk.Image) else []
    child = widget.get_first_child()
    while child is not None:
        found += images(child)
        child = child.get_next_sibling()
    return found


def pictures(widget) -> list:
    found = [widget] if isinstance(widget, window_module.Gtk.Picture) else []
    child = widget.get_first_child()
    while child is not None:
        found += pictures(child)
        child = child.get_next_sibling()
    return found


def menu_buttons(widget) -> list:
    found = [widget] if isinstance(widget, window_module.Gtk.MenuButton) else []
    child = widget.get_first_child()
    while child is not None:
        found += menu_buttons(child)
        child = child.get_next_sibling()
    return found


def icon_buttons(widget, tooltip: str) -> list:
    """Los botones de solo icono, que se buscan por la explicación que dan al pasar el ratón."""
    found = [widget] if isinstance(widget, window_module.Gtk.Button) and (
        widget.get_tooltip_text() or "").startswith(tooltip) else []
    child = widget.get_first_child()
    while child is not None:
        found += icon_buttons(child, tooltip)
        child = child.get_next_sibling()
    return found


def buttons(widget, label: str) -> list:
    found = []
    inner = getattr(widget, "label_widget", None)   # los de icono y texto
    if isinstance(widget, window_module.Gtk.Button) and (
            label in (widget.get_label(), inner and inner.get_text())
            or widget.get_label() is None and inner is None
            and (widget.get_tooltip_text() or "").startswith(label + ":")):   # y los redondos, solo con icono
        found.append(widget)
    child = widget.get_first_child()
    while child is not None:
        found += buttons(child, label)
        child = child.get_next_sibling()
    return found


@pytest.fixture(autouse=True)
def no_silent_errors(monkeypatch, caplog):
    """Una excepción en un callback o un hilo hace fallar la prueba (GTK solo la imprime). También lo que la
    aplicación atrapa y registra: la prueba que provoque un error a propósito debe vaciarlo con `expected_log`."""
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda _type, error, _trace: errors.append(repr(error)))
    monkeypatch.setattr(threading, "excepthook", lambda args: errors.append(repr(args.exc_value)))
    monkeypatch.setattr(sys, "unraisablehook", lambda args: errors.append(repr(args.exc_value)))
    yield
    assert not errors
    logged = [r.getMessage() for r in caplog.get_records("call") if r.levelno >= logging.ERROR]
    assert not logged


@pytest.fixture
def expected_log(caplog):
    def check(*messages: str):
        assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == list(messages)
        caplog.get_records("call").clear()

    return check


# --- Gnometeca ----------------------------------------------------------------


# Programas locales que la aplicación usa para leer archivos: no salen del equipo (y el proceso no tiene red)
LOCAL_TOOLS = {"7z", "unrar", "rar", "zbarimg", "tesseract", "pdftoppm", "pdfinfo"}


@pytest.fixture(autouse=True)
def isolation(monkeypatch):
    """Comprueba el aislamiento que prepara test_gui.py y corta también los accesos desde Python."""
    assert os.environ.get("GNOMETECA_GUI") == "1"
    for path, variable in ((settings.CONFIG_FILE, "XDG_CONFIG_HOME"), (settings.LIBRARY_DB, "XDG_DATA_HOME"),
                           (settings.RPG_THUMBS, "XDG_CACHE_HOME")):
        assert path.is_relative_to(os.environ[variable]), path
    assert [name for _, name in socket.if_nameindex()] == ["lo"], "el proceso tiene red"

    def refuse(*args, **_kwargs):
        raise AssertionError(f"las pruebas de interfaz no salen al exterior: {args}")

    class GuardedPopen(subprocess.Popen):
        """Solo los programas de mentira de las pruebas (en la carpeta temporal) y las herramientas locales."""

        def __init__(self, command, *args, **kwargs):
            program = Path(command[0])
            if list(command[:2]) == ["/bin/bash", "-ic"]:   # el asistente se lanza desde el shell: «exec programa …»
                program = Path(shlex.split(command[2])[1])
            if not (program.is_relative_to(os.environ["TMPDIR"]) or program.name in LOCAL_TOOLS
                    or shutil.which(program) is None):   # lo que no existe no ejecuta nada (se prueba el aviso)
                refuse(command)
            super().__init__(command, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(subprocess, "Popen", GuardedPopen)
    monkeypatch.setattr(Gtk.UriLauncher, "launch", refuse)
    monkeypatch.setattr(window_module, "ensure_icons", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(gcstar, "is_running", lambda *_args, **_kwargs: False)


@pytest.fixture(autouse=True)
def accept_resets(monkeypatch):
    asked = []
    monkeypatch.setattr(confirm, "ask", lambda _widget, detail, action, *_more: (asked.append(detail), action()))
    return asked


@pytest.fixture(autouse=True)
def no_google(monkeypatch):
    def refuse(*_args, **_more):
        raise AssertionError("una prueba ha intentado llamar a Google")
    monkeypatch.setattr(gtranslate, "request", refuse)


@pytest.fixture(scope="session")
def app():
    application = window_module.App()
    assert application.register(None)
    return application


@pytest.fixture
def open_window(app, isolation):
    for path in (settings.CONFIG_FILE, settings.LIBRARY_DB, settings.METADATA_LOG, settings.GCSTAR_LOG, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    opened = []

    def build(**values):
        settings.Settings(**values).save()
        window = window_module.Window(app)
        window.settings.translator = "assistant"   # el de las pruebas, de pega; Google nunca se llama de verdad
        window.present()
        opened.append(window)
        settle()
        return window

    yield build
    settle()
    for window in opened:
        window.destroy()
    settle()


@pytest.fixture
def comic(tmp_path) -> Path:
    path = tmp_path / "comics" / "USA" / "Serie" / "Serie 001.cbz"
    path.parent.mkdir(parents=True)
    with zipfile.ZipFile(path, "w") as archive:
        for number in (1, 2):
            archive.writestr(f"{number:02d}.jpg", jpeg(make_cover(number)))
    return path


@pytest.fixture
def collection(tmp_path) -> Path:
    path = tmp_path / "gcstar" / "comics.gcs"
    path.parent.mkdir()
    path.write_text(GCS, encoding="utf-8")
    return path


def load(window, comic: Path):
    window._load(comic)
    pump(lambda: len(window.pages) == 2 and window.meta_box.get_visible() and not window.busy,
         what="que se abra el cómic")


def reset_record(widget):
    """Pulsa «Restablecer» (la confirmación se da por aceptada: ver `accept_resets`)."""
    found = all_of(widget, window_module.Gtk.Button)
    next(b for b in found if b.get_tooltip_text() == "Restablecer").emit("clicked")


def sheets(widget) -> list:
    """Las páginas del Handbook que se ven."""
    from gnometeca.ui.handbook import Sheet
    found = [widget] if isinstance(widget, Sheet) else []
    child = widget.get_first_child()
    while child is not None:
        found += sheets(child)
        child = child.get_next_sibling()
    return found
