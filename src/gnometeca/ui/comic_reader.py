"""Lector de cómics con carrusel, miniaturas y progreso por archivo.

La navegación horizontal usa Adw.Carousel. Este módulo se carga solo al abrir un cómic para que las otras pantallas
puedan seguir arrancando aunque el lector no se use.
"""
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread

import gi
from PIL import Image

gi.require_version("Adw", "1")
from gi.repository import Adw

from .. import pagelayout
from ..comicinfo import MetadataError, read_info
from ..covers import read_page, thumbnail_bytes
from ..i18n import _
from ..settings import _xdg
from .pageviewer import ARROW, FixedImage, PagesArea
from .widgets import Gdk, GLib, Gtk, later, pick_icon

PROGRESS_FILE = _xdg("XDG_DATA_HOME", ".local/share") / "reader-progress.json"
MAX_IMAGE_SIDE = 2200
THUMB_SIDE = 100
THUMB_WORKERS = 4      # con cómics de cientos de páginas, un hilo por miniatura a la vez se dispara
PRELOAD_GROUPS = 1     # pliegos ya decodificados a cada lado del actual, antes y después
LENS_SIDE = 360        # lo que mide el recuadro de la lupa en pantalla
LENS_ZOOM = 3.0        # cuánto más cerca se ve con la lupa que en la página

# modo: (icono, texto del tooltip). "zoom-fit-width/height-symbolic" no existen en los temas de iconos habituales
# (los tres caerían en el mismo icono de "ajustar a la página"): para el ancho y el alto se usan dos propios.
FIT_MODES = (
    ("page", "zoom-fit-best-symbolic", "Ajustar a la página"),
    ("width", "gnometeca-fit-width-symbolic", "Ajustar al ancho"),
    ("height", "gnometeca-fit-height-symbolic", "Ajustar al alto"),
    ("actual", "zoom-original-symbolic", "Tamaño real"),
)


def _progress() -> dict:
    try:
        value = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


