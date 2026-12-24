"""Flujos principales sobre la ventana real. No se ejecutan sueltos: los lanza tests/test_gui.py."""
import io
import json
import math
import os
import sqlite3
import threading
import time
import zipfile
from pathlib import Path

import pytest
from conftest import (
    all_of,
    buttons,
    chat_texts,
    icon_buttons,
    images,
    labels,
    load,
    open_folds,
    pictures,
    pump,
    reset_record,
    settle,
    sheets,
)
from covers import jpeg, make_cover
from fakes import fake_opencode
from PIL import Image

from gnometeca import (
    assistant,
    charsearch,
    chatapps,
    comicvine,
    handbook,
    pagelayout,
    quota,
    rpg,
    rpgrecord,
    settings,
    translate,
)
from gnometeca.catalogview import marvel_view
from gnometeca.comicinfo import read_info
from gnometeca.identify import Candidate
from gnometeca.library import Library
from gnometeca.naming import Values
from gnometeca.personajes import Character, CharacterRef
from gnometeca.ui import cvpanel, rpgchart, rpgrecordview, taller
from gnometeca.ui import settings as settings_ui
from gnometeca.ui import window as window_module
from gnometeca.ui.constants import ASSISTANT_WIDTH, MAX_SERIES_AUTOLOAD, SERIES_FILTERS
from gnometeca.ui.pageviewer import FixedImage
from gnometeca.umficha import Ficha, Story, UsaRef
from gnometeca.wikiarticle import WikiPage
from gnometeca.wikipedia import Article, Found


def test_window_starts_empty(open_window):
    window = open_window()
    assert window.notebook.get_n_pages() == 3
    assert window.status.get_text() == "" and not window.status.get_visible()
    assert not window.metadata_button.get_sensitive()


def test_open_cbz_and_reset(open_window, comic):
    window = open_window()
    load(window, comic)
    assert window.source_file == comic
    assert not window.cover_placeholder.get_visible()
    assert window.page_nav.get_visible()
    assert window.metadata_button.get_sensitive()

    window._reset()
    settle()
    assert window.source_file is None and window.cover_placeholder.get_visible()
    assert window.status.get_text() == "" and not window.status.get_visible()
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


def test_delete_folder_metadata_asks_confirmation_and_can_be_undone(open_window, tmp_path, monkeypatch):
    """«Borrar metadatos carpeta» del menú Catalogar: para empezar de cero una colección entera de una vez, no
    archivo a archivo (issue #63)."""
    from gnometeca.comicinfo import build_xml, read_xml

    folder = tmp_path / "Serie"
    folder.mkdir()
    a, b = folder / "01.cbz", folder / "02.cbz"
    for path, number in ((a, "1"), (b, "2")):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(1)))
            archive.writestr("ComicInfo.xml", build_xml(None, {"Series": "Serie", "Number": number}))
    window = open_window()

    def fake_choose(button):
        def choose(dialog, parent, _cancellable, callback, *_args):
            callback(dialog, button)
        return choose
    monkeypatch.setattr(window_module.Gtk.AlertDialog, "choose_finish", lambda _dialog, result: result)
    monkeypatch.setattr(window_module.Gtk.AlertDialog, "choose", fake_choose(0))   # «Cancelar»
    window._confirm_delete_folder_metadata(folder)
    settle()
    assert read_info(a).get("Series") == "Serie" and read_info(b).get("Series") == "Serie"

    monkeypatch.setattr(window_module.Gtk.AlertDialog, "choose", fake_choose(1))   # «Borrar»
    window._confirm_delete_folder_metadata(folder)
    pump(lambda: read_xml(a) is None and read_xml(b) is None, what="que se borren los metadatos")
    settle()
    assert "ComicInfo.xml borrado de 2 archivo(s)" in window.status.get_text()

    window.metadata_undo_button.emit("clicked")
    pump(window.metadata_undo_button.get_sensitive, what="que se deshaga el borrado")
    settle()
    assert read_info(a)["Series"] == "Serie" and read_info(b)["Series"] == "Serie"


def test_delete_folder_metadata_reports_a_folder_with_no_comics(open_window, tmp_path):
    folder = tmp_path / "Vacia"
    folder.mkdir()
    window = open_window()
    window._confirm_delete_folder_metadata(folder)
    assert "No hay archivos de cómic" in window.status.get_text()


def test_invalid_metadata_cannot_be_applied(open_window, comic):
    window = open_window()
    load(window, comic)
    window.metadata_button.emit("clicked")
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de metadatos")
    dialog = window.metadata_dialog
    dialog["entries"]["Volume"].set_text("no es un volumen")
    assert dialog["problem"].get_text() and not dialog["apply"].get_sensitive()
    dialog["window"].close()


def test_an_invalid_year_only_blocks_its_own_file_not_the_whole_batch(open_window, tmp_path):
    """El año es un dato de cada archivo (como el Nº), no del lote: un año inválido en un ejemplar no debe impedir
    escribir los demás."""
    folder = tmp_path / "Serie"
    folder.mkdir()
    for number in (1, 2):
        path = folder / f"{number:02d}.cbz"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(number)))
    window = open_window()
    window._metadata_folder_from(folder)
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de metadatos")
    dialog = window.metadata_dialog
    rows = dialog["rows"]
    assert [r["year"].get_text() for r in rows] == ["", ""]
    rows[0]["year"].set_text("no es un año")
    rows[1]["year"].set_text("1975")
    assert "Year" in rows[0]["state"].get_text()
    assert rows[1]["state"].get_text() == "se crea"
    assert dialog["apply"].get_sensitive()   # el archivo válido sí se puede escribir
    dialog["window"].close()


def test_bulk_metadata_can_mark_format_title_and_summary_as_absent_at_once(open_window, tmp_path):
    """Como «Formato de todos: Regular», para no tener que marcar Título y Resumen archivo a archivo en una
    carpeta con muchos ejemplares. A diferencia de Formato, Título y Resumen no se dejan vacíos: una casilla
    vacía seguiría contando como «falta» en «Metadatos que faltan» de «Colección» (comicinfo.missing_fields)."""
    folder = tmp_path / "Serie"
    folder.mkdir()
    for number in (1, 2):
        path = folder / f"{number:02d}.cbz"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(number)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Title>T{number}</Title><Summary>S{number}</Summary>"
                                              f"<Format>Annual</Format><Year>{1969 + number}</Year></ComicInfo>")
    window = open_window()
    window._metadata_folder_from(folder)
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de metadatos")
    dialog = window.metadata_dialog
    rows = dialog["rows"]
    assert [r["role"].get_text() for r in rows] == ["Annual", "Annual"]
    assert [r["title"].get_text() for r in rows] == ["T1", "T2"]
    assert [r["summary"].get_text() for r in rows] == ["S1", "S2"]
    # el año ya es de cada archivo (como el Nº): cada uno trae el suyo, no uno solo compartido por el lote
    assert [r["year"].get_text() for r in rows] == ["1970", "1971"]
    buttons(dialog["window"], "Regular")[0].emit("clicked")
    assert [r["role"].get_text() for r in rows] == ["", ""]
    buttons(dialog["window"], "Sin título")[0].emit("clicked")
    assert [r["title"].get_text() for r in rows] == ["Sin título", "Sin título"]
    buttons(dialog["window"], "Sin resumen")[0].emit("clicked")
    assert [r["summary"].get_text() for r in rows] == ["Sin resumen", "Sin resumen"]
    dialog["window"].close()


def test_the_metadata_dialog_can_translate_the_summary(open_window, tmp_path, monkeypatch):
    """Botón redondo junto al Resumen (ventana de edición): traduce con lo que esté elegido en Ajustes, igual que
    con los personajes de ComicVine, y sustituye el texto en el sitio."""
    path = tmp_path / "comics" / "USA" / "Serie" / "Serie 001.cbz"
    path.parent.mkdir(parents=True)
    with zipfile.ZipFile(path, "w") as archive:
        for number in (1, 2):
            archive.writestr(f"{number:02d}.jpg", jpeg(make_cover(number)))
        archive.writestr("ComicInfo.xml", "<ComicInfo><Summary>A wrestler fights.</Summary></ComicInfo>")
    sent = []

    def fake_translate(_command, _work, sections, _model):
        sent.append([value for _label, value in sections[0].fields])
        return [handbook.Section("Resumen", [(label, "ES " + value) for label, value in sections[0].fields])]
    monkeypatch.setattr(translate, "translate", fake_translate)
    window = open_window()
    window.settings.translator = "assistant"
    load(window, path)
    window.metadata_button.emit("clicked")
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de metadatos")
    dialog = window.metadata_dialog
    summary = dialog["rows"][0]["summary"]
    assert summary.get_text() == "A wrestler fights."
    button = buttons(dialog["window"], "Traducir con Uatu")[0]
    button.emit("clicked")
    pump(lambda: summary.get_text() == "ES A wrestler fights.", what="la traducción del resumen")
    assert sent == [["A wrestler fights."]]
    dialog["window"].close()


def test_settings_are_saved(open_window, comic):
    window = open_window()
    load(window, comic)
    window.key.set_text("  clave  ")
    window._save_key(None)
    saved = settings.Settings.load()
    assert saved.api_key == "clave"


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


def test_the_collection_tab_shows_the_index_result_as_a_table(open_window, comic, tmp_path):
    """Una tabla, no un párrafo seguido: de un vistazo (issue #63)."""
    window = open_window(folders=[str(tmp_path / "comics")])
    window.quick_index_button.emit("clicked")
    pump(lambda: not window.indexing, what="que termine la indexación")
    assert window.quick_index_info.get_visible()
    texts = [label.get_text() for label in all_of(window.quick_index_info, window_module.Gtk.Label)]
    assert "Nuevas" in texts and "1" in texts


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
    row["year"].set_text("1991")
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
    year, publisher = dialog["rows"][0]["year"], dialog["entries"]["Publisher"]
    assert not year.has_css_class("field-changed") and not publisher.has_css_class("field-new")
    year.set_text("1991")
    publisher.set_text("Forum")
    assert year.has_css_class("field-changed") and year.get_tooltip_text() == "Ahora en el archivo: 1990"
    assert publisher.has_css_class("field-new") and publisher.get_tooltip_text() == "El archivo no lo tenía."
    year.set_text("1990")   # vuelve a lo que había: deja de estar marcado
    assert not year.has_css_class("field-changed") and year.get_tooltip_text() == (
        "Año de este ejemplar (se toma de su propio ComicInfo.xml, si ya lo tiene).")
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


def test_the_folder_dialog_shows_a_progress_bar_while_writing(open_window, comic, monkeypatch):
    """Con muchos archivos puede tardar: una barra visual, no solo el texto, para notar que sigue trabajando
    (issue #63, igual que ya pasa al emparejar en «Metadatos colección»)."""
    from gnometeca.metadata import BatchResult
    from gnometeca.ui import metadata as metadata_ui

    second = comic.with_name("Serie 002.cbz")
    second.write_bytes(comic.read_bytes())
    go = threading.Event()

    def fake_write_batch(items, _log, _library, progress=None):
        progress(0, len(items))
        go.wait(5)
        progress(len(items), len(items))
        return BatchResult(batch="x", written=[path for path, _changes in items])
    monkeypatch.setattr(metadata_ui, "write_batch", fake_write_batch)

    window = open_window()
    window._start_metadata(comic.parent, [comic, second])
    pump(lambda: hasattr(window, "metadata_dialog"), what="el diálogo de la carpeta")
    dialog = window.metadata_dialog
    assert not dialog["write_progress"].get_visible()
    dialog["apply"].emit("clicked")
    pump(lambda: dialog["write_progress"].get_visible(), what="que aparezca la barra de progreso")
    assert dialog["write_progress"].get_fraction() == 0
    go.set()
    pump(lambda: not dialog["window"].get_visible(), what="que termine de escribir")
    settle()


def test_the_uatu_panel_sends_the_cover_with_the_chosen_model_and_asks_every_permission(open_window, comic, tmp_path, monkeypatch):
    fake_opencode(tmp_path, monkeypatch)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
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

    chat.entry.set_text("esto va sin cuota")
    chat.send_button.emit("clicked")
    pump(lambda: chat.entry.get_sensitive(), what="el aviso de cuota")
    assert quota.message() in chat_texts(chat)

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
    mine = Candidate("Alf 001", "Colección", path=Path("/no/existe/Alf 001.cbz"))
    window._show_candidates([fresh, mine])   # lo tuyo sube a la primera fila
    window.results.select_row(window.results.get_row_at_index(1))
    window.results.select_row(window.results.get_row_at_index(0))
    settle()
    assert window.preview.get_visible()
    assert not window.use_ficha.get_visible() and not window.ficha_used.get_visible()
    window._cat_page = "esp/c.html"
    window._cat_draw_ficha("esp/c.html", view, None)
    assert window.use_ficha.get_visible()
    window.results.select_row(window.results.get_row_at_index(1))
    settle()
    assert window.ficha_used.get_visible()

    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    for scale in (1.0, 1.25, 1.75):
        gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
        settle()
        needed = window.preview.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0]
        assert needed <= window.preview.get_size_request()[0], (scale, needed)
    gtk.set_property("gtk-xft-dpi", before)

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
    def portraits():
        return all_of(window.cat_scroll, FixedImage)
    vertical = window_module.Gtk.Orientation.VERTICAL
    assert [p.measure(vertical, -1)[:2] for p in portraits()] == [(200, 200)]
    assert [p.measure(vertical, 900)[:2] for p in portraits()] == [(200, 200)]   # por ancho que sea el panel, no crece

    # al pulsarla, en grande; ocupa 300 puntos de lado aunque tenga más píxeles
    portrait_button = portraits()[0].get_parent()
    assert portrait_button.has_css_class("portrait-open") and portrait_button.get_cursor().get_name() == "zoom-in"
    assert portraits()[0].texture.get_width() == 600
    portrait_button.emit("clicked")
    pump(lambda: window.page_viewer.area.pages, what="la imagen en grande")
    assert window.page_viewer.get_title() == "Aaron Stack"
    window.page_viewer.close()
    gallery = window_module.Gtk.FlowBox()
    window._cat_fill_gallery(gallery, [(portrait.getvalue(), "Otra")])
    (other,) = all_of(gallery, window_module.Gtk.Button)
    assert other.get_cursor().get_name() == "zoom-in"
    other.emit("clicked")
    pump(lambda: window.page_viewer.area.pages, what="la otra, en grande")
    assert window.page_viewer.get_title() == "Otra"
    window.page_viewer.close()

    page = WikiPage("Alf", facts=[("Creado por", "John Byrne"), ("", "Universo"), ("Raza", "Humano")])
    window._cat_draw_article(Article("Alf", "Un artículo.", ""), page, None)
    settle()
    shown = chat_texts(window.cat_scroll)
    assert shown.index("Creado por") < shown.index("John Byrne") < shown.index("Universo") < shown.index("Raza")

    window._show_native(Candidate("Alf", "ComicVine", number="3", year="1988"))
    assert [window.native_values[key].get_text() for key in ("name", "year", "issue")] == ["Alf", "1988", "#3"]
    assert window.native_facts.get_first_child() is None   # sin créditos ni resumen, no hay nada que enseñar

    rich = Candidate("Alf", "ComicVine", number="3", year="1988", publisher="Acme",
                     extra={"Writer": "Jane Writer", "Characters": "Thor, Loki", "Summary": "Un resumen."})
    window._show_native(rich)
    found = chat_texts(window.native_facts)
    assert "Editorial" in found and "Acme" in found
    assert "Guion" in found and "Jane Writer" in found
    assert "Personajes" in found and "Thor, Loki" in found
    assert "Un resumen." in found
    window._close_preview(None)


def test_comicvine_series_without_a_number_offers_its_index_in_natural_order(open_window, monkeypatch):
    window = open_window()
    window.settings.api_key = "clave"

    numbers = ["9", "11", "2", "1", "10"]   # como lo daría la API, sin ordenar bien

    def _issue_list(_self, limit, offset, _sort, **_filters):
        results = [{"id": at, "issue_number": value, "volume": {"name": "Right Series"}}
                   for at, value in enumerate(numbers)]
        return results[offset:offset + limit], len(numbers)

    def issues(_self, _volume_id, number):
        return [{"id": 99, "issue_number": number, "name": "Elegido", "cover_date": "1999-01-01",
                 "volume": {"name": "Right Series"}, "site_detail_url": "http://cv/x", "image": {}}]

    def issue(_self, ident):
        return {"id": ident, "issue_number": "2", "name": "Elegido", "cover_date": "1999-01-01",
                "volume": {"name": "Right Series"}, "site_detail_url": "http://cv/x", "image": {},
                "person_credits": [{"name": "Jane Writer", "role": "writer"}]}

    monkeypatch.setattr(comicvine.ComicVineClient, "_issue_list", _issue_list)
    monkeypatch.setattr(comicvine.ComicVineClient, "issues", issues)
    monkeypatch.setattr(comicvine.ComicVineClient, "issue", issue)

    series = Candidate("Right Series", "ComicVine", extra={"level": "series", "volume_id": "1"})
    window._show_candidates([series])
    window.results.select_row(window.results.get_row_at_index(0))
    settle()

    index_buttons = all_of(window.cat_scroll, window_module.Gtk.Button)
    assert [b.get_label() for b in index_buttons] == ["1", "2", "9", "10", "11"]   # orden natural, no de texto

    index_buttons[1].emit("clicked")   # el «2»: se enseña, pero no se elige todavía
    settle()
    assert window.selected is series and window.use_ficha.get_visible()
    assert window._cv_previewed.extra["Writer"] == "Jane Writer"   # de la ficha completa por identificador

    window.use_ficha.emit("clicked")   # «Usar esta ficha»: ahora sí se elige
    settle()
    assert window.selected.number == "2" and window.selected.title == "Right Series #2"
    window._close_preview(None)


def test_comicvine_series_index_stays_in_order_across_pages(open_window, monkeypatch):
    """issue reportada: con una serie larga (más de una página), el bloque de la segunda página se pintaba
    ordenado por su cuenta pero por debajo del primero sin fundirse con él -ComicVine solo pagina ordenando el
    número como texto, así que cada página, por su cuenta, no trae ni «lo primero que hay» ni «lo siguiente a lo
    último»- y el resultado visible quedaba descuadrado (1, 10, 11…18, 100, 101…, en vez de 1, 2, 3…). Además, con
    esa paginación un número bajo («2») puede no llegar hasta pasar todas las páginas de los que empiezan por «1»:
    las páginas que faltan se piden solas, sin que haga falta pulsar «Cargar más» (MAX_SERIES_AUTOLOAD)."""
    window = open_window()
    window.settings.api_key = "clave"

    # como lo daría ComicVine de verdad: ordenado como texto, no numéricamente; con 120 números la primera
    # «página» (límite 100) alfabético trae el 1, el 10-19, el 100-109... y dejaba fuera el 2-9 y el 20-99
    numbers = [str(n) for n in range(1, 121)]
    numbers.sort()

    def _issue_list(_self, limit, offset, _sort, **_filters):
        results = [{"id": at, "issue_number": value, "volume": {"name": "Right Series"}}
                   for at, value in enumerate(numbers)]
        return results[offset:offset + limit], len(numbers)

    monkeypatch.setattr(comicvine.ComicVineClient, "_issue_list", _issue_list)

    # volume_id propio: «1» lo usa también test_comicvine_series_without_a_number_offers_its_index_in_natural_order,
    # y las páginas se consultan y guardan en caché por (volumen, offset, límite) en settings.COMICVINE_DB,
    # compartida entre pruebas de este fichero
    series = Candidate("Right Series", "ComicVine", extra={"level": "series", "volume_id": "2"})
    window._show_candidates([series])
    window.results.select_row(window.results.get_row_at_index(0))

    def all_numbers() -> list:
        index_buttons = all_of(window.cat_scroll, window_module.Gtk.Button)
        return [b.get_label() for b in index_buttons if b.get_label() and b.get_label().isdigit()]
    # encadenado solo, sin pulsar nada: threading.active_count() puede pasar por 1 un instante entre que acaba un
    # hilo y empieza el siguiente (settle() lo daría por terminado antes de tiempo), así que se espera al resultado
    # final de verdad, no a que no haya hilos
    pump(lambda: len(all_numbers()) == 120, timeout=10, what="que se autocarguen las páginas que faltan")
    settle()
    assert all_numbers() == [str(n) for n in range(1, 121)]   # fundido en un único orden, no en bloques por página
    window._close_preview(None)


def test_comicvine_series_keeps_cargar_mas_past_the_autoload_cap(open_window, monkeypatch):
    """Con una serie que supera MAX_SERIES_AUTOLOAD no se piden las páginas solas: sigue haciendo falta pulsar
    «Cargar más», para no lanzar cientos de peticiones seguidas por una franquicia mal elegida."""
    window = open_window()
    window.settings.api_key = "clave"
    total = MAX_SERIES_AUTOLOAD + 50
    numbers = [str(n) for n in range(1, total + 1)]

    def _issue_list(_self, limit, offset, _sort, **_filters):
        results = [{"id": at, "issue_number": value, "volume": {"name": "Huge Series"}}
                   for at, value in enumerate(numbers)]
        return results[offset:offset + limit], len(numbers)

    monkeypatch.setattr(comicvine.ComicVineClient, "_issue_list", _issue_list)
    series = Candidate("Huge Series", "ComicVine", extra={"level": "series", "volume_id": "3"})
    window._show_candidates([series])
    window.results.select_row(window.results.get_row_at_index(0))

    def more_button():
        return [b for b in all_of(window.cat_scroll, window_module.Gtk.Button)
                if (b.get_label() or "").startswith("Cargar más")]
    # el rótulo lleva la cuenta («Cargar más (100 de 1050)»): no es exacto, por eso no se usa buttons()
    pump(more_button, timeout=10, what="el botón «Cargar más»")
    settle()
    assert more_button()   # no se autocarga: sigue esperando el clic
    window._close_preview(None)


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 1.75])
def test_any_character_you_have_can_be_found_without_a_comic(open_window, tmp_path, monkeypatch, scale):
    book = tmp_path / "MU4.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    monkeypatch.setattr(rpg, "page_image", lambda path, page, _upright=False: make_cover(page + 1, (600, 800)))
    monkeypatch.setattr(rpgrecord, "read", lambda _path, _pages, **_more: rpgrecord.Record())
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    horizontal = window_module.Gtk.Orientation.HORIZONTAL
    try:
        window = open_window()
        window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                         [handbook.Entry("PUNISHER", [3, 4]), handbook.Entry("THOR", [5, 6])]))
        assert window.characters_button.get_tooltip_text().startswith("Personajes\n")   # siempre solo el icono
        window.characters_button.emit("clicked")
        settle()
        assert window.preview_stack.get_visible_child_name() == "characters"
        assert window.characters_button.get_icon_name()
        assert window.preview.measure(horizontal, -1)[0] <= window.preview.get_size_request()[0]
        window.characters_entry.set_text("punish")
        pump(lambda: window.characters_results.get_first_child() is not None and "Punisher" in chat_texts(
            window.characters_results), what="los resultados")
        shown = chat_texts(window.characters_results)
        assert "Thor" not in shown and "Buscar «punish» en Wikipedia" in shown
        assert len(buttons(window.characters_results, "Descargar los personajes de Universo Marvel")) == 1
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
        assert [image.get_tooltip_text() for image in images(row)] == ["Rol"]
        row.emit("clicked")
        pump(lambda: len(pictures(window.cat_scroll)) >= 1, what="la miniatura del libro")
        settle()
        assert window.cat_sources.get_visible() and window.cat_back.get_tooltip_text() == (
            "Volver al buscador de personajes")
        window.cat_back.emit("clicked")
        settle()
        assert window.preview_stack.get_visible_child_name() == "characters"
        assert window.characters_entry.get_text() == "punish"
        window._close_preview(None)
        assert window.source_file is None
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
        open_folds(view)
        pump(lambda: view.chart.get_width() > 0, what="que se dibuje el gráfico")
        settle()
        assert view.chart.steps == [6, 5, 11, 6, 4, 4, None] and view.chart.rings == 11   # lo que falta, no es un cero
        assert "Voluntad ?" in view.chart.get_tooltip_text()
        shown = chat_texts(view)
        assert {"Excelente · EX 20", "No se ha podido leer", "Datos personales", "Ana"} <= set(shown)
        assert "2 · Endeble\nFE 2" not in shown   # la escala no está en la ficha: no empuja la tabla
        icon_buttons(view, "Escala de valores")[0].emit("clicked")
        settle()
        help_window = window.scale_window
        assert help_window.get_visible() and help_window.get_title() == "Escala de valores"
        popover = [label.get_text() for label in labels(help_window.content)]
        assert not any(label.get_selectable() for label in labels(help_window.content))   # nada sale ya marcado
        assert ("Hay 18 niveles. El gráfico dibuja 11 anillos, del 1 en el centro hacia fuera, y se amplía solo si el "
                "personaje llega más lejos de «Sobrenatural».") in popover
        # el nombre en inglés ya no sale en la celda (issue #45): al pasar el ratón, si hace falta
        assert "2 · Endeble\nFE 2" in popover and "11 · Sobrenatural\nUN 100" in popover
        feeble = next(label for label in labels(help_window.content) if label.get_text() == "2 · Endeble\nFE 2")
        assert feeble.get_tooltip_text() == "Feeble"
        assert "17 · Cósmico 5000\nCL5000" in popover   # la leyenda no se corta donde llega el personaje
        assert {"Escala corriente", "Escala Divina", "Escala cósmica"} <= set(popover)
        assert "Cómo se calculan la salud y el karma" in popover
        sums = [text for text in popover if text.startswith(("Lucha", "Razón"))]
        assert len(sums) == 2 and "Resistencia" in sums[0] and "Voluntad" in sums[1]
        assert "En esta ficha:" in sums[0] and "En esta ficha:" not in sums[1]   # al karma le falta una cifra
        rich = next(label.get_label() for label in labels(help_window.content) if label.get_text() == sums[0])
        # ya no salen las siglas en inglés entre paréntesis (issue #45)
        assert "<b>Lucha</b>" in rich and "<b>Resistencia</b>" in rich and "(F)" not in rich and "(E)" not in rich
        number = sums[0].split("En esta ficha: ")[1].split(" ")[0]
        assert f"En esta ficha: <b>{number}</b> + " in rich   # y los sumandos de la cuenta, destacados
        assert "Lo normal en una persona adulta." in popover
        icon_buttons(view, "Escala de valores")[0].emit("clicked")   # otra pulsación no apila ventanas
        settle()
        assert not help_window.get_visible() and window.scale_window.get_visible()
        window.scale_window.close()
        classes = {label.get_text(): [c for c in label.get_css_classes() if c.startswith("rank-")]
                   for label in labels(view)}
        assert classes["Excelente · EX 20"] == ["rank-6"]   # cada valor, del color de su nivel
        assert classes["No se ha podido leer"] == []        # y sin color lo que no se sabe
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
        assert view.chart.rings == 15 and view.chart.steps == [15] * 7   # lo que pasa de «Sobrenatural» abre anillos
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
        assert "a tester" in chat_texts(view)
        buttons(view, "🇪🇸")[0].emit("clicked")
        settle()
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


def test_the_role_playing_tab_shows_your_pages_and_remembers_a_choice(open_window, tmp_path, monkeypatch):
    lines = ["STATISTICS", *(f"{letter} EX(20)" for letter in "FASERIP"), "Health: 80", "Karma: 60", "BACKGROUND",
             "Real Name: Alguien"]
    monkeypatch.setattr(rpgrecord, "read", lambda _path, _pages, **_more: rpgrecord.parse(lines))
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
    pump(lambda: len(pictures(window.cat_scroll)) == 1, what="la miniatura del libro")
    settle()
    assert asked == [215] and [b.get_tooltip_text() for b in window.version_buttons] == ["MU4 Gamer's Handbook"]
    assert "PDF · 2 págs." in chat_texts(window.cat_scroll) and "Sin imagen" in chat_texts(window.cat_scroll)
    pump(lambda: window._rpg_view is not None and window._rpg_view.get_parent() is not None, what="las tablas")
    settle()
    top = lambda widget: widget.compute_bounds(window.cat_scroll.get_child())[1].get_y()
    assert all(top(page) < top(window._rpg_view) for page in pictures(window.cat_scroll))   # las páginas, arriba
    pump(lambda: "Características" in chat_texts(window.cat_scroll), what="la ficha en tablas")
    open_folds(window._rpg_view)
    shown = chat_texts(window.cat_scroll)
    assert {"Lucha", "Excelente · EX 20", "✓ Las sumas de salud y karma cuadran.", "Nombre real"} <= set(shown)
    assert all(p.measure(window_module.Gtk.Orientation.VERTICAL, -1)[0] > 100 for p in pictures(window.cat_scroll))
    assert window.cat_credits["Juego de rol"].get_visible() and not window.cat_credits["Handbook"].get_visible()
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: asked.append(page) or make_cover(
        page, (900, 1300)))
    window.rpg_media[0].pdf_button.emit("clicked")   # la miniatura abre todas las páginas en grande
    pump(lambda: window.page_viewer.area.pages and not window.page_viewer.area.opening, what="las páginas")
    assert len(window.page_viewer.area.pages) == 2 and asked[-2:] == [215, 216]
    window.page_viewer.close()
    window._cat_show_rpg()   # la próxima vez ya sale sola
    pump(lambda: len(pictures(window.cat_scroll)) == 1, what="la ficha recordada")
    # con otro libro más: una fila de versiones, de la más antigua a la más reciente, y se ve una cada vez
    update = tmp_path / "MU5 TSR6887 GHotMU 1989 Update.pdf"
    update.write_bytes(b"%PDF")
    again = update.stat()
    window._rpg_read(handbook.Volume(str(update), again.st_size, again.st_mtime,
                                     [handbook.Entry("WONDER MAN", [7, 8])]))
    window._cat_show_rpg()
    shown = lambda: [button.label_widget.get_text() for button in window.version_buttons]
    assert shown()[0] == "1989 · Update" and len(shown()) == 2 and len(window.rpg_media) == 1
    assert window.version_buttons[0].get_active()
    window.version_buttons[1].set_active(True)
    pump(lambda: window.version_buttons[1].get_active() and window.rpg_media[0].path == str(book), what="la otra versión")
    window._cat_show_rpg()   # y se recuerda la que miras
    assert window.version_buttons[1].get_active()
    pump(lambda: window._rpg_view.get_root() is window and window.rpg_media[0].get_width() > 0, what="la cabecera")
    from gnometeca.ui.recordlayout import RecordLayout
    top = window.rpg_media[0].get_ancestor(RecordLayout)
    assert top.mode == "narrow"                             # panel estrecho: una cosa debajo de otra
    window.expand_button.set_active(True)
    pump(lambda: top.mode == "wide", what="las dos columnas a todo el ancho")
    window.expand_button.set_active(False)
    assert window._rpg_view.top.get_ancestor(RecordLayout) is top   # los selectores, junto a la imagen
    window.version_entry.set_text("El libro azul")
    window.version_entry.emit("activate")
    pump(lambda: shown()[1] == "El libro azul", what="el rótulo nuevo")
    assert settings.Settings.load().version_labels == {book.name: "El libro azul"}
    needed = window.preview.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0]
    assert needed <= window.preview.get_size_request()[0], needed
    window._remove_rpg(str(update))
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
        window._show_candidates([Candidate("Thor 003", "Colección", path=files[1])])
        window.results.select_row(window.results.get_row_at_index(0))
        pump(lambda: bool(getattr(window, "local_numbers", {})), what="la serie")
        settle()
        assert window.preview_stack.get_visible_child_name() == "local" and not window.use_ficha.get_visible()
        shown = chat_texts(window.local_box)
        assert "Tu serie · 3 de 49" in shown and "Thor 003.cbz" in shown
        assert any("Faltan: 2, 4-39, 41-49" in text for text in shown)
        assert any(text.startswith("✓ Sí (faltan: Año") for text in shown)
        assert any(text.startswith("CBZ · 1 página") for text in shown)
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


