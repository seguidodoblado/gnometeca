"""Pestaña «Colección»."""
from pathlib import Path
from threading import Thread

from ..collection import build_series, ranges
from ..comicinfo import CHECKED_FIELDS, CHECKED_LABELS
from ..covers import cover_image
from ..i18n import _
from ..library import Library
from ..settings import (
    COMIC_THUMBS,
    LIBRARY_DB,
)
from ..thumbs import get as cached_thumbnail
from .constants import (
    INDEX_ICON,
    SERIES_FILTERS,
    SERIES_SHOWN,
    STOP_ICON,
)
from .handbook import _texture_from_bytes
from .shelfview import CACHE_COVER, _cover_bytes
from .widgets import (
    Gio,
    GLib,
    Gtk,
    MetaTable,
    icon_button,
    later,
    meta_cell,
    pick_icon,
    set_icon_button,
)

SERIES_COVER = (64, 96)   # tamaño fijo de la miniatura en la ficha de cada serie (lista, no estantería): sin zoom


class LibraryMixin:
    def _library_page(self):
        """La colección en sí: lista de series o estantería visual. Las carpetas y el índice están en Ajustes
        → Fuentes de datos → Locales (`_settings_comics`), junto al Handbook y los libros de rol."""
        page = self._box()
        title = Gtk.Label(xalign=0, label=_("Series de la colección (por carpeta y metadatos):"), hexpand=True)
        title.add_css_class("heading")
        self.quick_index_button = Gtk.Button(icon_name=pick_icon(*INDEX_ICON), css_classes=["circular", "handbook-edit"],
                                             valign=Gtk.Align.CENTER, tooltip_text=_("Indexar / actualizar"))
        self.quick_index_button.connect("clicked", self._toggle_index)
        header = Gtk.Box(spacing=8)
        header.append(title)
        header.append(self.quick_index_button)
        # se ve al indexar desde aquí mismo: antes solo había progreso en Ajustes → Cómics, y desde «Colección»
        # el botón no decía nada mientras tardaba
        self.quick_index_progress = Gtk.ProgressBar(show_text=True, hexpand=True, visible=False)
        self.quick_index_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False)
        self.series_filter = Gtk.DropDown.new_from_strings(SERIES_FILTERS)
        self.series_filter.set_selected(SERIES_FILTERS.index(_("Todas")))   # por defecto se ve todo, no solo lo incompleto
        self.series_filter.connect("notify::selected", self._show_series)
        self.series_search = Gtk.SearchEntry(placeholder_text=_("Buscar una serie…"), hexpand=True)
        self.series_search.connect("search-changed", self._show_series)
        refresh = icon_button(("view-refresh-symbolic",), _("Actualizar lista"), tooltip_text=(
            _("Vuelve a calcular la lista con lo indexado (indexa antes para leer los metadatos nuevos)")))
        refresh.connect("clicked", lambda _b: self._refresh_series())
        filters = Gtk.Box(spacing=8)
        for widget in (self.series_filter, self.series_search, refresh):
            filters.append(widget)
        # Gtk.Box, no Gtk.ListBox: no hace falta selección ni activación de fila, y con ListBox las filas de
        # altura muy distinta (la tabla de «Metadatos que faltan» puede tener 1 fila o 6) se reparten mal el
        # ancho entre sí -el texto de una ficha larga aparecía descuadrado hacia la derecha, pero solo estando
        # junto a otras: sola en la lista (filtrada) se alineaba bien, lo que delató que era cosa de ListBox-
        self.series_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        series_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        series_scroll.set_child(self.series_list)
        self.series_info = Gtk.Label(xalign=0, wrap=True)
        self.series_reports = []
        self._series_gen = 0   # para descartar portadas que llegan de una lista ya reemplazada
        list_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for widget in (filters, series_scroll, self.series_info):
            list_page.append(widget)
        views = Gtk.Stack(vexpand=True)
        views.add_titled(list_page, "list", _("Lista"))
        # el rótulo empieza en «Mapa» (se ve el mapa de Tipo al entrar) y pasa a «Estantería» al bajar de nivel
        self.shelf_stack_page = views.add_titled(self._shelf_page(), "shelf", _("Mapa"))
        for widget in (header, self.quick_index_progress, self.quick_index_info,
                      Gtk.StackSwitcher(stack=views, halign=Gtk.Align.START), views):
            page.append(widget)
        return page

    # ---- Ajustes → Fuentes de datos → Locales ------------------------------------------
    def _settings_comics(self, page):
        """Tus carpetas de cómics y el índice que alimenta «Colección» (lista y estantería visual)."""
        page = self._block(page, _("Cómics"),
                           _("Las carpetas de tu colección, para «Colección» y la estantería visual."),
                           icons=("folder-documents-symbolic", "view-grid-symbolic"), details=_(
            "Se recorren con subcarpetas; los archivos ya indexados no se releen. El índice guarda los metadatos "
            "(ComicInfo.xml) y una huella de cada portada: de ahí salen las series, los huecos y los niveles de la "
            "estantería (Tipo, Franquicia o País, Categoría, Serie)."))
        controls = Gtk.Box(spacing=8)
        add = icon_button(("folder-new-symbolic", "list-add-symbolic"), _("Añadir carpeta…"))
        add.connect("clicked", self._add_folder)
        self.index_button = icon_button(INDEX_ICON, _("Indexar / actualizar"))
        self.index_button.connect("clicked", self._toggle_index)
        controls.append(add)
        controls.append(self.index_button)
        self.folders = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        scroll = Gtk.ScrolledWindow(min_content_height=60, max_content_height=130, propagate_natural_height=True)
        scroll.set_child(self.folders)
        self.index_progress = Gtk.ProgressBar(show_text=True)
        self.index_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (controls, scroll, self.index_progress, self.index_info):
            page.append(widget)

    def _refresh_series(self):
        """Recalcula las series con lo que hay en el índice y las muestra, en las dos vistas."""
        self.series_reports = build_series(Library(LIBRARY_DB).series_rows()) if LIBRARY_DB.exists() else []
        self._show_series()
        self._shelf_reload()

    def _show_series(self, *_args):
        self._series_gen += 1
        while (row := self.series_list.get_first_child()) is not None:
            self.series_list.remove(row)
        needle = self.series_search.get_text().strip().lower()
        # en el orden de SERIES_FILTERS: todas, completas, incompletas, sin total indicado y sin todos sus metadatos
        keep = (lambda r: True, lambda r: r.status_key == "complete" and not any(r.gaps.values()),
                lambda r: bool(r.missing), lambda r: r.count is None,
                lambda r: r.tagged < r.files)[self.series_filter.get_selected()]
        shown = [r for r in self.series_reports if keep(r) and needle in r.name.lower()]
        for report in shown[:SERIES_SHOWN]:
            self.series_list.append(self._series_card(report))
        incomplete = sum(1 for r in self.series_reports if r.missing)
        self.series_info.set_text(
            _("{series_reports_count} serie(s) reconocidas, {incomplete} con huecos").format(series_reports_count=len(self.series_reports), incomplete=incomplete)
            + (_(" · se muestran las primeras {SERIES_SHOWN} de {shown_count}: afina el filtro").format(SERIES_SHOWN=SERIES_SHOWN, shown_count=len(shown)) if len(shown) > SERIES_SHOWN
               else _(" · {shown_count} en la lista").format(shown_count=len(shown)))
            + _(". Una carpeta suelta sin metadatos ni nombre normalizado no cuenta como serie.")
            if self.series_reports else
            _("Todavía no hay series: indexa la colección y escribe metadatos o normaliza los nombres de las carpetas."))

    def _series_card(self, report):
        """Una ficha por serie (portada + resumen + qué le falta catalogar), no una línea suelta: con el
        desglose de metadatos no cabría legible en una sola frase."""
        card = Gtk.Box(spacing=12, margin_top=4, margin_bottom=4, margin_start=4, margin_end=4,
                       css_classes=["series-card"])
        holder = Gtk.Box(width_request=SERIES_COVER[0], height_request=SERIES_COVER[1],
                         valign=Gtk.Align.START, css_classes=["cv-issue-cover"])
        card.append(holder)
        if report.cover:
            self._series_load_cover(holder, report.cover)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        header = Gtk.Box(spacing=8)
        name = Gtk.Label(xalign=0, wrap=True, hexpand=True, max_width_chars=60, tooltip_text=report.folder)
        name.set_markup(f"<b>{GLib.markup_escape_text(report.name)}</b>")
        header.append(name)
        open_folder = icon_button(("folder-open-symbolic",), _("Abrir carpeta"), valign=Gtk.Align.CENTER)
        open_folder.connect("clicked", lambda _b, f=report.folder: Gtk.FileLauncher.new(
            Gio.File.new_for_path(f)).launch(None, None, lambda *_args: None))
        header.append(open_folder)
        body.append(header)
        body.append(self._series_summary(report))
        gaps = self._series_gaps_table(report)
        if gaps is not None:
            body.append(gaps)
        card.append(body)
        return card

    @staticmethod
    def _series_summary(report) -> Gtk.Label:
        parts = [_("{owned} de {total}").format(owned=len(report.owned), total=report.count) if report.count else
                 _("{report_owned_count} números (total sin indicar)").format(report_owned_count=len(report.owned))]
        if report.mixed:
            parts.append(_("varias series en la carpeta (números repetidos): sin comprobar"))
        if report.starts_at:
            parts.append(_("empieza en el {report_starts_at}").format(report_starts_at=report.starts_at))
        if report.missing:
            parts.append(_("faltan ") + ranges(report.missing))
        if report.sparse:
            parts.append(_("números sueltos: no se buscan huecos sin el total"))
        if report.strays:
            parts.append(_("fuera de la serie: ") + ranges(report.strays) + _(" (¿de otra serie?)"))
        if report.duplicated and not report.mixed:
            parts.append(_("repetidos: ") + ranges(report.duplicated))
        if report.other:
            parts.append(_("{report_other} sin número entero").format(report_other=report.other))
        parts.append(_("metadatos {report_tagged}/{report_files}").format(report_tagged=report.tagged, report_files=report.files))
        if report.category:
            parts.append(report.category)
        # max_width_chars: sin él, con wrap=True, un resumen largo (huecos, repetidos, sueltos...) pide para sí
        # todo el ancho de una sola línea sin partir; eso desborda la ficha e inclina el resto de su contenido
        # (y el de las fichas vecinas en la misma lista) según cuánto tenga cada serie que contar
        label = Gtk.Label(label=" · ".join(parts), xalign=0, wrap=True, hexpand=True, max_width_chars=60)
        # letra pequeña siempre («label.dim-label» en constants.py): «warning»/«success» solo tiñen, si se pusieran
        # en vez de «dim-label» (en vez de además) la frase pasaba a letra normal en cuanto había algo que avisar
        label.add_css_class("dim-label")
        # «completa» (status_key) es solo la numeración: en verde además hace falta no tener ningún hueco de
        # metadatos (si no, quedaría una frase en verde justo encima de la tabla de «Metadatos que faltan»)
        complete = report.status_key == "complete" and not any(report.gaps.values())
        if complete:
            label.add_css_class("success")
        elif report.status_key == "incomplete":
            label.add_css_class("warning")
        return label

    @staticmethod
    def _series_gaps_table(report):
        """Qué metadatos (de `CHECKED_FIELDS`) le faltan y a cuántos de sus archivos, uno por fila: desglosado de
        verdad, no apretado en la misma frase que el resto (issue de «solo veo una lista, no el desglose»). Con los
        números de serie que sean, para no tener que abrir archivo a archivo cuál es (issue #63)."""
        fields = [field for field in CHECKED_FIELDS if report.gaps[field]]
        if not fields:
            return None
        table = MetaTable(Gtk.Grid(valign=Gtk.Align.START, halign=Gtk.Align.START, css_classes=["meta-table"]))
        table.head(meta_cell(_("Metadatos que faltan"), "meta-heading"))
        for field in fields:
            value = _("{count}/{total}").format(count=report.gaps[field], total=report.files)
            parts = []
            if numbers := sorted(report.gap_numbers.get(field, [])):
                parts.append(_("nº {numbers}").format(numbers=ranges(numbers)))
            if annual := sorted(report.annual_gap_numbers.get(field, [])):
                # un Annual puede compartir número con la grapa regular: aparte, para no confundirlos
                # (issue #63: parecía que a la grapa normal le faltaba, cuando era el Annual)
                parts.append(_("Annual nº {numbers}").format(numbers=ranges(annual)))
            if extra := sorted(report.extra_gap_numbers.get(field, [])):
                parts.append(_("Extra nº {numbers}").format(numbers=ranges(extra)))
            if parts:
                value += " (" + "; ".join(parts) + ")"
            table.full_row(meta_cell(CHECKED_LABELS[field], "meta-key"), meta_cell(value, "meta-value"))
        return table.grid

    def _series_load_cover(self, holder, path: str):
        """Portada fija (sin zoom, a diferencia de la estantería visual): se cachea a `CACHE_COVER` (la misma
        caché que usa la estantería) y aquí solo se recorta al tamaño pequeño de la ficha."""
        gen = self._series_gen

        def run():
            image = cached_thumbnail(COMIC_THUMBS, path, 0, CACHE_COVER, cover_image)
            data = _cover_bytes(image, SERIES_COVER) if image is not None else None
            later(self._series_put_cover, gen, holder, data)
        Thread(target=run, daemon=True).start()

    def _series_put_cover(self, gen: int, holder, data: bytes | None):
        if gen != self._series_gen or holder.get_parent() is None or data is None:
            return
        picture = Gtk.Picture(paintable=_texture_from_bytes(data), content_fit=Gtk.ContentFit.COVER,
                             can_shrink=True, width_request=SERIES_COVER[0], height_request=SERIES_COVER[1])
        fixed = Gtk.Fixed()
        fixed.put(picture, 0, 0)
        holder.append(fixed)

    def _refresh_library(self):
        while (row := self.folders.get_first_child()) is not None:
            self.folders.remove(row)
        for folder in self.settings.folders:
            line = Gtk.Box(spacing=8, margin_top=4, margin_bottom=4, margin_start=6, margin_end=6)
            line.append(Gtk.Label(label=folder, xalign=0, hexpand=True))
            remove = icon_button(("list-remove-symbolic",), _("Quitar"))
            remove.connect("clicked", lambda _b, f=folder: self._remove_folder(f))
            line.append(remove)
            self.folders.append(line)
        total = Library(LIBRARY_DB).count() if LIBRARY_DB.exists() else 0
        self.index_info.set_text(_("{total} portada(s) indexada(s). Las carpetas se recorren con subcarpetas; los archivos ya indexados no se releen.").format(total=total))
        self._refresh_series()

    def _add_folder(self, _button):
        Gtk.FileDialog(title=_("Carpeta de cómics")).select_folder(self, None, self._folder_chosen)

    def _folder_chosen(self, dialog, result):
        try:
            folder = dialog.select_folder_finish(result).get_path()
        except GLib.Error:
            return
        if folder not in self.settings.folders:
            self.settings.folders.append(folder)
            self.settings.save()
            self._refresh_library()

    def _remove_folder(self, folder):
        if self.indexing:   # el índice está en uso: SQLite bloquearía el borrado
            self.index_info.set_text(_("Espera a que termine la indexación (o cancélala) para quitar carpetas."))
            return
        self.settings.folders.remove(folder)
        self.settings.save()
        if LIBRARY_DB.exists():
            Library(LIBRARY_DB).forget_folder(Path(folder))
        self._refresh_library()

    def _toggle_index(self, _button):
        if self.indexing:
            self.cancel.set()
            return
        if not self.settings.folders:
            self.index_info.set_text(_("Añade primero alguna carpeta."))
            return
        self.cancel.clear()
        self.indexing = True
        set_icon_button(self.index_button, STOP_ICON, _("Cancelar"))
        self.quick_index_button.set_icon_name(pick_icon(*STOP_ICON))
        self.quick_index_button.set_tooltip_text(_("Cancelar"))
        self.quick_index_info.set_visible(False)
        self.quick_index_progress.set_fraction(0)
        self.quick_index_progress.set_text("")
        self.quick_index_progress.set_visible(True)
        Thread(target=self._index, args=([Path(f) for f in self.settings.folders],), daemon=True).start()

    def _index(self, folders):
        def progress(done, total):
            later(self.index_progress.set_fraction, done / total)
            later(self.index_progress.set_text, f"{done}/{total}")
            later(self.quick_index_progress.set_fraction, done / total)
            later(self.quick_index_progress.set_text, f"{done}/{total}")
        stats = None
        try:
            stats = Library(LIBRARY_DB).index(folders, progress, self.cancel)
            message = (_("Nuevas: {stats_indexed} · sin cambios: {stats_unchanged} · ilegibles: {stats_failed} · eliminadas: {stats_removed} · metadatos leídos en archivos ya indexados: {stats_refreshed}").format(stats_indexed=stats.indexed, stats_unchanged=stats.unchanged, stats_failed=stats.failed, stats_removed=stats.removed, stats_refreshed=stats.refreshed))
            if stats.protected:
                message += _("\nProtegidos con contraseña: {count} (no se pueden leer).").format(count=stats.protected)
            if stats.failed_files:
                shown = stats.failed_files[:5]
                more = _(" (y {stats_failed} más)").format(stats_failed=stats.failed - len(shown)) if stats.failed > len(shown) else ""
                message += (_("\nIlegibles: ") + ", ".join(f"{Path(f).name} ({reason})" for f, reason in shown)
                            + more)
            if stats.unavailable:
                message += (_("\nSin acceso o vacías (su índice se conserva): ")
                            + ", ".join(stats.unavailable))
        except Exception as error:  # noqa: BLE001
            message = _("Error al indexar: {error}").format(error=error)
        later(self._index_done, stats, message)

    def _index_done(self, stats, message: str):
        self.indexing = False
        set_icon_button(self.index_button, INDEX_ICON, _("Indexar / actualizar"))
        self.quick_index_button.set_icon_name(pick_icon(*INDEX_ICON))
        self.quick_index_button.set_tooltip_text(_("Indexar / actualizar"))
        self.quick_index_progress.set_visible(False)
        while (child := self.quick_index_info.get_first_child()) is not None:
            self.quick_index_info.remove(child)
        dismiss = Gtk.Button(icon_name=pick_icon("window-close-symbolic"), css_classes=["flat"],
                             halign=Gtk.Align.END, tooltip_text=_("Cerrar este resumen"))
        dismiss.connect("clicked", lambda _button: self.quick_index_info.set_visible(False))
        self.quick_index_info.append(dismiss)
        self.quick_index_info.append(self._index_summary(stats) if stats is not None else
                                     Gtk.Label(xalign=0, wrap=True, label=message, css_classes=["dim-label"]))
        self.quick_index_info.set_visible(True)
        self._refresh_library()
        self.index_info.set_text(self.index_info.get_text() + "\n" + message)

    @staticmethod
    def _index_summary(stats):
        """El resultado de indexar en una tabla, no en un párrafo seguido: de un vistazo, no leyendo frase a
        frase (issue #63)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        table = MetaTable(Gtk.Grid(valign=Gtk.Align.START, halign=Gtk.Align.START, css_classes=["meta-table"]))
        for label, value in ((_("Nuevas"), stats.indexed), (_("Sin cambios"), stats.unchanged),
                            (_("Ilegibles"), stats.failed), (_("Eliminadas"), stats.removed),
                            (_("Metadatos releídos"), stats.refreshed)):
            table.full_row(meta_cell(label, "meta-key"), meta_cell(str(value), "meta-value"))
        box.append(table.grid)
        if stats.protected:
            box.append(Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"], label=_(
                "Protegidos con contraseña: {count} (no se pueden leer).").format(count=stats.protected)))
        if stats.failed_files:
            shown = stats.failed_files[:5]
            more = _(" (y {count} más)").format(count=stats.failed - len(shown)) if stats.failed > len(shown) else ""
            box.append(Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"], label=_("Ilegibles: ") + ", ".join(
                f"{Path(f).name} ({reason})" for f, reason in shown) + more))
        if stats.unavailable:
            box.append(Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"],
                                 label=_("Sin acceso o vacías (su índice se conserva): ")
                                 + ", ".join(stats.unavailable)))
        return box

    # ---- Ajustes -----------------------------------------------------------------------
