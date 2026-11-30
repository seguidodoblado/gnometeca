from comic_identify.assistant import in_character
from comic_identify.settings import Settings


def test_without_choices_the_prompt_is_untouched():
    assert in_character("identifica", "", "  ") == "identifica" == in_character("identifica", "Uatu", "")


def test_name_and_personality_are_added_after_the_prompt():
    text = in_character("identifica", "Punisher", "Antihéroe atormentado")
    assert text.startswith("identifica\n\n") and "Punisher" in text and "Antihéroe atormentado" in text
    assert "guiños" in text and "rigurosos" in text
    assert "Punisher" not in in_character("identifica", "", "seco") and "Uatu" in in_character("x", "", "seco")


def test_name_and_personality_are_saved(tmp_path):
    path = tmp_path / "config.json"
    Settings(assistant_icon="/x/calavera.svg", assistant_name="Punisher", assistant_personality="seco\nbreve").save(path)
    loaded = Settings.load(path)
    assert (loaded.shown_name, loaded.assistant_personality) == ("Punisher", "seco\nbreve")
    assert loaded.assistant_icon == "/x/calavera.svg"
    assert Settings().shown_name == "Uatu"
