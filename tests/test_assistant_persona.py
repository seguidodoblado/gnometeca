from comic_identify.acp import panel_command
from comic_identify.assistant import PRESETS, build_argv, in_character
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


def test_every_preset_is_a_valid_command_that_carries_the_message():
    for _name, command in PRESETS:
        argv = build_argv(command, "hola mundo")
        assert argv.count("hola mundo") == 1 and "{prompt}" not in argv
    assert [name for name, command in PRESETS if panel_command(build_argv(command, "x"))] == ["OpenCode"]
