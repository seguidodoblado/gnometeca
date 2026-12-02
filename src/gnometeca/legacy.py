"""Lo que quedó de cuando la aplicación se llamaba Comic Identify: sus carpetas de ajustes, datos y caché pasan a la
carpeta nueva la primera vez que arranca la versión con el nombre nuevo.

Se mueven (renombrar una carpeta es atómico y no copia nada), así que tus índices, tus fichas corregidas, tus imágenes
y tu clave de ComicVine siguen siendo los mismos archivos. Si ya existe la carpeta nueva no se toca nada, y si algo
falla se avisa y se sigue con lo que haya: nunca se pierde un dato por esto."""
import os
from pathlib import Path

OLD, NEW = "comic-identify", "gnometeca"
# (variable XDG, carpeta por defecto en tu casa, de qué se trata)
FOLDERS = (("XDG_CONFIG_HOME", ".config", "ajustes"), ("XDG_DATA_HOME", ".local/share", "datos"),
           ("XDG_CACHE_HOME", ".cache", "caché"))


def migrate() -> list[str]:
    """Mueve lo que haya de la versión antigua. Devuelve una línea por cada cosa hecha o que no se pudo hacer; vacío si
    no había nada que mover."""
    notes = []
    for variable, default, what in FOLDERS:
        base = Path(os.environ.get(variable) or Path.home() / default)
        old, new = base / OLD, base / NEW
        if not old.is_dir():
            continue
        if new.exists():
            notes.append(f"{what}: ya existe {new}; se deja {old} como estaba y no se mezcla")
            continue
        try:
            os.rename(old, new)
        except OSError as error:
            notes.append(f"{what}: no se pudo mover {old} a {new} ({error}); se sigue sin migrarlo")
        else:
            notes.append(f"{what}: {old} -> {new}")
    return notes
