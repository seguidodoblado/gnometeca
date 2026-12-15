"""Constantes de la interfaz."""
from ..comicinfo import CATEGORIES
from ..i18n import _
from ..settings import Settings

COMICVINE_API_URL = "https://comicvine.gamespot.com/api/"
GCD_DOWNLOAD_URL = "https://www.comics.org/download/"
GCD_SITE = "https://www.comics.org/"
GCD_LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/deed.es"
COMICVINE_HOST, GCD_HOST = "comicvine.gamespot.com", "www.comics.org"
FALLBACK_ICON = "applications-internet-symbolic"
MAX_ALTERNATIVES = 30   # fichas que se ofrecen de una serie cuyo número no se encuentra
# ComicVine solo pagina el índice de una serie ordenando el número como texto: los bajos («2», «3»…) no llegan
# hasta pasar todos los que empiezan por «1». Por eso se piden las páginas seguidas sin esperar a que pulses
# «Cargar más», con este tope por si una serie (o una franquicia mal elegida) tuviera un número desorbitado
MAX_SERIES_AUTOLOAD = 1000
SERIES_FILTERS = [_("Incompletas"), _("Todas"), _("Sin todos sus metadatos"), _("Sin total indicado")]
SERIES_SHOWN = 300
PAGE_MAX_SIDE = 1600   # las páginas se reducen a esto para mostrarlas: un escaneo enorme no bloquea la ventana
PAGES_CACHED = 8
VIEWER_MAX_SIDE = 3200   # lado máximo de la página en la ventana grande (letra pequeña legible sin agotar la memoria)
AUTHOR = "Jose Antonio Seguido Doblado"
AUTHOR_EMAIL = "jose.antonio.seguido@gmail.com"
REPO_URL = "https://github.com/seguidodoblado/gnometeca"
INDEX_ICON = ("view-refresh-symbolic", "emblem-synchronizing-symbolic")
STOP_ICON = ("process-stop-symbolic", "window-close-symbolic")
DEFAULT_PATTERN = Settings.pattern
WINDOW_HEIGHT = 820
COVER_WIDTH = 440
META_MAX_HEIGHT = 520   # alto máximo del panel del ComicInfo.xml; si hay más campos, se desplaza
WINDOW_WIDTH = 1500   # ancho por defecto: los siete botones de arriba caben en una línea
PREVIEW_WIDTH = 520
ASSISTANT_ICONS = ("gnometeca-uatu-symbolic", "dialog-question-symbolic")
HANDBOOK_ICONS = ("gnometeca-handbook-symbolic", "accessories-dictionary-symbolic")   # dibujo propio, no arte de Marvel
CHARACTER_ICONS = ("system-users-symbolic", "avatar-default-symbolic")
RPG_ICONS = ("gnometeca-rpg-symbolic", "applications-games-symbolic")   # un dado de diez caras, dibujo propio
WORKSHOP_ICONS = ("gnometeca-workshop-symbolic", "applications-engineering-symbolic")   # una llave, dibujo propio
LABEL_ICONS = ("gnometeca-label-symbolic", "tag-symbolic")   # una etiqueta, dibujo propio: el rótulo de un libro, no «editar»
TRANSLATE_ICONS = ("gnometeca-translate-symbolic", "preferences-desktop-locale-symbolic")   # «文A», dibujo propio
# Un icono simbólico propio por Categoría (estantería visual), en el orden de `CATEGORIES`; el usuario puede
# sustituirlo con su propio logotipo en CATEGORY_LOGOS (ver ui/shelfview.py)
CATEGORY_ICONS = dict(zip(CATEGORIES, (
    ("gnometeca-category-series-symbolic", "view-list-symbolic"),
    ("gnometeca-category-creators-symbolic", "text-editor-symbolic"),
    ("gnometeca-category-omnibus-symbolic", "starred-symbolic"),
    ("gnometeca-category-crossover-symbolic", "emblem-shared-symbolic"),
    ("gnometeca-category-oneshot-symbolic", "text-x-generic-symbolic"),
    ("gnometeca-category-multiverse-symbolic", "network-wireless-symbolic"),
    ("gnometeca-category-extras-symbolic", "folder-documents-symbolic"),
), strict=True))
OPENCODE_SITE = "https://opencode.ai"
ASSISTANT_WIDTH = 760   # caben las tablas de las respuestas
MIN_PANEL_WIDTH = 420   # lo mínimo que se le deja al panel derecho si la pantalla no da para más
PANEL_MARGIN = 8   # entre el separador y lo que enseña el panel derecho
CENTER_MIN_WIDTH = 280   # lo que el centro conserva al ensanchar los paneles: aplastado del todo, GTK y el controlador gráfico fallan
PANEL_FRAME = 40   # lo que ocupan el separador y los márgenes junto al panel derecho (~27 px), con holgura
# Fuente de cada resultado -> (web de la que se toma el icono, clase CSS de su color)
SOURCE_STYLES = {"GCD": (GCD_HOST, "source-gcd"), "Universo Marvel": ("fichas.universomarvel.com", "source-marvel"),
                 "Tebeosfera": ("www.tebeosfera.com", "source-tebeosfera"),
                 "ComicVine": (COMICVINE_HOST, "source-comicvine"),
                "Wikipedia": ("es.wikipedia.org", "source-wikipedia")}
