"""Dobles de los servicios y programas externos."""
import sys
from pathlib import Path

from gnometeca import assistant


def fake_opencode(tmp_path, monkeypatch) -> None:
    """Un «opencode» de mentira: el agente de las pruebas, en lugar del de la aplicación."""
    fake = Path(__file__).resolve().parent.parent / "fake_acp.py"
    script = tmp_path / "bin" / "opencode"
    script.parent.mkdir(exist_ok=True)
    script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" --log "{tmp_path / "acp.log"}"\n')
    script.chmod(0o755)
    monkeypatch.setattr(assistant, "AGENT_COMMAND", (str(script), "acp"))
