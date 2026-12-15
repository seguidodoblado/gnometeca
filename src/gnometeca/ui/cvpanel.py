"""Personajes en ComicVine: su pestaña en las fichas, la lista para elegir cuando el nombre admite dudas y la
traducción, apartado a apartado y solo cuando la pides. El original está siempre a un clic."""
import time
from pathlib import Path
from threading import Thread

from .. import cvcharacters, cvpowers, translate, wikipedia
from ..gcd import fold
from ..handbook import Section as Record
from ..i18n import _, ngettext, spanish_interface
from ..naming import FLAGS
from ..settings import COMICVINE_CHOICES, COMICVINE_TRANSLATIONS
from . import confirm, layoutbar
from .constants import LABEL_ICONS
from .pageviewer import zoom_button
from .powerchips import Chips
from .uatu import PREFERRED_MODEL
from .widgets import GLib, Gtk, Pango, later, pick_icon, release_focus

ALIASES = 12   # algunos tienen decenas


class ComicVineCharactersMixin:
    def _cat_show_comicvine(self):
        """La ficha elegida para este nombre; si no hay, la búsqueda. Solo al pulsar la pestaña."""
        name = wikipedia.clean_name(self._cat_character[0])
        self._cat_leave_ficha()
        self._cat_open(_("Ficha de personaje"), cvcharacters.SITE, "ComicVine")
        self._cat_set_source("ComicVine")
        if not self.settings.api_key.strip():
            button = Gtk.Button(label=_("Añadir en Ajustes"))
            button.connect("clicked", lambda _b: self._open_source_settings(self.key))
            self._cat_message(_("Para consultar ComicVine hace falta tu clave de su API, que es gratuita."), button)
            return
        if (ident := cvcharacters.Choices(COMICVINE_CHOICES).get(name)) is not None:
            self._cv_load(name, ident)
        else:
            self._cv_search(name, name, automatic=True)

    def _cv_search(self, name: str, text: str, automatic: bool = False):
        """`name`: el personaje que se busca, con el que se recuerda la elección; `text`: lo que se escribe."""
        key = self.settings.api_key.strip()

        def done(found):
            clear = cvcharacters.clear_match(found, text) if automatic else None
            if clear is not None:
                self._cv_load(name, clear.ident)
            else:
                self._cv_picker(name, text, found)
        self._cat_fetch("ComicVine", lambda client: client.search(key, text), done, cvcharacters.SITE)

    def _cv_picker(self, name: str, text: str, found: list, everyone: bool = False):
        """La lista para elegir: imagen, nombre real y apariciones. Primero los de Marvel."""
        self._cat_load += 1
        self.preview_title.set_text(_("Ficha de personaje"))
        box = self._cat_character_box()
        box.append(self._cat_text(_("Elige quién es «{name}» en ComicVine; tu elección se recordará.").format(
            name=name)))
        search = Gtk.SearchEntry(text=text, placeholder_text=_("Nombre en inglés"))
        search.connect("activate", lambda entry: entry.get_text().strip() and self._cv_search(
            name, entry.get_text().strip()))
        again = Gtk.Button(label=_("Buscar"), halign=Gtk.Align.START)
        again.connect("clicked", lambda _b: search.emit("activate"))
        box.append(search)
        box.append(again)
        self.cv_search_entry = search
        marvel, others = cvcharacters.ordered(found)
        shown = marvel + (others if everyone or not marvel else [])
        if not shown:
            box.append(self._cat_text(_("ComicVine no da ningún personaje con ese nombre. Sus nombres están en inglés: "
                                        "prueba a escribirlo así."), "dim-label"))
        pictures = []
        for hit in shown:
            row, picture = self._cv_row(hit)
            row.connect("clicked", lambda _b, h=hit: self._cv_choose(name, h.ident))
            box.append(row)
            pictures.append((picture, hit.image))
        if marvel and others and not everyone:
            more = Gtk.Button(label=_("Ver otras editoriales"), halign=Gtk.Align.START)
            more.connect("clicked", lambda _b: self._cv_picker(name, text, found, everyone=True))
            box.append(more)
        self._cat_set_content(box)
        self._cv_thumbnails(self._cat_load, pictures)

    def _cv_row(self, hit):
        line = Gtk.Box(spacing=10)
        picture = Gtk.Box(width_request=56, height_request=72, valign=Gtk.Align.CENTER)
        line.append(picture)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        words.append(Gtk.Label(label=hit.name, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=28,
                               css_classes=["heading"]))
        seen = ngettext("{count} aparición", "{count} apariciones", hit.appearances).format(count=hit.appearances)
        for text in (" · ".join(part for part in (hit.real_name, seen) if part), hit.publisher):
            if text:
                words.append(Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                       max_width_chars=28, css_classes=["dim-label"]))
        line.append(words)
        return Gtk.Button(child=line, tooltip_text=hit.deck or hit.name), picture

    def _cv_thumbnails(self, load: int, wanted: list, size: tuple[int, int] = (56, 72),
                      content_fit=Gtk.ContentFit.CONTAIN):
        key = self.settings.api_key.strip()
        # del tamaño de la ranura, sin más: GtkPicture pide para sí el tamaño de la propia imagen (no el de la
        # ranura fijada), así que una imagen de origen mucho más grande desajusta el ancho de columna de una
        # galería en rejilla; de pedirla más grande para pantallas de alta densidad, volvería a pasar.
        side = max(size)

        def run():
            for holder, url in wanted:
                if load != self._cat_load:
                    return
                if (data := self._cv_image(key, url, side)) is not None:
                    later(put, holder, data)

        def put(holder, data):
            if load == self._cat_load and (picture := self._cat_picture(data)) is not None:
                picture.set_size_request(*size)
                picture.set_content_fit(content_fit)
                holder.append(picture)
        if wanted:
            Thread(target=run, daemon=True).start()

    def _cv_image(self, key: str, url: str, side: int = cvcharacters.IMAGE_SIDE):
        """Desde un hilo. Sin esa imagen, la ficha vale igual."""
        from .catalog import ERRORS, new_client
        try:
            with self._cat_lock:
                if "ComicVine" not in self._cat_clients:
                    self._cat_clients["ComicVine"] = new_client("ComicVine")
                return self._cat_clients["ComicVine"].image(key, url, side) if url else None
        except ERRORS:
            return None

    def _cv_section_images(self, load: int, wanted: list):
        """Las imágenes de la historia de un personaje, en los huecos que ya ha dejado `_cat_blocks` en su sitio: se
        piden al abrir el apartado (mismo hilo, misma clave y mismo ritmo que el resto de la ficha) y se amplían
        igual que la de perfil."""
        key = self.settings.api_key.strip()

        def run():
            for holder, url in wanted:
                if load != self._cat_load:
                    return
                if (data := self._cv_image(key, url)) is not None:
                    later(put, holder, url, data)

        def put(holder, url, data):
            if load != self._cat_load or (picture := self._cat_picture(data)) is None:
                return
            title = self.preview_title.get_text()
            holder.append(zoom_button(picture, _("Ver la imagen en grande"), lambda: self._cat_enlarge(
                data, title, lambda: self._cv_image(key, url, cvcharacters.LARGE_SIDE))))
        if wanted:
            Thread(target=run, daemon=True).start()

    def _cv_choose(self, name: str, ident: int):
        cvcharacters.Choices(COMICVINE_CHOICES).choose(name, ident)
        self._cv_load(name, ident)

    def _cv_load(self, name: str, ident: int):
        key = self.settings.api_key.strip()

        def work(client):
            character = client.character(key, ident)
            try:
                url = character.hit.large or character.hit.image
                image = client.image(key, url, cvcharacters.PORTRAIT_SIDE) if url else None
            except Exception:  # noqa: BLE001 - sin imagen la ficha vale igual
                image = None
            return character, image
        self._cat_fetch("ComicVine", work, lambda found: self._cv_draw(name, *found), cvcharacters.SITE)

    def _cv_draw(self, name: str, character, image: bytes | None):
        """Imagen y datos; el resumen; los poderes y la historia, en apartados plegados; y el enlace a la original."""
        hit = character.hit
        url = hit.url or cvcharacters.SITE
        self.preview_title.set_text(_("Ficha de personaje"))
        self.preview_link.set_uri(url)
        self._cat_titles.append(hit.name)
        load = self._cat_load
        box = self._cat_character_box()
        self._cat_character_name(box, hit.name)
        large = hit.large or hit.image
        if image and (picture := self._cat_portrait(
                image, hit.name, lambda: self._cv_image(self.settings.api_key.strip(), large,
                                                        cvcharacters.LARGE_SIDE))) is not None:
            box.append(picture)
        facts = self._cat_table("")
        aliases = ", ".join(hit.aliases[:ALIASES]) + ("…" if len(hit.aliases) > ALIASES else "")
        for label, value in ((_("Nombre real"), hit.real_name), (_("Alias"), aliases),
                             (_("Primera aparición"), character.first_appearance),
                             (_("Apariciones"), str(hit.appearances or "")), (_("Editorial"), hit.publisher)):
            if value:
                facts.row(label, self._cat_value(value), wrap_label=True)
        box.append(facts.grid)
        summary = [("p", hit.deck)] if hit.deck else []
        if character.powers:
            summary.append(("li", "Powers: " + ", ".join(character.powers)))
        ficha = _Ficha(load)
        ficha.name = hit.name   # para que no se traduzca
        if summary:   # el resumen y cada apartado se traducen por separado, pero se piden de una vez
            ficha.add(summary, Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8))
        box.append(ficha.bar)
        if summary:
            box.append(ficha.units[0].body)
        for section in character.sections:
            box.append(Gtk.Separator())
            box.append(self._cv_fold(ficha, section))
        self.cv_ficha = ficha
        self._cv_render(ficha)
        if hit.appearances:
            box.append(Gtk.Separator())
            box.append(self._cv_issues_expander(hit))
        box.append(self._other_character(lambda: self._cv_search(name, name)))
        box.append(Gtk.LinkButton(uri=url, label=_("Ver la ficha original en ComicVine"), halign=Gtk.Align.START))
        self._cat_set_content(box)
        self.cat_scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)

    def _cv_fold(self, ficha, section):
        """Un apartado plegado: la historia puede ser larguísima, y su texto se monta al abrirlo."""
        shown = section.title or _("Historia")
        title = Gtk.Label(label=shown, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, tooltip_text=shown,
                          css_classes=["meta-title"], margin_top=2, margin_bottom=2)
        expander = Gtk.Expander(label_widget=title)
        heading = [("h", section.title)] if section.title else []   # el título se traduce con su apartado
        unit = ficha.add(heading + section.blocks, None, title if heading else None)

        def opened(widget, _property):
            if widget.get_expanded() and unit.body is None:
                unit.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8)
                widget.set_child(unit.body)
                self._cv_fill(ficha, unit)
        expander.connect("notify::expanded", opened)
        return expander

    # ---- Los cómics en los que sale: galería de portadas, plegada, paginada y sin traducir --
    ISSUES_PAGE = 50
    ISSUE_COVER = (130, 195)

    def _cv_issues_expander(self, hit):
        """«Cómics (N)»: puede haber miles, así que no se pide nada hasta que se abre, y entonces solo la primera
        página."""
        shown = ngettext("Cómic ({count})", "Cómics ({count})", hit.appearances).format(count=hit.appearances)
        title = Gtk.Label(label=shown, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, tooltip_text=shown,
                          css_classes=["meta-title"], margin_top=2, margin_bottom=2)
        names_toggle = Gtk.ToggleButton(icon_name=pick_icon(*LABEL_ICONS), active=self._cv_issue_names,
                                        css_classes=["flat", "handbook-edit"],
                                        tooltip_text=_("Mostrar el título bajo cada portada"))
        state = {"box": None, "gallery": None}

        def names_toggled(widget):
            self._cv_issue_names = widget.get_active()
            gallery = state["gallery"]
            if gallery is not None:
                for caption_label in gallery.caption_labels:
                    caption_label.set_visible(self._cv_issue_names)
        names_toggle.connect("toggled", names_toggled)
        label = Gtk.Box(spacing=4)
        label.append(title)
        label.append(names_toggle)
        expander = Gtk.Expander(label_widget=label)

        def opened(widget, _property):
            if widget.get_expanded() and state["box"] is None:
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8)
                gallery = self._cat_flow()
                gallery.caption_labels = []   # para (des)activar los títulos de golpe al darle al interruptor
                box.append(gallery)
                widget.set_child(box)
                state["box"] = box
                state["gallery"] = gallery
                self._cv_issues_load(self._cat_load, hit.ident, box, gallery, 0, self.ISSUES_PAGE)
        expander.connect("notify::expanded", opened)
        return expander

    def _cv_issues_load(self, load: int, ident: int, box, gallery, offset: int, want: int):
        """Pide hasta `self.ISSUES_PAGE` (el máximo seguro en una sola petición a ComicVine) y, si `want` pide
        más, encadena solo la siguiente página automáticamente (sin botón de por medio) hasta completarlo o
        agotar el total."""
        from .catalog import ERRORS
        spinner = self._cat_text(_("Consultando…"), "dim-label")
        box.append(spinner)
        step = min(self.ISSUES_PAGE, want)

        def run():
            try:
                found, total = self._cv_issues_page(ident, offset, step)
            except ERRORS as error:
                later(self._cv_issues_failed, load, spinner, str(error))
            else:
                later(self._cv_issues_put, load, ident, box, gallery, spinner, found, total, offset, want - step)
        Thread(target=run, daemon=True).start()

    def _cv_issues_page(self, ident: int, offset: int, limit: int):
        from .catalog import new_client
        key = self.settings.api_key.strip()
        with self._cat_lock:
            if "ComicVine" not in self._cat_clients:
                self._cat_clients["ComicVine"] = new_client("ComicVine")
            return self._cat_clients["ComicVine"].issues(key, ident, offset, limit)

    def _cv_issues_put(self, load: int, ident: int, box, gallery, spinner, found: list, total: int, offset: int,
                       want_more: int):
        if load != self._cat_load or spinner.get_parent() is None:
            return
        box.remove(spinner)
        wanted = []
        for issue in found:
            title = f"{issue.series} #{issue.number}" if issue.number else (issue.series or issue.name)
            caption = f"{title} · {issue.date[:4]}" if issue.date[:4] else title
            holder = Gtk.Box(width_request=self.ISSUE_COVER[0], height_request=self.ISSUE_COVER[1],
                             valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER, css_classes=["cv-issue-cover"])
            # título centrado bajo la portada (como en la estantería): wrap=True + max_width_chars, no hexpand,
            # en una columna propia -- un Label suelto junto al holder, sin esto, no llega a centrarse de verdad
            caption_label = Gtk.Label(label=caption, wrap=True, max_width_chars=16,
                                      justify=Gtk.Justification.CENTER, css_classes=["caption"],
                                      visible=self._cv_issue_names)
            gallery.caption_labels.append(caption_label)
            item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, halign=Gtk.Align.CENTER)
            item.append(holder)
            item.append(caption_label)
            card = (Gtk.LinkButton(uri=issue.url, child=item, tooltip_text=caption, halign=Gtk.Align.CENTER,
                                   css_classes=["flat", "cv-issue-link"])
                   if issue.url else item)
            gallery.append(card)
            if issue.cover:
                wanted.append((holder, issue.cover))
        self._cv_thumbnails(load, wanted, self.ISSUE_COVER, Gtk.ContentFit.COVER)
        shown = offset + len(found)
        if shown >= total:
            return
        if want_more > 0 and found:   # sigue solo: pidió más de una página y la anterior no vino vacía
            self._cv_issues_load(load, ident, box, gallery, shown, want_more)
            return
        box.append(self._cv_issues_more_button(load, ident, box, gallery, shown, total))

    MORE_COUNTS = (50, 100, 500, 1000)

    def _cv_issues_more_button(self, load: int, ident: int, box, gallery, shown: int, total: int):
        """«Cargar más», con un menú de cuántos a la vez: antes era un solo tamaño fijo (ISSUES_PAGE) y, con
        personajes de cientos de apariciones (Sif, 996), tocaba pulsarlo una y otra vez."""
        remaining = total - shown
        menu_button = Gtk.MenuButton(label=_("Cargar más ({shown} de {total})").format(shown=shown, total=total),
                                     halign=Gtk.Align.START)

        def pick(count: int):
            menu_button.popdown()
            box.remove(menu_button)
            self._cv_issues_load(load, ident, box, gallery, shown, count)

        menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=6, margin_bottom=6,
                       margin_start=6, margin_end=6)
        for count in (*filter(lambda n: n < remaining, self.MORE_COUNTS), remaining):
            label = _("Cargar todo ({remaining})").format(remaining=remaining) if count == remaining else (
                _("Cargar {count}").format(count=count))
            option = Gtk.Button(label=label, css_classes=["flat"])
            option.connect("clicked", lambda _b, c=count: pick(c))
            menu.append(option)
        menu_button.set_popover(Gtk.Popover(child=menu))
        return menu_button

    def _cv_issues_failed(self, load: int, spinner, problem: str):
        if load == self._cat_load and spinner.get_parent() is not None:
            spinner.set_text(_("No se pudo consultar: {problem}").format(problem=problem))

    # ---- La traducción: una orden para toda la ficha ---------------------------------------
    @staticmethod
    def _cv_shown(unit, saved) -> tuple[list, int]:
        """Sus bloques con lo que ya esté traducido (lo que falte, en inglés) y cuántas de sus partes lo están. Las
        imágenes no se traducen: se dejan tal cual, en su sitio."""
        found = [saved.get(part) for part in unit.parts]
        stream = iter((kind, value) for part, item in zip(unit.parts, found, strict=True)
                      for (kind, _text), (_label, value) in zip(part[0].fields, (item or part)[0].fields, strict=True))
        shown = [(kind, text) if kind == "img" else next(stream) for kind, text in unit.blocks]
        return shown, sum(item is not None for item in found)

    def _cv_fill(self, ficha, unit):
        """El texto de un apartado (si está abierto) y su título."""
        blocks = self._cv_blocks(ficha, unit)
        if unit.title is not None:   # el primer bloque es el título: va en el desplegable, no repetido dentro
            unit.title.set_text(blocks[0][1])
            unit.title.set_tooltip_text(blocks[0][1])
        if unit.body is None:
            return
        release_focus(unit.body)
        while (child := unit.body.get_first_child()) is not None:
            unit.body.remove(child)
        shown = blocks[1:] if unit.title is not None else list(blocks)
        powers = next((at for at, (kind, text) in enumerate(unit.blocks)
                       if unit.title is None and kind == "li" and text.startswith("Powers: ")), None)
        lookup = layoutbar.lookup(self, layoutbar.kept())
        if powers is None:
            pictures = self._cat_blocks(unit.body, shown, lookup)
        else:
            pictures = self._cat_blocks(unit.body, shown[:powers], lookup)
            self._cv_powers(unit.body, shown[powers][1], unit.blocks[powers][1])
            pictures += self._cat_blocks(unit.body, shown[powers + 1:], lookup)
        self._cv_section_images(ficha.load, pictures)

    def _cv_blocks(self, ficha, unit) -> list:
        """Los bloques de un apartado en el idioma que se ve."""
        if spanish_interface() and not ficha.original:
            return self._cv_shown(unit, translate.Translations(COMICVINE_TRANSLATIONS))[0]
        return unit.blocks

    def _cv_powers(self, box, text: str, english: str):
        """«Poderes: a, b, c»: por familias, cada uno en su ficha de color y por orden alfabético, en vez de un párrafo
        de comas."""
        title = text.partition(":")[0].strip()
        groups = cvpowers.grouped(cvpowers.split(english), cvpowers.split(text))
        count = sum(len(found) for _family, found in groups)
        box.append(Gtk.Label(label=f"{title} ({count})", xalign=0, css_classes=["heading"]))
        names = {"body": _("Físicos"), "mind": _("Mente y sentidos"), "energy": _("Energía y elementos"),
                 "mystic": _("Místicos y cósmicos"), "movement": _("Movimiento"), "combat": _("Combate y destreza"),
                 "gear": _("Equipo y recursos"), cvpowers.OTHER: _("Otros")}
        for family, found in groups:
            part = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, css_classes=[f"family-{family}"])
            part.append(Gtk.Label(label=f"{names[family]} · {len(found)}", xalign=0,
                                  css_classes=["power-family"]))
            chips = Chips()
            for name, source in sorted(found, key=lambda pair: fold(pair[0])):
                chips.append(Gtk.Label(label=name, selectable=True, wrap=True, max_width_chars=30,
                                       tooltip_text=source if source != name else None, css_classes=["power-chip"]))
            part.append(chips)
            box.append(part)

    def _cv_render(self, ficha):
        """La barra (banderas y «Traducir» o «Detener») y, debajo, cada apartado."""
        release_focus(ficha.bar)
        while (child := ficha.bar.get_first_child()) is not None:
            ficha.bar.remove(child)
        for unit in ficha.units:
            self._cv_fill(ficha, unit)
        if not ficha.units:
            return
        prose = [text for unit in ficha.units for kind, text in self._cv_blocks(ficha, unit) if kind not in ("h", "li")]
        icons, below = layoutbar.controls(self, self, list(dict.fromkeys(prose)), layoutbar.kept(),
                                          lambda: self._cv_redraw(ficha.key))
        row = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        if not spanish_interface():
            for made in icons:
                row.append(made)
            if icons:
                ficha.bar.append(row)
            if below is not None:
                ficha.bar.append(below)
            return
        saved = translate.Translations(COMICVINE_TRANSLATIONS)
        done = sum(self._cv_shown(unit, saved)[1] for unit in ficha.units)
        parts = [part for unit in ficha.units for part in unit.parts]
        if done:
            row.append(self._cv_language(ficha))
        for made in icons:
            row.append(made)
        if ficha.key in self._cv_jobs:
            stop = Gtk.Button(label=_("Detener"), tooltip_text=_(
                "No pide más partes; la que está en curso termina y lo traducido se conserva"),
                sensitive=ficha.key not in self._cv_stop)
            stop.connect("clicked", lambda _b: self._cv_halt(ficha))
            row.append(stop)
        elif parts and not ficha.original:
            row.append(self._cv_translate_button(ficha, parts, done))
        if done and ficha.key not in self._cv_jobs:
            row.append(self._cv_reset_button(row, ficha, parts, done))
        if row.get_first_child() is not None:
            ficha.bar.append(row)
        if below is not None:
            ficha.bar.append(below)
        if ficha.key in self._cv_jobs:
            ficha.bar.append(self._cv_progress(ficha.key))
        if problem := self._cv_problems.get(ficha.key):
            ficha.bar.append(self._cat_text(_("No se ha podido traducir: {problem}").format(problem=problem),
                                            "warning"))
        if done and not ficha.original:
            note = _("Traducción automática: puede no ser fiel.")
            if done < len(parts):
                note += " " + _("Lo que sigue en inglés aún no se ha traducido.")
            ficha.bar.append(self._cat_text(note, "dim-label"))

    def _cv_reset_button(self, row, ficha, parts: list, done: int):
        def restore():
            translate.Translations(COMICVINE_TRANSLATIONS).forget(parts)
            ficha.original = False
            self._cv_problems.pop(ficha.key, None)
            self._cv_redraw(ficha.key)
        detail = ngettext("Se borrará la traducción guardada de {count} parte de esta ficha de ComicVine.",
                          "Se borrará la traducción guardada de {count} partes de esta ficha de ComicVine.",
                          done).format(count=done)
        return confirm.reset_button(lambda: confirm.ask(row, detail, restore))

    def _cv_progress(self, key: str):
        """Cuántas partes lleva y cuánto tiempo desde que lo pediste: una parte puede tardar minutos, y así se ve que
        sigue en marcha. Solo cambia este texto: la ficha no se redibuja cada segundo."""
        name = self._translator_name()
        label = self._cat_text("", "dim-label")
        label.set_selectable(False)

        def show() -> bool:
            if key not in self._cv_jobs:
                return False
            done, total = self._cv_jobs[key]
            minutes, seconds = divmod(int(time.monotonic() - self._cv_started[key]), 60)
            elapsed = f"{minutes}:{seconds:02}"
            if key in self._cv_stop:
                label.set_text(_("Deteniendo… {name} termina la parte en curso · {time}").format(name=name, time=elapsed))
            else:
                label.set_text(_("{name} está traduciendo… {done} de {total} · {time}").format(
                    name=name, done=done, total=total, time=elapsed))
            return label.get_parent() is not None   # al rehacer la barra, este reloj se para y hay otro
        show()
        GLib.timeout_add_seconds(1, show)
        self.cv_progress_label = label
        return label

    def _cv_language(self, ficha):
        box = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER)
        first = Gtk.ToggleButton(label=FLAGS["es"], active=not ficha.original, tooltip_text=_("En español"))
        second = Gtk.ToggleButton(label=FLAGS["us"], active=ficha.original, group=first, tooltip_text=_("Original"))
        for button, wanted in ((first, False), (second, True)):
            button.add_css_class("handbook-flag")
            button.connect("clicked", lambda _b, w=wanted: self._cv_set_language(ficha, w))
            box.append(button)
        return box

    def _cv_set_language(self, ficha, original: bool):
        ficha.original = original
        self._cv_render(ficha)

    def _cv_translate_button(self, ficha, parts: list, done: int):
        model = self.settings.translate_model or self.settings.assistant_model or PREFERRED_MODEL
        google = self.settings.translator == "google"
        tip = (_("Envía a Google los textos de esta ficha de ComicVine. La traducción se guarda en tu equipo") if google
               else _("Envía al modelo «{model}» de tu asistente los textos de esta ficha de ComicVine. La traducción "
                      "se guarda en tu equipo").format(model=model))
        again = done == len(parts)      # todo traducido: se pide de nuevo
        done = 0 if again else done
        left = len(parts) - done
        if left > 1:
            tip += ". " + _("Quedan {count} partes, una petición cada una; puedes detenerlo.").format(count=left)
        button = self._round_translate_button(tip, again)

        def go(_button):
            if ficha.key in self._cv_jobs:
                return
            self._cv_jobs[ficha.key] = (done, len(parts))
            self._cv_started[ficha.key] = time.monotonic()   # desde que lo pides; no vuelve a cero en cada parte
            self._cv_stop.discard(ficha.key)
            self._cv_problems.pop(ficha.key, None)
            self._cv_render(ficha)
            work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "translate"
            job = self._translation_job(model, [ficha.name])
            Thread(target=self._cv_translate, args=(ficha.key, parts, work, job, again), daemon=True).start()
        button.connect("clicked", go)
        return button

    def _cv_halt(self, ficha):
        self._cv_stop.add(ficha.key)
        self._cv_render(ficha)

    def _cv_translate(self, key: str, parts: list, work: Path, job, again: bool = False):
        """En un hilo, en el orden en que se leen. Cada parte se guarda al llegar: si una falla o lo detienes, las
        anteriores no se pierden."""
        problem = ""
        for number, part in enumerate(parts):
            if key in self._cv_stop:
                break
            if not again and translate.Translations(COMICVINE_TRANSLATIONS).get(part) is not None:
                continue
            try:
                found = job(work, part)
            except translate.TranslationError as error:
                problem = str(error)
                break
            later(self._cv_store, key, part, found, number + 1, len(parts))
        later(self._cv_translated, key, problem)

    def _cv_store(self, key: str, part: list, found: list, done: int, total: int):
        # en el hilo de la interfaz: dos fichas traduciéndose a la vez no se pisan el archivo
        translate.Translations(COMICVINE_TRANSLATIONS).store(part, cvcharacters.tidy_powers(part, found))
        self._cv_jobs[key] = (done, total)
        self._cv_redraw(key)

    def _cv_translated(self, key: str, problem: str):
        self._cv_jobs.pop(key, None)
        self._cv_started.pop(key, None)
        self._cv_stop.discard(key)
        if problem:
            self._cv_problems[key] = problem
        self._cv_redraw(key)

    def _cv_redraw(self, key: str):
        ficha = getattr(self, "cv_ficha", None)
        if ficha is not None and ficha.load == self._cat_load and ficha.key == key:
            self._cv_render(ficha)


class _Unit:
    """Un trozo de la ficha que se enseña junto: el resumen o un apartado."""

    def __init__(self, blocks: list, body, title):
        self.blocks, self.body, self.title = blocks, body, title   # body: None mientras el apartado no se abra
        # las imágenes nunca se traducen: no entran en las partes que se envían ni en la caché de lo traducido
        self.parts = [[Record("ComicVine", part)] for part in
                     cvcharacters.chunks([block for block in blocks if block[0] != "img"])]


class _Ficha:
    """La ficha a la vista: su barra de traducción y sus apartados. `key` la reconoce si sales y vuelves."""

    def __init__(self, load: int):
        self.load, self.original, self.units = load, False, []
        self.name = ""      # el del personaje
        self.bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

    def add(self, blocks: list, body, title=None) -> _Unit:
        self.units.append(_Unit(blocks, body, title))
        return self.units[-1]

    @property
    def key(self) -> str:
        return translate.Translations.key([Record("ComicVine", [b for unit in self.units for b in unit.blocks])])
