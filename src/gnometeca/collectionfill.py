"""«Metadatos colección»: a partir de UN ejemplar ya identificado, busca el resto de números de esa misma serie y
empareja con ellos los demás archivos de la carpeta, por el número que cada uno trae en su nombre. Sin interfaz:
la ventana que use esto decide qué enseñar y en qué orden; aquí solo se resuelve el emparejamiento y las fichas."""
import json
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .comicinfo import MetadataError, read_info
from .comicvine import ComicVineClient
from .covers import cover_to_png, list_pages
from .gcd import GcdIndex
from .identify import (
    Candidate,
    attach_cover,
    comicvine_find_issue,
    gcd_issue_candidate,
    marvel_entry,
    marvel_issue_candidate,
    tebeosfera_entry,
    tebeosfera_issue_candidate,
)
from .metadata import BatchResult, write_batch
from .metaform import NO_CATEGORY, append_block, candidate_fields, file_changes
from .naming import detect_number, detect_role
from .tebeosfera import TebeosferaClient, TebeosferaError
from .umficha import compose_notes
from .universomarvel import UniversoMarvelClient, UniversoMarvelError


def normalize_number(number: str) -> str:
    """«07» y «7» son el mismo número; lo que no es un número (un Annual, «s/n»…) se deja tal cual."""
    return str(int(number)) if number.strip().isdigit() else number.strip()


@dataclass
class IssueRef:
    """Un número conocido de la serie, con lo necesario para pedir su ficha completa más tarde."""
    number: str
    ref: object = None   # issue_id (GCD) | SeriesIssue (Universo Marvel) | Issue (Tebeosfera) | dict (ComicVine)


@dataclass
class Pairing:
    """Un archivo de la carpeta emparejado con el número que le corresponde en la serie ya identificada."""
    path: Path
    number: str
    ref: object = None


def series_issues(series: Candidate, gcd: GcdIndex | None = None,
                  marvel: UniversoMarvelClient | None = None, tebeosfera: TebeosferaClient | None = None,
                  comicvine: ComicVineClient | None = None) -> list[IssueRef]:
    """Todos los números que ya conoce la fuente de `series` (una ficha confirmada de nivel serie). GCD, Universo
    Marvel y Tebeosfera los tienen en su índice local; ComicVine, en el volumen completo (una sola consulta)."""
    if series.source == "GCD":
        return [IssueRef(normalize_number(number), issue_id) for issue_id, number in gcd.numbers_of(series.series_id)]
    if series.source == "Universo Marvel":
        entry = marvel_entry(series)
        issues, subpages = marvel.listing(entry)
        for sub in subpages:   # series largas reparten sus números en varias páginas: se recorren todas
            issues = [*issues, *marvel.listing(entry, sub)[0]]
        return [IssueRef(normalize_number(issue.label), issue) for issue in issues]
    if series.source == "Tebeosfera":
        return [IssueRef(normalize_number(issue.label), issue) for issue in tebeosfera.issues(tebeosfera_entry(series))]
    if series.source == "ComicVine":
        volume_id = int(series.extra.get("volume_id") or 0)
        # ComicVine limita cada consulta a 100 (ignora un `limit` mayor) y ordena el número como texto, no
        # numéricamente: con series largas, un número cualquiera («6» entre «59» y «60») puede quedar fuera de la
        # primera página si no se recorren todas (issue #63: antes no aparecía ni emparejado ni buscando a mano)
        found: list = []
        offset = 0
        while True:
            page, total = comicvine.volume_issues(volume_id, limit=100, offset=offset)
            found.extend(page)
            offset += len(page)
            if not page or offset >= total:
                break
        return [IssueRef(normalize_number(item.get("issue_number") or ""), item) for item in found]
    return []


def pair_files(files: list[Path], issues: list[IssueRef]) -> tuple[list[Pairing], list[Path]]:
    """Empareja cada archivo con el número que le corresponde, solo cuando es único a ambos lados (ni el archivo
    repite número, ni la serie lo tiene dos veces). El resto se devuelve aparte, para resolver a mano."""
    by_number = Counter(issue.number for issue in issues)
    known = {issue.number: issue.ref for issue in issues if by_number[issue.number] == 1}
    detected = {path: normalize_number(detect_number(path.stem)[0]) for path in files}
    counts = Counter(detected.values())
    paired, unmatched = [], []
    for path, number in detected.items():
        if number and counts[number] == 1 and number in known:
            paired.append(Pairing(path, number, known[number]))
        else:
            unmatched.append(path)
    return paired, unmatched