def test_series_summary_turns_green_only_when_numbering_and_metadata_are_both_complete(open_window, tmp_path):
    """«Colección» → Lista: el resumen de una ficha se pone en verde si de verdad no le falta nada -no basta
    con tener todos los números (`status_key == "complete"`): si encima le falta algún metadato (gaps), seguiría
    enseñando su tabla de «Metadatos que faltan» justo debajo de una frase en verde, que contradiría esa tabla."""
    full = ("<Title>t</Title><Summary>s</Summary><Writer>w</Writer><Penciller>p</Penciller>"
            "<Publisher>e</Publisher><Year>2000</Year>")
    for n in range(1, 4):
        folder = tmp_path / "Completa" / f"{n:02d}.cbz"
        folder.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(n)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Series>Completa</Series><Number>{n}</Number>"
                                              f"<Count>3</Count>{full}</ComicInfo>")
    for n in range(1, 4):
        folder = tmp_path / "ConHueco" / f"{n:02d}.cbz"
        folder.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(n)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Series>ConHueco</Series><Number>{n}</Number>"
                                              "<Count>3</Count></ComicInfo>")
    for n in (1, 3):
        folder = tmp_path / "ConFaltan" / f"{n:02d}.cbz"
        folder.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(n)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Series>ConFaltan</Series><Number>{n}</Number>"
                                              f"<Count>3</Count>{full}</ComicInfo>")
    Library(settings.LIBRARY_DB).index([tmp_path], lambda *_args: None, threading.Event())

    window = open_window()
    window._refresh_series()
    settle()

    summaries = {}
    card = window.series_list.get_first_child()
    while card is not None:
        holder = card.get_first_child()
        body = holder.get_next_sibling()
        header = body.get_first_child()
        name = header.get_first_child()
        summaries[name.get_text()] = header.get_next_sibling()
        card = card.get_next_sibling()

    assert summaries["Completa"].has_css_class("success")
    assert not summaries["ConHueco"].has_css_class("success")
    # «dim-label» pone la letra pequeña («label.dim-label» en constants.py); si «warning»/«success» la sustituyen
    # en vez de sumarse, la frase deja de tener letra pequeña justo cuando hay algo que avisar (p. ej. «faltan…»)
    assert summaries["Completa"].has_css_class("dim-label")
    assert summaries["ConHueco"].has_css_class("dim-label")
    assert summaries["ConFaltan"].has_css_class("dim-label") and summaries["ConFaltan"].has_css_class("warning")
    # la clase sola no basta: GTK sin libadwaita no colorea «success»/«warning» de serie (solo «error»), hace falta
    # la regla de constants.py -sin ella esto seguía dando el mismo gris que «ConHueco», aunque la clase sí estuviera-
    complete_color = summaries["Completa"].get_color()
    plain_color = summaries["ConHueco"].get_color()
    warning_color = summaries["ConFaltan"].get_color()
    assert (complete_color.red, complete_color.green, complete_color.blue) != (
        plain_color.red, plain_color.green, plain_color.blue)
    assert (warning_color.red, warning_color.green, warning_color.blue) != (
        plain_color.red, plain_color.green, plain_color.blue)


def test_the_complete_collections_filter_keeps_only_series_without_gaps_or_missing_metadata(open_window, tmp_path):
    """Filtro «Completas» de Colección → Lista: la misma condición que pinta en verde (sin huecos de
    numeración y sin ningún metadato por rellenar), pero como filtro, no solo como color."""
    full = ("<Title>t</Title><Summary>s</Summary><Writer>w</Writer><Penciller>p</Penciller>"
            "<Publisher>e</Publisher><Year>2000</Year>")
    for n in range(1, 4):
        folder = tmp_path / "Completa" / f"{n:02d}.cbz"
        folder.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(n)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Series>Completa</Series><Number>{n}</Number>"
                                              f"<Count>3</Count>{full}</ComicInfo>")
    for n in range(1, 4):
        folder = tmp_path / "ConHueco" / f"{n:02d}.cbz"
        folder.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(n)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Series>ConHueco</Series><Number>{n}</Number>"
                                              "<Count>3</Count></ComicInfo>")
    for n in (1, 3):
        folder = tmp_path / "ConFaltan" / f"{n:02d}.cbz"
        folder.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(n)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Series>ConFaltan</Series><Number>{n}</Number>"
                                              f"<Count>3</Count>{full}</ComicInfo>")
    Library(settings.LIBRARY_DB).index([tmp_path], lambda *_args: None, threading.Event())

    window = open_window()
    window._refresh_series()
    settle()

    def shown_names():
        names = []
        card = window.series_list.get_first_child()
        while card is not None:
            holder = card.get_first_child()
            body = holder.get_next_sibling()
            header = body.get_first_child()
            names.append(header.get_first_child().get_text())
            card = card.get_next_sibling()
        return set(names)

    assert shown_names() == {"Completa", "ConHueco", "ConFaltan"}   # «Todas», el filtro por defecto
    window.series_filter.set_selected(SERIES_FILTERS.index("Completas"))
    settle()
    assert shown_names() == {"Completa"}


def test_the_collection_metadata_button_is_enabled_only_for_a_resolved_issue_level_candidate(open_window, comic):
    window = open_window()
    load(window, comic)
    assert not window.collection_button.get_sensitive()   # nada elegido todavía

    window._show_candidates([Candidate("Alf", "ComicVine", extra={"level": "series", "volume_id": "1"})])
    window.results.select_row(window.results.get_row_at_index(0))
    settle()
    assert not window.collection_button.get_sensitive()   # de serie, sin número: no sirve para emparejar

    window._show_candidates([Candidate("Alf", "ComicVine", number="3", year="1988", extra={"volume_id": "1"})])
    window.results.select_row(window.results.get_row_at_index(0))
    settle()
    assert window.collection_button.get_sensitive()


def test_the_collection_metadata_grid_preselects_high_similarity_pairs_and_writes_only_those_on_accept(
        open_window, tmp_path):
    from gnometeca.collectionfill import Pairing

    window = open_window()
    folder = tmp_path / "Alf"
    folder.mkdir()
    comic1, comic2 = folder / "Alf 01.cbz", folder / "Alf 02.cbz"
    for path in (comic1, comic2):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(1)))
    sure = Candidate("Alf nº 1", "GCD", number="1", year="1970", similarity=0.95, cover=jpeg(make_cover(1)))
    unsure = Candidate("Alf nº 2", "GCD", number="2", year="1970", similarity=0.2, cover=jpeg(make_cover(99)))
    series = Candidate("Alf", "GCD", extra={"level": "series"}, series_id=1)
    resolved = [(Pairing(comic1, "1"), sure), (Pairing(comic2, "2"), unsure)]

    window._fill_collection_loaded(folder, series, [], resolved, [folder / "Alf 03.cbz"])
    settle()
    dialog = window.fill_collection_dialog
    actives = {pairing.number: check.get_active() for pairing, _candidate, check in dialog["checks"]}
    assert actives == {"1": True, "2": False}   # alta similitud ya marcada; baja, a revisar a mano

    dialog["accept"].emit("clicked")
    pump(lambda: not dialog["window"].get_visible(), what="que se escriban los metadatos")
    settle()

    assert read_info(comic1)["Number"] == "1" and "Number" not in read_info(comic2)


def test_the_collection_metadata_grid_shows_a_progress_bar_while_writing(open_window, tmp_path, monkeypatch):
    """Escribir el lote entero puede tardar: una barra con contador, igual que ya pasa al emparejar (issue #63)."""
    from gnometeca import collectionfill
    from gnometeca.collectionfill import Pairing
    from gnometeca.metadata import BatchResult
    from gnometeca.ui import fillcollection

    window = open_window()
    folder = tmp_path / "Alf"
    folder.mkdir()
    comic1 = folder / "Alf 01.cbz"
    with zipfile.ZipFile(comic1, "w") as archive:
        archive.writestr("01.jpg", jpeg(make_cover(1)))
    sure = Candidate("Alf nº 1", "GCD", number="1", year="1970", similarity=0.95, cover=jpeg(make_cover(1)))
    series = Candidate("Alf", "GCD", extra={"level": "series"}, series_id=1)
    resolved = [(Pairing(comic1, "1"), sure)]

    go = threading.Event()

    def fake_write_pairings(chosen, _log, _library, progress=None):
        progress(0, len(chosen))
        go.wait(5)
        progress(len(chosen), len(chosen))
        return BatchResult(batch="x", written=[pairing.path for pairing, _candidate in chosen])
    monkeypatch.setattr(collectionfill, "write_pairings", fake_write_pairings)
    monkeypatch.setattr(fillcollection, "write_pairings", fake_write_pairings)

    window._fill_collection_loaded(folder, series, [], resolved, [])
    settle()
    dialog = window.fill_collection_dialog
    assert not dialog["write_progress"].get_visible()
    dialog["accept"].emit("clicked")
    pump(lambda: dialog["write_progress"].get_visible(), what="que aparezca la barra de progreso")
    assert dialog["write_progress"].get_fraction() == 0
    go.set()
    pump(lambda: not dialog["window"].get_visible(), what="que termine de escribir")
    settle()


def test_a_catalog_error_while_searching_the_series_is_reported_instead_of_crashing_the_thread(
        open_window, tmp_path, monkeypatch):
    from gnometeca.ui import fillcollection
    from gnometeca.universomarvel import UniversoMarvelError

    window = open_window()
    folder = tmp_path / "Alf"
    folder.mkdir()
    for name in ("Alf 01.cbz", "Alf 02.cbz"):
        with zipfile.ZipFile(folder / name, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(1)))
    series = Candidate("Alf", "Universo Marvel", extra={"level": "series"})

    def broken_series_issues(*_a, **_k):
        raise UniversoMarvelError("la web ha cambiado")
    monkeypatch.setattr(fillcollection, "series_issues", broken_series_issues)

    window._start_fill_collection(folder, sorted(folder.iterdir()), series)
    pump(lambda: "la web ha cambiado" in window.status.get_text(), what="que se avise del error sin colgar el hilo")
    settle()
    assert "Alf" in window.status.get_text()


def test_fill_collection_shows_progress_while_checking_each_number(open_window, tmp_path, monkeypatch):
    """Mientras se empareja cada archivo (puede tardar, uno a uno), el estado dice qué número toca y cuántos
    quedan: así se nota que sigue trabajando y no que se ha quedado colgado (no solo la barra pulsante)."""
    from gnometeca import collectionfill
    from gnometeca.ui import fillcollection

    window = open_window()
    folder = tmp_path / "Alf"
    folder.mkdir()
    comic1, comic2 = folder / "Alf 01.cbz", folder / "Alf 02.cbz"
    for path in (comic1, comic2):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(1)))
    series = Candidate("Alf", "GCD", extra={"level": "series"}, series_id=1)
    monkeypatch.setattr(fillcollection, "series_issues",
                       lambda *_a, **_k: [collectionfill.IssueRef("1", 1), collectionfill.IssueRef("2", 2)])
    go = threading.Event()

    def fake_resolve(_series, pairing, *_clients):
        if pairing.number == "1":
            go.wait(5)
        return Candidate(f"Alf nº {pairing.number}", "GCD", number=pairing.number, year="1970")
    monkeypatch.setattr(fillcollection, "resolve_pairing", fake_resolve)

    window._start_fill_collection(folder, sorted(folder.iterdir()), series)
    pump(lambda: "1 de 2" in window.status.get_text(), what="que avise de qué número está comprobando")
    assert "1" in window.status.get_text()
    go.set()
    pump(lambda: getattr(window, "fill_collection_dialog", None) is not None,
        what="que termine de comprobar los dos números")
    settle()


def test_the_pending_wizard_searches_confirms_writes_and_advances_to_the_next_file(open_window, tmp_path,
                                                                                    monkeypatch):
    from gnometeca import collectionfill
    from gnometeca.ui import fillcollection

    window = open_window()
    folder = tmp_path / "Alf"
    folder.mkdir()
    comic1, comic2 = folder / "Alf 03.cbz", folder / "Alf 04.cbz"
    for path in (comic1, comic2):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(1)))
    series = Candidate("Alf", "GCD", extra={"level": "series"}, series_id=1)
    issues = [collectionfill.IssueRef("3", 103), collectionfill.IssueRef("4", 104)]
    found = Candidate("Alf nº 3", "GCD", number="3", year="1970")
    monkeypatch.setattr(fillcollection, "resolve_pairing", lambda *_a, **_k: found)

    window._resolve_pending(series, issues, [comic1, comic2])
    settle()
    dialog = window.resolve_dialog
    assert dialog["number_entry"].get_text() == "3"   # detectado del propio nombre del archivo

    dialog["search"].emit("clicked")
    pump(lambda: dialog["confirm"].get_sensitive(), what="que se resuelva el número buscado")
    settle()

    dialog["confirm"].emit("clicked")
    pump(lambda: dialog["number_entry"].get_text() == "4", what="que avance al siguiente pendiente")
    settle()
    assert read_info(comic1)["Number"] == "3"
    assert dialog["previous"].get_sensitive()   # ya en el segundo pendiente: se puede volver atrás
    assert dialog["skip"].get_sensitive()   # «Confirmar» la deja sin sensibilidad mientras escribe: no se queda así

    dialog["skip"].emit("clicked")   # el segundo se salta: no se escribe nada en él
    pump(lambda: not dialog["window"].get_visible(), what="que se cierre el asistente al terminar los pendientes")
    settle()
    assert "Number" not in read_info(comic2)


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
            button.set_visible(True)   # las cinco, que es lo más ancho
        settle()
        needed = window.preview.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0]
        assert needed <= window.preview.get_size_request()[0], needed
        sources = window._cat_source_buttons   # cada una con su icono; el nombre, al pasar el ratón
        assert [button.get_tooltip_text() for button in sources.values()] == [
            "Universo Marvel", "Wikipedia", "ComicVine", "Manual", "Rol"]
        assert all(isinstance(button.get_child(), window_module.Gtk.Image) for button in sources.values())
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


def test_settings_are_split_in_sections_behind_a_sidebar(open_window):
    window = open_window()
    stack = window.settings_stack
    pages = {name: stack.get_child_by_name(name) for name in ("general", "sources", "assistant", "backup", "credits")}
    assert all(pages.values()) and stack.get_visible_child_name() == "general"
    for name, widgets in (("general", [window.theme_info, window.language_info]),
                          ("sources", [window.key, window.gcd_info, window.marvel_info, window.tebeosfera_info]),
                          ("assistant", [window.persona_name, window.uatu_background, window.prompt_view]),
                          ("backup", [window.backup_entry, window.backup_keep, window.undo_info,
                                      window.metadata_undo_info])):
        assert all(widget.is_ancestor(pages[name]) for widget in widgets), name
    assert {"Comic Vine", "Grand Comics Database (GCD)", "Universo Marvel", "Tebeosfera",
            "Wikipedia"} <= {label.get_text() for label in labels(pages["credits"])}
    assert "Wikipedia" in {label.get_text() for label in labels(pages["sources"])}
    # el dibujo propio del Handbook, en su recuadro y en los créditos, y el tema lo encuentra
    theme = window_module.Gtk.IconTheme.get_for_display(window.get_display())
    assert theme.has_icon("gnometeca-handbook-symbolic")
    for name in ("sources", "credits"):
        assert "gnometeca-handbook-symbolic" in [image.get_icon_name() for image in images(pages[name])], name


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
    shown = {name for name, button in window._cat_source_buttons.items() if button.get_visible()}
    assert shown == {"Wikipedia", "ComicVine"}   # sin libros ni ficha en Universo Marvel, las que siempre están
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
    pump(lambda: len(sheets(window.cat_scroll)) == 2, what="las páginas del libro")
    settle()
    sizes = [(p.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0],
              p.measure(window_module.Gtk.Orientation.VERTICAL, -1)[0]) for p in sheets(window.cat_scroll)]
    assert sizes == [(420, 280), (420, 280)]   # la lámina, girada; las dos con alto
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
    assert buttons(window.cat_scroll, "Editar")   # el original también se corrige, sin entrar en el taller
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
    reset_record(window.cat_scroll)
    settle()
    window._cat_show_handbook()   # la próxima vez ya sale sola, traducida y sin volver a preguntar
    pump(lambda: "JEAN-PAUL" in chat_texts(window.cat_scroll), what="la traducción guardada")
    pump(lambda: len(sheets(window.cat_scroll)) == 2, what="la ficha recordada")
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
    window.translator_list.set_selected(0)
    window.translator_list.set_selected(1)   # con tu asistente en vez de con Google
    assert settings.Settings.load().translator == "assistant"
    window.translator_list.set_selected(0)
    assert settings.Settings.load().translator == "google"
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


def test_workshop_tabs_never_shrink_to_an_ellipsis(open_window):
    from gnometeca.ui.taller import name_tab, tab_label
    label = tab_label("Eternity", 18)
    assert label.get_text() == "Eternity" and label.get_width_chars() == 8
    name_tab(label, "Un nombre larguísimo que no cabe", 18)
    assert label.get_width_chars() == 18 and label.get_tooltip_text().startswith("Un nombre")


def test_the_notebook_hides_its_tabs_while_empty_between_records(open_window):
    """Con el cuaderno sin páginas (entre cerrar una ficha y que llegue la siguiente), GTK pide a su cabecera de
    pestañas un ancho negativo y avisa; se evita ocultándolas mientras no hay nada que mostrar."""
    window = open_window()
    shop = taller.Workshop(window)
    shop.present()
    shop._show(rpgrecord.Record([rpgrecord.Member("A"), rpgrecord.Member("B")]))
    assert shop.book.get_n_pages() == 2 and shop.book.get_show_tabs()
    shop._clear_book()
    assert shop.book.get_n_pages() == 0 and not shop.book.get_show_tabs()
    shop._show(rpgrecord.Record([]))   # una ficha sin personajes se queda sin pestañas, no a medio mostrar
    assert shop.book.get_n_pages() == 0 and not shop.book.get_show_tabs()
    shop._show(rpgrecord.Record([rpgrecord.Member("C")]))
    assert shop.book.get_n_pages() == 1 and shop.book.get_show_tabs()


def test_the_title_field_stays_readable_next_to_the_assistant(open_window):
    window = open_window()

    def title_width() -> int:
        window.query.set_text("Caballero Luna")
        pump(lambda: window.query.get_width() > 0, what="que se dibuje")
        settle()
        return window.query.get_width()

    line = window.query.get_parent().get_parent()   # sus dos grupos: campos y botones
    texts = {label.get_text() for label in labels(line) if label.get_visible()}
    assert not {"Buscar en ComicVine", "Buscar fuera"} & texts   # solo sus iconos
    tips, child = [], line.get_last_child().get_first_child()
    while child is not None:
        tips.append((child.get_tooltip_text() or "").split("\n")[0])
        child = child.get_next_sibling()
    assert {"Buscar en ComicVine", "Buscar fuera"} <= set(tips)   # y el nombre, al pasar el ratón
    window._open_preview("Uatu", "", "assistant", ASSISTANT_WIDTH)
    pump(lambda: window.preview.get_width() > 0, what="el panel")
    settle()
    assert title_width() >= 150, title_width()
    window._close_preview(None)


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


@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_a_comicvine_character_is_chosen_remembered_and_translated_by_section(open_window, monkeypatch, scale):
    for path in (settings.COMICVINE_DB, settings.COMICVINE_CHOICES, settings.COMICVINE_TRANSLATIONS):
        path.unlink(missing_ok=True)
    asked = []

    def search(_self, text):
        asked.append(text)
        return [{"id": 1, "name": "Titania", "publisher": {"name": "Marvel"}, "real_name": "Mary MacPherran",
                 "count_of_issue_appearances": 391},
                {"id": 2, "name": "Lascivious", "publisher": {"name": "Marvel"}, "real_name": "Davida DeVito",
                 "aliases": "Titania", "count_of_issue_appearances": 40},
                {"id": 3, "name": "Titania", "publisher": {"name": "DC Comics"}}]

    def character(_self, ident):
        asked.append(ident)
        return {"id": ident, "name": "Lascivious", "publisher": {"name": "Marvel"}, "real_name": "Davida DeVito",
                "aliases": "Titania\nAn alias that is quite long indeed so that it has to wrap", "deck": "A wrestler.",
                "powers": [{"name": "Super Strength"}], "site_detail_url": "https://comicvine.gamespot.com/x/",
                "description": "<h2>Origin</h2><p>She was born.</p><h2>Powers and Abilities</h2><p>Strong.</p>"}

    sent = []

    def fake_translate(_command, _work, sections, _model):
        sent.append([value for _label, value in sections[0].fields])
        return [handbook.Section("ComicVine", [(label, "ES " + value) for label, value in sections[0].fields])]

    monkeypatch.setattr(comicvine.ComicVineClient, "search_characters", search)
    monkeypatch.setattr(comicvine.ComicVineClient, "character", character)
    monkeypatch.setattr(translate, "translate", fake_translate)
    monkeypatch.setattr(cvpanel, "spanish_interface", lambda: True)
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    horizontal = window_module.Gtk.Orientation.HORIZONTAL

    def shown(window) -> str:
        return " | ".join(chat_texts(window.cat_scroll))

    def fits(window):
        settle()
        needed = window.preview.measure(horizontal, -1)[0]
        assert needed <= window.preview.get_size_request()[0], needed

    try:
        window = open_window()   # sin clave no se consulta nada
        assert settings.Settings().translator == "google"   # de serie, sin necesitar asistente
        window.settings.translator = "google"
        window._open_found_character(charsearch.Found("Titania"), source="ComicVine")
        assert "hace falta tu clave" in shown(window) and not asked
        window.settings.api_key = "clave"
        window._cat_show_source("ComicVine")
        pump(lambda: "Davida DeVito" in shown(window), what="la lista")
        assert "DC Comics" not in shown(window) and asked == ["Titania"]   # hay dudas: no se abre ninguna sola
        fits(window)
        buttons(window.cat_scroll, "Ver otras editoriales")[0].emit("clicked")
        assert "DC Comics" in shown(window)
        row = next(button for button in all_of(window.cat_scroll, window_module.Gtk.Button)
                   if "Davida" in " ".join(chat_texts(button)))
        row.emit("clicked")
        pump(lambda: "A wrestler." in shown(window), what="la ficha")
        fits(window)
        assert not sent   # nada se traduce sin pedirlo
        expanders = all_of(window.cat_scroll, window_module.Gtk.Expander)
        assert [e.get_label_widget().get_text() for e in expanders] == ["Powers and Abilities", "Origin"]
        expanders[1].set_expanded(True)
        settle()
        fits(window)
        assert buttons(window.cat_scroll, "Traducir con Google")
        window.settings.translator = "assistant"
        window._cv_render(window.cv_ficha)
        def translators():
            return buttons(window.cat_scroll, "Traducir con Uatu")   # redondo, como en las demás fichas
        assert len(translators()) == 1   # uno para toda la ficha, no uno por apartado
        translators()[0].emit("clicked")
        pump(lambda: "ES She was born." in shown(window) and not window._cv_jobs, what="la traducción")
        assert sent == [["A wrestler.", "Powers: Super Strength"], ["Powers and Abilities", "Strong."],
                        ["Origin", "She was born."]]
        assert "Traducción automática" in shown(window) and "ES A wrestler." in shown(window)
        chips = [w.get_text() for w in all_of(window.cat_scroll, window_module.Gtk.Label) if w.has_css_class("power-chip")]
        assert chips == ["Super Strength"]   # cada poder, en su ficha y dentro de su familia
        assert [e.get_label_widget().get_text() for e in expanders] == ["ES Powers and Abilities", "ES Origin"]
        assert not translators()
        assert buttons(window.cat_scroll, "Volver a traducir con Uatu")   # y se puede pedir de nuevo
        first, sent[:] = list(sent), []
        buttons(window.cat_scroll, "Volver a traducir con Uatu")[0].emit("clicked")
        pump(lambda: len(sent) == 3 and not window._cv_jobs, what="la traducción repetida")
        assert sent == first
        expanders = all_of(window.cat_scroll, window_module.Gtk.Expander)
        expanders[1].set_expanded(True)
        settle()
        expanders[0].set_expanded(True)   # abierto después: ya sale traducido, sin repetir el título dentro
        fits(window)
        assert shown(window).count("ES Powers and Abilities") <= 2 and "ES Strong." in shown(window)
        original = next(button for button in all_of(window.cat_scroll, window_module.Gtk.ToggleButton)
                        if button.get_tooltip_text() == "Original")
        original.emit("clicked")
        assert "ES She" not in shown(window) and "She was born." in shown(window)
        assert [e.get_label_widget().get_text() for e in expanders] == ["Powers and Abilities", "Origin"]
        reset_record(window.cat_scroll)   # y restablecer olvida la traducción guardada
        settle()
        assert "Traducción automática" not in shown(window) and "A wrestler." in shown(window)
        assert json.loads(settings.COMICVINE_TRANSLATIONS.read_text()) == {}
        # «Detener»: termina la parte en curso, no pide más y la conserva
        settings.COMICVINE_TRANSLATIONS.unlink()
        sent.clear()
        window._cat_show_source("ComicVine")
        pump(lambda: "A wrestler." in shown(window), what="la ficha sin traducir")
        go = threading.Event()

        def slow(*args):
            go.wait(10)
            return fake_translate(*args)
        monkeypatch.setattr(translate, "translate", slow)
        translators()[0].emit("clicked")
        progress = window.cv_progress_label
        assert progress.get_text().endswith("0 de 3 · 0:00"), progress.get_text()
        key = next(iter(window._cv_jobs))
        window._cv_started[key] -= 187   # como si llevara tres minutos: cuenta desde que se pidió
        pump(lambda: "0 de 3 · 3:0" in progress.get_text(), timeout=5, what="que avance el reloj")
        buttons(window.cat_scroll, "Detener")[0].emit("clicked")
        assert window.cv_progress_label.get_text().startswith("Deteniendo…")
        assert "3:0" in window.cv_progress_label.get_text()
        go.set()
        pump(lambda: not window._cv_jobs and "ES A wrestler." in shown(window), what="que se detenga")
        settle()
        assert len(sent) == 1 and len(translators()) == 1 and "aún no se ha traducido" in shown(window)
        asked[:] = asked[:2]
        window._cat_show_source("ComicVine")   # la elección se recuerda: ni lista ni otra consulta
        pump(lambda: "A wrestler." in shown(window), what="la ficha recordada")
        assert asked == ["Titania", 2]
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


def test_a_book_record_is_not_read_again_after_reopening_the_application(open_window, tmp_path, monkeypatch):
    settings.RECORDS_DB.unlink(missing_ok=True)
    book = tmp_path / "MU4.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    reads = []
    monkeypatch.setattr(rpg, "page_image", lambda path, page, _upright=False: make_cover(page + 1, (600, 800)))
    monkeypatch.setattr(rpgrecord, "read", lambda _path, pages, **_more: reads.append(pages) or rpgrecord.Record(
        [rpgrecord.Member("THOR", background=[("Real Name", "Thor Odinson")])]))
    for _session in range(2):
        window = open_window()
        window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                         [handbook.Entry("THOR", [5, 6])]))
        window._open_found_character(charsearch.Found("Thor", rpg=["THOR"]))
        pump(lambda w=window: w._rpg_view is not None, what="la ficha (vista)")
        open_folds(window._rpg_view)
        pump(lambda w=window: "Thor Odinson" in " ".join(chat_texts(w.cat_scroll)), what="la ficha")
        window.destroy()
    assert len(reads) == 1


def test_each_level_of_the_scale_is_painted_with_its_own_colour(open_window):
    """Que la clase esté puesta no basta: otra regla de la hoja de estilo puede taparle el fondo."""
    window = open_window()
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_load += 1
    table = rpgrecordview.scale_table()
    window.cat_scroll.set_child(table)

    def colour(cell):
        paintable = window_module.Gtk.WidgetPaintable.new(cell)
        width, height = cell.get_width(), cell.get_height()
        snapshot = window_module.Gtk.Snapshot()
        paintable.snapshot(snapshot, width, height)
        if (node := snapshot.to_node()) is None:
            return None
        data = window.get_renderer().render_texture(node, None).save_to_png_bytes().get_data()
        return Image.open(io.BytesIO(data)).convert("RGB").getpixel((width - 4, height - 4))

    cells = (table.get_child_at(0, row) for row in range(21))   # los 18 niveles y los tres encabezados de grupo
    keys = [cell for cell in cells if cell is not None and "rank-key" in cell.get_css_classes()]
    assert len(keys) == 18
    values = rpgrecordview._statistics_table(rpgrecord.Statistics(
        [rpgrecord.Stat("MN", 75)] * 7, resources="GD (10)", health=66))
    both = window_module.Gtk.Box(orientation=window_module.Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(None)
    both.append(table)
    both.append(values)
    window.cat_scroll.set_child(both)
    pump(lambda: all(key.get_width() > 0 and colour(key) is not None for key in keys), what="que se pinte la tabla")
    settle()
    expected = ["cfd8dc", "90a4ae", "64b5f6", "4dd0c4", "81c784", "c5e066", "ffe14d", "ffbd45", "fb8c00", "e64a19",
                "b71c1c", "f48fb1", "d81b60", "880e4f", "b39ddb", "7e57c2", "4527a0", "12071f"]
    for key, wanted in zip(keys, expected, strict=True):
        painted = colour(key)
        assert all(abs(got - int(wanted[at:at + 2], 16)) <= 3 for got, at in zip(painted, (0, 2, 4), strict=True)), (
            wanted, painted)
    shown = {values.get_child_at(0, row).get_text(): values.get_child_at(1, row) for row in range(1, 10)
             if values.get_child_at(0, row) is not None}
    for name, wanted in (("Lucha", "e64a19"), ("Recursos", "81c784")):   # Monstruoso y Bueno
        pump(lambda n=name: shown[n].get_width() > 0 and colour(shown[n]) is not None, what="que se pinte el valor")
        painted = colour(shown[name])
        assert all(abs(got - int(wanted[at:at + 2], 16)) <= 3 for got, at in zip(painted, (0, 2, 4), strict=True)), (
            name, painted)
    assert not [c for c in shown["Salud"].get_css_classes() if c.startswith("rank-")]


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.75])
def test_long_suggestions_wrap_instead_of_widening_the_panel(open_window, scale):
    titles = ["Stephen Strange (Universo cinematográfico de Marvel)",
              "Doctor Strange en el multiverso de la locura y otras historias muy largas de contar", "Supercalifragilistico" * 3]
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    horizontal = window_module.Gtk.Orientation.HORIZONTAL

    def fits(window):
        settle()
        needed = window.preview.measure(horizontal, -1)[0]
        assert needed <= window.preview.get_size_request()[0], needed
    try:
        window = open_window()
        window._open_preview("Ficha de personaje", "", "catalog")
        window._cat_character, window._cat_titles = ("Doctor Strange", [], []), []
        window._cat_set_source("Wikipedia")   # las sugerencias de Wikipedia
        window._cat_wikipedia_found("Doctor Strange", Found([], [Article(title, "x", "") for title in titles]))
        fits(window)
        assert all(buttons(window.cat_scroll, title) for title in titles)
        window._cat_character = ("Doctor Strange", [], [CharacterRef(title, "p.html") for title in titles])
        window._cat_choose_character()   # varias fichas en Universo Marvel
        fits(window)
        box = window._cat_character_box()
        window.cat_scroll.set_child(box)
        index = handbook.Handbook(settings.HANDBOOK_INDEX.with_name("sin-indice.json"))
        index.suggest = lambda _text: [title.upper() for title in titles]
        window._name_picker(box, index, "Elige", ["strange"], lambda _name: None)   # y los nombres de tus libros
        fits(window)
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


