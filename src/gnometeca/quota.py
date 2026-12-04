"""Saber que tu asistente se ha quedado sin cuota (sin interfaz). Con los modelos gratuitos de OpenCode puede pasar en
cualquier momento, y por ACP no siempre llega nada: la petición se queda esperando y el motivo solo queda en el
registro de OpenCode.

Del registro se leen únicamente las líneas añadidas desde que arrancó el agente, y de ellas solo cuentan las de los
procesos que trabajan en su misma carpeta: otros programas escriben en el mismo fichero. No se guarda ni se envía nada."""
import os
import re
from pathlib import Path

from .i18n import _

MARKERS = ("usage limit reached", "freeusagelimiterror")
_RUN = re.compile(r"\brun=(\w+)")


def log_path() -> Path:
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "opencode" / "log" / "opencode.log"


def mentions(text: str) -> bool:
    """Si un error dice que se ha agotado la cuota."""
    return any(marker in text.lower() for marker in MARKERS)


def message() -> str:
    return _("Tu asistente se ha quedado sin cuota: el modelo gratuito ha llegado a su límite de uso. Espera a que se "
             "renueve o elige otro modelo en Ajustes → Asistente.")


class Watch:
    """Lo que el registro vaya diciendo del agente que trabaja en `work`."""

    def __init__(self, work: Path, path: Path | None = None):
        self.path = path or log_path()
        folders = "|".join(re.escape(folder) for folder in {str(work), os.path.realpath(work)})
        self._folder = re.compile(rf"\bdirectory=(?:{folders})(?=\s|$)")
        self._runs: set[str] = set()
        self._offset = self._size()

    def _size(self) -> int:
        try:
            return self.path.stat().st_size
        except OSError:
            return 0

    def exhausted(self) -> bool:
        """Si desde la última vez que se miró ha aparecido que no queda cuota."""
        size = self._size()
        if size < self._offset:   # el registro se ha vuelto a empezar
            self._offset = 0
        if size == self._offset:
            return False
        try:
            with self.path.open("rb") as log:
                log.seek(self._offset)
                new = log.read(size - self._offset)
        except OSError:
            return False
        complete = new.rfind(b"\n") + 1   # una línea a medio escribir se lee la próxima vez
        self._offset += complete
        found = False
        for line in new[:complete].decode("utf-8", "replace").splitlines():
            run = _RUN.search(line)
            if not run:
                continue
            if self._folder.search(line):
                self._runs.add(run[1])
            # `small=true` son encargos accesorios (poner título a la conversación), no tu pregunta
            if run[1] in self._runs and "level=ERROR" in line and "small=true" not in line and mentions(line):
                found = True
        return found
