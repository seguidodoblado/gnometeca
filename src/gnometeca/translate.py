"""Traducir una ficha del Handbook con tu asistente (sin interfaz): una sesión ACP aparte, solo para esto, sin la
personalidad ni la conversación del panel. Solo viaja el texto leído de la ficha.

No se aprueba ni se rechaza ningún permiso: si el agente pide usar una herramienta, la sesión se cierra sin contestar."""
import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from threading import Event

from .acp import AcpClient, prompt_content, select_options
from .glossary import localize, pending, resolved
from .handbook import Section
from .i18n import _

TIMEOUT = 420       # los modelos gratuitos que «razonan» pasan de tres minutos con una ficha entera
_ISSUE = re.compile(r"#\d+")
PROMPT = (
    "Traduce al español de España los valores de una ficha de un personaje de cómic. Es un encargo de traducción: no "
    "uses herramientas ni busques nada. Recibes una lista JSON de pares [etiqueta, valor]; la etiqueta solo da "
    "contexto. No traduzcas los nombres propios (personajes, lugares) ni los títulos de cómics, y deja los números de "
    "ejemplar tal cual. No añadas, quites, resumas ni corrijas datos, aunque te parezcan erróneos. Responde solo con "
    "una lista JSON con la traducción de cada valor, como texto, en el mismo orden y sin las etiquetas.\n\n")


class TranslationError(Exception):
    """No se pudo traducir."""


def to_json(items) -> str:
    return json.dumps(items, ensure_ascii=False)


def _unwrap(found, wanted: Sequence[tuple[str, str]]):
    """La lista de textos aunque venga con corchetes de más, como contestan algunos modelos: toda ella dentro de otra,
    cada valor en la suya o en pares [etiqueta, valor] como los que se le enviaron."""
    if isinstance(found, list) and len(found) == 1 and isinstance(found[0], list) and len(found[0]) == len(wanted):
        found = found[0]
    if isinstance(found, list) and found and all(isinstance(item, list) and len(item) in (1, 2) for item in found):
        found = [item[-1] for item in found]
    return found


def _lists(text: str):
    """Cada lista JSON suelta que haya en `text`, en orden. Un modelo puede contestar dos veces en el mismo mensaje
    («he cometido un error de formato, aquí está corregido»): de la primera a la última no son un JSON."""
    decoder, at = json.JSONDecoder(), 0
    while (start := text.find("[", at)) >= 0:
        try:
            found, at = decoder.raw_decode(text, start)
        except ValueError:
            at = start + 1
            continue
        yield found


def from_json(text: str, wanted: Sequence[tuple[str, str]]) -> list[str]:
    """Los valores traducidos que contiene `text`: la primera de sus listas que tiene uno por cada pedido y conserva sus
    números de ejemplar. Eso no garantiza que sea fiel, pero descarta una respuesta que se haya dejado o inventado
    cosas."""
    for candidate in _lists(text):
        found = _unwrap(candidate, wanted)
        if (isinstance(found, list) and len(found) == len(wanted) and all(isinstance(v, str) for v in found)
                and all(translated.strip() and sorted(_ISSUE.findall(value)) == sorted(_ISSUE.findall(translated))
                        for (_label, value), translated in zip(wanted, found, strict=True))):
            return [value.strip() for value in found]
    raise TranslationError(_("La respuesta no tiene la misma estructura que la ficha: se deja en inglés."))


def ask(command: list[str], work: Path, prompt: str, model: str, login_shell: bool = True, timeout: float = TIMEOUT,
        refused: str = "") -> str:
    """Una pregunta suelta a tu asistente: lo que conteste. Solo se envía si se puede poner el modelo pedido; si pide
    permiso para algo, se cierra sin contestarle (`refused`: cómo decirlo)."""
    finished = Event()
    answer: list[str] = []
    problems: list[str] = []
    client: AcpClient | None = None

    def end(problem: str = ""):
        if problem:
            problems.append(problem)
        finished.set()

    def update(data: dict):
        content = data.get("content")
        if data.get("sessionUpdate") == "agent_message_chunk" and isinstance(content, dict):
            answer.append(content.get("text", ""))

    def permission(_ident, _params):
        end(refused or _("El agente ha pedido permiso para usar una herramienta y la traducción se ha detenido, sin "
                         "concederlo ni denegarlo."))

    def turned(stop: str, problem: str):
        end(problem or ("" if stop in ("", "end_turn") else _("La respuesta se ha cortado ({stop}).").format(stop=stop)))

    def send():
        client.prompt(prompt_content(prompt), turned)

    def ready(problem: str):
        if problem:
            return end(problem)
        models = dict(select_options(client.config.get("model") or {}))
        if not models:
            return send()
        if model not in models:
            return end(_("El modelo «{model}» no está disponible: elige otro en Ajustes → Asistente.").format(
                model=model))
        client.set_option("model", model, lambda problem: end(problem) if problem else send())

    work.mkdir(parents=True, exist_ok=True)
    try:
        client = AcpClient(command, work, update, permission, end, login_shell=login_shell)
    except OSError as error:
        raise TranslationError(str(error)) from error
    try:
        client.start(ready)
        if not finished.wait(timeout):
            raise TranslationError(_("El asistente tarda demasiado: prueba con otro modelo."))
    finally:
        client.close()
    if problems:
        raise TranslationError(problems[0])
    return "".join(answer)


