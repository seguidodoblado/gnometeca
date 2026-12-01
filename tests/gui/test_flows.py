"""Flujos principales sobre la ventana real. No se ejecutan sueltos: los lanza tests/test_gui.py, que les da un
servidor X, un bus D-Bus y un HOME temporales (así `pytest` nunca abre ventanas en el escritorio del usuario)."""
import io
import os
import socket
import sqlite3
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
from conftest import jpeg, make_cover

from comic_identify import (
    assistant,
    chatapps,
    gcstar,
    handbook,
    rpg,
    rpgrecord,
    settings,
    translate,
)
from comic_identify.catalogview import marvel_view
from comic_identify.comicinfo import read_info
from comic_identify.identify import Candidate
from comic_identify.library import Library
from comic_identify.personajes import Character
from comic_identify.ui import settings as settings_ui
from comic_identify.ui import window as window_module
from comic_identify.ui.constants import ASSISTANT_WIDTH, INITIAL_STATUS
from comic_identify.umficha import Ficha, Story, UsaRef
from comic_identify.wikiarticle import WikiPage
from comic_identify.wikipedia import Article

GCS = """<?xml version="1.0" encoding="UTF-8"?>
<collection type="GCcomics" items="0" version="1.8.0">
 <information>
  <maxId>0</maxId>
  <name>Comics</name>
 </information>

</collection>
"""


def pump(condition=lambda: False, timeout: float = 15, what: str = ""):
    """Hace girar el bucle de GTK hasta que se cumpla `condition`."""
    context = window_module.GLib.MainContext.default()
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            pytest.fail(f"Se agotó el tiempo esperando: {what}")
        if not context.iteration(False):
            time.sleep(0.01)


def settle():
    """Espera a los hilos de trabajo y despacha lo que hayan dejado para la interfaz."""
    pump(lambda: threading.active_count() == 1, what="que terminen los hilos")
    context = window_module.GLib.MainContext.default()
    for _ in range(200):
        if not context.iteration(False):
            break


@pytest.fixture(scope="session")
def app():
    # Salvaguarda: sin el entorno aislado se escribiría sobre los ajustes reales
    assert os.environ.get("COMIC_IDENTIFY_GUI") == "1"
    assert settings.CONFIG_FILE.is_relative_to(os.environ["XDG_CONFIG_HOME"])
    application = window_module.App()
    assert application.register(None)
    return application


