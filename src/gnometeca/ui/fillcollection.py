"""«Metadatos colección»: a partir de una ficha ya elegida para un ejemplar, busca el resto de números de esa misma
serie, empareja con ellos los demás archivos de la carpeta (por el número del nombre) y compara portadas para que
las coincidencias claras se puedan aceptar de un vistazo, en cuadrícula, sin ningún campo repartido entre archivos."""
from pathlib import Path
from threading import Thread

from ..collectionfill import (
    IssueRef,
    Pairing,
    normalize_number,
    pair_files,
    resolve_pairing,
    series_issues,
    write_pairings,
)
from ..comicvine import ComicVineClient, ComicVineError
from ..covers import COMIC_EXTENSIONS, read_cover
from ..gcd import GcdIndex
from ..i18n import _
from ..identify import MATCH_THRESHOLD, Candidate
from ..library import Library
from ..naming import detect_number, natural_key
from ..settings import GCD_DB, LIBRARY_DB, METADATA_LOG, TEBEOSFERA_DB, UNIVERSOMARVEL_DB
from ..tebeosfera import TebeosferaClient, TebeosferaError, TebeosferaIndex
from ..universomarvel import UniversoMarvelClient, UniversoMarvelError, UniversoMarvelIndex
from .handbook import _texture_from_bytes
from .widgets import GLib, Gtk, icon_button, later

CARD_COVER = (96, 140)   # miniatura de cada portada en la cuadrícula: más pequeña que en «Identificar»
CATALOG_ERRORS = (UniversoMarvelError, TebeosferaError, ComicVineError, OSError)


def _cover_picture(data: bytes | None, size: tuple[int, int] = CARD_COVER) -> Gtk.Picture | None:
    if not data:
        return None
    try:
        picture = Gtk.Picture(paintable=_texture_from_bytes(data), content_fit=Gtk.ContentFit.CONTAIN,
                              can_shrink=True)
    except GLib.Error:
        return None
    picture.set_size_request(*size)
    return picture


def _clients_for(series: Candidate, api_key: str):
    """Solo se construye el cliente/índice que de verdad hace falta para la fuente de `series`."""
    gcd = GcdIndex(GCD_DB) if series.source == "GCD" else None
    marvel = UniversoMarvelClient(UniversoMarvelIndex(UNIVERSOMARVEL_DB)) if series.source == "Universo Marvel" \
        else None
    tebeosfera = TebeosferaClient(TebeosferaIndex(TEBEOSFERA_DB)) if series.source == "Tebeosfera" else None
    comicvine = ComicVineClient(api_key.strip()) if series.source == "ComicVine" else None
    return gcd, marvel, tebeosfera, comicvine


def _clear(box: Gtk.Box) -> None:
    while (child := box.get_first_child()) is not None:
        box.remove(child)


