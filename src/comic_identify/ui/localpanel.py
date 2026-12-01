"""Panel de un resultado de «Mi colección»: tu serie (qué números tienes y cuáles faltan) y ese archivo. Solo lee: el
índice local, el propio archivo y tu .gcs; nada de internet."""
from pathlib import Path
from threading import Thread

from ..collection import SeriesReport, build_series, ranges, series_of, shelf
from ..comicinfo import MetadataError, read_info
from ..covers import list_pages
from ..i18n import _, ngettext
from ..library import Library
from ..settings import LIBRARY_DB
from .constants import GCSTAR_ICONS
from .widgets import Gio, Gtk, MetaTable, Pango, icon_button, later, meta_cell, pick_icon

SHELF_COLUMNS = 7
SHELF_LIMIT = 200   # en las series larguísimas, los números que rodean al que se mira


def file_facts(path: Path) -> list[tuple[str, str]]:
    """Lo que se dice de un archivo: (etiqueta, valor). Lee el archivo, así que va en otro hilo."""
    try:
        size = path.stat().st_size
    except OSError:
        return [(_("Nombre"), path.name), (_("Estado"), _("El archivo ya no está ahí: vuelve a indexar tu colección."))]
    pages = len(list_pages(path))
    kind = [path.suffix.lstrip(".").upper(),
            ngettext("{count} página", "{count} páginas", pages).format(count=pages) if pages else "",
            f"{size / 1_000_000:.1f} MB"]
    try:
        info = read_info(path)
    except (MetadataError, OSError) as error:
        comicinfo = _("No se puede leer: {error}").format(error=error)
    else:
        wanted = (("Series", _("Serie")), ("Number", _("Número")), ("Year", _("Año")), ("Publisher", _("Editorial")),
                  ("Writer", _("Guion")), ("Penciller", _("Lápiz")), ("Summary", _("Resumen")))
        missing = [label for key, label in wanted if not info.get(key)]
        comicinfo = (_("No tiene") if not info else
                     _("✓ Sí (faltan: {fields})").format(fields=", ".join(missing)) if missing else _("✓ Sí"))
    return [(_("Nombre"), path.name), (_("Formato"), " · ".join(part for part in kind if part)),
            ("ComicInfo", comicinfo)]