@pytest.fixture(autouse=True)
def isolation(monkeypatch):
    """Sin red, sin mirar los procesos de la máquina, y cualquier excepción en un callback o un hilo hace fallar la
    prueba (GTK solo las imprime: la ventana se queda a medias sin avisar)."""
    def refuse(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise OSError(f"las pruebas de interfaz no usan la red: {address}")
        return real_connect(sock, address)

    real_connect = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(window_module, "ensure_icons", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(gcstar, "is_running", lambda *_args, **_kwargs: False)
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda _type, error, _trace: errors.append(repr(error)))
    monkeypatch.setattr(threading, "excepthook", lambda args: errors.append(repr(args.exc_value)))
    yield
    assert not errors


@pytest.fixture
def open_window(app, isolation):
    for path in (settings.CONFIG_FILE, settings.LIBRARY_DB, settings.METADATA_LOG, settings.GCSTAR_LOG, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    opened = []

    def build(**values):
        if values:
            settings.Settings(**values).save()
        window = window_module.Window(app)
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


def test_window_starts_empty(open_window):
    window = open_window()
    assert window.notebook.get_n_pages() == 3
    assert window.status.get_text() == INITIAL_STATUS
    assert not window.metadata_button.get_sensitive() and not window.gcstar_button.get_sensitive()


def test_open_cbz_and_reset(open_window, comic):
    window = open_window()
    load(window, comic)
    assert window.source_file == comic
    assert not window.cover_placeholder.get_visible()
    assert window.page_nav.get_visible()
    assert window.metadata_button.get_sensitive() and window.export_cover_button.get_sensitive()
    assert not window.gcstar_button.get_sensitive()   # sin archivo .gcs configurado

    window._reset()
    settle()
    assert window.source_file is None and window.cover_placeholder.get_visible()
    assert window.status.get_text() == INITIAL_STATUS
    assert not window.metadata_button.get_sensitive()


def test_open_broken_cbz_reports_the_error(open_window, tmp_path):
    window = open_window()
    broken = tmp_path / "roto.cbz"
    broken.write_bytes(b"esto no es un zip")
    window._load(broken)
    pump(lambda: window.status.get_text().startswith("No se pudo leer la portada"), what="el aviso de error")
    assert window.source_file is None


def test_write_and_undo_metadata(open_window, comic):
    window = open_window()
    load(window, comic)
    window.metadata_button.emit("clicked")
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de metadatos")
    dialog = window.metadata_dialog
    dialog["entries"]["Series"].set_text("Serie de prueba")
    assert dialog["apply"].get_sensitive()
    dialog["apply"].emit("clicked")
    pump(lambda: not dialog["window"].get_visible(), what="que se escriban los metadatos")
    settle()
    assert read_info(comic)["Series"] == "Serie de prueba"

    window.metadata_undo_button.emit("clicked")
    pump(window.metadata_undo_button.get_sensitive, what="que se deshagan los metadatos")
    settle()
    assert not read_info(comic).get("Series")


def test_invalid_metadata_cannot_be_applied(open_window, comic):
    window = open_window()
    load(window, comic)
    window.metadata_button.emit("clicked")
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de metadatos")
    dialog = window.metadata_dialog
    dialog["entries"]["Year"].set_text("no es un año")
    assert dialog["problem"].get_text() and not dialog["apply"].get_sensitive()
    dialog["window"].close()


def open_gcstar_dialog(window, comic: Path):
    load(window, comic)
    assert window.gcstar_button.get_sensitive()
    window.gcstar_button.emit("clicked")
    pump(lambda: hasattr(window, "gcstar_dialog"), what="el diálogo de GCstar")
    return window.gcstar_dialog


def test_transfer_to_gcstar_and_undo(open_window, comic, collection, tmp_path):
    window = open_window(gcstar_path=str(collection), folders=[str(tmp_path / "comics")])
    dialog = open_gcstar_dialog(window, comic)
    assert dialog["entries"]["type"].get_text() == "Americano"
    dialog["apply"].emit("clicked")
    pump(lambda: not dialog["window"].get_visible(), what="que termine la transferencia")
    assert "<item " in collection.read_text(encoding="utf-8")
    assert len(list((collection.parent / "comics").rglob("*.jpg"))) == 2
    assert window.status.get_text().startswith("Transferido a GCstar")

    window.gcstar_undo_button.emit("clicked")
    pump(window.gcstar_undo_button.get_sensitive, what="que se deshaga la transferencia")
    assert "<item " not in collection.read_text(encoding="utf-8")
    assert not list((collection.parent / "comics").rglob("*.jpg"))


def test_gcstar_file_error_is_shown_in_the_dialog(open_window, comic, collection, tmp_path):
    """Regresión de la 0.45.0: si la portada ya existía, el diálogo se quedaba bloqueado sin mensaje."""
    window = open_window(gcstar_path=str(collection), folders=[str(tmp_path / "comics")])
    existing = collection.parent / "comics" / "USA" / "Serie" / "Serie 001 - Portada.jpg"
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"ya estaba")
    dialog = open_gcstar_dialog(window, comic)
    dialog["apply"].emit("clicked")
    pump(lambda: bool(dialog["problem"].get_text()), what="el error en el diálogo")
    assert dialog["window"].get_visible() and dialog["apply"].get_sensitive()
    assert existing.read_bytes() == b"ya estaba"
    assert collection.read_text(encoding="utf-8") == GCS
    dialog["window"].close()


def test_settings_are_saved(open_window, comic, collection):
    window = open_window()
    load(window, comic)
    window.key.set_text("  clave  ")
    window._save_key(None)
    window.gcstar_entry.set_text(str(collection))
    window._save_gcstar_path(None)
    saved = settings.Settings.load()
    assert saved.api_key == "clave" and saved.gcstar_path == str(collection)
    assert window.gcstar_button.get_sensitive()


def test_backup_now(open_window, tmp_path):
    window = open_window()
    assert not window.backup_now_button.get_sensitive()
    folder = tmp_path / "copias"
    folder.mkdir()
    window.key.set_text("clave")
    window._save_key(None)
    window.backup_entry.set_text(str(folder))
    window._save_backup_settings(None)
    window.backup_now_button.emit("clicked")
    pump(lambda: window.backup_info.get_text().startswith("Copia guardada"), what="la copia de seguridad")
    assert len(list(folder.glob("*.zip"))) == 1


def test_index_the_collection(open_window, comic, tmp_path):
    window = open_window(folders=[str(tmp_path / "comics")])
    window.notebook.set_current_page(1)
    window.index_button.emit("clicked")
    pump(lambda: not window.indexing, what="que termine la indexación")
    assert "Nuevas: 1" in window.index_info.get_text()


def test_about_dialog(open_window, app):
    window = open_window()
    before = set(window_module.Gtk.Window.list_toplevels())
    window._about(None)
    settle()
    about = [w for w in set(window_module.Gtk.Window.list_toplevels()) - before
             if isinstance(w, window_module.Gtk.AboutDialog)]
    assert len(about) == 1
    about[0].destroy()


def tag(comic: Path, **fields):
    xml = "".join(f"<{key}>{value}</{key}>" for key, value in fields.items())
    with zipfile.ZipFile(comic, "a") as archive:
        archive.writestr("ComicInfo.xml", f"<ComicInfo>{xml}</ComicInfo>")


def open_metadata_dialog(window, comic: Path):
    load(window, comic)
    window.metadata_button.emit("clicked")
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de metadatos")
    return window.metadata_dialog


def test_the_dialog_sends_exactly_the_edited_fields_and_keeps_the_rest(open_window, comic):
    """Fija lo que se escribe: reorganizar la ventana no puede cambiarlo."""
    tag(comic, Title="Viejo", Series="Serie", Number="1", Summary="Uno.\nDos.", Year="1990", Writer="Ana",
        Tags="Favorito")
    window = open_window()
    dialog = open_metadata_dialog(window, comic)
    row = dialog["rows"][0]
    assert row["changes"] is None or set(row["changes"]) == {
        "Title", "Series", "Number", "Summary", "Year", "Writer", "PageCount"}
    dialog["entries"]["Year"].set_text("1991")
    dialog["entries"]["Writer"].set_text("")
    dialog["entries"]["Publisher"].set_text("Forum")
    row["title"].set_text("Nuevo")
    assert row["changes"] == {"Title": "Nuevo", "Series": "Serie", "Number": "1", "Summary": "Uno.\nDos.",
                              "Year": "1991", "Writer": "", "Publisher": "Forum", "PageCount": "2"}
    dialog["apply"].emit("clicked")
    pump(lambda: not dialog["window"].get_visible(), what="que se escriban los metadatos")
    settle()
    written = read_info(comic)
    assert (written["Title"], written["Year"], written["Publisher"], written["Tags"]) == (
        "Nuevo", "1991", "Forum", "Favorito")
    assert written["Summary"] == "Uno.\nDos." and "Writer" not in written


def test_the_dialog_marks_new_and_replaced_values(open_window, comic):
    tag(comic, Series="Serie", Year="1990")
    window = open_window()
    dialog = open_metadata_dialog(window, comic)
    year, publisher = dialog["entries"]["Year"], dialog["entries"]["Publisher"]
    assert not year.has_css_class("field-changed") and not publisher.has_css_class("field-new")
    year.set_text("1991")
    publisher.set_text("Forum")
    assert year.has_css_class("field-changed") and year.get_tooltip_text() == "Ahora en el archivo: 1990"
    assert publisher.has_css_class("field-new") and publisher.get_tooltip_text() == "El archivo no lo tenía."
    year.set_text("1990")   # vuelve a lo que había: deja de estar marcado
    assert not year.has_css_class("field-changed") and year.get_tooltip_text() is None
    dialog["window"].close()


def test_the_folder_dialog_writes_each_file_with_its_own_number(open_window, comic):
    second = comic.with_name("Serie 002.cbz")
    second.write_bytes(comic.read_bytes())
    window = open_window()
    window._start_metadata(comic.parent, [comic, second])
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de la carpeta")
    dialog = window.metadata_dialog
    dialog["entries"]["Publisher"].set_text("Forum")
    dialog["rows"][1]["summary"].set_text("Del segundo")
    assert [row["changes"]["Number"] for row in dialog["rows"]] == ["1", "2"]
    assert dialog["entries"]["Publisher"].get_tooltip_text() == "Nuevo en 2 archivo(s)."
    dialog["apply"].emit("clicked")
    pump(lambda: not dialog["window"].get_visible(), what="que se escriba la carpeta")
    settle()
    assert [(read_info(path)["Publisher"], read_info(path)["Number"]) for path in (comic, second)] == [
        ("Forum", "1"), ("Forum", "2")]
    assert read_info(second)["Summary"] == "Del segundo" and "Summary" not in read_info(comic)


def fake_opencode(tmp_path, monkeypatch) -> None:
    """Un «opencode» de mentira: el agente de las pruebas, en lugar del de la aplicación."""
    fake = Path(__file__).resolve().parent.parent / "fake_acp.py"
    script = tmp_path / "bin" / "opencode"
    script.parent.mkdir(exist_ok=True)
    script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" --log "{tmp_path / "acp.log"}"\n')
    script.chmod(0o755)
    monkeypatch.setattr(assistant, "AGENT_COMMAND", (str(script), "acp"))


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


def buttons(widget, label: str) -> list:
    found = []
    inner = getattr(widget, "label_widget", None)   # los de icono y texto
    if isinstance(widget, window_module.Gtk.Button) and label in (widget.get_label(), inner and inner.get_text()):
        found.append(widget)
    child = widget.get_first_child()
    while child is not None:
        found += buttons(child, label)
        child = child.get_next_sibling()
    return found


def test_the_uatu_panel_sends_the_cover_with_the_chosen_model_and_asks_every_permission(open_window, comic, tmp_path, monkeypatch):
    fake_opencode(tmp_path, monkeypatch)
    art = tmp_path / "fondo.txt"
    art.write_text("  :ox:\n :MWWM:\n  :ox:\n", encoding="utf-8")
    window = open_window(prompt="identifica {image}",
                         assistant_background=str(art), assistant_opacity=12)
    load(window, comic)
    window.ask_button.emit("clicked")
    chat = window.assistant_box
    pump(lambda: chat.entry.get_sensitive(), what="la primera respuesta")
    assert chat.backdrop.layout is not None and not chat.backdrop.problem
    viewport = chat.transcript.get_parent()   # se comprueba el ajuste: esta pantalla no reproduce el recorte
    assert viewport.get_vscroll_policy() == window_module.Gtk.ScrollablePolicy.NATURAL
    if hasattr(chat.model_list, "get_search_match_mode"):   # «free» encuentra aunque vaya al final
        assert chat.model_list.get_search_match_mode() == window_module.Gtk.StringFilterMatchMode.SUBSTRING
    assert "Alf nº 1 <de> Forum" in chat_texts(chat)          # el formato, aplicado y escapado
    shown = chat_texts(chat)   # la tabla, en celdas con su formato y sin barras ni asteriscos
    assert {"Dato", "Valor", "Editorial", "Forum / Planeta DeAgostini, edición en español de 1997"} <= set(shown)
    assert not any("|---" in text or "**" in text for text in shown)
    log = (tmp_path / "acp.log").read_text()
    assert log.index("session/set_config_option") < log.index("session/prompt")   # el modelo, antes que la portada
    assert "deepseek-v4.1-flash-free" in log and '"type": "image"' in log

    chat.entry.set_text("pide permiso")
    chat.send_button.emit("clicked")
    pump(lambda: bool(chat.permissions), what="la petición de permiso")
    assert "touch x" in chat_texts(chat) and chat.stop_button.get_visible()
    assert '"outcome"' not in (tmp_path / "acp.log").read_text()   # nada se contesta solo
    buttons(chat, "Rechazar")[0].emit("clicked")
    pump(lambda: chat.entry.get_sensitive(), what="que acabe el turno")
    assert "La respuesta se ha detenido. Escribe para continuar." in chat_texts(chat)

    process = chat.client.process
    window._close_preview(None)
    pump(lambda: process.poll() is not None, what="que se cierre el agente")
    assert window.assistant_box is None


def test_the_assistant_takes_the_chosen_name_and_personality(open_window, comic, tmp_path, monkeypatch):
    fake_opencode(tmp_path, monkeypatch)
    window = open_window(prompt="identifica {image}")
    window.persona_name.set_text("Punisher")
    window.persona_view.get_buffer().set_text("antiheroe atormentado")
    window.persona_save.emit("clicked")
    assert window.ask_button.label_widget.get_text() == "Preguntar a Punisher"
    load(window, comic)
    window.ask_button.emit("clicked")
    pump(lambda: window.assistant_box.entry.get_sensitive(), what="la respuesta")
    assert window.preview_title.get_text() == "Punisher"
    drawing = tmp_path / "calavera.png"
    make_cover(1, (64, 64)).save(drawing)
    window._set_assistant_icon(str(drawing))
    assert window.ask_button.icon_widget.get_gicon().get_file().get_path() == str(drawing)
    drawing.unlink()   # si el archivo desaparece, vuelve el icono de Uatu
    window._show_assistant_name()
    assert window.ask_button.icon_widget.get_icon_name()
    assert "antiheroe atormentado" in (tmp_path / "acp.log").read_text()
    chat = window.assistant_box
    assert not window.ficha_back.get_visible()   # no había ninguna ficha antes
    window._open_preview("Una ficha", "https://example.org/", "native")
    window.assistant_back.emit("clicked")
    assert window.ficha_back.get_visible()
    window.ficha_back.emit("clicked")
    assert window.preview_title.get_text() == "Una ficha" and window.assistant_box is chat
    assert window.preview_stack.get_visible_child_name() == "native" and window.assistant_back.get_visible()
    window.assistant_back.emit("clicked")
    window._close_preview(None)


def test_the_uatu_panel_waits_if_the_chosen_model_is_gone(open_window, comic, tmp_path, monkeypatch):
    fake_opencode(tmp_path, monkeypatch)
    window = open_window(assistant_model="ya/no-existe")
    load(window, comic)
    window.ask_button.emit("clicked")
    chat = window.assistant_box
    pump(lambda: bool(buttons(chat, "Identificar con este modelo")), what="que pida elegir modelo")
    assert "session/prompt" not in (tmp_path / "acp.log").read_text()   # la portada no sale sin tu visto bueno
    buttons(chat, "Identificar con este modelo")[0].emit("clicked")
    pump(lambda: chat.entry.get_sensitive(), what="la respuesta")
    assert window.settings.assistant_model == "fake/default"
    window._close_preview(None)


def test_asking_in_a_chat_app_prepares_message_and_cover_without_sending(open_window, comic, monkeypatch):
    launched = []
    monkeypatch.setattr(window_module.Window, "_installed_chats", lambda _self: list(chatapps.APPS))
    monkeypatch.setattr(window_module.Window, "_launch_chat",
                        lambda _self, app, url: launched.append((app.name, url)))
    window = open_window()
    load(window, comic)
    window.chat_buttons["Claude"].emit("clicked")
    assert launched[-1][1].startswith("claude://claude.ai/new?q=")
    assert window.chat_bar.get_visible()
    assert window.get_clipboard().get_formats().contain_mime_type("image/png")   # pegable en otra aplicación

    window.chat_buttons["ChatGPT"].emit("clicked")
    assert launched[-1][0] == "ChatGPT" and launched[-1][1].startswith("codex://new?prompt=")
    assert window.get_clipboard().get_formats().contain_mime_type("image/png")
    window.copy_message_button.emit("clicked")   # por si el enlace no escribiera el mensaje
    assert window.get_clipboard().get_formats().contain_mime_type("text/plain;charset=utf-8")
    window.copy_cover_button.emit("clicked")
    assert window.get_clipboard().get_formats().contain_mime_type("image/png")
    window._reset(None)
    assert not window.chat_bar.get_visible()


def test_summary_and_notes_have_their_own_tab(open_window, comic):
    window = open_window()
    load(window, comic)
    window._show_meta(comic, {"Series": "Alf", "Writer": "A", "Summary": "Un resumen", "Notes": "Una nota"}, "",
                      window._generation)
    settle()
    data, texts = chat_texts(window.meta_grid), chat_texts(window.meta_texts)
    assert "A" in data and "Un resumen" not in data and {"Un resumen", "Una nota"} <= set(texts)
    assert window.meta_tabs.get_visible() and window.meta_stack.get_visible_child_name() == "data"
    # como un ComicInfo real: dos textos largos, con párrafos que se parten y líneas sueltas
    paragraph = "«Sinners All!»: Tras desmantelar un local, Capa y Puñal vuelven a la iglesia donde les esperan. " * 12
    long = f"{paragraph}\n{paragraph}\nContenido USA:\n- Cloak and Dagger: https://example.org/una/ficha"
    window._show_meta(comic, {"Series": "Alf", "Writer": "A", "Summary": long, "Notes": long}, "", window._generation)
    window.meta_stack.set_visible_child_name("texts")
    scroll = window.meta_texts.get_ancestor(window_module.Gtk.ScrolledWindow)
    bar = scroll.get_vadjustment()
    pump(lambda: scroll.get_height() > 0 and bar.get_page_size() > 0, what="que se dibuje la pestaña")
    settle()
    assert bar.get_upper() >= window.meta_texts.get_height() > bar.get_page_size() + 100   # hay a dónde desplazarse
    # con el alto mínimo (lo de serie), con un ComicInfo real creía que cabía y no dejaba desplazarse: en esta pantalla
    # de pruebas no se reproduce, así que se comprueba el ajuste
    assert scroll.get_child().get_vscroll_policy() == window_module.Gtk.ScrollablePolicy.NATURAL
    last = labels(window.meta_texts)[-1]
    bar.set_value(bar.get_upper())   # hasta abajo del todo

    def bottom() -> float:
        bounds = last.compute_bounds(scroll)[1]
        return bounds.get_y() + bounds.get_height()
    pump(lambda: bottom() <= scroll.get_height() + 2, what="que el final de las notas quede a la vista")
    shown = scroll.compute_bounds(window)[1]
    assert shown.get_y() + shown.get_height() <= window.get_height()   # y la zona no se sale de la ventana
    window._show_meta(comic, {"Series": "Alf"}, "", window._generation)   # otro, sin textos
    settle()
    assert not window.meta_tabs.get_visible() and window.meta_stack.get_visible_child_name() == "data"


def test_a_comic_ficha_is_drawn_as_tables(open_window):
    story = Story("Uno", "22 págs.", {"Guión": "A"}, [UsaRef("Alf #1", "usa/a.html")],
                  characters={"Protagonistas": ["Alf"]}, synopsis="Una sinopsis")
    view = marvel_view(Ficha(title="Alf vol.1 nº 1", publisher="Forum", date_text="1988", cover_credits="B",
                             stories=[story, Story("")], comments=["Un comentario"]))
    window = open_window()
    window._cat_site, window._cat_page, window._cat_tab_buttons = "Universo Marvel", "esp/a.html", {}
    window._cat_draw_ficha("esp/a.html", view, None)
    settle()
    shown = chat_texts(window.cat_scroll)   # todas las etiquetas dibujadas, en orden
    assert shown.index("Editorial") < shown.index("Fecha") < shown.index("Portada") < shown.index("Uno (22 págs.)")
    assert {"Forum", "1988", "B", "Guión", "A", "Original", "Alf #1", "Protagonistas", "Una sinopsis",
            "Historia 2", "Un comentario"} <= set(shown)


def test_the_chosen_ficha_is_marked_and_can_be_used_again(open_window, comic, monkeypatch):
    view = marvel_view(Ficha(title="Alf vol.1 nº 1", publisher="Forum"))
    marvel = Candidate("Alf #1", "Universo Marvel", extra={"level": "issue", "SpanishPage": "esp/a.html",
                                                          "page": "esp/a.html"})
    other = Candidate("Alf #1", "Tebeosfera", extra={"level": "issue", "SpanishPage": "numeros/a",
                                                     "page": "numeros/a"})
    window = open_window()
    shown = []

    def draw(candidate):   # el panel de ese resultado, sin consultar la web
        shown.append(candidate.source)
        window._open_preview("Ficha", "", "catalog")
        window._cat_site = candidate.source
        window._cat_page, window._cat_tab_buttons = candidate.extra["page"], {}
        window._cat_draw_ficha(candidate.extra["page"], view, None)
    monkeypatch.setattr(window, "_show_catalog_ficha", draw)
    window._show_candidates([marvel, other])
    window.results.select_row(window.results.get_row_at_index(0))
    settle()
    assert window.ficha_used.get_visible() and not window.use_ficha.get_visible()
    assert not window.ficha_metadata.get_sensitive()   # sin cómic abierto no hay dónde escribirlos

    load(window, comic)
    window._show_candidates([marvel, other])   # al abrir el cómic la lista se vacía
    window.results.select_row(window.results.get_row_at_index(1))
    window.results.select_row(window.results.get_row_at_index(0))
    settle()
    assert window.ficha_used.get_visible() and window.ficha_metadata.get_sensitive()
    # se ve la de la otra fuente sin haberla elegido: se ofrece usarla
    window._cat_page = "esp/b.html"
    window._cat_draw_ficha("esp/b.html", view, None)
    assert window.use_ficha.get_visible() and not window.ficha_used.get_visible()
    # volver a pulsar la fila marcada recupera su ficha; el aviso de activación del primer clic no la carga dos veces
    shown.clear()
    window.results.emit("row-activated", window.results.get_row_at_index(0))
    settle()
    assert shown == ["Universo Marvel"] and window.ficha_used.get_visible()
    shown.clear()
    window._row_selected(window.results, window.results.get_row_at_index(0))
    window.results.emit("row-activated", window.results.get_row_at_index(0))
    assert shown == ["Universo Marvel"]
    settle()

    # consultarla otra vez (desde su serie) la actualiza y la elige, sin repetirla
    series = Candidate("Alf", "Universo Marvel", extra={"level": "series", "page": "series/alf.html"})
    window._show_candidates([marvel, other, series])
    window.selected, window._marvel_request = series, 7
    fresh = Candidate("Alf #1", "Universo Marvel", extra=dict(marvel.extra))
    window._marvel_resolved(7, series, fresh, "")
    settle()
    assert [c is fresh or c is other for c in window.candidates] == [True, True]

    # con un resultado de tu colección, la ficha que sigue a la vista no ofrece nada; otra que se abra, sí
    mine = Candidate("Alf 001", "Mi colección", path=Path("/no/existe/Alf 001.cbz"))
    window._show_candidates([fresh, mine])
    window.results.select_row(window.results.get_row_at_index(0))
    window.results.select_row(window.results.get_row_at_index(1))
    settle()
    assert window.preview.get_visible()
    assert not window.use_ficha.get_visible() and not window.ficha_used.get_visible()
    window._cat_page = "esp/c.html"
    window._cat_draw_ficha("esp/c.html", view, None)
    assert window.use_ficha.get_visible()
    window.results.select_row(window.results.get_row_at_index(0))
    settle()
    assert window.ficha_used.get_visible()

    asked = []
    monkeypatch.setattr(window, "_start_metadata", lambda where, files: asked.append((where, window.selected)))
    window.ficha_metadata.emit("clicked")
    assert asked == [(window.source_file, fresh)]
    window._close_preview(None)
    assert not window.ficha_used.get_visible() and not window.use_ficha.get_visible()


def test_character_wikipedia_and_comicvine_data_are_drawn_as_tables(open_window):
    window = open_window()
    portrait = io.BytesIO()
    make_cover(2, (900, 600)).save(portrait, "JPEG")
    window._cat_draw_character("personajes/a.html", Character("Aaron Stack", facts=[("Especie", "Androide")]),
                               [(portrait.getvalue(), "")])
    settle()
    assert {"Aaron Stack", "Especie", "Androide"} <= set(chat_texts(window.cat_scroll))
    # la altura mínima es la que recibe en la zona con desplazamiento: con 0, la imagen desaparece
    assert [p.measure(window_module.Gtk.Orientation.VERTICAL, -1)[0] for p in pictures(window.cat_scroll)] == [200]

    page = WikiPage("Alf", facts=[("Creado por", "John Byrne"), ("", "Universo"), ("Raza", "Humano")])
    window._cat_draw_article(Article("Alf", "Un artículo.", ""), page, None)
    settle()
    shown = chat_texts(window.cat_scroll)
    assert shown.index("Creado por") < shown.index("John Byrne") < shown.index("Universo") < shown.index("Raza")

    window._show_native(Candidate("Alf", "ComicVine", number="3", year="1988"))
    assert [window.native_values[key].get_text() for key in ("name", "year", "issue")] == ["Alf", "1988", "#3"]
    window._close_preview(None)


@pytest.mark.parametrize("scale", [1.0, 1.25])
def test_any_character_you_have_can_be_found_without_a_comic(open_window, tmp_path, monkeypatch, scale):
    book = tmp_path / "MU4.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    monkeypatch.setattr(rpg, "page_image", lambda path, page, _upright=False: make_cover(page + 1, (600, 800)))
    monkeypatch.setattr(rpgrecord, "read", lambda _path, _pages: rpgrecord.Record())
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    horizontal = window_module.Gtk.Orientation.HORIZONTAL
    try:
        window = open_window()
        window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                         [handbook.Entry("PUNISHER", [3, 4]), handbook.Entry("THOR", [5, 6])]))
        assert window.characters_button.label_widget.get_visible()
        window.characters_button.emit("clicked")
        settle()
        assert window.preview_stack.get_visible_child_name() == "characters"
        assert not window.characters_button.label_widget.get_visible()   # junto al panel, solo el icono
        assert window.preview.measure(horizontal, -1)[0] <= window.preview.get_size_request()[0]
        window.characters_entry.set_text("punish")
        pump(lambda: window.characters_results.get_first_child() is not None and "Punisher" in chat_texts(
            window.characters_results), what="los resultados")
        shown = chat_texts(window.characters_results)
        assert "Thor" not in shown and "Buscar «punish» en Wikipedia" in shown
        assert "Descargar los personajes de Universo Marvel" in [
            b.get_label() for b in buttons(window.characters_results, "Descargar los personajes de Universo Marvel")]
        # sin Handbook se avisa y se ofrece añadirlo; de los libros de rol, que están, no se dice nada
        assert "No has añadido tu Official Handbook: no se busca en él." in shown
        assert list(window.characters_missing) == ["handbook"]
        window.characters_missing["handbook"].emit("clicked")
        settle()
        assert window.settings_stack.get_visible_child_name() == "sources" and window.handbook_add.is_ancestor(
            window.notebook.get_nth_page(window.notebook.get_current_page()))
        window.notebook.set_current_page(0)
        window._remove_rpg(str(book))   # sin libros, se dice al momento; al volver a añadirlos, desaparece el aviso
        assert set(window.characters_missing) == {"handbook", "rpg"}
        assert "Punisher" not in chat_texts(window.characters_results)
        window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                         [handbook.Entry("PUNISHER", [3, 4]), handbook.Entry("THOR", [5, 6])]))
        assert list(window.characters_missing) == ["handbook"]
        settle()
        row = window.characters_results.get_first_child()
        assert [image.get_tooltip_text() for image in images(row)] == ["Juego de rol"]
        row.emit("clicked")
        pump(lambda: len(pictures(window.cat_scroll)) == 2, what="las páginas del libro")
        settle()
        assert window.cat_sources.get_visible() and window.cat_back.get_tooltip_text() == (
            "Volver al buscador de personajes")
        window.cat_back.emit("clicked")
        settle()
        assert window.preview_stack.get_visible_child_name() == "characters"
        assert window.characters_entry.get_text() == "punish"
        window._close_preview(None)
        assert window.characters_button.label_widget.get_visible() and window.source_file is None
    finally:
        gtk.set_property("gtk-xft-dpi", before)