class FillCollectionMixin:
    def _choose_collection_metadata(self, _button):
        target = self._normalize_target()
        if target is None or self.selected is None:
            return
        folder = target.parent
        files = sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in COMIC_EXTENSIONS),
                       key=lambda p: natural_key(p.name))
        if len(files) < 2:
            self.status.set_text(_("No hay más archivos de cómic en {folder_name}.").format(folder_name=folder.name))
            return
        self._start_fill_collection(folder, files, self.selected)

    def _start_fill_collection(self, folder: Path, files: list[Path], series: Candidate):
        self.status.set_text(_("Buscando los números de «{series_title}»…").format(series_title=series.title))
        self._start_search_progress("fillcollection")   # puede tardar: un número por archivo, uno a uno

        def run():
            gcd, marvel, tebeosfera, comicvine = _clients_for(series, self.settings.api_key)
            try:
                issues = series_issues(series, gcd, marvel, tebeosfera, comicvine)
            except CATALOG_ERRORS as error:
                later(self._fill_collection_failed, series, str(error))
                return
            paired, unmatched = pair_files(files, issues)
            resolved: list[tuple[Pairing, Candidate]] = []
            total = len(paired)
            for position, pairing in enumerate(paired, 1):
                later(self.status.set_text, _("Comprobando el número {number} ({position} de {total})…").format(
                    number=pairing.number, position=position, total=total))
                try:
                    candidate = resolve_pairing(series, pairing, gcd, marvel, tebeosfera, comicvine)
                except CATALOG_ERRORS:
                    candidate = None
                if candidate is None:
                    unmatched.append(pairing.path)
                else:
                    resolved.append((pairing, candidate))
            later(self._fill_collection_loaded, folder, series, issues, resolved,
                 sorted(unmatched, key=lambda p: natural_key(p.name)))
        Thread(target=run, daemon=True).start()

    def _fill_collection_failed(self, series: Candidate, error: str):
        self._stop_search_progress("fillcollection")
        self.status.set_text(_("No se pudieron buscar los números de «{series_title}»: {error}").format(
            series_title=series.title, error=error))

    def _fill_collection_loaded(self, folder: Path, series: Candidate, issues: list[IssueRef],
                               resolved: list[tuple[Pairing, Candidate]], unmatched: list[Path]):
        self._stop_search_progress("fillcollection")
        total = len(resolved) + len(unmatched)
        self.status.set_text(_("{matched} de {total} archivo(s) de «{folder_name}» emparejados por número.").format(
            matched=len(resolved), total=total, folder_name=folder.name))
        # ni `modal` ni `transient_for`: igual que en «Normalizar nombre/carpeta» y «Metadatos», para que se
        # pueda maximizar (issue #63)
        window = Gtk.Window(title=_("Metadatos colección"), application=self.get_application(), default_width=860,
                            default_height=640)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12, margin_bottom=12,
                        margin_start=14, margin_end=14)
        window.set_child(outer)
        outer.append(Gtk.Label(label=_("«{folder_name}»: revisa cada pareja y desmarca la que no sea correcta antes "
                                      "de aceptar.").format(folder_name=folder.name), xalign=0, wrap=True))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=10,
                           row_spacing=10, valign=Gtk.Align.START, homogeneous=True)
        checks: list[tuple[Pairing, Candidate, Gtk.CheckButton]] = []
        for pairing, candidate in sorted(resolved, key=lambda pc: natural_key(pc[0].path.name)):
            card, check = self._pairing_card(pairing, candidate)
            flow.append(card)
            checks.append((pairing, candidate, check))
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=flow)
        outer.append(scroll)
        resolve = None
        if unmatched:
            shown = ", ".join(p.name for p in unmatched[:6])
            outer.append(Gtk.Label(label=_("Sin emparejar automáticamente ({count}): {names}{more}").format(
                count=len(unmatched), names=shown, more="…" if len(unmatched) > 6 else ""),
                xalign=0, wrap=True, css_classes=["dim-label"]))
            resolve = Gtk.Button(label=_("Resolver los que faltan…"))
            resolve.connect("clicked", lambda _b: self._resolve_pending(series, issues, unmatched))
        buttons = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        cancel = Gtk.Button(label=_("Cancelar"))
        cancel.connect("clicked", lambda _b: window.close())
        accept = icon_button(("emblem-ok-symbolic", "object-select-symbolic"), _("Aceptar seleccionadas"),
                             sensitive=bool(checks))
        if resolve is not None:
            buttons.append(resolve)

        write_progress = Gtk.ProgressBar(show_text=False, visible=False)   # avance de la escritura, no de la
        write_status = Gtk.Label(xalign=0, visible=False, css_classes=["dim-label"])   # búsqueda (ya tiene la suya)

        def finished(result):
            write_progress.set_visible(False)
            write_status.set_visible(False)
            self._refresh_series()
            self.status.set_text(
                _("Metadatos de colección escritos en {written} archivo(s)").format(written=len(result.written))
                + (_("; {unchanged} ya estaban igual").format(unchanged=len(result.unchanged))
                   if result.unchanged else "")
                + (_(". {failed} fallaron.").format(failed=len(result.failed)) if result.failed else "."))
            window.close()

        def do_accept(_button):
            chosen = [(pairing, candidate) for pairing, candidate, check in checks if check.get_active()]
            if not chosen:
                window.close()
                return
            for widget in (cancel, accept):
                widget.set_sensitive(False)
            library = Library(LIBRARY_DB) if LIBRARY_DB.exists() else None
            write_progress.set_fraction(0)
            write_progress.set_visible(True)
            write_status.set_text(_("Escribiendo… 0/{total}").format(total=len(chosen)))
            write_status.set_visible(True)

            def progress(done, total):
                later(write_progress.set_fraction, done / total if total else 1)
                later(write_status.set_text, _("Escribiendo… {done}/{total}").format(done=done, total=total))

            def run():
                later(finished, write_pairings(chosen, METADATA_LOG, library, progress=progress))
            Thread(target=run, daemon=True).start()
        accept.connect("clicked", do_accept)
        buttons.append(cancel)
        buttons.append(accept)
        outer.append(write_status)
        outer.append(write_progress)
        outer.append(buttons)
        self.fill_collection_dialog = {"window": window, "checks": checks, "accept": accept,
                                       "cancel": cancel, "write_progress": write_progress}   # para las pruebas
        window.present()

    @staticmethod
    def _pairing_card(pairing: Pairing, candidate: Candidate) -> tuple[Gtk.Widget, Gtk.CheckButton]:
        """Una tarjeta con la portada propia junto a la de la ficha, preseleccionada cuando la similitud ya es alta
        (GCD no tiene portada que comparar: esas siempre se dejan sin marcar, a elegir a mano)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["card"], margin_top=6,
                      margin_bottom=6, margin_start=6, margin_end=6)
        covers = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        own = _cover_picture(read_cover(pairing.path)) or Gtk.Label(label="?", width_request=CARD_COVER[0])
        covers.append(own)
        covers.append(Gtk.Image(icon_name="go-next-symbolic"))
        theirs = _cover_picture(candidate.cover) or Gtk.Label(label="?", width_request=CARD_COVER[0])
        covers.append(theirs)
        box.append(covers)
        preselect = candidate.similarity is not None and candidate.similarity >= MATCH_THRESHOLD
        check = Gtk.CheckButton(label=_("Nº {number}: {title}").format(number=pairing.number, title=candidate.title),
                                active=preselect)
        box.append(check)
        if candidate.similarity is not None:
            box.append(Gtk.Label(label=_("{percent:.0%} de parecido").format(percent=candidate.similarity),
                                 css_classes=["dim-label"]))
        return box, check

    def _resolve_pending(self, series: Candidate, issues: list[IssueRef], pending: list[Path]):
        """Ventana que va pasando, uno a uno, los archivos que no se pudieron emparejar solos: para cada uno se
        teclea o corrige el número, se busca su ficha y se confirma o se salta, exactamente como si se revisara ese
        archivo suelto en «Identificar»."""
        # ni `modal` ni `transient_for`: mismo motivo que la ventana anterior (issue #63)
        window = Gtk.Window(title=_("Metadatos colección: pendientes"), application=self.get_application(),
                            default_width=640, default_height=520)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12, margin_bottom=12,
                        margin_start=14, margin_end=14)
        window.set_child(outer)
        header = Gtk.Label(xalign=0)
        outer.append(header)
        covers = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        outer.append(covers)
        number_entry = Gtk.Entry(hexpand=True)
        search = Gtk.Button(label=_("Buscar"))
        search_box = Gtk.Box(spacing=6)
        search_box.append(Gtk.Label(label=_("Número:")))
        search_box.append(number_entry)
        search_box.append(search)
        outer.append(search_box)
        result_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        outer.append(result_box)
        buttons = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        previous = Gtk.Button(label=_("Anterior"))
        skip = Gtk.Button(label=_("Saltar"))
        confirm = icon_button(("emblem-ok-symbolic", "object-select-symbolic"), _("Confirmar"), sensitive=False)
        buttons.append(previous)
        buttons.append(skip)
        buttons.append(confirm)
        outer.append(buttons)
        state = {"index": 0, "resolved": None}   # resolved: (número, candidata) de la búsqueda ya confirmable

        def show_step():
            _clear(covers)
            _clear(result_box)
            confirm.set_sensitive(False)
            skip.set_sensitive(True)   # «Confirmar» las deja las tres sin sensibilidad mientras escribe: al avanzar
                                       # al siguiente pendiente, «Saltar» se queda así para siempre si no se restaura
            state["resolved"] = None
            path = pending[state["index"]]
            header.set_label(_("{index} de {total}: {name}").format(index=state["index"] + 1, total=len(pending),
                                                                     name=path.name))
            covers.append(_cover_picture(read_cover(path)) or Gtk.Label(label="?", width_request=CARD_COVER[0]))
            number_entry.set_text(normalize_number(detect_number(path.stem)[0]))
            previous.set_sensitive(state["index"] > 0)

        def search_done(number: str, candidate: Candidate | None, error: str = ""):
            self._stop_search_progress("fillcollection")
            search.set_label(_("Buscar"))
            search.set_sensitive(True)
            _clear(covers)
            path = pending[state["index"]]
            covers.append(_cover_picture(read_cover(path)) or Gtk.Label(label="?", width_request=CARD_COVER[0]))
            if candidate is None:
                message = (_("No se pudo consultar la ficha del número {number}: {error}").format(
                    number=number, error=error) if error else
                    _("No se encontró el número {number}.").format(number=number))
                result_box.append(Gtk.Label(label=message, xalign=0, wrap=True))
                return
            covers.append(Gtk.Image(icon_name="go-next-symbolic"))
            covers.append(_cover_picture(candidate.cover) or Gtk.Label(label="?", width_request=CARD_COVER[0]))
            result_box.append(Gtk.Label(label=candidate.title, xalign=0, wrap=True))
            if candidate.similarity is not None:
                result_box.append(Gtk.Label(label=_("{percent:.0%} de parecido").format(percent=candidate.similarity),
                                            css_classes=["dim-label"]))
            state["resolved"] = (number, candidate)
            confirm.set_sensitive(True)

        def do_search(_button):
            number = normalize_number(number_entry.get_text())
            ref = next((issue.ref for issue in issues if issue.number == number), None)
            _clear(result_box)
            confirm.set_sensitive(False)
            state["resolved"] = None
            if ref is None:
                result_box.append(Gtk.Label(label=_("No se encontró el número {number}.").format(number=number),
                                            xalign=0))
                return
            search.set_sensitive(False)
            search.set_label(_("Buscando…"))
            path = pending[state["index"]]
            self._start_search_progress("fillcollection")

            def run():
                gcd, marvel, tebeosfera, comicvine = _clients_for(series, self.settings.api_key)
                try:
                    candidate = resolve_pairing(series, Pairing(path, number, ref), gcd, marvel, tebeosfera, comicvine)
                except CATALOG_ERRORS as error:
                    later(search_done, number, None, str(error))
                    return
                later(search_done, number, candidate)
            Thread(target=run, daemon=True).start()

        def advance():
            if state["index"] + 1 >= len(pending):
                window.close()
            else:
                state["index"] += 1
                show_step()

        def confirmed(result):
            self._refresh_series()
            advance()

        def do_confirm(_button):
            if state["resolved"] is None:
                return
            number, candidate = state["resolved"]
            path = pending[state["index"]]
            for widget in (confirm, skip, previous):
                widget.set_sensitive(False)
            library = Library(LIBRARY_DB) if LIBRARY_DB.exists() else None

            def run():
                later(confirmed, write_pairings([(Pairing(path, number), candidate)], METADATA_LOG, library))
            Thread(target=run, daemon=True).start()

        def do_skip(_button):
            advance()

        def do_previous(_button):
            if state["index"] > 0:
                state["index"] -= 1
                show_step()

        search.connect("clicked", do_search)
        confirm.connect("clicked", do_confirm)
        skip.connect("clicked", do_skip)
        previous.connect("clicked", do_previous)
        self.resolve_dialog = {"window": window, "number_entry": number_entry, "search": search,
                               "confirm": confirm, "skip": skip, "previous": previous}   # para las pruebas
        show_step()
        window.present()
