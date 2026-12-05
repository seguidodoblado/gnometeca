"""Lo que el taller de fichas hace sin interfaz: entender lo que se teclea, mover cosas entre personajes y decir en qué
estado está cada ficha."""
import copy
import re

from . import glossary, translate
from . import rpgrecord as r
from .i18n import _

# los datos personales que se ofrecen siempre; las otras formas de escribirlos solo si la ficha las trae
LABELS = ("Real Name", "Occupation", "Legal Status", "Identity", "Other Known Aliases", "Place of Birth",
          "Marital Status", "Known Relatives", "Base of Operations", "Past Group Affiliations",
          "Present Group Affiliations")
SECTIONS = r.TEXT_TITLES

_TYPED = re.compile(r"^(SHIFT\s*[XYZ]|SH\s*[XYZ]|CL(?:ASS)?\s*\d{4}|[A-Z]{2})?\s*[( ]?\s*(\d+)?\s*\)?$")


def parse_ability(text: str) -> r.Stat | None:
    """«rm», «RM 30», «ex(25)», «shift x», «cl1000»… Sin cifra, la corriente del rango. Vacío: sin dato. None si no se
    entiende."""
    plain = " ".join(text.upper().split())
    if not plain:
        return r.Stat()
    found = _TYPED.match(plain)
    if not found:
        return None
    rank = (found[1] or "").replace(" ", "").replace("SHIFT", "SH").replace("CLASS", "CL")
    number = int(found[2]) if found[2] else None
    if rank and rank not in r.RANKS:
        return None
    if not rank:   # solo la cifra: si es la corriente de un rango, es ese
        return r.Stat(next((code for code, value in r.RANKS.items() if value == number), ""), number)
    return r.Stat(rank, r.RANKS[rank] if number is None else number)


def ability_text(stat: r.Stat) -> str:
    return " ".join(part for part in (stat.rank, "" if stat.number is None else str(stat.number)) if part)


def points(text: str) -> tuple[int | None, bool]:
    """Salud o karma: (la cifra, si el libro no da una fija, como «Varies»)."""
    plain = text.strip().replace(",", "")
    if plain.isdigit():
        return int(plain), False
    return None, bool(plain)


def sum_report(statistics: r.Statistics) -> tuple[bool, str]:
    """(si cuadra, qué decir) con las dos sumas a la vista."""
    numbers = [stat.number for stat in statistics.abilities]
    parts, good = [], True
    for title, part, total in ((_("Salud"), numbers[:4], statistics.health), (_("Karma"), numbers[4:], statistics.karma)):
        if any(number is None for number in part):
            parts.append(_("{title}: faltan características").format(title=title))
            good = False
        elif total is None:
            parts.append(_("{title}: las características suman {total}").format(title=title, total=sum(part)))
            good = False
        else:
            right = sum(part) == total
            good = good and right
            parts.append(_("{title} {total} ✓").format(title=title, total=total) if right else
                         _("{title} {total} ✗ (suman {real})").format(title=title, total=total, real=sum(part)))
    return good, " · ".join(parts)


def category(record: r.Record) -> str:
    """A: no se muestra; B: nada; C: sin características; D: en «Revisar»; U: sin cifra fija; OK."""
    if not record.reliable:
        return "A"
    if not any(m.statistics or m.background or m.texts for m in record.members):
        return "B"
    statistics = record.statistics
    if not statistics:
        return "C"
    if any(not s.checks and not s.unsummable for s in statistics):
        return "D"
    return "U" if any(s.unsummable for s in statistics) else "OK"


# los pasos del deslizador: 0, sin dato; del 1 en adelante, los rangos en orden
STEPS = ("", *r.RANKS)


def slider_text(step: int, current: str) -> str:
    """Lo que queda escrito al llevar el deslizador a `step`: ese rango con su cifra corriente. Si ya estaba en él, se
    respeta la cifra que hubiera."""
    rank = STEPS[step]
    found = parse_ability(current)
    if found is not None and found.rank == rank and rank:
        return ability_text(found)
    return ability_text(r.Stat(rank, r.RANKS[rank])) if rank else ""