@pytest.mark.parametrize("scale", [1.0, 1.25])
def test_a_role_playing_record_has_its_chart_and_is_translated_and_corrected(open_window, tmp_path, monkeypatch,
                                                                             scale):
    lines = ["ANA PRUEBA", "STATISTICS", "F EX(20)", "A GD(10)", "Ss UN(100)", "E EX(20)", "R TY(6)", "I TY(6)",
             "Health: 150", "Karma: 22", "Resources: TY(6)", "BACKGROUND", "Real Name: Ana", "Occupation: a tester",
             "KNOWN POWERS", "Sight: sees far away.", "HISTORY", "a story with SPIDER-MAN #129 in it.",
             "OTRO HEROE", "STATISTICS", *(f"{letter} CL1000(1000)" for letter in "FASERIP"), "Health: 4000",
             "Karma: 3000"]
    for path in (settings.RPG_TRANSLATIONS,):
        path.unlink(missing_ok=True)
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    horizontal = window_module.Gtk.Orientation.HORIZONTAL
    try:
        fake_opencode(tmp_path, monkeypatch)
        window = open_window()
        window.settings.assistant_model = "fake/default"
        record = rpgrecord.parse(lines)
        assert record.reliable and len(record.members) == 2
        window._open_preview("Ficha de personaje", "", "catalog")
        window._cat_load += 1
        holder = window_module.Gtk.Box(orientation=window_module.Gtk.Orientation.VERTICAL)
        window.cat_scroll.set_child(holder)

        def draw():
            window._rpg_record(window._cat_load, holder, record, "MU1.pdf:3")
            settle()
            return window._rpg_view
        view = draw()
        pump(lambda: view.chart.get_width() > 0, what="que se dibuje el gráfico")
        settle()
        assert view.chart.steps == [5, 4, 10, 5, 3, 3, None] and view.chart.rings == 10   # lo que falta, no es un cero
        assert "Voluntad ?" in view.chart.get_tooltip_text()
        shown = chat_texts(view)
        assert {"Excelente · EX 20", "No se ha podido leer", "Datos personales", "Ana"} <= set(shown)
        assert any(text.startswith("Anillos, de dentro afuera: 1 Endeble") for text in shown)
        for expanded in (False, True):   # ni plegada ni con todo abierto ensancha el panel, con tu letra
            widgets = [view]
            while widgets:
                widget = widgets.pop()
                if isinstance(widget, window_module.Gtk.Expander):
                    widget.set_expanded(expanded)
                child = widget.get_first_child()
                while child is not None:
                    widgets.append(child)
                    child = child.get_next_sibling()
            settle()
            assert window.preview.measure(horizontal, -1)[0] <= window.preview.get_size_request()[0]
        view.picker.set_selected(1)
        settle()
        assert view.chart.rings == 14 and view.chart.steps == [14] * 7   # lo que pasa de «Sobrenatural» abre anillos
        view.picker.set_selected(0)
        settle()
        assert not (tmp_path / "acp.log").exists()   # nada se envía sin pulsarlo
        view.translate_button.emit("clicked")
        pump(lambda: "A TESTER" in chat_texts(view), what="la traducción")   # el modelo de mentira, en mayúsculas
        settle()
        assert "SEES FAR AWAY." in chat_texts(view)
        flags = [b for f in ("🇪🇸", "🇺🇸") for b in buttons(view, f)]
        flags[1].emit("clicked")
        settle()
        assert "a tester" in chat_texts(view) and not buttons(view, "Editar")
        buttons(view, "🇪🇸")[0].emit("clicked")
        settle()
        view.edit_button.emit("clicked")
        settle()
        assert window.preview.measure(horizontal, -1)[0] <= window.preview.get_size_request()[0]
        rank, number = view.stat_fields["P"]
        rank.set_selected(["", *rpgrecord.RANKS].index("RM"))
        number.set_text("30")
        view.text_fields["Background/Occupation"].get_buffer().set_text("probadora")
        view.save_button.emit("clicked")
        settle()
        assert view.chart.steps[-1] == 6 and "Notable · RM 30" in chat_texts(view) and "probadora" in chat_texts(view)
        assert any("2 datos corregidos por ti" in text for text in chat_texts(view))
        assert record.members[0].statistics.abilities[-1] == rpgrecord.Stat()   # lo leído no se toca
        again = draw()   # se guarda: al volver a abrirla sigue traducida y corregida
        assert "probadora" in chat_texts(again) and "SEES FAR AWAY." in chat_texts(again)
        again.edit_button.emit("clicked")
        settle()
        buttons(again, "Quitar mis correcciones")[0].emit("clicked")
        settle()
        assert again.chart.steps[-1] is None and "A TESTER" in chat_texts(again)
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