# Un color por nivel del juego de rol, de frío a cálido hasta «Sobrenatural»; más allá, dos familias de tonos que van de
# claro a oscuro: los rosas de Shift (X, Y, Z) y, más fuertes, los morados de Class (1000, 3000, 5000).
# De aquí salen las celdas de las tablas y las franjas del gráfico. El segundo valor: si el texto encima va en blanco
# el primero («Nulo», Shift 0) y el último («Beyond»), por debajo y por encima del resto de la escala (issue #45
# revisado)
RANK_PALETTE = (("#cfd8dc", False),
                ("#90a4ae", False), ("#64b5f6", False), ("#4dd0c4", False), ("#81c784", False), ("#c5e066", False),
                ("#ffe14d", False), ("#ffbd45", False), ("#fb8c00", False), ("#e64a19", True), ("#b71c1c", True),
                ("#f48fb1", False), ("#d81b60", True), ("#880e4f", True),
                ("#b39ddb", False), ("#7e57c2", True), ("#4527a0", True),
                ("#12071f", True))
CSS = b"""
label.dim-label { font-size: 0.85em; }
/* GTK sin libadwaita (lo que usa esta app) no colorea success/warning de serie, solo error: hace falta decirlo
   aqui; mismo verde/ambar que field-new/field-changed, mas abajo */
label.success { color: #26a269; }
label.warning { color: #e5a50a; }
.source-chip { color: white; font-weight: bold; font-size: 0.85em; border-radius: 9px; padding: 1px 9px; }
.source-gcd { background-color: #7e57c2; }
.source-marvel { background-color: #d32f2f; }
.source-tebeosfera { background-color: #ef6c00; }
.source-comicvine { background-color: #2e7d32; }
.source-wikipedia { background-color: #455a64; }
.side-paned > separator { min-width: 6px; background-image: none; background-color: alpha(currentColor, 0.18);
                          border-radius: 3px; }   /* donde se arrastra para ensanchar: que se vea */
.side-paned > separator:hover { background-color: @theme_selected_bg_color; }
.sources-web { border: 2px dashed alpha(currentColor, 0.35); border-radius: 11px; padding: 3px; }
.sources-local { border: 2px solid @theme_selected_bg_color; border-radius: 11px; padding: 3px;
                 background-color: alpha(@theme_selected_bg_color, 0.08); }
/* la fuente que se esta viendo, rellena: que se note mas que el marco de su grupo */
.sources-web button:checked, .sources-local button:checked {
    background-image: none; background-color: @theme_selected_bg_color; color: @theme_selected_fg_color; }
/* fondo claro: un logotipo negro no se ve en el tema oscuro */
.publisher-logo { background-color: rgba(255, 255, 255, 0.85); border-radius: 4px; padding: 2px 4px; }
.settings-block { border: 1px solid alpha(currentColor, 0.22); border-radius: 8px; padding: 12px; }
/* aire entre la lupa de los buscadores y lo que se escribe */
entry.search > text { margin-left: 8px; }
.meta-title { font-size: 0.8em; font-weight: bold; text-transform: uppercase; letter-spacing: 1px; opacity: 0.6; }
.meta-table { border: 1px solid alpha(currentColor, 0.22); border-radius: 8px; }
.meta-cell { padding: 4px 9px; border-top: 1px solid alpha(currentColor, 0.14); }
.meta-edit, .meta-edit text { background-color: alpha(currentColor, 0.06); }
.meta-edit:focus-within { outline: 2px solid alpha(currentColor, 0.5); outline-offset: -2px; }
.tab-seen:not(:checked) label { opacity: 0.55; text-decoration: underline; }
.uatu-preview { border: 1px solid alpha(currentColor, 0.22); border-radius: 8px; }
.originals flowboxchild { padding: 0; }   /* sin el margen del tema, que los descuadraba */
.meta-first { border-top-style: none; }
.meta-heading { font-weight: bold; }
/* niveles del juego de rol, de frio a calido; con las dos clases para que no los tape el fondo de .meta-key */
.meta-cell.rank-key { font-size: 0.85em; }
.rank-scope { font-size: 0.85em; }
.element-text { font-style: italic; }
.other-form { opacity: 0.65; }
.summary-link { padding: 0; min-height: 0; font-weight: normal; }
.power-summary { border: 2px solid @theme_selected_bg_color; border-radius: 10px; padding: 8px;
                 background-color: alpha(@theme_selected_bg_color, 0.08); }
.power-summary .meta-table { font-size: 0.78em; background-color: @theme_base_color; }
.power-summary .meta-cell { padding: 1px 6px; }
.power-summary .meta-cell.meta-value > .summary-link { padding: 0; }
.form-marked > button, button.tipo-marked {
   background-color: alpha(@theme_selected_bg_color, 0.55); }
button.tipo-marked { border: 1.5px solid rgba(0, 0, 0, 0.6); }
button.tipo-unmarked { opacity: 0.35; }
/* icono y texto corto, nunca solo el icono (issue #45): una pildora, no un circulo */
button.tipo-chip { border-radius: 999px; padding: 2px 8px; }
button.tipo-chip.tipo-mini { padding: 1px 6px; min-height: 0; }
label.tipo-chip-label { font-size: 0.72em; font-weight: bold; }
.other-character { font-size: 0.9em; padding: 4px 14px; border-radius: 999px;
                   border: 1px solid alpha(currentColor, 0.22); }
.rank-caption { font-size: 0.78em; opacity: 0.6; }
.meta-head { background-color: alpha(currentColor, 0.12); }
.meta-key { background-color: alpha(currentColor, 0.06); font-size: 0.9em; font-weight: bold; }
.char-name { font-size: 1.45em; font-weight: bold; }
.char-text { line-height: 1.35; }
.char-notice { font-size: 0.85em; padding: 8px 10px; border-radius: 6px; background-color: alpha(currentColor, 0.08); }
.field-caption { font-size: 0.85em; opacity: 0.75; }
.field-new { outline: 2px solid #26a269; outline-offset: -1px; }
.field-changed { outline: 2px solid #e5a50a; outline-offset: -1px; }
.uatu-chat, .uatu-chat > viewport { background: transparent; }
.uatu-mine { background-color: alpha(currentColor, 0.12); border-radius: 10px; padding: 6px 10px; }
.uatu-tool { font-size: 0.85em; opacity: 0.7; }
.uatu-permission { border: 1px solid alpha(currentColor, 0.35); border-radius: 8px; padding: 10px; }
.uatu-table { border-top: 1px solid alpha(currentColor, 0.3); }
.uatu-cell { padding: 4px 10px; border-bottom: 1px solid alpha(currentColor, 0.18); }
.uatu-head { font-weight: bold; background-color: alpha(currentColor, 0.1); }
.uatu-command { font-family: monospace; font-size: 0.9em; }
.publisher-badge { background-color: alpha(currentColor, 0.12); border-radius: 9px; padding: 1px 9px; font-size: 0.85em; }
.handbook-flag { min-width: 36px; font-size: 1.25em; padding-top: 2px; padding-bottom: 2px; }
.handbook-flag:not(:checked) label { opacity: 0.4; }
.handbook-edit { border-radius: 999px; min-width: 34px; min-height: 34px; padding: 0; }
.shelf-number { min-width: 0; padding: 2px 0; }
.ficha-used { background-color: alpha(#33a852, 0.13); border: 1px solid alpha(#33a852, 0.55); border-radius: 8px;
              padding: 7px 8px 7px 12px; }
.ficha-used-check { background-color: #2e8b47; color: white; border-radius: 999px; min-width: 22px; min-height: 22px;
                    font-weight: bold; }
.ficha-used-hint { font-size: 0.85em; opacity: 0.7; }
button.workshop-open { min-width: 56px; min-height: 56px; padding: 0; background: #1c6fd1; color: white; }
button.workshop-open:hover { background: #3584e4; }
button.portrait-open { padding: 0; }
.cv-powers > flowboxchild { padding: 0; }
.quick-boosts label { font-size: 0.82em; }
.quick-boosts switch { transform: scale(0.72); margin: -3px -7px; }
.power-chip { border-radius: 999px; padding: 3px 11px; font-size: 0.92em; }
.power-family { font-size: 0.78em; font-weight: bold; text-transform: uppercase; letter-spacing: 1px; opacity: 0.75; }
.family-body .power-chip { background-color: alpha(#e66100, 0.2); border: 1px solid alpha(#e66100, 0.65); }
.family-body .power-family { border-left: 3px solid #e66100; padding-left: 7px; }
.family-mind .power-chip { background-color: alpha(#9141ac, 0.2); border: 1px solid alpha(#9141ac, 0.65); }
.family-mind .power-family { border-left: 3px solid #9141ac; padding-left: 7px; }
.family-energy .power-chip { background-color: alpha(#e5a50a, 0.2); border: 1px solid alpha(#e5a50a, 0.65); }
.family-energy .power-family { border-left: 3px solid #e5a50a; padding-left: 7px; }
.family-mystic .power-chip { background-color: alpha(#3584e4, 0.2); border: 1px solid alpha(#3584e4, 0.65); }
.family-mystic .power-family { border-left: 3px solid #3584e4; padding-left: 7px; }
.family-movement .power-chip { background-color: alpha(#2ec27e, 0.2); border: 1px solid alpha(#2ec27e, 0.65); }
.family-movement .power-family { border-left: 3px solid #2ec27e; padding-left: 7px; }
.family-combat .power-chip { background-color: alpha(#e01b24, 0.2); border: 1px solid alpha(#e01b24, 0.65); }
.family-combat .power-family { border-left: 3px solid #e01b24; padding-left: 7px; }
.family-gear .power-chip { background-color: alpha(#986a44, 0.2); border: 1px solid alpha(#986a44, 0.65); }
.family-gear .power-family { border-left: 3px solid #986a44; padding-left: 7px; }
.family-other .power-chip { background-color: alpha(#9a9996, 0.2); border: 1px solid alpha(#9a9996, 0.65); }
.family-other .power-family { border-left: 3px solid #9a9996; padding-left: 7px; }
.versions > flowboxchild { padding: 0; }
button.version-chip { padding: 1px 8px; min-height: 24px; font-size: 0.85em; }
button.version-chip:checked { background: @theme_selected_bg_color; color: @theme_selected_fg_color; }
.taller-bad { color: #e5a50a; }
.taller-good { color: #33d17a; }
entry.taller-wrong { outline: 2px solid #e01b24; }
.taller-es, .taller-es text { background-color: alpha(#33d17a, 0.09); }
.taller-row-bad { color: #e5a50a; font-size: 0.8em; }
.taller-done { color: #33d17a; }
row.taller-folded { padding: 0; min-height: 0; }
.taller-rename, .taller-undo { padding: 0 4px; min-height: 22px; min-width: 22px; }
.taller-rename { opacity: 0; }
row:hover .taller-rename, row:selected .taller-rename, .taller-rename:focus-visible { opacity: 1; }
.taller-block { border: 1px solid alpha(currentColor, 0.2); border-radius: 6px; padding: 6px; }
button.media-card { padding: 5px; border: 1px solid alpha(currentColor, 0.22); border-radius: 8px; background: none; }
button.media-card:hover { background: alpha(currentColor, 0.07); }
.cv-issue-cover { transition: transform 150ms ease-out; }
.cv-issue-cover:hover { transform: scale(1.08); }
.cv-issue-link { padding: 0; margin: 0; min-width: 0; min-height: 0; }
.shelf-flag { font-size: 2.2em; }
.shelf-logo { border-radius: 999px; background-color: alpha(currentColor, 0.08); }
.lens-circle { border-radius: 999px; box-shadow: 0 0 0 2px alpha(currentColor, 0.6); }
.map-dark { filter: invert(1) hue-rotate(180deg); }
.shelf-map-flag { background-color: alpha(currentColor, 0.08); border-radius: 999px; padding: 6px;
                  font-size: 5em; }
/* los paises de Europa van muy juntos en el mapa: con el tamano grande de arriba se taparian entre si */
.shelf-map-flag-compact { background-color: alpha(currentColor, 0.08); border-radius: 999px; padding: 4px;
                          font-size: 2.2em; }
.shelf-map-pin-undo { filter: invert(1) hue-rotate(180deg); }
/* la ficha de una serie en la pestana Lista: con su propio marco, para que el desglose de que metadatos
   faltan quepa legible y no en la misma frase apretada que el resto */
.series-card { border: 1px solid alpha(currentColor, 0.22); border-radius: 8px; padding: 10px; }
/* el hueco de un numero que falta en la estanteria (nivel de numeros): a rayas, como .sources-web, para que
   se note a simple vista que es un marcador y no una portada */
.shelf-missing { border: 2px dashed alpha(currentColor, 0.35); border-radius: 6px; }
"""
# con las dos clases, para que no los tape el fondo de .meta-key
CSS += "".join(f".meta-cell.rank-{level} {{ background-color: {color}; color: {'white' if light else 'black'}; }}\n"
               for level, (color, light) in enumerate(RANK_PALETTE, 1)).encode()
