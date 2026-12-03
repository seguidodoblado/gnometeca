"""El buscador de personajes: llegar a sus fichas sin depender de que un cómic los nombre."""
from threading import Thread

from .. import charsearch, cvcharacters, wikipedia
from ..i18n import _
from ..personajes import INDEX_PAGE, parse_character_index
from ..settings import UNIVERSOMARVEL_DB
from ..universomarvel import (
    BASE,
    UniversoMarvelClient,
    UniversoMarvelError,
    UniversoMarvelIndex,
    decode,
)
from .constants import CHARACTER_ICONS, HANDBOOK_ICONS, RPG_ICONS
from .widgets import GLib, Gtk, Pango, later, pick_icon

ONLINE_LIMIT = 8   # resultados por fuente; para más, el botón de cada una


class CharacterSearchMixin:
    def _character_button(self):
        """«Personajes», junto a «Buscar fuera»: solo su icono, con el nombre al pasar el ratón."""
        button = Gtk.Button(icon_name=pick_icon(*CHARACTER_ICONS), tooltip_text=_("Personajes") + "\n" + _(
            "Busca un personaje en tu Manual, tus libros del juego de rol y Universo Marvel"))
        button.connect("clicked", lambda _b: self._show_character_search())
        self.characters_button = button
        return button

    def _characters_view(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.characters_entry = Gtk.SearchEntry(placeholder_text=_("Nombre del personaje"), margin_end=6)
        self.characters_entry.connect("search-changed", lambda _e: self._fill_characters())
        self.characters_entry.connect("activate", lambda _e: self._search_online())
        self._online: dict = {}   # lo pedido con Intro: «text» y, por fuente, lo que va llegando
        self.characters_results = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_end=10)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(self.characters_results)
        scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        box.append(self.characters_entry)
        box.append(scroll)
        self._marvel_characters: list = []   # el índice guardado de Universo Marvel
        self._characters_problem = ""
        return box

    def _show_character_search(self):
        self._open_preview(_("Personajes"), "", "characters")
        self._marvel_characters = self._saved_marvel_characters()
        self._fill_characters()
        self.characters_entry.grab_focus()

    @staticmethod
    def _saved_marvel_characters() -> list:
        """El índice que ya esté en tu equipo; mirar no descarga nada."""
        if not UNIVERSOMARVEL_DB.exists():
            return []
        known = UniversoMarvelIndex(UNIVERSOMARVEL_DB).get_page(INDEX_PAGE)
        return parse_character_index(decode(known[0]), BASE + INDEX_PAGE) if known else []

    def _fill_characters(self):
        box = self.characters_results
        while (child := box.get_first_child()) is not None:
            box.remove(child)
        text = self.characters_entry.get_text().strip()
        self.characters_suggestion = self._suggested_character(text)
        if self.characters_suggestion is not None:
            box.append(self.characters_suggestion)
        found = charsearch.search(text, self._marvel_characters,
                                  [entry.name for _volume, entry in self._handbook().entries()],
                                  [entry.name for _volume, entry in self._rpg().entries()],
                                  spanish=self._spanish_aliases())
        for hit in found:
            box.append(self._character_row(hit))
        if len(text) < charsearch.MIN_LETTERS:
            box.append(self._cat_text(_("Escribe parte del nombre. Se busca en lo que tienes en tu equipo; en tus "
                                        "libros, en inglés o con el nombre en español que les hayas puesto."), "dim-label"))
        else:
            if not found:
                box.append(self._cat_text(_("Ningún personaje con ese nombre en lo que tienes."), "dim-label"))
            elif len(found) == charsearch.LIMIT:
                box.append(self._cat_text(_("Hay más: afina el nombre."), "dim-label"))
            if self._online.get("text") == text:
                self._append_online(box)
            else:
                box.append(self._cat_text(_("Pulsa Intro para buscar también en Wikipedia y ComicVine."), "dim-label"))
            article = self._wrapped_button(_("Buscar «{name}» en Wikipedia").format(name=text))
            article.connect("clicked", lambda _b: self._open_found_character(charsearch.Found(text), source="Wikipedia"))
            self.characters_wikipedia = article
            box.append(article)
            vine = self._wrapped_button(_("Buscar «{name}» en ComicVine").format(name=text))
            vine.connect("clicked", lambda _b: self._open_found_character(charsearch.Found(text), source="ComicVine"))
            self.characters_comicvine = vine
            box.append(vine)
        self.characters_missing: dict[str, Gtk.Button] = {}   # una fuente sin configurar se dice, no se calla
        if not self._handbook().volumes:
            self._missing_source(box, "handbook", _("No has añadido tu Official Handbook: no se busca en él."),
                                 self.handbook_add)
        if not self._rpg().volumes:
            self._missing_source(box, "rpg", _("No has añadido tus libros del juego de rol: no se busca en ellos."),
                                 self.rpg_add)
        if not self._marvel_characters:
            if self._characters_problem:
                box.append(self._cat_text(self._characters_problem, "warning"))
            download = self._wrapped_button(_("Descargar los personajes de Universo Marvel"))
            download.set_tooltip_text(_("Una sola petición a su web; queda guardado en tu equipo"))
            download.connect("clicked", self._download_characters)
            self.characters_download = download
            box.append(download)

    def _suggested_character(self, text: str):
        """Lo que haya escrito en «Identificar», ofrecido: no se busca hasta que lo aceptas."""
        title = self.query.get_text().strip()
        if len(title) < charsearch.MIN_LETTERS or title.casefold() == text.casefold():
            return None
        button = self._wrapped_button(_("Sugerencia: «{name}»").format(name=title))
        button.set_tooltip_text(_("Es lo que tienes escrito en «Identificar»; pulsa para buscarlo aquí"))

        def accept(_button):
            self.characters_entry.set_text(title)
            self.characters_entry.grab_focus()
            self.characters_entry.set_position(-1)
            self._fill_characters()
        button.connect("clicked", accept)
        return button

    # ---- En internet, solo al pulsar Intro ----------------------------------------------
    def _search_online(self):
        text = self.characters_entry.get_text().strip()
        if len(text) < charsearch.MIN_LETTERS:
            return
        if self._online.get("text") == text and None in self._online.values():
            return   # ya se está pidiendo
        online = self._online = {"text": text, "Wikipedia": None, "ComicVine": None}
        key = self.settings.api_key.strip()
        if not key:
            online["ComicVine"] = _("Para consultar ComicVine hace falta tu clave de su API, que es gratuita.")
        self._fill_characters()
        asked = {"Wikipedia": lambda client: client.search(text)}
        if key:
            asked["ComicVine"] = lambda client: client.search(key, text)

        def run(source, work):
            from .catalog import ERRORS, new_client
            try:
                with self._cat_lock:   # de una en una, como el resto de consultas
                    if source not in self._cat_clients:
                        self._cat_clients[source] = new_client(source)
                    found = work(self._cat_clients[source])
            except ERRORS as error:
                found = str(error)
            later(done, source, found)

        def done(source, found):
            online[source] = found
            if self._online is online and self._panel_page == "characters":
                self._fill_characters()
        for source, work in asked.items():
            Thread(target=run, args=(source, work), daemon=True).start()

    def _append_online(self, box):
        """Bajo lo tuyo, lo que dicen Wikipedia y ComicVine de ese texto."""
        self.characters_online: dict[str, list] = {}
        for source in ("Wikipedia", "ComicVine"):
            found = self._online[source]
            box.append(Gtk.Label(label=source, xalign=0, css_classes=["heading"], margin_top=6))
            if found is None:
                box.append(self._cat_text(_("Buscando…"), "dim-label"))
                continue
            if isinstance(found, str):
                box.append(self._cat_text(found, "warning"))
                continue
            if source == "Wikipedia":
                hits = [(article.title, article) for article in [*found.clear, *found.possible]]
            else:
                marvel, others = cvcharacters.ordered(found)
                hits = [(" · ".join(part for part in (hit.name, hit.real_name, hit.publisher) if part), hit)
                        for hit in [*marvel, *others]]
            if not hits:
                box.append(self._cat_text(_("Nada con ese nombre."), "dim-label"))
            buttons = self.characters_online[source] = []
            for label, hit in hits[:ONLINE_LIMIT]:
                button = self._wrapped_button(label)
                button.connect("clicked", lambda _b, s=source, h=hit: self._open_online(s, h))
                buttons.append(button)
                box.append(button)

    def _open_online(self, source: str, hit):
        """La ficha de lo elegido, con las pestañas de siempre."""
        name = wikipedia.clean_name(hit.title if source == "Wikipedia" else hit.name)
        self._cat_leave_ficha()
        self._cat_from_search = True
        self._cat_character = (name, self._marvel_characters, [])
        self._cat_titles = []
        site = wikipedia.SITE if source == "Wikipedia" else cvcharacters.SITE
        self._cat_open(_("Ficha de personaje"), site, source)
        self._cat_set_source(source)
        if source == "Wikipedia":
            self._cat_load_article(hit)
        else:
            self._cv_choose(name, hit.ident)

    def _spanish_aliases(self) -> dict[str, list[str]]:
        """Nombre en el índice -> los que le has puesto en español, en tu Manual y en tus libros de rol."""
        found: dict[str, list[str]] = {}
        for books in (self._handbook(), self._rpg()):
            lookup = books.spanish_names()
            for volume, entry in books.entries():
                if names := lookup(volume, entry):
                    found.setdefault(entry.name, []).extend(names)
        return found

    @staticmethod
    def _wrapped_button(text: str):
        """Un botón cuyo texto salta de línea: uno largo en una sola ensanchaba el panel con la letra grande."""
        label = Gtk.Label(label=text, wrap=True, xalign=0, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=30)
        button = Gtk.Button(child=label, halign=Gtk.Align.START)
        button.label_widget = label
        return button

    def _missing_source(self, box, source: str, text: str, target):
        """El aviso y, debajo, el botón que lleva a donde se añade."""
        notice = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["char-notice"])
        notice.append(self._cat_text(text))
        button = Gtk.Button(label=_("Añadir en Ajustes"), halign=Gtk.Align.START)
        button.connect("clicked", lambda _b: self._open_source_settings(target))
        self.characters_missing[source] = button
        notice.append(button)
        box.append(notice)

    def _open_source_settings(self, target):
        """Ajustes → Fuentes de datos, con el botón de añadir a la vista y enfocado."""
        self.notebook.set_current_page(self.notebook.page_num(self._notebook_page(self.settings_stack)))
        self.settings_stack.set_visible_child_name("sources")
        GLib.idle_add(lambda: target.grab_focus() and False)   # ya dibujado: la lista se desplaza hasta él

    def _notebook_page(self, widget):
        """La pestaña que contiene a `widget`."""
        pages = (self.notebook.get_nth_page(number) for number in range(self.notebook.get_n_pages()))
        return next(page for page in pages if widget is page or widget.is_ancestor(page))

    def _refresh_character_search(self):
        """Tras añadir o quitar un libro, la búsqueda que haya a la vista se pone al día."""
        if getattr(self, "characters_results", None) is not None and self._panel_page == "characters":
            self._fill_characters()

    def _character_row(self, hit: charsearch.Found):
        """El nombre y, a la derecha, el icono de cada fuente en la que tiene datos."""
        line = Gtk.Box(spacing=8)
        shown = " · ".join([*hit.spanish[:1], hit.name])
        line.append(Gtk.Label(label=shown, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                              max_width_chars=28))
        if hit.marvel:
            line.append(self._source_mark(self._icon("fichas.universomarvel.com", 18), "Universo Marvel"))
        if hit.handbook:
            line.append(self._source_mark(Gtk.Image(icon_name=pick_icon(*HANDBOOK_ICONS), pixel_size=18), _("Manual")))
        if hit.rpg:
            line.append(self._source_mark(Gtk.Image(icon_name=pick_icon(*RPG_ICONS), pixel_size=18),
                                          _("Rol")))
        button = Gtk.Button(child=line, tooltip_text=" · ".join([*hit.spanish, hit.name]))
        button.connect("clicked", lambda _b: self._open_found_character(hit))
        return button

    @staticmethod
    def _source_mark(image, source: str):
        image.set_tooltip_text(source)
        return image

    def _open_found_character(self, hit: charsearch.Found, source: str = ""):
        """Su ficha, con las pestañas de siempre, empezando por la primera fuente que lo tiene."""
        self._cat_leave_ficha()
        self._cat_from_search = True
        self._cat_character = (hit.name, self._marvel_characters, hit.marvel)
        self._cat_titles = []
        if source:
            self._cat_show_source(source)
        elif hit.marvel:
            self._cat_show_source("Universo Marvel")
        elif hit.handbook:
            self._cat_show_handbook(hit.handbook)
        elif hit.rpg:
            self._cat_show_rpg(hit.rpg)

    def _download_characters(self, button):
        button.set_sensitive(False)
        button.label_widget.set_text(_("Descargando…"))

        def run():
            try:
                found, problem = UniversoMarvelClient(UniversoMarvelIndex(UNIVERSOMARVEL_DB)).characters(), ""
            except (UniversoMarvelError, OSError) as error:
                found, problem = [], str(error)
            later(done, found, problem)

        def done(found, problem):
            self._marvel_characters, self._characters_problem = found, problem
            self._fill_characters()
        Thread(target=run, daemon=True).start()