def test_the_role_playing_tab_shows_your_pages_and_remembers_a_choice(open_window, tmp_path, monkeypatch):
    lines = ["STATISTICS", *(f"{letter} EX(20)" for letter in "FASERIP"), "Health: 80", "Karma: 60", "BACKGROUND",
             "Real Name: Alguien"]
    monkeypatch.setattr(rpgrecord, "read", lambda _path, _pages: rpgrecord.parse(lines))
    book = tmp_path / "MU4 Gamer's Handbook.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    asked = []
    monkeypatch.setattr(rpg, "page_image", lambda path, page, _upright=False: asked.append(page) or make_cover(
        page + 1, (600, 800)))
    window = open_window()
    window._cat_character, window._cat_titles = ("Maravilla", [], []), []
    window._cat_set_source("Wikipedia")
    assert not window._cat_source_buttons["Juego de rol"].get_visible()   # sin libros no hay pestaña
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                     [handbook.Entry("WONDER MAN", [215, 216])]))
    assert any("1 ficha" in text for text in chat_texts(window.rpg_books))
    window._cat_set_source("Wikipedia")
    assert window.cat_sources.get_visible() and window._cat_source_buttons["Juego de rol"].get_visible()

    window._cat_source_buttons["Juego de rol"].emit("clicked")   # en español no coincide: se elige a mano
    window.name_search.set_text("wonder")
    pump(lambda: bool(buttons(window.cat_scroll, "Wonder Man")), what="las sugerencias")
    assert not asked
    buttons(window.cat_scroll, "Wonder Man")[0].emit("clicked")
    pump(lambda: len(pictures(window.cat_scroll)) == 2, what="las páginas del libro")
    settle()
    assert asked == [215, 216] and "MU4 Gamer's Handbook" in chat_texts(window.cat_scroll)
    pump(lambda: window._rpg_view is not None and window._rpg_view.get_parent() is not None, what="las tablas")
    settle()
    top = lambda widget: widget.compute_bounds(window.cat_scroll.get_child())[1].get_y()
    assert all(top(page) < top(window._rpg_view) for page in pictures(window.cat_scroll))   # las páginas, arriba
    pump(lambda: "Características" in chat_texts(window.cat_scroll), what="la ficha en tablas")
    shown = chat_texts(window.cat_scroll)
    assert {"Lucha", "Excelente · EX 20", "✓ Las sumas de salud y karma cuadran.", "Nombre real"} <= set(shown)
    assert all(p.measure(window_module.Gtk.Orientation.VERTICAL, -1)[0] > 100 for p in pictures(window.cat_scroll))
    assert window.cat_credits["Juego de rol"].get_visible() and not window.cat_credits["Handbook"].get_visible()
    window._cat_show_rpg()   # la próxima vez ya sale sola
    pump(lambda: len(pictures(window.cat_scroll)) == 2, what="la ficha recordada")
    window._remove_rpg(str(book))
    assert not chat_texts(window.rpg_books) and book.exists()
    window._close_preview(None)


