"""Órdenes de línea de comandos; `buscar` la usa el asistente de IA para consultar el índice local."""
import sys
from pathlib import Path

from . import __version__
from .gcd import GcdIndex
from .i18n import _
from .identify import search_gcd
from .settings import GCD_DB


def buscar(args: list[str]) -> int:
    if not args:
        print(_('Uso: gnometeca buscar "título" [número]'), file=sys.stderr)
        return 2
    index = GcdIndex(GCD_DB)
    if not index.is_ready():
        print(_("No hay índice de GCD: impórtalo desde Ajustes (Importar volcado de GCD)."), file=sys.stderr)
        return 1
    found = search_gcd(index, args[0], args[1] if len(args) > 1 else "")
    for candidate in found:
        print(f"{candidate.title} | {candidate.subtitle} | {candidate.url}")
    if not found:
        print(_("Sin resultados."))
    return 0


USAGE = _("""Uso:
  gnometeca                              abre la aplicación
  gnometeca portada.jpg                  abre la aplicación con esa portada (imagen, CBR o CBZ)
  gnometeca buscar "título" [número]     busca en el índice local de GCD, sin abrir la aplicación
  gnometeca --version                    muestra la versión
  gnometeca --help                       muestra esta ayuda""")


def dispatch(args: list[str]) -> Path | None:
    """Decide qué hacer con los argumentos. Devuelve la portada con la que abrir la interfaz (o None).

    Solo se abre la interfaz sin argumentos o con un archivo que exista: una orden desconocida
    (`--help`, `search`, una errata…) nunca debe abrir otra ventana, porque el asistente de IA las prueba.
    """
    if not args:
        return None
    if args[0] in ("-h", "--help", "help", "ayuda"):
        print(USAGE)
        raise SystemExit(0)
    if args[0] in ("-V", "--version", "version"):
        print(f"gnometeca {__version__}")
        raise SystemExit(0)
    if args[0] == "buscar":
        raise SystemExit(buscar(args[1:]))
    if len(args) == 1 and Path(args[0]).is_file():
        return Path(args[0])
    print(_("Orden no reconocida: {args}\n\n{USAGE}").format(args=' '.join(args), USAGE=USAGE), file=sys.stderr)
    raise SystemExit(2)
