"""Los programas externos no pueden quedarse esperando una contraseña, ni siquiera con un terminal delante."""
import os
import pty
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import jpeg, make_cover

from comic_identify.comicinfo import build_xml, write_xml
from comic_identify.covers import password_protected, read_cover
from comic_identify.library import PROTECTED, Library
from comic_identify.tools import no_password

SRC = str(Path(__file__).resolve().parent.parent / "src")


def test_reading_is_told_not_to_ask_and_adding_to_a_7z_is_left_alone():
    assert no_password(["unrar", "lb", "--", "a"]) == ["unrar", "lb", "-p-", "--", "a"]
    assert no_password(["/usr/bin/7z", "x", "-so", "--", "a"]) == ["/usr/bin/7z", "x", "-p", "-so", "--", "a"]
    for command in (["7z", "a", "-y", "--", "a"], ["rar", "a", "-y", "--", "a"], ["rar", "d", "-y", "--", "a"]):
        assert no_password(command) == command   # al escribir no: «rar a -p-» cifraría con la contraseña «-»
    assert no_password(["zbarimg", "--raw", "a"]) == ["zbarimg", "--raw", "a"]


def protected(folder: Path, name: str, *command: str) -> Path:
    if shutil.which(command[0]) is None:
        pytest.skip(f"falta {command[0]}")
    (folder / "01.jpg").write_bytes(jpeg(make_cover(1)))
    subprocess.run([*command, str(folder / name), "01.jpg"], cwd=folder, check=True, capture_output=True)
    return folder / name


VARIANTS = [("cabeceras.cbr", "rar", "a", "-idq", "-hpsecreto"), ("datos.cbr", "rar", "a", "-idq", "-psecreto"),
            ("cabeceras.cb7", "7z", "a", "-psecreto", "-mhe=on"), ("datos.cb7", "7z", "a", "-psecreto")]


def run_with_a_terminal(code: str, *args: str, seconds: float = 30) -> str:
    """Ejecuta Python con terminal de control, como la aplicación lanzada desde uno; falla si se queda esperando."""
    pid, terminal = pty.fork()
    if pid == 0:
        os.environ["PYTHONPATH"] = SRC
        os.execv(sys.executable, [sys.executable, "-c", code, *args])
    output, end = b"", time.monotonic() + seconds
    while time.monotonic() < end:
        if select.select([terminal], [], [], 0.2)[0]:
            try:
                piece = os.read(terminal, 4096)
            except OSError:
                piece = b""
            if not piece:
                os.waitpid(pid, 0)
                return output.decode(errors="replace")
            output += piece
    os.killpg(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
    pytest.fail(f"se quedó esperando: {output.decode(errors='replace')[-200:]}")


@pytest.mark.parametrize("variant", VARIANTS, ids=[v[0] for v in VARIANTS])
def test_a_protected_archive_never_waits_even_with_a_terminal(tmp_path, variant):
    archive = protected(tmp_path, *variant)
    code = ("import sys\nfrom pathlib import Path\n"
            "from comic_identify.covers import read_cover, list_pages, password_protected\n"
            "from comic_identify.library import read_meta\n"
            "p = Path(sys.argv[1])\n"
            "pages = list_pages(p)\n"
            "print('RESULTADO', read_meta(p), read_cover(p), password_protected(p))\n")
    assert "RESULTADO {} None True" in run_with_a_terminal(code, str(archive))


def test_the_index_skips_protected_archives_and_says_why(tmp_path):
    folder = tmp_path / "comics"
    folder.mkdir()
    made = protected(tmp_path, *VARIANTS[0])
    shutil.move(made, folder / made.name)
    stats = Library(tmp_path / "library.db").index([folder])
    assert (stats.failed, stats.protected, stats.indexed) == (1, 1, 0)
    assert stats.failed_files == [(str(folder / made.name), PROTECTED)]


def test_a_readable_or_broken_archive_is_not_taken_for_a_protected_one(tmp_path):
    (tmp_path / "roto.cbr").write_bytes(b"esto no es un archivo")
    assert not password_protected(tmp_path / "roto.cbr") and read_cover(tmp_path / "roto.cbr") is None
    if shutil.which("rar"):
        good = protected(tmp_path, "bien.cbr", "rar", "a", "-idq")
        assert not password_protected(good) and read_cover(good)


@pytest.mark.parametrize(("name", "make"), [("a.cbr", ("rar", "a", "-idq")), ("a.cb7", ("7z", "a", "-bd"))])
def test_writing_metadata_never_encrypts_anything(tmp_path, name, make):
    """Regresión: lo que se añade al escribir el ComicInfo.xml no puede quedar cifrado."""
    if name.endswith(".cbr") and not shutil.which("rar"):
        pytest.skip("falta rar")
    archive = protected(tmp_path, name, *make)   # sin contraseña: la orden no la lleva
    write_xml(archive, build_xml(None, {"Series": "Uno"}))
    assert not password_protected(archive)
    listing = (["unrar", "lt"] if name.endswith(".cbr") else ["7z", "l", "-slt"])
    said = subprocess.run([*listing, str(archive)], capture_output=True, stdin=subprocess.DEVNULL, check=True).stdout
    assert b"ComicInfo.xml" in said and b"encrypted" not in said.lower().replace(b"encrypted = -", b"")