@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_a_local_result_shows_your_series_and_that_file(open_window, tmp_path, scale):
    folder = tmp_path / "Thor Volumen 1 🇪🇸 [1976-1986] (1983-1986) - Forum"
    folder.mkdir()
    files = []
    for number in (1, 3, 40):
        files.append(folder / f"Thor {number:03}.cbz")
        with zipfile.ZipFile(files[-1], "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(number)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Series>Thor</Series><Number>{number}</Number>"
                                              "<Count>49</Count></ComicInfo>")
    Library(settings.LIBRARY_DB).index([tmp_path], lambda *_args: None, threading.Event())
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    try:
        window = open_window()
        window._show_candidates([Candidate("Thor 003", "Mi colección", path=files[1])])
        window.results.select_row(window.results.get_row_at_index(0))
        pump(lambda: bool(getattr(window, "local_numbers", {})), what="la serie")
        settle()
        assert window.preview_stack.get_visible_child_name() == "local" and not window.use_ficha.get_visible()
        shown = chat_texts(window.local_box)
        assert "Tu serie · 3 de 49" in shown and "Thor 003.cbz" in shown
        assert any("Faltan: 2, 4-39, 41-49" in text for text in shown)
        assert any(text.startswith("✓ Sí (faltan: Año") for text in shown)
        assert any(text.startswith("CBZ · 1 página") for text in shown)
        for there, text in ((True, "✓ Ya está"), (False, "No está")):   # con su icono solo cuando está, y siempre el texto
            cell = window._local_gcstar(there)
            assert chat_texts(cell) == [text]
            assert [image.get_icon_name() for image in images(cell)] == (["comic-identify-gcstar-symbolic"] if there else [])
        have = [number for number, button in window.local_numbers.items() if button.get_sensitive()]
        assert have == [1, 3, 40] and len(window.local_numbers) == 49
        assert window.local_numbers[3].has_css_class("suggested-action")
        needed = window.preview.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0]
        assert needed <= window.preview.get_size_request()[0], needed

        window.local_numbers[40].emit("clicked")   # se mira, no se abre ni se elige
        pump(lambda: "Thor 040.cbz" in chat_texts(window.local_box), what="el otro archivo")
        settle()
        assert window.local_numbers[40].has_css_class("suggested-action")
        assert window.source_file is None and window.selected.path == files[1]
        window.local_open.emit("clicked")
        pump(lambda: window.source_file == files[2] and not window.busy, what="que se abra")
        settle()
    finally:
        gtk.set_property("gtk-xft-dpi", before)


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5])
def test_the_character_bar_never_widens_the_panel(open_window, scale):
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))   # el tamaño de letra del escritorio
    try:
        window = open_window()
        window._open_preview("Ficha de personaje", "", "catalog")
        window.cat_character_bar.set_visible(True)
        window.cat_sources.set_visible(True)
        for button in window._cat_source_buttons.values():
            button.set_visible(True)   # las cuatro, que es lo más ancho
        settle()
        needed = window.preview.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0]
        assert needed <= window.preview.get_size_request()[0], needed
        sources = window._cat_source_buttons   # cada una con su icono; el nombre, al pasar el ratón
        assert [button.get_tooltip_text() for button in sources.values()] == ["Universo Marvel", "Wikipedia", "Handbook", "Juego de rol"]
        assert all(isinstance(button.get_child(), window_module.Gtk.Image) for button in sources.values())
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


