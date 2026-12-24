"""Lógica (sin interfaz) del formulario de metadatos: qué se propone y qué se escribe en cada archivo.

Cada campo de serie se rellena, por orden, con: lo que ya tienen todos los archivos → la serie de GCD elegida →
el nombre de la carpeta o del archivo → lo tecleado en la pantalla principal. Un campo que los archivos ya tienen
con el mismo valor en todos se muestra tal cual; si difieren, queda vacío y no se toca salvo que se escriba algo.
"""
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from .comicinfo import CATEGORY_PREFIX as CATEGORY_LABEL
from .comicinfo import (
    COUNTRY_PREFIX,
    FIELD_ORDER,
    FRANCHISE_PREFIX,
    TYPE_PREFIX,
    category_of,
    country_of,
    franchise_of,
    type_of,
    with_category,
    with_country,
    with_franchise,
    with_type,
)
from .gcd import IssueDetails
from .i18n import _
from .identify import (
    CATALOG_SOURCES,
    COMICVINE_METADATA,
    MARVEL_METADATA,
    MARVEL_PER_ISSUE,
    Candidate,
)
from .naming import Values, looks_normalized
from .umficha import GCD_CREDITS_HEADING, NOTE_HEADINGS, compose_notes

SERIES_FIELDS = ("Series", "Volume", "Month", "Day", "Count", "Publisher", "Imprint", "LanguageISO", "Web",
                 "Notes", "Writer", "Penciller", "Inker", "Colorist", "Letterer", "CoverArtist", "Translator", "Editor",
                 "Genre", "Characters")   # créditos: por lote, no por número; Year es por archivo, como Number
LANGUAGES = {"🇪🇸": "es", "🇺🇸": "en"}
GCD_SERIES_URL = "https://www.comics.org/series/{}/"
NO_CATEGORY = ""        # «no cambiar»
NO_TYPE = ""            # ídem, para Tipo/Franquicia/País


def merge_values(parsed: Values, gcd: Values | None = None, title: str = "") -> Values:
    """Valores de partida: el nombre normalizado de la carpeta o archivo manda y GCD rellena lo que falta; si el nombre
    no está normalizado (sin bandera, años ni sello), manda GCD y, sin GCD, lo tecleado como título."""
    normalized = looks_normalized(parsed)
    if gcd is None:
        return parsed if normalized or not title.strip() else replace(parsed, nombre=title.strip())
    if not normalized:
        return gcd
    filled = {field: getattr(gcd, field) for field in ("nombre", "bandera", "edicion", "sello")
              if not getattr(parsed, field)}
    return replace(parsed, **filled)


def suggest_fields(values: Values, publisher: str = "", info=None) -> dict[str, str]:
    """Campos de ComicInfo a partir de los valores del nombre (y de la serie de GCD, si se eligió una)."""
    volume = values.volumen.strip()
    series = values.nombre.strip() if volume.isdigit() or not volume else f"{values.nombre.strip()} {volume}"
    years = values.edicion.strip()
    year = re.match(r"\d{4}", years.replace(" ", ""))
    fields = {"Series": series, "Volume": volume if volume.isdigit() else "", "Year": year.group() if year else "",
              "Publisher": publisher.strip(), "Imprint": values.sello.strip(),
              "LanguageISO": LANGUAGES.get(values.bandera, "")}
    if info is not None:
        fields["Web"] = GCD_SERIES_URL.format(info.id)
        fields["Publisher"] = fields["Publisher"] or info.publisher
        if info.issue_count:
            fields["Count"] = str(info.issue_count)
    return {key: value for key, value in fields.items() if value}


def candidate_gcd_details(candidate: Candidate | None, gcd) -> IssueDetails | None:
    """Los datos que GCD tiene del número elegido (no de la serie): del índice local si los trae, o los ya
    consultados a su API pública al usar la ficha de un número que no estaba en el índice."""
    if candidate is None or candidate.source != "GCD" or not candidate.extra.get("issue_id"):
        return None
    if api_details := candidate.extra.get("ApiIssueDetails"):
        return IssueDetails(**json.loads(api_details))
    if gcd is None:
        return None
    return gcd.issue_details(int(candidate.extra["issue_id"]))