class LocalPanelMixin:
    def _local_view(self):
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.local_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_end=8)
        scroll.set_child(self.local_box)
        scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        self._local_request = 0
        return scroll

    def _show_local(self, path: Path):
        """El panel de uno de tus archivos. Mirarlo no lo abre ni cambia el resultado elegido."""
        self._open_preview(_("Tu archivo"), "", "local")
        self._local_request += 1
        request = self._local_request
        self._local_clear()
        self.local_box.append(Gtk.Label(label=_("Leyendo…"), xalign=0, css_classes=["dim-label"]))
        transferred = (path in self._gcstar_transferred()) if self.settings.gcstar_path.strip() else None

        def run():
            reports = build_series(Library(LIBRARY_DB).series_rows()) if LIBRARY_DB.exists() else []
            later(self._local_loaded, request, path, series_of(reports, path), file_facts(path), transferred)
        Thread(target=run, daemon=True).start()

    def _local_clear(self):
        while (child := self.local_box.get_first_child()) is not None:
            self.local_box.remove(child)

    def _local_loaded(self, request: int, path: Path, report: SeriesReport | None, facts: list, transferred):
        if request != self._local_request:
            return   # ya se está mirando otro
        self._local_clear()
        self.local_box.append(self._local_text(report.name if report else path.parent.name, "heading"))
        self._local_series(path, report)
        table = MetaTable()
        table.head(meta_cell(_("Este archivo"), "meta-heading"))
        for label, value in facts:
            table.row(label, meta_cell(value, "meta-value", selectable=True, hexpand=True))
        if transferred is not None:
            table.row("GCstar", self._local_gcstar(transferred))
        self.local_box.append(table.grid)
        actions = Gtk.Box(spacing=8)
        if path != self.source_file and path.is_file():
            self.local_open = icon_button(("document-open-symbolic",), _("Abrir este cómic"))
            self.local_open.connect("clicked", lambda _b: self._load(path))
            actions.append(self.local_open)
        folder = icon_button(("folder-open-symbolic",), _("Abrir carpeta"))
        folder.connect("clicked", lambda _b: Gtk.FileLauncher.new(Gio.File.new_for_path(str(path.parent))).launch(
            None, None, lambda *_args: None))
        actions.append(folder)
        self.local_box.append(actions)

    @staticmethod
    def _local_gcstar(transferred: bool):
        """Si está en GCstar: dicho con texto y, cuando está, con su icono delante."""
        text = meta_cell(_("✓ Ya está") if transferred else _("No está"), "meta-value", selectable=True, hexpand=True)
        if not transferred:
            return text
        text.remove_css_class("meta-cell")   # el borde y el margen de la celda son los de la caja que los junta
        cell = Gtk.Box(spacing=6, css_classes=["meta-cell"], hexpand=True)
        cell.append(Gtk.Image(icon_name=pick_icon(*GCSTAR_ICONS), pixel_size=18, valign=Gtk.Align.CENTER))
        cell.append(text)
        return cell

    @staticmethod
    def _local_text(text: str, style: str = ""):
        return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=40,
                         css_classes=[style] if style else [])

    def _local_series(self, path: Path, report: SeriesReport | None):
        self.local_numbers: dict[int, Gtk.Button] = {}
        if report is None:
            self.local_box.append(self._local_text(
                _("No está en ninguna serie de tu índice. Se calcula con la última indexación de «Mi colección»."),
                "dim-label"))
            return
        if report.mixed:
            self.local_box.append(self._local_text(
                _("Hay varias series en la carpeta (números repetidos): no se comprueba qué falta."), "warning"))
            return
        owned = (_("{owned} de {total}").format(owned=len(report.owned), total=report.count) if report.count else
                 _("{report_owned_count} números (total sin indicar)").format(report_owned_count=len(report.owned)))
        self.local_box.append(self._local_text(_("Tu serie") + " · " + owned, "heading"))
        numbers = shelf(report, report.number_of.get(str(path)), SHELF_LIMIT)
        grid = Gtk.Grid(column_spacing=4, row_spacing=4, column_homogeneous=True)
        for position, number in enumerate(numbers):
            there = report.paths.get(number)
            current = report.number_of.get(str(path)) == number
            button = Gtk.Button(label=str(number), sensitive=there is not None,
                                css_classes=["shelf-number", *(["suggested-action"] if current else [])],
                                tooltip_text=Path(there).name if there else _("No lo tienes"))
            if there:   # enseña los datos de ese archivo, sin abrirlo
                target = path if current else Path(there)
                button.connect("clicked", lambda _b, p=target: self._show_local(p))
            self.local_numbers[number] = button
            grid.attach(button, position % SHELF_COLUMNS, position // SHELF_COLUMNS, 1, 1)
        if numbers:
            self.local_box.append(grid)
        notes = []
        if numbers and len(numbers) == SHELF_LIMIT:
            notes.append(_("Se muestran del {first} al {last}.").format(first=numbers[0], last=numbers[-1]))
        if report.missing:
            notes.append(_("Faltan: {numbers}").format(numbers=ranges(report.missing)))
        if report.sparse:
            notes.append(_("números sueltos: no se buscan huecos sin el total"))
        if report.duplicated:
            notes.append(_("Repetidos: {numbers}").format(numbers=ranges(report.duplicated)))
        if report.strays:
            notes.append(_("fuera de la serie: ") + ranges(report.strays) + _(" (¿de otra serie?)"))
        if report.other:
            notes.append(_("{report_other} sin número entero").format(report_other=report.other))
        notes.append(_("Según la última indexación de «Mi colección»."))
        self.local_box.append(self._local_text("\n".join(notes), "dim-label"))