def test_settings_are_split_in_sections_behind_a_sidebar(open_window):
    window = open_window()
    stack = window.settings_stack
    pages = {name: stack.get_child_by_name(name) for name in ("general", "sources", "assistant", "collection",
                                                             "backup", "credits")}
    assert all(pages.values()) and stack.get_visible_child_name() == "general"
    for name, widgets in (("general", [window.theme_info, window.language_info]),
                          ("sources", [window.key, window.gcd_info, window.marvel_info, window.tebeosfera_info]),
                          ("assistant", [window.persona_name, window.uatu_background, window.prompt_view]),
                          ("collection", [window.gcstar_entry, window.undo_info, window.metadata_undo_info]),
                          ("backup", [window.backup_entry, window.backup_keep])):
        assert all(widget.is_ancestor(pages[name]) for widget in widgets), name
    assert {"Comic Vine", "Grand Comics Database (GCD)", "Universo Marvel", "Tebeosfera",
            "Wikipedia"} <= {label.get_text() for label in labels(pages["credits"])}
    assert "Wikipedia" in {label.get_text() for label in labels(pages["sources"])}
    # el dibujo propio del Handbook, en su recuadro y en los créditos, y el tema lo encuentra
    theme = window_module.Gtk.IconTheme.get_for_display(window.get_display())
    assert theme.has_icon("comic-identify-handbook-symbolic")
    for name in ("sources", "credits"):
        assert "comic-identify-handbook-symbolic" in [image.get_icon_name() for image in images(pages[name])], name


