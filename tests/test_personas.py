from pathlib import Path

import pytest

from gnometeca import backup, personas, settings
from gnometeca.assistant import greeting_prompt


def test_a_template_keeps_its_own_copy_of_art_and_icon(tmp_path):
    index = tmp_path / "data" / "assistants.json"
    art = tmp_path / "thor_avatar.txt"
    art.write_text(":MWM:", encoding="utf-8")
    personas.save(index, "Thor", "noble", "habla del martillo", str(art), "", 20)
    personas.save(index, "thor", "más noble", art=str(art))   # el mismo nombre la sustituye
    art.unlink()
    (found,) = personas.load(index)
    assert (found.name, found.personality, found.opacity) == ("thor", "más noble", 40)
    stored = personas.path(index, found.art)
    assert Path(stored).read_text(encoding="utf-8") == ":MWM:"
    personas.delete(index, "THOR")
    assert personas.load(index) == [] and not personas.path(index, found.art)
    with pytest.raises(personas.PersonaError):
        personas.save(index, "  ")


def test_a_pair_of_files_gives_name_personality_and_art(tmp_path):
    (tmp_path / "punisher_personalidad.txt").write_text("seco\n", encoding="utf-8")
    (tmp_path / "punisher_avatar.txt").write_text("x", encoding="utf-8")
    whole = [("Punisher", "seco", str(tmp_path / "punisher_avatar.txt"))]
    for chosen in (["punisher_personalidad.txt"], ["punisher_avatar.txt"],
                   ["punisher_personalidad.txt", "punisher_avatar.txt"]):
        assert personas.from_files([tmp_path / name for name in chosen]) == whole
    (tmp_path / "solo_avatar.txt").write_text("x", encoding="utf-8")
    assert personas.from_files([tmp_path / "solo_avatar.txt"]) == [("Solo", "", str(tmp_path / "solo_avatar.txt"))]


def test_templates_and_their_files_go_in_the_backup(tmp_path, monkeypatch):
    index = tmp_path / "data" / "assistants.json"
    monkeypatch.setattr(settings, "ASSISTANTS_INDEX", index)
    art = tmp_path / "a.txt"
    art.write_text("x", encoding="utf-8")
    made = personas.save(index, "Uatu", art=str(art))
    sources = backup.default_sources()
    assert sources["assistants.json"] == index and f"asistentes/{made.art}" in sources
    assert backup._picture_target(f"asistentes/{made.art}") == personas.folder(index) / made.art
    assert backup._picture_target("asistentes/../x") is None


def test_the_greeting_asks_only_for_a_welcome_in_character():
    text = greeting_prompt("Thor", "noble y solemne", "menciona Asgard")
    assert "Thor" in text and "noble y solemne" in text and "menciona Asgard" in text and "herramientas" in text
    assert "Uatu" in greeting_prompt("", "", "")
