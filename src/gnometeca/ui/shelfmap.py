"""El mapa de Tipo de la estantería visual: un OpenStreetMap real (libshumate), no una cuadrícula de banderas.

Mismo patrón que el mapa de Grepleo (`ui/map_page.py` en ese proyecto): tiles de OpenStreetMap, sin geocodificación
(las coordenadas de cada zona/franquicia/país son fijas y solo orientativas, no una ubicación real de nada) e
invertidos en tema oscuro (`.map-dark` / `.shelf-map-pin-undo`, el mismo truco de filtro CSS).

Al pulsar una zona (Americano/Europeo/Japonés) el mapa hace zoom sobre ella; para Americano aparece un pin por
franquicia y para Europeo uno por país, y al pulsar uno de esos se hace un último zoom, más cerca, antes de avisar
(`on_pick`) y pasar a Categoría. Japonés no tiene nivel propio: su zoom de entrada ya es el de salida.
"""
from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

try:   # el mapa es opcional: sin el paquete, se avisa de qué instalar (ver `map_available`)
    gi.require_version("Shumate", "1.0")
    from gi.repository import Shumate
except (ValueError, ImportError):
    Shumate = None

from .. import shelf as shelfmod
from ..i18n import _, ngettext

TILES = ("openstreetmap", "OpenStreetMap", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")   # sin clave
LICENSE = "© OpenStreetMap contributors"
OSM_HOST = "www.openstreetmap.org"
LICENSE_URI = f"https://{OSM_HOST}/copyright"

WORLD_VIEW = (20.0, 10.0, 3)   # (latitud, longitud, zoom) de partida: se ven las tres zonas a la vez.
# Con zoom 2 el mundo entero (2^2 = 4 tiles, 1024px) es más estrecho que la ventana, y el mapa repite los
# continentes para rellenar el ancho que sobra; con zoom 3 (2^3 = 8 tiles, 2048px) ya no sobra ese hueco.
ZONE_ZOOM = 4
LEAF_ZOOM = 6
ZONE_MS = 650      # duración del zoom de entrada a una zona (o, en Japonés, de salida hacia Categoría)
LEAF_MS = 450      # duración del último zoom, más cerca, antes de pasar a Categoría

# Coordenadas orientativas, no geocodificadas: para Japonés es real (no tiene nivel propio); las de Franquicia y
# País reparten los puntos por el mapa de forma legible, sin pretender ser la sede de nadie.
ZONES = {"Americano": (39.5, -98.35), "Europeo": (50.0, 10.0), "Japonés": (36.5, 138.0)}
FRANCHISE_POINTS = {"Marvel": (40.71, -74.0), "DC": (34.05, -118.24), "Crossovers": (39.83, -98.58),
                   "Otras USA": (41.88, -87.63)}
COUNTRY_POINTS = {"Francia": (46.6, 1.9), "Bélgica": (50.5, 4.5), "España": (40.0, -3.7), "Italia": (42.5, 12.5),
                  "Reino Unido": (54.0, -2.0), "Alemania": (51.0, 10.0), "Otros países": (50.0, 20.0)}
ZONE_FLAGS = {"Americano": "🇺🇸", "Europeo": "🇪🇺", "Japonés": "🇯🇵"}
COUNTRY_FLAGS = {"Francia": "🇫🇷", "Bélgica": "🇧🇪", "España": "🇪🇸", "Italia": "🇮🇹", "Reino Unido": "🇬🇧",
                 "Alemania": "🇩🇪", "Otros países": "🏳️"}


def map_available() -> bool:
    return Shumate is not None


class ShelfMap(Gtk.Box):
    """`on_pick(kind, subgroup)` se llama al elegir una hoja: Japonés (sin franquicia/país), una franquicia de
    Americano o un país de Europeo. `show_zones` la deja en su estado de partida (las tres zonas)."""

    def __init__(self, on_pick: Callable[[str, str | None], None], dark: bool = False,
                franchise_icon: Callable[[str], tuple[Gtk.Widget, str | None]] | None = None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, vexpand=True, hexpand=True)
        self._on_pick, self.dark, self._franchise_icon = on_pick, dark, franchise_icon
        self._pins: list[Gtk.Widget] = []
        self._rows: list = []
        identifier, name, url = TILES
        source = Shumate.RasterRenderer.new_full_from_url(identifier, name, LICENSE, LICENSE_URI, 0, 19, 256,
                                                           Shumate.MapProjection.MERCATOR, url)
        self.map = Shumate.SimpleMap(vexpand=True, hexpand=True)
        self.map.set_map_source(source)
        if dark:   # las imágenes de OpenStreetMap solo son claras: en el tema oscuro se invierten
            self.map.get_map().add_css_class("map-dark")
        self._layer = Shumate.MarkerLayer.new(self.map.get_viewport())
        self.map.add_overlay_layer(self._layer)
        overlay = Gtk.Overlay()
        overlay.set_child(self.map)
        # para volver de los pines de Franquicia/País al mapa de Tipo: no hay otra forma de salir de una zona
        # (el zoom del mapa es continuo, no da pie a saber «hasta dónde» alejarse cuenta como volver)
        self._back_button = Gtk.Button(label=_("← Volver al mapa"), css_classes=["osd"], visible=False,
                                       halign=Gtk.Align.START, valign=Gtk.Align.START,
                                       margin_start=8, margin_top=8)
        self._back_button.connect("clicked", lambda _b: self.show_zones(self._rows))
        overlay.add_overlay(self._back_button)
        self.append(overlay)
        note = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"], label=(
            "© OpenStreetMap contributors · " + LICENSE_URI))
        self.append(note)

    def show_zones(self, rows: list) -> None:
        """El mapa en su estado de partida: una zona por Tipo que tenga cómics."""
        self._rows = rows
        self._back_button.set_visible(False)
        counts = {group.name: group.count for group in shelfmod.type_counts(rows) if group.name}
        self._set_pins({kind: coords for kind, coords in ZONES.items() if kind in counts}, ZONE_FLAGS,
                       lambda kind: self._enter_zone(rows, kind), counts)
        lat, lon, zoom = WORLD_VIEW
        self.map.get_map().go_to_full(lat, lon, zoom)

    def _enter_zone(self, rows: list, kind: str) -> None:
        if kind != "Japonés":   # Japonés no se queda en los pines: pasa de largo a Categoría, no hace falta volver
            self._back_button.set_visible(True)
        lat, lon = ZONES[kind]
        self.map.get_map().go_to_full_with_duration(lat, lon, ZONE_ZOOM, ZONE_MS)
        GLib.timeout_add(ZONE_MS, lambda: self._zone_entered(rows, kind) or False)

    def _zone_entered(self, rows: list, kind: str) -> None:
        if kind == "Japonés":   # sin nivel propio: el zoom de entrada ya es el de salida
            self._on_pick(kind, None)
            return
        points = FRANCHISE_POINTS if kind == "Americano" else COUNTRY_POINTS
        flags = COUNTRY_FLAGS if kind == "Europeo" else {}
        icon_for = self._franchise_icon if kind == "Americano" else None
        counts = {group.name: group.count for group in shelfmod.subgroup_counts(rows, kind)}
        # los países de Europa están muy juntos (al revés que las zonas o las franquicias de EEUU, bien
        # repartidas): grandes del todo se taparían entre sí, así que aquí van más comedidos
        self._set_pins({name: coords for name, coords in points.items() if name in counts}, flags,
                       lambda name: self._leaf(kind, name, points[name]), counts, icon_for,
                       compact=kind == "Europeo")

    def _leaf(self, kind: str, subgroup: str, coords: tuple[float, float]) -> None:
        lat, lon = coords
        self.map.get_map().go_to_full_with_duration(lat, lon, LEAF_ZOOM, LEAF_MS)
        GLib.timeout_add(LEAF_MS, lambda: self._on_pick(kind, subgroup) or False)

    def _set_pins(self, points: dict, flags: dict, pick: Callable[[str], None], counts: dict,
                 icon_for: Callable[[str], tuple[Gtk.Widget, str | None]] | None = None,
                 compact: bool = False) -> None:
        self._layer.remove_all()
        self._pins = []
        flag_class = "shelf-map-flag-compact" if compact else "shelf-map-flag"
        for name, (lat, lon) in points.items():
            count = counts.get(name, 0)
            # sin texto: solo bandera o logotipo, en grande (el nombre va en el tooltip, con el recuento)
            tooltip = ngettext("{name}: {count} cómic", "{name}: {count} cómics", count).format(name=name, count=count)
            if icon_for is not None:   # franquicias (Americano): su logotipo, si lo hay
                icon, hint = icon_for(name)
                if hint:
                    tooltip += "\n" + hint
                widget = icon
                widget.set_tooltip_text(tooltip)
            else:
                widget = Gtk.Label(label=flags.get(name, name), tooltip_text=tooltip, css_classes=[flag_class])
            if self.dark:
                widget.add_css_class("shelf-map-pin-undo")   # el mapa está invertido: se invierte otra vez el pin
            click = Gtk.GestureClick()
            click.connect("released", lambda *_args, n=name: pick(n))
            widget.add_controller(click)
            marker = Shumate.Marker(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            marker.set_location(lat, lon)
            marker.set_child(widget)
            self._layer.add_marker(marker)
            self._pins.append(widget)