def test_a_handbook_tab_shows_the_pages_and_remembers_a_manual_choice(open_window, tmp_path, monkeypatch):
    long = "Mastery of all forms of combat, " * 12
    monkeypatch.setattr(handbook, "read_record", lambda *_args: [handbook.Section(
        "Biographical data", [("Real name", "Jean-Paul"), ("Dual identity", "None"), ("Fighting skills", long)])])
    book = tmp_path / "handbook.cbz"
    with zipfile.ZipFile(book, "w") as archive:
        for number, size in enumerate([(600, 900), (900, 600)]):
            data = io.BytesIO()
            make_cover(number, size).save(data, "JPEG")
            archive.writestr(f"p{number}.jpg", data.getvalue())
    window = open_window()
    window._cat_character, window._cat_titles = ("Estrella del Norte", [], []), []
    window._cat_set_source("Wikipedia")
    assert not window.cat_sources.get_visible()   # sin libro ni ficha en Universo Marvel no hay que elegir
    status = book.stat()
    window._handbook_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                          [handbook.Entry("NORTHSTAR", [1], 0)]))
    window._cat_set_source("Wikipedia")
    assert window.cat_sources.get_visible() and window._cat_source_buttons["Handbook"].get_visible()
    assert not window._cat_source_buttons["Universo Marvel"].get_visible()

    window._cat_source_buttons["Handbook"].emit("clicked")   # en español no coincide: se elige a mano
    window.handbook_search.set_text("north")
    pump(lambda: bool(buttons(window.cat_scroll, "Northstar")), what="las sugerencias")
    buttons(window.cat_scroll, "Northstar")[0].emit("clicked")
    pump(lambda: len(pictures(window.cat_scroll)) == 2, what="las páginas del libro")
    settle()
    sizes = [(p.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0],
              p.measure(window_module.Gtk.Orientation.VERTICAL, -1)[0]) for p in pictures(window.cat_scroll)]
    assert sizes == [(440, 293), (440, 293)]   # la lámina, girada; las dos con alto
    pump(lambda: "Jean-Paul" in chat_texts(window.cat_scroll), what="la ficha leída")
    shown = chat_texts(window.cat_scroll)
    # sin consultar a nadie: apartado, etiquetas y valores comunes, ya en español
    assert shown.index("Datos biográficos") < shown.index("Nombre real") < shown.index("Habilidades de combate")
    assert "Ninguno" in shown and "Jean-Paul" in shown
    assert window.cat_scroll.get_child().get_vscroll_policy() == window_module.Gtk.ScrollablePolicy.NATURAL
    fake_opencode(tmp_path, monkeypatch)
    window.settings.assistant_model = "fake/default"
    window._cat_show_handbook(["NORTHSTAR"])
    pump(lambda: bool(buttons(window.cat_scroll, "Traducir con Uatu")), what="que se pueda traducir")
    assert not (tmp_path / "acp.log").exists()   # nada se envía sin pulsarlo
    real, release, asked = translate.translate, threading.Event(), []

    def slow(*args, **kwargs):
        asked.append(1)
        release.wait(20)
        return real(*args, **kwargs)
    monkeypatch.setattr(translate, "translate", slow)
    buttons(window.cat_scroll, "Traducir con Uatu")[0].emit("clicked")

    def waiting():
        return [t for t in chat_texts(window.cat_scroll) if t.startswith("Uatu está traduciendo… 0:")]
    pump(lambda: bool(waiting()), what="el contador")
    window._cat_show_handbook()   # salir y volver: sigue en marcha y no se puede pedir otra vez
    pump(lambda: bool(waiting()), what="la traducción en marcha al volver")
    assert not buttons(window.cat_scroll, "Traducir con Uatu") and asked == [1]
    release.set()
    pump(lambda: "JEAN-PAUL" in chat_texts(window.cat_scroll), what="la traducción, en la ficha a la vista")
    def flag(name: str):   # las banderas: se reconocen por el nombre que sale al pasar el ratón
        found = [b for f in ("🇪🇸", "🇺🇸") for b in buttons(window.cat_scroll, f) if b.get_tooltip_text() == name]
        assert len(found) == 1, name
        return found[0]
    assert flag("En español").get_label() == "🇪🇸" and flag("Original").get_label() == "🇺🇸"
    flag("Original").emit("clicked")
    settle()
    assert {"Biographical data", "Real name", "None", "Jean-Paul"} <= set(chat_texts(window.cat_scroll))
    assert not buttons(window.cat_scroll, "Editar")   # el original no se edita
    flag("En español").emit("clicked")
    settle()
    # corregir a mano: mandan tus cambios, se guardan y el original no se toca
    buttons(window.cat_scroll, "Editar")[0].emit("clicked")
    settle()
    field = window.handbook_entries["Biographical data/Real name"]
    field.get_buffer().set_text("Corregido a mano")
    buttons(window.cat_scroll, "Guardar cambios")[0].emit("clicked")
    settle()
    assert "Corregido a mano" in chat_texts(window.cat_scroll) and "JEAN-PAUL" not in chat_texts(window.cat_scroll)
    buttons(window.cat_scroll, "Editar")[0].emit("clicked")
    settle()
    window.handbook_entries["Biographical data/Real name"].get_buffer().set_text("sin guardar")
    buttons(window.cat_scroll, "Cancelar")[0].emit("clicked")
    settle()
    assert "Corregido a mano" in chat_texts(window.cat_scroll)
    window._cat_show_handbook()
    pump(lambda: "Corregido a mano" in chat_texts(window.cat_scroll), what="la corrección guardada")
    buttons(window.cat_scroll, "Editar")[0].emit("clicked")
    settle()
    buttons(window.cat_scroll, "Quitar mis correcciones")[0].emit("clicked")
    settle()
    window._cat_show_handbook()   # la próxima vez ya sale sola, traducida y sin volver a preguntar
    pump(lambda: "JEAN-PAUL" in chat_texts(window.cat_scroll), what="la traducción guardada")
    pump(lambda: len(pictures(window.cat_scroll)) == 2, what="la ficha recordada")
    window._close_preview(None)


def test_the_translation_model_has_its_own_selector(open_window, tmp_path, monkeypatch):
    fake_opencode(tmp_path, monkeypatch)
    window = open_window(translate_model="ya/guardado")
    shown = lambda: [window.translate_list.get_model().get_string(i)
                     for i in range(window.translate_list.get_model().get_n_items())]
    assert shown() == ["El mismo del panel", "ya/guardado"] and window.translate_list.get_selected() == 1
    window.translate_load.emit("clicked")
    pump(lambda: window.translate_load.get_sensitive(), what="la lista de modelos")
    settle()
    assert shown() == ["El mismo del panel", "ya/guardado", "fake/default", "opencode/deepseek-v4.1-flash-free"]
    window.translate_list.set_selected(2)
    assert settings.Settings.load().translate_model == "fake/default"
    window.translate_list.set_selected(0)
    assert settings.Settings.load().translate_model == ""
    assert "session/prompt" not in (tmp_path / "acp.log").read_text()


