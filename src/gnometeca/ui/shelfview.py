"""La estantería visual: navegación por portadas de «Colección» en niveles (issue #51).

Tipo → (Franquicia si Americano / País si Europeo) → Categoría → Serie → números. Todo sale de lo ya indexado
(`Library.shelf_rows`) y de `shelf.py` (la lógica sin interfaz); aquí solo se dibuja. Grid plano de portadas, sin
estantería física: mismo lenguaje visual que el resto de la aplicación (galería de personajes y de cómics de
ComicVine, de donde viene también el zoom al pasar el ratón, clase `cv-issue-cover`).
"""
import io
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Thread

from PIL import Image

from .. import shelf as shelfmod
from ..collection import SeriesReport
from ..collection import shelf as series_shelf
from ..covers import cover_image
from ..i18n import _, ngettext
from ..library import Library
from ..naming import natural_key, parse_name
from ..settings import CATEGORY_LOGOS, COMIC_THUMBS, FRANCHISE_LOGOS, LIBRARY_DB
from ..thumbs import get as cached_thumbnail
from . import shelfmap
from .constants import CATEGORY_ICONS, LABEL_ICONS
from .handbook import _texture_from_bytes
from .logos import publisher_slug, user_logo
from .shelfmap import COUNTRY_FLAGS
from .widgets import Gdk, GLib, Gtk, Pango, icon_button, later, pick_icon, theme_state

CACHE_COVER = (260, 390)   # se cachea y decodifica siempre a este tamaño (el doble del nivel de zoom de partida):
                           # cambiar de nivel solo reescala la misma textura ya en memoria, sin volver a leer nada
ZOOM_LEVELS = (0.5, 0.65, 0.8, 1.0)   # fracción de CACHE_COVER que se muestra; 0.5 es el tamaño de siempre
ZOOM_DEFAULT = 0
                                      # (igual que la galería de cómics de un personaje en ComicVine)
SERIES_SHOWN = 300
NUMBERS_LIMIT = 200


@dataclass
class ShelfPosition:
    """Dónde se está en la jerarquía; «» en cualquier campo significa «Por colocar» o «todavía sin elegir»."""
    kind: str | None = None
    subgroup: str | None = None
    category: str | None = None
    series: SeriesReport | None = None


def _label_for(kind: str) -> str:
    return shelfmod.unplaced_label() if kind == shelfmod.UNPLACED else kind


def _cover_bytes(image, size: tuple[int, int]) -> bytes:
    """La portada recortada a `size` exacto (igual que se ve, por `content_fit=Gtk.ContentFit.COVER`): un
    cómic apaisado, si solo se encajara en un cuadrado como hace `_texture_bytes`, saldría más ancho que alto
    y `Gtk.Picture` pediría para sí ese ancho de más (no respeta el tamaño de `holder`, solo el de la imagen
    que recibe), descuadrando esa tarjeta en la rejilla. Recortar aquí a la medida exacta se lo evita."""
    width, height = size
    scale = max(width / image.width, height / image.height)
    scaled = image.resize((round(image.width * scale), round(image.height * scale)))
    left, top = (scaled.width - width) // 2, (scaled.height - height) // 2
    cropped = scaled.crop((left, top, left + width, top + height))
    buffer = io.BytesIO()
    cropped.convert("RGB").save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