# el marco de la tarjeta de un poder u objeto (y el de su manifestación), del color de su nivel: se ve de un vistazo
# sin tener que leer la cifra
CSS += b".element-card { padding-left: 10px; }\n"
CSS += "".join(f".element-card.rank-{level} {{ border-left: 4px solid {color}; }}\n"
               for level, (color, _light) in enumerate(RANK_PALETTE, 1)).encode()
# la misma franja de color, pero junto al rótulo de un pliegue: se ve el nivel aunque esté plegado
CSS += b".rank-stripe { min-width: 4px; min-height: 14px; border-radius: 2px; }\n"
CSS += "".join(f".rank-stripe.rank-{level} {{ background-color: {color}; }}\n"
               for level, (color, _light) in enumerate(RANK_PALETTE, 1)).encode()
# el título de un poder u objeto, todo él del color de su nivel (reaprovecha .meta-cell.rank-N: mismo fondo y texto)
CSS += b".block-title { padding: 4px 8px; border-radius: 6px; }\n"
# el pliegue de un poder, sin su triángulo de GTK: con o sin manifestaciones, el título empieza en el mismo sitio
CSS += (b"expander.power-fold > title > arrow { min-width: 0; min-height: 0; margin: 0; padding: 0; opacity: 0; "
        b"-gtk-icon-size: 0; }\n"
        b"expander.power-fold > title { padding-left: 0; margin-left: 0; }\n")