def slider_step(text: str) -> int:
    found = parse_ability(text)
    return STEPS.index(found.rank) if found is not None else 0


def aligned(member: r.Member, section: str) -> list[tuple[str, str]]:
    """El español de un apartado, a la par de sus bloques en inglés."""
    blocks, spanish = member.texts.get(section, []), member.es_texts.get(section, [])
    return [spanish[at] if at < len(spanish) else ("", "") for at in range(len(blocks))]


def set_spanish(member: r.Member, section: str, spanish: list[tuple[str, str]]) -> None:
    if any(title or text for title, text in spanish):
        member.es_texts[section] = spanish
    else:
        member.es_texts.pop(section, None)


def form_label(name: str, number: int) -> str:
    """Cómo se rotula la forma `number` (desde 0): su nombre y, si no tiene, «Base» la primera."""
    return name or (_("Base") if not number else _("Forma {number}").format(number=number + 1))


def prefill(member: r.Member, translated=None, edits: dict[str, str] | None = None,
            titles: dict[str, str] | None = None) -> None:
    """Rellena el español vacío con lo que ya se sabe: lo que tradujo tu asistente en Gnometeca (`translated`),
    tus correcciones de entonces (`edits`) y los valores que se repiten de una ficha a otra."""
    original = r.sections(member)
    names = iter(translate.fields(original))
    by_title = {title: name for name, title in r.TEXT_TITLES}
    for number, section in enumerate(original):
        shown = translated[number].fields if translated else None
        section_name = by_title.get(section.title)
        spanish = aligned(member, section_name) if section_name else []
        for at, (label, value) in enumerate(section.fields):
            ident = next(names)
            known = (edits or {}).get(ident) or (shown[at][1] if shown else "") or glossary.common(value)
            if not known or known == value and not (edits or {}).get(ident) and not glossary.common(value):
                continue
            if section.title == "Background":
                member.es_background.setdefault(label, known)
            elif not spanish[at][1]:
                spanish[at] = (spanish[at][0], known)
        if section_name:
            set_spanish(member, section_name, spanish)
    prefill_titles(member, titles or {})


def prefill_titles(member: r.Member, titles: dict[str, str]) -> None:
    """Rellena los subtítulos en español vacíos con los que ya se tradujeron en la ficha."""
    for name, blocks in member.texts.items():
        spanish = aligned(member, name)
        for at, (subtitle, _text) in enumerate(blocks):
            if not spanish[at][0] and subtitle in titles:
                spanish[at] = (titles[subtitle], spanish[at][1])
        set_spanish(member, name, spanish)


def stats_key(member: str, form: int) -> str:
    """Con qué se guardan las correcciones hechas en la ficha a las características de una forma."""
    return f"{member}:stats" + (f":{form}" if form else "")


def take_sheet_edits(record: r.Record, saved, ident: str) -> None:
    """Lo que corregiste en la ficha (va aparte, encima de lo leído o de tu copia del taller) pasa a estar en `record`,
    en los dos idiomas: así el taller parte de lo que ves. Un bloque que dejaste sin texto se quita. `ident`: «libro:
    página», con «:fixed» si `record` es tu copia."""
    by_title = {title: name for name, title in r.TEXT_TITLES}
    for number, member in enumerate(record.members):
        key = f"{ident}:{number}"
        for at, form in enumerate(member.forms):
            if changes := saved.edits(stats_key(key, at)):
                statistics = r.corrected(form.statistics, changes)
                if at:
                    member.others[at - 1].statistics = statistics
                else:
                    member.statistics = statistics
        read = r.sections(member)
        if not read:
            continue
        english = translate.with_edits(read, read, saved.original_edits(key))
        gone = saved.emptied(key, read)
        for section in english:
            if section.title == "Background":
                member.background = list(section.fields)
            else:
                name = by_title[section.title]
                member.texts[name] = [(subtitle, value) for (subtitle, _old), (_label, value) in zip(
                    member.texts[name], section.fields, strict=True)]
        original = r.sections(member)
        edits = saved.edits(key)
        if record.fixed:   # tu copia ya trae su español: encima, lo que cambiaste después en la ficha
            names = iter(translate.fields(original))
            for section in original:
                name = by_title.get(section.title)
                spanish = aligned(member, name) if name else []
                for at, (label, _value) in enumerate(section.fields):
                    if value := edits.get(next(names)):
                        if name:
                            spanish[at] = (spanish[at][0], value)
                        else:
                            member.es_background[label] = value
                if name:
                    set_spanish(member, name, spanish)
            prefill_titles(member, saved.titles(original))
        else:
            prefill(member, saved.get(original), edits, saved.titles(original))
        names = translate.fields(original)
        places = [(by_title.get(section.title), at) for section in original for at in range(len(section.fields))]
        for ident_, (name, at) in reversed(list(zip(names, places, strict=True))):
            if name and ident_ in gone:
                drop_block(record, number, name, at)


