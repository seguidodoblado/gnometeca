"""Pestaña «Ajustes»: claves, fuentes, tema, idioma, acerca de."""
import json
import os
import sys
from pathlib import Path
from threading import Thread

from .. import __version__, assistant, personas, translate
from ..assistant import PROMPT
from ..gcd import GcdIndex, build_index
from ..i18n import _, ngettext
from ..settings import (
    ASSISTANTS_INDEX,
    GCD_DB,
    TEBEOSFERA_DB,
    UNIVERSOMARVEL_DB,
    Settings,
)
from ..tebeosfera import TebeosferaIndex
from ..tebeosfera import build_index as build_tebeosfera_index
from ..universomarvel import (
    UniversoMarvelIndex,
)
from ..universomarvel import build_index as build_marvel_index
from ..wikipedia import HOST as WIKIPEDIA_HOST
from ..wikipedia import SITE as WIKIPEDIA_SITE
from . import confirm
from .constants import (
    AUTHOR,
    AUTHOR_EMAIL,
    COMICVINE_API_URL,
    COMICVINE_HOST,
    GCD_DOWNLOAD_URL,
    GCD_HOST,
    GCD_SITE,
    GCSTAR_ICONS,
    HANDBOOK_ICONS,
    OPENCODE_SITE,
    REPO_URL,
    RESTORE_VARIABLE,
    RPG_ICONS,
    TRANSLATE_ICONS,
)
from .uatu import PREFERRED_MODEL, Backdrop
from .widgets import (
    Gio,
    GLib,
    Gtk,
    Pango,
    icon_button,
    later,
    pick_icon,
    theme_state,
)

PREVIEW_ART = (360, 420)   # la muestra del fondo, vertical como el panel


