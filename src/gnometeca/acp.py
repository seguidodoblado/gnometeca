"""Cliente de Agent Client Protocol (sin interfaz): arranca un agente (`opencode acp`) y habla con él por JSON-RPC, una
petición o aviso por línea.

No aprueba, rechaza ni filtra nada: cada petición de permiso se entrega a quien use el cliente y se contesta con lo que
elija. Qué se pregunta y qué no lo decide la configuración del propio agente. La aplicación no ve sus credenciales."""
import base64
import json
import os
import signal
import subprocess
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock, Thread

from . import __version__, quota
from .assistant import shell_argv
from .i18n import _

PROTOCOL_VERSION = 1
QUOTA_POLL = 1.0   # segundos entre miradas al registro del agente mientras contesta
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
               ".gif": "image/gif"}


def prompt_content(text: str, image: Path | None = None, image_capable: bool = False) -> list[dict]:
    """El mensaje en bloques: el texto y, en el primero, la portada (enlazada y, si el agente las admite, incrustada)."""
    content: list[dict] = [{"type": "text", "text": text}]
    if image is not None:
        content.append({"type": "resource_link", "uri": image.resolve().as_uri(), "name": image.name})
        mime = IMAGE_TYPES.get(image.suffix.lower())
        if image_capable and mime:
            content.append({"type": "image", "mimeType": mime,
                            "data": base64.b64encode(image.read_bytes()).decode("ascii")})
    return content


def select_options(option: dict) -> list[tuple[str, str]]:
    """(valor, nombre) de una opción de la sesión con lista, venga suelta o en grupos."""
    found = []
    for entry in option.get("options") or []:
        for item in entry.get("options") or [entry]:
            if item.get("value") is not None:
                found.append((item["value"], item.get("name") or item["value"]))
    return found