def forget_sheet_edits(record: r.Record, saved, ident: str) -> None:
    """Ya están en tu copia del taller: la capa de la ficha se vacía para que no tape lo que cambies después. `record`:
    la copia, con sus personajes todavía marcados con el puesto que tenían (`origin`)."""
    head = ident.removesuffix(":fixed")
    places = {at for at in range(len(record.members))}
    places |= {origin for member in record.members if (origin := getattr(member, "origin", None)) is not None}
    forms = max((len(member.forms) for member in record.members), default=0)
    for key in (f"{base}:{at}" for base in {ident, f"{head}:fixed"} for at in places):
        if saved.original_edits(key):
            saved.forget_original_edits(key)
        if saved.edits(key):
            saved.forget_edits(key)
        for form in range(max(1, forms)):
            if saved.edits(stats_key(key, form)):
                saved.forget_edits(stats_key(key, form))


def pending(record: r.Record) -> list[tuple[tuple, str, str]]:
    """Lo que falta por traducir: (dónde va, etiqueta de contexto, texto en inglés)."""
    found = []
    for number, member in enumerate(record.members):
        found += [((number, "form", at), "Nombre de una forma o transformación del personaje", form.name)
                  for at, form in enumerate(member.forms) if form.name and not form.es_name]
        found += [((number, "background", label), label, value) for label, value in member.background
                  if value and not member.es_background.get(label)]
        for section, _title in r.TEXT_TITLES:
            for at, ((subtitle, text), (title, translated)) in enumerate(zip(
                    member.texts.get(section, []), aligned(member, section), strict=True)):
                if subtitle and not title:
                    found.append(((number, section, at, 0), "Nombre de un poder o subtítulo", subtitle))
                if text and not translated:
                    found.append(((number, section, at, 1), subtitle or section, text))
    return found


def everything(record: r.Record) -> list[tuple[tuple, str, str]]:
    """Todo lo que tiene inglés, esté traducido o no: para volver a traducirlo."""
    blank = copy.deepcopy(record)
    for member in blank.members:
        member.es_background, member.es_texts, member.es_form = {}, {}, ""
        for form in member.others:
            form.es_name = ""
    return pending(blank)


def of_block(record: r.Record, number: int, section: str, index: int) -> list[tuple[tuple, str, str]]:
    """El subtítulo y el texto de un bloque, para volver a traducirlo."""
    return [item for item in everything(record) if item[0][:3] == (number, section, index)]


def chunks(wanted: list, size: int = 5000) -> list[list]:
    """En tandas que se pueden pedir de una vez, sin partir ningún texto."""
    found: list[list] = []
    length = 0
    for item in wanted:
        if not found or length + len(item[2]) > size:
            found.append([])
            length = 0
        found[-1].append(item)
        length += len(item[2])
    return found