class SettingsMixin:
    def _about(self, _button):
        about = Gtk.AboutDialog(
            transient_for=self, modal=True, program_name="Gnometeca", version=__version__,
            logo_icon_name="gnometeca", authors=[f"{AUTHOR} <{AUTHOR_EMAIL}>"], copyright=f"© 2026 {AUTHOR}",
            comments=(_("Identifica y cataloga cómics, normaliza los nombres de archivos y carpetas, escribe metadatos "
                        "ComicInfo.xml y consulta fichas de personajes.") + "\n\n"
                      + _("Proyecto independiente: no está afiliado ni respaldado por el Proyecto GNOME ni por la "
                          "Fundación GNOME.")),
            website=REPO_URL, website_label=REPO_URL.removeprefix("https://"),
            license_type=Gtk.License.GPL_3_0, translator_credits=_("translator-credits"))
        about.add_credit_section(_("Datos de terceros"), [
            "Grand Comics Database (CC BY-SA 4.0) https://www.comics.org/",
            "Comic Vine https://comicvine.gamespot.com/",
            "Universo Marvel https://fichas.universomarvel.com/",
            "Tebeosfera (textos CC BY-SA 4.0) https://www.tebeosfera.com/",
            "Wikipedia en español (textos CC BY-SA 4.0) https://es.wikipedia.org/"])
        about.present()

    def _credit(self, host: str, title: str, text: str, url: str):
        """Logo, nombre, qué aporta y enlace de una de las fuentes de datos."""
        row = Gtk.Box(spacing=12)
        row.append(self._icon(host, 32))
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        heading = Gtk.Label(xalign=0)
        heading.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
        body = Gtk.Label(label=text, xalign=0, wrap=True)
        link = Gtk.LinkButton(uri=url, label=url.removeprefix("https://").rstrip("/"), halign=Gtk.Align.START)
        for widget in (heading, body, link):
            column.append(widget)
        row.append(column)
        return row

    def _settings_page(self):
        """Un menú lateral con las secciones: a la vista, solo la elegida."""
        self.settings_stack = Gtk.Stack(hexpand=True, vexpand=True)
        for name, title, parts in (
                ("general", _("General"), (self._settings_theme, self._settings_language)),
                ("sources", _("Fuentes de datos"), (self._settings_comicvine, self._settings_gcd,
                                                    self._settings_marvel, self._settings_tebeosfera,
                                                    self._settings_wikipedia, self._settings_handbook,
                                                    self._settings_rpg)),
                ("assistant", _("Asistente"), (self._settings_templates, self._settings_persona, self._settings_background,
                                          self._settings_assistant,
                                          self._settings_translation)),
                ("collection", _("Colección"), (self._settings_gcstar, self._settings_undo)),
                ("backup", _("Copias de seguridad"), (self._settings_backup,)),
                ("credits", _("Créditos"), (self._settings_credits,))):
            page = self._box(spacing=14)
            for part in parts:
                part(page)
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.set_child(page)
            self.settings_stack.add_titled(scroll, name, title)
        box = Gtk.Box()
        box.append(Gtk.StackSidebar(stack=self.settings_stack))
        box.append(self.settings_stack)
        return box

    def _block(self, page, title: str, hint: str = "", host: str = "", details: str = "", icons: tuple = ()):
        """Un recuadro con su título (y el icono de la fuente, si es de una), una línea que dice para qué es y, tras el
        botón ⓘ, la explicación completa. Devuelve la caja donde van sus controles."""
        block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["settings-block"])
        header = Gtk.Box(spacing=8)
        if host:
            header.append(self._icon(host, 24))
        elif icons:   # una fuente que no es una web
            header.append(Gtk.Image(icon_name=pick_icon(*icons), pixel_size=24))
        header.append(Gtk.Label(label=title, xalign=0, hexpand=True, wrap=True, css_classes=["heading"]))
        if details:
            header.append(self._info_button(details))
        block.append(header)
        if hint:
            block.append(Gtk.Label(label=hint, xalign=0, wrap=True, css_classes=["dim-label"]))
        page.append(block)
        return block

    @staticmethod
    def _info_button(details: str):
        """La explicación completa, tras un botón: así no ocupa la pantalla."""
        text = Gtk.Label(label=details, xalign=0, wrap=True, max_width_chars=60, margin_top=8, margin_bottom=8,
                         margin_start=8, margin_end=8)
        return Gtk.MenuButton(icon_name=pick_icon("dialog-information-symbolic"), has_frame=False,
                              popover=Gtk.Popover(child=text), tooltip_text=_("Más información"))

    def _settings_credits(self, page):
        """Cabecera de Ajustes: «Acerca de» y los créditos de las fuentes."""
        about = icon_button(("help-about-symbolic", "dialog-information-symbolic"), _("Acerca de…"),
                            halign=Gtk.Align.END, tooltip_text=_("Versión, autor, licencia y datos de terceros"))
        about.connect("clicked", self._about)
        page.append(about)
        page.append(Gtk.Label(xalign=0, wrap=True, label=(
            _("Esta aplicación se apoya en el trabajo de cinco comunidades de colaboradores, que son las que "
            "han hecho el trabajo duro:"))))
        page.append(self._credit(COMICVINE_HOST, "Comic Vine", (
            _("Enciclopedia colaborativa de cómics con una API gratuita. Aporta series, números y portadas, "
            "que la aplicación compara visualmente con la tuya; es más fuerte en ediciones americanas. De ella salen "
            "también las fichas de la pestaña ComicVine de los personajes.")),
            "https://comicvine.gamespot.com/"))
        page.append(self._credit(GCD_HOST, "Grand Comics Database (GCD)", (
            _("Base de datos abierta y colaborativa de cómics de todo el mundo, mantenida por voluntarios. "
            "De ella sale el índice de ediciones en español (España y Latinoamérica): títulos, números, "
            "editoriales y sellos. Datos con licencia CC BY-SA 4.0.")), GCD_SITE))
        page.append(self._credit("fichas.universomarvel.com", "Universo Marvel", (
            _("Catálogo, mantenido por sus autores, de las ediciones españolas de Marvel de 31 editoriales (Forum/"
            "Planeta, Panini, Vértice, Bruguera, Zinco…): fecha, precio, páginas, créditos, comentarios y el "
            "ejemplar USA original de cada número. De él salen las fichas que consultas, una a una, y los "
            "logotipos de algunas editoriales.")), "https://fichas.universomarvel.com/"))
        page.append(self._credit("www.tebeosfera.com", "Tebeosfera", (
            _("El gran catálogo de la historieta editada en España, de todas las editoriales y épocas, hecho por "
            "la Asociación Cultural Tebeosfera y sus colaboradores. De él salen las colecciones y las fichas de "
            "cada ejemplar: fecha, precio, créditos, géneros, ISBN y portada. Sus textos tienen licencia "
            "CC BY-SA 4.0 y las imágenes son de sus titulares.")), "https://www.tebeosfera.com/"))
        page.append(self._credit(WIKIPEDIA_HOST, "Wikipedia", (
            _("La enciclopedia libre, escrita por voluntarios. De su edición en español salen las fichas de "
              "personajes: datos, historia e imagen. Sus textos tienen licencia CC BY-SA 4.0 y cada imagen, la "
              "de su autor.")), WIKIPEDIA_SITE))
        book = Gtk.Box(spacing=12)
        book.append(Gtk.Image(icon_name=pick_icon(*HANDBOOK_ICONS), pixel_size=32, valign=Gtk.Align.START))
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        heading = Gtk.Label(xalign=0, wrap=True)
        heading.set_markup("<b>Official Handbook of the Marvel Universe</b>")
        column.append(heading)
        column.append(Gtk.Label(xalign=0, wrap=True, label=_(
            "Si lo añades, sus láminas y fichas salen de tu propio ejemplar: la aplicación no trae nada del libro. Su "
            "contenido es © Marvel; el icono es un dibujo de esta aplicación.")))
        book.append(column)
        page.append(book)
        program = Gtk.Box(spacing=12)
        program.append(Gtk.Image(icon_name=pick_icon(*GCSTAR_ICONS), pixel_size=32, valign=Gtk.Align.START))
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        heading = Gtk.Label(xalign=0, wrap=True)
        heading.set_markup("<b>GCstar</b>")
        column.append(heading)
        column.append(Gtk.Label(xalign=0, wrap=True, label=_(
            "El gestor de colecciones de Tian, al que puedes transferir tus cómics. Su icono, aquí en un solo color, "
            "tiene licencia GPL 2.0 o posterior.")))
        program.append(column)
        page.append(program)
        game = Gtk.Box(spacing=12)
        game.append(Gtk.Image(icon_name=pick_icon(*RPG_ICONS), pixel_size=32, valign=Gtk.Align.START))
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        heading = Gtk.Label(xalign=0, wrap=True)
        heading.set_markup("<b>Gamer's Handbook of the Marvel Universe (TSR)</b>")
        column.append(heading)
        column.append(Gtk.Label(xalign=0, wrap=True, label=_(
            "El juego de rol Marvel Super Heroes, de TSR. Si añades tus libros, sus páginas salen de tu propio "
            "ejemplar: la aplicación no trae nada de ellos. Su contenido es de sus titulares (TSR, hoy Wizards of the "
            "Coast, y Marvel); el icono es un dibujo de esta aplicación.")))
        game.append(column)
        page.append(game)

    def _settings_comicvine(self, page):
        """Clave de la API de ComicVine."""
        page = self._block(page, "Comic Vine", _("Clave de la API de ComicVine (gratuita):"), host=COMICVINE_HOST)
        self.key = Gtk.PasswordEntry(show_peek_icon=True, text=self.settings.api_key)
        save = icon_button(("document-save-symbolic",), _("Guardar"), halign=Gtk.Align.START)
        save.connect("clicked", self._save_key)
        self.key_info = Gtk.Label(xalign=0)
        for widget in (self.key, save, Gtk.LinkButton(uri=COMICVINE_API_URL, label=_("Obtener una clave"),
                                                      halign=Gtk.Align.START), self.key_info):
            page.append(widget)

    def _settings_gcd(self, page):
        """Volcado de GCD."""
        page = self._block(page, _("Grand Comics Database"), _("Ediciones en español, sin conexión: importa su volcado una vez."),
                           host=GCD_HOST,
                           details=_("Grand Comics Database (ediciones en español, sin límites ni conexión). Descarga el volcado "
            "SQLite desde comics.org (requiere cuenta gratuita), descomprímelo e impórtalo aquí una vez."))
        self.gcd_button = icon_button(("document-open-symbolic", "folder-download-symbolic"),
                                      _("Importar volcado de GCD…"), halign=Gtk.Align.START)
        self.gcd_button.connect("clicked", self._choose_gcd)
        self.gcd_info = Gtk.Label(xalign=0, wrap=True)
        attribution = Gtk.LinkButton(uri="https://www.comics.org/", halign=Gtk.Align.START,
                                     label=_("Datos de Grand Comics Database (CC BY-SA 4.0)"))
        for widget in (Gtk.LinkButton(uri=GCD_DOWNLOAD_URL, label=_("Descargar el volcado"),
                                      halign=Gtk.Align.START), self.gcd_button, self.gcd_info, attribution):
            page.append(widget)
        self._refresh_gcd()

    def _settings_theme(self, page):
        """Tema Sistema/Claro/Oscuro."""
        page = self._block(page, _("Tema"), _("Cambiarlo reinicia la aplicación."),
                           details=_("Tema: claro (iconos de color de tu tema), oscuro (iconos simbólicos) o el del sistema. Se recuerda al "
            "reiniciar; cambiarlo reinicia la aplicación conservando el cómic abierto y los campos."))
        theme_buttons = Gtk.Box(spacing=8, halign=Gtk.Align.START)
        self.theme_buttons = {}
        for dark, text, icons in ((False, _("Claro"), ("weather-clear",)), (True, _("Oscuro"), ("weather-clear-night",)),
                                   (None, _("Sistema"), ("preferences-desktop-theme",))):
            button = icon_button(icons, text)
            button.connect("clicked", lambda _b, d=dark: self._set_theme(d))
            self.theme_buttons[dark] = button
            theme_buttons.append(button)
        self.theme_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (theme_buttons, self.theme_info):
            page.append(widget)
        self._refresh_theme_info()

    def _settings_language(self, page):
        """Selector de idioma."""
        page = self._block(page, _("Idioma"), _("Cambiarlo reinicia la aplicación."),
                           details=_(
            "Idioma: el del sistema o uno fijo. Cambiarlo reinicia la aplicación conservando el cómic abierto y los campos."))
        language_buttons = Gtk.Box(spacing=8, halign=Gtk.Align.START)
        self.language_buttons = {}
        for code, text in ((None, _("Sistema")), ("es", "Español"), ("en", "English")):
            button = icon_button(("preferences-desktop-locale", "preferences-desktop-language"), text)
            button.connect("clicked", lambda _b, c=code: self._set_language(c))
            self.language_buttons[code] = button
            language_buttons.append(button)
        self.language_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (language_buttons, self.language_info):
            page.append(widget)
        self._refresh_language_info()

    def _settings_marvel(self, page):
        """Índice de Universo Marvel."""
        page = self._block(page, _("Universo Marvel"), _("Catálogo de las ediciones españolas de Marvel."),
                           host="fichas.universomarvel.com",
                           details=_("Universo Marvel (fichas.universomarvel.com): catálogo de las ediciones españolas de Marvel (Forum/"
            "Planeta, Panini, Vértice, Bruguera y otras 27 editoriales). Es una web personal, así que no se rastrea: "
            "se descarga el índice de series (una petición por editorial, espaciadas: casi un minuto) para buscar al escribir y, al elegir una serie con su número "
            "escrito, solo la ficha de ese ejemplar, una vez; queda guardada en la base local."))
        self.marvel_button = icon_button(("folder-download-symbolic", "document-save-symbolic"),
                                         _("Descargar el índice de Universo Marvel"), halign=Gtk.Align.START)
        self.marvel_button.connect("clicked", self._download_marvel)
        self.marvel_info = Gtk.Label(xalign=0, wrap=True)
        self.marvel_progress = Gtk.ProgressBar(visible=False)   # pulsa mientras se descarga el índice
        self._marvel_pulse_id = 0
        for widget in (self.marvel_button, self.marvel_progress, self.marvel_info):
            page.append(widget)
        self._refresh_marvel()

    def _settings_tebeosfera(self, page):
        """Índice de Tebeosfera."""
        page = self._block(page, _("Tebeosfera"), _("La historieta editada en España, de todas las editoriales."),
                           host="www.tebeosfera.com",
                           details=_("Tebeosfera (www.tebeosfera.com): el catálogo de la historieta editada en España, de todas las editoriales "
            "(Panini, ECC, Norma, Planeta, Zinco, Forum, Vértice…). Es el proyecto de una asociación cultural, así "
            "que no se rastrea: el índice sale de sus sitemaps públicos (unas 13 peticiones espaciadas, unos 20 "
            "segundos) para buscar al escribir y, al elegir una colección con su número escrito, solo la ficha "
            "de ese ejemplar, una vez; queda guardada en la base local. Las imágenes son de sus titulares."))
        self.tebeosfera_button = icon_button(("folder-download-symbolic", "document-save-symbolic"),
                                             _("Descargar el índice de Tebeosfera"), halign=Gtk.Align.START)
        self.tebeosfera_button.connect("clicked", self._download_tebeosfera)
        self.tebeosfera_info = Gtk.Label(xalign=0, wrap=True)
        self.tebeosfera_progress = Gtk.ProgressBar(visible=False)
        self._tebeosfera_pulse_id = 0
        for widget in (self.tebeosfera_button, self.tebeosfera_progress, self.tebeosfera_info):
            page.append(widget)
        self._refresh_tebeosfera()

    def _settings_wikipedia(self, page):
        """Wikipedia no se configura: no hay índice ni clave. Se dice cuándo se consulta y con qué licencia."""
        page = self._block(page, "Wikipedia", _("Fichas de personajes, en español. No hay nada que configurar."),
                           host=WIKIPEDIA_HOST, details=_(
            "Se consulta con su API oficial solo cuando pulsas un personaje: se envía su nombre y se descarga el "
            "artículo con su imagen, que quedan guardados un mes en la base local. Sus textos tienen licencia "
            "CC BY-SA 4.0; cada imagen tiene su autor y su licencia, enlazados en la ficha."))
        page.append(Gtk.LinkButton(uri=WIKIPEDIA_SITE, label="es.wikipedia.org", halign=Gtk.Align.START))

    def _settings_assistant(self, page):
        """Qué hace falta para tener asistente, y el mensaje que se le manda."""
        needs = self._block(page, _("Qué necesita el asistente"),
                            _("Gnometeca no trae ningún modelo: usa OpenCode, un programa libre aparte."),
                            details=_(
            "La conversación se abre en el panel de la aplicación (por Agent Client Protocol). La aplicación no ve tus "
            "claves ni tus cuentas. Qué puede hacer el asistente, qué te pregunta antes y si busca en la web lo decide "
            "la configuración de OpenCode, no Gnometeca. Sin OpenCode, el resto de la aplicación funciona igual."))
        for text in (_("1. Tener OpenCode instalado, de modo que la orden «opencode» funcione en tu terminal."),
                     _("2. Tener en OpenCode un modelo disponible, con la cuenta o la clave que pida su proveedor. "
                       "El coste y los límites de uso dependen de ese proveedor."),
                     _("3. Para identificar portadas, elegir en el panel un modelo que admita imágenes.")):
            needs.append(Gtk.Label(label=text, xalign=0, wrap=True))
        picking = Gtk.Box(spacing=8)
        picking.append(Gtk.Label(label=_("Modelo para identificar"), xalign=0, wrap=True, max_width_chars=18))
        self.identify_list = Gtk.DropDown(hexpand=True, enable_search=True,
                                          expression=Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        if hasattr(self.identify_list, "set_search_match_mode"):
            self.identify_list.set_search_match_mode(Gtk.StringFilterMatchMode.SUBSTRING)
        self.identify_list.set_tooltip_text(_("El mismo que se elige en el panel del asistente: cambia en los dos sitios"))
        self.identify_list.connect("notify::selected", self._identify_model_picked)
        self.identify_load = icon_button(("view-refresh-symbolic",), _("Cargar los modelos"))
        self.identify_load.connect("clicked", self._load_translate_models)
        picking.append(self.identify_list)
        picking.append(self.identify_load)
        needs.append(picking)
        line = Gtk.Box(spacing=8)
        self.opencode_probe = icon_button(("emblem-system-symbolic",), _("Probar"), tooltip_text=_(
            "Comprueba que OpenCode responde y cuántos modelos ofrece, sin enviar ningún mensaje al modelo"))
        self.opencode_probe.connect("clicked", self._probe_opencode)
        line.append(self.opencode_probe)
        line.append(Gtk.LinkButton(uri=OPENCODE_SITE, label="opencode.ai"))
        needs.append(line)
        self.opencode_info = Gtk.Label(xalign=0, wrap=True, selectable=True, visible=False)
        needs.append(self.opencode_info)
        page = self._block(page, _("Mensaje"), _("Qué se le pide al preguntar."), details=_(
            "Lo primero que se envía al asistente ({{image}} es la portada que se le pasa). Se puede cambiar para "
            "pedirle otras cosas o usar otras webs.").format())
        self.prompt_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD, top_margin=6, bottom_margin=6, left_margin=8,
                                        right_margin=8)
        self.prompt_view.get_buffer().set_text(self.settings.prompt)
        prompt_scroll = Gtk.ScrolledWindow(min_content_height=130, max_content_height=220,
                                           propagate_natural_height=True, has_frame=True)
        prompt_scroll.set_child(self.prompt_view)
        save_command = icon_button(("document-save-symbolic",), _("Guardar el mensaje"))
        save_command.connect("clicked", self._save_assistant)
        reset_prompt = icon_button(("edit-undo-symbolic", "view-refresh-symbolic"), _("Restablecer el mensaje"),
                                   tooltip_text=_("Vuelve al mensaje que trae la aplicación"))
        reset_prompt.connect("clicked", lambda _b: self.prompt_view.get_buffer().set_text(PROMPT))
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.START)
        buttons.append(save_command)
        buttons.append(reset_prompt)
        self.assistant_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (prompt_scroll, buttons, self.assistant_info):
            page.append(widget)

    def _probe_opencode(self, _button):
        """Abre una sesión como la del panel y la cierra: dice si OpenCode está y responde."""
        self.opencode_probe.set_sensitive(False)
        self._show_probe(_("Probando OpenCode…"))
        work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "translate"

        def run():
            try:
                found = translate.list_models(list(assistant.AGENT_COMMAND), work)
            except translate.TranslationError as error:
                later(self._opencode_probed, [], str(error))
            else:
                later(self._opencode_probed, found, "")
        Thread(target=run, daemon=True).start()

    def _opencode_probed(self, found: list[str], problem: str):
        self.opencode_probe.set_sensitive(True)
        if problem:
            return self._show_probe(_("La prueba ha fallado: {problem}").format(problem=problem), "error")
        if not found:
            return self._show_probe(_("OpenCode responde, pero no ha dado ninguna lista de modelos."), "warning")
        self.translate_models = found   # ya que se han pedido, también sirven para el modelo de traducir
        self._show_translate_models()
        self._show_probe(ngettext("OpenCode responde y ofrece {count} modelo.",
                                  "OpenCode responde y ofrece {count} modelos.", len(found)).format(count=len(found)),
                         "success")

    def _show_probe(self, text: str, style: str = ""):
        for old in ("error", "warning", "success"):
            self.opencode_info.remove_css_class(old)
        if style:
            self.opencode_info.add_css_class(style)
        self.opencode_info.set_text(text)
        self.opencode_info.set_visible(True)

    def _settings_translation(self, page):
        """Con qué se traducen las fichas y con qué modelo se maquetan, y qué hace cada icono."""
        page = self._block(page, _("Traducción y maquetación"),
                           _("Con qué traduce «Traducir» en las fichas y qué modelo usa «Maquetar»."), details=_(
            "Google no necesita configurar nada; el modelo de abajo se usa para traducir con tu asistente y siempre para maquetar. Para identificar portadas hace falta un modelo que vea imágenes; para traducir basta con texto, y puede "
            "convenir otro más rápido o más barato. «El mismo del panel» usa el que tengas elegido allí. La lista se "
            "pide a OpenCode sin enviar ningún mensaje al modelo."))
        engine = Gtk.Box(spacing=8)
        engine.append(Gtk.Label(label=_("Traducir con"), xalign=0, wrap=True, max_width_chars=18))
        self.translator_list = Gtk.DropDown.new_from_strings(["Google", _("Asistente")])
        self.translator_list.set_hexpand(True)
        self.translator_list.set_selected(0 if self.settings.translator == "google" else 1)
        self.translator_list.set_tooltip_text(_("Google no necesita clave ni asistente: al pulsar «Traducir» recibe el "
                                                "texto de la ficha. No es un servicio garantizado"))
        self.translator_list.connect("notify::selected", self._translator_picked)
        page.append(engine)
        engine.append(self.translator_list)
        line = Gtk.Box(spacing=8)
        line.append(Gtk.Label(label=_("Modelo del asistente"), xalign=0, wrap=True, max_width_chars=18))
        self.translate_models: list[str] = []
        self._setting_translate = False
        self.translate_list = Gtk.DropDown(hexpand=True, enable_search=True,
                                           expression=Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        if hasattr(self.translate_list, "set_search_match_mode"):
            self.translate_list.set_search_match_mode(Gtk.StringFilterMatchMode.SUBSTRING)
        self.translate_list.connect("notify::selected", self._translate_model_picked)
        self.translate_load = icon_button(("view-refresh-symbolic",), _("Cargar los modelos"))
        self.translate_load.connect("clicked", self._load_translate_models)
        line.append(self.translate_list)
        line.append(self.translate_load)
        self.translate_info = Gtk.Label(xalign=0, wrap=True)
        page.append(line)
        page.append(self.translate_info)
        self._show_translate_models()
        page.append(self._icon_legend((
            (TRANSLATE_ICONS, _("Traducir: lo que falta de la ficha o, si ya está entera, volver a traducirla. Con "
                                "lo que elijas en «Traducir con».")),
            (("format-justify-left-symbolic",), _("Maquetar con el asistente: reparte los textos largos en párrafos "
                                                  "y listas, sin cambiar las palabras. Aparece cuando hay texto "
                                                  "seguido muy largo; luego decides si lo guardas.")),
            (("edit-undo-symbolic",), _("Quitar la maquetación: vuelve al texto seguido.")),
            (("document-edit-symbolic",), _("Editar: corrige a mano lo mal leído o la traducción.")))))

    def _icon_legend(self, entries) -> Gtk.Grid:
        """Qué hace cada icono redondo de las fichas."""
        grid = Gtk.Grid(column_spacing=10, row_spacing=6, margin_top=4)
        for row, (icons, text) in enumerate(entries):
            grid.attach(Gtk.Image(icon_name=pick_icon(*icons), valign=Gtk.Align.START), 0, row, 1, 1)
            grid.attach(Gtk.Label(label=text, xalign=0, hexpand=True, wrap=True, css_classes=["dim-label"]),
                        1, row, 1, 1)
        return grid

    def _translator_picked(self, picker, _property):
        self.settings.translator = "google" if picker.get_selected() == 0 else "assistant"
        self.settings.save()

    def _show_translate_models(self):
        """La primera entrada es «el mismo del panel»; el elegido está siempre, aunque la lista no se haya cargado."""
        chosen = self.settings.translate_model
        values = list(self.translate_models)
        if chosen and chosen not in values:
            values.insert(0, chosen)
        self._setting_translate = True
        self._translate_values = ["", *values]
        self.translate_list.set_model(Gtk.StringList.new([_("El mismo del panel"), *values]))
        self.translate_list.set_selected(self._translate_values.index(chosen))
        self._setting_translate = False
        self._show_identify_models()

    def _show_identify_models(self):
        """El modelo del panel, también desde Ajustes. Vale la lista pedida aquí o la de la conversación abierta."""
        chosen = self.settings.assistant_model
        chat = self.assistant_box
        values = list(self.translate_models) or [value for value, _name in getattr(chat, "models", [])]
        if chosen and chosen not in values:
            values.insert(0, chosen)
        self._setting_identify = True
        self._identify_values = ["", *values]
        self.identify_list.set_model(Gtk.StringList.new(
            [_("El de serie ({model})").format(model=PREFERRED_MODEL), *values]))
        self.identify_list.set_selected(self._identify_values.index(chosen))
        self._setting_identify = False

    def _identify_model_picked(self, *_args):
        index = self.identify_list.get_selected()
        if self._setting_identify or not 0 <= index < len(self._identify_values):
            return
        self.settings.assistant_model = self._identify_values[index]
        self.settings.save()
        if self.assistant_box is not None:
            self.assistant_box.use(self.settings.assistant_model or PREFERRED_MODEL)

    def _translate_model_picked(self, *_args):
        index = self.translate_list.get_selected()
        if not self._setting_translate and 0 <= index < len(self._translate_values):
            self.settings.translate_model = self._translate_values[index]
            self.settings.save()

    def _load_translate_models(self, _button):
        self.translate_load.set_sensitive(False)
        self.identify_load.set_sensitive(False)
        self.translate_info.set_text(_("Pidiendo la lista a OpenCode…"))
        work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "translate"

        def run():
            try:
                found = translate.list_models(list(assistant.AGENT_COMMAND), work)
            except translate.TranslationError as error:
                later(self._translate_models_loaded, [], str(error))
            else:
                later(self._translate_models_loaded, found, "")
        Thread(target=run, daemon=True).start()

    def _translate_models_loaded(self, found: list[str], problem: str):
        self.translate_load.set_sensitive(True)
        self.identify_load.set_sensitive(True)
        self.translate_models = found or self.translate_models
        self._show_translate_models()
        self.translate_info.set_text(
            _("No se pudo pedir la lista: {problem}").format(problem=problem) if problem
            else _("{count} modelos: escribe en el desplegable para buscar.").format(count=len(found)))

    def _settings_background(self, page):
        """El fondo del panel de conversación."""
        page = self._block(page, _("Fondo del panel"), _("Un arte ASCII o una imagen detrás de la conversación."),
                           details=_(
            "Fondo del panel: un arte ASCII (.txt) o una imagen de tu equipo. Solo se guarda la ruta; el archivo no se "
            "copia ni entra en las copias de seguridad. Se aplica la próxima vez que preguntes."))
        line = Gtk.Box(spacing=8)
        self.uatu_background = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.MIDDLE)
        choose = icon_button(("document-open-symbolic",), _("Elegir…"))
        choose.connect("clicked", self._choose_uatu_background)
        clear = icon_button(("edit-clear-symbolic",), _("Quitar"))
        clear.connect("clicked", lambda _b: self._set_uatu(assistant_background=""))
        for widget in (self.uatu_background, choose, clear):
            line.append(widget)
        page.append(line)
        opacity = Gtk.Box(spacing=8)
        opacity.append(Gtk.Label(label=_("Opacidad del fondo (%):")))
        spin = self.uatu_opacity = Gtk.SpinButton.new_with_range(2, 100, 1)
        spin.set_value(self.settings.assistant_opacity)
        spin.connect("value-changed", lambda b: self._set_uatu(assistant_opacity=b.get_value_as_int()))
        opacity.append(spin)
        page.append(opacity)
        # el mismo componente que pinta el fondo del panel: lo que se ve aquí es lo que se verá allí
        self.uatu_preview = Gtk.Box(css_classes=["uatu-preview"], halign=Gtk.Align.CENTER)
        page.append(self.uatu_preview)
        self._show_uatu_background()

    def _settings_persona(self, page):
        """Nombre del asistente y personalidad de sus respuestas."""
        page = self._block(page, _("Aspecto y personalidad"), _("Cómo se llama, qué aspecto tiene y cómo responde."),
                           details=_(
            "Nombre y personalidad de tu asistente. El nombre sale en los botones y en el panel; con la personalidad "
            "responde haciendo guiños a ese personaje (se envía con el primer mensaje). Vacíos: Uatu, sin "
            "personalidad. Se aplica la próxima vez que preguntes."))
        self.persona_name = Gtk.Entry(text=self.settings.assistant_name, max_length=30,
                                      placeholder_text=_("Nombre (por ejemplo, Punisher)"))
        self.persona_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD, top_margin=6, bottom_margin=6,
                                         left_margin=8, right_margin=8,
                                         tooltip_text=_("Por ejemplo: un antihéroe atormentado, seco y de pocas palabras"))
        self.persona_view.get_buffer().set_text(self.settings.assistant_personality)
        scroll = Gtk.ScrolledWindow(min_content_height=80, max_content_height=180, propagate_natural_height=True,
                                    has_frame=True)
        scroll.set_child(self.persona_view)
        self.persona_save = icon_button(("document-save-symbolic",), _("Guardar nombre y personalidad"),
                                        halign=Gtk.Align.START)
        self.persona_info = Gtk.Label(xalign=0, wrap=True)
        self.persona_save.connect("clicked", self._save_persona)
        icon_line = Gtk.Box(spacing=8)
        self.persona_icon = Gtk.Image()
        self._show_assistant_icon(self.persona_icon)
        choose = icon_button(("document-open-symbolic",), _("Elegir icono…"), tooltip_text=_(
            "Una imagen pequeña y cuadrada (SVG o PNG). Un archivo «…-symbolic.svg» toma el color del tema. Solo se "
            "guarda la ruta: el archivo no se copia ni entra en las copias de seguridad"))
        choose.connect("clicked", self._choose_assistant_icon)
        default = icon_button(("edit-clear-symbolic",), _("Quitar"))
        default.connect("clicked", lambda _b: self._set_assistant_icon(""))
        for widget in (self.persona_icon, choose, default):
            icon_line.append(widget)
        page.append(icon_line)
        self.persona_greeting = Gtk.Entry(text=self.settings.assistant_greeting, placeholder_text=_(
            "Indicación para el saludo (opcional)"), tooltip_text=_(
            "El asistente siempre saluda antes de empezar a buscar. Aquí puedes orientar ese saludo: «menciona tu "
            "juramento»"))
        for widget in (self.persona_name, Gtk.Label(xalign=0, label=_("Personalidad:")), scroll, self.persona_greeting,
                       self.persona_save,
                       self.persona_info):
            page.append(widget)

    # ---- Plantillas de asistente ---------------------------------------------------------
    def _settings_templates(self, page):
        page = self._block(page, _("Plantillas de asistente"), _("Cambia de asistente de una vez."), details=_(
            "Una plantilla reúne nombre, personalidad, saludo, fondo, opacidad e icono. «Guardar» crea una con lo que "
            "hay puesto abajo, o sustituye la del mismo nombre; para duplicarla, cambia antes el nombre. En «Importar» "
            "elige «thor_personalidad.txt», «thor_avatar.txt» o los dos: el que no elijas se busca a su lado. El fondo "
            "y el icono se copian con tus datos y van en las copias de seguridad."))
        self.persona_list = Gtk.DropDown.new_from_strings([])
        self.persona_use = icon_button(("object-select-symbolic", "emblem-ok-symbolic"), _("Usar"))
        self.persona_delete = icon_button(("user-trash-symbolic", "edit-delete-symbolic"), _("Borrar"))
        self.persona_keep = icon_button(("document-save-symbolic",), _("Guardar como plantilla"))
        self.persona_import = icon_button(("document-open-symbolic",), _("Importar…"))
        self.persona_use.connect("clicked", lambda _b: self._use_persona())
        self.persona_delete.connect("clicked", lambda _b: self._delete_persona())
        self.persona_keep.connect("clicked", lambda _b: self._keep_persona())
        self.persona_import.connect("clicked", self._choose_persona_file)
        first, second = Gtk.Box(spacing=8), Gtk.Box(spacing=8)
        self.persona_list.set_hexpand(True)
        for widget in (self.persona_list, self.persona_use, self.persona_delete):
            first.append(widget)
        for widget in (self.persona_keep, self.persona_import):
            second.append(widget)
        self.persona_problem = Gtk.Label(xalign=0, wrap=True)
        for widget in (first, second, self.persona_problem):
            page.append(widget)
        self._show_personas()

    def _show_personas(self, chosen: str = ""):
        try:
            self.persona_items = personas.load(ASSISTANTS_INDEX)
        except personas.PersonaError as error:
            self.persona_items = []
            self.persona_problem.set_text(str(error))
        names = [item.name for item in self.persona_items]
        self.persona_list.set_model(Gtk.StringList.new(names or [_("(ninguna)")]))
        wanted = (chosen or self.settings.assistant_name).casefold()
        self.persona_list.set_selected(next((at for at, name in enumerate(names) if name.casefold() == wanted), 0))
        for widget in (self.persona_list, self.persona_use, self.persona_delete):
            widget.set_sensitive(bool(names))

    def _picked_persona(self):
        at = self.persona_list.get_selected()
        return self.persona_items[at] if 0 <= at < len(self.persona_items) else None

    def _use_persona(self):
        """Pasa a ser tu asistente: se rellenan sus ajustes de abajo."""
        if (chosen := self._picked_persona()) is None:
            return
        index = ASSISTANTS_INDEX
        self.settings.assistant_name = chosen.name
        self.settings.assistant_personality = chosen.personality
        self.settings.assistant_greeting = chosen.greeting
        self.persona_name.set_text(chosen.name)
        self.persona_view.get_buffer().set_text(chosen.personality)
        self.persona_greeting.set_text(chosen.greeting)
        self.uatu_opacity.set_value(chosen.opacity)
        self._set_uatu(assistant_background=personas.path(index, chosen.art), assistant_opacity=chosen.opacity)
        self._set_assistant_icon(personas.path(index, chosen.icon))
        self._show_assistant_name()
        self.persona_problem.set_text(_("Asistente: {name}. Se aplica la próxima vez que preguntes.").format(
            name=chosen.name))

    def _keep_persona(self):
        self._save_persona(None)
        name = self.settings.shown_name
        try:
            personas.save(ASSISTANTS_INDEX, name, self.settings.assistant_personality, self.settings.assistant_greeting,
                          self.settings.assistant_background, self.settings.assistant_icon,
                          self.settings.assistant_opacity)
        except personas.PersonaError as error:
            self.persona_problem.set_text(str(error))
            return
        self._show_personas(name)
        self.persona_problem.set_text(_("Plantilla «{name}» guardada.").format(name=name))

    def _delete_persona(self):
        if (chosen := self._picked_persona()) is None:
            return

        def gone():
            try:
                kept = personas.path(ASSISTANTS_INDEX, chosen.art), personas.path(ASSISTANTS_INDEX, chosen.icon)
                personas.delete(ASSISTANTS_INDEX, chosen.name)
            except personas.PersonaError as error:
                self.persona_problem.set_text(str(error))
                return
            # si lo que se usaba era una copia suya que ya no está, se deja de apuntar a ella
            if kept[0] and self.settings.assistant_background == kept[0] and not Path(kept[0]).is_file():
                self._set_uatu(assistant_background="")
            if kept[1] and self.settings.assistant_icon == kept[1] and not Path(kept[1]).is_file():
                self._set_assistant_icon("")
            self._show_personas()
        confirm.ask(self, _("Se borra la plantilla y su copia del fondo y del icono; tus archivos no se tocan."), gone,
                    _("¿Borrar la plantilla «{name}»?").format(name=chosen.name), _("Borrar"))

    def import_persona(self, *chosen: Path):
        done, said = "", []
        try:
            for name, personality, art in personas.from_files(chosen):
                if any(item.name.casefold() == name.casefold() for item in personas.load(ASSISTANTS_INDEX)):
                    said.append(_("Ya tienes una plantilla «{name}»: bórrala o cambia el nombre del archivo.").format(
                        name=name))
                    continue
                personas.save(ASSISTANTS_INDEX, name, personality, art=art, opacity=self.settings.assistant_opacity)
                done = name
                if personality and art:
                    got = _("Plantilla «{name}» importada con personalidad y avatar.")
                elif personality:
                    got = _("Plantilla «{name}» importada sin avatar: no hay ningún «…_avatar» a su lado.")
                else:
                    got = _("Plantilla «{name}» importada solo con el avatar: no hay ningún «…_personalidad.txt» a su "
                            "lado.")
                said.append(got.format(name=name))
        except personas.PersonaError as error:
            said.append(str(error))
        self._show_personas(done)
        if done:
            said.append(_("Pulsa «Usar» para cambiar a ella."))
        self.persona_problem.set_text("\n".join(said))

    def _choose_persona_file(self, _button):
        kinds = Gtk.FileFilter(name=_("Personalidad o avatar"))
        for pattern in ("*.txt", "*.png", "*.jpg", "*.jpeg", "*.webp"):
            kinds.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(kinds)

        def chosen(dialog, result):
            try:
                found = dialog.open_multiple_finish(result)
            except GLib.Error:
                return
            paths = [Path(item.get_path()) for item in found if item.get_path()]
            if paths:
                self.import_persona(*paths)
        Gtk.FileDialog(title=_("Personalidad, avatar o los dos"), filters=filters).open_multiple(self, None, chosen)

    def _choose_assistant_icon(self, _button):
        kinds = Gtk.FileFilter(name=_("Imagen"))
        for pattern in ("*.svg", "*.png", "*.jpg", "*.jpeg", "*.webp"):
            kinds.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(kinds)

        def chosen(dialog, result):
            try:
                path = dialog.open_finish(result).get_path()
            except GLib.Error:
                return   # selección cancelada
            self._set_assistant_icon(path)
        Gtk.FileDialog(title=_("Icono del asistente"), filters=filters).open(self, None, chosen)

    def _set_assistant_icon(self, path: str):
        """Se aplica al momento: en el botón de preguntar, el de volver y la muestra de Ajustes."""
        self.settings.assistant_icon = path
        self.settings.save()
        for image in (self.persona_icon, self.ask_button.icon_widget, self.assistant_back.icon_widget):
            self._show_assistant_icon(image)

    def _save_persona(self, _button):
        buffer = self.persona_view.get_buffer()
        self.settings.assistant_name = self.persona_name.get_text().strip()
        self.settings.assistant_personality = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(),
                                                              False).strip()
        self.settings.assistant_greeting = self.persona_greeting.get_text().strip()
        self.settings.save()
        self._show_assistant_name()
        self.persona_info.set_text(_("Nombre y personalidad guardados."))

    def _show_uatu_preview(self):
        while (child := self.uatu_preview.get_first_child()) is not None:
            self.uatu_preview.remove(child)
        path = self.settings.assistant_background
        self.uatu_preview.set_visible(bool(path))
        if not path:
            return
        backdrop = Backdrop(path, self.settings.assistant_opacity)
        if backdrop.problem:
            self.uatu_preview.append(Gtk.Label(label=_("No se pudo leer el fondo: {error}").format(
                error=backdrop.problem), wrap=True, css_classes=["warning"], margin_top=8, margin_bottom=8,
                margin_start=8, margin_end=8))
            return
        backdrop.set_size_request(*PREVIEW_ART)
        self.uatu_preview.append(backdrop)

    def _show_uatu_background(self):
        path = self.settings.assistant_background   # a la vista, el nombre; la ruta entera, al pasar el ratón
        self.uatu_background.set_text(Path(path).name if path else _("Sin fondo"))
        self.uatu_background.set_tooltip_text(self.settings.assistant_background or None)
        self._show_uatu_preview()

    def _set_uatu(self, **values):
        for key, value in values.items():
            setattr(self.settings, key, value)
        self.settings.save()
        self._show_uatu_background()

    def _choose_uatu_background(self, _button):
        kinds = Gtk.FileFilter(name=_("Arte ASCII o imagen"))
        for pattern in ("*.txt", "*.png", "*.jpg", "*.jpeg", "*.webp"):
            kinds.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(kinds)

        def chosen(dialog, result):
            try:
                path = dialog.open_finish(result).get_path()
            except GLib.Error:
                return
            if path:
                self._set_uatu(assistant_background=path)
        Gtk.FileDialog(title=_("Fondo del panel de Uatu"), filters=filters).open(self, None, chosen)

    def _settings_undo(self, page):
        """Deshacer renombrados y metadatos."""
        names = self._block(page, _("Deshacer renombrados"), _("De uno en uno, del último al primero."),
                            details=_("Normalización de nombres: cada renombrado queda registrado y se puede deshacer, de uno en uno, "
            "del último al primero."))
        undo = icon_button(("edit-undo-symbolic", "view-refresh-symbolic"), _("Deshacer el último renombrado"),
                           halign=Gtk.Align.START)
        undo.connect("clicked", self._undo_rename)
        self.undo_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (undo, self.undo_info):
            names.append(widget)
        metadata = self._block(page, _("Deshacer metadatos"), _("El último lote entero."),
                               details=_("Metadatos: cada escritura queda registrada con el ComicInfo.xml anterior. Deshacer revierte el último "
            "lote entero, sin pisar archivos que se hayan modificado o movido después."))
        self.metadata_undo_button = icon_button(("edit-undo-symbolic", "view-refresh-symbolic"),
                                                _("Deshacer el último lote de metadatos"), halign=Gtk.Align.START)
        self.metadata_undo_button.connect("clicked", self._undo_metadata)
        self.metadata_undo_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (self.metadata_undo_button, self.metadata_undo_info):
            metadata.append(widget)

    def _settings_gcstar(self, page):
        """Ruta de la colección de GCstar."""
        page = self._block(page, _("GCstar"), _("Tu colección, para «Transferir a GCstar…»."),
                           details=_("Transferir a GCstar (botón «Transferir a GCstar…»): añade el cómic a una colección de GCstar sin "
            "tocar el resto de su archivo .gcs, con su portada y contraportada junto a él, con la misma "
            "convención de nombres que ya uses. Necesita que la carpeta del cómic esté en «Mi colección», "
            "arriba, para saber dónde ponerlas."))
        self.gcstar_entry = Gtk.Entry(text=self.settings.gcstar_path, hexpand=True,
                                      placeholder_text=_("Archivo .gcs de tu colección"))
        choose_gcstar = icon_button(("document-open-symbolic", "folder-open-symbolic"), _("Elegir archivo .gcs…"))
        choose_gcstar.connect("clicked", self._choose_gcstar)
        gcstar_line = Gtk.Box(spacing=8)
        gcstar_line.append(self.gcstar_entry)
        gcstar_line.append(choose_gcstar)
        save_gcstar = icon_button(("document-save-symbolic",), _("Guardar"), halign=Gtk.Align.START)
        save_gcstar.connect("clicked", self._save_gcstar_path)
        self.gcstar_undo_button = icon_button(("edit-undo-symbolic", "view-refresh-symbolic"),
                                              _("Deshacer la última transferencia a GCstar"), halign=Gtk.Align.START)
        self.gcstar_undo_button.connect("clicked", self._undo_gcstar)
        self.gcstar_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (gcstar_line, save_gcstar, self.gcstar_undo_button, self.gcstar_info):
            page.append(widget)

    def _settings_backup(self, page):
        """Copias de seguridad."""
        page = self._block(page, _("Copias de seguridad"), _("Tus índices, ajustes y registros de deshacer, en un .zip."),
                           details=_("Copias de seguridad: guardan tus índices (colección y GCD), los ajustes, los registros de deshacer y lo de tu "
            "Manual (su índice, las traducciones y tus correcciones; los libros no) y el índice de tus libros del juego de rol "
            "en un .zip verificado. Se hace una automática al cerrar la aplicación (solo si algo ha cambiado) y "
            "las que quieras a mano. Las automáticas más antiguas se borran; las manuales, nunca. Ojo: el zip "
            "incluye tu clave de ComicVine."))
        self.backup_entry = Gtk.Entry(text=self.settings.backup_dir, hexpand=True,
                                      placeholder_text=_("Carpeta donde guardar las copias"))
        choose_backup = icon_button(("folder-open-symbolic", "document-open-symbolic"), _("Elegir carpeta…"))
        choose_backup.connect("clicked", self._choose_backup_dir)
        backup_line = Gtk.Box(spacing=8)
        backup_line.append(self.backup_entry)
        backup_line.append(choose_backup)
        self.backup_keep = Gtk.SpinButton.new_with_range(1, 99, 1)
        self.backup_keep.set_value(self.settings.backup_keep)
        keep_line = Gtk.Box(spacing=8)
        keep_line.append(Gtk.Label(label=_("Copias automáticas que se conservan:")))
        keep_line.append(self.backup_keep)
        save_backup = icon_button(("document-save-symbolic",), _("Guardar"), halign=Gtk.Align.START)
        save_backup.connect("clicked", self._save_backup_settings)
        self.backup_now_button = icon_button(("document-save-as-symbolic", "document-save-symbolic"),
                                             _("Copiar ahora"))
        self.backup_now_button.connect("clicked", self._backup_now)
        self.backup_restore_button = icon_button(("document-revert-symbolic", "edit-undo-symbolic"),
                                                 _("Restaurar una copia…"))
        self.backup_restore_button.connect("clicked", self._open_restore)
        backup_buttons = Gtk.Box(spacing=8, halign=Gtk.Align.START)
        backup_buttons.append(save_backup)
        backup_buttons.append(self.backup_now_button)
        backup_buttons.append(self.backup_restore_button)
        self.backup_info = Gtk.Label(xalign=0, wrap=True)
        for widget in (backup_line, keep_line, backup_buttons, self.backup_info):
            page.append(widget)
        self._refresh_backup_info()
        self._settings_pictures(page.get_parent())

    def _settings_pictures(self, page):
        """Las imágenes de fichas que ya no usa ninguna."""
        page = self._block(page, _("Imágenes sin usar"), _("Las que dejaste atrás al cambiar o quitar la imagen de una ficha."),
                           details=_("Cada imagen que eliges, extraes o retocas se guarda en tu carpeta de datos. Cuando la "
                                     "cambias o la quitas, la anterior se queda ahí. Las copias de seguridad ya no la incluyen; "
                                     "aquí puedes mandarla a la papelera."))
        self.pictures_button = icon_button(("user-trash-symbolic", "edit-delete-symbolic"),
                                           _("Limpiar imágenes sin usar…"), halign=Gtk.Align.START)
        self.pictures_button.connect("clicked", self._confirm_clean_pictures)
        self.pictures_info = Gtk.Label(xalign=0, wrap=True)
        self.convert_button = icon_button(("view-refresh-symbolic",), _("Pasar a WebP las anteriores…"),
                                          halign=Gtk.Align.START, tooltip_text=_(
            "Las imágenes guardadas en PNG o JPEG pasan a WebP, que pesa mucho menos"))
        self.convert_button.connect("clicked", self._confirm_convert_pictures)
        page.append(self.convert_button)
        page.append(self.pictures_button)
        page.append(self.pictures_info)
        page.connect("map", lambda _w: self._refresh_pictures())   # al día cada vez que se mira
        self._refresh_pictures()


    # ---- Copias de seguridad ------------------------------------------------------------------
    def _reload_settings(self):
        """Tras restaurar: los ajustes vuelven a leerse del archivo y los campos de Ajustes los reflejan (si no,
        el siguiente «Guardar» escribiría encima lo que había antes de restaurar)."""
        self.settings = Settings.load()
        self.key.set_text(self.settings.api_key)
        self.prompt_view.get_buffer().set_text(self.settings.prompt)
        self.persona_name.set_text(self.settings.assistant_name)
        self.persona_view.get_buffer().set_text(self.settings.assistant_personality)
        self.persona_greeting.set_text(self.settings.assistant_greeting)
        self._show_personas()
        self.gcstar_entry.set_text(self.settings.gcstar_path)
        self.backup_entry.set_text(self.settings.backup_dir)
        self.backup_keep.set_value(self.settings.backup_keep)
        self._show_translate_models()
        self._update_normalize()

    def _refresh_gcd(self):
        index = GcdIndex(GCD_DB)
        if index.is_ready():
            series, issues = index.counts()
            self.gcd_info.set_text(_("Índice de GCD: {series} series y {issues} números.").format(series=series, issues=issues) + (
                "" if index.has_details() else _(" Es de una versión anterior y no trae los créditos, el género ni los "
                "personajes de cada número: vuelve a importar el volcado para tenerlos (tarda unos segundos).")))
        elif GCD_DB.exists():
            self.gcd_info.set_text(_("El índice de GCD es de una versión anterior: vuelve a importar el "
                                   "volcado para actualizarlo (tarda unos segundos)."))
        else:
            self.gcd_info.set_text(_("Todavía no has importado el volcado de GCD."))

    def _refresh_theme_info(self):
        mode = _("oscuro") if theme_state["dark"] else _("claro")
        origin = _("elegido") if self.settings.dark_mode is not None else _("el del sistema")
        self.theme_info.set_text(_("Tema actual: {mode} ({origin}).").format(mode=mode, origin=origin))
        for dark, button in self.theme_buttons.items():
            button.set_sensitive(dark != self.settings.dark_mode)

    def _refresh_language_info(self):
        names = {"es": "Español", "en": "English"}
        current = names.get(self.settings.language, _("Sistema"))
        self.language_info.set_text(_("Idioma actual: {language}.").format(language=current))
        for code, button in self.language_buttons.items():
            button.set_sensitive(code != self.settings.language)

    def _set_language(self, code: str | None):
        """Guarda el idioma y reinicia el proceso para aplicarlo, con el mismo cómic abierto y los mismos campos."""
        if self.indexing:
            self.language_info.set_text(_("Hay una indexación en marcha: espera a que termine para cambiar el idioma."))
            return
        self.settings.language = code
        self.settings.save()
        self._restart()

    def _set_theme(self, dark: bool | None):
        """Guarda el tema y reinicia el proceso para aplicarlo (Cinnamon/Mint no repinta una ventana ya presentada),
        con el mismo cómic abierto y los mismos campos."""
        if self.indexing:
            self.theme_info.set_text(_("Hay una indexación en marcha: espera a que termine para cambiar el tema."))
            return
        self.settings.dark_mode = dark
        self.settings.save()
        self._restart()

    def _restart(self):
        state = {"fields": list(self._fields()), "file": str(self.source_file) if self.source_file else "",
                 "page": self.notebook.get_current_page()}
        os.execve("/proc/self/exe", sys.orig_argv, {**os.environ, RESTORE_VARIABLE: json.dumps(state)})

    def _restore_session(self):
        """Tras reiniciar por un cambio de tema: el cómic y los campos que había."""
        raw = os.environ.pop(RESTORE_VARIABLE, "")
        if not raw:
            return
        try:
            state = json.loads(raw)
        except ValueError:
            return
        title, number, publisher, year = (list(state.get("fields", [])) + ["", "", "", ""])[:4]
        self._set_fields(str(title), str(number), str(publisher), str(year))
        if state.get("file") and Path(state["file"]).exists():
            self._load(Path(state["file"]))
        self.notebook.set_current_page(int(state.get("page", 0)))

    def _refresh_marvel(self):
        index = UniversoMarvelIndex(UNIVERSOMARVEL_DB)
        if index.is_ready():
            counts = index.counts()
            self.marvel_info.set_text(_("Índice de Universo Marvel: {sum} series (").format(sum=sum(counts.values()))
                                      + ", ".join(f"{name}: {number}" for name, number in counts.items()) + ").")
        else:
            self.marvel_info.set_text(_("Todavía no has descargado el índice de Universo Marvel."))

    def _download_marvel(self, _button):
        self.marvel_button.set_sensitive(False)
        self.marvel_progress.set_visible(True)
        self.marvel_progress.pulse()
        self._marvel_pulse_id = GLib.timeout_add(150, lambda: (self.marvel_progress.pulse(), True)[1])

        def run():
            try:
                build_marvel_index(UNIVERSOMARVEL_DB, progress=lambda message: later(self.marvel_info.set_text, message))
            # cualquier fallo se cuenta (el índice anterior se conserva): uno sin recoger dejaba la barra girando
            # y el botón apagado
            except Exception as error:  # noqa: BLE001 - se muestra al usuario
                later(self.marvel_info.set_text, _("No se pudo descargar: {error}").format(error=error))
            else:
                later(self._refresh_marvel)
            later(self._marvel_download_finished)
        Thread(target=run, daemon=True).start()

    def _marvel_download_finished(self):
        if self._marvel_pulse_id:
            GLib.source_remove(self._marvel_pulse_id)
            self._marvel_pulse_id = 0
        self.marvel_progress.set_visible(False)
        self.marvel_button.set_sensitive(True)

    def _refresh_tebeosfera(self):
        index = TebeosferaIndex(TEBEOSFERA_DB)
        if index.is_ready():
            counts = index.counts()
            self.tebeosfera_info.set_text(_("Índice de Tebeosfera: {counts} colecciones y {counts_2} números.").format(counts=counts['colecciones'], counts_2=counts['números']))
        else:
            self.tebeosfera_info.set_text(_("Todavía no has descargado el índice de Tebeosfera."))

    def _download_tebeosfera(self, _button):
        self.tebeosfera_button.set_sensitive(False)
        self.tebeosfera_progress.set_visible(True)
        self.tebeosfera_progress.pulse()
        self._tebeosfera_pulse_id = GLib.timeout_add(150, lambda: (self.tebeosfera_progress.pulse(), True)[1])

        def run():
            try:
                build_tebeosfera_index(TEBEOSFERA_DB,
                                       progress=lambda message: later(self.tebeosfera_info.set_text, message))
            # cualquier fallo se cuenta (el índice anterior se conserva): uno sin recoger dejaba la barra girando
            # y el botón apagado
            except Exception as error:  # noqa: BLE001 - se muestra al usuario
                later(self.tebeosfera_info.set_text, _("No se pudo descargar: {error}").format(error=error))
            else:
                later(self._refresh_tebeosfera)
            later(self._tebeosfera_download_finished)
        Thread(target=run, daemon=True).start()

    def _tebeosfera_download_finished(self):
        if self._tebeosfera_pulse_id:
            GLib.source_remove(self._tebeosfera_pulse_id)
            self._tebeosfera_pulse_id = 0
        self.tebeosfera_progress.set_visible(False)
        self.tebeosfera_button.set_sensitive(True)

    def _choose_gcd(self, _button):
        dump = Gtk.FileFilter(name=_("Volcado SQLite de GCD"))
        for pattern in ("*.db", "*.sqlite", "*.sqlite3"):
            dump.add_pattern(pattern)
        Gtk.FileDialog(title=_("Volcado de GCD"), default_filter=dump).open(self, None, self._gcd_chosen)

    def _gcd_chosen(self, dialog, result):
        try:
            source = Path(dialog.open_finish(result).get_path())
        except GLib.Error:
            return
        self.gcd_button.set_sensitive(False)
        Thread(target=self._import_gcd, args=(source,), daemon=True).start()

    def _import_gcd(self, source: Path):
        try:
            build_index(source, GCD_DB, lambda message: later(self.gcd_info.set_text, message))
        except Exception as error:  # noqa: BLE001 - se muestra al usuario
            later(self.gcd_info.set_text, _("No se pudo importar: {error}").format(error=error))
        else:
            later(self._refresh_gcd)
        later(self.gcd_button.set_sensitive, True)

    def _save_key(self, _button):
        self.settings.api_key = self.key.get_text().strip()
        self.settings.save()
        self.key_info.set_text(_("Clave guardada."))

    def _choose_gcstar(self, _button):
        gcs_filter = Gtk.FileFilter(name=_("Colección de GCstar"))
        gcs_filter.add_pattern("*.gcs")
        Gtk.FileDialog(title=_("Archivo .gcs de GCstar"), default_filter=gcs_filter).open(self, None,
                                                                                      self._gcstar_path_chosen)

    def _gcstar_path_chosen(self, dialog, result):
        try:
            self.gcstar_entry.set_text(dialog.open_finish(result).get_path())
        except GLib.Error:
            pass  # Selección cancelada.

    def _save_gcstar_path(self, _button):
        self.settings.gcstar_path = self.gcstar_entry.get_text().strip()
        self.settings.save()
        self._refresh_gcstar_marks()
        self.gcstar_info.set_text(_("Ruta guardada.") if self.settings.gcstar_path else
                                  _("Ruta guardada (vacía): el botón «Transferir a GCstar…» queda desactivado."))