def resolve_pairing(series: Candidate, pairing: Pairing, gcd: GcdIndex | None = None,
                    marvel: UniversoMarvelClient | None = None, tebeosfera: TebeosferaClient | None = None,
                    comicvine: ComicVineClient | None = None) -> Candidate | None:
    """La ficha completa de `pairing`, con su portada comparada contra la del propio archivo cuando la fuente
    tiene una portada que comparar (GCD no la tiene: su candidata no llevará ninguna similitud)."""
    if series.source == "GCD":
        hit = gcd.issue_by_id(pairing.ref)
        return gcd_issue_candidate(hit) if hit is not None else None
    with tempfile.NamedTemporaryFile(suffix=".png") as scratch:
        image = Path(scratch.name)
        try:
            cover_to_png(pairing.path, image)
        except (OSError, ValueError):
            image = None
        if series.source == "Universo Marvel":
            entry = marvel_entry(series)
            ficha = marvel.ficha(pairing.ref.page)
            candidate = marvel_issue_candidate(entry, pairing.ref, ficha)
            try:
                if ficha.cover_image and image is not None:
                    attach_cover(candidate, marvel.cover(ficha.cover_image), image)
            except (UniversoMarvelError, OSError):
                pass
            # guion, lápiz, tinta y color no están en la ficha española (solo traducción y rotulación): hay que
            # seguir el enlace a cada original USA, igual que ya se hace al etiquetar un solo archivo
            refs = [tuple(ref) for ref in json.loads(candidate.extra.get("UsaRefs", "[]"))]
            if refs:
                try:
                    usa = marvel.usa_info(refs, candidate.extra.get("SpanishPage", ""))
                    candidate.extra.update({key: value for key, value in usa.credits.items() if value})
                    if usa.summary:
                        candidate.extra["Summary"] = usa.summary
                    if usa.story_lines:   # el desglose de quién hizo qué en cada historia, bajo lo que ya hubiera
                        candidate.extra["NotesBlock"] = compose_notes(
                            candidate.extra.get("NotesUsa", ""), usa.story_lines, candidate.extra.get("NotesComments", ""))
                except UniversoMarvelError:
                    pass
            return candidate
        if series.source == "Tebeosfera":
            entry = tebeosfera_entry(series)
            ficha = tebeosfera.ficha(pairing.ref.page)
            candidate = tebeosfera_issue_candidate(entry, pairing.ref, ficha)
            try:
                if ficha.cover_image and image is not None:
                    attach_cover(candidate, tebeosfera.cover(ficha.cover_image), image)
            except (TebeosferaError, OSError):
                pass
            return candidate
        if series.source == "ComicVine":
            volume_id = int(series.extra.get("volume_id") or 0)
            return comicvine_find_issue(comicvine, volume_id, pairing.number, series.publisher, image)
    return None


def changes_for(pairing: Pairing, candidate: Candidate, gcd: GcdIndex | None = None, usa=None) -> dict[str, str]:
    """Los metadatos que le corresponden a `pairing.path` por su `candidate` ya resuelta: lo mismo que si se
    hubiera confirmado a mano en «Escribir metadatos» para un único archivo, sin ningún campo repartido con otros
    (aquí no hay lote: cada pareja lleva ya su propia ficha entera)."""
    try:
        current = read_info(pairing.path)
    except MetadataError:
        current = {}
    extra, per_issue, publisher, _notice, _warning = candidate_fields(candidate, True, gcd, usa)
    extra = {**extra, **{key: per_issue[key] for key in ("GTIN", "BlackAndWhite") if per_issue.get(key)}}
    if per_issue.get("NotesBlock"):   # ejemplares USA y comentarios de la ficha, bajo lo que ya hubiera
        extra["Notes"] = append_block(current.get("Notes", ""), per_issue["NotesBlock"])
    role = current.get("Format") or detect_role(pairing.path.stem)
    pages = len(list_pages(pairing.path))
    # cabecera de la serie: aquí no hay nombre de archivo que analizar (a diferencia de «Escribir metadatos» para un
    # solo archivo), así que viene directa de la propia ficha ya resuelta, no de lo que el archivo ya tuviera
    series = {key: value for key, value in (("Series", candidate.series), ("Publisher", publisher or candidate.publisher))
             if value}
    return file_changes(series, NO_CATEGORY, pairing.number, per_issue.get("Title", ""), per_issue.get("Summary", ""),
                        current, pages, extra, role=role, year=candidate.year)


def write_pairings(resolved: list[tuple[Pairing, Candidate]], log: Path, library=None, gcd: GcdIndex | None = None,
                   usa=None, progress=None) -> BatchResult:
    """Escribe de una sola vez los metadatos de cada pareja ya resuelta y aceptada, como un único lote (un
    «Deshacer» lo cubre entero, igual que cualquier otra escritura por carpeta). `progress(hechos, total)` se
    llama tras cada archivo escrito (issue #63: antes no había forma de ver el avance de la escritura)."""
    items = [(pairing.path, changes_for(pairing, candidate, gcd, usa)) for pairing, candidate in resolved]
    return write_batch(items, log, library, progress)
