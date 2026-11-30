from urllib.parse import unquote

from comic_identify import chatapps
from comic_identify.identify import Candidate


def test_only_the_installed_chat_apps_are_offered():
    assert [app.name for app in chatapps.installed(["chatgpt.desktop", "otra.desktop"])] == ["ChatGPT"]
    assert chatapps.installed([]) == []


def test_the_message_carries_fields_and_a_few_candidates_but_no_paths(tmp_path):
    folder = tmp_path / "carpeta-privada"   # como en la búsqueda real: el subtítulo es la carpeta
    candidates = [Candidate(f"Alf {i}", "Mi colección", subtitle=str(folder), path=folder / f"Alf {i}.cbz",
                            year="1997") for i in range(9)]
    candidates[0] = Candidate("Speed Demon #1", "Universo Marvel", number="1")
    text = chatapps.message(("Alf", "1", "", ""), candidates)
    assert "Alf 4" in text and "Alf 5" not in text
    assert "Speed Demon #1 (Universo Marvel)" in text
    assert "1997" in text and str(tmp_path) not in text and "carpeta-privada" not in text and "comic-identify buscar" not in text


def test_each_app_gets_its_link_with_the_message_encoded():
    claude, chatgpt = chatapps.APPS
    text = "¿Qué es? #1 & más\n/ fin"
    assert unquote(chatapps.link(chatgpt, text).removeprefix("codex://new?prompt=")) == text
    url = chatapps.link(claude, text)
    assert url.startswith("claude://claude.ai/new?q=") and "&" not in url and "#" not in url
    assert unquote(url.split("?q=", 1)[1]) == text