def test_the_chart_is_painted_in_bands_with_the_colours_of_the_legend(open_window):
    window = open_window()
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_load += 1
    chart = rpgchart.RankChart(rpgrecord.Statistics([rpgrecord.Stat("UN", 100)] * 7), rpgrecordview.ability_names())
    window.cat_scroll.set_child(chart)

    def painted():
        width, height = chart.get_width(), chart.get_height()
        paintable = window_module.Gtk.WidgetPaintable.new(chart)
        snapshot = window_module.Gtk.Snapshot()
        paintable.snapshot(snapshot, width, height)
        if (node := snapshot.to_node()) is None:
            return None
        data = window.get_renderer().render_texture(node, None).save_to_png_bytes().get_data()
        return Image.open(io.BytesIO(data)).convert("RGB"), node.get_bounds()
    pump(lambda: chart.get_width() > 0 and painted() is not None, what="que se pinte el gráfico")
    settle()
    image, bounds = painted()
    width, height = chart.get_width(), chart.get_height()
    center_x, center_y = width / 2, height / 2 + 6
    radius = chart._fitted_radius(width, height, center_x, center_y)   # como en el dibujo
    angle = -math.pi / 2 + math.pi / 7   # entre dos puntas, lejos de los radios y de los rótulos
    for level in range(2, 12):
        far = radius * (level - 0.5) / 11 * math.cos(math.pi / 7)   # en mitad de su franja
        at = (round(center_x + far * math.cos(angle) - bounds.get_x()),
              round(center_y + far * math.sin(angle) - bounds.get_y()))
        got = image.getpixel(at)

        def distance(index, got=got):
            return sum((a - b * 255) ** 2 for a, b in zip(got, rpgchart.level_color(index), strict=True))
        assert min(range(1, 19), key=distance) == level, (level, got)


def test_the_large_window_stacks_the_pages_and_zooms_towards_the_mouse(open_window):
    window = open_window()
    asked = []

    def render(path, page, _upright=False):
        asked.append(page)
        return make_cover(page, (900, 1300))
    window._handbook_large("/libro.pdf", [(3, False), (4, False), (5, False)], 1, "Thor", render)
    viewer = window.page_viewer.area
    shown = window.page_viewer
    pump(lambda: viewer.pages and not viewer.opening, what="las páginas")
    settle()
    assert asked == [3, 4, 5] and len(viewer.pages) == 3
    vertical = viewer.get_vadjustment()
    top = pagelayout.origin(viewer.sizes, viewer.zoom, 1, viewer.get_width())[1]
    assert abs(vertical.get_value() - top) <= 2   # se abre por la que se pulsó
    assert viewer.pages[1].get_height() <= viewer.get_height()   # la que se abre, entera
    viewer.fit()
    pump(lambda: viewer.pages[0].get_width() == viewer.pages[0].shown[0], what="que se ajuste al ancho")
    settle()
    width = viewer.pages[0].get_width()
    assert width <= viewer.get_width()   # ajustada al ancho, y de verdad reducida

    pointer = (viewer.get_width() * 0.7, viewer.get_height() * 0.4)

    def under():
        return pagelayout.locate(viewer.sizes, viewer.zoom, viewer.get_width(),
                                 viewer.get_hadjustment().get_value() + pointer[0],
                                 vertical.get_value() + pointer[1])
    def drawn():
        """Hasta que la ventana ha redibujado las páginas a su tamaño."""
        pump(lambda: viewer.pages[0].get_width() == viewer.pages[0].shown[0], what="que se redibuje")
        settle()
    viewer.zoom_by(2, pointer)   # el primer salto la hace más ancha que la ventana
    drawn()
    before = under()
    viewer.zoom_by(1.3, pointer)
    drawn()
    after = under()
    assert viewer.pages[0].get_width() > width
    assert after[0] == before[0] and abs(after[1] - before[1]) < 0.02 and abs(after[2] - before[2]) < 0.02

    class Wheel:
        def __init__(self, state):
            self.state = state

        def get_current_event_state(self):
            return self.state
    zoom = viewer.zoom
    viewer._pointer = pointer
    # la rueda sola no se toca (la mueve la zona con desplazamiento); con Mayús hace zoom, venga en vertical u horizontal
    assert viewer._wheel(Wheel(window_module.Gdk.ModifierType(0)), 0, -1) is False and viewer.zoom == zoom
    assert viewer._wheel(Wheel(window_module.Gdk.ModifierType.SHIFT_MASK), 0, -1) and viewer.zoom > zoom
    drawn()
    assert viewer._wheel(Wheel(window_module.Gdk.ModifierType.SHIFT_MASK), 1, 0)
    assert abs(viewer.zoom - zoom) < 1e-9
    drawn()
    start = vertical.get_value()
    viewer._drag_begin(window_module.Gtk.GestureDrag(), 100, 100)
    viewer._drag_update(None, 0, -120)   # arrastrar hacia arriba baja
    assert abs(vertical.get_value() - (start + 120)) <= 1
    viewer.fit()
    drawn()
    assert viewer.pages[0].get_width() == width
    shown.close()


def test_the_level_of_each_corner_has_its_colour(open_window):
    window = open_window()
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_load += 1
    levels = ["FE", "PR", "TY", "GD", "EX", "RM"]
    stats = rpgrecord.Statistics([*(rpgrecord.Stat(code, rpgrecord.RANKS[code]) for code in levels), rpgrecord.Stat()])
    chart = rpgchart.RankChart(stats, rpgrecordview.ability_names())
    window.cat_scroll.set_child(chart)

    def painted(widget):
        paintable = window_module.Gtk.WidgetPaintable.new(widget)
        snapshot = window_module.Gtk.Snapshot()
        paintable.snapshot(snapshot, widget.get_width(), widget.get_height())
        if (node := snapshot.to_node()) is None:
            return None
        data = window.get_renderer().render_texture(node, None).save_to_png_bytes().get_data()
        return Image.open(io.BytesIO(data)).convert("RGB"), node.get_bounds()
    pump(lambda: chart.get_width() > 0 and painted(chart) is not None and getattr(chart, "badges", []),
         what="el gráfico")
    settle()
    image, bounds = painted(chart)
    assert chart.badges[6] is None   # lo que no se sabe, sin color
    for step, (x, y, _width, height) in enumerate(chart.badges[:6], 2):   # FE ya no es el nivel 1 (Nulo, issue #45 revisado)
        got = image.getpixel((round(x + 2 - bounds.get_x()), round(y + height / 2 - bounds.get_y())))
        assert all(abs(a - b * 255) <= 4 for a, b in zip(got, rpgchart.level_color(step), strict=True)), (step, got)
    window._close_preview(None)


@pytest.mark.parametrize("scale", [1.0, 1.75])
def test_a_character_with_several_forms_has_a_chart_each_and_two_can_be_compared(open_window, scale):
    settings.RPG_TRANSLATIONS.unlink(missing_ok=True)

    def stats(code, health):
        return rpgrecord.Statistics([rpgrecord.Stat(code, rpgrecord.RANKS[code]) for _n in range(7)], health,
                                    karma=3 * rpgrecord.RANKS[code], resources="GD (10)")
    record = rpgrecord.Record([rpgrecord.Member("THOR", stats("EX", 80), form="Original", others=[
        rpgrecord.Form("Hela-Cursed", stats("TY", 999)), rpgrecord.Form("Alternate Future", stats("UN", 400))])])
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    try:
        window = open_window()
        window._open_preview("Ficha de personaje", "", "catalog")
        window._cat_load += 1
        holder = window_module.Gtk.Box(orientation=window_module.Gtk.Orientation.VERTICAL)
        window.cat_scroll.set_child(holder)
        window._rpg_record(window._cat_load, holder, record, "MU7.pdf:109")
        view = window._rpg_view

        def fits():
            settle()
            needed = window.preview.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0]
            assert needed <= window.preview.get_size_request()[0], needed
        fits()
        assert view.chart.steps == [6] * 7 and not view.chart.versus
        assert "Excelente · EX 20" in chat_texts(view)
        view.form_picker.set_selected(1)
        pump(lambda: view.chart.steps == [4] * 7, what="el gráfico de la otra forma")
        assert "Típico · TY 6" in chat_texts(view) and any(t.startswith("Revisar") for t in chat_texts(view))
        view.versus_picker.set_selected(2)   # las demás: «Original» y «Alternate Future»
        pump(lambda: view.chart.versus == [11] * 7, what="la comparación")
        fits()
        shown = chat_texts(view)
        assert "Típico · TY 6" in shown and "+7 CS  Sobrenatural · UN 100 " in shown and "Bueno · GD 10" in shown
        assert "999" in shown and "-599 400" in shown
        assert any("«Hela-Cursed»; en línea discontinua (┄), «Alternate Future»" in t for t in shown)
        view.form_picker.set_selected(0)
        pump(lambda: view.chart.steps == [6] * 7, what="volver a la primera")
        view.form_picker.set_selected(2)   # la que se comparaba pasa a verse: ya no se compara consigo misma
        pump(lambda: view.chart.steps == [11] * 7 and not view.chart.versus, what="sin comparación")
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


def test_a_landscape_plate_opens_in_a_window_of_its_shape(open_window, monkeypatch):
    window = open_window()
    monkeypatch.setattr(window_module.Window, "_screen_room", lambda _self: (1200, 800))
    window._handbook_large("/libro.cbz", [(0, True)], 0, "Thor", lambda *_args: make_cover(1, (1600, 1000)))
    viewer = window.page_viewer
    pump(lambda: viewer.area.pages and not viewer.area.opening, what="la lámina")
    settle()
    page, view = viewer.area.pages[0], viewer.area
    assert viewer.wanted[0] > viewer.wanted[1]
    assert page.get_height() <= view.get_height() and view.get_height() - page.get_height() <= 40   # sin media vacía
    viewer.close()


def test_translating_a_record_does_not_move_the_scroll(open_window, monkeypatch):
    settings.RPG_TRANSLATIONS.unlink(missing_ok=True)
    go = threading.Event()

    def fake(_command, _work, sections, _model):
        go.wait(5)
        return [handbook.Section(s.title, [(label, "ES " + value) for label, value in s.fields]) for s in sections]
    monkeypatch.setattr(translate, "translate", fake)
    monkeypatch.setattr(rpgrecordview, "spanish_interface", lambda: True)
    stats = rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, 80, 60)
    record = rpgrecord.Record([rpgrecord.Member("THOR", stats, [("Real Name", "A long name " * 8)], {
        "powers": [(f"P{number}", "Words of power. " * 12) for number in range(8)]})])
    window = open_window()
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_load += 1
    holder = window_module.Gtk.Box(orientation=window_module.Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    window.cat_scroll.get_child().set_vscroll_policy(window_module.Gtk.ScrollablePolicy.NATURAL)
    window._rpg_record(window._cat_load, holder, record, "x:1")
    view = window._rpg_view
    open_folds(view)
    scrolled = window.cat_scroll.get_vadjustment()

    def calm():
        for _turn in range(5):
            settle()
            time.sleep(0.06)
    calm()
    view.translate_button.grab_focus()   # como al pulsarlo con el ratón: la lista se desplaza hasta él
    calm()
    # a mitad del recorrido: ni depende de lo que mida la ficha ni del tope inferior, que se mueve si la ficha se encoge
    scrolled.set_value((scrolled.get_upper() - scrolled.get_page_size()) / 2)
    calm()
    before = scrolled.get_value()
    assert before > 100, before
    view.translate_button.emit("clicked")
    calm()
    assert abs(scrolled.get_value() - before) <= 5, (before, scrolled.get_value())
    go.set()
    pump(lambda: "ES Words of power." in " ".join(chat_texts(view)), what="la traducción")
    calm()
    assert abs(scrolled.get_value() - before) <= 5, (before, scrolled.get_value())
    original = next(button for button in all_of(view, window_module.Gtk.ToggleButton)
                    if button.get_tooltip_text() == "Original")
    original.grab_focus()
    calm()
    before = scrolled.get_value()
    original.emit("clicked")   # tampoco con las banderas
    calm()
    assert abs(scrolled.get_value() - before) <= 5, (before, scrolled.get_value())
    window._close_preview(None)


def test_the_workshop_corrects_a_record_that_the_application_then_shows(open_window, app, tmp_path, monkeypatch):
    for path in (settings.RECORDS_DB, settings.RPG_TRANSLATIONS):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU4.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [
        handbook.Entry("THOR", [5, 6]), handbook.Entry("LOKI", [7]), handbook.Entry("ODIN", [8])]))
    readings = {5: rpgrecord.Record([  # no se puede mostrar: el primero sin nombre
        rpgrecord.Member("", rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, 80, 60), [("Real Name", "Thor")],
                         {"history": [("", "Born in a cave.")]}),
        rpgrecord.Member("BETA RAY THOR", rpgrecord.Statistics([rpgrecord.Stat("TY", 6, True)] * 7, None, None,
                                                                unsummable=True))]),
        7: rpgrecord.Record([rpgrecord.Member("LOKI", background=[("Group Affiliation", "None")])]),
        8: rpgrecord.Record()}
    monkeypatch.setattr(rpgrecord, "read", lambda _path, pages, **_more: readings[pages[0]])
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    for stale in settings.RPG_INDEX.parent.glob("rpg.json.*"):
        stale.unlink()
    shop = taller.Workshop(window)
    shop.present()

    def opened(number):
        shop.open_entry(number)
        pump(lambda: shop.current == number and shop.baseline is not None and shop.pages.pages
             and not shop.pages.opening, what="la ficha en el taller")
        settle()
    assert len(shop.entries) == 3 and shop.rows.get_row_at_index(2) is not None
    opened(0)
    assert shop.book.get_n_pages() == 2 and not shop.dirty and len(shop.pages.pages) == 2
    assert shop.collect() == readings[5]   # sin tocar nada, igual que se leyó
    shop.editors[0].name.set_text("THOR")
    shop.editors[0].forms[0].abilities[0].set_text("zz")
    assert not shop.save(reviewed=False) and '"record"' not in settings.RPG_INDEX.read_text()   # algo no se entiende
    shop.editors[0].forms[0].abilities[0].set_text("un")
    shop.editors[0].forms[0].fields["health"].set_text("160")
    assert "Salud 160 ✓" in shop.editors[0].forms[0].report.get_text()
    shop.add_form(0)
    settle()
    shop.editors[0].forms[1].name.set_text("Hela-Cursed")
    shop.editors[0].forms[1].abilities[2].set_text("am")
    shop.copy_block(0, "history", 0, 1)
    settle()
    assert shop.collect().members[1].texts["history"] == [("", "Born in a cave.")]
    assert shop.collect().members[0].texts["history"] == [("", "Born in a cave.")]   # se queda también en el origen
    shop.add_member()
    settle()
    assert shop.book.get_n_pages() == 3
    shop.remove_member()
    settle()
    assert shop.dirty
    shop.open_entry(1)   # no se va sin preguntar
    assert shop.current == 0 and shop.unsaved.get_visible()
    shop._stay()
    assert shop.current == 0 and shop.dirty
    assert shop.save(reviewed=True, advance=True)
    pump(lambda: shop.current == 1 and shop.baseline is not None, what="la siguiente")
    assert shop.row_labels[0][0].get_text() == "✓" and "1 revisadas" in shop.progress.get_text()
    assert shop.collect().members[0].background == readings[7].members[0].background and not shop.dirty
    assert shop.editors[0].background_es["Group Affiliation"].text == "Ninguno"   # lo que se repite, ya en español
    opened(2)
    assert shop.book.get_n_pages() == 1   # sin nada leído, un personaje en blanco que rellenar
    opened(0)
    saved = shop.collect()
    assert saved.members[0].name == "THOR" and [f.name for f in saved.members[0].forms] == ["", "Hela-Cursed"]
    assert saved.members[0].statistics.abilities[0] == rpgrecord.Stat("UN", 100)
    assert not any(stat.deduced for stat in saved.members[1].statistics.abilities)   # revisada: ya sin «*»
    assert [(s.rank, s.number) for s in saved.members[1].statistics.abilities] == [("TY", 6)] * 7

    # y Gnometeca la enseña corregida
    monkeypatch.setattr(rpg, "page_image", lambda _path, page, _upright=False: make_cover(page, (600, 800)))
    window._open_found_character(charsearch.Found("Thor", rpg=["THOR"]))
    pump(lambda: "Ficha revisada y corregida a mano." in chat_texts(window.cat_scroll), what="la corregida")
    assert window._rpg_view.chart.steps[0] == 11 and window._rpg_view.ident.endswith(":fixed")

    shop.export(settings.RPG_INDEX)
    assert "Elige otro sitio" in shop.status.get_text()
    shop.export(tmp_path / "para-un-amigo.json")
    clean = tmp_path / "limpio.json"
    clean.write_text(settings.RPG_INDEX.with_name("rpg.json.antes-del-taller").read_text())
    settings.RPG_INDEX.write_text(clean.read_text())
    again = taller.Workshop(window)
    again.import_file(tmp_path / "para-un-amigo.json")
    assert "1 nuevas" in again.status.get_text() and again.row_labels[0][0].get_text() == "✓"
    again.destroy()
    shop.revert()
    pump(lambda: shop.baseline is not None, what="volver a lo leído")
    assert '"record"' not in settings.RPG_INDEX.read_text() and shop.collect() == readings[5]
    shop.destroy()
    window._close_preview(None)


def test_a_plain_save_in_the_workshop_keeps_the_deduced_mark(open_window, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU4.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [5])]))
    stats = rpgrecord.Statistics([rpgrecord.Stat("TY", 6, True)] * 7, 24, 18)
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", stats, texts={"powers": [("Flight", "He flies.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.editors[0].name.set_text("Thor")
    shop.edit_block(0, "powers", 0)   # con cambios sin guardar, primero se guarda
    assert shop.block_window is None and "Guarda la ficha" in shop.status.get_text()
    assert shop.save(reviewed=False)
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Flight"].emit("clicked")
    settle()
    form.element_fields["damage"].set_text("5")
    form.keep_element.emit("clicked")
    settle()
    form.block_buttons["Powers/Flight"].emit("clicked")
    settle()
    form.element_fields["damage"].set_text("7")
    form.keep_element.emit("clicked")
    settle()
    ups = [b for b in all_of(form, Gtk.Button) if b.get_tooltip_text() == "Subir este elemento"]
    assert [b.get_sensitive() for b in ups] == [False, True]
    ups[1].emit("clicked")
    settle()
    assert [element.damage for element in form.elements.load(0)] == ["7", "5"]
    from PIL import Image

    from gnometeca import boosts, rpgimages
    Image.new("RGB", (30, 20), "red").save(tmp_path / "v.png")
    only = boosts.Element("Flight", image=rpgimages.add(form.elements.index, tmp_path / "v.png"), block="Powers/Flight")
    kept = form.elements.load(0)
    form.elements.save(0, [only, *kept])
    form.redraw()
    settle()
    assert "Imagen" in chat_texts(form)   # una imagen suelta también dice qué es lo que se mueve
    form.elements.save(0, kept)
    form.redraw()
    settle()
    shop.block_window.close()
    settle()
    assert shop.editors[0].block_buttons["powers", 0].get_label() == "Detalles ✓"
    shop.add_block(0, "powers")   # un bloque nuevo se puede subir a su sitio, y lo añadido sigue a su poder
    settle()
    shop.editors[0].texts["powers"][1][0].set_text("Revolver")
    assert not shop.editors[0].block_arrows["powers", 1, 1].get_sensitive()
    shop.editors[0].block_arrows["powers", 1, -1].emit("clicked")
    settle()
    assert [title for title, _text in shop.collect().members[0].texts["powers"]] == ["Revolver", "Flight"]
    assert shop.editors[0].block_buttons["powers", 1].get_label() == "Detalles ✓"
    shop.remove_block(0, "powers", 0)
    settle()
    shop.editors[0].texts["powers"][0][0].set_text("Vuelo")   # cambiar el título no le quita lo añadido
    assert shop.save(reviewed=False)
    from gnometeca import rpgfixes
    assert rpgfixes.Fixes(settings.RPG_INDEX).elements(str(book), [5], 0)[0].block == "Powers/Vuelo"
    shop.editors[0].name.set_text("Thor Odinson")
    assert shop.save(reviewed=False) and shop.collect().members[0].statistics.abilities[0].deduced
    assert shop.save(reviewed=True) and not shop.dirty
    settle()
    assert not shop.collect().members[0].statistics.abilities[0].deduced and not shop.dirty
    shop.destroy()
    window._close_preview(None)


def test_your_elements_boost_the_record_by_situation(open_window, tmp_path, accept_resets, monkeypatch):
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    numbers = [("RM", 30), ("EX", 20), ("EX", 20), ("EX", 20), ("GD", 10), ("EX", 20), ("RM", 30)]
    stats = rpgrecord.Statistics([rpgrecord.Stat(rank, number) for rank, number in numbers], 90, 60)
    member = rpgrecord.Member("MOON KNIGHT", stats, texts={
        "powers": [("", "He has these."), ("Lunar Strength", "Under the moon, Fighting and Strength rise +1CS. Range 3.")]})
    window = open_window()
    book = tmp_path / "MU4.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                     [handbook.Entry("MOON KNIGHT", [9])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([member]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_load += 1
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    store = ElementStore(settings.RPG_INDEX, str(book), [9], "MOON KNIGHT")
    view = RecordView(window, rpgrecord.Record([member]), "MU4.pdf:9", elements=store)
    holder.append(view)
    settle()
    assert "Equipamiento" not in chat_texts(view)
    # toda la edición pasa por el Taller: la ficha solo muestra, traduce y maqueta
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.add_block(0, "talents")   # el personaje no trae talentos: se añaden como cualquier otro bloque
    settle()
    shop.editors[0].texts["talents"][0][0].set_text("Rastreo")
    shop.editors[0].texts["talents"][0][1].get_buffer().set_text("Sigue cualquier rastro.")
    settle()
    shop.add_block(0, "talents")
    settle()
    shop.editors[0].texts["talents"][1][0].set_text("Sigilo")
    shop.editors[0].texts["talents"][1][1].get_buffer().set_text("No se le oye.")
    settle()
    assert [title for title, _text in shop.collect().members[0].texts["talents"]] == ["Rastreo", "Sigilo"]
    assert not any(b.get_tooltip_text() == "Subir este elemento" for b in all_of(view, Gtk.Button))   # nunca en la ficha
    shop.remove_block(0, "talents", 1)
    settle()
    shop.remove_block(0, "talents", 0)
    settle()
    assert shop.editors[0].texts["talents"] == []
    shop.edit_block(0, "powers", 1)   # un poder siempre lleva un bloque detrás: «Lunar Strength», índice 1
    settle()
    form = shop.block_elements
    assert "Powers/Lunar Strength" in form.block_buttons   # el párrafo sin título no lleva «+»
    form.block_buttons["Powers/Lunar Strength"].emit("clicked")
    settle()
    assert form.editor_notebook.get_current_page() == form._editor_pages["general"]   # plegado hasta que lo pidas
    form.keep_element.emit("clicked")   # sin nada que añadir no se guarda, y abre «Datos»
    assert (form.elements.load(0) == [] and "name" not in form.element_fields
           and form.editor_notebook.get_current_page() == form._editor_pages["data"])
    assert form.elements.load(0) == []
    form.element_fields["situation"].set_text("Luna llena")
    for letter in "FASE":
        form.element_fields[letter].set_value(1)
    form.element_fields["damage"].set_text("EX (20)")
    form.type_choices[0].emit("clicked")
    form.add_stat_row("Cuerpo")
    form.stat_rows[0][1].set_text("30")   # una cifra no elige nivel: manda la lista, que respeta la tuya o pone la suya
    assert form.stat_rows[0][1].level.get_selected() == 0
    form.stat_rows[0][1].level.set_selected(list(rpgrecord.RANKS).index("RM") + 1)
    assert form.stat_rows[0][1].get_text() == "30"
    form.element_fields["damage"].level.set_selected(list(rpgrecord.RANKS).index("EX") + 1)
    form.keep_element.emit("clicked")
    settle()
    assert form.elements.load(0)[0].stats == [("Cuerpo", "RM 30")] and form.elements.load(0)[0].damage == "EX 20"
    assert form.elements.load(0)[0].damage_type == "Slugfest" and "Contundente" in chat_texts(form)
    assert "Notable · RM 30" in chat_texts(form) and "Excelente · EX 20" in chat_texts(form)
    assert form.elements.load(0)[0].mods == dict.fromkeys("FASE", 1)
    assert form.elements.load(0)[0].block == "Powers/Lunar Strength"
    shop.block_window.close()
    settle()
    shop.destroy()
    view.redraw()
    settle()
    assert len(view.switches) == 2 and view.chart.steps[0] == 7   # junto a las características y en su poder
    view.switches[0].set_active(True)
    settle()
    assert all(switch.get_active() for switch in view.switches)
    assert view.chart.steps[0] == 8 and any(t.startswith("130") for t in chat_texts(view))
    assert any(t.startswith("+1 CS antes: ") for t in chat_texts(view))   # lo que ha hecho la mejora
    assert not any(t.startswith("-1 CS") for t in chat_texts(view))
    view.switches[0].set_active(False)
    settle()
    assert view.chart.steps[0] == 7 and not any(t.startswith("130") for t in chat_texts(view))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 1)
    settle()
    form = shop.block_elements
    next(b for b in all_of(form, Gtk.Button) if b.get_tooltip_text() == "Quitar este elemento").emit("clicked")
    settle()
    assert form.elements.load(0) == [] and accept_resets
    from PIL import Image

    from gnometeca import boosts, rpgfixes
    picture = tmp_path / "bola.png"
    Image.new("RGB", (300, 200), "red").save(picture)
    form.block_buttons["Powers/Lunar Strength"].emit("clicked")
    settle()
    form.use_element_image(picture)
    settle()
    form.keep_element.emit("clicked")   # con solo la imagen ya es algo
    settle()
    saved = form.elements.load(0)[0].image
    assert saved and saved in rpgfixes.Fixes(settings.RPG_INDEX).used_images()
    shop.block_window.close()
    settle()
    shop.destroy()
    view.redraw()
    settle()
    # en la ficha, de solo ver: sin botones junto a la imagen, pero se abre en el visor al pulsarla
    shown = []
    monkeypatch.setattr(rpgrecordview, "PageViewer", lambda _w, title, _room, load: shown.append((title, len(load()))))
    small = view.pictures[0].get_child()   # en un hueco igual para todas, sin deformar
    assert small.room == (240, 240) and small.size == (240, 160) and small.texture.get_width() == 300
    below = view.pictures[0].get_parent().get_next_sibling()   # debajo, lo que dice el libro, en cursiva
    assert below.get_text() == "Under the moon, Fighting and Strength rise +1CS. Range 3." and below.has_css_class("element-text")
    view.pictures[0].emit("clicked")
    assert shown == [("Lunar Strength", 1)]
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 1)
    settle()
    form = shop.block_elements
    next(b for b in all_of(form, Gtk.Button) if b.get_tooltip_text() == "Quitar este elemento").emit("clicked")
    settle()
    store.save(1, [boosts.Element("Traje")])   # en el taller, lo añadido sigue a su personaje
    fixes = rpgfixes.Fixes(settings.RPG_INDEX)
    fixes.move_elements(str(book), [9], "MOON KNIGHT", [1, 0])
    assert store.load(0)[0].name == "Traje" and store.load(1) == []
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                     [handbook.Entry("MOON KNIGHT", [9])]))   # volver a añadir el libro no lo pierde
    settle()
    assert store.load(0)[0].name == "Traje"
    shop.block_window.close()
    settle()
    shop.destroy()
    window._close_preview(None)


def test_enter_in_the_character_search_asks_wikipedia_and_comicvine(open_window, monkeypatch):
    from gnometeca import cvcharacters, wikipedia
    from gnometeca.ui import catalog
    asked = []

    class Fake:
        def __init__(self, source):
            self.source = source

        def search(self, *words):
            asked.append((self.source, words[-1]))
            if self.source == "Wikipedia":
                return wikipedia.Found([wikipedia.Article("Punisher", "", "")], [])
            return [cvcharacters.Hit(7, "Punisher", "Frank Castle", "Marvel")]
    monkeypatch.setattr(catalog, "new_client", Fake)
    window = open_window()
    window.settings.api_key = "clave"
    window._show_character_search()
    window.characters_entry.set_text("Punisher")
    window._fill_characters()
    settle()
    assert asked == []   # escribir no sale a internet
    window.characters_entry.emit("activate")
    settle()
    assert sorted(asked) == [("ComicVine", "Punisher"), ("Wikipedia", "Punisher")]
    assert len(window.characters_online["Wikipedia"]) == len(window.characters_online["ComicVine"]) == 1
    window.characters_entry.set_text("Punish")
    window._fill_characters()
    settle()
    assert "Pulsa Intro para buscar también en Wikipedia y ComicVine." in chat_texts(window.characters_results)
    window._close_preview(None)


