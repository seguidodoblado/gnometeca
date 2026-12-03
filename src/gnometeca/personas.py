"""Plantillas de asistente: nombre, personalidad, arte de fondo e icono, guardados juntos para cambiar de uno a otro
(sin interfaz). El arte y el icono se copian junto al índice, así no dependen de tus archivos y van en las copias de
seguridad."""
import hashlib
import json
import os
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from .i18n import _

FOLDER = "asistentes"
MAX_BYTES = 8 * 1024 * 1024
_STORED = re.compile(r"[0-9a-f]{16}\.(txt|png|jpg|jpeg|webp|svg)|[0-9a-f]{16}-symbolic\.svg")
_SUFFIXES = ("_personalidad", "-personalidad", "_personality", "-personality")


class PersonaError(Exception):
    """No se pudo leer o guardar una plantilla."""


@dataclass
class Persona:
    name: str
    personality: str = ""
    greeting: str = ""    # indicación para el saludo, si quieres orientarlo
    art: str = ""         # nombre de su copia en `FOLDER`
    icon: str = ""        # ídem
    opacity: int = 40


def folder(index: Path) -> Path:
    return index.parent / FOLDER


def valid(name: str) -> bool:
    return _STORED.fullmatch(name) is not None


def path(index: Path, stored: str) -> str:
    """La ruta de una copia guardada; vacía si no hay o ya no está."""
    found = folder(index) / stored
    return str(found) if valid(stored) and found.is_file() else ""


def load(index: Path) -> list[Persona]:
    try:
        data = json.loads(index.read_text(encoding="utf-8"))
        found = [Persona(str(item["name"]), str(item.get("personality", "")), str(item.get("greeting", "")),
                         str(item.get("art", "")), str(item.get("icon", "")), int(item.get("opacity", 40)))
                 for item in data["assistants"]]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PersonaError(_("No se pueden leer tus plantillas de asistente: {error}").format(error=error)) from error
    return sorted((item for item in found if item.name.strip()), key=lambda item: item.name.casefold())


def _write(index: Path, items: Sequence[Persona]) -> None:
    index.parent.mkdir(parents=True, exist_ok=True)
    part = index.with_name(index.name + ".part")
    part.write_text(json.dumps({"assistants": [asdict(item) for item in items]}, indent=2, ensure_ascii=False),
                    encoding="utf-8")
    os.replace(part, index)


def _copy(index: Path, source: str) -> str:
    """Copia `source` junto al índice, con el nombre de su contenido; vacío si no hay."""
    if not source:
        return ""
    origin = Path(source)
    if origin.stat().st_size > MAX_BYTES:
        raise PersonaError(_("«{name}» es demasiado grande.").format(name=origin.name))
    data = origin.read_bytes()
    ending = "-symbolic.svg" if origin.name.endswith("-symbolic.svg") else origin.suffix.lower()
    name = hashlib.sha256(data).hexdigest()[:16] + ending
    if not valid(name):
        raise PersonaError(_("«{name}» no es un arte ASCII ni una imagen.").format(name=origin.name))
    target = folder(index) / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return name


def save(index: Path, name: str, personality: str = "", greeting: str = "", art: str = "", icon: str = "",
         opacity: int = 40) -> Persona:
    """Guarda la plantilla `name` (si ya existe, la sustituye). `art` e `icon` son rutas de archivos."""
    if not name.strip():
        raise PersonaError(_("Ponle un nombre a la plantilla."))
    items = [item for item in load(index) if item.name.casefold() != name.strip().casefold()]
    try:
        made = Persona(name.strip(), personality.strip(), greeting.strip(), _copy(index, art), _copy(index, icon), opacity)
        _write(index, [*items, made])
    except OSError as error:
        raise PersonaError(_("No se pudo guardar la plantilla: {error}").format(error=error)) from error
    return made


def delete(index: Path, name: str) -> None:
    items = load(index)
    kept = [item for item in items if item.name.casefold() != name.casefold()]
    try:
        _write(index, kept)
        used = {stored for item in kept for stored in (item.art, item.icon)}
        for item in items:
            for stored in (item.art, item.icon):
                if stored not in used and valid(stored):
                    (folder(index) / stored).unlink(missing_ok=True)
    except OSError as error:
        raise PersonaError(_("No se pudo borrar la plantilla: {error}").format(error=error)) from error


def from_files(chosen: Path) -> tuple[str, str, str]:
    """(nombre, personalidad, arte) a partir de «thor_personalidad.txt»; el arte, de «thor_avatar.txt», si está."""
    stem = chosen.stem
    for suffix in _SUFFIXES:
        if stem.lower().endswith(suffix):
            stem = stem[:-len(suffix)]
            break
    try:
        personality = chosen.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as error:
        raise PersonaError(_("No se pudo leer «{name}»: {error}").format(name=chosen.name, error=error)) from error
    art = next((str(found) for found in (chosen.with_name(f"{stem}{end}.txt") for end in ("_avatar", "-avatar"))
                if found.is_file()), "")
    name = " ".join(word[:1].upper() + word[1:] for word in re.split(r"[_\-\s]+", stem) if word)
    return name[:30], personality, art