def translate(command: list[str], work: Path, sections: Sequence[Section], model: str, login_shell: bool = True,
              timeout: float = TIMEOUT) -> list[Section]:
    """La ficha en español: lo que se repite sale del glosario y al agente solo se le piden los demás valores. Bloquea
    hasta que conteste: se llama desde un hilo. Solo se envía si se puede poner el modelo pedido."""
    wanted = pending(list(sections))
    if not wanted:
        return localize(list(sections))
    answer = ask(command, work, PROMPT + to_json(wanted), model, login_shell, timeout)
    return localize(list(sections), from_json(answer, wanted))


def list_models(command: list[str], work: Path, login_shell: bool = True, timeout: float = 60) -> list[str]:
    """Los modelos que ofrece el agente. Abre una sesión y la cierra sin enviar ningún mensaje: no gasta cuota."""
    finished = Event()
    problems: list[str] = []

    def end(problem: str = ""):
        if problem:
            problems.append(problem)
        finished.set()

    work.mkdir(parents=True, exist_ok=True)
    try:
        client = AcpClient(command, work, lambda _u: None, lambda _i, _p: None, end, login_shell=login_shell)
    except OSError as error:
        raise TranslationError(str(error)) from error
    try:
        client.start(end)
        if not finished.wait(timeout):
            raise TranslationError(_("El asistente tarda demasiado en responder."))
        if problems:
            raise TranslationError(problems[0])
        return [value for value, _name in select_options(client.config.get("model") or {})]
    finally:
        client.close()


def flat(sections: Sequence[Section]) -> list[tuple[str, str]]:
    return [pair for section in sections for pair in section.fields]


def fields(original: Sequence[Section]) -> list[str]:
    """Un nombre estable para cada dato de la ficha: su apartado y su etiqueta en el libro (numerada si se repite)."""
    found: dict[str, int] = {}
    names = []
    for section in original:
        for label, _value in section.fields:
            name = f"{section.title}/{label}"
            found[name] = found.get(name, 0) + 1
            names.append(name if found[name] == 1 else f"{name}/{found[name]}")
    return names


def with_edits(original: Sequence[Section], shown: Sequence[Section], edits: dict[str, str]) -> list[Section]:
    """La ficha como se enseña, con tus correcciones por encima."""
    names = iter(fields(original))
    result = []
    for section in shown:
        result.append(Section(section.title, [(label, edits.get(next(names), value))
                                              for label, value in section.fields]))
    return result


def _twins(record: str) -> tuple[str, str]:
    """Las dos claves de un personaje («libro:página:puesto» y «libro:página:fixed:puesto»)."""
    head, _colon, member = record.rpartition(":")
    head = head.removesuffix(":fixed")
    return f"{head}:{member}", f"{head}:fixed:{member}"