class ComicReader(Gtk.Window):
    """Ventana de lectura. Solo las páginas visibles se decodifican a tamaño completo."""

    def __init__(self, parent, comic: Path, pages: list[str], first: int, room: tuple[int, int]):
        # Sin transient_for: una ventana adjunta a otra pierde el botón de maximizar en GNOME.
        # El lector se lee a ratos largos y necesita comportarse como una ventana normal.
        super().__init__(title=comic.name, application=parent.get_application(),
                         default_width=room[0], default_height=room[1])
        self.comic, self.pages, self.room = comic, pages, room
        self.rotations: dict[int, int] = {}
        self.info = {}
        self.manga = False
        self.double = False
        self.fit_mode = "page"
        self.index = min(_progress().get(str(comic.resolve()), first), len(pages) - 1)
        self._request = 0
        self._textures = {}
        self._requested: set[int] = set()   # páginas cuya decodificación ya se ha pedido (no repetir el hilo)
        self._slots: dict[int, Gtk.Box] = {}      # el hueco estable de cada página en su pliego
        self._pictures: dict[int, Gtk.Widget] = {}   # qué hay puesto ahora dentro (cambia con el modo de ajuste)
        self._spread_counts: dict[int, int] = {}
        self._source_images = {}
        self._thumb_rows = []
        self._lenses: list[Gtk.Picture] = []
        self._scrollers: list[Gtk.ScrolledWindow] = []   # uno por pliego: para subir/bajar con las flechas

        self.carousel = Adw.Carousel(hexpand=True, vexpand=True, allow_mouse_drag=True, interactive=True)
        self.carousel.connect("page-changed", self._page_changed)
        self.scroll_area = PagesArea()
        self.scroll_loaded = False
        self._scroll_indices: list[int] = []   # a qué página de `self.pages` corresponde cada una de `scroll_area.pages`
        self.scroll_area.get_vadjustment().connect("value-changed", self._scroll_changed)
        self.mode_stack = Gtk.Stack(hexpand=True, vexpand=True)
        self.mode_stack.add_named(self.carousel, "pages")
        self.mode_stack.add_named(self._build_scroll_lens(), "scroll")
        self.thumb_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, width_request=132)
        self.thumb_list.connect("row-activated", lambda _list, row: self.go(row.index))
        thumb_scroll = Gtk.ScrolledWindow(child=self.thumb_list, vexpand=True, width_request=144)
        self.thumb_scroll = thumb_scroll
        self.thumb_scroll.set_visible(False)

        self.page_label = Gtk.Label(xalign=0, hexpand=True)
        previous = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Página anterior"))
        following = Gtk.Button(icon_name="go-next-symbolic", tooltip_text=_("Página siguiente"))
        previous.connect("clicked", lambda *_: self._retreat())
        following.connect("clicked", lambda *_: self._advance())
        self.previous, self.following = previous, following

        thumbs = Gtk.ToggleButton(icon_name="view-list-symbolic", tooltip_text=_("Mostrar miniaturas"))
        thumbs.connect("toggled", lambda button: self.thumb_scroll.set_visible(button.get_active()))
        self.double_button = Gtk.ToggleButton(icon_name="view-dual-symbolic", tooltip_text=_("Doble página"))
        self.double_button.connect("toggled", self._toggle_double)
        self.mode_button = Gtk.ToggleButton(icon_name="view-continuous-symbolic",
                                            tooltip_text=_("Alternar página a página y scroll continuo"))
        self.mode_button.connect("toggled", self._toggle_mode)
        rotate = Gtk.Button(icon_name="object-rotate-right-symbolic", tooltip_text=_("Rotar página"))
        rotate.connect("clicked", lambda *_: self._rotate())
        self.fullscreen_button = Gtk.ToggleButton(icon_name="view-fullscreen-symbolic",
                                                  tooltip_text=_("Pantalla completa (F11)"))
        self.fullscreen_button.connect("toggled", self._toggle_fullscreen)
        # 漫画: así se escribe «manga», para no mezclar idiomas con el resto de la barra
        self.manga_button = Gtk.ToggleButton(label="漫画", tooltip_text=_("Lectura de derecha a izquierda (manga)"))
        self.manga_button.connect("toggled", lambda button: self._set_manga(button.get_active()))
        self.lens_button = Gtk.ToggleButton(icon_name="zoom-in-symbolic", tooltip_text=_("Lupa"))
        self.lens_button.connect("toggled", self._toggle_lens)

        fit_box = Gtk.Box(css_classes=["linked"])
        first_fit = None
        for mode, icon, tip in FIT_MODES:
            button = Gtk.ToggleButton(icon_name=pick_icon(icon), tooltip_text=_(tip), active=mode == "page")
            if first_fit is None:
                first_fit = button
            else:
                button.set_group(first_fit)
            button.connect("clicked", lambda _b, m=mode: self._set_fit_mode(m))
            fit_box.append(button)

        self.bar = Gtk.Box(spacing=6, margin_top=6, margin_bottom=6, margin_start=8, margin_end=8)
        for item in (thumbs, previous, self.page_label, following, rotate, self.double_button, self.mode_button,
                     self.manga_button, fit_box, self.lens_button, self.fullscreen_button):
            self.bar.append(item)
        content = Gtk.Box(spacing=0, hexpand=True, vexpand=True)
        content.append(self.thumb_scroll)
        content.append(self.mode_stack)
        self.bar_separator = Gtk.Separator()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(content)
        box.append(self.bar_separator)
        box.append(self.bar)
        self.set_child(box)
        # en fase de captura: si no, con una página que desborda (ancho/alto/real), el ScrolledWindow del pliego se
        # queda con las flechas para su propio scroll antes de que lleguen aquí (igual que en pageviewer.py).
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        self.connect("close-request", self._save_progress)

        Thread(target=self._read_info, daemon=True).start()
        self._build_thumbnails()
        self._show_page(self.index)
        self._save_progress()

    def _build_scroll_lens(self) -> Gtk.Overlay:
        """El scroll continuo también necesita su propia lupa: a diferencia del carrusel, aquí todas las páginas
        están en una sola área que se desplaza, así que basta con un overlay en vez de uno por pliego."""
        picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN)
        self.scroll_lens = Gtk.Box(width_request=LENS_SIDE, height_request=LENS_SIDE, css_classes=["lens-circle"],
                                   visible=False)
        self.scroll_lens.set_overflow(Gtk.Overflow.HIDDEN)
        self.scroll_lens.append(picture)
        fixed = Gtk.Fixed()
        fixed.set_can_target(False)
        self.scroll_lens.set_can_target(False)
        fixed.put(self.scroll_lens, 0, 0)
        overlay = Gtk.Overlay(child=self.scroll_area)
        overlay.add_overlay(fixed)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._scroll_lens_move, overlay, fixed, self.scroll_lens, picture)
        motion.connect("leave", lambda _c: self.scroll_lens.set_visible(False))
        overlay.add_controller(motion)
        return overlay

    def _read_info(self):
        try:
            info = read_info(self.comic)
        except MetadataError:
            info = {}
        later(self._info_ready, info)

    def _info_ready(self, info):
        self.info = info
        manga = str(info.get("Manga", "")).casefold() in {"yesandrighttoleft", "righttoleft"}
        self.manga_button.set_active(manga)

    def _build_thumbnails(self):
        for index, name in enumerate(self.pages):
            row = Gtk.ListBoxRow()
            picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN,
                                  width_request=84, height_request=110)
            picture.set_tooltip_text(name)
            caption = Gtk.Label(label=str(index + 1), xalign=0)
            line = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=4, margin_bottom=4,
                           margin_start=6, margin_end=6)
            line.append(picture)
            line.append(caption)
            row.set_child(line)
            row.index, row.picture = index, picture
            self.thumb_list.append(row)
            self._thumb_rows.append(row)
        Thread(target=self._read_thumbs, daemon=True).start()

    def _read_thumbs(self):
        # un pool acotado: un hilo por miniatura a la vez se dispara con cómics de cientos de páginas
        with ThreadPoolExecutor(THUMB_WORKERS) as pool:
            for index, data in pool.map(self._read_thumb, range(len(self.pages))):
                if data:
                    later(self._thumb_ready, index, data)

    def _read_thumb(self, index):
        data = read_page(self.comic, self.pages[index])
        return index, (thumbnail_bytes(data, THUMB_SIDE) if data else None)

    def _thumb_ready(self, index, data):
        try:
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            self._thumb_rows[index].picture.set_paintable(texture)
        except (GLib.Error, IndexError):
            pass

    def _display_order(self):
        return list(range(len(self.pages)))

    def _group_index(self, index):
        order = self._display_order()
        pos = order.index(index)
        return pos // (2 if self.double else 1)

    def _group_pages(self, group):
        order = self._display_order()
        size = 2 if self.double else 1
        pages = order[group * size:(group + 1) * size]
        return list(reversed(pages)) if self.manga and self.double else pages

    def _rebuild(self):
        while self.carousel.get_n_pages():
            self.carousel.remove(self.carousel.get_nth_page(0))
        self._lenses = []
        self._slots = {}
        self._pictures = {}
        self._spread_counts = {}
        self._scrollers = []
        self._requested = set()
        group_count = (len(self.pages) + (1 if self.double else 0)) // (2 if self.double else 1)
        self._group_count = max(1, group_count)
        for group in range(self._group_count):
            spread = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                             hexpand=True, vexpand=True)
            group_pages = self._group_pages(group)
            for index in group_pages:
                # un hueco estable por página: lo que hay dentro cambia según el modo de ajuste, sin mover el hueco
                slot = Gtk.Box(hexpand=True, vexpand=True)
                spread.append(slot)
                self._slots[index] = slot
                self._spread_counts[index] = len(group_pages)
            scroller = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
            overlay = Gtk.Overlay(child=spread)
            scroller.set_child(overlay)
            fixed = Gtk.Fixed()
            lens_picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN)
            lens = Gtk.Box(width_request=LENS_SIDE, height_request=LENS_SIDE, css_classes=["lens-circle"],
                           visible=False)
            lens.set_overflow(Gtk.Overflow.HIDDEN)   # recorta la imagen al círculo
            lens.append(lens_picture)
            fixed.set_can_target(False)
            lens.set_can_target(False)
            fixed.put(lens, 0, 0)
            overlay.add_overlay(fixed)
            self._lenses.append(lens)
            motion = Gtk.EventControllerMotion()
            motion.connect("motion", self._lens_move, group_pages, overlay, fixed, lens, lens_picture)
            motion.connect("leave", lambda _controller, target=lens: target.set_visible(False))
            overlay.add_controller(motion)
            self._scrollers.append(scroller)
            self.carousel.append(scroller)
        self.carousel.scroll_to(self.carousel.get_nth_page(self._group_index(self.index)), False)
        self._update_bar()
        self._preload(self._group_index(self.index))

    def _preload(self, center_group):
        """Decodifica a tamaño completo solo el pliego actual y los contiguos: con cómics de cientos de páginas,
        hacerlo con todas de golpe al abrir es lo que colgaba o reventaba el lector."""
        start = max(0, center_group - PRELOAD_GROUPS)
        end = min(self._group_count, center_group + PRELOAD_GROUPS + 1)
        for group in range(start, end):
            for index in self._group_pages(group):
                slot = self._slots.get(index)
                if slot is not None:
                    self._load_image(index, slot)

    def _load_image(self, index, slot):
        if index in self._textures:
            self._place_image(index, slot, self._textures[index])
            return
        if index in self._requested:
            return
        self._requested.add(index)
        self._request += 1
        request = self._request
        Thread(target=self._read_image, args=(index, slot, request), daemon=True).start()

    def _read_image(self, index, slot, request):
        data = read_page(self.comic, self.pages[index])
        later(self._image_ready, index, slot, request, data)

    def _image_ready(self, index, slot, request, data):
        if data is None:
            return
        try:
            self._source_images[index] = data
            data = thumbnail_bytes(data, MAX_IMAGE_SIDE)
            if data is None:
                return
            turns = self.rotations.get(index, 0) % 4
            if turns:
                with Image.open(io.BytesIO(data)) as source:
                    result = source.rotate(-90 * turns, expand=True)
                    buffer = io.BytesIO()
                    result.save(buffer, "PNG")
                data = buffer.getvalue()
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            self._textures[index] = texture
            self._place_image(index, slot, texture)
        except (GLib.Error, OSError, ValueError):
            pass

    def _place_image(self, index, slot, texture):
        """Pone en el hueco el widget que toca según el modo de ajuste: a la página (se encoge solo, sin más) o
        a un tamaño exacto (ancho, alto o real) que puede no caber: entonces el ScrolledWindow deja desplazarse."""
        while (child := slot.get_first_child()) is not None:
            slot.remove(child)
        if self.fit_mode == "page":
            picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN, hexpand=True, vexpand=True)
            picture.set_paintable(texture)
            slot.append(picture)
            self._pictures[index] = picture
            return
        image_w, image_h = texture.get_width(), texture.get_height()
        if image_w <= 0 or image_h <= 0:
            return
        room_w = self.carousel.get_width() or self.room[0]
        room_h = self.carousel.get_height() or self.room[1]
        count = self._spread_counts.get(index, 1)
        if self.fit_mode == "width":
            zoom = max(1, room_w // count) / image_w
        elif self.fit_mode == "height":
            zoom = max(1, room_h) / image_h
        else:   # tamaño real
            zoom = 1.0
        fixed_image = FixedImage(texture)
        fixed_image.set_valign(Gtk.Align.CENTER)
        fixed_image.show_at(zoom)
        slot.append(fixed_image)
        self._pictures[index] = fixed_image

    def _refresh_fit(self):
        for index, slot in self._slots.items():
            texture = self._textures.get(index)
            if texture is not None:
                self._place_image(index, slot, texture)

    def _set_fit_mode(self, mode):
        self.fit_mode = mode
        self._refresh_fit()
        if self.scroll_loaded:
            self._apply_scroll_fit()

    def _apply_scroll_fit(self):
        """El mismo modo de ajuste, pero para el scroll continuo: un único zoom para todas las páginas apiladas."""
        area = self.scroll_area
        if not area.pages:
            return
        current = min(self.index, len(area.pages) - 1)
        room_w = area.get_width() or self.room[0]
        room_h = area.get_height() or self.room[1]
        if self.fit_mode == "page":
            zoom = pagelayout.whole_page(area.sizes[current], (max(1, room_w - 24), room_h))
        elif self.fit_mode == "width":
            zoom = pagelayout.fit_width(area.sizes, max(1, room_w - 24))
        elif self.fit_mode == "height":
            zoom = pagelayout.clamp(room_h / area.sizes[current][1])
        else:   # tamaño real
            zoom = 1.0
        area.set_zoom(zoom)

    def _toggle_lens(self, button):
        active = button.get_active()
        # con la lupa, el puntero real estorba: se esconde y la lupa hace de cursor
        self.carousel.set_cursor_from_name("none" if active else None)
        self.scroll_area.set_cursor_from_name("none" if active else "grab")
        if not active:
            for lens in self._lenses:
                lens.set_visible(False)
            self.scroll_lens.set_visible(False)

    def _scroll_source(self, index):
        """Los datos sin reducir de una página del scroll continuo, leídos solo la primera vez que la lupa pasa
        por ella: guardar los de todo el cómic de golpe sería demasiada memoria con cómics largos."""
        if index not in self._source_images:
            data = read_page(self.comic, self.pages[index])
            if data:
                self._source_images[index] = data
        return self._source_images.get(index)

    def _lens_move(self, _controller, x, y, group_pages, overlay, fixed, lens, lens_picture):
        if not self.lens_button.get_active():
            return
        pairs = ((index, self._pictures[index]) for index in group_pages if index in self._pictures)
        self._apply_lens(x, y, pairs, overlay, fixed, lens, lens_picture, self._source_images.get)

    def _scroll_lens_move(self, _controller, x, y, overlay, fixed, lens, lens_picture):
        if not self.lens_button.get_active():
            return
        pairs = zip(self._scroll_indices, self.scroll_area.pages)
        # el scroll continuo no aplica la rotación a lo que se ve (issue aparte): la lupa tampoco la aplica
        self._apply_lens(x, y, pairs, overlay, fixed, lens, lens_picture, self._scroll_source, rotate=False)

    def _apply_lens(self, x, y, pairs, overlay, fixed, lens, lens_picture, source, rotate=True):
        for index, widget in pairs:
            found, bounds = widget.compute_bounds(overlay)
            data = source(index)
            if not found or bounds is None or data is None:
                continue
            left, top = bounds.get_x(), bounds.get_y()
            width, height = bounds.get_width(), bounds.get_height()
            if not (left <= x <= left + width and top <= y <= top + height):
                continue
            try:
                with Image.open(io.BytesIO(data)) as source_image:
                    source_image.load()
                    if rotate:
                        source_image = source_image.rotate(-90 * (self.rotations.get(index, 0) % 4), expand=True)
                    image_w, image_h = source_image.size
                    scale = min(width / image_w, height / image_h)
                    shown_w, shown_h = image_w * scale, image_h * scale
                    image_x, image_y = left + (width - shown_w) / 2, top + (height - shown_h) / 2
                    px = max(0.0, min(1.0, (x - image_x) / shown_w))
                    py = max(0.0, min(1.0, (y - image_y) / shown_h))
                    side = max(24, min(image_w, image_h, round(LENS_SIDE / (scale * LENS_ZOOM))))
                    cx, cy = int(px * image_w), int(py * image_h)
                    x0 = max(0, min(image_w - side, cx - side // 2))
                    y0 = max(0, min(image_h - side, cy - side // 2))
                    crop = source_image.crop((x0, y0, x0 + side, y0 + side))
                    target = io.BytesIO()
                    crop.save(target, "JPEG", quality=88)
                lens_picture.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(target.getvalue())))
                half = LENS_SIDE / 2
                fixed.move(lens, min(max(0.0, x - half), max(0.0, overlay.get_width() - LENS_SIDE)),
                           min(max(0.0, y - half), max(0.0, overlay.get_height() - LENS_SIDE)))
                lens.set_visible(True)
            except (GLib.Error, OSError, ValueError):
                lens.set_visible(False)
            return
        lens.set_visible(False)

    def _page_changed(self, _carousel, group):
        if not hasattr(self, "_group_count"):
            return
        for lens in self._lenses:   # el ratón no sale del overlay al pasar de página: la lupa se quedaba encallada
            lens.set_visible(False)
        pages = self._group_pages(int(group))
        if pages:
            # Al cambiar de pliego conserva el borde de lectura: derecha->izquierda en manga.
            self.index = pages[-1] if self.manga and self.double else pages[0]
            self._update_bar()
            self._save_progress()
        self._preload(int(group))

    def _update_bar(self):
        self.page_label.set_text(_("Página {page} de {count}").format(page=self.index + 1, count=len(self.pages)))
        self.previous.set_sensitive(self.index > 0)
        self.following.set_sensitive(self.index < len(self.pages) - 1)

    def go(self, index):
        self.index = max(0, min(index, len(self.pages) - 1))
        self.carousel.scroll_to(self.carousel.get_nth_page(self._group_index(self.index)), True)
        self._update_bar()
        self._save_progress()

    def _scroll_by(self, step):
        """Sube o baja como lo haría la rueda del ratón: dentro del pliego actual, o en el scroll continuo."""
        if self.mode_stack.get_visible_child_name() == "scroll":
            adjustment = self.scroll_area.get_vadjustment()
        else:
            group = self._group_index(self.index)
            if not 0 <= group < len(self._scrollers):
                return
            adjustment = self._scrollers[group].get_vadjustment()
        adjustment.set_value(adjustment.get_value() + step)

    def _retreat(self):
        """Hacia el principio de la lectura: en manga eso es avanzar en el array (derecha a izquierda)."""
        self.go(self.index + (2 if self.double else 1) * (1 if self.manga else -1))

    def _advance(self):
        self.go(self.index + (2 if self.double else 1) * (-1 if self.manga else 1))

    def _toggle_double(self, button):
        self.double = button.get_active()
        self._rebuild()

    def _toggle_mode(self, button):
        for lens in self._lenses:
            lens.set_visible(False)
        self.scroll_lens.set_visible(False)
        if button.get_active():
            self.mode_stack.set_visible_child_name("scroll")
            self.double_button.set_sensitive(False)
            if not self.scroll_loaded:
                Thread(target=self._read_scroll_pages, daemon=True).start()
        else:
            self.mode_stack.set_visible_child_name("pages")
            self.double_button.set_sensitive(True)

    def _read_scroll_pages(self):
        thumbs, indices = [], []
        for index, name in enumerate(self.pages):
            data = read_page(self.comic, name)
            if not data:
                continue
            thumb = thumbnail_bytes(data, MAX_IMAGE_SIDE)
            if thumb:
                thumbs.append(thumb)
                indices.append(index)
        later(self._scroll_pages_ready, thumbs, indices)

    def _scroll_pages_ready(self, images, indices):
        textures, kept = [], []
        for data, index in zip(images, indices, strict=True):
            try:
                textures.append(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
                kept.append(index)
            except GLib.Error:
                pass
        self.scroll_area.show_pages(textures)
        self._scroll_indices = kept
        self.scroll_loaded = True
        if textures:
            self.scroll_area.add_tick_callback(self._scroll_open_fitted)

    def _scroll_open_fitted(self, *_args) -> bool:
        """Como `PagesArea.open_at`, pero con el modo de ajuste elegido en vez de siempre «a la página»."""
        area = self.scroll_area
        if not area.pages:
            return False
        if area.get_width() <= 0 or area.get_height() <= 0:
            return True
        self._apply_scroll_fit()
        first = min(self.index, len(area.pages) - 1)
        area._place(0, pagelayout.origin(area.sizes, area.zoom, first, area.get_width())[1])
        return False

    def _scroll_changed(self, adjustment):
        if self.mode_stack.get_visible_child_name() != "scroll" or not self.scroll_loaded or not self.pages:
            return
        extent = max(1, adjustment.get_upper() - adjustment.get_page_size())
        self.index = min(len(self.pages) - 1, round(adjustment.get_value() / extent * (len(self.pages) - 1)))
        self._update_bar()
        self._save_progress()

    def _toggle_fullscreen(self, button):
        active = button.get_active()
        if active:
            self.fullscreen()
        else:
            self.unfullscreen()
        self.bar.set_visible(not active)
        self.bar_separator.set_visible(not active)

    def _set_manga(self, enabled):
        self.manga = enabled
        self._rebuild()

    def _rotate(self):
        self.rotations[self.index] = (self.rotations.get(self.index, 0) + 1) % 4
        self._textures.pop(self.index, None)
        self._rebuild()

    def _key(self, _controller, keyval, _code, _mods):
        if keyval in (Gdk.KEY_Left, Gdk.KEY_Page_Up):
            self._retreat()
        elif keyval in (Gdk.KEY_Right, Gdk.KEY_Page_Down, Gdk.KEY_space):
            self._advance()
        elif keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
            self._scroll_by(ARROW if keyval == Gdk.KEY_Down else -ARROW)
        elif keyval == Gdk.KEY_Home:
            self.go(0)
        elif keyval == Gdk.KEY_End:
            self.go(len(self.pages) - 1)
        elif keyval == Gdk.KEY_Escape:
            self.close()
        elif keyval == Gdk.KEY_F11:
            self.fullscreen_button.set_active(not self.fullscreen_button.get_active())
        else:
            return False
        return True

    def _save_progress(self, *_args):
        data = _progress()
        data[str(self.comic.resolve())] = self.index
        try:
            PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
            PROGRESS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass
        return False

    def _show_page(self, _index):
        self._rebuild()
