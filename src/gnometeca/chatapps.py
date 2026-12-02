"""Preguntar en las aplicaciones de escritorio de Claude y ChatGPT, con el chat de tu suscripción.

La aplicación solo prepara el mensaje y copia la portada: pegar, enviar y leer la respuesta es cosa tuya. No escribe en
esas aplicaciones ni lee nada de ellas.
"""
from collections.abc import Iterable
from typing import NamedTuple
from urllib.parse import quote

from .i18n import _

MAX_CANDIDATES = 5
LINK_LIMIT = 14000   # lo que Claude admite en `q` (ChatGPT no documenta su límite)


class ChatApp(NamedTuple):
    name: str
    desktop_id: str          # su lanzador: si no está, la aplicación no se ofrece
    link: str                # enlace que abre un chat nuevo con el mensaje escrito, sin enviarlo


APPS = (
    ChatApp("Claude", "com.anthropic.Claude.desktop", "claude://claude.ai/new?q={q}"),
    # El `codex://` de siempre de su app: comprobado que escribe el mensaje en el modo Chat (su documentación no dice
    # en qué modo abre, así que la barra pide mirarlo)
    ChatApp("ChatGPT", "chatgpt.desktop", "codex://new?prompt={q}"),
)


def installed(desktop_ids: Iterable[str]) -> list[ChatApp]:
    known = set(desktop_ids)
    return [app for app in APPS if app.desktop_id in known]


def message(fields: tuple[str, str, str, str], candidates: Iterable) -> str:
    """El texto para el chat: como el de Uatu, pero sin la orden local (un chat no puede ejecutarla), con lo que haya en
    los campos y los primeros candidatos. No lleva rutas; de «Mi colección» va el nombre del archivo, sin extensión,
    que es su título."""
    parts = [_("Identifica el cómic de la portada que te adjunto y dame título, número, editorial, año, edición (país e "
               "idioma) y autores si los conoces. Si puedes, búscalo en la web. Para ediciones españolas son útiles "
               "Tebeosfera, Whakoom, Panini.es, Norma, Zona Negativa y fichas.universomarvel.com. Si no estás seguro, "
               "dilo y explica en qué te basas.")]
    labels = (_("Título"), _("Número"), _("Editorial"), _("Año"))
    if known := [f"{label}: {value}" for label, value in zip(labels, fields) if value]:
        parts.append(_("Datos que tengo, sin confirmar:") + "\n" + "\n".join(known))
    if listed := [_candidate_line(candidate) for candidate in list(candidates)[:MAX_CANDIDATES]]:
        parts.append(_("Candidatos que propone mi programa; pueden estar equivocados:") + "\n" + "\n".join(listed))
    return "\n\n".join(parts)


def _candidate_line(candidate) -> str:
    # en «Mi colección» el subtítulo es la carpeta del archivo: no sale de tu equipo
    subtitle = "" if candidate.path else candidate.subtitle
    details = " · ".join(part for part in (subtitle, candidate.publisher, candidate.year) if part)
    number = f" #{candidate.number}" if candidate.number else ""
    if number and candidate.title.endswith(number):
        number = ""
    return f"- {candidate.title}{number} ({candidate.source})" + (f": {details}" if details else "")


def link(app: ChatApp, text: str) -> str:
    return app.link.format(q=quote(text[:LINK_LIMIT], safe=""))