def test_many_originals_are_grouped_by_series_without_widening_the_panel(open_window, monkeypatch):
    originals = [(f"Conan The Barbarian Vol.1 #{n}", f"usa/c{n}.html") for n in range(1, 28)]
    originals += [("Chamber of Darkness vol.1 #4", "usa/d4.html"),
                  ("Marvel Graphic Novel: Power Pack & Cloak And Dagger - Shelter From the Storm", "usa/g.html")]
    asked = []
    monkeypatch.setattr(window_module.Window, "_cat_load_ficha", lambda _self, page: asked.append(page))
    window = open_window()
    window._open_preview("Una ficha", "", "catalog")
    window._cat_set_tabs([("Forum nº 1", "esp/a.html"), *originals])
    settle()
    shown = chat_texts(window.cat_tabs)
    assert "🇺🇸 Originales (29)" in shown and shown.count("Conan The Barbarian Vol.1") == 1
    assert {"#1", "#27", "#4", "Chamber of Darkness vol.1"} <= set(shown) and len(window._cat_tab_buttons) == 30
    Orientation = window_module.Gtk.Orientation
    assert window.cat_tabs.measure(Orientation.HORIZONTAL, -1)[0] <= 480   # no ensancha el panel
    scroll = window.cat_originals
    pump(lambda: scroll.get_height() > 0, what="que se dibujen")
    settle()
    bar = scroll.get_vadjustment()
    assert scroll.get_height() <= 190 and bar.get_upper() >= scroll.get_child().get_child().get_height()
    def left(widget) -> float:
        return widget.compute_bounds(window)[1].get_x()
    # dos columnas: la edición española y los números de cada serie empiezan en el mismo punto
    starts = [left(window._cat_tab_buttons[page]) for page in ("esp/a.html", "usa/c1.html", "usa/d4.html")]
    assert max(starts) - min(starts) <= 1, starts
    button = window._cat_tab_buttons["usa/c16.html"]
    assert button.get_tooltip_text() == "Conan The Barbarian Vol.1 #16" and not button.has_css_class("tab-seen")
    button.emit("clicked")
    assert asked == ["usa/c16.html"] and button.has_css_class("tab-seen")


def test_the_probe_tells_whether_opencode_answers(open_window, tmp_path, monkeypatch):
    window = open_window()
    assert not window.opencode_info.get_visible()
    fake_opencode(tmp_path, monkeypatch)
    window.opencode_probe.emit("clicked")
    pump(lambda: window.opencode_probe.get_sensitive(), what="la prueba")
    settle()
    assert window.opencode_info.get_text() == "OpenCode responde y ofrece 2 modelos."
    assert window.opencode_info.has_css_class("success") and window.translate_models[0] == "fake/default"
    assert "session/prompt" not in (tmp_path / "acp.log").read_text()

    monkeypatch.setattr(assistant, "AGENT_COMMAND", ("orden-que-no-existe", "acp"))
    window.opencode_probe.emit("clicked")
    pump(lambda: window.opencode_probe.get_sensitive(), what="la prueba fallida")
    settle()
    assert "No se encuentra OpenCode" in window.opencode_info.get_text()
    assert window.opencode_info.has_css_class("error") and not window.opencode_info.has_css_class("success")


def test_assistant_requirements_and_background_preview(open_window, tmp_path):
    window = open_window(prompt="mi mensaje {image}")
    page = window.settings_stack.get_child_by_name("assistant")
    shown = [label.get_text() for label in labels(page)
             if label.get_ancestor(window_module.Gtk.Popover) is None]
    assert {"Qué necesita el asistente", "Mensaje", "Fondo del panel"} <= set(shown)
    assert [text[:2] for text in shown if text[:3] in ("1. ", "2. ", "3. ")] == ["1.", "2.", "3."]
    assert not any(text.startswith(("Fondo del panel: un arte", "Lo primero que se envía")) for text in shown)
    window.prompt_view.get_buffer().set_text("otro {image}")
    window._save_assistant(None)
    assert settings.Settings.load().prompt == "otro {image}"

    assert not window.uatu_preview.get_visible() and window.uatu_background.get_text() == "Sin fondo"
    art = tmp_path / "arte.txt"
    art.write_text(" :ox:\n:MWWM:\n", encoding="utf-8")
    window._set_uatu(assistant_background=str(art), assistant_opacity=70)
    assert (window.uatu_background.get_text(), window.uatu_background.get_tooltip_text()) == ("arte.txt", str(art))
    backdrop = window.uatu_preview.get_first_child()
    assert window.uatu_preview.get_visible() and backdrop.layout is not None and backdrop.alpha == 0.7
    assert backdrop.measure(window_module.Gtk.Orientation.VERTICAL, -1)[0] == 420
    window._set_uatu(assistant_opacity=20)
    assert window.uatu_preview.get_first_child().alpha == 0.2
    window._set_uatu(assistant_background=str(tmp_path / "no-existe.png"))
    assert any("No se pudo leer el fondo" in text for text in chat_texts(window.uatu_preview))
    window._set_uatu(assistant_background="")
    assert not window.uatu_preview.get_visible()


def test_the_title_field_stays_readable_next_to_the_assistant(open_window):
    window = open_window()

    def title_width() -> int:
        window.query.set_text("Caballero Luna")
        pump(lambda: window.query.get_width() > 0, what="que se dibuje")
        settle()
        return window.query.get_width()

    def texts() -> list[str]:
        return [label.get_text() for label in labels(window.query.get_parent()) if label.get_visible()]
    assert {"Buscar en ComicVine", "Buscar fuera"} <= set(texts())
    window._open_preview("Uatu", "", "assistant", ASSISTANT_WIDTH)
    pump(lambda: window.preview.get_width() > 0, what="el panel")
    settle()
    assert title_width() >= 150, title_width()
    assert not {"Buscar en ComicVine", "Buscar fuera"} & set(texts())   # solo sus iconos
    window._open_preview("Una ficha", "", "native")   # con un panel normal, otra vez con texto
    assert {"Buscar en ComicVine", "Buscar fuera"} <= set(texts())
    window._open_preview("Uatu", "", "assistant", ASSISTANT_WIDTH)
    window._close_preview(None)
    assert {"Buscar en ComicVine", "Buscar fuera"} <= set(texts())


@pytest.mark.parametrize(("builder", "name"), [("build_tebeosfera_index", "tebeosfera"),
                                               ("build_marvel_index", "marvel")])
def test_an_unexpected_failure_while_downloading_an_index_is_told_and_the_button_comes_back(
        open_window, monkeypatch, builder, name):
    def explode(*_args, **_kwargs):
        raise sqlite3.IntegrityError("UNIQUE constraint failed: series.slug")
    monkeypatch.setattr(settings_ui, builder, explode)
    window = open_window()
    button = getattr(window, f"{name}_button")
    button.emit("clicked")
    pump(lambda: button.get_sensitive(), what="que el botón vuelva")
    settle()
    assert "UNIQUE constraint failed" in getattr(window, f"{name}_info").get_text()
    assert not getattr(window, f"{name}_progress").get_visible()