def candidate_fields(candidate: Candidate | None, single: bool, gcd=None, usa=None,
                     usa_error: str = "") -> tuple[dict[str, str], dict[str, str], str, str, bool]:
    """Lo que aporta una ficha ya elegida (`candidate`) a los metadatos de un archivo: (extra, per_issue, el
    sobrescrito de editorial si lo trae, el aviso de dónde sale todo y si se pinta como advertencia).

    `single` indica si es de un único archivo: créditos, mes, rotulación… solo tienen sentido ahí, nunca repartidos
    igual entre todo un lote. El llamador decide el valor final de la editorial (`publisher or` lo que devuelva
    esto), igual que hace con el resto de campos tecleados a mano."""
    extra, per_issue, publisher, notice, notice_warning = {}, {}, "", "", False
    if candidate is not None and candidate.source in CATALOG_SOURCES:
        publisher = candidate.publisher
        extra = {key: candidate.extra[key] for key in MARVEL_METADATA if single and candidate.extra.get(key)}
        per_issue = {key: candidate.extra[key] for key in MARVEL_PER_ISSUE if single and candidate.extra.get(key)}
        if candidate.brand:
            extra["Imprint"] = candidate.brand
    details = candidate_gcd_details(candidate, gcd) if single else None
    if details is not None:   # créditos, género y personajes del número de GCD elegido
        extra.update({key: value for key, value in details.credits.items() if value})
        extra.update({"Genre": details.genre, "Characters": details.characters, "Year": details.date[0],
                      "Month": details.date[1], "Day": details.date[2], "Web": candidate.url})
        per_issue.update({"GTIN": details.barcode or details.isbn, "Summary": details.summary})
        if details.story_lines:   # varias historias: quién hizo qué en cada una, en las Notas
            per_issue["NotesBlock"] = "\n".join([GCD_CREDITS_HEADING, *details.story_lines])
        notice = (_("Créditos, género y personajes: de la ficha del número en GCD (los de alguna historia, de la "
                    "original reimpresa).") if details.inherited else
                  _("Créditos, género y personajes: de la ficha del número en GCD."))
    elif candidate is not None and candidate.source == "ComicVine" and single:
        cv_extra = {key: candidate.extra[key] for key in COMICVINE_METADATA if candidate.extra.get(key)}
        if cv_extra:
            extra.update(cv_extra)
            notice = _("Créditos, personajes, equipos y lugares: de la ficha del número en ComicVine.")
        if candidate.extra.get("Summary"):
            per_issue["Summary"] = candidate.extra["Summary"]
        if candidate.extra.get("Title"):
            per_issue["Title"] = candidate.extra["Title"]
        extra["Web"] = candidate.url
        publisher = candidate.publisher
    if usa is not None:
        extra.update({key: value for key, value in usa.credits.items() if value})
        if usa.summary:   # la sinopsis de las historias, para el Resumen (solo si el archivo no lo tiene ya)
            per_issue["Summary"] = usa.summary
        if usa.story_lines:   # además de los campos (unión), el desglose de quién hizo qué en cada historia
            per_issue["NotesBlock"] = compose_notes(candidate.extra.get("NotesUsa", ""), usa.story_lines,
                                                    candidate.extra.get("NotesComments", ""))
        if any(usa.credits.values()):
            years = f" ({', '.join(str(year) for year in usa.years)})" if usa.years else ""
            notice = _("Guion, lápiz, tinta y color: de las fichas USA de los originales que recoge este "
                       "ejemplar{years}.").format(years=years)
            if usa.approximate:
                notice += " " + _("Revisa: de {titles} no se pudo saber qué historias son las de este ejemplar, "
                                  "y se han incluido todas.").format(titles=", ".join(usa.approximate))
                notice_warning = True
        if usa.missing:
            unread = _("No se pudo leer la ficha USA de: {titles}.").format(titles=", ".join(usa.missing))
            notice = f"{notice} {unread}" if notice else unread
            notice_warning = True
    elif usa_error:
        notice = _("No se pudieron consultar las fichas USA (guion, lápiz, tinta y color): {usa_error}").format(usa_error=usa_error)
        notice_warning = True
    return extra, per_issue, publisher, notice, notice_warning


