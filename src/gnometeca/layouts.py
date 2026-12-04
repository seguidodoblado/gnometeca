"""Pedir a tu asistente cómo repartir la prosa larga, y guardar lo que aceptes (sin interfaz).

Al modelo le llegan las frases numeradas y solo contesta con números: los trozos se sacan del texto original, así que
no puede reescribir ni inventar nada. Cada reparto se guarda por la huella de su texto: si el texto cambia, deja de
aplicarse, y cada idioma tiene el suyo."""
import hashlib
import json
from collections.abc import Callable, Sequence
from pathlib import Path

from . import textlayout, translate
from .i18n import _

BATCH = 12000       # letras por petición
PROMPT = (
    "Reparte en párrafos y listas unos textos largos. Es un encargo de maquetación: no uses herramientas ni busques "
    "nada. Recibes una lista JSON de textos; cada texto es la lista de sus frases, numeradas desde 1. No devuelvas las "
    "frases. Responde solo con una lista JSON con un plan por texto, en el mismo orden. Cada plan es una lista de pares "
    '[número, tipo] de las frases donde empieza algo: "p" un párrafo, "l" un elemento de una lista, "t" un título (la '
    "frase entera lo es). Las frases que no nombres siguen en el trozo anterior. Agrupa por temas, sin párrafos de una "
    "sola frase salvo que haga falta.\n\n")


def batches(texts: Sequence[str], size: int = BATCH) -> list[list[str]]:
    """Los textos en tandas de hasta `size` letras (uno más largo va solo)."""
    found: list[list[str]] = []
    for text in texts:
        if found and sum(map(len, found[-1])) + len(text) <= size:
            found[-1].append(text)
        else:
            found.append([text])
    return found


def arrange(command: list[str], work: Path, texts: Sequence[str], model: str, login_shell: bool = True,
            timeout: float = translate.TIMEOUT,
            failed: Callable[[str], None] | None = None) -> dict[str, list[textlayout.Block]]:
    """Texto -> sus trozos, para los que el modelo proponga partir, en una o varias peticiones. Si una falla, se
    entrega lo que ya haya (lo demás se puede volver a pedir) y el motivo va a `failed`. Bloquea: se llama desde un
    hilo."""
    found: dict[str, list[textlayout.Block]] = {}
    for group in batches(texts):
        try:
            found.update(_ask(command, work, group, model, login_shell, timeout))
        except translate.TranslationError as error:
            if not found:
                raise
            if failed:
                failed(str(error))
            break
    return found


def _ask(command: list[str], work: Path, texts: list[str], model: str, login_shell: bool,
         timeout: float) -> dict[str, list[textlayout.Block]]:
    sent = [[[number, text[a:b]] for number, (a, b) in enumerate(textlayout.sentences(text), 1)] for text in texts]
    answer = translate.ask(command, work, PROMPT + json.dumps(sent, ensure_ascii=False), model, login_shell, timeout,
                           _("El agente ha pedido permiso para usar una herramienta y la maquetación se ha detenido, "
                             "sin concederlo ni denegarlo."))
    for plans in translate._lists(answer):
        if len(plans) == len(texts) and all(isinstance(plan, list) for plan in plans):
            return {text: blocks for text, plan in zip(texts, plans, strict=True)
                    if (blocks := textlayout.planned(text, plan))}
    raise translate.TranslationError(_("La respuesta no es un reparto de esos textos: se dejan como están."))


def _key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _checked(text: str, rows) -> list[textlayout.Block]:
    """Los trozos guardados, solo si cubren el texto en orden y no dejan fuera nada más que espacios."""
    try:
        found = [textlayout.Block(int(a), int(b), bool(item), int(bold)) for a, b, item, bold in rows]
    except (TypeError, ValueError):
        return []
    at = 0
    for block in found:
        if not (at <= block.start < block.end <= len(text) and 0 <= block.bold <= block.end - block.start) \
                or text[at:block.start].strip():
            return []
        at = block.end
    return found if not text[at:].strip() else []


class Layouts:
    def __init__(self, path: Path):
        self.path = path
        try:
            self.known = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.known = {}
        if not isinstance(self.known, dict):
            self.known = {}

    def get(self, text: str) -> list[textlayout.Block]:
        rows = self.known.get(_key(text))
        return _checked(text, rows) if rows else []

    def update(self, found: dict[str, list[textlayout.Block]], forget: Sequence[str] = ()) -> None:
        for text in forget:
            self.known.pop(_key(text), None)
        for text, blocks in found.items():
            self.known[_key(text)] = [[b.start, b.end, b.item, b.bold] for b in blocks]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps(self.known), encoding="utf-8")
        draft.replace(self.path)
