"""Lee un artículo de Wikipedia (el HTML que da su API) en las partes que enseña el panel: la imagen y los datos de la
ficha lateral, la introducción y las secciones. Lo que no es texto del artículo (referencias, navegación, avisos de
edición…) se deja fuera."""
import re
from dataclasses import dataclass, field

from .umficha import Node, parse_tree

# secciones que solo sirven en la web
SKIPPED_SECTIONS = {"referencias", "enlaces externos", "notas", "véase también", "vease tambien", "bibliografía"}
_SKIPPED_CLASSES = {"reference", "mw-editsection", "noprint", "navbox", "listaref", "references", "mw-references",
                    "mw-authority-control", "hatnote", "mbox-small", "ambox", "metadata", "gallery", "toc",
                    "mw-empty-elt", "mw-cite-backlink"}
_SKIPPED_TAGS = {"style", "script", "table", "figure", "sup"}
_BREAKS = {"br", "li", "p", "div", "dd", "dt", "tr"}


@dataclass
class WikiSection:
    title: str
    blocks: list[tuple[str, str]] = field(default_factory=list)   # («p» | «li» | «h», texto)


@dataclass
class WikiPage:
    title: str = ""
    image: str = ""           # dirección de la miniatura
    image_page: str = ""      # su página, con el autor y la licencia
    facts: list[tuple[str, str]] = field(default_factory=list)   # etiqueta vacía: el rótulo de un grupo
    lead: list[tuple[str, str]] = field(default_factory=list)
    sections: list[WikiSection] = field(default_factory=list)


def _classes(node: Node) -> set[str]:
    return set(node.attrs.get("class", "").split())


def _skipped(node: Node) -> bool:
    return node.tag in _SKIPPED_TAGS or bool(_classes(node) & _SKIPPED_CLASSES)


def _lines(node: Node) -> list[str]:
    """El texto de `node` sin lo descartado, partido donde la web parte las líneas."""
    parts: list[str] = []

    def walk(current: Node):
        for child in current.children:
            if isinstance(child, str):
                parts.append(child.replace("\n", " "))
            elif not _skipped(child):
                if child.tag in _BREAKS:
                    parts.append("\n")
                walk(child)
                if child.tag in _BREAKS:
                    parts.append("\n")
    walk(node)
    lines = (re.sub(r"\s+", " ", line.replace("\xa0", " ").replace("\u200b", "")).strip()
             for line in "".join(parts).split("\n"))
    return [re.sub(r" ([,.;:)])", r"\1", line).replace("( ", "(") for line in lines if line]


def _url(href: str) -> str:
    if href.startswith("//"):
        return "https:" + href
    return "https://es.wikipedia.org" + href if href.startswith("/") else href


def _infobox(box: Node, page: WikiPage) -> None:
    for row in box.find_all("tr"):
        if not page.image:   # la primera imagen de verdad: los iconos diminutos no cuentan
            for image in row.find_all("img"):
                width = image.attrs.get("width", "")
                if width.isdigit() and int(width) >= 100:
                    page.image = _url(image.attrs.get("src", ""))
                    link = image.parent
                    page.image_page = _url(link.attrs.get("href", "")) if link is not None and link.tag == "a" else ""
                    break
        cells = [c for c in row.children if isinstance(c, Node) and c.tag in ("th", "td") and not _skipped(c)]
        texts = [_lines(c) for c in cells]
        if len(cells) == 2 and texts[0] and texts[1]:
            page.facts.append((" ".join(texts[0]), "\n".join(texts[1])))
        elif len(cells) == 1 and cells[0].tag == "th" and texts[0] and page.facts:
            page.facts.append(("", " ".join(texts[0])))
    while page.facts and not page.facts[-1][0]:   # un rótulo sin datos debajo
        page.facts.pop()


def parse_article(html: str, title: str) -> WikiPage:
    tree = parse_tree(html)
    page = WikiPage(title)
    root = next((n for n in tree.walk() if "mw-parser-output" in _classes(n)), tree)
    section: WikiSection | None = None
    skipping = False

    def add(kind: str, text: str):
        if not skipping:
            (page.lead if section is None else section.blocks).append((kind, text))

    def read(node: Node):
        nonlocal section, skipping
        for child in node.children:
            if not isinstance(child, Node):
                continue
            if child.tag == "table" and "infobox" in _classes(child):
                _infobox(child, page)
            elif _skipped(child):
                continue
            elif child.tag in ("h2", "h3", "h4"):
                text = " ".join(_lines(child))
                if child.tag == "h2":
                    skipping = text.lower() in SKIPPED_SECTIONS
                    section = WikiSection(text)
                    if not skipping:
                        page.sections.append(section)
                elif text:
                    add("h", text)
            elif child.tag == "p":
                if text := " ".join(_lines(child)):
                    add("p", text)
            elif child.tag in ("li", "dd", "dt"):
                for line in _lines(child):
                    add("li", line)
            else:
                read(child)

    read(root)
    for found in page.sections:   # un subtítulo sin nada debajo no se enseña
        found.blocks = [b for n, b in enumerate(found.blocks)
                        if b[0] != "h" or (n + 1 < len(found.blocks) and found.blocks[n + 1][0] != "h")]
    page.sections = [s for s in page.sections if s.blocks]
    return page