def append_block(existing: str, block: str) -> str:
    """`block` debajo de lo que ya haya en las notas. Si las notas ya llevan un bloque de este tipo (empieza por
    «Contenido USA:», «Créditos por historia (USA):» o «Comentarios de la edición:» y llega hasta el final), se
    refresca en vez de repetirlo; si detrás hay algo escrito a mano, no se toca nada."""
    block, existing = block.strip(), existing.strip()
    if not block:
        return existing
    lines = existing.splitlines()
    first = next((n for n, line in enumerate(lines) if line.strip() in NOTE_HEADINGS), None)
    if first is None:
        return f"{existing}\n{block}" if existing else block
    if all(line.strip() in NOTE_HEADINGS or line.startswith("- ") for line in lines[first:]):
        return "\n".join([*lines[:first], block]).strip()
    return existing


def common_value(infos: Sequence[Mapping[str, str]], key: str) -> tuple[str, bool]:
    """(valor común, ninguno lo tiene): «» y False si difieren o solo algunos lo tienen."""
    values = {info.get(key, "") for info in infos}
    if values == {""}:
        return "", True
    return (values.pop(), False) if len(values) == 1 else ("", False)


def initial_form(infos: Sequence[Mapping[str, str]], suggested: Mapping[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """(textos iniciales, valor uniforme que ya tienen los archivos). Sirve para saber si el usuario vació un campo."""
    texts, baseline = {}, {}
    for key in SERIES_FIELDS:
        value, absent = common_value(infos, key)
        texts[key] = suggested.get(key, "") if absent else value
        baseline[key] = value
    return texts, baseline


def series_changes(texts: Mapping[str, str], baseline: Mapping[str, str]) -> dict[str, str]:
    """Campos de serie a escribir: lo tecleado, y «» (borrar) si el usuario vació un valor que todos tenían."""
    changes = {}
    for key in SERIES_FIELDS:
        text = texts.get(key, "").strip()
        if text:
            changes[key] = text
        elif baseline.get(key):
            changes[key] = ""
    return changes


def initial_category(infos: Sequence[Mapping[str, str]]) -> str:
    """La categoría que ya tienen todos los archivos (si coinciden); si no, «no cambiar»."""
    found = {category_of(info.get("Tags", "")) for info in infos}
    return found.pop() if len(found) == 1 else NO_CATEGORY


def initial_manga(infos: Sequence[Mapping[str, str]]) -> str:
    """El valor de «Manga» que ya tienen todos los archivos (si coinciden); si no, «no cambiar»."""
    return common_value(infos, "Manga")[0]


def _initial_tag(infos: Sequence[Mapping[str, str]], get) -> str:
    """Igual que `initial_category`, para cualquiera de los otros campos guardados en `Tags`."""
    found = {get(info.get("Tags", "")) for info in infos}
    return found.pop() if len(found) == 1 else NO_TYPE


def initial_type(infos: Sequence[Mapping[str, str]]) -> str:
    return _initial_tag(infos, type_of)


def initial_franchise(infos: Sequence[Mapping[str, str]]) -> str:
    return _initial_tag(infos, franchise_of)


def initial_country(infos: Sequence[Mapping[str, str]]) -> str:
    return _initial_tag(infos, country_of)


@dataclass
class FieldChange:
    """Qué le pasaría a un campo en los archivos que se van a escribir."""
    new: int = 0                    # archivos que no lo tenían y lo van a tener
    modified: int = 0               # archivos en los que cambia (o se borra) lo que había
    previous: tuple[str, ...] = ()  # los valores que se sustituyen, sin repetir


def field_change(key: str, files: Sequence[tuple[Mapping[str, str], Mapping[str, str]]]) -> FieldChange:
    """El efecto sobre `key` de escribir, en cada archivo, (lo que tiene, lo que se le va a poner). Solo informa: usa
    el mismo criterio que decide si un archivo cambia (`metadata.differs`)."""
    new = modified = 0
    previous: dict[str, None] = {}
    for current, changes in files:
        if key not in changes:
            continue
        old, wanted = current.get(key, ""), (changes[key] or "").strip()
        if old == wanted:
            continue
        if old:
            modified += 1
            previous[old] = None
        else:
            new += 1
    return FieldChange(new, modified, tuple(previous))


def file_changes(series: Mapping[str, str], category: str, number: str, title: str, summary: str,
                 current: Mapping[str, str], pages: int = 0, extra: Mapping[str, str] | None = None,
                 kind: str = NO_TYPE, franchise: str = NO_TYPE, country: str = NO_TYPE,
                 role: str = "", year: str = "") -> dict[str, str]:
    """Todo lo que hay que dejar en un archivo: campos de serie + Nº + año + título + resumen + (si se eligieron)
    categoría, Tipo, Franquicia y País, todos en `Tags` + `PageCount` (las páginas contadas en el propio archivo, que
    es la fuente fiable) + `extra` (datos de un solo ejemplar, como el código de barras, que no pisan lo demás).

    Franquicia solo se escribe si Tipo es «Americano», y País solo si es «Europeo» (Japonés no lleva nivel propio);
    si Tipo cambia a otra cosa, la que ya no aplica se borra para no dejar un dato huérfano. `role` (Annual, Extra…
    de este archivo en concreto, no del lote) va en `Format`: la colección es digital y ese campo ya no hace falta
    para el formato físico. Si se vacía un rol que el archivo ya tenía, se borra, igual que con el Nº.

    `year` es, como el Nº, un dato de este archivo en concreto (cada ejemplar tiene el suyo), no del lote entero."""
    changes = dict(series)
    number = number.strip()
    if number:
        changes["Number"] = str(int(number)) if number.isdigit() else number
    elif current.get("Number"):   # el usuario ha vaciado un Nº que el archivo ya tenía: se borra
        changes["Number"] = ""
    year = year.strip()
    if year:
        changes["Year"] = year
    elif current.get("Year"):   # el usuario ha vaciado un año que el archivo ya tenía: se borra
        changes["Year"] = ""
    changes["Title"] = title.strip()
    changes["Summary"] = summary.strip()
    tags = current.get("Tags", "")
    if category != NO_CATEGORY:
        tags = with_category(tags, category)
    if kind != NO_TYPE:
        tags = with_type(tags, kind)
        tags = with_franchise(tags, franchise if kind == "Americano" else "")
        tags = with_country(tags, country if kind == "Europeo" else "")
    if tags != current.get("Tags", ""):
        changes["Tags"] = tags
    role = role.strip()
    if role:
        changes["Format"] = role
    elif current.get("Format"):   # el usuario ha vaciado un rol que el archivo ya tenía: se borra
        changes["Format"] = ""
    if pages > 0:
        changes["PageCount"] = str(pages)
    for key, value in (extra or {}).items():
        if value.strip() and key not in changes:
            changes[key] = value.strip()
    return changes


LABELS = {"Title": _("Título"), "Series": _("Serie"), "Volume": _("Volumen"), "Number": _("Nº"), "Count": _("Total"),
          "AlternateSeries": _("Serie alternativa"), "AlternateNumber": _("Nº alternativo"), "AlternateCount": _("Total alternativo"),
          "Summary": _("Resumen"), "Notes": _("Notas"), "Writer": _("Guion"), "Penciller": _("Lápiz"), "Inker": _("Tinta"),
          "Colorist": _("Color"), "Letterer": _("Rotulación"), "CoverArtist": _("Portada"), "Editor": _("Edición"),
          "Translator": _("Traducción"), "Publisher": _("Editorial"), "Imprint": _("Sello"), "Genre": _("Género"), "Web": _("Web"),
          "PageCount": _("Páginas"), "LanguageISO": _("Idioma"), "Format": _("Formato"), "BlackAndWhite": _("Blanco y negro"),
          "Manga": _("Manga"), "Characters": _("Personajes"), "Teams": _("Equipos"), "Locations": _("Lugares"),
          "ScanInformation": _("Escaneo"), "StoryArc": _("Arco"), "StoryArcNumber": _("Nº del arco"), "SeriesGroup": _("Grupo"),
          "AgeRating": _("Edad"), "CommunityRating": _("Valoración"), "MainCharacterOrTeam": _("Protagonista"),
          "Review": _("Reseña"), "GTIN": _("Código de barras")}


_URL = re.compile(r"https?://[^\s<>\"]+")
_TITLED_URL = re.compile(r"^(?P<bullet>\s*(?:- )?)(?P<text>\S.*?):\s+(?P<url>https?://[^\s<>\"]+?)(?P<end>[.,;)]*)\s*$")
LONG_VALUE = 40   # a partir de aquí, o con varias líneas, el valor va debajo de su etiqueta y a todo el ancho


def link_segments(line: str) -> list[tuple[str, str]]:
    """Una línea partida en trozos (texto, enlace; «» si es texto normal) para enseñarla sin direcciones largas:
    en «Título: URL» el enlace es el título; una URL suelta se queda en su dominio."""
    titled = _TITLED_URL.match(line)
    if titled and not _URL.search(titled["text"]):
        parts = [(titled["bullet"], ""), (titled["text"], titled["url"]), (titled["end"], "")]
    else:
        parts, last = [], 0
        for found in _URL.finditer(line):
            url = found.group().rstrip(".,;)")
            domain = url.split("/")[2].removeprefix("www.")
            parts += [(line[last:found.start()], ""), (domain, url)]
            last = found.start() + len(url)
        parts.append((line[last:], ""))
    return [part for part in parts if part[0]]


def is_long_value(value: str) -> bool:
    """Si el valor, tal como se enseña (con los enlaces acortados), pide todo el ancho del panel."""
    shown = ["".join(text for text, _url in link_segments(line)) for line in value.splitlines()]
    return len(shown) > 1 or any(len(line) > LONG_VALUE for line in shown)


HEADER_KEYS = ("Series", "Number", "Count", "Volume", "Publisher", "Imprint", "Year", "Month", "Day")


def split_header(info: Mapping[str, str]) -> tuple[str, str, str, dict[str, str]]:
    """(serie, «#1 de 11 · Vol. 1», «sello (editorial) · fecha», resto de campos): la cabecera compacta del panel. Sin serie
    no hay cabecera y todos los campos quedan en el resto; el total sin número también se queda en él."""
    values = {key: info.get(key, "").strip() for key in HEADER_KEYS}
    if not values["Series"]:
        return "", "", "", dict(info)
    used = set(HEADER_KEYS)
    issue = []
    if values["Number"]:
        issue.append(_("#{number} de {count}").format(number=values["Number"], count=values["Count"])
                     if values["Count"] else f"#{values['Number']}")
    else:
        used.discard("Count")
    if values["Volume"]:
        issue.append(_("Vol. {volume}").format(volume=values["Volume"]))
    dated = describe_info({key: values[key] for key in ("Year", "Month", "Day")})
    imprint, publisher = values["Imprint"], values["Publisher"]   # en una edición española, el sello es lo que la distingue
    if imprint and publisher and imprint.casefold() != publisher.casefold():
        brand = f"{imprint} ({publisher})"
    else:
        brand = imprint or publisher
    published = [part for part in (brand, dated[0][1] if dated else "") if part]
    rest = {key: value for key, value in info.items() if key not in used}
    return values["Series"], " · ".join(issue), " · ".join(published), rest


def describe_info(info: Mapping[str, str]) -> list[tuple[str, str]]:
    """Filas (etiqueta, valor) para mostrar un ComicInfo.xml: en el orden del esquema, con la fecha en una sola fila y
    la categoría aparte del resto de etiquetas. Los campos vacíos no salen."""
    rows: list[tuple[str, str]] = []
    year, month, day = (info.get(key, "").strip() for key in ("Year", "Month", "Day"))
    date = "-".join([year.zfill(4), *([month.zfill(2)] + ([day.zfill(2)] if day else []) if month else [])]) if year else ""
    for key in FIELD_ORDER:
        value = info.get(key, "").strip()
        if key in ("Year", "Month", "Day"):
            if key == "Year" and date:
                rows.append((_("Fecha"), date))
        elif key == "Tags":
            category, kind, franchise, country = category_of(value), type_of(value), franchise_of(value), country_of(value)
            shelf_prefixes = (CATEGORY_LABEL, TYPE_PREFIX, FRANCHISE_PREFIX, COUNTRY_PREFIX)
            rest = ", ".join(t for t in (t.strip() for t in value.split(","))
                             if t and not t.startswith(shelf_prefixes))
            if category:
                rows.append((_("Categoría"), category))
            if kind:
                rows.append((_("Tipo"), kind))
            if franchise:
                rows.append((_("Franquicia"), franchise))
            if country:
                rows.append((_("País"), country))
            if rest:
                rows.append((_("Etiquetas"), rest))
        elif value:
            rows.append((LABELS.get(key, key), value))
    rows.extend((key, value.strip()) for key, value in info.items() if key not in FIELD_ORDER and value.strip())
    return rows