# en el resumen, el propio chip con el número de manifestaciones pliega y despliega: sin triángulo, discreto
CSS += b"button.count-badge { background-color: alpha(currentColor, 0.12); border-radius: 999px; min-height: 0; " \
       b"min-width: 0; padding: 0 7px; font-size: 0.8em; font-weight: bold; }\n"
CSS += b"button.count-badge:checked { background-color: alpha(currentColor, 0.26); }\n"
# su chip de nivel, visible aunque esté plegado: un poco más oscuro que el título para distinguirse de él
CSS += b".title-chip { background-color: alpha(black, 0.18); border-radius: 999px; padding: 1px 9px; " \
       b"font-weight: bold; font-size: 0.85em; }\n"
# los escalones de un nivel del Manual: apagados, y pintados hasta el suyo con los mismos colores
CSS += b".rung { background-color: alpha(currentColor, 0.14); border-radius: 2px; }\n"
CSS += b".ladder-info > button { min-height: 20px; min-width: 20px; padding: 0 2px; }\n"
CSS += b"button.rung { min-height: 18px; min-width: 8px; padding: 0; }\n"
CSS += "".join(f".rung.rank-{level} {{ background-color: {color}; }}\n"
               for level, (color, _light) in enumerate(RANK_PALETTE, 1)).encode()
CSS += (b".rung.rung-variant { background-image: repeating-linear-gradient(45deg, #e5a50a 0px, #e5a50a 3px, "
        b"transparent 3px, transparent 6px); }\n"
        b".rung.rung-unknown { background-image: repeating-linear-gradient(45deg, alpha(currentColor, 0.45) 0px, "
        b"alpha(currentColor, 0.45) 3px, transparent 3px, transparent 6px); }\n")
CSS += b".rung.rung-here { box-shadow: 0 0 0 1px currentColor; }\n"
RESTORE_VARIABLE = "GNOMETECA_RESTORE"   # estado que pasa el proceso que se reinicia por el tema
LIVE_DELAY_MS = 300   # pausa al teclear antes de buscar en GCD