def apply_translation(record: r.Record, wanted: list, values: list[str], again: bool = False) -> int:
    """Pone cada traducción en su sitio, solo si ahí sigue el mismo inglés y no hay ya nada escrito. Cuántas puso."""
    done = 0
    # `again`: sustituye lo que haya, siempre que el inglés siga siendo el mismo
    available = {(where, english) for where, _label, english in (everything(record) if again else pending(record))}
    for (where, _label, english), value in zip(wanted, values, strict=True):
        if (where, english) not in available:
            continue
        member = record.members[where[0]]
        if where[1] == "form":
            if where[2]:
                member.others[where[2] - 1].es_name = value
            else:
                member.es_form = value
        elif where[1] == "background":
            member.es_background[where[2]] = value
        else:
            _number, section, at, part = where
            spanish = aligned(member, section)
            pair = list(spanish[at])
            pair[part] = value
            spanish[at] = (pair[0], pair[1])
            set_spanish(member, section, spanish)
        done += 1
    return done


def categories(store, books) -> dict[str, str]:
    """clave de la ficha -> cómo se leyó (ver `category`), de lo que ya está en la caché de lecturas."""
    from . import readcache, rpgfixes
    wanted = {rpgfixes.key(volume.path, volume.size, entry.pages) for volume, entry in books}
    found = {}
    for path, size, pages, data in readcache.read_all(store, "rpg", r.READER):
        where = rpgfixes.key(path, size, [int(page) for page in pages.split(",") if page])
        if where in wanted:
            try:
                found[where] = category(r._decode(data))
            except (KeyError, TypeError, ValueError):
                continue
    return found


def move_block(record: r.Record, source: int, section: str, index: int, target: int) -> None:
    """Pasa un bloque de texto de un personaje a otro, al final del mismo apartado."""
    origin, destination = record.members[source], record.members[target]
    spanish, theirs = aligned(origin, section), aligned(destination, section)
    blocks = origin.texts[section]
    block = blocks.pop(index)
    if not blocks:
        del origin.texts[section]
    destination.texts.setdefault(section, []).append(block)
    set_spanish(destination, section, [*theirs, spanish.pop(index)])   # el español va con su texto
    set_spanish(origin, section, spanish)


def shift_block(record: r.Record, number: int, section: str, index: int, step: int) -> None:
    """Sube (-1) o baja (1) un bloque de texto dentro de su apartado."""
    member = record.members[number]
    spanish = aligned(member, section)
    blocks, target = member.texts[section], index + step
    if not 0 <= target < len(blocks):
        return
    for pairs in (blocks, spanish):   # el español va con su texto
        pairs[index], pairs[target] = pairs[target], pairs[index]
    set_spanish(member, section, spanish)


def drop_block(record: r.Record, number: int, section: str, index: int) -> None:
    member = record.members[number]
    spanish = aligned(member, section)
    member.texts[section].pop(index)
    spanish.pop(index)
    if not member.texts[section]:
        del member.texts[section]
    set_spanish(member, section, spanish)


def name_slots(record: r.Record, ident: str) -> list[tuple[r.Member, str]]:
    """Cada personaje con algo que enseñar y la clave de su nombre en español: se cuentan como en la ficha del panel."""
    shown = [member for member in record.members if member.statistics or member.background or member.texts]
    return [(member, f"{ident}:{at}") for at, member in enumerate(shown)]


def read_names(record: r.Record, saved, ident: str) -> None:
    for member, key in name_slots(record, ident):
        member.es_name = saved.member_name(key)
        member.es_form = saved.member_name(saved.form_key(key, 0))
        for at, form in enumerate(member.others, 1):
            form.es_name = saved.member_name(saved.form_key(key, at))


def write_names(record: r.Record, before: r.Record, saved, ident: str) -> None:
    """Guarda los que hayan cambiado y olvida los de los puestos que ya no existen."""
    def names(of: r.Record) -> dict[str, str]:
        found = {}
        for member, key in name_slots(of, ident):
            found[key] = member.es_name.strip()
            for at, form in enumerate(member.forms):
                found[saved.form_key(key, at)] = form.es_name.strip()
        return found

    now = names(record)
    for key in {*now, *names(before)}:   # las de puestos que ya no existen quedan vacías: se olvidan
        if now.get(key, "") != saved.member_name(key):
            saved.set_member_name(key, now.get(key, ""))