class ShelfMixin:
    def _shelf_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True)
        self.shelf_info = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"])
        self.shelf_crumbs = Gtk.Box(spacing=4)
        self.shelf_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True)
        for widget in (self.shelf_info, self.shelf_crumbs, self.shelf_body):
            box.append(widget)
        self._shelf_all_rows: list = []
        self._shelf_pos = ShelfPosition()
        self._shelf_gen = 0
        # zoom y nombres, por nivel: la lista de series y el interior de una serie son independientes entre sí
        # (índice en ZOOM_LEVELS; se guarda entre pantallas, no entre sesiones)
        self._shelf_zoom = {"series": ZOOM_DEFAULT, "numbers": ZOOM_DEFAULT}
        self._shelf_names = {"series": True, "numbers": True}   # el nombre bajo cada portada
        self._shelf_catalog = False   # «Catalogar»: con los iconos de metadatos/normalizar/leer bajo cada portada
        self.shelf_map = None   # el widget del mapa se crea una sola vez (los tiles de OSM no se vuelven a pedir)
        # en fase de CAPTURE: si no, el ScrolledWindow de las portadas se queda el scroll para sí (desplazar la
        # lista) antes de que le llegue a este controlador, y el zoom solo cambiaba un nivel y dejaba de responder
        scroll_zoom = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll_zoom.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        scroll_zoom.connect("scroll", self._shelf_zoom_scroll)
        self.shelf_body.add_controller(scroll_zoom)
        return box

    def _shelf_reload(self):
        """Vuelve a calcular la estantería con lo que haya en el índice (llamar tras indexar)."""
        self._shelf_pos = ShelfPosition()

        def run():
            rows = shelfmod.rows_from(Library(LIBRARY_DB).shelf_rows()) if LIBRARY_DB.exists() else []
            later(self._shelf_loaded, rows)
        Thread(target=run, daemon=True).start()

    def _shelf_loaded(self, rows: list):
        self._shelf_all_rows = rows
        self._shelf_show()

    def _shelf_goto(self, position: ShelfPosition):
        self._shelf_pos = position
        self._shelf_show()

    # ---- Dibujo ----------------------------------------------------------------------------
    def _shelf_show(self):
        self._shelf_gen += 1
        while (child := self.shelf_body.get_first_child()) is not None:
            self.shelf_body.remove(child)
        self._shelf_draw_crumbs()
        rows = self._shelf_all_rows
        pos = self._shelf_pos
        # «Mapa» en el nivel de Tipo (el mapa de OpenStreetMap); «Estantería» en cuanto se baja de nivel
        self.shelf_stack_page.set_title(_("Mapa") if pos.kind is None else _("Estantería"))
        if not rows:
            self.shelf_info.set_text(_("Todavía no hay nada indexado: añade carpetas e indexa tu colección."))
            return
        self.shelf_info.set_text("")
        if pos.series is not None:
            self._shelf_show_numbers(pos.series)
        elif pos.kind is None:
            self._shelf_show_types(rows)
        elif pos.kind == shelfmod.UNPLACED:
            self._shelf_show_series(shelfmod.series_for(rows, shelfmod.UNPLACED))
        elif pos.kind != "Japonés" and pos.subgroup is None:
            self._shelf_show_subgroups(rows, pos.kind)
        elif pos.category is None:
            self._shelf_show_categories(rows, pos.kind, pos.subgroup)
        else:
            self._shelf_show_series(shelfmod.series_for(rows, pos.kind, pos.subgroup, pos.category))

    def _shelf_draw_crumbs(self):
        while (child := self.shelf_crumbs.get_first_child()) is not None:
            self.shelf_crumbs.remove(child)
        pos = self._shelf_pos
        crumbs = [(_("Colección"), ShelfPosition())]
        if pos.kind is not None:
            crumbs.append((_label_for(pos.kind), ShelfPosition(pos.kind)))
        if pos.subgroup is not None:
            crumbs.append((pos.subgroup, ShelfPosition(pos.kind, pos.subgroup)))
        if pos.category is not None:
            crumbs.append((pos.category, ShelfPosition(pos.kind, pos.subgroup, pos.category)))
        if pos.series is not None:
            crumbs.append((pos.series.name, pos))
        for index, (text, target) in enumerate(crumbs):
            if index:
                self.shelf_crumbs.append(Gtk.Label(label="›", css_classes=["dim-label"]))
            if index == len(crumbs) - 1:
                self.shelf_crumbs.append(Gtk.Label(label=text, css_classes=["heading"]))
            else:
                button = Gtk.Button(label=text, css_classes=["flat"])
                button.connect("clicked", lambda _b, t=target: self._shelf_goto(t))
                self.shelf_crumbs.append(button)

    def _shelf_level(self) -> str:
        """«numbers» dentro de una serie, «series» en cualquier lista de series: el zoom y los nombres se
        recuerdan por separado en cada uno."""
        return "numbers" if self._shelf_pos.series is not None else "series"

    def _shelf_cover_size(self) -> tuple[int, int]:
        """El tamaño de portada del nivel de zoom actual: una fracción de `CACHE_COVER`, lo único que se cachea."""
        scale = ZOOM_LEVELS[self._shelf_zoom[self._shelf_level()]]
        return (round(CACHE_COVER[0] * scale), round(CACHE_COVER[1] * scale))

    def _shelf_zoom_box(self):
        """Más/menos zoom en las portadas de esta pantalla (series o números): no vuelve a leer nada, solo
        cambia el tamaño al que se enseña la misma textura ya cacheada a `CACHE_COVER`."""
        level = self._shelf_level()
        box = Gtk.Box(spacing=4, halign=Gtk.Align.END)
        smaller = Gtk.Button(icon_name=pick_icon("zoom-out-symbolic"), css_classes=["circular", "handbook-edit"],
                             sensitive=self._shelf_zoom[level] > 0, tooltip_text=_("Portadas más pequeñas"))
        smaller.connect("clicked", lambda _b: self._shelf_zoom_change(-1))
        bigger = Gtk.Button(icon_name=pick_icon("zoom-in-symbolic"), css_classes=["circular", "handbook-edit"],
                            sensitive=self._shelf_zoom[level] < len(ZOOM_LEVELS) - 1, tooltip_text=_("Portadas más grandes"))
        bigger.connect("clicked", lambda _b: self._shelf_zoom_change(1))
        box.append(smaller)
        box.append(bigger)
        return box

    def _shelf_zoom_change(self, step: int):
        level = self._shelf_level()
        self._shelf_zoom[level] = max(0, min(len(ZOOM_LEVELS) - 1, self._shelf_zoom[level] + step))
        self._shelf_show()

    def _shelf_zoom_scroll(self, controller, _dx, dy):
        """Mayúsculas + rueda del ratón cambia el zoom de las portadas en vez de desplazar la vista (como
        Ctrl+rueda en un navegador); sin Mayúsculas, la rueda sigue haciendo scroll normal."""
        if not controller.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK:
            return False
        self._shelf_zoom_change(1 if dy < 0 else -1)   # rueda hacia arriba (dy<0) = acercar, como en un navegador
        return True

    def _shelf_catalog_switch(self):
        """«Catalogar»: apagado (por defecto), rejilla compacta como la galería de cómics de un personaje en
        ComicVine; encendido, con metadatos/normalizar/leer bajo cada portada."""
        box = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        box.append(Gtk.Label(label=_("Catalogar")))
        switch = Gtk.Switch(active=self._shelf_catalog, valign=Gtk.Align.CENTER,
                            tooltip_text=_("Metadatos, normalizar y leer bajo cada portada"))

        def toggled(widget, _property):
            self._shelf_catalog = widget.get_active()
            self._shelf_show()
        switch.connect("notify::active", toggled)
        box.append(switch)
        return box

    def _shelf_names_toggle(self):
        """Muestra u oculta el nombre de la serie (lista de series) o el número de ejemplar (números) bajo cada
        portada: el mismo icono de etiqueta que en otras partes de la aplicación. Se recuerda por separado en
        cada nivel (ver `_shelf_level`)."""
        level = self._shelf_level()
        button = Gtk.ToggleButton(icon_name=pick_icon(*LABEL_ICONS), active=self._shelf_names[level],
                                  css_classes=["circular", "handbook-edit"],
                                  tooltip_text=_("Mostrar el nombre bajo cada portada"))

        def toggled(widget):
            self._shelf_names[level] = widget.get_active()
            self._shelf_show()
        button.connect("toggled", toggled)
        return button

    @staticmethod
    def _shelf_flow(columns: int = 6, roomy: bool = False, center: bool = False):
        """Igual que `_cat_flow` (galería de ComicVine): compacta, sin huecos de sobra entre portadas. `roomy`
        (al catalogar, con herramientas bajo cada portada) deja más aire y homogeneíza las celdas. `center` es
        para rejillas de pocos botones grandes (Franquicia/País, Categoría): sin él, `FILL` las deja pegadas a la
        izquierda con todo el resto de la ventana vacío en vez de centradas. Con solo `halign=CENTER` GTK no sabe
        cuánto ancho darle y la reduce a una columna (los botones quedan centrados, pero uno debajo de otro); hay
        que fijarle un ancho explícito para `columns` celdas homogéneas y que así centre el bloque entero."""
        spacing = 10 if roomy else 4
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=columns,
                           column_spacing=spacing, row_spacing=spacing, valign=Gtk.Align.START,
                           halign=Gtk.Align.CENTER if center else Gtk.Align.FILL, homogeneous=roomy or center)
        if center:
            cell = 150   # icono grande (hasta 112px) + etiqueta en dos líneas
            flow.set_size_request(columns * cell + (columns - 1) * spacing, -1)
        return flow

    def _shelf_scrolled(self, child):
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(child)
        self.shelf_body.append(scroll)
        return scroll

    @staticmethod
    def _shelf_logo_icon(name: str, folder: Path, size: int, fallback: str,
                        symbolic_icons: tuple[str, ...] = ()) -> tuple[Gtk.Widget, str | None]:
        """El icono de una tarjeta de Franquicia o Categoría: el logotipo que haya puesto el usuario en `folder`
        (`<slug>.png`, `<slug>.jpg`…) o, si no, el icono simbólico propio de `symbolic_icons` (p.ej. las categorías,
        ver `CATEGORY_ICONS`) o, en su defecto, `fallback` (un emoji); con el aviso de dónde poner su logotipo, si
        no lo tiene, para el tooltip."""
        slug = publisher_slug(name)
        logo = user_logo((slug,), folder, fuzzy=False)
        holder = Gtk.Box(width_request=size, height_request=size, halign=Gtk.Align.CENTER,
                         valign=Gtk.Align.CENTER, css_classes=["shelf-logo"])
        holder.set_overflow(Gtk.Overflow.HIDDEN)   # recorta la imagen al círculo (GTK 4.14: no hay `overflow` en CSS)
        if logo is not None:
            # `width_request` no basta para acotarla (es un mínimo, no un máximo: `Gtk.Picture` pide para sí el
            # tamaño real de la imagen) y, fuera de un FlowBox que la fuerce a encogerse (p.ej. un pin suelto del
            # mapa), se queda con ese tamaño de más. Se reduce la imagen con Pillow antes de hacer la textura,
            # igual que las portadas (`covers.py`), para que su tamaño natural ya sea el que toca.
            with Image.open(logo) as image:
                image.thumbnail((size, size), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                image.convert("RGBA").save(buffer, "PNG")
            # CONTAIN, no COVER: un logotipo (p.ej. el rótulo apaisado de Marvel) se quiere entero, no recortado
            # para rellenar el círculo como sí conviene en la portada de un cómic
            picture = Gtk.Picture(paintable=_texture_from_bytes(buffer.getvalue()),
                                  content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True,
                                  halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            holder.append(picture)
            return holder, None
        hint = _("Para poner su logotipo, guarda «{slug}.png» en {folder}").format(slug=slug, folder=folder)
        if symbolic_icons:
            # icono vectorial del tema (recolorable con el tema claro/oscuro, sin los líos de tamaño de Gtk.Picture).
            # `halign`/`valign` a CENTER en la caja no basta para centrarlo de verdad dentro del círculo: se fuerza
            # con márgenes iguales a cada lado (la mitad del hueco entre el icono y el tamaño total del círculo).
            icon_px = round(size * 0.55)
            margin = (size - icon_px) // 2
            icon = Gtk.Image(icon_name=pick_icon(*symbolic_icons),
                             margin_start=margin, margin_end=margin, margin_top=margin, margin_bottom=margin)
            icon.set_pixel_size(icon_px)
            holder.append(icon)
            return holder, hint
        emoji = Gtk.Label(label=fallback, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_size_new(round(size * 0.55 * Pango.SCALE)))   # el tamaño sigue al del círculo
        emoji.set_attributes(attrs)
        holder.append(emoji)
        return holder, hint

    def _shelf_tile(self, icon: Gtk.Widget, label: str, count: int, target: ShelfPosition,
                    tooltip: str | None = None):
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=10, margin_bottom=10,
                         margin_start=6, margin_end=6)
        column.append(icon)
        column.append(Gtk.Label(label=label, wrap=True, justify=Gtk.Justification.CENTER, css_classes=["heading"]))
        column.append(Gtk.Label(label=ngettext("{count} cómic", "{count} cómics", count).format(count=count),
                                css_classes=["dim-label"]))
        button = Gtk.Button(child=column, css_classes=["flat"], tooltip_text=tooltip)
        button.connect("clicked", lambda _b: self._shelf_goto(target))
        return button

    def _shelf_show_types(self, rows):
        """El mapa de Tipo (OpenStreetMap real, vía libshumate); sin el paquete, solo se avisa de qué instalar."""
        if not shelfmap.map_available():
            self.shelf_body.append(Gtk.Label(xalign=0, wrap=True, label=_(
                "Para ver el mapa de Tipo instala el paquete gir1.2-shumate-1.0 "
                "(sudo apt install gir1.2-shumate-1.0) y reinicia Gnometeca.")))
            return
        if self.shelf_map is None:
            self.shelf_map = shelfmap.ShelfMap(self._shelf_map_picked, dark=theme_state["dark"],
                                               franchise_icon=lambda name: self._shelf_logo_icon(
                                                   name, FRANCHISE_LOGOS, 112, "📖"))
        self.shelf_body.append(self.shelf_map)
        self.shelf_map.show_zones(rows)
        unplaced = next((group.count for group in shelfmod.type_counts(rows) if group.name == shelfmod.UNPLACED), 0)
        if unplaced:
            button = Gtk.Button(label=_("Por colocar ({count})").format(count=unplaced), css_classes=["flat"],
                                halign=Gtk.Align.CENTER)
            button.connect("clicked", lambda _b: self._shelf_goto(ShelfPosition(kind=shelfmod.UNPLACED)))
            self.shelf_body.append(button)

    def _shelf_map_picked(self, kind: str, subgroup: str | None):
        self._shelf_goto(ShelfPosition(kind=kind, subgroup=subgroup))

    def _shelf_show_subgroups(self, rows, kind: str):
        grid = self._shelf_flow(4, center=True)
        for group in shelfmod.subgroup_counts(rows, kind):
            if kind == "Europeo":   # las banderas de país ya identifican de sobra: no hace falta logotipo
                icon, tooltip = Gtk.Label(label=COUNTRY_FLAGS.get(group.name, "🏳️"), css_classes=["shelf-flag"]), None
            else:
                icon, tooltip = self._shelf_logo_icon(group.name, FRANCHISE_LOGOS, 112, "📖")
            grid.append(self._shelf_tile(icon, group.name, group.count, ShelfPosition(kind, group.name), tooltip))
        self._shelf_scrolled(grid)

    def _shelf_show_categories(self, rows, kind: str, subgroup: str | None):
        """Botones circulares grandes: el logotipo de cada Categoría si el usuario lo ha puesto o, si no, su icono
        simbólico propio (`CATEGORY_ICONS`; son del vocabulario propio de la estantería, no editoriales reales)."""
        grid = self._shelf_flow(4, center=True)
        for group in shelfmod.category_counts(rows, kind, subgroup):
            icon, tooltip = self._shelf_logo_icon(group.name, CATEGORY_LOGOS, 112, "📚",
                                                  CATEGORY_ICONS.get(group.name, ()))
            grid.append(self._shelf_tile(icon, group.name, group.count,
                                         ShelfPosition(kind, subgroup, group.name), tooltip))
        self._shelf_scrolled(grid)

    def _shelf_show_series(self, reports: list[SeriesReport]):
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        search = Gtk.SearchEntry(placeholder_text=_("Buscar una serie…"), hexpand=True)
        letters_box = Gtk.Box(spacing=2)
        grid = self._shelf_flow(20)
        info = Gtk.Label(xalign=0, css_classes=["dim-label"])
        state = {"letter": None}
        buttons: dict = {}

        def refresh(*_args):
            while (child := grid.get_first_child()) is not None:
                grid.remove(child)
            needle = search.get_text().strip().casefold()
            letter = state["letter"]
            shown = [r for r in reports if needle in r.name.casefold()
                    and (letter is None or r.name[:1].upper() == letter)]
            for report in shown[:SERIES_SHOWN]:
                grid.append(self._shelf_series_card(report))
            info.set_text(_("{shown} de {total} serie(s)").format(shown=min(len(shown), SERIES_SHOWN),
                                                                   total=len(shown))
                          if len(shown) > SERIES_SHOWN else
                          _("{total} serie(s)").format(total=len(shown)))

        def pick_letter(letter):
            state["letter"] = letter
            for key, button in buttons.items():
                button.set_css_classes(["flat", "suggested-action"] if key == letter else ["flat"])
            refresh()

        all_button = Gtk.Button(label=_("Todas"), css_classes=["flat", "suggested-action"])
        all_button.connect("clicked", lambda _b: pick_letter(None))
        buttons[None] = all_button
        letters_box.append(all_button)
        for letter in sorted({r.name[:1].upper() for r in reports if r.name}):
            button = Gtk.Button(label=letter, css_classes=["flat"])
            button.connect("clicked", lambda _b, l=letter: pick_letter(l))
            buttons[letter] = button
            letters_box.append(button)
        search.connect("search-changed", refresh)
        top_row = Gtk.Box(spacing=8)
        top_row.append(letters_box)
        top_row.append(Gtk.Box(hexpand=True))
        top_row.append(self._shelf_names_toggle())
        top_row.append(self._shelf_zoom_box())
        container.append(top_row)
        container.append(search)
        self.shelf_body.append(container)
        self._shelf_scrolled(grid)
        self.shelf_body.append(info)
        refresh()

    def _shelf_series_card(self, report: SeriesReport):
        width, height = self._shelf_cover_size()
        holder = Gtk.Box(width_request=width, height_request=height, halign=Gtk.Align.CENTER,
                         css_classes=["cv-issue-cover"])
        item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        item.append(holder)
        if self._shelf_names[self._shelf_level()]:
            item.append(Gtk.Label(label=report.name, wrap=True, max_width_chars=16,
                                  justify=Gtk.Justification.CENTER, css_classes=["caption"]))
        button = Gtk.Button(child=item, css_classes=["flat", "cv-issue-link"], tooltip_text=report.name)
        button.connect("clicked", lambda _b, r=report: self._shelf_goto(replace(self._shelf_pos, series=r)))
        cover = report.paths[min(report.paths)] if report.paths else report.cover
        if cover:
            self._shelf_load_cover(holder, cover)
        return button

    def _shelf_show_numbers(self, report: SeriesReport):
        header = Gtk.Box(spacing=8)
        if self._shelf_catalog:   # normalizar/metadatos de carpeta son parte del modo «Catalogar», no sueltos
            header.append(self._shelf_folder_tools(report))
        header.append(Gtk.Box(hexpand=True))
        header.append(self._shelf_names_toggle())
        header.append(self._shelf_catalog_switch())
        header.append(self._shelf_zoom_box())
        self.shelf_body.append(header)
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        has_extra_sections = bool(report.annual_owned or report.extras)
        if has_extra_sections:   # con Annual/Extra aparte, el bloque normal necesita su propio rótulo
            container.append(Gtk.Label(xalign=0, label=_("Regular"), css_classes=["heading"]))
        grid = self._shelf_flow(20, roomy=self._shelf_catalog)
        if report.owned or report.missing:
            total = len(set(report.owned) | set(report.missing))
            for number in series_shelf(report, limit=max(total, NUMBERS_LIMIT)):
                grid.append(self._shelf_number_card(number, report.paths.get(number)))
        else:   # ningún archivo con número detectado (oneshot, especial…): se enseñan sus archivos tal cual
            for path in sorted(report.members, key=natural_key):
                grid.append(self._shelf_number_card(None, path))
        container.append(grid)
        if report.annual_owned:   # numeración propia: no se mezclan con los ejemplares regulares de arriba
            container.append(Gtk.Label(xalign=0, label=_("Annual"), css_classes=["heading"]))
            annuals = self._shelf_flow(20, roomy=self._shelf_catalog)
            for number in report.annual_owned:
                annuals.append(self._shelf_number_card(number, report.annual_paths.get(number)))
            container.append(annuals)
        if report.extras:   # aparte también, pero sin deduplicar por número: varias partes del mismo ejemplar
            container.append(Gtk.Label(xalign=0, label=_("Extra"), css_classes=["heading"]))
            extras = self._shelf_flow(20, roomy=self._shelf_catalog)
            for number, path in report.extras:
                extras.append(self._shelf_number_card(number, path))
            container.append(extras)
        self._shelf_scrolled(container)

    def _shelf_folder_tools(self, report: SeriesReport):
        """Normalizar y metadatos de toda la carpeta de la serie (igual que «Catalogar» en Identificar, con la
        carpeta ya puesta: no hace falta elegirla)."""
        folder = Path(report.folder)
        tools = Gtk.Box(spacing=8)
        normalize = icon_button(("folder-symbolic", "folder-open-symbolic"), _("Normalizar carpeta…"),
                                tooltip_text=_("Renombra esta carpeta-serie y numera los archivos de dentro"))
        normalize.connect("clicked", lambda _b: self._shelf_normalize_folder(folder))
        meta = icon_button(("document-properties-symbolic", "document-edit-symbolic"), _("Metadatos de carpeta…"),
                           tooltip_text=_("Escribe el ComicInfo.xml en todos los cómics de esta carpeta"))
        files = sorted((Path(p) for p in report.members), key=lambda p: natural_key(p.name))
        meta.connect("clicked", lambda _b: self._shelf_metadata_folder(folder, files))
        for widget in (normalize, meta):
            tools.append(widget)
        return tools

    def _shelf_number_card(self, number: int | None, path: str | None):
        width, height = self._shelf_cover_size()
        missing = path is None
        # «shelf-missing» (borde a rayas, ver constants.py) es el marcador del hueco: sin él, un número que
        # falta era un botón sin portada ni etiqueta, invisible en la rejilla aunque `report.missing` lo trajera
        classes = ["cv-issue-cover", "shelf-missing"] if missing else ["cv-issue-cover"]
        holder = Gtk.Box(width_request=width, height_request=height, halign=Gtk.Align.CENTER,
                         valign=Gtk.Align.CENTER, css_classes=classes)
        tooltip = Path(path).name if path else _("No lo tienes")
        # "cv-issue-link" (igual que en cvpanel) quita el relleno propio del botón: si no, cada tarjeta añade
        # unos 16px de ancho y 10px de alto de sobra, y se nota en cuántas caben por fila.
        button = Gtk.Button(child=holder, css_classes=["flat", "cv-issue-link"], halign=Gtk.Align.CENTER,
                            sensitive=not missing, tooltip_text=tooltip)
        if missing:
            if number is not None:   # el número en el propio hueco, visible aunque la rejilla sea compacta
                # «holder» es una Gtk.Box horizontal: en GTK4 ignora el halign de sus hijos en el eje principal
                # (solo lo respeta en el transversal), así que `halign=CENTER` no centraba nada. Haciendo que la
                # etiqueta ocupe toda la caja y centrando el texto por dentro (xalign/yalign) sí funciona.
                holder.append(Gtk.Label(label=str(number), hexpand=True, vexpand=True, xalign=0.5, yalign=0.5,
                                        css_classes=["dim-label"]))
        else:
            self._shelf_connect_comic_button(button, Path(path))
            self._shelf_load_cover(holder, path)
        if not self._shelf_names["numbers"] and not self._shelf_catalog:   # compacta, como en ComicVine
            return button
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, halign=Gtk.Align.CENTER)
        column.append(button)
        if self._shelf_names["numbers"]:
            label_text = _("#{number}").format(number=number) if number is not None else Path(path).stem
            column.append(Gtk.Label(label=label_text, wrap=True, max_width_chars=16,
                                    justify=Gtk.Justification.CENTER, css_classes=["caption"]))
        if self._shelf_catalog and path:
            column.append(self._shelf_number_tools(Path(path)))
        return column

    def _shelf_number_tools(self, path: Path):
        """Metadatos, normalizar nombre y leer: en fila bajo la portada, sin encogerla."""
        tools = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4, halign=Gtk.Align.CENTER)
        edit = Gtk.Button(icon_name=pick_icon("applications-utilities-symbolic", "document-edit-symbolic"),
                          css_classes=["circular", "handbook-edit"], tooltip_text=_("Editar metadatos"))
        edit.connect("clicked", lambda _b, p=path: self._shelf_edit_metadata(p))
        normalize = Gtk.Button(icon_name=pick_icon("document-edit-symbolic"),
                               css_classes=["circular", "handbook-edit"], tooltip_text=_("Normalizar nombre"))
        normalize.connect("clicked", lambda _b, p=path: self._shelf_normalize(p))
        read = Gtk.Button(icon_name=pick_icon("view-reveal-symbolic"), css_classes=["circular", "handbook-edit"],
                          tooltip_text=_("Leer este cómic"))
        read.connect("clicked", lambda _b, p=path: self._open_comic_reader(p))
        for widget in (edit, normalize, read):
            tools.append(widget)
        return tools

    def _shelf_connect_comic_button(self, button, path: Path):
        """Un clic conserva «Identificar»; dos clics abren el lector desde la estantería."""
        state = {"timer": 0}
        settings = Gtk.Settings.get_default()
        delay = settings.get_property("gtk-double-click-time") if settings is not None else 400

        def clicked(_button):
            if state["timer"]:
                GLib.source_remove(state["timer"])
                state["timer"] = 0
                self._open_comic_reader(path)
                return

            def identify():
                state["timer"] = 0
                self._load(path)
                return GLib.SOURCE_REMOVE

            state["timer"] = GLib.timeout_add(delay, identify)

        button.connect("clicked", clicked)

    def _shelf_normalize_folder(self, folder: Path):
        self.selected = None
        self._start_series_normalizer(folder)

    def _shelf_metadata_folder(self, folder: Path, files: list[Path]):
        self.selected = None
        self._start_metadata(folder, files)

    def _shelf_edit_metadata(self, path: Path):
        """Abre el diálogo de metadatos de este cómic (igual que «Editar metadatos» en Identificar, sin cambiar
        de pestaña ni depender de ninguna ficha de catálogo elegida antes)."""
        self.selected = None
        self._start_metadata(path, [path])

    def _shelf_normalize(self, path: Path):
        """Abre «Normalizar nombre» para este cómic (igual que en Identificar), con el nombre que se le adivine."""
        self.selected = None
        self._open_normalizer(path, parse_name(path.stem), False)

    def _shelf_load_cover(self, holder, path: str):
        """El archivo solo se lee y decodifica una vez, a `CACHE_COVER`: cambiar el nivel de zoom no vuelve a
        pedirlo. Pero el `Gtk.Picture` pide para sí el tamaño de la imagen que recibe, no el de `holder` (mismo
        problema que en `cvpanel._cv_thumbnails`): si siempre se le diera la textura a 260x390, una rejilla
        compacta (sin homogeneizar las celdas) le haría hueco de sobra al no caber tantas por fila. Por eso la
        textura final se reescala aquí al tamaño que pida el zoom -reescalar una imagen ya en memoria es
        barato, no vuelve a tocar el disco."""
        gen = self._shelf_gen
        size = self._shelf_cover_size()

        def run():
            image = cached_thumbnail(COMIC_THUMBS, path, 0, CACHE_COVER, cover_image)
            data = _cover_bytes(image, size) if image is not None else None
            later(self._shelf_put_cover, gen, holder, data)
        Thread(target=run, daemon=True).start()

    def _shelf_put_cover(self, gen: int, holder, data: bytes | None):
        if gen != self._shelf_gen or holder.get_parent() is None or data is None:
            return
        holder.append(Gtk.Picture(paintable=_texture_from_bytes(data), content_fit=Gtk.ContentFit.COVER,
                                  can_shrink=True))