def test_the_workshop_sliders_draw_the_chart_and_both_languages_are_edited(open_window, app, tmp_path, monkeypatch):
    for path in (settings.RECORDS_DB, settings.RPG_TRANSLATIONS):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU1.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [
        handbook.Entry("ODIN", [1]), handbook.Entry("LOKI", [2])]))
    monkeypatch.setattr(rpgrecord, "read", lambda _path, pages, **_more: rpgrecord.Record([rpgrecord.Member(
        "ODIN", background=[("Real Name", "Odin"), ("Occupation", "Monarch of Asgard")],
        texts={"powers": [("Flight", "He flies."), ("", "More.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    go, sent = threading.Event(), []

    def fake(_command, _work, parts, _model):
        sent.append([english for _label, english in parts[0].fields])
        go.wait(10)
        return [handbook.Section("Ficha", [(label, "ES " + english) for label, english in parts[0].fields])]
    monkeypatch.setattr(translate, "translate", fake)
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None, what="la ficha")
    settle()
    assert not shop.editors[0].forms and buttons(shop.editors[0], "+ Añadir características (gráfico)")
    buttons(shop.editors[0], "+ Añadir características (gráfico)")[0].emit("clicked")
    settle()
    form = shop.editors[0].forms[0]
    assert len(form.sliders) == 7 and form.chart.steps == [None] * 7
    form.sliders[0].set_value(7)   # el deslizador escribe y dibuja
    assert form.abilities[0].get_text() == "RM 30" and form.chart.steps[0] == 7
    form.abilities[1].set_text("un 120")   # y teclear mueve el deslizador, respetando la cifra
    assert round(form.sliders[1].get_value()) == 11 and form.chart.steps[1] == 11
    form.sliders[1].set_value(11)
    assert form.abilities[1].get_text() == "un 120"
    form.sliders[0].set_value(0)
    assert form.abilities[0].get_text() == "" and form.chart.steps[0] is None
    wheels = [c for c in form.sliders[2].observe_controllers()
              if isinstance(c, window_module.Gtk.EventControllerScroll)
              and c.get_propagation_phase() == window_module.Gtk.PropagationPhase.CAPTURE]
    assert wheels and wheels[-1].emit("scroll", 0.0, 3.0) and form.sliders[2].get_value() == 0   # la rueda no lo cambia

    shop.editors[0].background_es["Occupation"].get_buffer().set_text("mi versión")
    shop.translate_missing()
    pump(lambda: sent, what="que se pida")
    assert sent[0] == ["Odin", "Flight", "He flies.", "More."]   # solo lo que falta
    assert shop.stop_button.get_visible() and "Traduciendo… 0 de 1" in shop.translation.get_text()
    shop.editors[0].texts["powers"][1][3].get_buffer().set_text("escrito mientras tanto")
    go.set()
    pump(lambda: not shop._translating, what="la traducción")
    settle()
    member = shop.collect().members[0]
    assert member.es_background == {"Real Name": "ES Odin", "Occupation": "mi versión"}
    assert member.es_texts["powers"] == [("ES Flight", "ES He flies."), ("", "escrito mientras tanto")]
    assert shop.dirty and "repásala y guarda" in shop.translation.get_text()
    shop.add_member()
    settle()
    shop.copy_block(0, "powers", 0, 1)   # el español viaja con su texto, y se queda también en el original
    settle()
    first, second = shop.collect().members
    assert first.es_texts["powers"] == [("ES Flight", "ES He flies."), ("", "escrito mientras tanto")]
    assert second.es_texts["powers"] == [("ES Flight", "ES He flies.")]
    shop.book.set_current_page(1)
    shop.remove_member()
    settle()
    assert shop.save(reviewed=True)

    # en Gnometeca se ve en español sin pedir nada, con el original a un clic
    monkeypatch.setattr(rpgrecordview, "spanish_interface", lambda: True)
    monkeypatch.setattr(rpg, "page_image", lambda _path, page, _upright=False: make_cover(page, (600, 800)))
    window._open_found_character(charsearch.Found("Odin", rpg=["ODIN"]))
    pump(lambda: window._rpg_view is not None, what="la ficha (vista)")
    open_folds(window._rpg_view)
    pump(lambda: "mi versión" in chat_texts(window.cat_scroll), what="la ficha en español")
    shown = chat_texts(window.cat_scroll)
    assert "ES He flies." in shown and "ES Flight" in shown
    assert not any(text.startswith("Traducir con") for text in shown)
    assert not hasattr(window._rpg_view, "translate_button")
    window._rpg_view._language(True)
    assert "He flies." in chat_texts(window.cat_scroll) and "ES He flies." not in chat_texts(window.cat_scroll)
    window._close_preview(None)
    shop.destroy()


@pytest.mark.parametrize("scale", [1.0, 1.75])
def test_your_pictures_head_the_record_one_for_each_form(open_window, app, tmp_path, monkeypatch, scale):
    for path in (settings.RECORDS_DB, settings.RPG_TRANSLATIONS):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU7.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    colours = {"principal": (200, 30, 30), "rana": (30, 160, 40)}
    mine = {}
    for name, colour in colours.items():
        mine[name] = tmp_path / f"{name}.png"
        Image.new("RGB", (900, 1200), colour).save(mine[name])

    def stats():
        return rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, 80, 60)
    monkeypatch.setattr(rpgrecord, "read", lambda _path, _pages, **_more: rpgrecord.Record([
        rpgrecord.Member("THOR", stats(), form="Original", others=[rpgrecord.Form("Thunder Frog", stats())]),
        rpgrecord.Member("BETA RAY THOR", stats())]))
    monkeypatch.setattr(rpg, "page_image", lambda _path, page, _upright=False: make_cover(page, (600, 800)))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    try:
        window = open_window()
        window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                         [handbook.Entry("THOR", [108, 109])]))
        window._open_found_character(charsearch.Found("Thor", rpg=["THOR"]))
        pump(lambda: getattr(window, "_rpg_view", None) is not None and window._rpg_view.get_root() is window
             and "Características" in chat_texts(window.cat_scroll), what="la ficha")
        media, view = window.rpg_media[0], window._rpg_view

        def fits():
            settle()
            needed = window.preview.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0]
            assert needed <= window.preview.get_size_request()[0], needed

        def seen():
            return media.shown.name if media.shown is not None else ""
        fits()
        assert not seen() and not media.image_button.get_sensitive()

        # las imágenes solo se añaden y cambian en el taller; la ficha solo las ve (y las amplía)
        shop = taller.Workshop(window)
        shop.present()
        shop.open_entry(0)
        pump(lambda: shop.baseline is not None, what="la ficha en el taller")
        slots = [form.picture for form in shop.editors[0].forms]
        assert [slot.name_of_image for slot in slots] == ["", ""] and not shop.dirty
        slots[0].use_file(mine["principal"])
        main = slots[0].name_of_image
        assert main
        slots[1].use_file(mine["rana"])
        frog = slots[1].name_of_image
        assert frog and frog != main
        assert shop.save(reviewed=True)
        shop.destroy()

        # al cambiar de forma, la ficha relee el hueco y ve lo que acabas de guardar en el taller
        view.form_picker.set_selected(1)
        pump(lambda: media.form == 1 and seen() == frog, what="la otra forma")
        fits()
        view.form_picker.set_selected(0)
        pump(lambda: media.form == 0 and seen() == main, what="volver a la primera, ya con su imagen")
        view.picker.set_selected(1)
        pump(lambda: media.member == 1, what="el otro personaje")
        assert not seen()   # no hereda la de Thor
        view.picker.set_selected(0)
        pump(lambda: media.member == 0 and seen() == main, what="Thor otra vez")
        media.image_button.emit("clicked")   # en grande, la tuya
        pump(lambda: window.page_viewer.area.pages, what="la imagen en grande")
        assert len(window.page_viewer.area.pages) == 1
        window.page_viewer.close()

        # quitarla también se hace en el taller
        shop = taller.Workshop(window)
        shop.present()
        shop.open_entry(0)
        pump(lambda: shop.baseline is not None, what="la ficha en el taller otra vez")
        shop.editors[0].forms[0].picture.set_image("")
        assert shop.dirty
        assert shop.save(reviewed=True)
        shop.destroy()
        view.picker.set_selected(1)
        view.picker.set_selected(0)   # fuerza a releer el hueco: ya sin imagen
        pump(lambda: not seen(), what="ya sin imagen, quitada en el taller")
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


@pytest.mark.parametrize("scale", [1.0, 1.75])
def test_the_source_buttons_are_centred_and_the_line_only_appears_with_books(open_window, tmp_path, monkeypatch, scale):
    settings.HANDBOOK_INDEX.unlink(missing_ok=True)   # sin libros de ninguna clase al empezar
    gtk = window_module.Gtk.Settings.get_default()
    before = gtk.get_property("gtk-xft-dpi")
    gtk.set_property("gtk-xft-dpi", int(96 * 1024 * scale))
    book = tmp_path / "MU1.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    try:
        window = open_window()
        window._open_preview("Ficha de personaje", "", "catalog")
        window._cat_character, window._cat_titles = ("Thor", [], []), []
        window._cat_set_source("Wikipedia")

        def middle():
            settle()
            pump(lambda: window.cat_sources.get_width() > 0 and window.cat_character_bar.get_width() > 0,
                 what="que se coloquen los botones")
            bar, sources = window.cat_character_bar, window.cat_sources
            bounds = sources.compute_bounds(bar)[1]
            return bounds.get_x() + bounds.get_width() / 2, bar.get_width() / 2
        found, wanted = middle()
        assert abs(found - wanted) <= 3, (found, wanted)   # en el centro del panel, no a la derecha
        assert not window.cat_book_sources.get_visible() and not window.cat_source_line.get_visible()
        window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [1])]))
        window._cat_set_source("Wikipedia")
        found, wanted = middle()
        assert abs(found - wanted) <= 3 and window.cat_source_line.get_visible()
        order = []   # las webs primero, tras la línea tus libros
        child = window.cat_sources.get_first_child()
        while child is not None:
            order.append(child)
            child = child.get_next_sibling()
        assert order == [window.cat_web_sources, window.cat_source_line, window.cat_book_sources]
        pump(lambda: window.cat_web_sources.get_width() > 0 and window.cat_book_sources.get_width() > 0,
             what="los dos grupos")
        assert window.preview.measure(window_module.Gtk.Orientation.HORIZONTAL, -1)[0] <= window.preview.get_size_request()[0]
        window._close_preview(None)
    finally:
        gtk.set_property("gtk-xft-dpi", before)


def test_the_workshop_opens_from_the_record_marks_what_was_read_and_scans_the_rest(open_window, tmp_path, monkeypatch):
    for path in (settings.RECORDS_DB, settings.RPG_TRANSLATIONS):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    good = rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, 80, 60)
    readings = {1: rpgrecord.Record([rpgrecord.Member("ALFA", good, [("Real Name", "A")])]),
                3: rpgrecord.Record([rpgrecord.Member("BETA", background=[("Real Name", "B")])]),   # sin características
                5: rpgrecord.Record([rpgrecord.Member("GAMMA", rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, 1, 1))])}
    reads = []
    monkeypatch.setattr(rpgrecord, "read", lambda _path, pages, **_more: reads.append(pages[0]) or readings[pages[0]])
    monkeypatch.setattr(rpg, "page_image", lambda _path, page, _upright=False: make_cover(page, (600, 800)))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [
        handbook.Entry("ALFA", [1]), handbook.Entry("BETA", [3]), handbook.Entry("GAMMA", [5])]))
    assert window.rpg_workshop.get_sensitive()
    rpgrecord.saved(settings.RECORDS_DB, str(book), [3], "BETA")   # BETA ya se había leído
    reads.clear()

    window._open_found_character(charsearch.Found("Alfa", rpg=["ALFA"]))   # desde la ficha
    pump(lambda: icon_buttons(window.cat_scroll, "Editar:"), what="el botón")
    icon_buttons(window.cat_scroll, "Editar:")[0].emit("clicked")
    shop = window.workshop
    pump(lambda: shop.current == 0 and shop.baseline is not None, what="el taller en esa ficha")
    assert shop.get_transient_for() is None and shop.parent_window is window and shop.rows.get_row_at_index(0).is_selected()
    pump(lambda: shop.row_labels[1][1].get_text() == "sin características", what="la marca de lo ya leído")
    assert shop.row_labels[2][1].get_text() == "" and shop.categories   # GAMMA aún sin leer
    first = len(reads)

    shop.scan()   # el resto, en segundo plano
    assert shop._scanning and "Detener" in shop.scan_button.get_label()
    pump(lambda: not shop._scanning, what="la revisión")
    assert shop.row_labels[2][1].get_text() == "en «Revisar»" and "terminada" in shop.scan_note.get_text()
    assert reads.count(1) <= 1 and 3 not in reads[first:]   # lo ya leído no se vuelve a leer
    shop.scan()
    assert "Todas las fichas están leídas." == shop.scan_note.get_text()
    shop.filter.set_selected(1)   # «Con problemas»
    settle()
    assert [shop.rows.get_row_at_index(n).get_mapped() for n in range(3)] == [False, True, True]

    # al guardar, la ficha que estás viendo se pone al día
    window._open_found_character(charsearch.Found("Alfa", rpg=["ALFA"]))
    pump(lambda: window._rpg_view is not None and window._rpg_view.get_root() is window, what="la ficha")
    shop.show_entry(str(book), [1])
    pump(lambda: shop.current == 0 and shop.baseline is not None, what="alfa")
    shop.editors[0].name.set_text("ALFA REVISADA")
    assert shop.save(reviewed=True)
    pump(lambda: "Ficha revisada y corregida a mano." in chat_texts(window.cat_scroll), what="la ficha actualizada")
    shop.destroy()
    window._close_preview(None)


def test_the_scan_reads_several_entries_at_once_and_can_be_stopped(open_window, tmp_path, monkeypatch):
    for path in (settings.RECORDS_DB,):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU3.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                     [handbook.Entry(f"F{number}", [number]) for number in range(1, 9)]))
    running, peak, lock = [0], [0], threading.Lock()

    def slow(_path, pages, **_more):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.25)
        with lock:
            running[0] -= 1
        return rpgrecord.Record([rpgrecord.Member(f"F{pages[0]}", background=[("Real Name", "x")])])
    monkeypatch.setattr(rpgrecord, "read", slow)
    monkeypatch.setattr(os, "cpu_count", lambda: 18)   # una máquina grande: tres a la vez
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    assert shop.scan_workers() == 3
    shop.scan()
    pump(lambda: not shop._scanning, timeout=20, what="la revisión")
    assert peak[0] == 3 and len(shop.categories) == 8
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    assert shop.scan_workers() == 1   # una pequeña: de una en una
    shop.categories.clear()
    shop.scan()
    shop.scan()   # pulsarlo de nuevo la detiene
    assert "Deteniendo" in shop.scan_note.get_text()
    pump(lambda: not shop._scanning, timeout=20, what="que se detenga")
    assert len(shop.categories) < 8 and "detenida" in shop.scan_note.get_text()
    shop.destroy()


def test_transparent_image_keeps_its_transparency(tmp_path):
    """Una imagen con fondo transparente no se pinta sobre blanco: se ve el fondo del tema."""
    from gnometeca.ui import rpgmedia
    image = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    image.paste((200, 30, 30, 255), (20, 0, 40, 40))
    source = tmp_path / "personaje.png"
    image.save(source)
    texture = rpgmedia.texture_from(source, (40, 40))
    shown = Image.open(io.BytesIO(texture.save_to_png_bytes().get_data())).convert("RGBA")
    assert shown.getpixel((5, 20))[3] == 0      # el fondo sigue siendo transparente
    assert shown.getpixel((30, 20))[3] == 255   # y el personaje, opaco
    flat = Image.new("RGB", (40, 40), (10, 120, 10))
    flat.save(tmp_path / "foto.jpg")
    assert rpgmedia.texture_from(tmp_path / "foto.jpg", (40, 40)) is not None

