"""Ejecutar los programas externos que leen y escriben archivos (`unrar`, `rar`, `7z`) sin que puedan preguntar nada.

Ante un archivo con contraseña la piden por teclado y se quedan esperando: lanzada la aplicación desde un terminal,
cuatro archivos así bastaban para dejar parada la indexación. Por eso no reciben entrada, corren sin terminal de control
(`unrar` y `7z` lo abren por su cuenta si lo hay) y, al leer, se les dice que no pregunten. No se intenta ninguna
contraseña: un archivo protegido simplemente no se puede leer."""
import subprocess
from pathlib import Path

# SOLO órdenes que leen. Al añadir archivos esa opción no es inocua: «rar a -p-» cifra lo que añade con la contraseña
# «-» (y «7z a -p», con una vacía), así que el ComicInfo.xml quedaría cifrado. Allí basta con no dar entrada ni terminal
_NO_PASSWORD = {"unrar": ({"l", "lb", "lt", "p", "t", "x", "e"}, "-p-"),
                "rar": ({"l", "lb", "lt", "p", "t", "x", "e"}, "-p-"),
                "7z": ({"l", "t", "x", "e"}, "-p")}


def no_password(command: list[str]) -> list[str]:
    """La orden con la opción de no pedir contraseña, si es de las que la admiten sin cambiar lo que hacen."""
    if len(command) < 2:
        return command
    verbs, flag = _NO_PASSWORD.get(Path(command[0]).name, (set(), ""))
    return [command[0], command[1], flag, *command[2:]] if command[1] in verbs else command


def run_tool(command: list[str], **options) -> subprocess.CompletedProcess:
    """`subprocess.run` capturando la salida y sin forma de preguntar."""
    return subprocess.run(no_password(command), capture_output=True, stdin=subprocess.DEVNULL, start_new_session=True,
                          check=False, **options)
