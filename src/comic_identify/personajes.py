"""Las fichas de personajes de Universo Marvel (sin interfaz): su índice, cada ficha y a cuál se refiere un nombre de un
cómic. Solo se enlaza lo que coincide con claridad: es preferible no enlazar a enlazar con otro personaje."""
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from .gcd import fold
from .umficha import Node, parse_tree

INDEX_PAGE = "personajes/index.html"


@dataclass
class CharacterRef:
    name: str          # como lo escribe el índice: «Ant-Man (Henry Pym)»
    page: str          # «personajes/ant_man.html»


@dataclass
class CharacterSection:
    title: str
    paragraphs: list[str] = field(default_factory=list)


@dataclass
class Character:
    title: str = ""
    images: list[tuple[str, str]] = field(default_factory=list)     # (ruta, pie); la primera es la principal
    facts: list[tuple[str, str]] = field(default_factory=list)      # («Nombre real», «Aaron Stack»)
    sections: list[CharacterSection] = field(default_factory=list)  # poderes, biografía…
    notice: str = ""     # el aviso de la web: de quién son los personajes y si la ficha la ha escrito una IA


def _has_class(node: Node, name: str) -> bool:
    return name in node.attrs.get("class", "").split()


def _path(href: str, page_url: str) -> str:
    return urljoin(page_url, href).split("://", 1)[-1].split("/", 1)[-1]


def parse_character_index(html: str, page_url: str) -> list[CharacterRef]:
    found: dict[tuple[str, str], CharacterRef] = {}
    for block in (n for n in parse_tree(html).walk() if _has_class(n, "indice-lista")):
        for link in block.find_all("a"):
            href, name = link.attrs.get("href", "").strip(), link.text()
            if name and href.lower().endswith(".html"):
                found.setdefault((name, href), CharacterRef(name, _path(href, page_url)))
    return list(found.values())


def parse_character(html: str, page_url: str) -> Character:
    """Una ficha de personaje. Lo que no encuentra queda vacío."""
    tree = parse_tree(html)
    character = Character()
    if (title := next((n for n in tree.walk() if _has_class(n, "titulo-personaje")), None)) is not None:
        character.title = title.text()
    if (box := next((n for n in tree.walk() if _has_class(n, "imagen-personaje")), None)) is not None:
        for image in box.find_all("img"):
            if source := image.attrs.get("src", "").strip():
                character.images.append((_path(source, page_url), image.attrs.get("alt", "")))
    for block in (n for n in tree.walk() if _has_class(n, "info")):
        section = None
        for paragraph in block.find_all("p"):
            text, label = paragraph.text(), paragraph.find("strong")
            if label is None:
                if section is not None and text:
                    section.paragraphs.append(text)
                continue
            heading = label.text()
            value = text.removeprefix(heading).strip()
            heading = heading.rstrip(": ")
            if value:
                value = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", value))
                character.facts.append((heading, value))
                section = None
            else:
                section = CharacterSection(heading)
                character.sections.append(section)
    character.notice = next((n.text() for n in tree.find_all("p") if "propiedad de marvel" in n.text().lower()), "")
    return character


def _keys(name: str) -> tuple[str, str, str]:
    """(nombre completo, sin el paréntesis, lo del paréntesis), sin tildes ni mayúsculas."""
    inside = re.search(r"\(([^()]*)\)", name)
    return (fold(name).strip(), fold(re.sub(r"\s*\([^()]*\)", "", name)).strip(),
            fold(inside.group(1)).strip() if inside else "")


# anotaciones de cómo sale un personaje en una historia: no forman parte de su nombre
_APPEARANCE = re.compile(r"\s*\((?:[^()]*\b(?:flashback|voz|escenas|foto(?:graf[ií]a)?|menci[oó]n|cameo|recuerdo|sue[nñ]o)\b"
                         r"[^()]*)\)", re.IGNORECASE)


@dataclass
class Target:
    """A qué se refiere un nombre de un cómic."""
    query: str                    # con qué buscarlo fuera: sin tratamientos («Brigid O'Rielly», no «Detective…»)
    pages: list[CharacterRef]     # sus fichas en Universo Marvel: ninguna, una o varias donde elegir


def resolve_character(name: str, link: list[str] | None, index: list[CharacterRef]) -> Target:
    """El enlace de la propia web manda: dice qué versión es. Los que acaban en un número son de la antigua enciclopedia
    y ya no existen (dan 404): de ellos solo vale qué parte del texto es el nombre."""
    label, page = link if link else ("", "")
    if page.endswith(".html"):
        return Target(label or name, [CharacterRef(label or name, page)])
    pages = match_character(name, index)
    if not pages and label:
        pages = match_character(label, index)
    return Target(label or name, pages)


def match_character(name: str, index: list[CharacterRef]) -> list[CharacterRef]:
    """Las fichas a las que se puede referir `name`: ninguna, una (se enlaza) o varias (se deja elegir). Vale el nombre
    completo del índice y, si no, su parte de fuera o de dentro del paréntesis. Si el nombre del cómic trae su propio
    paréntesis («Hulk (Bruce Banner)»), tiene que cuadrar entero o con las dos partes."""
    full, outside, inside = _keys(_APPEARANCE.sub("", name))
    if not full:
        return []
    known = [(ref, _keys(ref.name)) for ref in index]
    hits = [ref for ref, keys in known if keys[0] == full]
    if not hits and inside:
        hits = [ref for ref, keys in known if {keys[1], keys[2]} == {outside, inside}]
    elif len({ref.page for ref in hits}) <= 1 and not inside:
        # «Aala» a secas también puede ser «Aala (Kyrie)»: se ofrecen todas
        hits += [ref for ref, keys in known if keys[2] and full in (keys[1], keys[2])]
    unique: dict[str, CharacterRef] = {}
    for ref in hits:
        unique.setdefault(ref.page, ref)   # de una misma ficha, el primer nombre: el que coincidía entero
    return list(unique.values())