def test_dragging_a_workshop_slider_does_not_loop(open_window, app, tmp_path, monkeypatch):
    for path in (settings.RECORDS_DB, settings.RPG_TRANSLATIONS):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU1.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [
        handbook.Entry("ODIN", [1]), handbook.Entry("LOKI", [2])]))
    monkeypatch.setattr(rpgrecord, "read", lambda _path, pages, **_more: rpgrecord.Record([rpgrecord.Member(
        "ODIN", background=[("Real Name", "Odin"), ("Occupation", "Monarch of Asgard")],
        texts={"powers": [("Flight", "He flies."), ("", "More.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    go, sent = threading.Event(), []

    def fake(_command, _work, parts, _model):
        sent.append([english for _label, english in parts[0].fields])
        go.wait(10)
        return [handbook.Section("Ficha", [(label, "ES " + english) for label, english in parts[0].fields])]
    monkeypatch.setattr(translate, "translate", fake)
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None, what="la ficha")
    settle()
    assert not shop.editors[0].forms and buttons(shop.editors[0], "+ Añadir características (gráfico)")
    buttons(shop.editors[0], "+ Añadir características (gráfico)")[0].emit("clicked")
    settle()
    form = shop.editors[0].forms[0]
    calls = {"n": 0}
    original = taller.FormEditor.check

    def counted(editor):
        calls["n"] += 1
        if calls["n"] > 50:   # sin la guardia son infinitas: así falla en vez de colgar la prueba
            raise RuntimeError("el deslizador y su texto se corrigen sin parar")
        return original(editor)
    monkeypatch.setattr(taller.FormEditor, "check", counted)
    for slider in form.sliders:   # un arrastre con el ratón da valores fraccionarios, que GTK redondea sobre la marcha
        top = slider.get_adjustment().get_upper()
        for value in [x / 4 for x in range(int(top * 4) + 1)] + [x / 4 for x in range(int(top * 4), -1, -1)]:
            calls["n"] = 0
            slider.set_value(value)
            settle()
            assert calls["n"] <= 10
            assert slider.get_value() == round(slider.get_value())
    assert form.abilities[0].get_text() == ""   # y acaba donde empezó


def _workshop_form(open_window, tmp_path, monkeypatch):
    for path in (settings.RECORDS_DB, settings.RPG_TRANSLATIONS):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU1.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("ODIN", [1])]))
    monkeypatch.setattr(rpgrecord, "read", lambda _path, pages, **_more: rpgrecord.Record([rpgrecord.Member(
        "ODIN", background=[("Real Name", "Odin")], texts={"powers": [("Flight", "He flies.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None, what="la ficha")
    settle()
    buttons(shop.editors[0], "+ Añadir características (gráfico)")[0].emit("clicked")
    settle()
    return shop.editors[0].forms[0]


def test_a_record_can_be_renamed_in_the_workshop_list(open_window, tmp_path, monkeypatch):
    shop = _workshop_form(open_window, tmp_path, monkeypatch).get_root()
    shop.start_rename(0)
    field = shop.row_edit[0]
    field.set_text("Odin Allfather")
    field.emit("activate")
    settle()
    volume, entry = shop.entries[0]
    assert (entry.name, entry.book_name) == ("ODIN ALLFATHER", "ODIN") and not shop.row_edit
    assert shop.row_names[0].get_text() == "Odin Allfather" and shop.row_undo[0].get_visible()
    assert shop.title_label.get_text().startswith("Odin Allfather · ")
    saved = rpg.Books(shop.fixes.path)
    assert saved.entries()[0][1].name == "ODIN ALLFATHER"
    saved.add(handbook.Volume(volume.path, volume.size, volume.mtime, [handbook.Entry("ODIN", [1])]))
    saved.save()   # volver a añadir el libro no lo pierde
    assert rpg.Books(shop.fixes.path).entries()[0][1].name == "ODIN ALLFATHER"
    shop.row_undo[0].emit("clicked")
    settle()
    assert shop.row_names[0].get_text() == "Odin" and not shop.row_undo[0].get_visible()
    again = rpg.Books(shop.fixes.path).entries()[0][1]
    assert (again.name, again.book_name) == ("ODIN", "")


def test_workshop_resources_follow_the_scale_with_a_slider(open_window, app, tmp_path, monkeypatch):
    form = _workshop_form(open_window, tmp_path, monkeypatch)
    assert form.resources_slider.get_adjustment().get_upper() == form.sliders[0].get_adjustment().get_upper()
    form.resources_slider.set_value(5)   # GD
    assert form.resources.get_text() == "GD 10"
    assert form.statistics().resources == "GD (10)"   # como lo escribe el libro
    form.resources.set_text("rm")   # y teclear lo mueve
    assert round(form.resources_slider.get_value()) == 7 and form.statistics().resources == "RM (30)"
    form.resources.set_text("Varies")   # un texto que no es de la escala se respeta, sin marcarlo como error
    assert form.statistics().resources == "Varies" and "taller-wrong" not in form.resources.get_css_classes()
    assert not form.wrong


def test_workshop_health_and_karma_add_up_by_themselves_unless_you_make_an_exception(
        open_window, app, tmp_path, monkeypatch):
    form = _workshop_form(open_window, tmp_path, monkeypatch)
    for entry, text in zip(form.abilities, ("EX 20", "GD 10", "TY 6", "PR 4", "RM 30", "EX 20", "GD 10"), strict=True):
        entry.set_text(text)
    assert form.fields["health"].get_text() == "40" and form.fields["karma"].get_text() == "60"
    assert "Salud 40 ✓" in form.report.get_text() and "Karma 60 ✓" in form.report.get_text()
    form.abilities[3].set_text("EX 20")   # cambian las características: cambia la suma
    assert form.fields["health"].get_text() == "56"
    form.fields["health"].set_text("99")   # una excepción tuya: se respeta y la comprobación lo dice
    form.abilities[0].set_text("GD 10")
    assert form.fields["health"].get_text() == "99" and "Salud 99 ✗" in form.report.get_text()
    assert form.fields["karma"].get_text() == "60"   # el karma no se tocó, sigue a la suma
    form.fields["health"].set_text("")   # vaciarla devuelve lo automático
    form.abilities[1].set_text("EX 20")
    assert form.fields["health"].get_text() == "56"
    assert form.statistics().health == 56


def test_every_level_of_the_scale_has_its_own_colour_in_two_families():
    """18 niveles, 18 colores: los Shift en rosas y los Class, más fuertes, en morados; cada familia, de claro a oscuro."""
    import colorsys

    from gnometeca.ui.constants import RANK_PALETTE
    from gnometeca.ui.rpgchart import level_color
    assert len(RANK_PALETTE) == len(rpgrecord.RANKS) == 18
    assert len({color for color, _light in RANK_PALETTE}) == 18
    assert len({level_color(step) for step in range(1, 19)}) == 18
    shift, cosmic = (colorsys.rgb_to_hls(*level_color(step)) for step in (13, 16))
    assert 0.88 < shift[0] < 0.98 and 0.68 < cosmic[0] < 0.78   # rosa y morado: dos tonos distintos
    for steps in ((12, 13, 14), (15, 16, 17)):
        lightness = [colorsys.rgb_to_hls(*level_color(step))[1] for step in steps]
        assert lightness == sorted(lightness, reverse=True)   # cada familia se oscurece con el nivel


def test_workshop_popularity_is_a_number_that_goes_up_and_down(open_window, app, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    form = _workshop_form(open_window, tmp_path, monkeypatch)
    spin = form.popularity
    assert isinstance(spin, Gtk.SpinButton) and spin.get_adjustment().get_lower() < 0   # negativa, para los villanos
    assert form.statistics().popularity == ""   # sin tocarla, queda como estaba: sin dato, no un cero
    spin.set_value(-40)
    assert form.statistics().popularity == "-40"
    spin.spin(Gtk.SpinType.STEP_FORWARD, 1)   # el + sube
    assert form.statistics().popularity == "-39"
    spin.spin(Gtk.SpinType.STEP_BACKWARD, 1)
    spin.spin(Gtk.SpinType.STEP_BACKWARD, 1)   # y el - baja
    assert form.statistics().popularity == "-41"
    spin.set_value(0)
    assert form.statistics().popularity == "0"   # un cero que has puesto tú sí cuenta


@pytest.mark.parametrize("ranks", [
    [("CL", 5000)] * 7,
    [("SHY", 200), ("CL", 1000), ("EX", 20), ("SHX", 150), ("UN", 100), ("RM", 30), ("CL", 3000)],
    [("EX", 20), ("EX", 20), ("UN", 100), ("UN", 100), ("AM", 50), ("EX", 20), ("IN", 40)]])
def test_chart_labels_never_cover_the_figure(app, ranks):
    """Las etiquetas con niveles altos («CL5000», «SHY 200») eran anchas y, empujadas hacia dentro para caber, tapaban
    la figura."""
    from gnometeca.ui import rpgchart
    stats = rpgrecord.Statistics([rpgrecord.Stat(rank if rank != "CL" else f"CL{number}", number)
                                  for rank, number in ranks], 1, 1)
    chart = rpgchart.RankChart(stats, rpgrecordview.ability_names())
    holder = window_module.Gtk.Window(child=chart)
    holder.present()
    pump(lambda: chart.get_width() > 0 and len([b for b in chart.badges if b]) == 7, what="que se dibuje el gráfico")
    width, height = chart.get_width(), chart.get_height()
    radius = chart._fitted_radius(width, height, width / 2, height / 2 + 6)
    assert radius >= 60   # sigue siendo un gráfico legible
    for index, badge in enumerate(chart.badges):
        x, y, wide, tall = badge
        assert 0 <= x and x + wide <= width and 0 <= y and y + tall <= height   # entera dentro del cuadro
        tip_x, tip_y = rpgchart.spoke(index, 1, width / 2, height / 2 + 6, radius)
        assert not (x - 1 <= tip_x <= x + wide + 1 and y - 1 <= tip_y <= y + tall + 1)   # y sin tocar su punta
    holder.close()


def test_record_characteristics_and_personal_data_fold_and_the_sums_are_coloured(open_window):
    Gtk = window_module.Gtk

    def draw(health):
        stats = rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, health, 60)
        record = rpgrecord.Record([rpgrecord.Member("ANA", stats, [("Real Name", "Ana")], {
            "powers": [("Leaping", "She leaps.")]})])
        window = open_window()
        window._open_preview("Ficha de personaje", "", "catalog")
        window._cat_load += 1
        holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        window.cat_scroll.set_child(holder)
        window._rpg_record(window._cat_load, holder, record, "x:1")
        settle()
        return window, window._rpg_view

    def folds(view):
        return {chat_texts(expander.get_label_widget())[0]: expander for expander in all_of(view, Gtk.Expander)}

    def verdict(view):
        return next(label for label in labels(view) if label.get_text().startswith(("✓ Las sumas", "Revisar")))
    window, view = draw(80)
    assert verdict(view).has_css_class("taller-good")   # cuadran: en verde, como en el taller
    sections = folds(view)
    assert {"Características", "Datos personales", "Poderes"} <= set(sections)
    # de serie: Características a la vista, todo lo demás plegado, sin memoria entre fichas (issue #45)
    assert sections["Características"].get_expanded() and not sections["Datos personales"].get_expanded()
    sections["Características"].set_expanded(False)
    sections["Datos personales"].set_expanded(True)
    view.redraw()   # al traducir o editar, la ficha se dibuja otra vez: lo plegado sigue plegado
    settle()
    sections = folds(view)
    assert not sections["Características"].get_expanded() and sections["Datos personales"].get_expanded()
    window._close_preview(None)
    _window, view = draw(99)
    assert verdict(view).has_css_class("taller-bad") and not verdict(view).has_css_class("taller-good")


def test_search_entries_leave_room_between_the_magnifier_and_the_text(open_window):
    window = open_window()
    window.characters_button.emit("clicked")
    settle()
    entry = window.characters_entry
    pump(lambda: entry.get_width() > 0, what="que se dibuje el buscador")
    icon = entry.get_first_child()
    text = icon.get_next_sibling()
    _ok, icon_box = icon.compute_bounds(entry)
    _ok, text_box = text.compute_bounds(entry)
    assert text_box.get_x() - (icon_box.get_x() + icon_box.get_width()) >= 8   # no pegado a la lupa
    window._close_preview(None)


def test_the_side_panels_can_be_dragged_wider_and_remember_their_width(open_window):
    from gnometeca.ui.constants import COVER_WIDTH
    Gtk = window_module.Gtk
    window = open_window()
    window.set_size_request(1800, 900)   # con sitio: el centro conserva su mínimo y aún queda para ensanchar
    pump(lambda: window.get_width() >= 1750, what="la ventana ancha")
    assert isinstance(window.body, Gtk.Paned) and isinstance(window.panel_paned, Gtk.Paned)   # los dos divisores
    pump(lambda: window.body.get_start_child().get_width() > 0, what="que se dibuje la ventana")
    assert window.body.get_wide_handle() and window.panel_paned.get_wide_handle()
    # la columna de la portada, a la izquierda: se ensancha a costa del centro y queda recordada
    window.body.set_position(COVER_WIDTH + 150)
    pump(lambda: settings.Settings.load().cover_width >= COVER_WIDTH + 140, what="que se guarde el ancho")
    # el panel, a la derecha
    window.characters_button.emit("clicked")
    settle()
    pump(lambda: window.preview.get_width() > 0 and window.panel_paned.get_width() > window.preview.get_width() + 300,
         what="el panel abierto")
    default = window.preview.get_width()
    window.panel_paned.set_position(window.panel_paned.get_position() - 180)   # arrastrar el divisor hacia la izquierda
    pump(lambda: settings.Settings.load().panel_widths.get("characters", 0) >= default + 170, what="que se guarde el panel")
    assert window.preview.get_width() >= default + 170
    # cerrado y vuelto a abrir, el panel recupera el ancho que le diste
    window._close_preview(None)
    settle()
    window.characters_button.emit("clicked")
    pump(lambda: window.preview.get_width() >= default + 170 and not window._widen_timer,
         what="que se recupere el ancho elegido")
    # volver a abrir la página que ya se ve (al cambiar de fuente en una ficha) no lo hace crecer cada vez
    settle()
    width = window.preview.get_width()
    for _again in range(3):
        window._open_preview(window.preview_title.get_text(), "", "characters")
        pump(lambda: not window._widen_timer, what="que se coloque el divisor")
        settle()
        assert window.preview.get_width() == width
    # y se puede volver al de serie arrastrando de vuelta: deja de recordarse
    window.panel_paned.set_position(window.panel_paned.get_position() + 180)
    pump(lambda: "characters" not in settings.Settings.load().panel_widths, what="que se olvide el ancho")
    window._close_preview(None)


def _handbook_with_one_entry(open_window, tmp_path, monkeypatch, sections=()):
    for path in (settings.HANDBOOK_TRANSLATIONS, settings.HANDBOOK_INDEX, settings.RECORDS_DB):   # sin lo de otras pruebas
        path.unlink(missing_ok=True)
    monkeypatch.setattr(handbook, "read_record", lambda *_args: [handbook.Section(
        "Biographical data", [("Real name", "Jean-Paul"), ("Dual identity", "None")]), *sections])
    book = tmp_path / "handbook.cbz"
    with zipfile.ZipFile(book, "w") as archive:
        data = io.BytesIO()
        make_cover(1, (600, 900)).save(data, "JPEG")
        archive.writestr("p0.jpg", data.getvalue())
    window = open_window()
    window._cat_character, window._cat_titles = ("Estrella del Norte", [], []), []
    status = book.stat()
    window._handbook_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                          [handbook.Entry("NORTHSTAR", [1], 0)]))
    window._cat_set_source("Wikipedia")
    window._cat_show_handbook(["NORTHSTAR"])
    pump(lambda: "Jean-Paul" in chat_texts(window.cat_scroll), what="la ficha leída")
    settle()
    return window


def test_each_handbook_section_keeps_its_column_and_the_bibliography_is_folded(open_window, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    # unos poderes cortos tras una descripción larga: por tamaño habrían caído en la primera columna
    window = _handbook_with_one_entry(open_window, tmp_path, monkeypatch, [
        handbook.Section("Physical description", [("Height", "6 ft. " * 200)]),
        handbook.Section("Powers and abilities", [("Intelligence", "Normal")]),
        handbook.Section("Bibliography", [("First appearance", "X-MEN #120")])])

    def columns():
        holder = window._handbook_view[1]
        return chat_texts(holder), chat_texts(holder.second)

    def fold():
        return next(iter(all_of(window._handbook_view[1].second, Gtk.Expander)))
    first, second = columns()
    assert "Jean-Paul" in first and "Normal" in second and "Normal" not in first
    assert not fold().get_expanded()
    fold().set_expanded(True)
    settle()
    assert "X-MEN #120" in " ".join(chat_texts(fold().get_child()))
    assert settings.Settings.load().record_folds["handbook:Bibliography"]
    buttons(window.cat_scroll, "🇺🇸")[0].emit("clicked")   # al repintar sigue abierta
    settle()
    assert fold().get_expanded()
    buttons(window.cat_scroll, "Editar")[0].emit("clicked")   # editando, todo seguido y a la vista
    settle()
    holder = window._handbook_view[1]
    assert not all_of(holder, Gtk.Expander) and holder.second.get_first_child() is None
    assert "Bibliography/First appearance" in window.handbook_entries
    window._close_preview(None)


def test_handbook_name_in_spanish_and_english_corrections_without_the_workshop(open_window, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    window = _handbook_with_one_entry(open_window, tmp_path, monkeypatch)
    store = translate.Translations(settings.HANDBOOK_TRANSLATIONS)
    assert store.name("NORTHSTAR:1") == "" and "Northstar" in chat_texts(window.cat_scroll)

    def name_entry():
        return next(e for e in all_of(window.cat_scroll, Gtk.Entry) if e.get_placeholder_text() == "Nombre en español")

    def edit_and_save(field: str | None = None, text: str = "", name: str | None = None):
        buttons(window.cat_scroll, "Editar")[0].emit("clicked")
        settle()
        if field is not None:
            window.handbook_entries[field].get_buffer().set_text(text)
        if name is not None:
            name_entry().set_text(name)
        buttons(window.cat_scroll, "Guardar cambios")[0].emit("clicked")
        settle()
    # el nombre del personaje, en español: arriba el tuyo y, debajo, el del libro
    edit_and_save(name="Estrella Boreal")
    assert translate.Translations(settings.HANDBOOK_TRANSLATIONS).name("NORTHSTAR:1") == "Estrella Boreal"
    shown = chat_texts(window.cat_scroll)
    assert shown.index("Estrella Boreal") < shown.index("Northstar")
    # con el original a la vista, el nombre del libro
    buttons(window.cat_scroll, "🇺🇸")[0].emit("clicked")
    settle()
    assert "Estrella Boreal" not in chat_texts(window.cat_scroll) and "Northstar" in chat_texts(window.cat_scroll)
    # y el inglés se corrige desde ahí, sin taller: se guarda solo lo que cambia y lo leído no se toca
    assert not [e for e in all_of(window.cat_scroll, Gtk.Entry) if e.get_placeholder_text() == "Nombre en español"]
    edit_and_save("Biographical data/Real name", "Jean-Pierre")
    assert "Jean-Pierre" in chat_texts(window.cat_scroll) and "Jean-Paul" not in chat_texts(window.cat_scroll)
    assert translate.Translations(settings.HANDBOOK_TRANSLATIONS).original_edits("NORTHSTAR:1") == {
        "Biographical data/Real name": "Jean-Pierre"}
    buttons(window.cat_scroll, "🇪🇸")[0].emit("clicked")   # la traducción parte del inglés ya corregido
    settle()
    assert "Jean-Pierre" in chat_texts(window.cat_scroll) and "Estrella Boreal" in chat_texts(window.cat_scroll)
    # restablecer deja la ficha como se leyó, en los dos idiomas y sin tu nombre
    buttons(window.cat_scroll, "🇺🇸")[0].emit("clicked")
    settle()
    buttons(window.cat_scroll, "Editar")[0].emit("clicked")
    settle()
    reset_record(window.cat_scroll)
    settle()
    assert "Jean-Paul" in chat_texts(window.cat_scroll)
    assert translate.Translations(settings.HANDBOOK_TRANSLATIONS).name("NORTHSTAR:1") == ""
    assert "Estrella Boreal" not in chat_texts(window.cat_scroll)
    window._close_preview(None)


def test_a_handbook_level_can_be_chosen_on_its_ladder(open_window, tmp_path, monkeypatch):
    window = _handbook_with_one_entry(open_window, tmp_path, monkeypatch)
    monkeypatch.setattr(handbook, "read_record", lambda *_args: [handbook.Section(
        "Powers", [("Strength", "Athlete")])])
    settings.RECORDS_DB.unlink(missing_ok=True)
    window._cat_show_handbook(["NORTHSTAR"])
    pump(lambda: any("Atleta" in text for text in chat_texts(window.cat_scroll)), what="la fuerza")
    settle()

    def edit():
        buttons(window.cat_scroll, "Editar")[0].emit("clicked")
        settle()

    def rung(number):
        found = all_of(window.cat_scroll, window_module.Gtk.Button)
        return next(b for b in found if (b.get_tooltip_text() or "").startswith(f"{number} de 12"))
    edit()
    rung(11).emit("clicked")
    buttons(window.cat_scroll, "Guardar cambios")[0].emit("clicked")
    settle()
    store = translate.Translations(settings.HANDBOOK_TRANSLATIONS)
    assert store.levels("NORTHSTAR:1") == {"Powers/Strength": 10}
    assert store.original_edits("NORTHSTAR:1") == {} and store.edits("NORTHSTAR:1") == {}   # el texto no se toca
    assert "Clase 100" in chat_texts(window.cat_scroll)
    edit()
    reset_record(window.cat_scroll)
    settle()
    assert translate.Translations(settings.HANDBOOK_TRANSLATIONS).levels("NORTHSTAR:1") == {}
    assert "Clase 100" not in chat_texts(window.cat_scroll)
    # «Solo posible»: sin escribir nada, y aguanta aunque cambies de escalón
    edit()
    cell = window.handbook_variants["Powers/Strength"][0].get_prev_sibling()
    cell.doubt.set_active(True)
    rung(11).emit("clicked")
    assert cell.doubt.get_active()
    buttons(window.cat_scroll, "Guardar cambios")[0].emit("clicked")
    settle()
    assert translate.Translations(settings.HANDBOOK_TRANSLATIONS).doubts("NORTHSTAR:1") == {"Powers/Strength": True}
    assert "Posiblemente: Clase 100" in "\n".join(chat_texts(window.cat_scroll))
    edit()
    reset_record(window.cat_scroll)
    settle()
    assert translate.Translations(settings.HANDBOOK_TRANSLATIONS).doubts("NORTHSTAR:1") == {}
    # una variante a mano: su línea y su botón, bajo la escalera
    edit()
    editor = window.handbook_variants["Powers/Strength"][0]
    editor.add.emit("clicked")
    editor.rows[0]["entry"].set_text("Luna llena")
    editor.rows[0]["english"].set_text("Full moon")
    window.handbook_replace.old.set_text("llena")
    window.handbook_replace.new.set_text("nueva")
    window.handbook_replace.button.emit("clicked")
    assert editor.rows[0]["entry"].get_text() == "Luna nueva"
    window.handbook_replace.old.set_text("nueva")
    window.handbook_replace.new.set_text("llena")
    window.handbook_replace.button.emit("clicked")
    editor.rows[0]["english"].set_text("Full moon")
    editor.rows[0]["doubt"].set_active(True)
    next(b for b in all_of(editor, window_module.Gtk.Button)
         if (b.get_tooltip_text() or "").startswith("5 de 12")).emit("clicked")
    buttons(window.cat_scroll, "Guardar cambios")[0].emit("clicked")
    settle()
    assert translate.Translations(settings.HANDBOOK_TRANSLATIONS).variants("NORTHSTAR:1") == {
        "Powers/Strength": [("Luna llena", 4)]}
    assert "▨ Luna llena: Posiblemente: Humano mejorado" in chat_texts(window.cat_scroll)
    toggle = next(b for b in all_of(window.cat_scroll, window_module.Gtk.ToggleButton) if b.get_label() == "Luna llena")
    assert "▨ Luna llena: Posiblemente: Humano mejorado" in chat_texts(toggle.get_parent())   # junto a su variante
    toggle.set_active(True)
    settle()
    fifth = next(w for w in all_of(window.cat_scroll, window_module.Gtk.Box)
                 if (w.get_tooltip_text() or "").startswith("5 de 12"))
    assert fifth.has_css_class("rung-here") and fifth.has_css_class("rank-5")
    next(b for b in all_of(window.cat_scroll.get_parent() or window.preview, window_module.Gtk.ToggleButton)
         if b.get_tooltip_text() == "Original").emit("clicked")
    settle()
    assert any(b.get_label() == "Full moon" for b in all_of(window.cat_scroll, window_module.Gtk.ToggleButton))
    window._close_preview(None)


def _fake_pdf(monkeypatch):
    """Un PDF de mentira: la página es papel con una figura de línea cuyo interior es del color del papel."""
    from PIL import ImageDraw
    paper = (250, 248, 240)

    def drawn(size):
        page = Image.new("RGB", size, paper)
        ImageDraw.Draw(page).ellipse((0.2 * size[0], 0.15 * size[1], 0.8 * size[0], 0.85 * size[1]),
                                     outline=(0, 0, 0), width=max(3, size[0] // 90), fill=paper)
        return page

    def render(_path, _page, dpi=150, crop=None):
        page = drawn((round(200 * dpi / 72), round(280 * dpi / 72)))
        return page if crop is None else page.crop((crop[0], crop[1], crop[0] + crop[2], crop[1] + crop[3]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, _page, _upright=False: drawn((440, 616)))
    monkeypatch.setattr(rpg, "page_info", lambda _path: (2, 200.0, 280.0))
    monkeypatch.setattr(rpg, "render", render)


def test_extracting_an_image_from_the_pdf_keeps_the_inside_of_the_figure(open_window, tmp_path, monkeypatch):
    from gnometeca import rpgimages
    from gnometeca.ui.extractor import ImageExtractor
    _fake_pdf(monkeypatch)
    window, done, index = open_window(), [], tmp_path / "rpg.json"
    extractor = ImageExtractor(window, str(tmp_path / "libro.pdf"), [3, 4], "Thor", done.append, index)
    extractor.present()
    pump(lambda: all(extractor.images), what="las dos páginas dibujadas")
    assert not extractor.use_button.get_sensitive() and extractor.page_label.get_text() == "Página 1 de 2"
    extractor.selector.select((0.1, 0.05, 0.9, 0.95))   # lo mismo que arrastrar un rectángulo y soltar
    pump(lambda: extractor.use_button.get_sensitive(), what="la vista previa")
    shown = extractor.preview.picture
    assert shown is not None and shown.size[0] < 440 * 0.8   # recortada al contenido, no a la zona elegida
    extractor.use_button.emit("clicked")
    pump(lambda: bool(done), what="que se guarde la imagen")
    saved = Image.open(rpgimages.path(index, done[0])).convert("RGBA")
    assert done[0].endswith(".webp")
    assert saved.getpixel((2, 2))[3] == 0                                           # el papel de fuera, transparente
    assert saved.getpixel((saved.width // 2, saved.height // 2))[3] > 250           # y el interior blanco, conservado
    assert saved.width > 440 * 0.6   # y a más resolución que la vista previa: se volvió a dibujar a 300 ppp
    assert not extractor.get_visible()


def test_extracting_without_removing_the_background_gives_a_plain_jpeg(open_window, tmp_path, monkeypatch):
    from gnometeca import rpgimages
    from gnometeca.ui.extractor import ImageExtractor
    _fake_pdf(monkeypatch)
    window, done, index = open_window(), [], tmp_path / "rpg.json"
    extractor = ImageExtractor(window, str(tmp_path / "libro.pdf"), [3], "Thor", done.append, index)
    extractor.present()
    pump(lambda: all(extractor.images), what="la página")
    assert not extractor.page_label.get_visible() or extractor.following.get_sensitive() is False
    extractor.remove_background.set_active(False)
    extractor.selector.select((0.1, 0.05, 0.9, 0.95))
    pump(lambda: extractor.use_button.get_sensitive(), what="la vista previa")
    extractor.use_button.emit("clicked")
    pump(lambda: bool(done), what="que se guarde la imagen")
    assert done[0].endswith(".webp") and Image.open(rpgimages.path(index, done[0])).mode == "RGB"


def test_a_tiny_selection_is_not_a_figure_and_the_pages_can_be_turned(open_window, tmp_path, monkeypatch):
    from gnometeca.ui.extractor import ImageExtractor
    _fake_pdf(monkeypatch)
    window = open_window()
    extractor = ImageExtractor(window, str(tmp_path / "libro.pdf"), [3, 4], "Thor", lambda _n: None, tmp_path / "r.json")
    extractor.present()
    pump(lambda: all(extractor.images), what="las páginas")
    extractor.selector.select((0.1, 0.1, 0.11, 0.12))   # un clic suelto, casi
    pump(lambda: "demasiado pequeña" in extractor.status.get_text(), what="el aviso")
    assert not extractor.use_button.get_sensitive()
    extractor.selector.select((0.1, 0.05, 0.9, 0.95))
    pump(lambda: extractor.use_button.get_sensitive(), what="la vista previa")
    extractor.following.emit("clicked")   # otra página: la zona elegida era de la anterior
    assert extractor.page_label.get_text() == "Página 2 de 2" and extractor.box is None
    assert not extractor.use_button.get_sensitive() and extractor.preview.picture is None
    extractor.previous.emit("clicked")
    assert extractor.page_label.get_text() == "Página 1 de 2" and not extractor.previous.get_sensitive()
    extractor.close()


def test_the_record_shows_the_picture_you_extract_in_the_workshop(open_window, tmp_path, monkeypatch):
    """La imagen solo se añade en el taller; la ficha solo la ve (comparten `ImageExtractor`)."""
    from gnometeca.ui import rpgmedia
    _fake_pdf(monkeypatch)
    monkeypatch.setattr(rpgrecord, "read", lambda _path, _pages, **_more: rpgrecord.Record([rpgrecord.Member(
        "THOR", rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, 80, 60))]))
    window, index = open_window(), settings.RPG_INDEX
    book = tmp_path / "libro.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3, 4])]))
    media = rpgmedia.MediaRow(window, str(book), [3, 4], "THOR", "Thor", index)
    assert media.shown is None and not media.image_button.get_sensitive()

    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None, what="la ficha en el taller")
    slot = shop.editors[0].forms[0].picture
    slot.extract.emit("clicked")
    extractor = slot.workshop.extractor
    pump(lambda: all(extractor.images), what="las páginas")
    extractor.selector.select((0.1, 0.05, 0.9, 0.95))
    pump(lambda: extractor.use_button.get_sensitive(), what="la vista previa")
    extractor.use_button.emit("clicked")
    pump(lambda: bool(slot.name_of_image), what="que la forma tenga su imagen")
    assert shop.save(reviewed=True)
    shop.destroy()

    media.show_slot(0, 0)
    assert media.shown is not None   # y ya se ve en la ficha


def test_the_workshop_can_extract_the_picture_from_the_pages_of_the_entry(open_window, tmp_path, monkeypatch):
    form = _workshop_form(open_window, tmp_path, monkeypatch)
    _fake_pdf(monkeypatch)   # después del taller: sus páginas de mentira dejan paso a las de este PDF
    slot = form.picture
    assert slot.name_of_image == ""
    slot.extract.emit("clicked")
    extractor = slot.workshop.extractor
    assert extractor.pages == [1] and extractor.path.endswith("MU1.pdf")   # las páginas de la ficha abierta
    pump(lambda: all(extractor.images), what="la página")
    extractor.selector.select((0.1, 0.05, 0.9, 0.95))
    pump(lambda: extractor.use_button.get_sensitive(), what="la vista previa")
    extractor.use_button.emit("clicked")
    pump(lambda: bool(slot.name_of_image), what="que la forma tenga su imagen")
    assert slot.name_of_image.endswith(".webp") and slot.remove.get_sensitive()


def test_the_cut_can_be_retouched_by_hand_with_zoom_and_brush(open_window, tmp_path, monkeypatch):
    from gnometeca import rpgimages
    from gnometeca.ui.extractor import ImageExtractor
    _fake_pdf(monkeypatch)
    window, done, index = open_window(), [], tmp_path / "rpg.json"
    extractor = ImageExtractor(window, str(tmp_path / "libro.pdf"), [3], "Thor", done.append, index)
    extractor.present()
    pump(lambda: all(extractor.images), what="la página")
    assert not extractor.retouch_button.get_sensitive()
    extractor.selector.select((0.1, 0.05, 0.9, 0.95))
    pump(lambda: extractor.retouch_button.get_sensitive(), what="la vista previa")
    extractor.retouch_button.emit("clicked")
    pump(lambda: extractor.retouch is not None, what="el retoque")
    canvas = extractor.canvas
    pump(lambda: canvas.get_width() > 0 and not canvas._fit_pending, what="el lienzo")
    assert extractor.stack.get_visible_child_name() == "retouch" and extractor.brush_controls.get_visible()
    assert canvas.get_width() > extractor.get_width() * 0.5   # el sitio es para la imagen (con cualquier letra)
    assert not extractor.background_controls.get_visible() and not extractor.undo_button.get_sensitive()
    # zoom: lo que hay bajo el ratón no se mueve
    fitted, spot = canvas.zoom, canvas.to_image(100, 120)
    canvas.zoom_by(3, (100, 120))
    assert canvas.zoom == pytest.approx(fitted * 3) and canvas.to_image(100, 120) == pytest.approx(spot)
    assert extractor.zoom_label.get_text() == f"{round(canvas.zoom * 100)} %"
    canvas.fit()
    assert canvas.zoom == pytest.approx(fitted)
    wide, tall = extractor.retouch.size
    inside, corner = (wide // 2, tall // 2), (2, 2)
    assert extractor.retouch.alpha[inside[1], inside[0]] == 255 and extractor.retouch.alpha[corner[1], corner[0]] == 0
    extractor.brush.set_value(15)
    canvas.paint([(inside[0] - 30, inside[1]), (inside[0] + 30, inside[1])])   # borrar un hueco a mano
    assert extractor.retouch.alpha[inside[1], inside[0]] == 0 and extractor.undo_button.get_sensitive()
    extractor.restore_tool.set_active(True)
    canvas.paint([corner])   # y recuperar algo que el fondo se había llevado
    assert extractor.retouch.alpha[corner[1], corner[0]] == 255
    extractor.undo_button.emit("clicked")
    assert extractor.retouch.alpha[corner[1], corner[0]] == 0 and extractor.retouch.alpha[inside[1], inside[0]] == 0
    extractor.use_button.emit("clicked")
    pump(lambda: bool(done), what="que se guarde la imagen")
    saved = Image.open(rpgimages.path(index, done[0])).convert("RGBA")
    assert saved.getpixel((saved.width // 2, saved.height // 2))[3] == 0   # el retoque, guardado
    assert saved.getpixel((saved.width // 2, saved.height // 4))[3] == 255


def test_fitting_while_drawing_leaves_the_zoom_label_for_later():
    import cairo

    from gnometeca.retouch import Retouch
    from gnometeca.ui.retouchview import RetouchCanvas
    told = []
    canvas = RetouchCanvas(lambda: None, lambda: told.append(True))
    canvas.show(Retouch(Image.new("RGBA", (20, 20)), Image.new("RGBA", (20, 20))))   # aún sin tamaño: el ajuste queda para el pintado
    canvas.get_width = canvas.get_height = lambda: 200
    canvas._draw(canvas, cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)), 200, 200)
    assert not canvas._fit_pending and canvas.zoom == pytest.approx(9.6) and not told
    pump(lambda: bool(told), what="el aviso del zoom")
    assert told == [True]


def test_only_white_in_the_retouch_spares_the_outline(open_window, tmp_path, monkeypatch):
    from gnometeca.ui.extractor import ImageExtractor
    _fake_pdf(monkeypatch)
    window = open_window()
    extractor = ImageExtractor(window, str(tmp_path / "libro.pdf"), [3], "Thor", lambda _n: None, tmp_path / "r.json")
    extractor.present()
    pump(lambda: all(extractor.images), what="la página")
    extractor.selector.select((0.1, 0.05, 0.9, 0.95))
    pump(lambda: extractor.retouch_button.get_sensitive(), what="la vista previa")
    extractor.retouch_button.emit("clicked")
    pump(lambda: extractor.retouch is not None, what="el retoque")
    work, canvas = extractor.retouch, extractor.canvas
    assert canvas.only_paper is None and not extractor.white_controls.get_visible()
    extractor.only_white.set_active(True)
    assert canvas.only_paper == 40 and extractor.white_controls.get_visible()
    extractor.white_tolerance.set_value(55)
    assert canvas.only_paper == 55
    tall = work.size[1]
    row = tall // 2
    ink = next(x for x in range(work.size[0]) if work.colors[row, x].max() < 30)   # el contorno, a media altura
    extractor.brush.set_value(40)
    before = work.alpha[row, ink + 1]
    canvas.paint([(ink - 10, row), (ink + 40, row)])   # un trazo que cruza el contorno hacia dentro
    assert work.alpha[row, ink + 1] == before > 240              # la tinta se salva, tal como estaba
    assert work.alpha[row, ink + 30] == 0                        # el blanco de dentro, borrado
    extractor.restore_tool.set_active(True)   # recuperar no filtra: la casilla se apaga mientras tanto
    assert not extractor.only_white.get_sensitive() and not extractor.white_controls.get_visible()
    extractor.close()


def test_leaving_the_retouch_goes_back_to_the_selection(open_window, tmp_path, monkeypatch):
    from gnometeca.ui.extractor import ImageExtractor
    _fake_pdf(monkeypatch)
    window = open_window()
    extractor = ImageExtractor(window, str(tmp_path / "libro.pdf"), [3], "Thor", lambda _n: None, tmp_path / "r.json")
    extractor.present()
    pump(lambda: all(extractor.images), what="la página")
    extractor.selector.select((0.1, 0.05, 0.9, 0.95))
    pump(lambda: extractor.retouch_button.get_sensitive(), what="la vista previa")
    extractor.retouch_button.emit("clicked")
    pump(lambda: extractor.retouch is not None, what="el retoque")
    extractor._leave_retouch()
    assert extractor.retouch is None and extractor.stack.get_visible_child_name() == "page"
    assert extractor.background_controls.get_visible() and not extractor.brush_controls.get_visible()
    pump(lambda: extractor.retouch_button.get_sensitive(), what="la vista previa de nuevo")
    extractor.close()


def test_dragging_a_panel_to_the_end_never_crushes_the_centre(open_window):
    from gnometeca.ui.constants import CENTER_MIN_WIDTH
    window = open_window()
    window.characters_button.emit("clicked")
    settle()
    pump(lambda: window.preview.get_width() > 0, what="el panel")
    window.panel_paned.set_position(0)   # el divisor, arrastrado hasta el tope
    window.body.set_position(5000)       # y la columna de la portada, también
    for _turn in range(10):
        settle()
    pump(lambda: window.body.get_end_child().get_width() >= CENTER_MIN_WIDTH, what="que el centro conserve su mínimo")
    window.body.set_position(0)
    window._close_preview(None)


def test_edit_and_translate_are_round_icons_beside_the_flags_above_the_sections(open_window, monkeypatch):
    Gtk = window_module.Gtk
    monkeypatch.setattr(rpgrecordview, "spanish_interface", lambda: True)
    settings.RPG_TRANSLATIONS.unlink(missing_ok=True)
    stats = rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, 80, 60)
    record = rpgrecord.Record([rpgrecord.Member("THOR", stats, [("Real Name", "Donald Blake")],
                                                {"powers": [("Flight", "He flies far away.")]})])
    window = open_window()
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_load += 1
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    window._rpg_record(window._cat_load, holder, record, "x:1")
    settle()
    view = window._rpg_view
    edit, translator = buttons(view, "Editar")[0], buttons(view, "Traducir con Uatu")[0]
    assert edit.get_parent() is translator.get_parent()   # en la fila de las banderas
    assert all(button.has_css_class("circular") for button in (edit, translator))
    assert translator.get_icon_name() == "gnometeca-translate-symbolic"
    pump(lambda: edit.get_width() > 0, what="que se dibuje la fila")
    assert edit.get_width() == edit.get_height()   # redondos de verdad
    order = list(view.holder.observe_children())
    sections = [widget for widget in order if all_of(widget, Gtk.Expander)]
    assert edit.get_parent().get_parent() is view.controls and sections   # arriba, aparte de los apartados
    assert edit.compute_bounds(view)[1].get_y() < sections[0].compute_bounds(view)[1].get_y()
    assert order.index(sections[-1]) - order.index(sections[0]) == len(sections) - 1
    window._close_preview(None)


def test_a_known_record_shows_at_once_and_only_a_new_one_says_it_reads_the_pdf(open_window, tmp_path, monkeypatch):
    settings.RECORDS_DB.unlink(missing_ok=True)
    book = tmp_path / "MU1.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("ODIN", [1])]))
    read_go, thumb_go, reads = threading.Event(), threading.Event(), []

    def read(_path, _pages, **_more):
        reads.append(1)
        read_go.wait(10)
        return rpgrecord.Record([rpgrecord.Member("ODIN", background=[("Real Name", "Odin")],
                                                  texts={"powers": [("Flight", "He flies.")]})])

    def page(*_args):
        thumb_go.wait(10)
        return make_cover(1, (800, 1100))
    monkeypatch.setattr(rpgrecord, "read", read)
    monkeypatch.setattr(rpg, "page_image", page)
    window._cat_character, window._cat_titles = ("Odin", [], []), []
    window._cat_show_rpg(["ODIN"])
    thumb_go.set()
    pump(lambda: any(t.startswith("Leyendo el PDF por primera vez") for t in chat_texts(window.cat_scroll)),
         what="el aviso de la primera lectura")
    read_go.set()
    pump(lambda: "Odin" in chat_texts(window.cat_scroll) and hasattr(window, "_rpg_view"), what="la ficha")
    settle()
    thumb_go.clear()   # la segunda vez, ni se lee el PDF ni se espera a la miniatura
    window._cat_show_rpg(["ODIN"])
    pump(lambda: any("Flight" in t for t in chat_texts(window.cat_scroll)), timeout=5, what="la ficha al momento")
    assert len(reads) == 1 and not any(t.startswith("Leyendo el PDF") for t in chat_texts(window.cat_scroll))
    thumb_go.set()
    settle()
    window._close_preview(None)


def test_just_opening_the_window_does_not_rewrite_the_settings(open_window):
    window = open_window(backup_keep=7)
    written = settings.CONFIG_FILE.stat().st_mtime_ns
    pump(lambda: window.body.get_start_child().get_width() > 0, what="que se dibuje")
    for _turn in range(14):   # más que lo que tarda en recordar los anchos
        settle()
        time.sleep(0.08)
    assert settings.CONFIG_FILE.stat().st_mtime_ns == written   # sin cambios, sin escribir: si no, copia en cada cierre


def test_closing_hides_the_window_at_once_and_finishes_the_backup_behind(open_window, app, tmp_path, monkeypatch):
    from gnometeca import backup
    folder = tmp_path / "copias"
    window = open_window(backup_dir=str(folder))
    go, made = threading.Event(), []
    real = backup.create

    def slow(*args, **kwargs):
        go.wait(10)
        made.append(real(*args, **kwargs))
        return made[-1]
    monkeypatch.setattr(backup, "create", slow)
    window.close()
    # sin `settle`, que espera a los hilos: la copia sigue en marcha
    assert window.closing and not window.get_visible() and not made and window in app.get_windows()
    window.close()   # insistir no lanza otra copia
    go.set()
    pump(lambda: window not in app.get_windows(), what="que termine de cerrarse")
    assert len(made) == 1 and made[0].is_file()


def test_closing_with_nothing_new_to_copy_closes_at_once(open_window, app, tmp_path, monkeypatch):
    from gnometeca import backup
    window = open_window(backup_dir=str(tmp_path / "copias"))
    monkeypatch.setattr(backup, "unchanged_since_last", lambda _folder: True)
    monkeypatch.setattr(backup, "create", lambda *_a, **_k: pytest.fail("no había nada que copiar"))
    window.close()
    settle()
    assert window not in app.get_windows() and not window.closing


def test_unused_pictures_are_counted_and_only_they_go_to_the_trash(open_window, monkeypatch):
    from gnometeca.ui import backup as backup_ui
    window = open_window()
    folder = settings.RPG_INDEX.parent / "rpg-images"
    folder.mkdir(parents=True, exist_ok=True)
    for left in folder.glob("*"):
        left.unlink()
    used, old = folder / "0123456789abcdef.png", folder / "fedcba9876543210.png"
    for picture in (used, old):
        picture.write_bytes(b"x" * 1000)
    settings.RPG_INDEX.write_text(json.dumps({"volumes": [], "chosen": {}, "kept": {"libro": {"images": {"0:0": used.name}}}}))
    monkeypatch.setattr(backup_ui, "trash", lambda path: path.unlink())
    window._refresh_pictures()
    assert window.pictures_button.get_sensitive() and window.pictures_info.get_text().startswith("1 ")
    window._clean_pictures([old, used])   # aunque se pidiera, la que se usa no se toca
    assert used.is_file() and not old.exists() and not window.pictures_button.get_sensitive()
    used.unlink()
    settings.RPG_INDEX.unlink()


def test_your_own_picture_can_be_cut_again_and_what_was_transparent_stays_so(open_window, tmp_path, monkeypatch):
    from PIL import Image

    from gnometeca import rpgimages
    from gnometeca.ui.extractor import ImageExtractor
    _fake_pdf(monkeypatch)
    window = open_window()
    source = tmp_path / "figura.png"
    made = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    made.paste((200, 30, 30, 255), (50, 50, 150, 250))
    made.save(source)
    done, index = [], tmp_path / "datos" / "rpg.json"
    tool = ImageExtractor(window, str(tmp_path / "libro.pdf"), [1], "Hulk", done.append, index, picture=source)
    pump(lambda: tool.use_button.get_sensitive(), what="la vista previa")
    assert not tool.remove_background.get_active() and tool.back_to_pages.get_visible()
    tool._use()
    pump(lambda: bool(done), what="que se guarde")
    saved = Image.open(rpgimages.path(index, done[0])).convert("RGBA")
    assert saved.width < 120 and saved.getpixel((saved.width // 2, saved.height // 2))[3] == 255
    assert saved.getpixel((0, 0))[3] == 0
    settle()


def test_the_panel_can_take_the_centre_and_give_it_back(open_window):
    window = open_window()
    window.set_size_request(1800, 900)
    window._open_preview("Prueba", "", "native")
    pump(lambda: window.preview.get_width() > 0 and window.panel_paned.get_width() > 1500, what="el panel")
    for _turn in range(10):
        settle()
        time.sleep(0.05)
    narrow = window.preview.get_width()
    window.expand_button.set_active(True)
    pump(lambda: window.preview.get_width() > narrow + 200, what="que ocupe el centro")
    assert not window.body.get_visible()
    window.expand_button.set_active(False)
    pump(lambda: abs(window.preview.get_width() - narrow) <= 16, what="que vuelva")
    assert window.body.get_visible()
    window.expand_button.set_active(True)
    window._close_preview(None)
    assert window.body.get_visible() and not window.expand_button.get_active()


def test_dragging_the_panel_by_hand_cannot_reach_the_three_columns(open_window, tmp_path, monkeypatch):
    """Las tres columnas (RecordLayout en modo «wide») se reservan a «Ocupar también el centro»: arrastrando el
    panel a mano, desde cualquiera de los dos divisores, no se debe llegar a ese ancho."""
    from gnometeca.ui.recordlayout import RecordLayout
    lines = ["STATISTICS", *(f"{letter} EX(20)" for letter in "FASERIP"), "Health: 80", "Karma: 60"]
    monkeypatch.setattr(rpgrecord, "read", lambda _path, _pages, **_more: rpgrecord.parse(lines))
    monkeypatch.setattr(rpg, "page_image", lambda path, page, _upright=False: make_cover(page + 1, (600, 800)))
    book = tmp_path / "MU4 Gamer's Handbook.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window.set_size_request(1900, 900)
    window._cat_character, window._cat_titles = ("Maravilla", [], []), []
    window._cat_set_source("Wikipedia")
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime,
                                     [handbook.Entry("WONDER MAN", [215, 216])]))
    window._cat_set_source("Wikipedia")
    window._cat_source_buttons["Juego de rol"].emit("clicked")
    window.name_search.set_text("wonder")
    pump(lambda: bool(buttons(window.cat_scroll, "Wonder Man")), what="las sugerencias")
    buttons(window.cat_scroll, "Wonder Man")[0].emit("clicked")
    pump(lambda: window._rpg_view is not None and window._rpg_view.get_parent() is not None, what="las tablas")
    for _turn in range(20):
        settle()
        time.sleep(0.03)
    top = window.rpg_media[0].get_ancestor(RecordLayout)
    for divider in (window.panel_paned, window.body):
        divider.set_position(1)   # al mínimo, desde cualquiera de los dos divisores
        for _turn in range(20):
            settle()
            time.sleep(0.03)
        assert top.mode != "wide"
    window.expand_button.set_active(True)   # con el botón sí se llega: eso no lo toca el tope
    pump(lambda: top.mode == "wide", what="las tres columnas, a pantalla completa")


def test_a_handbook_page_keeps_its_detail_without_widening_the_panel(open_window):
    from PIL import Image

    from gnometeca.ui import handbook as ui_handbook
    open_window()
    Gtk = window_module.Gtk
    sheet = ui_handbook.Sheet(ui_handbook._texture(Image.new("RGB", (3000, 1500)), ui_handbook.SHARP_SIDE))
    assert sheet.texture.get_width() == 1260                       # el detalle
    assert sheet.measure(Gtk.Orientation.HORIZONTAL, -1)[:2] == (420, 420)
    assert sheet.measure(Gtk.Orientation.VERTICAL, 5000)[:2] == (210, 210)   # por ancho que sea el panel, no crece
    opened = []
    button = ui_handbook.zoom_button(sheet, "Ver", lambda: opened.append(1))
    assert button.get_cursor().get_name() == "zoom-in"
    button.emit("clicked")                                         # con un solo clic
    assert opened == [1]


def test_the_workshop_takes_a_spanish_name_and_finds_the_entry_by_it(open_window, tmp_path, monkeypatch):
    from gnometeca import translate
    shop = _workshop_form(open_window, tmp_path, monkeypatch).get_root()
    editor = shop.editors[0]
    editor.es_name.set_text("Dios del Trueno")
    assert shop.dirty and shop.save(reviewed=False) and not shop.dirty
    assert "Dios del Trueno" in translate.Translations(settings.RPG_TRANSLATIONS).names().values()
    shop.search.set_text("TRUÉNO")
    row = shop.rows.get_row_at_index(shop.current)
    assert shop._visible(row) and "Dios del Trueno" in shop.row_names[shop.current].get_text()
    shop.search.set_text("nada de esto")
    assert not shop._visible(row)
    settings.RPG_TRANSLATIONS.unlink()
    shop.baseline = None
    shop.destroy()
    settle()


def test_the_search_buttons_are_never_lost_when_the_center_narrows(open_window):
    window = open_window()
    settle()
    Gtk = window_module.Gtk
    line = window.characters_button.get_parent().get_parent()
    narrow, wide = line.measure(Gtk.Orientation.HORIZONTAL, -1)[:2]
    one = line.measure(Gtk.Orientation.VERTICAL, wide)[0]
    assert narrow < wide and line.measure(Gtk.Orientation.VERTICAL, narrow)[0] > one   # en dos líneas
    window._open_preview("Prueba", "", "native")
    settle()
    window.panel_paned.set_position(0)   # arrastrado hasta el tope
    pump(lambda: window.characters_button.get_height() > 0, what="la línea")
    for _turn in range(10):
        settle()
        time.sleep(0.05)
    bounds = window.characters_button.compute_bounds(line)[1]
    assert bounds.get_x() + bounds.get_width() <= line.get_width() + 1
    assert line.compute_bounds(window.body.get_end_child())[1].get_width() <= window.body.get_end_child().get_width() + 1
    window._close_preview(None)


def test_a_record_arranges_itself_by_the_width_it_gets(open_window):
    from gnometeca.ui.recordlayout import RecordLayout
    open_window()
    Gtk = window_module.Gtk

    def block(width, height):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(Gtk.Box(width_request=width, height_request=height))
        return box
    layout = RecordLayout(block(80, 30), block(420, 280), block(220, 100))
    for slot, height in ((layout.first, 500), (layout.second, 400), (layout.pages, 280)):
        slot.append(Gtk.Box(width_request=200, height_request=height))

    def places(width):
        mode, found, total = layout._plan(width)
        return mode, {part: (x, y) for part, x, y, *_size in found}, total
    mode, at, _total = places(500)
    assert mode == "narrow" and at[layout.side][0] == 0 and at[layout.side][1] > at[layout.media][1]
    assert at[layout.pages][1] > at[layout.second][1] > at[layout.first][1]
    mode, at, _total = places(800)
    assert mode == "medium" and at[layout.side] == (436, at[layout.media][1])   # pegados a la imagen
    mode, at, total = places(1300)
    assert mode == "wide" and at[layout.first][1] == at[layout.second][1] == 0
    assert at[layout.second][0] > at[layout.first][0] >= 436
    assert {at[part][0] for part in (layout.header, layout.media, layout.side, layout.pages)} == {0}
    assert total < places(500)[2]
    layout.media.set_visible(False)                      # una ficha sin lámina
    assert places(800)[0] == "narrow"


def test_the_left_column_of_a_wide_record_stays_while_you_scroll(open_window):
    from gnometeca.ui.recordlayout import RecordLayout
    open_window()
    Gtk = window_module.Gtk

    def block(width, height):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(Gtk.Box(width_request=width, height_request=height))
        return box
    layout = RecordLayout(block(80, 30), block(300, 150), block(200, 50))
    layout.first.append(Gtk.Box(height_request=2000))
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    outer.append(layout)
    scroller = Gtk.ScrolledWindow(child=outer)
    window = Gtk.Window(default_width=1200, default_height=600, child=scroller)
    window.present()
    pump(lambda: layout.get_width() >= 1100 and layout.mode == "wide", what="a lo ancho")
    settle()
    scroller.get_vadjustment().set_value(700)
    pump(lambda: layout.offset == 700, what="la columna, siguiendo")
    settle()
    assert abs(layout.header.compute_bounds(scroller)[1].get_y()) <= 1   # arriba, a la vista
    scroller.get_vadjustment().set_value(0)
    pump(lambda: layout.offset == 0, what="de vuelta")
    window.destroy()


def test_a_handbook_level_is_drawn_as_a_ladder(open_window):
    from gnometeca.ui import handbook as ui_handbook
    open_window()
    cell = ui_handbook.ladder("Sobrehumana, clase 100", "strength", 10, False)
    rungs, child = [], cell.rungs.get_first_child()
    while child is not None:
        rungs.append(child)
        child = child.get_next_sibling()
    assert len(rungs) == 12 and [r.has_css_class("rank-1") for r in rungs].count(True) == 1
    assert rungs[10].has_css_class("rung-here") and not rungs[11].has_css_class("rank-12")
    assert rungs[10].get_tooltip_text() == "11 de 12: Clase 100"
    assert chat_texts(cell)[0] == "Sobrehumana, clase 100"
    assert len(cell.legend) == 12 and cell.legend[0].get_text().startswith("1 · Por")
    assert cell.legend[10].get_text() == "11 · Clase 100  ◀"
    picked = {}
    pick = window_module.Window._level_pick
    editable = ui_handbook.ladder(None, "strength", 10, pick=pick(picked, "A/Strength", 10))
    buttons_ = []
    child = editable.rungs.get_first_child()
    while child is not None:
        buttons_.append(child)
        child = child.get_next_sibling()
    buttons_[3].emit("clicked")
    assert picked == {"A/Strength": 3} and buttons_[3].has_css_class("rung-here")
    assert not buttons_[10].has_css_class("rank-11")
    buttons_[3].emit("clicked")   # otra vez: vuelve el del libro
    assert picked == {} and buttons_[10].has_css_class("rung-here")


def test_the_workshop_names_each_book_like_the_version_row(open_window, tmp_path, monkeypatch):
    shop = _workshop_form(open_window, tmp_path, monkeypatch).get_root()
    volume, _entry = shop.entries[0]
    first = shop.rows.get_row_at_index(0)
    pump(lambda: first.get_header() is not None, what="el encabezado del libro")
    assert first.get_header().get_child().get_last_child().get_text() == shop.book_label(volume.path)
    assert shop.title_label.get_text().endswith(" · " + shop.book_label(volume.path))
    assert not shop.row_names[0].get_text().startswith("MU")


def test_each_form_shows_what_is_its_own(open_window, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)

    def figures(rank, number):
        return rpgrecord.Statistics([rpgrecord.Stat(rank, number)] * 7, number * 4, number * 3)
    member = rpgrecord.Member("THOR", figures("RM", 30), texts={
        "powers": [("Needless", "A magic sword."), ("Flight", "He flies.")]},
        form="Original", others=[rpgrecord.Form("Siegfried", figures("IN", 40))])
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([member]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "THOR")
    store.set_belongs(0, "Powers/Needless", [1])   # la espada es de Siegfried
    view = RecordView(window, rpgrecord.Record([member]), "thor", elements=store)
    holder.append(view)
    settle()
    assert store.belongs(0) == {"Powers/Needless": [1]} and "Powers" in view.others
    assert not view.others["Powers"].get_expanded()   # plegado
    open_folds(view)   # para ver dentro, incluido el apartado «Poderes» (plegado de serie)
    settle()
    assert "Forma: Siegfried" in chat_texts(view)
    # el contacto se añade como un bloque más (ya no hay una vía aparte para «lo tuyo» sin texto que lo respalde)
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.add_block(0, "contacts")
    settle()
    shop.editors[0].texts["contacts"][0][0].set_text("Frigga")
    shop.editors[0].texts["contacts"][0][1].get_buffer().set_text("Su madre.")
    settle()
    assert shop.collect().members[0].texts["contacts"] == [("Frigga", "Su madre.")]
    assert shop.save(reviewed=False)
    settle()
    shop.destroy()
    member.texts["contacts"] = [("Frigga", "Su madre.")]   # lo que el Taller acaba de guardar, en la ficha ya abierta
    store.set_belongs(0, "Contacts/Frigga", [0])   # solo le interesa a Thor, no a Siegfried
    view.redraw()
    settle()
    assert "Contacts" not in view.others
    view.form_picker.set_selected(1)
    settle()
    assert "Powers" not in view.others and "Contacts" in view.others


def test_a_powers_title_and_chip_stay_together_even_in_a_wide_panel(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    member = rpgrecord.Member("THOR", texts={"powers": [("Mjolnir", "His hammer.")]})
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    holder.set_size_request(1800, -1)   # un panel ancho de verdad: ahí es donde se nota el hueco elástico mal puesto
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "THOR")
    store.save(0, [boosts.Element("Mjolnir", block="Powers/Mjolnir", level="UN 100")])
    view = RecordView(window, rpgrecord.Record([member]), "thor", elements=store)
    holder.append(view)
    settle()
    pump(lambda: view.get_width() > 1000, what="que el panel se ensanche")
    open_folds(view)   # Poderes viene plegado de serie: hace falta para medir su contenido
    settle()
    fold = next(e for e in view.block_folds
               if any(label.get_label() == "Mjolnir" for label in all_of(e.get_label_widget(), Gtk.Label)))
    label_widget = fold.get_label_widget()
    title = next(lbl for lbl in all_of(label_widget, Gtk.Label) if not lbl.has_css_class("title-chip"))
    chip = next(lbl for lbl in all_of(label_widget, Gtk.Label) if lbl.has_css_class("title-chip"))
    button = next(iter(all_of(label_widget, Gtk.Button)))
    # recién desplegado el apartado, el título puede tardar un ciclo más en medirse de verdad
    pump(lambda: title.compute_bounds(view)[1].get_width() > 0, what="que el título se mida")
    _ok1, title_bounds = title.compute_bounds(view)
    _ok2, chip_bounds = chip.compute_bounds(view)
    _ok3, button_bounds = button.compute_bounds(view)
    # el chip, pegado a los iconos (no con todo el ancho libre por en medio)...
    assert button_bounds.get_x() - (chip_bounds.get_x() + chip_bounds.get_width()) < 20
    # ... y el hueco elástico se lo queda el tramo entre el título y ese grupo
    assert chip_bounds.get_x() - (title_bounds.get_x() + title_bounds.get_width()) > 1000


def test_clicking_a_ranked_chip_opens_where_it_falls_in_the_three_scales(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui import rpgscale
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    member = rpgrecord.Member("THOR", texts={"powers": [("Mjolnir", "His hammer.")]})
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "THOR")
    # con un solo dato propio (el nivel), la banda no se repite (ya lo dice el chip de su título): con dos, sí
    store.save(0, [boosts.Element("Mjolnir", block="Powers/Mjolnir", level="UN 100", material="CL1000")])
    view = RecordView(window, rpgrecord.Record([member]), "thor", elements=store)
    holder.append(view)
    settle()
    open_folds(view)   # Poderes viene plegado de serie
    # la misma banda que ya se ve bajo la imagen (issue #45): pulsarla despliega debajo dónde cae, sin una tabla de
    # rangos aparte. La envuelve un Gtk.Box (rpgscale.wrap): el propio dato es un Gtk.Label seleccionable, y poner el
    # gesto ahí no basta (su gesto de selección de texto se queda con el clic antes de que llegue al nuestro, visto
    # al probarlo a mano). Solo en esta banda propia, no en el chip de cabecera (se quitó de ahí: se pedía que se
    # desplegara a su mismo ancho, no en un popover que puede salirse del margen de la ficha).
    # con dos datos propios (nivel y material), el mismo texto sale también en el chip de la cabecera (uno por
    # dato, issue #45): la banda que nos interesa es la de la tabla propia, no esa («meta-value», no «title-chip»)
    chip = next(label for label in all_of(view, Gtk.Label)
               if label.get_text() == "Cósmico 1000 · CL1000" and label.has_css_class("meta-value"))
    hook = chip.get_parent()
    assert hook.get_cursor() is not None   # el cursor de mano, puesto por rpgscale.wrap
    assert not hook.scale_revealer.get_reveal_child()
    hook.open_scale_strip()
    settle()
    assert hook.scale_revealer.get_reveal_child()
    strip = next(iter(all_of(hook.scale_revealer, rpgscale.ScaleStrip)))
    assert strip.value_rank == "CL1000" and strip.typical_rank == "TY"


def test_a_power_with_only_a_level_still_gets_its_own_ranked_band(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui import rpgscale
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    member = rpgrecord.Member("THOR", texts={"powers": [("Telepathy", "His other power.")]})
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "THOR")
    # con un solo dato propio (el nivel) la tabla «Datos propios» solía descartarse del todo (ya lo decía el chip
    # de su título): eso dejaba a este poder sin banda y, con ella, sin forma de abrir las tres escalas (bug visto
    # al probarlo a mano). La banda tiene que verse igual con uno o con varios datos propios.
    store.save(0, [boosts.Element("Telepathy", block="Powers/Telepathy", tipos=["alteration"], level="UN 100")])
    view = RecordView(window, rpgrecord.Record([member]), "thor", elements=store)
    holder.append(view)
    settle()
    open_folds(view)   # Poderes viene plegado de serie
    chip = next(label for label in all_of(view, Gtk.Label)
               if label.get_text() == "Sobrenatural · UN 100" and label.has_css_class("meta-value"))
    hook = chip.get_parent()
    assert hook.scale_revealer is not None
    hook.open_scale_strip()
    settle()
    strip = next(iter(all_of(hook.scale_revealer, rpgscale.ScaleStrip)))
    assert strip.value_rank == "UN"


def test_a_manifestations_switch_shows_the_blocks_translated_title_and_keeps_applying(
        open_window, tmp_path, monkeypatch):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    monkeypatch.setattr(rpgrecordview, "spanish_interface", lambda: True)
    numbers = [("RM", 30), ("EX", 20), ("EX", 20), ("EX", 20), ("GD", 10), ("EX", 20), ("RM", 30)]
    stats = rpgrecord.Statistics([rpgrecord.Stat(rank, number) for rank, number in numbers], 90, 60)
    member = rpgrecord.Member(
        "THOR", stats, texts={"powers": [("Belt of Strength", "He always wears it.")]},
        es_texts={"powers": [("Cinturón de fuerza", "Siempre lo lleva puesto.")]})
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "THOR")
    store.save(0, [boosts.Element(
        "Belt of Strength", block="Powers/Belt of Strength", mods={"S": 1}, gear=True,
        children=[boosts.Element("Retirada del cinturón de fuerza", situation="Retirar cinturón de fuerza",
                                  mods={"E": -2})])])
    view = RecordView(window, rpgrecord.Record([member]), "thor", elements=store)
    holder.append(view)
    settle()
    # el título del bloque, traducido (no el que se guardó al crearse): «Mjolnir» no delataría este fallo por
    # llamarse igual en los dos idiomas, pero «Belt of Strength» sí (issue #45)
    assert "Cinturón de fuerza" in chat_texts(view) and "Belt of Strength" not in chat_texts(view)
    assert "Retirar cinturón de fuerza" in chat_texts(view)   # la manifestación, tal como la escribiste
    # los dos primeros son los de la fila de Características (uno por el poder, otro por su manifestación); los
    # otros dos, los mismos interruptores repetidos junto a cada uno en su propia tarjeta
    assert len(view.switches) == 4
    before = view.chart.steps[3]   # Resistencia (E), antes de activar la manifestación
    view.switches[1].set_active(True)   # la manifestación: «Retirar cinturón de fuerza»
    settle()
    assert view.chart.steps[3] == before - 2   # se aplica, no se queda solo marcada
    view.redraw()   # el fallo se perdía aquí: `self.applied` la descartaba por no mirar los hijos de `mine`
    settle()
    assert view.switches[1].get_active() and view.chart.steps[3] == before - 2


def test_a_powers_title_chip_only_shows_the_level_of_the_form_you_are_viewing(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)

    def figures(rank, number):
        return rpgrecord.Statistics([rpgrecord.Stat(rank, number)] * 7, number * 4, number * 3)
    member = rpgrecord.Member("SURFER", figures("RM", 30), texts={"powers": [("Teleport", "He teleports.")]},
                              form="Original", others=[rpgrecord.Form("Divino X", figures("IN", 40))])
    window = open_window()
    book = tmp_path / "MU6.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("SURFER", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "SURFER")
    # el mismo bloque, repartido en dos de las tuyas, cada una de una forma distinta (como «Teletransportación»)
    store.save(0, [boosts.Element("Teleport", block="Powers/Teleport", level="UN 100", forms=[0]),
                   boosts.Element("Teleport", block="Powers/Teleport", level="SHX 150", forms=[1])])
    view = RecordView(window, rpgrecord.Record([member]), "surfer", elements=store)
    holder.append(view)
    settle()

    def chip_values():
        fold = next(e for e in view.block_folds
                   if any(label.get_label() == "Teleport" for label in all_of(e.get_label_widget(), Gtk.Label)))
        return {label.get_label() for label in all_of(fold.get_label_widget(), Gtk.Label)
               if label.has_css_class("title-chip")}
    assert chip_values() == {"Sobrenatural · UN 100"}   # el picker empieza en la forma 0 («Original»)
    view.form_picker.set_selected(1)
    settle()
    assert chip_values() == {"Divino X · SHX 150"}   # y no los dos a la vez


def test_a_manifestations_level_only_shows_up_under_the_form_you_are_viewing(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)

    def figures(rank, number):
        return rpgrecord.Statistics([rpgrecord.Stat(rank, number)] * 7, number * 4, number * 3)
    member = rpgrecord.Member("SURFER", figures("RM", 30), texts={"powers": [("Teleport", "He teleports.")]},
                              form="Original", others=[rpgrecord.Form("Divino X", figures("IN", 40))])
    window = open_window()
    book = tmp_path / "MU6.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("SURFER", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "SURFER")
    # ya fundido (como hace «Unificar» en el Taller): un «Nivel» por forma, cada uno con la suya
    store.save(0, [boosts.Element("Teleport", block="Powers/Teleport", children=[
        boosts.Element("Nivel", kind="power", tipos=["alteration"], level="UN 100", forms=[0]),
        boosts.Element("Nivel", kind="power", tipos=["alteration"], level="SHX 150", forms=[1])])])
    view = RecordView(window, rpgrecord.Record([member]), "surfer", elements=store)
    holder.append(view)
    settle()
    # solo el apartado «Poderes» (plegado de serie): la manifestación de otra forma debe seguir plegada
    next(e for e in view.section_folds if e.get_label_widget() is not None
        and e.get_label_widget().get_text() == "Poderes").set_expanded(True)
    settle()

    others_key = "manifestation:Powers/Teleport:0"
    # mientras está plegado, lo que cuelga dentro ni siquiera se ve al recorrer el árbol: no hace falta más para
    # saber que no se enseñan las dos a la vez
    assert others_key in view.others and not view.others[others_key].get_expanded()
    assert "Sobrenatural · UN 100" in chat_texts(view) and "Divino X · SHX 150" not in chat_texts(view)
    assert any("1 de otra forma" in text for text in chat_texts(view))
    view.form_picker.set_selected(1)
    settle()
    assert "Divino X · SHX 150" in chat_texts(view) and "Sobrenatural · UN 100" not in chat_texts(view)
    assert others_key in view.others and not view.others[others_key].get_expanded()
    view.others[others_key].set_expanded(True)   # y, si lo despliegas, ahí está la de la otra forma
    settle()
    assert "Sobrenatural · UN 100" in chat_texts(view) and "Forma: Original" in chat_texts(view)


def test_a_defense_manifestation_has_its_own_guard_and_only_shows_up_under_its_form(open_window, tmp_path, monkeypatch):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)

    def figures(rank, number):
        return rpgrecord.Statistics([rpgrecord.Stat(rank, number)] * 7, number * 4, number * 3)
    member = rpgrecord.Member("SURFER", figures("RM", 30), texts={"powers": [("Skin", "His skin.")]},
                              form="Original", others=[rpgrecord.Form("Divino X", figures("IN", 40))])
    window = open_window()
    book = tmp_path / "MU6.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("SURFER", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([member]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "SURFER")
    # ya con una guarda propia, de todas las formas (como «Piel de armadura» de Thanos de verdad): la Forma solo
    # se marca en la manifestación que se añade a mano, abajo
    store.save(0, [boosts.Element("Skin", block="Powers/Skin", tipos=["defense"], children=[
        boosts.Element("", tipos=["defense"], guard_kind="resistance", level="EX", guard_types=["mental"])])])
    view = RecordView(window, rpgrecord.Record([member]), "surfer", elements=store)
    holder.append(view)
    settle()
    # se edita desde el Taller (la ficha normal solo muestra, traduce y maqueta)
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    # una manifestación de Defensa es ella misma la guarda: ni guard_section (guardas-hijas), ni una lista
    next(b for b in all_of(form, Gtk.Button) if b.get_label() == "+ Manifestación").emit("clicked")
    settle()
    form.tipo_buttons["defense"].set_active(True)
    assert form.manifestation_guard is not None and form.manifestation_guard.get_visible()
    assert not form.guard_rows
    form.element_fields["name"].set_text("Piel de dios")
    form.guard_kind_buttons["protection"].set_active(True)
    form.guard_type_checks["physical"].set_active(True)
    form.element_fields["level"].set_text("MN 75")
    form.element_forms[0].set_active(True)
    form.keep_element.emit("clicked")
    settle()
    next(b for b in all_of(form, Gtk.Button) if b.get_label() == "+ Manifestación").emit("clicked")
    settle()
    form.tipo_buttons["defense"].set_active(True)
    form.element_fields["name"].set_text("Piel de dios blanco")
    form.guard_kind_buttons["resistance"].set_active(True)
    form.guard_type_checks["energy"].set_active(True)
    form.element_fields["level"].set_text("AM 50")
    form.element_forms[1].set_active(True)
    form.keep_element.emit("clicked")
    settle()
    shop.block_window.close()
    settle()
    shop.destroy()
    view.redraw()
    settle()
    saved = next(element for element in store.load(0) if element.name == "Skin")
    manifestations = [child for child in saved.children if child.tipo == "defense" and child.forms]
    assert {(m.guard_kind, m.level, tuple(m.guard_types), tuple(m.forms)) for m in manifestations} == {
        ("protection", "MN 75", ("physical",), (0,)), ("resistance", "AM 50", ("energy",), (1,))}
    # la guarda sin Forma (de siempre) se ve en las dos; la de cada manifestación, solo en la suya
    defense = {(row.kind, row.protection, row.resistance) for row in view.summary["defense"]}
    assert defense == {("mental", "", "EX"), ("physical", "MN 75", "")}
    view.form_picker.set_selected(1)
    settle()
    defense = {(row.kind, row.protection, row.resistance) for row in view.summary["defense"]}
    assert defense == {("mental", "", "EX"), ("energy", "", "AM 50")}


def test_turning_off_same_in_all_forms_moves_damage_to_a_column_per_form(open_window, tmp_path, monkeypatch):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)

    def figures(rank, number):
        return rpgrecord.Statistics([rpgrecord.Stat(rank, number)] * 7, number * 4, number * 3)
    member = rpgrecord.Member("SURFER", figures("RM", 30), texts={"powers": [("Blast", "His blast.")]},
                              form="Original", others=[rpgrecord.Form("Divino X", figures("IN", 40))])
    window = open_window()
    book = tmp_path / "MU6.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("SURFER", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([member]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "SURFER")
    store.save(0, [boosts.Element("Blast", block="Powers/Blast", tipos=["attack"], damage="RM 30")])
    view = RecordView(window, rpgrecord.Record([member]), "surfer", elements=store)
    holder.append(view)
    settle()
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    next(b for b in all_of(form, Gtk.Button) if b.get_tooltip_text() == "Editar este elemento").emit("clicked")
    settle()
    form = shop.block_elements
    # con dos formas, «Igual en todas las formas» empieza activo: el daño sigue en su casilla única hasta apagarlo
    assert form.same_in_all_forms.get_active()
    assert form.single_widgets["damage"].get_visible()
    assert not form.by_form_boxes["damage"].get_visible()
    form.same_in_all_forms.set_active(False)
    assert not form.single_widgets["damage"].get_visible()
    assert form.by_form_boxes["damage"].get_visible()
    form.by_form_fields["damage"][0].set_text("RM 30")
    form.by_form_fields["damage"][1].set_text("SHX 150")
    form.keep_element.emit("clicked")
    settle()
    shop.block_window.close()
    settle()
    shop.destroy()
    saved = next(element for element in store.load(0) if element.name == "Blast")
    assert saved.damage == ""   # la casilla única no se queda con el valor de antes al pasar a formas
    assert saved.by_form == {"0": {"damage": "RM 30"}, "1": {"damage": "SHX 150"}}
    assert boosts.value_for_form(saved, "damage", 0) == "RM 30"
    assert boosts.value_for_form(saved, "damage", 1) == "SHX 150"


def test_the_record_shows_a_powers_own_level_for_the_chosen_form_and_marks_it_as_varying(
        open_window, tmp_path, monkeypatch):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)

    def figures(rank, number):
        return rpgrecord.Statistics([rpgrecord.Stat(rank, number)] * 7, number * 4, number * 3)
    member = rpgrecord.Member("SURFER", figures("RM", 30), texts={"powers": [("Blast", "His blast.")]},
                              form="Original", others=[rpgrecord.Form("Divino X", figures("IN", 40))])
    window = open_window()
    book = tmp_path / "MU6.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("SURFER", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([member]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "SURFER")
    # el daño de Blast cambia de una forma a otra; sin forma propia, sin dato (issue #45)
    store.save(0, [boosts.Element("Blast", block="Powers/Blast", tipos=["attack"],
                                  by_form={"0": {"damage": "RM 30"}, "1": {"damage": "SHX 150"}})])
    view = RecordView(window, rpgrecord.Record([member]), "surfer", elements=store)
    holder.append(view)
    settle()
    blast = next(row for row in view.summary["powers"] if row.name == "Blast")
    assert blast.damage == "RM 30" and blast.varies_by_form
    view.form_picker.set_selected(1)
    settle()
    blast = next(row for row in view.summary["powers"] if row.name == "Blast")
    assert blast.damage == "SHX 150" and blast.varies_by_form


def test_one_resistance_covers_several_types(open_window, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", texts={"powers": [("Invulnerability", "He is tough.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Invulnerability"].emit("clicked")
    settle()
    form.tipo_buttons["defense"].set_active(True)
    form.add_guard("resistance")
    _kind, worth, checks, other = form.guard_rows[0]
    worth.set_text("EX")
    checks["heat"].set_active(True)
    checks["cold"].set_active(True)
    other.set_text("vacío")
    form.keep_element.emit("clicked")
    settle()
    assert form.elements.load(0)[0].tipo == "defense"
    saved = form.elements.load(0)[0].children[0]
    assert (saved.guard_kind, saved.level, saved.guard_types, saved.guard_other) == (
        "resistance", "EX", ["heat", "cold"], "vacío")
    # el rótulo se queda corto (sin el detalle de contra qué, que no empuje el panel): va en un desplegable aparte
    assert "Resistencia" in chat_texts(form)
    hint = next(button for button in all_of(form, Gtk.MenuButton) if button.get_tooltip_text() == "Contra qué")
    assert hint.get_popover().get_child().get_text() == "fuego o calor, frío, vacío"
    shop.block_window.close()
    settle()
    shop.destroy()


def test_choosing_a_tipo_shows_its_own_fields_and_opens_the_part_it_belongs_to(open_window, tmp_path, monkeypatch):
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", texts={"powers": [("Mjolnir", "His hammer.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Mjolnir"].emit("clicked")
    settle()
    # «General» es la pestaña de partida, plegado hasta que se pide otra
    assert form.editor_notebook.get_current_page() == form._editor_pages["general"]
    assert sorted(form.tipo_buttons) == ["alteration", "attack", "defense"]
    assert not any(button.get_active() for button in form.tipo_buttons.values())   # ninguno marcado de partida
    assert not form.element_fields["damage"].get_parent().get_visible()
    form.tipo_buttons["attack"].set_active(True)
    assert form.editor_notebook.get_current_page() == form._editor_pages["data"]   # elegir «Ataque» abre «Datos»
    assert (form.element_fields["damage"].get_parent().get_visible()
           and not form.element_fields["material"].get_parent().get_visible())
    form.element_fields["damage"].set_text("EX 20")
    form.keep_element.emit("clicked")
    settle()
    assert form.elements.load(0)[0].tipo == "attack" and form.elements.load(0)[0].damage == "EX 20"
    shop.block_window.close()
    settle()
    shop.destroy()


def test_turning_on_a_second_aspect_keeps_the_first_ones_data_like_mjolnir(open_window, tmp_path, monkeypatch):
    # Mjolnir: Ataque (lo lanzas) y Alteración (te da vuelo) a la vez; activar uno no apaga ni oculta el otro
    # (issue #45): ya no se pierde de vista lo que tenía antes, a diferencia del selector de tipo único de antes
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", texts={"powers": [("Mjolnir", "His hammer.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Mjolnir"].emit("clicked")
    settle()
    form.tipo_buttons["alteration"].set_active(True)   # marcas su parte de Alteración: te da fuerza extra
    form.element_fields["F"].set_value(2)
    form.tipo_buttons["attack"].set_active(True)   # y, a la vez, su parte de Ataque: lo lanzas
    assert form.tipo_buttons["alteration"].get_active()   # activar Ataque no ha apagado Alteración
    form.element_fields["damage"].set_text("RM 30")
    form.keep_element.emit("clicked")
    settle()
    saved = form.elements.load(0)[0]
    assert sorted(saved.tipos) == ["alteration", "attack"]
    assert saved.damage == "RM 30" and saved.mods == {"F": 2}   # ninguna de las dos se ha perdido
    shop.block_window.close()
    settle()
    shop.destroy()


def test_turning_off_an_aspect_with_data_asks_before_clearing_it(open_window, tmp_path, monkeypatch):
    # apagar un aspecto con datos propios pide confirmación antes de borrarlos (issue #45); el diálogo necesita
    # una ventana de verdad como padre, no el Box del formulario (bug visto al probar a mano: «dialog.choose»
    # exigía un Gtk.Window y recibía un BlockElements)
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", texts={"powers": [("Mjolnir", "His hammer.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Mjolnir"].emit("clicked")
    settle()
    form.tipo_buttons["attack"].set_active(True)
    form.element_fields["damage"].set_text("RM 30")

    def fake_choose(button):
        def choose(dialog, parent, _cancellable, callback, *_args):
            assert parent is None or isinstance(parent, Gtk.Window)   # nunca el Box del formulario
            callback(dialog, button)
        return choose
    monkeypatch.setattr(Gtk.AlertDialog, "choose_finish", lambda _dialog, result: result)
    monkeypatch.setattr(Gtk.AlertDialog, "choose", fake_choose(0))   # «Cancelar»
    form.tipo_buttons["attack"].set_active(False)
    settle()
    assert form.tipo_buttons["attack"].get_active() and form.element_fields["damage"].get_text() == "RM 30"
    monkeypatch.setattr(Gtk.AlertDialog, "choose", fake_choose(1))   # «Apagar»
    form.tipo_buttons["attack"].set_active(False)
    settle()
    assert not form.tipo_buttons["attack"].get_active() and form.element_fields["damage"].get_text() == ""
    shop.block_window.close()
    settle()
    shop.destroy()


def test_gear_is_marked_separately_from_the_aspects(open_window, tmp_path, monkeypatch):
    # «gear» no es uno de los aspectos (boosts.TIPOS): el formulario tiene que poder marcarlo y desmarcarlo
    # aparte, no solo heredarlo sin poder tocarlo (issue #45)
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", texts={"powers": [("Mjolnir", "His hammer.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Mjolnir"].emit("clicked")
    settle()
    assert not form.gear_check.get_active()
    form.gear_check.set_active(True)
    form.element_fields["level"].set_text("EX 20")   # con algo más puesto: no se descarta por quedar vacío
    form.keep_element.emit("clicked")
    settle()
    saved = form.elements.load(0)[0]
    assert saved.gear and saved.level == "EX 20"
    Gtk = window_module.Gtk
    next(b for b in all_of(form, Gtk.Button) if b.get_tooltip_text() == "Editar este elemento").emit("clicked")
    settle()
    assert form.gear_check.get_active()   # lo que se guardó se recupera al reabrir
    form.gear_check.set_active(False)   # se desmarca igual que se marca, no es irreversible
    form.keep_element.emit("clicked")
    settle()
    saved = form.elements.load(0)[0]
    assert not saved.gear and saved.level == "EX 20"
    shop.block_window.close()
    settle()
    shop.destroy()


def test_choosing_defense_with_nothing_of_its_own_yet_still_offers_a_guard_to_add(open_window, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", texts={"powers": [("Invulnerability", "He is tough.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Invulnerability"].emit("clicked")
    settle()
    form.tipo_buttons["defense"].set_active(True)
    assert not form.guard_rows   # sin ninguna guarda todavía
    add = next(b for b in all_of(form, Gtk.Button) if b.get_label() == "+ Protección")
    assert add.get_parent().get_visible()
    add.emit("clicked")
    kind, worth, checks, _other = form.guard_rows[0]
    worth.set_text("EX")
    checks["heat"].set_active(True)
    form.keep_element.emit("clicked")
    settle()
    assert kind == "protection"
    saved = form.elements.load(0)[0].children[0]
    assert (saved.guard_kind, saved.level, saved.guard_types) == ("protection", "EX", ["heat"])
    shop.block_window.close()
    settle()
    shop.destroy()


def test_a_lone_level_does_not_repeat_under_its_own_title_chip(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    member = rpgrecord.Member("THOR", texts={"powers": [("Fuerza", "He is strong."), ("Garras", "He cuts.")]})
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "THOR")
    store.save(0, [boosts.Element("Fuerza", block="Powers/Fuerza", level="UN 100"),
                   boosts.Element("Garras", block="Powers/Garras", level="EX 20", damage="RM 30")])
    view = RecordView(window, rpgrecord.Record([member]), "thor", elements=store)
    holder.append(view)
    settle()
    open_folds(view)   # Poderes viene plegado de serie
    texts = chat_texts(view)
    at = texts.index("Sobrenatural · UN 100")   # el chip de «Fuerza»: nada de «Nivel» a su alrededor, no se repite
    # entre el chip y la imagen van los rótulos de aspecto, siempre con texto, nunca solo el icono (issue #45)
    assert texts[at - 1] == "Fuerza" and texts[at + 1 : at + 5] == ["At", "Def", "Alt", "Eq"]
    assert texts[at + 5] == "Sin imagen" and texts[at + 6] == "He is strong."
    assert "Nivel" in texts[texts.index("Garras") :]   # «Garras» tiene algo más: sigue con su propia fila


def test_a_power_without_a_picture_still_shows_editar_y_quitar_next_to_its_placeholder(
        open_window, tmp_path, monkeypatch):
    from gnometeca import boosts
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", texts={"powers": [("Fuerza", "He is strong.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.elements.save(0, [boosts.Element("Fuerza", block="Powers/Fuerza", level="UN 100")])
    form.redraw()
    settle()
    # en el taller (reordenable), sin ninguna imagen, editar y quitar siguen con su tarjeta
    buttons = [b for b in all_of(form, Gtk.Button)
               if b.get_tooltip_text() in ("Editar este elemento", "Quitar este elemento")]
    assert len(buttons) == 2
    shop.block_window.close()
    settle()
    shop.destroy()


def test_the_vehicle_quick_fill_offers_a_vehicles_own_body_control_and_speed(open_window, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("THOR", texts={"powers": [("Glider", "His board.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Glider"].emit("clicked")
    settle()
    fill = next(b for b in all_of(form, Gtk.Button) if b.get_label() == "+ Vehículo")
    assert fill.get_visible()   # ya no depende de ningún aspecto: un vehículo no usa los aspectos (issue #45)
    fill.emit("clicked")
    assert [name.get_text() for name, _worth, _line in form.stat_rows] == ["Cuerpo", "Control", "Velocidad"]
    form.stat_rows[0][1].set_text("20")
    form.keep_element.emit("clicked")
    settle()
    assert form.elements.load(0)[0].stats == [("Cuerpo", "20")]
    shop.block_window.close()
    settle()
    shop.destroy()


def test_a_migrated_vehicles_own_columns_are_not_shown_as_powers_it_grants(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    member = rpgrecord.Member("SURFER", texts={"powers": [("Board", "His board.")]})
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("SURFER", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "SURFER")
    # tras la migración (`boosts.migrate_tipos`): Cuerpo/Control/Velocidad ya no van en `stats`, sino en hijos con
    # su propio aspecto («alteración», como cualquier dato suelto convertido), y el vehículo ya es explícito
    store.save(0, [boosts.Element("Tabla de surf cósmica", block="Powers/Board", vehicle=True, children=[
        boosts.Element("Cuerpo", tipos=["alteration"], level="AM"),
        boosts.Element("Control", tipos=["alteration"], level="CL5000"),
        boosts.Element("Velocidad", tipos=["alteration"], level="CL5000")])])
    view = RecordView(window, rpgrecord.Record([member]), "surfer", elements=store)
    holder.append(view)
    settle()
    assert [(row.name, row.speed) for row in view.summary["vehicles"]] == [("Board", "CL5000")]
    assert not view.summary.get("powers")   # Cuerpo/Control/Velocidad no son poderes que otorgue, son del vehículo


def test_a_power_with_several_tipos_shows_an_icon_for_each(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    member = rpgrecord.Member("PUNISHER", texts={"powers": [("Pistol", "His gun.")]})
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("PUNISHER", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "PUNISHER")
    # marcado como equipamiento a mano (de antes de este cambio): un dato de ataque (el daño) lo marca, además, como Ataque
    store.save(0, [boosts.Element("Pistol", block="Powers/Pistol", damage="GD 10", gear=True)])
    # un vehículo tuyo, marcado a mano como equipamiento: con una guarda, también Defensa
    store.save(0, [*store.load(0), boosts.Element(
        "Furgoneta de batalla", gear=True, vehicle=True,
        children=[boosts.Element("", tipos=["defense"], guard_kind="protection", level="AM")])])
    view = RecordView(window, rpgrecord.Record([member]), "punisher", elements=store)
    holder.append(view)
    settle()

    def marked(widget, tooltip):
        return [button for button in all_of(widget, Gtk.Button)
                if button.get_tooltip_text() == tooltip and button.has_css_class("tipo-marked")]

    def unmarked(widget, tooltip):
        return [button for button in all_of(widget, Gtk.Button)
                if button.get_tooltip_text() == tooltip and button.has_css_class("tipo-unmarked")]
    # los cuatro botones de tipo van siempre, de solo lectura (su estado viene del tipo, ya no se marcan a mano)
    pistol_box = view.block_boxes["Powers/Pistol"]
    assert len(marked(pistol_box, "Ataque")) == 1 and len(marked(pistol_box, "Equipamiento")) == 1
    assert len(unmarked(pistol_box, "Defensa")) == 1 and len(unmarked(pistol_box, "Alteración")) == 1
    van_at = next(at for at, found in enumerate(view.mine) if found.name == "Furgoneta de batalla")
    van_fold = next(e for e in view.block_folds if e.get_child() is view.block_boxes[f"own:{van_at}"])
    assert len(marked(van_fold, "Defensa")) == 1 and len(marked(van_fold, "Equipamiento")) == 1


def test_personal_data_change_with_the_form(open_window, tmp_path, monkeypatch):
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)

    def figures(rank, number):
        return rpgrecord.Statistics([rpgrecord.Stat(rank, number)] * 7, number * 4, number * 3)
    member = rpgrecord.Member("THOR", figures("RM", 30), background=[("Occupation", "Doctor")],
                              texts={"powers": [("Needless", "A magic sword.")]},
                              form="Original", others=[rpgrecord.Form("Siegfried", figures("IN", 40))])
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([member]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "THOR")
    view = RecordView(window, rpgrecord.Record([member]), "thor", elements=store)
    holder.append(view)
    settle()
    open_folds(view)   # Datos personales viene plegado de serie
    # los datos personales por forma se corrigen en el taller, no desde la ficha
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.editors[0].table_picker.set_selected(2)
    shop.editors[0].form_boxes["1"]["Occupation"][1].get_buffer().set_text("Guerrero")
    assert shop.save(reviewed=False)
    settle()
    shop.destroy()
    assert store.form_data(0) == {"1": {"Occupation": {"es": "Guerrero"}}}
    view.redraw()
    settle()
    assert "Guerrero" not in chat_texts(view)
    view.form_picker.set_selected(1)
    settle()
    assert "Guerrero" in chat_texts(view)


def test_workshop_keeps_a_table_for_each_form_and_follows_removed_forms(open_window, tmp_path, monkeypatch):
    shop = _workshop_form(open_window, tmp_path, monkeypatch).get_root()
    buttons(shop.editors[0], "+ Otra forma")[0].emit("clicked")
    settle()
    editor = shop.editors[0]
    editor.forms[1].abilities[0].set_text("AM")
    assert shop.save(False)
    shop._change(lambda _record: None)   # se repinta: ahora las formas difieren
    settle()
    editor = shop.editors[0]
    english, spanish, _before = editor.form_boxes["1"]["Real Name"]
    assert english.text == "Odin"   # viene rellena con la del libro
    spanish.get_buffer().set_text("Padre de todos")
    assert shop.dirty and shop.save(False)
    volume, entry = shop.entries[0]
    assert shop.fixes.form_data(volume.path, entry.pages, 0) == {"1": {"Real Name": {"es": "Padre de todos"}}}
    editor = shop.editors[0]
    editor.forms_book.set_current_page(0)
    buttons(editor, "Quitar esta forma")[0].emit("clicked")
    settle()
    assert shop.save(False) and shop.fixes.form_data(volume.path, entry.pages, 0)["0"]


def test_form_tabs_can_be_dragged_to_reorder_them(open_window, tmp_path, monkeypatch):
    shop = _workshop_form(open_window, tmp_path, monkeypatch).get_root()
    editor = shop.editors[0]
    buttons(editor, "+ Otra forma")[0].emit("clicked")
    settle()
    editor = shop.editors[0]   # la ficha se repinta entera al añadir una forma
    first, second = editor.forms
    second.name.set_text("Rey de Asgard")
    assert editor.forms_book.get_tab_label(first).get_text() == "Base"   # sin nombre, la primera
    assert editor.forms_book.get_tab_label(second).get_text() == "Rey de Asgard"
    editor.forms_book.reorder_child(second, 0)   # arrastrar la segunda pestaña a la primera posición
    assert editor.forms == [second, first]   # el orden de guardado sigue al de las pestañas
    assert editor.forms_book.get_tab_label(second).get_text() == "Rey de Asgard"   # con nombre, no se renumera
    assert editor.forms_book.get_tab_label(first).get_text() == "Forma 2"   # sin nombre, lleva el número nuevo
    assert shop.save(False)
    assert shop.collect().members[0].form == "Rey de Asgard"   # la primera forma es la que se guarda suelta


def test_my_collection_stays_first_when_a_ficha_is_used(open_window, tmp_path):
    from gnometeca.identify import Candidate
    window = open_window()
    mine = Candidate("JLA", "Colección", 1.0, str(tmp_path), path=tmp_path / "jla.cbz")
    window._show_candidates([Candidate("Otra", "GCD", url="u1"), mine])
    assert window.candidates[0] is mine
    chosen = Candidate("JLA #1", "GCD", url="u2", extra={"issue_id": "7"})
    window._show_gcd_candidate(chosen)
    settle()
    assert window.candidates[:2] == [mine, chosen] and window.selected is chosen
    assert window.results.get_selected_row().get_index() == 1


def test_the_powers_section_starts_with_a_summary(open_window, tmp_path, monkeypatch):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    member = rpgrecord.Member("THOR", texts={"powers": [("Invulnerability", "Tough."), ("Mjolnir", "A hammer.")]})
    window = open_window()
    book = tmp_path / "MU2.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THOR", [3])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([member]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "THOR")
    store.save(0, [boosts.Element("Invulnerability", block="Powers/Invulnerability",
                                  children=[boosts.Element("", tipos=["defense"], guard_kind="resistance",
                                                           level="EX", guard_types=["cold"])]),
                   # como «Mjolnir»: dos de los tuyos en el mismo bloque (uno sin datos, otro con ellos), cada uno
                   # con un dato con rango distinto (el daño y, aparte, el nivel): el título los recoge todos
                   boosts.Element("Mjolnir", block="Powers/Mjolnir"),
                   boosts.Element("Mjolnir", block="Powers/Mjolnir", damage="UN", reach="3", gear=True,
                                  stats=[("Nivel", "AM")],
                                  children=[boosts.Element(
                                      "Tabla de surf cósmica",
                                      children=[boosts.Element("", tipos=["defense"], guard_kind="resistance",
                                                               level="AM")],
                                      stats=[("Control", "CL3000"), ("Velocidad", "CL3000")])]),
                   boosts.Element("Santuario II", gear=True, stats=[("Cuerpo", "MN"), ("Control", "MN"),
                                                                    ("Velocidad", "CL3000")])])
    view = RecordView(window, rpgrecord.Record([member]), "thor", elements=store)
    holder.append(view)
    settle()
    assert [row.name for row in view.summary["powers"]] == ["Invulnerability"]
    assert [row.name for row in view.summary["gear"]] == ["Mjolnir"]
    assert [(row.name, row.speed) for row in view.summary["vehicles"]] == [("Santuario II", "CL3000")]
    assert "Vehículos" in chat_texts(view)
    assert view.summary["defense"][0].resistance == "EX"
    texts = chat_texts(view)
    assert {"Nivel", "Daño", "Alcance"} <= set(texts)
    assert {"Resumen de poderes", "Defensa", "Frío", "Equipamiento"} <= set(texts)
    view.summary_links["Powers/Mjolnir"].emit("clicked")
    settle()
    # un poder del libro, con dos de los tuyos en su bloque (uno sin datos, otro con ellos) y dos datos con rango
    # distinto entre los dos (el daño y el nivel): el título de su pliegue los recoge todos, no solo el primero
    mjolnir_fold = next(e for e in view.block_folds
                        if isinstance(e.get_label_widget(), Gtk.Box) and
                        any(label.get_label() == "Mjolnir" for label in all_of(e.get_label_widget(), Gtk.Label)))
    # con varios datos no hay un único color para todo el título: sin teñir, y cada dato en su propia banda
    assert not any(mjolnir_fold.get_label_widget().has_css_class(f"rank-{n}") for n in range(1, 19))
    mjolnir_labels = all_of(mjolnir_fold.get_label_widget(), Gtk.Label)
    assert {label.get_label() for label in mjolnir_labels if label.has_css_class("rank-9")} == {"Nivel"}
    assert {label.get_label() for label in mjolnir_labels if label.has_css_class("rank-11")} == {"Daño"}
    # el nivel de cada banda, en un chip a la derecha (letra reducida), con el mismo rótulo que el de un solo dato
    mjolnir_chips = {label.get_label() for label in mjolnir_labels if label.has_css_class("title-chip")}
    assert mjolnir_chips == {"Asombroso · AM 50", "Sobrenatural · UN 100"}
    # una manifestación con varios datos a la vez (como un vehículo): una banda por cada uno, del color de su
    # propio nivel (no de un único color para toda la manifestación)
    surf_fold = next(e for e in view.manifestation_folds
                     if any(label.get_label() == "Tabla de surf cósmica"
                            for label in all_of(e.get_label_widget(), Gtk.Label)))
    surf_labels = all_of(surf_fold.get_label_widget(), Gtk.Label)
    assert {label.get_label() for label in surf_labels if label.has_css_class("rank-16")} == {"Control", "Velocidad"}
    assert {label.get_label() for label in surf_labels if label.has_css_class("rank-9")} == {"Resistencia"}
    surf_chips = {label.get_label() for label in surf_labels if label.has_css_class("title-chip")}
    assert surf_chips == {"Cósmico 3000 · CL3000", "Asombroso · AM 50"}
    assert "Tabla de surf cósmica" in chat_texts(view)
    # una manifestación: cuelga sangrada bajo su poder en el resumen, sin tocar el nombre del propio poder; se añade
    # desde el Taller (la ficha normal solo muestra, traduce y maqueta)
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    next(b for b in all_of(form, Gtk.Button) if b.get_label() == "+ Manifestación").emit("clicked")
    settle()
    form.element_fields["name"].set_text("Piel de dios")
    form.element_fields["level"].set_text("MN")
    # su nombre y descripción también se pueden traducir, como «Cuándo se aplica» (issue #45)
    form.element_fields["name_en"].set_text("Godskin")
    form.element_fields["text_en"].set_text("His invulnerable hide.")
    form.keep_element.emit("clicked")
    settle()
    view.redraw()
    settle()
    assert [row.name for row in view.summary["powers"]] == ["Invulnerability"]
    assert [child.name for row in view.summary["powers"] for child in row.children] == ["Piel de dios"]
    assert view.summary["defense"][0].origins == [("Powers/Invulnerability", "Invulnerability")]
    assert view.summary_links["Powers/Invulnerability"].get_tooltip_text() == "Ir a «Invulnerability»"
    assert "Piel de dios" in chat_texts(view) and "Godskin" not in chat_texts(view)
    assert [manifestation.name for element in store.load(0) for manifestation in element.children
            if element.name == "Invulnerability" and manifestation.tipo != "defense"] == ["Piel de dios"]
    view._language(True)
    settle()
    assert "Godskin" in chat_texts(view) and "Piel de dios" not in chat_texts(view)
    view._language(False)
    settle()
    view._language(True)   # con la bandera del original: contra qué, en inglés
    settle()
    english = set(chat_texts(view))   # y los rótulos, también los que se guardaron como datos
    assert {"Cold", "Body", "Speed"} <= english
    assert not {"Frío", "Resumen de poderes", "Cuerpo", "Vehículos", "Poderes"} & english
    assert [row.name for row in view.summary["vehicles"]] == ["Santuario II"]
    # plegar/desplegar todo: afecta a todos los apartados (aquí, el de «Powers») y a las manifestaciones
    powers_fold = next(e for e in view.section_folds
                       if e not in view.manifestation_folds and e is not view.others.get("Powers"))
    powers_fold.set_expanded(False)
    view.manifestation_folds[0].set_expanded(False)
    next(b for b in all_of(view, Gtk.Button) if b.get_tooltip_text() == "Desplegar todo").emit("clicked")
    settle()
    assert view.manifestation_folds[0].get_expanded() and powers_fold.get_expanded()
    next(b for b in all_of(view, Gtk.Button) if b.get_tooltip_text() == "Plegar todo").emit("clicked")
    settle()
    assert not view.manifestation_folds[0].get_expanded() and not powers_fold.get_expanded()
    powers_fold.set_expanded(True)
    for fold in view.block_folds:   # cada poder se puede plegar aparte; para seguir editando, se reabren todos
        fold.set_expanded(True)
    view.manifestation_folds[0].set_expanded(True)   # plegada de serie
    settle()
    # el marco de su tarjeta se tiñe del color de su nivel (MN: décimo de la rampa, sin cabecera «Datos» por tarjeta)
    cards = [box for box in all_of(view, Gtk.Box) if box.has_css_class("element-card")]
    assert any(card.has_css_class("rank-10") for card in cards)
    # el título de «Invulnerability» (con un dato EX, sexto de la rampa) ya es su propio pliegue, coloreado del
    # todo, con el nivel en un chip que se ve aunque esté plegado
    invulnerability_fold = next(e for e in view.block_folds
                                if isinstance(e.get_label_widget(), Gtk.Box) and
                                e.get_label_widget().has_css_class("rank-6"))
    invulnerability_fold.set_expanded(False)
    settle()
    # en inglés (la ficha original, en curso): el chip también lo sigue, como ya hace cada fila de datos
    assert "Invulnerability" in chat_texts(view) and "Excellent · EX 20" in chat_texts(view)
    # plegada, no se ve el texto del libro (no hay un segundo marco suelto, sin color, repitiendo nombre y texto)
    assert "Tough." not in chat_texts(view)
    invulnerability_fold.set_expanded(True)   # para seguir mirando dentro (la manifestación cuelga de aquí)
    settle()
    assert chat_texts(view).count("Tough.") == 1
    form.manifestation_folds[0].set_expanded(True)   # plegada de serie: hay que abrirla para ver sus botones
    settle()
    next(b for b in all_of(form, Gtk.Button) if b.get_tooltip_text() == "Editar esta manifestación").emit("clicked")
    settle()
    assert form.element_fields["name"].get_text() == "Piel de dios"
    form._open_manifestation(None)
    shop.block_window.close()
    settle()
    shop.destroy()
    view._language(False)
    settle()
    assert "Resumen de poderes" in chat_texts(view)
    # lo tuyo, con varios niveles a la vez (un vehículo): una banda por cada dato, del color de su propio nivel
    # (no de un único color para todo el título)
    vehicle_at = next(at for at, found in enumerate(view.mine) if found.name == "Santuario II")
    vehicle_fold = next(e for e in view.block_folds if e.get_child() is view.block_boxes[f"own:{vehicle_at}"])
    assert not any(vehicle_fold.get_label_widget().has_css_class(f"rank-{n}") for n in range(1, 19))
    vehicle_labels = all_of(vehicle_fold.get_label_widget(), Gtk.Label)
    assert {label.get_label() for label in vehicle_labels if label.has_css_class("rank-10")} == {"Cuerpo", "Control"}
    assert {label.get_label() for label in vehicle_labels if label.has_css_class("rank-16")} == {"Velocidad"}
    vehicle_chips = {label.get_label() for label in vehicle_labels if label.has_css_class("title-chip")}
    assert vehicle_chips == {"Monstruoso · MN 75", "Cósmico 3000 · CL3000"}
    # plegado, no se ven sus botones de editar/quitar (van dentro, como los de un poder del libro)
    vehicle_fold.set_expanded(False)
    settle()
    assert not any(b.get_tooltip_text() == "Quitar este elemento" and b.is_ancestor(vehicle_fold)
                  for b in all_of(view, Gtk.Button))


def test_forms_compare_powers_levels_are_marked_and_words_replaced(open_window, tmp_path, monkeypatch):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk

    stats = rpgrecord.Statistics([rpgrecord.Stat("EX", 20) for _letter in rpgrecord.ABILITIES], 80, 60, "GD", 0)
    member = rpgrecord.Member("THANOS", stats, form="Base", others=[rpgrecord.Form("Wraith", rpgrecord.Statistics([rpgrecord.Stat("RM", 30)] * 7, 120, 90))],
                              texts={"powers": [("Blast", "Thanos has Amazing blasts."),
                                                ("Flight", "Thanos flies.")]})
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    window = open_window()
    (book := tmp_path / "x.pdf").write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("THANOS", [1])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([member]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    settle()
    store = ElementStore(settings.RPG_INDEX, str(book), [1], "THANOS")
    store.save(0, [boosts.Element("Blast", block="Powers/Blast", level="AM", forms=[0]),
                   boosts.Element("Blast", block="Powers/Blast", level="UN", forms=[1]),
                   boosts.Element("Cubo", text="Thanos con fuerza monstruosa.", stats=[("Nivel", "EX")], forms=[1])])
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    view = RecordView(window, rpgrecord.Record([member]), "thanos", elements=store)
    holder.append(view)
    settle()
    for fold in view.section_folds:   # plegado, su contenido no cuelga de él
        fold.set_expanded(True)
    settle()
    assert any(label.get_text() == "Thanos has Amazing blasts." for label in all_of(view, Gtk.Label))
    view.versus_picker.set_selected(1)
    settle()
    assert ("powers", "Blast", "level", "UN") in view.summary_versus
    assert "solo en «Wraith»" in chat_texts(view)
    assert "+2 CS  UN 100 " in chat_texts(view)
    # las palabras se sustituyen desde el taller, solo en la traducción española y en lo que has añadido: el
    # inglés no se toca (es el nombre del libro, no el tuyo)
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    # ya traducido (a medias: el nombre en inglés se coló sin traducir, como haría una traducción automática)
    blocks = shop.editors[0].texts["powers"]
    blocks[0][3].get_buffer().set_text("Thanos tiene ráfagas asombrosas.")
    blocks[1][3].get_buffer().set_text("Thanos vuela.")
    shop.editors[0].replace_old.set_text("thanos")
    shop.editors[0].replace_new.set_text("Tanos")
    shop.editors[0].replace_button.emit("clicked")
    settle()
    collected = shop.collect().members[0]
    assert [text for _title, text in collected.texts["powers"]] == [
        "Thanos has Amazing blasts.", "Thanos flies."]
    assert [text for _title, text in collected.es_texts["powers"]] == [
        "Tanos tiene ráfagas asombrosas.", "Tanos vuela."]
    assert shop.save(reviewed=False)
    settle()
    shop.destroy()
    assert store.load(0)[2].text == "Tanos con fuerza monstruosa."
    member.texts["powers"] = [("Blast", "Thanos has Amazing blasts."), ("Flight", "Thanos flies.")]
    view.redraw()
    settle()
    for fold in view.section_folds:
        fold.set_expanded(True)
    settle()
    assert any(label.get_text().startswith("Thanos has") for label in all_of(view, Gtk.Label))


def test_your_situations_and_data_names_have_an_english_version(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    window = open_window()
    (book := tmp_path / "x.pdf").write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("WATCHER", [1])]))
    settle()
    store = ElementStore(settings.RPG_INDEX, str(book), [1], "WATCHER")
    store.save(0, [boosts.Element("Telepathy", block="Powers/Telepathy", situation="Con luna",
                                  mods={"F": 1}, stats=[("Nivel (Mortales)", "AM")])])
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    member = rpgrecord.Member("WATCHER", texts={"powers": [("Telepathy", "Reads minds.")]})
    view = RecordView(window, rpgrecord.Record([member]), "watcher", elements=store)
    holder.append(view)
    settle()
    view._open_element(("Powers/Telepathy", 0))
    settle()
    view.element_fields["situation_en"].set_text("Under the moon")
    (said,) = view.stat_english.values()
    said.set_text("Level (Mortals)")
    view.keep_element.emit("clicked")
    settle()
    assert [row.name for row in view.summary["powers"]] == ["Telepathy (Mortales)"]
    view._language(True)
    settle()
    assert [row.name for row in view.summary["powers"]] == ["Telepathy (Mortals)"]
    for fold in view.section_folds:
        fold.set_expanded(True)
    settle()
    assert {"Under the moon", "Level (Mortals)"} <= set(chat_texts(view))
    assert store.load(0)[0].situation == "Con luna"


def test_long_texts_marked_as_lists_are_laid_out(open_window):
    from gnometeca.ui.rpgrecordview import RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    story = "He knows these: - Shield (O): it protects him. - Bolt (U): it reaches far." + " And so on." * 30
    member = rpgrecord.Member("STRANGE", texts={"history": [("", story)]})
    window = open_window()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    view = RecordView(window, rpgrecord.Record([member]), "strange")
    holder.append(view)
    settle()
    for fold in view.section_folds:
        fold.set_expanded(True)
    settle()
    assert any("\n• Bolt (U): it reaches far." in label.get_text() for label in all_of(view, Gtk.Label))


def test_long_prose_is_laid_out_by_the_assistant_only_when_asked_and_kept_if_you_want(open_window, monkeypatch):
    from gnometeca import layouts, translate
    from gnometeca.ui.rpgrecordview import RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX, settings.LAYOUTS):
        path.unlink(missing_ok=True)
    story = " ".join(f"Sentence number {n} tells a part of a very long story with no marks." for n in range(1, 12))
    member = rpgrecord.Member("STRANGE", texts={"history": [("", story)]})
    asked = []
    monkeypatch.setattr(translate, "ask", lambda _c, _w, prompt, *_a: asked.append(prompt) or '[[[6, "p"]]]')
    window = open_window()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    view = window._rpg_view = RecordView(window, rpgrecord.Record([member]), "strange")
    holder.append(view)
    view.original = True
    view.redraw()

    def broken():
        for fold in view.section_folds:
            fold.set_expanded(True)
        settle()
        return any("marks.\n\nSentence number 6" in label.get_text() for label in all_of(view, Gtk.Label))
    assert not asked and not broken()
    view.layout_button.emit("clicked")
    pump(lambda: window._layout_drafts, what="el reparto del asistente")
    settle()
    assert broken() and not settings.LAYOUTS.exists()   # a la vista, sin guardar
    view.layout_discard.emit("clicked")
    settle()
    assert not broken() and not window._layout_drafts
    view.layout_button.emit("clicked")
    pump(lambda: window._layout_drafts, what="otra vez")
    settle()
    view.layout_save.emit("clicked")
    settle()
    assert broken() and layouts.Layouts(settings.LAYOUTS).get(story)
    view.layout_forget.emit("clicked")
    settle()
    assert not broken() and not layouts.Layouts(settings.LAYOUTS).get(story)


def test_long_prose_can_be_laid_out_in_the_handbook_and_in_comicvine_too(open_window, monkeypatch):
    from gnometeca import handbook, layouts, translate
    from gnometeca.ui import cvpanel
    Gtk = window_module.Gtk
    for path in (settings.LAYOUTS, settings.HANDBOOK_TRANSLATIONS, settings.COMICVINE_TRANSLATIONS):
        path.unlink(missing_ok=True)

    def story(who):
        return " ".join(f"Sentence number {n} about {who} goes on and on with no marks." for n in range(1, 14))
    monkeypatch.setattr(translate, "ask", lambda *_a: '[[[6, "p"]]]')
    window = open_window()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)

    def broken(who):
        settle()
        return any(f"marks.\n\nSentence number 6 about {who}" in label.get_text()
                   for label in all_of(window.cat_scroll, Gtk.Label))

    def asked(who):
        window.layout_button.emit("clicked")
        pump(lambda: window._layout_drafts, what="el reparto")
        settle()
        assert broken(who)
        window.layout_save.emit("clicked")
        settle()
        assert broken(who) and layouts.Layouts(settings.LAYOUTS).get(story(who))
        window.layout_forget.emit("clicked")
        settle()
        assert not broken(who)
    sections = [handbook.Section("Powers and abilities", [("Powers", story("Thor"))])]
    window._handbook_record(window._cat_load, holder, sections, original=True)
    assert not broken("Thor")
    asked("Thor")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(box)
    ficha = window.cv_ficha = cvpanel._Ficha(window._cat_load)
    ficha.original = True
    ficha.add([("p", story("Hela"))], Gtk.Box(orientation=Gtk.Orientation.VERTICAL))
    box.append(ficha.bar)
    box.append(ficha.units[0].body)
    window._cv_render(ficha)
    assert not broken("Hela")
    asked("Hela")


def test_an_object_gives_powers_and_boosts_and_a_boost_can_start_on(open_window, tmp_path):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RPG_TRANSLATIONS, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    stats = rpgrecord.Statistics([rpgrecord.Stat("EX", 20)] * 7, 80, 60)
    member = rpgrecord.Member("MOON KNIGHT", stats, texts={"powers": [("Ankh", "A charm.")]})
    window = open_window()
    book = tmp_path / "MU3.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("MOON KNIGHT", [3])]))
    settle()
    window._open_preview("Ficha de personaje", "", "catalog")
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    store = ElementStore(settings.RPG_INDEX, str(book), [3], "MOON KNIGHT")
    store.save(0, [boosts.Element("Ankh", block="Powers/Ankh", mods={"I": 3}, default_on=True),
                   boosts.Element("Ankh", block="Powers/Ankh", damage="GD 10", gear=True),
                   boosts.Element("Ankh", block="Powers/Ankh",
                                  children=[boosts.Element("Sentido del peligro", level="MN 75", grant="yes")])])
    view = RecordView(window, rpgrecord.Record([member]), "moon", elements=store)
    holder.append(view)
    settle()
    assert view.switches[0].get_active() and view.chart.steps[5] != view.chart.steps[4]   # la mejora, ya puesta
    assert [(row.name, row.note) for row in view.summary["powers"]] == [("Sentido del peligro", "por: Ankh")]
    carried = view.summary["gear"]
    assert [row.name for row in carried] == ["Ankh"] and carried[0].damage == "GD 10"
    assert carried[0].note == "otorga: Sentido del peligro · Intuición +3CS"
    assert "por: Ankh" in chat_texts(view)
    view.switches[0].set_active(False)
    settle()
    assert not any(switch.get_active() for switch in view.switches)   # apagada se queda
    # puedes decir que no es un poder que dé el objeto
    view._open_manifestation(("Powers/Ankh", 2, 0))
    settle()
    assert view.grant_check.get_active() and not view.default_check.get_active()
    view.grant_check.set_active(False)
    view.keep_element.emit("clicked")
    settle()
    assert store.load(0)[2].children[0].grant == "no" and not view.summary.get("powers")
    assert store.load(0)[0].default_on


def test_a_power_can_affect_someone_else_instead_of_your_own_character(open_window, tmp_path, monkeypatch):
    from gnometeca import boosts
    from gnometeca.ui.rpgrecordview import ElementStore, RecordView
    Gtk = window_module.Gtk
    for path in (settings.RECORDS_DB, settings.RPG_INDEX):
        path.unlink(missing_ok=True)
    book = tmp_path / "MU5.pdf"
    book.write_bytes(b"%PDF")
    status = book.stat()
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), status.st_size, status.st_mtime, [handbook.Entry("KHAN", [4])]))
    monkeypatch.setattr(rpgrecord, "read", lambda *_a, **_k: rpgrecord.Record([
        rpgrecord.Member("KHAN", texts={"powers": [("Throne", "His chair.")]})]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (900, 1300)))
    shop = taller.Workshop(window)
    shop.present()
    shop.open_entry(0)
    pump(lambda: shop.baseline is not None and shop.pages.pages and not shop.pages.opening, what="la ficha")
    settle()
    shop.edit_block(0, "powers", 0)
    settle()
    form = shop.block_elements
    form.block_buttons["Powers/Throne"].emit("clicked")
    settle()
    assert form.affects_buttons["self"].get_active() and not form.affects_buttons["other"].get_active()
    form._show_editor_part("boost")
    form.affects_buttons["other"].set_active(True)
    form.element_fields["affects_other"].set_text("Control mental: Viuda Negra pierde el control de sus acciones")
    form.keep_element.emit("clicked")
    settle()
    saved = form.elements.load(0)[0]
    assert saved.affects_other == "Control mental: Viuda Negra pierde el control de sus acciones"
    assert not saved.mods and saved.health is None and saved.karma is None and not saved.default_on
    # vuelves a «Personaje»: el texto libre se vacía al guardar y puedes rellenar lo de siempre
    next(b for b in all_of(form, Gtk.Button) if b.get_tooltip_text() == "Editar este elemento").emit("clicked")
    settle()
    assert not form.affects_buttons["self"].get_active() and form.affects_buttons["other"].get_active()
    form.affects_buttons["self"].set_active(True)
    form.element_fields["F"].set_value(2)
    form.keep_element.emit("clicked")
    settle()
    saved = form.elements.load(0)[0]
    assert saved.mods == {"F": 2} and not saved.affects_other
    shop.block_window.close()
    settle()
    shop.destroy()
    # en la ficha normal (solo muestra, traduce y maqueta) el interruptor sí vive, cuando aplica a ti
    store = ElementStore(settings.RPG_INDEX, str(book), [4], "KHAN")
    member = rpgrecord.Member("KHAN", texts={"powers": [("Throne", "His chair.")]})
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    window._open_preview("Ficha de personaje", "", "catalog")
    view = RecordView(window, rpgrecord.Record([member]), "khan", elements=store)
    holder.append(view)
    settle()
    open_folds(view)   # Poderes viene plegado de serie
    assert any(switch.get_tooltip_text() == "Aplicar esta mejora a las características"
              for switch in all_of(view, Gtk.Switch))
    store.save(0, [boosts.decode({"name": "Throne", "block": "Powers/Throne",
                                  "affects_other": "Control mental: Viuda Negra pierde el control de sus acciones"})])
    view.redraw()
    settle()
    # sin interruptor de aplicarlo a uno mismo: no hay otro personaje que trackear en la ficha
    assert not any(switch.get_tooltip_text() == "Aplicar esta mejora a las características"
                  for switch in all_of(view, Gtk.Switch))
    texts = chat_texts(view)
    assert "Efecto" in texts and "Afecta a" in texts
    assert "Control mental: Viuda Negra pierde el control de sus acciones" in texts
    window._close_preview(None)


def test_a_wrong_wikipedia_article_can_be_replaced_and_the_choice_is_remembered(open_window, monkeypatch):
    from gnometeca import wikipedia
    settings.WIKIPEDIA_CHOICES.unlink(missing_ok=True)
    window = open_window()
    loaded = []
    monkeypatch.setattr(window, "_cat_load_article", loaded.append)
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_character = ("Caballero Luna", [], [])
    window._cat_wiki_picker("Caballero Luna", "Caballero Luna",
                            [Article("Caballero Luna (serie)", "Una serie.", "u1"),
                             Article("Moon Knight", "Un personaje.", "u2")])
    settle()
    assert window.wiki_search_entry.get_text() == "Caballero Luna" and "Un personaje." in chat_texts(window.cat_scroll)
    window.wiki_results[1].emit("clicked")
    assert loaded[-1].title == "Moon Knight"
    assert wikipedia.Choices(settings.WIKIPEDIA_CHOICES).get("Caballero Luna (II)").title == "Moon Knight"
    window._cat_search_wikipedia("Caballero Luna")   # ya no pregunta ni busca
    assert [article.title for article in loaded] == ["Moon Knight", "Moon Knight"]
    settings.WIKIPEDIA_CHOICES.unlink()


def test_characters_offers_what_is_typed_in_identify_without_searching_it(open_window):
    window = open_window()
    window.query.set_text("Thor")
    window.characters_button.emit("clicked")
    settle()
    assert window.characters_entry.get_text() == ""   # solo se ofrece
    assert window.characters_suggestion.label_widget.get_text() == "Sugerencia: «Thor»"
    window.characters_suggestion.emit("clicked")
    settle()
    assert window.characters_entry.get_text() == "Thor" and window.characters_suggestion is None
    window.query.set_text("")
    window.characters_entry.set_text("")
    window.characters_button.emit("clicked")
    settle()
    assert window.characters_suggestion is None


def test_ranks_name_the_book_only_on_hover_and_resources_look_like_the_rest(app):
    from gnometeca.ui import rpgrecordview
    stats = rpgrecord.Statistics([rpgrecord.Stat("CL1000", 1000)] * 7, 4000, 3000, "CL3000", "")
    table = rpgrecordview._statistics_table(stats)
    cells = {label.get_text(): label.get_tooltip_text() for label in labels(table)}
    assert cells["Cósmico 1000 · CL1000"] == "Cósmico 1000 · Class 1000 · CL1000"
    assert cells["Cósmico 3000 · CL3000"] == "Cósmico 3000 · Class 3000 · CL3000"
    plain = rpgrecordview._statistics_table(rpgrecord.Statistics([rpgrecord.Stat("MN", 75)] * 7, 300, 225, "", ""))
    assert {label.get_text(): label.get_tooltip_text() for label in labels(plain)}["Monstruoso · MN 75"] == (
        "Monstruoso · Monstrous · MN 75")


def test_the_assistant_greets_before_getting_the_task(open_window, comic, tmp_path, monkeypatch):
    fake_opencode(tmp_path, monkeypatch)
    window = open_window(prompt="identifica {image}", assistant_name="Thor", assistant_personality="noble")
    load(window, comic)
    window.ask_button.emit("clicked")
    chat = window.assistant_box
    pump(lambda: chat.entry.get_sensitive(), what="el saludo y la búsqueda")
    sent = [json.loads(line)["params"]["prompt"] for line in (tmp_path / "acp.log").read_text().splitlines()
            if '"session/prompt"' in line]
    assert len(sent) == 2
    assert "bienvenida" in sent[0][0]["text"] and "identifica" not in sent[0][0]["text"]
    assert [part["type"] for part in sent[0]] == ["text"]   # el saludo va sin la portada
    assert "identifica" in sent[1][0]["text"] and any(part["type"] == "image" for part in sent[1])
    window._close_preview(None)


def test_without_quota_the_greeting_says_so_and_the_cover_stays(open_window, comic, tmp_path, monkeypatch):
    fake_opencode(tmp_path, monkeypatch)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    window = open_window(prompt="identifica {image}", assistant_name="Thor", assistant_personality="sin cuota")
    load(window, comic)
    window.ask_button.emit("clicked")
    chat = window.assistant_box
    pump(lambda: quota.message() in chat_texts(chat) and not chat.busy, what="el aviso de cuota")
    assert not chat.sent_first and buttons(chat, "Identificar con este modelo")
    window._close_preview(None)


def test_assistant_templates_are_imported_used_and_deleted(open_window, tmp_path):
    settings.ASSISTANTS_INDEX.unlink(missing_ok=True)
    (tmp_path / "thor_personalidad.txt").write_text("noble", encoding="utf-8")
    (tmp_path / "thor_avatar.txt").write_text(":MWM:", encoding="utf-8")
    window = open_window()
    window.import_persona(tmp_path / "thor_personalidad.txt")
    assert [item.name for item in window.persona_items] == ["Thor"]
    window.persona_use.emit("clicked")
    settle()
    assert window.settings.assistant_name == "Thor" and window.persona_view.get_buffer().get_char_count() == 5
    assert window.settings.assistant_background.endswith(".txt") and Path(window.settings.assistant_background).is_file()
    window.persona_delete.emit("clicked")   # la confirmación, aceptada sola en las pruebas
    settle()
    assert window.persona_items == [] and window.settings.assistant_background == ""


def test_powers_go_folded_below_the_short_sections_and_the_summary_opens_them(open_window, tmp_path, monkeypatch):
    Gtk = window_module.Gtk
    window = open_window()
    record = rpgrecord.Record([rpgrecord.Member("ANA", None, [("Real Name", "Ana")], {
        "powers": [("Leaping", "She leaps.")], "talents": [("", "Law.")], "history": [("", "Born.")]})])
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_load += 1
    holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    window._rpg_record(window._cat_load, holder, record, "MU1.pdf:3")
    settle()
    view = window._rpg_view
    folds = [fold for fold in view.section_folds if fold.get_label_widget() is not None]
    titles = [fold.get_label_widget().get_text() for fold in folds if fold.get_parent() is not None]
    order = sorted(folds, key=lambda fold: list(view.texts).index(fold.get_parent()))
    assert [fold.get_label_widget().get_text() for fold in order] == ["Poderes", "Datos personales", "Talentos", "Historia"]
    powers = order[0]
    assert titles and not powers.get_expanded()
    view.block_boxes["inside"] = powers.get_child()
    view._go_to("inside")
    assert powers.get_expanded()   # sin memoria entre fichas (issue #45): no se guarda en los ajustes


def test_personal_data_joins_characteristics_in_the_wide_two_column_layout(open_window):
    Gtk = window_module.Gtk
    window = open_window()
    statistics = rpgrecord.Statistics([rpgrecord.Stat("EX", rpgrecord.RANKS["EX"]) for _n in range(7)], 80)
    record = rpgrecord.Record([rpgrecord.Member("ANA", statistics, [("Real Name", "Ana")], {
        "powers": [("Leaping", "She leaps.")]})])
    # con `second` de verdad, aparte de `holder` (como lo monta `RecordLayout`, a dos columnas si el panel es ancho)
    second = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    view = rpgrecordview.RecordView(window, record, "MU1.pdf:3", None, lambda name, original: None,
                                    Gtk.Box(orientation=Gtk.Orientation.VERTICAL), second)
    outer.append(view)
    outer.append(second)
    window.cat_scroll.set_child(outer)
    settle()

    def background_fold():
        return next(fold for fold in all_of(outer, Gtk.Expander)
                   if fold.get_label_widget() is not None and fold.get_label_widget().get_text() == "Datos personales")
    assert background_fold() in all_of(second, Gtk.Expander)   # estrecho, de serie: con el resto de apartados
    assert background_fold() not in all_of(view.holder, Gtk.Expander)
    view._set_wide_mode("wide")
    settle()   # el redibujado es diferido (no en medio de la medida del `RecordLayout`)
    assert background_fold() in all_of(view.holder, Gtk.Expander)   # a dos columnas: bajo Características
    assert background_fold() not in all_of(second, Gtk.Expander)
    view._set_wide_mode("narrow")
    settle()
    assert background_fold() in all_of(second, Gtk.Expander)   # y vuelve, si el panel se encoge de nuevo
    assert background_fold() not in all_of(view.holder, Gtk.Expander)


def test_a_series_folder_has_its_own_pattern_and_the_files_carry_the_number(open_window, tmp_path):
    folder = tmp_path / "serie"
    folder.mkdir()
    files = [folder / "alf 1.cbz", folder / "alf 2.cbz"]
    for path in files:
        path.write_bytes(b"x")
    window = open_window(pattern="{nombre} #{numero} ({edicion})")
    window._open_series_normalizer(folder, files, Values(nombre="Alf", edicion="1990"), False)
    dialog = window.series_normalizer
    assert dialog["folder_pattern"].get_text() == "{nombre} ({edicion})"
    assert dialog["result"].get_text() == "Alf (1990)"
    assert [row["name"] for row in dialog["rows"]] == ["Alf #01 (1990).cbz", "Alf #02 (1990).cbz"]
    dialog["file_pattern"].set_text("{nombre}")   # sin número: la carpeta más « #NN», como siempre
    assert [row["name"] for row in dialog["rows"]] == ["Alf (1990) #01.cbz", "Alf (1990) #02.cbz"]
    dialog["window"].close()


def test_series_folder_normalizer_fills_each_files_own_year_and_suggests_the_folder_range(open_window, tmp_path):
    """El año es de cada ejemplar (como el Nº): se lee de su propio ComicInfo.xml y entra en su propio nombre; la
    edición de la carpeta, sin teclearla, se propone sola con el rango del primero y el último."""
    folder = tmp_path / "serie"
    folder.mkdir()
    files = [folder / "alf 1.cbz", folder / "alf 2.cbz"]
    for path, year in zip(files, (1970, 1972), strict=True):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("01.jpg", jpeg(make_cover(1)))
            archive.writestr("ComicInfo.xml", f"<ComicInfo><Year>{year}</Year></ComicInfo>")
    window = open_window(pattern="{nombre} #{numero} ({edicion})")
    window._open_series_normalizer(folder, files, Values(nombre="Alf"), False)   # sin edición: se propone sola
    dialog = window.series_normalizer
    assert [row["year"].get_text() for row in dialog["rows"]] == ["1970", "1972"]
    assert dialog["entries"]["edicion"].get_text() == "1970-1972"
    assert [row["name"] for row in dialog["rows"]] == ["Alf #01 (1970).cbz", "Alf #02 (1972).cbz"]
    dialog["window"].close()


def test_normalizing_a_file_without_a_chosen_match_takes_the_volume_from_its_own_comicinfo(open_window, comic):
    tag(comic, Volume="3")   # el archivo ya trae su propio ComicInfo.xml, de antes de normalizarlo
    window = open_window()
    load(window, comic)
    window._normalize(None)
    dialog = window.normalizer
    assert dialog["entries"]["volumen"].get_text() == "3"
    dialog["window"].close()


def test_workshop_books_fold_and_opening_a_record_brings_the_list_to_it(open_window, tmp_path, monkeypatch):
    monkeypatch.setattr(rpgrecord, "read", lambda _path, pages, **_more: rpgrecord.Record([rpgrecord.Member("A")]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (90, 130)))
    window = open_window()
    books = []
    for name in ("MU7.pdf", "MU8.pdf"):
        book = tmp_path / name
        book.write_bytes(b"%PDF")
        books.append(str(book))
        window._rpg_read(handbook.Volume(str(book), 4, book.stat().st_mtime,
                                         [handbook.Entry(f"HERO {n}", [n]) for n in range(1, 41)]))
    shop = taller.Workshop(window)
    shop.present()
    first = {path: min(n for n, (volume, _entry) in enumerate(shop.entries) if volume.path == path)
             for path in books}
    mine = [n for n, (volume, _entry) in enumerate(shop.entries) if volume.path == books[1]]
    # al abrir el taller, los libros empiezan todos plegados: solo se ve su rótulo
    assert shop._stubs == set(first.values())
    assert not shop.rows.get_row_at_index(mine[0]).get_child().get_visible()
    assert not shop._listed(shop.rows.get_row_at_index(mine[5]))
    shop.toggle_book(books[1])   # lo despliegas a mano
    assert mine[0] not in shop._stubs and shop._listed(shop.rows.get_row_at_index(mine[5]))
    shop.toggle_book(books[1])   # y lo vuelves a plegar
    assert shop._stubs == set(first.values())
    shop.search.set_text("hero 6")
    shop.refilter()
    assert shop._listed(shop.rows.get_row_at_index(mine[5])) and not shop._stubs
    shop.search.set_text("")
    shop.refilter()
    shop.show_entry(books[1], [30])
    assert books[1] not in shop.folded and shop.rows.get_row_at_index(mine[29]).is_selected()
    pump(lambda: shop.list_scroll.get_vadjustment().get_value() > 0, what="que la lista llegue a la ficha")
    settle()
    shop.destroy()


def test_the_page_can_be_zoomed_and_moved_to_pick_the_area_precisely(open_window, tmp_path, monkeypatch):
    from gnometeca.ui.extractor import ImageExtractor
    _fake_pdf(monkeypatch)
    window = open_window()
    extractor = ImageExtractor(window, str(tmp_path / "libro.pdf"), [3], "Thor", lambda _n: None, tmp_path / "rpg.json")
    extractor.present()
    selector = extractor.selector
    pump(lambda: all(extractor.images) and selector.get_width() > 0, what="la página")
    spot = (selector.get_width() * 0.4, selector.get_height() * 0.4)
    before = selector._fraction(*spot)
    selector.zoom_by(4, spot)
    assert selector.zoom == 4 and extractor.page_zoom.get_text() == "400 %"
    assert selector._fraction(*spot) == pytest.approx(before)   # lo que hay bajo el ratón no se mueve
    selector.pan(10000, 10000)   # no se sale: se para en la esquina
    assert selector._fraction(0, 0) == pytest.approx((0.0, 0.0), abs=1e-6)
    selector.zoom_by(0.01)
    assert selector.zoom == 1 and selector.shift == (0.0, 0.0)
    extractor.destroy()


def test_a_character_without_a_record_is_marked_and_no_other_is_proposed(open_window, tmp_path):
    settings.RPG_INDEX.unlink(missing_ok=True)
    book = tmp_path / "MU9.pdf"
    book.write_bytes(b"%PDF")
    window = open_window()
    window._rpg_read(handbook.Volume(str(book), 4, book.stat().st_mtime, [handbook.Entry("CAPTAIN MARVEL", [1])]))
    window._cat_character, window._cat_titles = ("Genis-Vell", [], []), []
    window._cat_show_rpg()
    window.no_record_button.emit("clicked")
    settle()
    assert any(text.startswith("Sin ficha:") for text in chat_texts(window.cat_scroll))
    assert rpg.Books(settings.RPG_INDEX).without(["Genis-Vell"])
    window.unmark_button.emit("clicked")
    settle()
    assert not rpg.Books(settings.RPG_INDEX).without(["Genis-Vell"])
    assert buttons(window.cat_scroll, "Marcar como «Sin ficha»")


def test_a_durability_can_be_marked_as_regenerating(open_window, tmp_path, monkeypatch):
    window = _handbook_with_one_entry(open_window, tmp_path, monkeypatch)
    monkeypatch.setattr(handbook, "read_record", lambda *_args: [handbook.Section(
        "Powers", [("Strength", "Athlete"), ("Durability", "Superhuman")])])
    settings.RECORDS_DB.unlink(missing_ok=True)
    window._cat_show_handbook(["NORTHSTAR"])
    pump(lambda: any("Atleta" in text for text in chat_texts(window.cat_scroll)), what="la ficha")
    settle()

    def edit():
        buttons(window.cat_scroll, "Editar")[0].emit("clicked")
        settle()

    def save():
        buttons(window.cat_scroll, "Guardar cambios")[0].emit("clicked")
        settle()

    def renewal():
        return window.handbook_variants["Powers/Durability"][0].get_prev_sibling().renewal

    def marked():
        return any(text.endswith("↻") and "regenera" not in text for text in chat_texts(window.cat_scroll))
    edit()
    strength = window.handbook_variants["Powers/Strength"][0].get_prev_sibling()
    assert not hasattr(strength, "renewal")   # solo la durabilidad
    assert not renewal().get_active()
    renewal().set_active(True)
    save()
    store = translate.Translations(settings.HANDBOOK_TRANSLATIONS)
    assert store.renewals("NORTHSTAR:1") == {"Powers/Durability": True}
    assert store.edits("NORTHSTAR:1") == {} and store.original_edits("NORTHSTAR:1") == {}
    assert marked()
    edit()
    assert renewal().get_active()
    renewal().set_active(False)
    save()
    assert translate.Translations(settings.HANDBOOK_TRANSLATIONS).renewals("NORTHSTAR:1") == {}
    assert not marked()
    window._close_preview(None)


def test_translating_a_character_record_translates_the_block_titles_too(open_window, tmp_path, monkeypatch):
    settings.RPG_TRANSLATIONS.unlink(missing_ok=True)
    monkeypatch.setattr(rpgrecordview, "spanish_interface", lambda: True)
    asked = []

    def fake(_command, _work, wanted, _model, **_kwargs):
        asked.append([value for section in wanted for _label, value in section.fields])
        return [handbook.Section(section.title, [(label, f"ES {value}") for label, value in section.fields])
                for section in wanted]
    monkeypatch.setattr(translate, "translate", fake)
    record = rpgrecord.Record([rpgrecord.Member("THOR", None, [], {"powers": [("Storm Call", "Words of power.")]})])
    window = open_window(translator="assistant")
    window._open_preview("Ficha de personaje", "", "catalog")
    window._cat_load += 1
    holder = window_module.Gtk.Box(orientation=window_module.Gtk.Orientation.VERTICAL)
    window.cat_scroll.set_child(holder)
    window._rpg_record(window._cat_load, holder, record, "x:1")
    view = window._rpg_view
    open_folds(view)   # Poderes viene plegado de serie
    view.translate_button.emit("clicked")
    pump(lambda: "ES Storm Call" in " ".join(chat_texts(view)), what="el título traducido")
    original = rpgrecord.sections(record.members[0])
    saved = translate.Translations(settings.RPG_TRANSLATIONS)
    assert saved.titles(original) == {"Storm Call": "ES Storm Call"}
    # una traducción de antes, sin títulos: el botón sigue ahí y solo pide los títulos
    saved.known["titles"] = {}
    saved._save()
    view.redraw()
    asked.clear()
    view.translate_button.emit("clicked")
    pump(lambda: "ES Storm Call" in " ".join(chat_texts(view)), what="solo el título")
    assert asked == [["Storm Call"]]
    # y el taller parte de ellos
    from gnometeca import rpgworkshop
    taken = rpgrecord.Record([rpgrecord.Member("THOR", None, [], {"powers": [("Storm Call", "Words of power.")]})])
    rpgworkshop.take_sheet_edits(taken, translate.Translations(settings.RPG_TRANSLATIONS), "x:1")
    assert taken.members[0].es_texts["powers"] == [("ES Storm Call", "ES Words of power.")]
    window._close_preview(None)


def test_the_identifying_model_is_chosen_in_settings_and_in_the_panel_alike(open_window):
    window = open_window(assistant_model="a/one")
    window.translate_models = ["a/one", "b/two"]
    window._show_translate_models()
    assert window._identify_values == ["", "a/one", "b/two"] and window.identify_list.get_selected() == 1
    window.identify_list.set_selected(2)
    assert window.settings.assistant_model == "b/two"
    assert settings.Settings.load().assistant_model == "b/two"
    window.settings.assistant_model = "a/one"   # como lo deja el panel
    window._show_identify_models()
    assert window.identify_list.get_selected() == 1
    window.identify_list.set_selected(0)
    assert window.settings.assistant_model == ""


def test_a_long_workshop_list_stays_on_the_opened_record(open_window, tmp_path, monkeypatch):
    monkeypatch.setattr(rpgrecord, "read", lambda _path, pages, **_more: rpgrecord.Record([rpgrecord.Member("A")]))
    monkeypatch.setattr(rpg, "large_page", lambda _path, page, _upright=False: make_cover(page, (90, 130)))
    window = open_window()
    books = []
    for name in ("MU1.pdf", "MU2.pdf", "MU3.pdf"):
        book = tmp_path / name
        book.write_bytes(b"%PDF")
        books.append(str(book))
        window._rpg_read(handbook.Volume(str(book), 4, book.stat().st_mtime,
                                         [handbook.Entry(f"HERO {n}", [n]) for n in range(1, 201)]))

    def in_view():
        shop = window.workshop
        ok, bounds = shop.rows.get_row_at_index(shop.current).compute_bounds(shop.rows)
        view = shop.list_scroll.get_vadjustment()
        return ok and view.get_value() <= bounds.get_y() <= view.get_value() + view.get_page_size() - bounds.get_height()
    for book, page in ((books[2], 150), (books[1], 20)):   # el taller recién abierto y ya abierto
        window._open_workshop(book, [page])
        pump(in_view, what="la ficha a la vista")
        for _turn in range(6):
            settle()
            time.sleep(0.15)
        assert in_view()
    window.workshop.destroy()
