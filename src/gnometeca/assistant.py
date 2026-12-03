"""Asistente de IA: la CLI de OpenCode del usuario, en el panel de la aplicación (ver acp.py).

La aplicación no toca credenciales ni llama a ninguna API: el modelo y su cuenta son los que haya en OpenCode.
"""
import os
import shlex
import shutil
from pathlib import Path

from .i18n import _

# la orden que arranca el agente; siempre OpenCode, por Agent Client Protocol
AGENT_COMMAND = ("opencode", "acp")
PROMPT = ("Identifica el cómic de la portada @{image} y dame título, número, editorial, año, edición "
          "(país e idioma) y autores si los conoces. Puedes buscar en la web y consultar mi índice local de "
          "Grand Comics Database con la orden `gnometeca buscar \"título\" número` "
          "(esa orden no abre ninguna ventana; `gnometeca --help` muestra el uso). "
          "Para ediciones españolas son útiles Tebeosfera, Whakoom, Panini.es, Norma (normaeditorial.com y "
          "normacomics.com) y Zona Negativa; para Marvel, fichas.universomarvel.com (Forum, Planeta, Panini: trae "
          "fecha, precio y el número original) y, para DC, dc.com (web oficial, en inglés) y dc.fandom.com (número "
          "original y fechas). "
          "Si no estás seguro, dilo y explica en qué te basas.")


def build_prompt(image_name: str, template: str = PROMPT) -> str:
    """El mensaje para el asistente: `template` (el editable de Ajustes o el de serie) con `{image}` ya sustituido."""
    return (template.strip() or PROMPT).replace("{image}", image_name)


DEFAULT_NAME = "Uatu"


def in_character(prompt: str, name: str, personality: str) -> str:
    """El mensaje con el nombre y la personalidad elegidos en Ajustes. Sin nada elegido, queda tal cual: con la
    personalidad se piden guiños al personaje, sin perder rigor en la identificación."""
    name, personality = name.strip(), personality.strip()
    if not personality and name in ("", DEFAULT_NAME):
        return prompt
    parts = [prompt, _("En esta conversación te llamas {name}.").format(name=name or DEFAULT_NAME)]
    if personality:
        parts.append(_("Quiero que me respondas haciendo guiños a esta personalidad:") + "\n" + personality + "\n" +
                     _("Que se note en cada respuesta de la conversación: su forma de hablar, referencias a su historia y "
                       "su mundo, y comentarios propios del personaje sobre el cómic. Los guiños van aparte de los datos: "
                       "estos siguen siendo rigurosos, sin inventar nada, y si no estás seguro tienes que decirlo."))
    return "\n\n".join(parts)


def greeting_prompt(name: str, personality: str, hint: str = "") -> str:
    """El mensaje de antes del encargo: solo que salude, en su personaje. Sin la portada, no hay nada que buscar."""
    name = name.strip() or DEFAULT_NAME
    parts = [_("En esta conversación te llamas {name}.").format(name=name)]
    if personality.strip():
        parts.append(_("Esta es tu personalidad:") + "\n" + personality.strip())
    parts.append(_("Antes de empezar, dame la bienvenida en dos o tres frases, en tu personaje y con palabras distintas "
                   "cada vez. No hagas nada más: no uses herramientas ni leas archivos; el encargo llega en el siguiente "
                   "mensaje."))
    if hint.strip():
        parts.append(_("Para el saludo: {hint}").format(hint=hint.strip()))
    return "\n\n".join(parts)


def shell_argv(argv: list[str]) -> list[str]:
    """Lanza `argv` desde tu shell interactiva: así encuentra las CLIs que solo están en el PATH de tu ~/.bashrc
    (opencode en ~/.opencode/bin, por ejemplo), que una app lanzada desde el menú no ve."""
    shell = os.environ.get("SHELL") or "/bin/bash"
    return [shell, "-ic", "exec " + shlex.join(argv)]


def prepare_workspace(image: Path, base: Path) -> Path:
    """Carpeta de trabajo aparte con solo la portada: la sesión de IA no ve tus proyectos."""
    base.mkdir(parents=True, exist_ok=True)
    for old in base.glob("portada.*"):
        old.unlink()
    shutil.copyfile(image, base / f"portada{image.suffix.lower() or '.png'}")
    return base