class AcpClient:
    """Un agente en marcha. Los avisos llegan por las funciones que se le pasan, siempre desde el hilo de lectura:
    quien tenga interfaz debe llevarlos a su hilo.

    - `on_update(update)`: cada `session/update` (texto, razonamiento, herramientas…).
    - `on_permission(ident, params)`: pide permiso; se contesta con `answer_permission(ident, optionId)`.
    - `on_exit(detalle)`: el proceso ha terminado sin que se le pidiera.
    """

    def __init__(self, command: list[str], cwd: Path, on_update: Callable[[dict], None],
                 on_permission: Callable[[object, dict], None], on_exit: Callable[[str], None],
                 login_shell: bool = True):
        self.on_update, self.on_permission, self.on_exit = on_update, on_permission, on_exit
        self.cwd = cwd
        self.session_id = ""
        self.image_capable = False
        self.config: dict[str, dict] = {}   # opciones de la sesión por su identificador («model»…)
        self._next = 0
        self._pending: dict[int, Callable[[dict | None, str], None]] = {}
        self._permissions: set = set()
        self._lock = Lock()
        self._closed = False
        self._errors: list[str] = []
        self._watch = quota.Watch(cwd)   # antes de arrancarlo: solo cuenta lo que escriba desde ahora
        self._watching = Lock()
        self._spoken = False   # si en el turno en marcha ya ha escrito algo
        # con tu shell: así encuentra una CLI que solo esté en el PATH de tu ~/.bashrc. Sesión de
        # proceso aparte: una shell interactiva no toca el terminal desde el que se lanzó la app, y se cierra con todo
        self.process = subprocess.Popen(
            shell_argv(command) if login_shell else command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", start_new_session=True)
        self._reader = Thread(target=self._read, daemon=True)
        self._errors_reader = Thread(target=self._read_errors, daemon=True)
        self._reader.start()
        self._errors_reader.start()

    # ---- Peticiones ---------------------------------------------------------------------
    def start(self, done: Callable[[str], None]) -> None:
        """Se presenta y abre una sesión en la carpeta de trabajo; `done("")` al estar lista o `done(motivo)`."""
        def initialized(result, problem):
            if problem:
                return done(problem)
            capabilities = (result.get("agentCapabilities") or {}).get("promptCapabilities") or {}
            self.image_capable = bool(capabilities.get("image"))
            self._request("session/new", {"cwd": str(self.cwd), "mcpServers": []}, created)

        def created(result, problem):
            if problem:
                return done(problem)
            self.session_id = result.get("sessionId", "")
            self._keep_config(result)
            done("" if self.session_id else _("El agente no ha abierto ninguna sesión."))

        # sin acceso a archivos ni terminal a través de la aplicación: el agente usa sus propias herramientas
        self._request("initialize", {"protocolVersion": PROTOCOL_VERSION, "clientInfo": {
            "name": "gnometeca", "version": __version__}, "clientCapabilities": {
            "fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}}, initialized)

    def current(self, option: str) -> str:
        return str((self.config.get(option) or {}).get("currentValue") or "")

    def set_option(self, option: str, value: str, done: Callable[[str], None]) -> None:
        """Cambia una opción de la sesión; solo se da por buena si el agente confirma que ha quedado puesta."""
        def changed(result, problem):
            if not problem:
                self._keep_config(result)
                if self.current(option) != value:
                    problem = _("El agente no ha aceptado el cambio a «{value}».").format(value=value)
            done(problem)
        self._request("session/set_config_option",
                      {"sessionId": self.session_id, "configId": option, "value": value}, changed)

    def prompt(self, content: list[dict], done: Callable[[str, str], None]) -> None:
        """Envía un mensaje; al acabar el turno, `done(motivo_de_parada, problema)`. Si el agente se queda sin cuota,
        el turno acaba con ese problema aunque él no conteste."""
        finished = Event()
        once = Lock()

        def finish(stop: str, problem: str):
            with once:
                if finished.is_set():
                    return
                finished.set()
            done(stop, problem)

        def answered(result: dict | None, problem: str):
            stop = (result or {}).get("stopReason", "")
            failed = problem or stop not in ("", "end_turn") or not self._spoken
            if quota.mentions(problem) or (stop != "cancelled" and failed and self._exhausted()):
                problem = quota.message()
            finish(stop, problem)

        def wait():
            while not finished.wait(QUOTA_POLL) and not self._closed:
                if self._exhausted() and not finished.is_set():
                    self.cancel()
                    finish("", quota.message())

        self._exhausted()   # lo escrito antes de este mensaje no es suyo
        self._spoken = False
        self._request("session/prompt", {"sessionId": self.session_id, "prompt": content}, answered)
        Thread(target=wait, daemon=True).start()

    def _exhausted(self) -> bool:
        with self._watching:
            return self._watch.exhausted()

    def cancel(self) -> None:
        """Detiene el turno en marcha. Los permisos sin contestar quedan como cancelados, sin decidir nada."""
        self._send({"method": "session/cancel", "params": {"sessionId": self.session_id}})
        for ident in list(self._permissions):
            self.answer_permission(ident, None)

    def answer_permission(self, ident, option_id: str | None) -> None:
        if ident not in self._permissions:
            return
        self._permissions.discard(ident)
        outcome = {"outcome": "selected", "optionId": option_id} if option_id else {"outcome": "cancelled"}
        self._send({"id": ident, "result": {"outcome": outcome}})

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    # ---- Transporte ---------------------------------------------------------------------
    def _keep_config(self, result: dict) -> None:
        if options := (result or {}).get("configOptions"):
            self.config = {option.get("id"): option for option in options}

    def _request(self, method: str, params: dict, done: Callable[[dict | None, str], None]) -> None:
        with self._lock:
            self._next += 1
            ident = self._next
            self._pending[ident] = done
        self._send({"id": ident, "method": method, "params": params})

    def _send(self, message: dict) -> None:
        try:
            with self._lock:
                self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
                self.process.stdin.flush()
        except (OSError, ValueError):
            pass   # el proceso ha terminado: lo cuenta el hilo de lectura

    def _read_errors(self) -> None:
        for line in self.process.stderr:
            self._errors.append(line.strip())
            del self._errors[:-20]

    def _read(self) -> None:
        for line in self.process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue   # lo que escriba la shell al arrancar
            if isinstance(message, dict):
                self._handle(message)
        self.process.wait()
        self._errors_reader.join(timeout=1)
        detail = "\n".join(line for line in self._errors if line)[-600:] or _("código {code}").format(
            code=self.process.returncode)
        if self.process.returncode == 127:   # la shell no encuentra la orden
            detail = _("No se encuentra OpenCode. En Ajustes → Asistente se explica qué se necesita.") + "\n" + detail
        with self._lock:
            waiting, self._pending = list(self._pending.values()), {}
        if not self._closed:
            for done in waiting:
                done(None, detail)
            self.on_exit(detail)

    def _handle(self, message: dict) -> None:
        method, ident = message.get("method"), message.get("id")
        if self._closed:
            return
        if method == "session/update":
            update = (message.get("params") or {}).get("update") or {}
            self._spoken = self._spoken or update.get("sessionUpdate") == "agent_message_chunk"
            self.on_update(update)
        elif method == "session/request_permission" and ident is not None:
            self._permissions.add(ident)
            self.on_permission(ident, message.get("params") or {})
        elif method and ident is not None:   # pide algo que no se le ha ofrecido
            self._send({"id": ident, "error": {"code": -32601, "message": "not available"}})
        elif ident is not None:
            with self._lock:
                done = self._pending.pop(ident, None)
            if done is not None:
                error = message.get("error")
                if error:
                    done(None, str(error.get("message") or error))
                else:
                    done(message.get("result") or {}, "")
