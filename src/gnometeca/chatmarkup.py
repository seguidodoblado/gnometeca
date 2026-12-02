"""El Markdown de las respuestas del asistente, en el marcado de Pango (sin interfaz). Solo lo que se lee mejor con
formato: negrita, cursiva, código, títulos, viñetas, enlaces y tablas; lo demás se queda como viene. Todo el texto se
escapa."""
import re
from dataclasses import dataclass
from html import escape

_INLINE = re.compile(r"`(?P<code>[^`\n]+)`"
                     r"|\*\*(?P<bold>(?=\S)(?:(?!\*\*)[^\n])+?(?<=\S))\*\*(?!\*)"   # puede llevar *cursiva* dentro
                     r"|(?<![\w*])\*(?P<italic>(?=[^\s*])[^*\n]*?(?<=[^\s*]))\*(?![\w*])"   # no «2 * 3»
                     r"|\[(?P<label>[^\]\n]+)\]\((?P<url>https?://[^)\s]+)\)"
                     r"|(?P<bare>https?://[^\s<>\"'`)\]*]+)")
_RULE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")   # la línea bajo la cabecera
_CELL = re.compile(r"(?<!\\)\|(?=(?:[^`]*`[^`]*`)*[^`]*$)")   # ni «\|» ni una barra dentro de `código` separan


def _inline(text: str) -> str:
    parts, last = [], 0
    for found in _INLINE.finditer(text):
        parts.append(escape(text[last:found.start()], quote=False))
        last = found.end()
        if found["code"] is not None:
            parts.append(f"<tt>{escape(found['code'], quote=False)}</tt>")
        elif found["bold"] is not None:
            parts.append(f"<b>{_inline(found['bold'])}</b>")
        elif found["italic"] is not None:
            parts.append(f"<i>{_inline(found['italic'])}</i>")
        else:
            url = found["url"] or found["bare"].rstrip(".,;:")
            label = found["label"] or url
            link = escape(url)
            parts.append(f'<a href="{link}" title="{link}">{escape(label, quote=False)}</a>')
            if found["bare"]:
                parts.append(escape(found["bare"][len(url):], quote=False))
    parts.append(escape(text[last:], quote=False))
    return "".join(parts)


def markup(text: str) -> str:
    """El marcado Pango de una respuesta, aunque aún esté a medias (llega por trozos): nunca deja etiquetas abiertas."""
    lines, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced or line.lstrip().startswith("|"):   # código y tablas: en monoespaciada, tal cual
            lines.append(f"<tt>{escape(line, quote=False)}</tt>")
        elif heading := re.match(r"\s*#{1,6}\s+(.*)", line):
            lines.append(f"<b>{_inline(heading[1].replace('**', ''))}</b>")
        elif bullet := re.match(r"(\s*)[-*]\s+(.*)", line):
            lines.append(f"{bullet[1]}• {_inline(bullet[2])}")
        else:
            lines.append(_inline(line))
    return "\n".join(lines).strip("\n")


@dataclass(frozen=True)
class Text:
    markup: str


@dataclass(frozen=True)
class Table:
    header: tuple[str, ...]                 # cada celda, ya en marcado
    rows: tuple[tuple[str, ...], ...]


def _cells(line: str) -> list[str]:
    line = line.strip()
    parts = _CELL.split(line.removeprefix("|"))
    if parts and not parts[-1].strip() and line.endswith("|"):
        parts.pop()
    return [part.strip().replace("\\|", "|") for part in parts]


def blocks(text: str) -> list[Text | Table]:
    """La respuesta en trozos de texto (marcado) y tablas, para pintar cada tabla como tal. Una tabla es una cabecera
    seguida de su línea de guiones; mientras no llegue esa línea, se ve como texto. Dentro de un bloque de código no hay
    tablas."""
    found: list[Text | Table] = []
    lines, pending, fenced, at = text.split("\n"), [], False, 0

    def flush():
        # un bloque de código abierto antes del corte ya está resuelto: cada tramo se formatea entero
        if (shown := markup("\n".join(pending))).strip():
            found.append(Text(shown))
        pending.clear()

    while at < len(lines):
        line = lines[at]
        if line.lstrip().startswith("```"):
            fenced = not fenced
        header = not fenced and line.lstrip().startswith("|") and at + 1 < len(lines) and _RULE.match(lines[at + 1])
        if not header:
            pending.append(line)
            at += 1
            continue
        flush()
        names, rows = _cells(line), []
        at += 2
        while at < len(lines) and lines[at].lstrip().startswith("|"):
            cells = _cells(lines[at])
            rows.append(tuple(_inline(c) for c in (cells + [""] * len(names))[:len(names)]))
            at += 1
        found.append(Table(tuple(_inline(name) for name in names), tuple(rows)))
    flush()
    return found
