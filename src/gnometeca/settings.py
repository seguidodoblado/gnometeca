"""Ajustes del usuario (clave de ComicVine y carpetas de la colección)."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .assistant import DEFAULT_NAME, PROMPT


def _xdg(variable: str, default: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / default) / "gnometeca"


CONFIG_FILE = _xdg("XDG_CONFIG_HOME", ".config") / "config.json"
LIBRARY_DB = _xdg("XDG_DATA_HOME", ".local/share") / "library.db"
GCD_DB = _xdg("XDG_DATA_HOME", ".local/share") / "gcd_es.db"
UNIVERSOMARVEL_DB = _xdg("XDG_DATA_HOME", ".local/share") / "universomarvel.db"
TEBEOSFERA_DB = _xdg("XDG_DATA_HOME", ".local/share") / "tebeosfera.db"
RENAME_LOG = _xdg("XDG_DATA_HOME", ".local/share") / "renames.log"
METADATA_LOG = _xdg("XDG_DATA_HOME", ".local/share") / "metadata.log"
HANDBOOK_INDEX = _xdg("XDG_DATA_HOME", ".local/share") / "handbook.json"   # índice de tu Official Handbook
RPG_INDEX = _xdg("XDG_DATA_HOME", ".local/share") / "rpg.json"   # índice de tus libros del juego de rol (TSR)
RPG_TRANSLATIONS = _xdg("XDG_DATA_HOME", ".local/share") / "rpg-es.json"   # sus traducciones y tus correcciones
LAYOUTS = _xdg("XDG_DATA_HOME", ".local/share") / "layouts.json"   # los repartos de textos largos que aceptas
WIKIPEDIA_CHOICES = _xdg("XDG_DATA_HOME", ".local/share") / "wikipedia.json"   # el artículo elegido para cada nombre
COMICVINE_DB = _xdg("XDG_DATA_HOME", ".local/share") / "comicvine.db"   # fichas de personajes ya consultadas
COMICVINE_CHOICES = _xdg("XDG_DATA_HOME", ".local/share") / "comicvine.json"   # el personaje elegido para cada nombre
COMICVINE_TRANSLATIONS = _xdg("XDG_DATA_HOME", ".local/share") / "comicvine-es.json"
ASSISTANTS_INDEX = _xdg("XDG_DATA_HOME", ".local/share") / "assistants.json"   # tus plantillas de asistente
RECORDS_DB = _xdg("XDG_DATA_HOME", ".local/share") / "records.db"   # fichas ya leídas de tus libros
RPG_THUMBS = _xdg("XDG_CACHE_HOME", ".cache") / "miniaturas"   # de las páginas de tus fichas; se rehacen solas
COMIC_THUMBS = _xdg("XDG_CACHE_HOME", ".cache") / "portadas"   # de la estantería visual; se rehacen solas
HANDBOOK_TRANSLATIONS = _xdg("XDG_DATA_HOME", ".local/share") / "handbook-es.json"   # fichas ya traducidas
LOGO_DIR = _xdg("XDG_DATA_HOME", ".local/share") / "logos"   # logotipos que pone el propio usuario (ver logos.py)
FRANCHISE_LOGOS = LOGO_DIR / "franquicias"   # un logotipo por franquicia (Marvel, DC…) de la estantería visual
CATEGORY_LOGOS = LOGO_DIR / "categorias"     # y uno por categoría (Series, OGN y OneShots…); no hay automáticos


LANGUAGES = ("es", "en")   # idiomas que se pueden elegir en Ajustes (None: el del sistema)


def _positive(value, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else default


@dataclass
class Settings:
    api_key: str = ""
    folders: list[str] = field(default_factory=list)
    pattern: str = "{nombre} {volumen} {bandera} [{contenido}] ({edicion}) - {sello} - {editorial}"   # ver naming.py
    prompt: str = PROMPT   # primer mensaje al asistente; {image} es la portada
    backup_dir: str = ""    # carpeta de las copias de seguridad; vacía: sin copias automáticas ni manuales
    backup_keep: int = 5    # cuántas copias automáticas se conservan (las manuales no se borran solas)
    dark_mode: bool | None = None   # tema elegido (True oscuro, False claro); None: el que tenga el sistema
    language: str | None = None     # idioma elegido ("es", "en"); None: el del sistema o $LANGUAGE
    assistant_model: str = ""       # el último modelo elegido en el panel
    assistant_background: str = ""  # arte ASCII (.txt) o imagen de fondo del panel; el archivo no se copia
    assistant_opacity: int = 40     # opacidad del fondo, en %: un arte ASCII, con letras diminutas, pide bastante
    assistant_name: str = ""        # cómo se llama el asistente en la aplicación; vacío: Uatu
    assistant_personality: str = ""  # con qué personalidad responde; se añade al primer mensaje
    assistant_icon: str = ""        # imagen elegida para sus botones; el archivo no se copia. Vacío: el icono de Uatu
    translate_model: str = ""       # modelo para traducir las fichas del Handbook; vacío: el mismo del panel
    translator: str = "google"   # con qué se traducen las fichas: «google» o «assistant»
    assistant_greeting: str = ""    # indicación para el saludo del asistente
    folder_pattern: str = ""         # el de las carpetas-serie; vacío: el de archivo sin el número
    record_folds: dict = field(default_factory=dict)   # apartado de la ficha de rol -> si lo dejas abierto
    cover_width: int = 0            # ancho que has dado a la columna de la portada, arrastrando; 0: el de serie
    panel_widths: dict = field(default_factory=dict)   # ídem del panel derecho, por tipo de panel (ficha, asistente…)
    version_labels: dict = field(default_factory=dict)   # nombre de archivo de un libro -> el rótulo que le has puesto

    @property
    def shown_name(self) -> str:
        return self.assistant_name.strip() or DEFAULT_NAME

    @classmethod
    def load(cls, path: Path = CONFIG_FILE) -> "Settings":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        widths = data.get("panel_widths")
        loaded = cls(str(data.get("api_key", "")), [str(f) for f in data.get("folders", [])],
                   str(data.get("pattern") or cls.pattern),
                   str(data.get("prompt") or cls.prompt),
                   str(data.get("backup_dir", "")), _positive(data.get("backup_keep"), cls.backup_keep),
                   data["dark_mode"] if isinstance(data.get("dark_mode"), bool) else None,
                   data["language"] if data.get("language") in LANGUAGES else None,
                   str(data.get("assistant_model", "")),
                   str(data.get("assistant_background", "")),
                   min(_positive(data.get("assistant_opacity"), cls.assistant_opacity), 100),
                   str(data.get("assistant_name", "")), str(data.get("assistant_personality", "")),
                   str(data.get("assistant_icon", "")), str(data.get("translate_model", "")))
        if data.get("translator") == "assistant":
            loaded.translator = "assistant"
        labels = data.get("version_labels")
        if isinstance(labels, dict):
            loaded.version_labels = {str(name): str(text) for name, text in labels.items() if str(text).strip()}
        loaded.assistant_greeting = str(data.get("assistant_greeting", ""))
        loaded.folder_pattern = str(data.get("folder_pattern", ""))
        folds = data.get("record_folds")
        loaded.record_folds = {str(k): v for k, v in folds.items() if isinstance(v, bool)} if isinstance(folds, dict) else {}
        loaded.cover_width = _positive(data.get("cover_width"), 0)
        loaded.panel_widths = ({str(page): _positive(width, 0) for page, width in widths.items()
                                if _positive(width, 0)} if isinstance(widths, dict) else {})
        return loaded

    def save(self, path: Path = CONFIG_FILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # La clave se guarda en claro; el archivo queda legible solo por el usuario.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"api_key": self.api_key, "folders": self.folders, "pattern": self.pattern,
                       "folder_pattern": self.folder_pattern,
                       "prompt": "" if self.prompt.strip() == PROMPT else self.prompt,   # el de serie no se congela
                       "backup_dir": self.backup_dir,
                       "backup_keep": self.backup_keep, "dark_mode": self.dark_mode,
                       "language": self.language, "assistant_model": self.assistant_model,
                       "assistant_background": self.assistant_background,
                       "assistant_opacity": self.assistant_opacity, "assistant_name": self.assistant_name,
                       "assistant_personality": self.assistant_personality,
                       "assistant_icon": self.assistant_icon, "assistant_greeting": self.assistant_greeting,
                       "translate_model": self.translate_model, "translator": self.translator, "version_labels": self.version_labels,
                       "record_folds": self.record_folds, "cover_width": self.cover_width, "panel_widths": self.panel_widths},
                      handle, indent=2)
