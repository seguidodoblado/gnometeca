"""Las fichas del juego de rol corregidas a mano (sin interfaz). Van dentro de `rpg.json`, el índice de tus libros, cada
una en su ficha, y mandan sobre lo leído.

El índice también lo reescribe la aplicación (al añadir o quitar un libro, o al elegir una ficha), así que aquí cada
cambio se hace sobre lo que hay en el disco en ese momento, y al guardar el índice se conservan las correcciones que
tenga el archivo (ver `keep`). Las de un libro que quitas se apartan en «kept» y vuelven con él.

Cada una se reconoce por el nombre del archivo del libro, su tamaño y las páginas, no por su ruta."""
import copy
import json
import shutil
import tempfile
import zipfile
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from . import boosts, rpgforms, rpgimages, rpgrecord
from .i18n import _

MAX_INDEX = 100_000_000


MARKS = ("belongs", "gear", "form_data")   # lo que se guarda por personaje además de los elementos


class FixesError(Exception):
    """El índice o el archivo de correcciones no se puede usar."""


def key(book: str, size: int, pages: Sequence[int]) -> str:
    return f"{Path(book).name}|{size}|{','.join(map(str, pages))}"


def _read(path: Path) -> dict:
    """El archivo entero. Error si existe pero no se entiende: nunca se da por vacío lo que luego se reescribiría."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for found in fixes_in(data).values():
            if "record" in found:
                rpgrecord._decode(found["record"])
            if not isinstance(found.get("images", {}), dict):
                raise TypeError("images")
        return data
    except FileNotFoundError:
        return {"volumes": [], "chosen": {}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise FixesError(_("No se puede leer «{name}»: no es un índice válido de tus libros.").format(
            name=path.name)) from error


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    draft.replace(path)


def _slots(data: dict):
    """(clave, ficha del índice) de cada ficha de cada libro."""
    for volume in data["volumes"]:
        for entry in volume["entries"]:
            yield key(volume["path"], volume["size"], entry["pages"]), entry


def fixes_in(data: dict) -> dict[str, dict]:
    """clave -> lo tuyo de esa ficha ({"name", y "record" con "reviewed", o "images"}): en las fichas y en lo apartado."""
    found = dict(data.get("kept", {}))
    for where, entry in _slots(data):
        mine = {}
        if entry.get("record") is not None:
            mine = {"record": entry["record"], "reviewed": bool(entry.get("reviewed"))}
        if entry.get("images"):
            mine["images"] = entry["images"]
        if entry.get("elements"):
            mine["elements"] = entry["elements"]
        for field in MARKS:
            if entry.get(field):
                mine[field] = entry[field]
        if entry.get("book_name"):
            mine["renamed"] = entry["name"]
        if mine:
            found[where] = {"name": entry["name"], **mine}
    return found


def place(data: dict, fixes: dict[str, dict]) -> dict:
    """Deja en `data` exactamente eso: cada cosa en su ficha y, las de libros que no están, en «kept»."""
    rest = dict(fixes)
    for where, entry in _slots(data):
        for field in ("record", "reviewed", "images", "elements", *MARKS):
            entry.pop(field, None)
        if original := entry.pop("book_name", ""):
            entry["name"] = original
        if (found := fixes.get(where)) is not None:
            entry.update({field: found[field] for field in ("record", "reviewed", "images", "elements", *MARKS)
                          if field in found})
            if found.get("renamed") not in (None, "", entry["name"]):   # el libro ya puede decirlo así
                entry["book_name"], entry["name"] = entry["name"], found["renamed"]
            rest.pop(where, None)
    data.pop("kept", None)
    if rest:
        data["kept"] = rest
    return data


def with_images(record: rpgrecord.Record, images: dict[str, str]) -> rpgrecord.Record:
    """Cada imagen en su personaje y forma, para que viaje con ellos mientras se editan."""
    for number, member in enumerate(record.members):
        member.image = images.get(rpgimages.slot(number, 0), "")
        for at, form in enumerate(member.others, 1):
            form.image = images.get(rpgimages.slot(number, at), "")
    return record


def images_of(record: rpgrecord.Record) -> dict[str, str]:
    found = {}
    for number, member in enumerate(record.members):
        for at, name in enumerate([member.image, *(form.image for form in member.others)]):
            if name:
                found[rpgimages.slot(number, at)] = name
    return found


def _bare(data: dict) -> dict:
    """La ficha sin las imágenes, que van aparte."""
    for member in data["members"]:
        member.pop("image", None)
        member.pop("es_name", None)   # va con las traducciones
        member.pop("es_form", None)
        for form in member.get("others", []):
            form.pop("image", None)
            form.pop("es_name", None)
    return data


def keep(path: Path, data: dict) -> dict:
    """`data` (un índice que se va a guardar en `path`) con las correcciones que ya tenga el archivo: quien guarda el
    índice no las cambia. Un archivo que no se entiende se aparta con otro nombre antes de escribir encima."""
    try:
        fixes = fixes_in(_read(path))
    except FixesError:
        shutil.copy2(path, path.with_name(path.name + ".ilegible"))
        return data
    return place(data, fixes)


class Fixes:
    """Las correcciones que hay en el índice `path`."""

    def __init__(self, path: Path):
        self.path = path
        self._stamp: tuple[int, int] | None = None
        self._entries: dict[str, dict] = {}
        self.entries   # noqa: B018 - un archivo estropeado se dice al abrir

    @property
    def entries(self) -> dict[str, dict]:
        """Al día con el disco: solo se vuelve a leer si ha cambiado."""
        try:
            status = self.path.stat()
            stamp = status.st_mtime_ns, status.st_size
        except FileNotFoundError:
            stamp = None
        if stamp is None or stamp != self._stamp:
            self._entries = fixes_in(_read(self.path))
            self._stamp = stamp
        return self._entries

    @staticmethod
    def _key(book: str, pages: Sequence[int]) -> str | None:
        try:
            return key(book, Path(book).stat().st_size, pages)
        except OSError:
            return None

    def get(self, book: str, pages: Sequence[int]) -> dict | None:
        """La corrección de esa ficha (con su ficha entera), o None."""
        where = self._key(book, pages)
        found = None if where is None else self.entries.get(where)
        return found if found is not None and "record" in found else None

    def images(self, book: str, pages: Sequence[int]) -> dict[str, str]:
        where = self._key(book, pages)
        found = None if where is None else self.entries.get(where)
        return dict(found.get("images", {})) if found else {}

    def record(self, book: str, pages: Sequence[int]) -> rpgrecord.Record | None:
        if (found := self.get(book, pages)) is None:
            return None
        record = with_images(rpgrecord._decode(found["record"]), self.images(book, pages))
        record.fixed = True
        return record

    def _change(self, action) -> None:
        data = _read(self.path)
        fixes = fixes_in(data)
        action(data, fixes)
        _write(self.path, place(data, fixes))
        self._stamp = None

    def put(self, book: str, pages: Sequence[int], name: str, record: rpgrecord.Record, reviewed: bool) -> None:
        """Guarda la ficha y, con ella, las imágenes que lleven sus personajes y formas."""
        made = asdict(record)
        made.pop("fixed", None)
        self._update(book, pages, name, record=_bare(made), reviewed=reviewed, images=images_of(record))

    def set_image(self, book: str, pages: Sequence[int], name: str, member: int, form: int, image: str) -> None:
        """Pone (o, con `image` vacío, quita) la imagen de un personaje y forma, sin tocar la ficha."""
        images = self.images(book, pages)
        if image:
            images[rpgimages.slot(member, form)] = image
        else:
            images.pop(rpgimages.slot(member, form), None)
        self._update(book, pages, name, images=images)

    def elements(self, book: str, pages: Sequence[int], member: int) -> list[boosts.Element]:
        """Lo que has añadido a ese personaje de la ficha."""
        where = self._key(book, pages)
        found = None if where is None else self.entries.get(where)
        rows = (found or {}).get("elements", {})
        rows = rows.get(str(member), []) if isinstance(rows, dict) else []
        return [element for row in rows if (element := boosts.decode(row)) is not None]

    def set_elements(self, book: str, pages: Sequence[int], name: str, member: int,
                     elements: Sequence[boosts.Element]) -> None:
        where = self._key(book, pages)
        every = dict((self.entries.get(where) or {}).get("elements", {}))
        if elements:
            every[str(member)] = [boosts.encode(element) for element in elements]
        else:
            every.pop(str(member), None)
        self._update(book, pages, name, elements=every)

    def _mine(self, book: str, pages: Sequence[int], field: str) -> dict:
        """Lo guardado en `field` por personaje (su puesto en texto)."""
        where = self._key(book, pages)
        found = (self.entries.get(where) or {}).get(field, {}) if where is not None else {}
        return found if isinstance(found, dict) else {}

    def belongs(self, book: str, pages: Sequence[int], member: int) -> dict[str, list[int]]:
        """De qué formas es cada bloque marcado de ese personaje: clave -> puestos."""
        rows = self._mine(book, pages, "belongs").get(str(member), {})
        if not isinstance(rows, dict):
            return {}
        return {key: [at for at in forms if isinstance(at, int)] for key, forms in rows.items()
                if isinstance(forms, list)}

    def set_belongs(self, book: str, pages: Sequence[int], name: str, member: int, block: str,
                    forms: Sequence[int]) -> None:
        every = dict(self._mine(book, pages, "belongs"))
        rows = {**every.get(str(member), {}), block: list(forms)}
        if not forms:
            del rows[block]
        if rows:
            every[str(member)] = rows
        else:
            every.pop(str(member), None)
        self._update(book, pages, name, belongs=every)

    def gear(self, book: str, pages: Sequence[int], member: int) -> set[str]:
        """Los poderes del libro que has marcado como equipamiento."""
        rows = self._mine(book, pages, "gear").get(str(member), {})
        return set(rows) if isinstance(rows, dict) else set()

    def set_gear(self, book: str, pages: Sequence[int], name: str, member: int, block: str, on: bool) -> None:
        every = dict(self._mine(book, pages, "gear"))
        rows = {**every.get(str(member), {}), block: True}
        if not on:
            del rows[block]
        if rows:
            every[str(member)] = rows
        else:
            every.pop(str(member), None)
        self._update(book, pages, name, gear=every)

    def form_data(self, book: str, pages: Sequence[int], member: int) -> dict:
        """Los datos personales que cambian en cada forma (ver `rpgforms`)."""
        return rpgforms.clean(self._mine(book, pages, "form_data").get(str(member)))

    def set_form_data(self, book: str, pages: Sequence[int], name: str, member: int, forms: dict) -> None:
        every = dict(self._mine(book, pages, "form_data"))
        if forms := rpgforms.clean(forms):
            every[str(member)] = forms
        else:
            every.pop(str(member), None)
        if every != self._mine(book, pages, "form_data"):
            self._update(book, pages, name, form_data=every)

    def move_forms(self, book: str, pages: Sequence[int], name: str,
                   origins: dict[int, Sequence[int | None]]) -> None:
        """Al guardar la ficha con las formas cambiadas, las marcas les siguen. `origins`: personaje -> el puesto que
        tenía antes cada forma de ahora."""
        elements, belongs = self._mine(book, pages, "elements"), self._mine(book, pages, "belongs")

        def moved_row(row, member):
            if int(member) not in origins:
                return row
            changed = dict(row)
            if row.get("forms"):
                changed["forms"] = boosts.renumbered(row["forms"], origins[int(member)])
            if row.get("by_form"):
                changed["by_form"] = boosts.renumbered_by_form(row["by_form"], origins[int(member)])
            return changed

        moved = {member: [moved_row(row, member) for row in rows] for member, rows in elements.items()}
        blocks = {member: {block: found for block, forms in rows.items() if (found := (
            boosts.renumbered(forms, origins[int(member)]) if int(member) in origins else forms))}
            for member, rows in belongs.items()}
        blocks = {member: rows for member, rows in blocks.items() if rows}
        if moved != elements or blocks != belongs:
            self._update(book, pages, name, elements=moved, belongs=blocks)

    def move_elements(self, book: str, pages: Sequence[int], name: str, origins: Sequence[int | None]) -> None:
        """Al guardar la ficha con los personajes en otro orden (o con alguno menos), lo añadido a cada uno le sigue.
        `origins`: el puesto que tenía antes cada personaje de ahora (None si es nuevo)."""
        changes = {}
        for field in ("elements", *MARKS):
            every = self._mine(book, pages, field)
            moved = {str(now): every[str(before)] for now, before in enumerate(origins) if str(before) in every}
            if moved != every:
                changes[field] = moved
        if changes:
            self._update(book, pages, name, **changes)

    def follow_blocks(self, book: str, pages: Sequence[int], name: str,
                      moved: dict[int, dict[str, str]]) -> None:
        """Lo añadido a un bloque, y de qué formas es, le sigue. `moved`: personaje -> {clave de antes: la de ahora}."""
        elements = self._mine(book, pages, "elements")
        changes = {"elements": {member: [
            {**row, "block": moved.get(int(member), {}).get(row.get("block"), row.get("block"))}
            if row.get("block") else row for row in rows] for member, rows in elements.items()}}
        for field in ("belongs", "gear"):   # lo marcado por bloque
            changes[field] = {member: {moved.get(int(member), {}).get(block, block): mark for block, mark in rows.items()}
                              for member, rows in self._mine(book, pages, field).items()}
        if changes := {field: found for field, found in changes.items() if found != self._mine(book, pages, field)}:
            self._update(book, pages, name, **changes)

    def rename(self, book: str, pages: Sequence[int], name: str, new: str) -> None:
        """Pone tu nombre a esa ficha del índice; con `new` vacío vuelve el del libro."""
        self._update(book, pages, new or name, renamed=new)

    def _update(self, book: str, pages: Sequence[int], name: str, **changes) -> None:
        where = self._key(book, pages)
        if where is None:
            raise FixesError(_("No se encuentra el archivo del libro: «{name}».").format(name=Path(book).name))

        def insert(data, fixes):
            if where not in dict(_slots(data)):
                raise FixesError(_("Esa ficha ya no está en el índice de «{name}»: vuelve a añadir el libro.").format(
                    name=Path(book).name))
            mine = {**fixes.get(where, {}), **changes, "name": name}
            for optional in ("images", "renamed", "elements", *MARKS):
                if not mine.get(optional):
                    mine.pop(optional, None)
            if any(field in mine for field in ("record", "images", "renamed", "elements", *MARKS)):
                fixes[where] = mine
            else:
                fixes.pop(where, None)
        self._change(insert)

    def remove(self, book: str, pages: Sequence[int]) -> None:
        """Olvida la ficha corregida; tus imágenes se quedan."""
        if self.get(book, pages) is None:
            return
        where = self._key(book, pages)

        def drop(_data, fixes):
            mine = {k: v for k, v in fixes[where].items() if k not in ("record", "reviewed")}
            if any(field in mine for field in ("images", "renamed", "elements", *MARKS)):
                fixes[where] = mine
            else:
                del fixes[where]
        self._change(drop)

    def used_images(self, entries: dict | None = None) -> set[str]:
        found = self.entries if entries is None else entries
        names = [name for mine in found.values() for name in mine.get("images", {}).values()]
        names += [row.get("image") for mine in found.values() for rows in mine.get("elements", {}).values()
                  for row in rows if isinstance(row, dict)]   # las de tus poderes y objetos
        return {name for name in names if rpgimages.valid(name)}

    def export(self, target: Path) -> int:
        """Un ZIP con una copia del índice (con tus correcciones y sin las rutas de tu equipo: solo los nombres de los
        PDF) y las imágenes que usa. Devuelve cuántas imágenes lleva."""
        data = _read(self.path)
        for volume in data["volumes"]:
            volume["path"] = Path(volume["path"]).name
        images = {name: found for name in sorted(self.used_images(fixes_in(data)))
                  if (found := rpgimages.path(self.path, name)) is not None}
        draft = target.with_name(target.name + ".tmp")
        with zipfile.ZipFile(draft, "w", zipfile.ZIP_DEFLATED) as zipped:
            zipped.writestr("rpg.json", json.dumps(data, ensure_ascii=False))
            for name, found in images.items():
                zipped.write(found, f"{rpgimages.FOLDER}/{name}")
        draft.replace(target)
        return len(images)

    def merge(self, other: Path) -> tuple[int, int]:
        """Trae lo de otro índice (`rpg.json`) o de un ZIP exportado; en lo repetido manda lo importado.
        (fichas nuevas, fichas sustituidas)."""
        if not other.exists():
            raise FixesError(_("No se encuentra «{name}».").format(name=other.name))
        pictures: dict[str, bytes] = {}
        if zipfile.is_zipfile(other):
            incoming, pictures = _unpack(other)
        else:
            incoming = fixes_in(_read(other))
        if not incoming:
            raise FixesError(_("«{name}» no trae ninguna corrección.").format(name=other.name))
        mine = self.entries
        replaced = sum(1 for k in incoming if k in mine and mine[k] != {**mine[k], **incoming[k]})
        new = sum(1 for k in incoming if k not in mine)
        for name, data in pictures.items():
            rpgimages.store(self.path, name, data)

        def join(_data, fixes):
            for where, theirs in incoming.items():
                ours = fixes.get(where, {})
                fixes[where] = {**ours, **theirs}
                for each in ("images", "elements", *MARKS):
                    if each in ours or each in theirs:
                        fixes[where][each] = {**ours.get(each, {}), **theirs.get(each, {})}
        self._change(join)
        return new, replaced

    def preview_ids(self) -> int:
        """Cuántos elementos se tocarían al dar identificador interno, sin tocar nada: la conversión probada sobre
        una copia de los datos."""
        return convert_ids(copy.deepcopy(self.entries))

    def apply_ids(self) -> int:
        """Da identificador interno a lo que lo necesite en todas las fichas. Devuelve cuántos ha tocado."""
        touched = 0

        def give(_data, fixes):
            nonlocal touched
            touched = convert_ids(fixes)
        self._change(give)
        return touched

    def preview_tipos(self) -> int:
        """Cuántos elementos se tocarían al fundir por bloque y dar tipo a los poderes de antes de ese cambio, sin
        tocar nada: la conversión probada sobre una copia de los datos."""
        return convert_tipos(copy.deepcopy(self.entries))

    def apply_tipos(self) -> int:
        """Funde por bloque y da tipo a los poderes de antes de ese cambio en todas las fichas. Devuelve cuántos ha
        tocado."""
        touched = 0

        def give(_data, fixes):
            nonlocal touched
            touched = convert_tipos(fixes)
        self._change(give)
        return touched


def convert_ids(fixes: dict) -> int:
    """Da identificador interno, en todas las fichas de `fixes`, a lo que lo necesite y no lo tenga ya (ver
    `boosts.needs_id`). Devuelve cuántos elementos ha tocado."""
    changed = 0
    for entry in fixes.values():
        rows_by_member = entry.get("elements")
        if not isinstance(rows_by_member, dict):
            continue
        for member, rows in rows_by_member.items():
            elements = [element for row in rows if (element := boosts.decode(row)) is not None]
            given, count = boosts.assign_ids(elements)
            if count:
                rows_by_member[member] = [boosts.encode(element) for element in given]
                changed += count
    return changed


def convert_tipos(fixes: dict) -> int:
    """Funde por bloque y da tipo, en todas las fichas de `fixes`, a los poderes de antes de ese cambio (ver
    `boosts.migrate_tipos`). Devuelve cuántos elementos ha tocado."""
    changed = 0
    for entry in fixes.values():
        rows_by_member = entry.get("elements")
        if not isinstance(rows_by_member, dict):
            continue
        for member, rows in rows_by_member.items():
            elements = [element for row in rows if (element := boosts.decode(row)) is not None]
            migrated, count = boosts.migrate_tipos(elements)
            if count:
                rows_by_member[member] = [boosts.encode(element) for element in migrated]
                changed += count
    return changed


def _unpack(archive: Path) -> tuple[dict, dict[str, bytes]]:
    """Las correcciones y las imágenes de un ZIP exportado. Solo se miran «rpg.json» y las imágenes con nombre válido
    y contenido comprobado; nada se extrae a una ruta que diga el ZIP."""
    try:
        with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(archive) as zipped:
            index = Path(folder) / "rpg.json"
            if zipped.getinfo("rpg.json").file_size > MAX_INDEX:
                raise ValueError("rpg.json")
            index.write_bytes(zipped.read("rpg.json"))
            incoming = fixes_in(_read(index))
            pictures = {}
            for info in zipped.infolist():
                prefix, _slash, name = info.filename.partition("/")
                if prefix == rpgimages.FOLDER and rpgimages.valid(name) and info.file_size <= rpgimages.MAX_BYTES:
                    data = zipped.read(info)
                    if rpgimages.checked(name, data):
                        pictures[name] = data
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as error:
        raise FixesError(_("No se puede leer «{name}»: no es un índice válido de tus libros.").format(
            name=archive.name)) from error
    return incoming, pictures