class Translations:
    """Lo que tu asistente ya tradujo, guardado en tu equipo. Cada ficha se reconoce por su texto en inglés; solo se
    guardan los valores, y los apartados y etiquetas salen siempre del glosario."""

    def __init__(self, path: Path):
        self.path = path
        try:
            self.known: dict = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.known = {}

    @staticmethod
    def key(original: Sequence[Section]) -> str:
        return hashlib.sha256(to_json([asdict(section) for section in original]).encode()).hexdigest()

    def get(self, original: Sequence[Section]) -> list[Section] | None:
        try:
            values = from_json(self.known[self.key(original)], pending(list(original)))
        except (KeyError, TypeError, AttributeError, TranslationError):
            return None
        return localize(list(original), values)

    def forget(self, originals: Sequence[Sequence[Section]]) -> None:
        """Olvida la traducción guardada de esos textos: se vuelven a ver en inglés."""
        for original in originals:
            self.known.pop(self.key(original), None)
            self.known.get("titles", {}).pop(self.key(original), None)
        self._save()

    def titles(self, original: Sequence[Section]) -> dict[str, str]:
        """Los subtítulos traducidos de esa ficha (nombres de poderes y bloques): en inglés -> en español."""
        found = self.known.get("titles", {}).get(self.key(original), {})
        return {str(key): str(value) for key, value in found.items() if value} if isinstance(found, dict) else {}

    def store_titles(self, original: Sequence[Section], titles: dict[str, str]) -> None:
        if titles:
            self.known.setdefault("titles", {})[self.key(original)] = {**self.titles(original), **titles}
            self._save()

    # ---- Tus correcciones --------------------------------------------------------------
    # Van aparte de la traducción y ligadas a la ficha del libro y a cada dato, no al texto leído: mandan sobre lo
    # automático, y no se pierden al volver a traducir ni si algún día la página se lee de otra forma.
    def edits(self, record: str) -> dict[str, str]:
        found = self.known.get("edits", {}).get(record, {})
        return dict(found) if isinstance(found, dict) else {}

    def edit(self, record: str, original: Sequence[Section], shown: Sequence[Section], typed: dict[str, str]) -> None:
        """Guarda lo que difiere de `shown` (lo que se enseñaba antes de editar, sin tus cambios) y olvida lo que
        has vuelto a dejar igual."""
        edits = self.edits(record)
        automatic = {key: value for key, (_label, value) in zip(fields(original), flat(shown), strict=True)}
        for key, value in typed.items():
            if value == automatic.get(key):
                edits.pop(key, None)
            else:
                edits[key] = value
        self._set_edits(record, edits)

    def replace_edits(self, record: str, edits: dict[str, str]) -> None:
        """Las correcciones de algo que no son apartados con datos (las características del juego de rol)."""
        self._set_edits(record, edits)

    def forget_edits(self, record: str) -> None:
        self._set_edits(record, {})

    # ---- Lo que corriges del inglés y el nombre en español --------------------------------
    # También ligados a la ficha del libro. Tus correcciones del inglés se aplican antes que nada (por eso, si cambia el
    # inglés, la traducción automática se pide de nuevo; la tuya, a cada dato, no se pierde).
    def original_edits(self, record: str) -> dict[str, str]:
        found = self.known.get("original_edits", {}).get(record, {})
        return dict(found) if isinstance(found, dict) else {}

    def edit_original(self, record: str, original: Sequence[Section], typed: dict[str, str]) -> None:
        """Guarda lo que difiere del texto leído (`original`, sin tus cambios) y olvida lo que has vuelto a dejar igual."""
        edits = self.original_edits(record)
        read = {key: value for key, (_label, value) in zip(fields(original), flat(original), strict=True)}
        for key, value in typed.items():
            if value == read.get(key):
                edits.pop(key, None)
            else:
                edits[key] = value
        self._set_original_edits(record, edits)

    def emptied(self, record: str, original: Sequence[Section], spanish: bool = True) -> set[str]:
        """Los datos cuyo texto has dejado vacío (en inglés o, con `spanish`, también en español): es quitarlos."""
        found = {**(self.edits(record) if spanish else {}), **{
            name: value for name, value in self.original_edits(record).items() if value == ""}}
        return {name for name in fields(original) if found.get(name) == ""}

    def forget_original_edits(self, record: str) -> None:
        self._set_original_edits(record, {})

    def _set_original_edits(self, record: str, edits: dict[str, str]) -> None:
        every = self.known.setdefault("original_edits", {})
        if edits:
            every[record] = edits
        else:
            every.pop(record, None)
        self._save()

    # ---- El nivel que eliges en una escalera -------------------------------------------------
    # Aparte de las correcciones del texto: cambiar un nivel no obliga a traducir la ficha otra vez.
    def levels(self, record: str) -> dict[str, int]:
        found = self.known.get("levels", {}).get(record, {})
        return {key: step for key, step in found.items() if isinstance(step, int)} if isinstance(found, dict) else {}

    def set_levels(self, record: str, chosen: dict[str, int]) -> None:
        every = self.known.setdefault("levels", {})
        if chosen:
            every[record] = dict(chosen)
        else:
            every.pop(record, None)
        self._save()

    def doubts(self, record: str) -> dict[str, bool]:
        """Dato (o «dato\\tsituación», para una variante) -> si has dicho que su nivel es solo posible (o, con False, que
        es seguro aunque el libro dude)."""
        found = self.known.get("doubts", {}).get(record, {})
        return {key: said for key, said in found.items() if isinstance(said, bool)} if isinstance(found, dict) else {}

    def set_doubts(self, record: str, said: dict[str, bool]) -> None:
        every = self.known.setdefault("doubts", {})
        if said:
            every[record] = dict(said)
        else:
            every.pop(record, None)
        self._save()

    def renewals(self, record: str) -> dict[str, bool]:
        """Dato -> si has dicho que además se regenera (o, con False, que no, aunque el libro lo diga)."""
        found = self.known.get("renewals", {}).get(record, {})
        return {key: said for key, said in found.items() if isinstance(said, bool)} if isinstance(found, dict) else {}

    def set_renewals(self, record: str, said: dict[str, bool]) -> None:
        every = self.known.setdefault("renewals", {})
        if said:
            every[record] = dict(said)
        else:
            every.pop(record, None)
        self._save()

    def variants(self, record: str) -> dict[str, list[tuple[str, int]]]:
        """Las variantes que has puesto: dato -> [(situación, escalón)]. Una lista vacía quita las del libro."""
        found = self.known.get("variants", {}).get(record, {})
        try:
            return {key: [(str(name), int(step)) for name, step in rows] for key, rows in found.items()}
        except (AttributeError, TypeError, ValueError):
            return {}

    def set_variants(self, record: str, chosen: dict[str, list[tuple[str, int]]]) -> None:
        every = self.known.setdefault("variants", {})
        if chosen:
            every[record] = {key: [list(row) for row in rows] for key, rows in chosen.items()}
        else:
            every.pop(record, None)
        self._save()

    def variant_names(self, record: str) -> dict[str, str]:
        """Cómo se llaman en inglés las variantes a las que se lo has puesto: situación -> en inglés."""
        found = self.known.get("variant_names", {}).get(record, {})
        return {str(key): str(value) for key, value in found.items() if value} if isinstance(found, dict) else {}

    def set_variant_names(self, record: str, chosen: dict[str, str]) -> None:
        every = self.known.setdefault("variant_names", {})
        if chosen:
            every[record] = dict(chosen)
        else:
            every.pop(record, None)
        self._save()

    def name(self, record: str) -> str:
        """El nombre del personaje en español, si lo has puesto."""
        found = self.known.get("names", {}).get(record, "")
        return found if isinstance(found, str) else ""

    def names(self) -> dict[str, str]:
        """Todos los nombres en español que has puesto: clave -> nombre."""
        found = self.known.get("names", {})
        return {key: name for key, name in found.items() if isinstance(name, str) and name} if isinstance(
            found, dict) else {}

    def member_name(self, record: str) -> str:
        """El nombre en español de un personaje del juego de rol, se pusiera sobre lo leído o sobre tu ficha corregida."""
        plain, fixed = _twins(record)
        own = self.name(record)
        return own or self.name(plain if record == fixed else fixed)

    def set_member_name(self, record: str, text: str) -> None:
        """Vale para las dos: corregir la ficha, o volver a lo leído, no te cambia el nombre."""
        for key in _twins(record):
            self.set_name(key, text)

    @staticmethod
    def form_key(member: str, form: int) -> str:
        """Con qué se guarda el nombre en español de una forma de ese personaje."""
        return f"{member}#{form}"

    def set_name(self, record: str, text: str) -> None:
        names = self.known.setdefault("names", {})
        if text.strip():
            names[record] = text.strip()
        else:
            names.pop(record, None)
        self._save()

    def _set_edits(self, record: str, edits: dict[str, str]) -> None:
        every = self.known.setdefault("edits", {})
        if edits:
            every[record] = edits
        else:
            every.pop(record, None)
        self._save()

    def store(self, original: Sequence[Section], translated: Sequence[Section]) -> None:
        values = [shown for ours, theirs in zip(original, translated, strict=True)
                  for (label, value), (_name, shown) in zip(ours.fields, theirs.fields, strict=True)
                  if value and not resolved(label, value)]
        self.known[self.key(original)] = to_json(values)
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps(self.known, ensure_ascii=False), encoding="utf-8")
        draft.replace(self.path)
