"""Los textos largos de una ficha en párrafos y listas, y «Maquetar con el asistente»: lo comparten las fichas de rol,
las de tu Handbook y las de ComicVine (ver `textlayout` y `layouts`)."""
from collections.abc import Callable
from pathlib import Path
from threading import Thread

from .. import assistant, layouts, textlayout, translate
from ..i18n import _, ngettext, reading_in_english
from ..settings import LAYOUTS
from .uatu import PREFERRED_MODEL
from .widgets import GLib, Gtk, Pango, later, pick_icon


def laid(text: str, spans: list | None = None) -> str:
    """El texto en marcado: repartido en párrafos y listas (ver `textlayout.resolved`), sin cambiar una palabra, y con
    `spans`, (desde, hasta, marcado), en el sitio de esos trozos. Vacío si no hay nada que marcar."""
    blocks, spans = textlayout.resolved(text), spans or []
    if not blocks and not spans:
        return ""

    def piece(start: int, end: int) -> str:
        made, at = "", start
        for first, last, marked in spans:
            if first >= at and last <= end:
                made += GLib.markup_escape_text(text[at:first]) + marked
                at = last
        return made + GLib.markup_escape_text(text[at:end])
    parts: list[str] = []
    for number, block in enumerate(blocks or [textlayout.Block(0, len(text))]):
        lead = block.start + block.bold
        said = (f"<b>{piece(block.start, lead)}</b>" if block.bold else "") + piece(lead, block.end)
        if number:   # los de una lista, seguidos; los párrafos, separados
            parts.append("\n" if block.item and blocks[number - 1].item else "\n\n")
        parts.append(f"• {said}" if block.item else said)
    return "".join(parts)


def kept() -> layouts.Layouts:
    return layouts.Layouts(LAYOUTS)


def lookup(window, saved: layouts.Layouts) -> Callable:
    """El reparto de un texto: el que está por aceptar o el guardado."""
    return lambda text: window._layout_drafts.get(text) or saved.get(text)


@reading_in_english(False)   # controles: en el idioma de la aplicación
def controls(window, owner, shown: list[str], saved: layouts.Layouts,
             redraw: Callable[[], None]) -> tuple[list[Gtk.Button], Gtk.Widget | None]:
    """Los botones de una ficha que enseña los textos `shown`: (iconos para su barra, lo que va debajo). En `owner`
    quedan `layout_button`, `layout_save`, `layout_discard` y `layout_forget`. `redraw` vuelve a pintar la ficha."""
    drafts = [text for text in shown if text in window._layout_drafts]
    stored = [text for text in shown if saved.get(text)]
    wanted = [text for text in shown if text not in stored and textlayout.wants_help(text)]
    job = "|".join(wanted)
    below = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    icons: list[Gtk.Button] = []

    def again():
        GLib.idle_add(lambda: redraw() and False)   # fuera del aviso: al redibujar se quita lo que se ha pulsado

    def note(text: str, style: str):
        below.append(Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                               max_width_chars=40, css_classes=[style]))

    def icon(names: tuple, tip: str, action=None) -> Gtk.Button:
        made = Gtk.Button(icon_name=pick_icon(*names), css_classes=["circular", "handbook-edit"],
                          valign=Gtk.Align.CENTER, tooltip_text=tip)
        if action is not None:
            made.connect("clicked", lambda _b: action())
        icons.append(made)
        return made

    def drop(keep: bool):
        if keep:
            saved.update({text: window._layout_drafts[text] for text in drafts})
        for text in drafts:
            window._layout_drafts.pop(text, None)
        again()

    def forget():
        saved.update({}, forget=stored)
        again()

    if drafts:
        note(ngettext("Así queda {count} texto repartido. ¿Lo guardas?",
                      "Así quedan {count} textos repartidos. ¿Los guardas?", len(drafts)).format(count=len(drafts)),
             "dim-label")
        row = Gtk.Box(spacing=8)
        for name, label, keep in (("layout_save", _("Guardar maquetación"), True),
                                  ("layout_discard", _("Descartar"), False)):
            made = Gtk.Button(label=label)
            made.connect("clicked", lambda _b, wanted_=keep: drop(wanted_))
            setattr(owner, name, made)
            row.append(made)
        below.append(row)
    elif wanted and job in window._layout_jobs:
        window._layout_jobs[job] = redraw   # la vista que ahora mira es a la que hay que avisar
        waiting = icon(("format-justify-left-symbolic",), _("Maquetando… puede tardar varios minutos."))
        waiting.set_child(Gtk.Spinner(spinning=True))
        waiting.set_sensitive(False)
        note(_("Maquetando… puede tardar varios minutos."), "dim-label")
    elif wanted:
        model = window.settings.translate_model or window.settings.assistant_model or PREFERRED_MODEL

        def go():
            if job not in window._layout_jobs:
                _arrange(window, job, wanted, model, redraw)
                again()
        owner.layout_button = icon(
            ("format-justify-left-symbolic",), _("Maquetar con el asistente") + ": " +
            _("Envía al modelo «{model}» de tu asistente los textos largos sin repartir de esta ficha. Solo dice "
              "dónde partirlos: las palabras no cambian").format(model=model), go)
    if stored and not drafts:
        owner.layout_forget = icon(("edit-undo-symbolic",), _("Quitar la maquetación") + ": " +
                                   _("Vuelve al texto seguido en esta ficha"), forget)
    if wanted and (problem := window._layout_problems.get(job)):
        note(problem, "warning")
    return icons, below if below.get_first_child() is not None else None


def _arrange(window, job: str, wanted: list[str], model: str, redraw: Callable[[], None]):
    window._layout_jobs[job] = redraw
    window._layout_problems.pop(job, None)
    work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "translate"
    command = list(assistant.AGENT_COMMAND)

    def done(found: dict, problem: str):
        seen = window._layout_jobs.pop(job, None)
        window._layout_drafts.update(found)   # aunque ya mires otra cosa
        if problem or not found:
            window._layout_problems[job] = problem or _("El asistente no propone partir ningún texto.")
        if seen is not None:
            seen()

    def run():
        found, problem = {}, ""
        cut: list[str] = []
        try:
            found = layouts.arrange(command, work, wanted, model, failed=cut.append)
        except translate.TranslationError as error:
            problem = str(error)
        later(done, found, problem or "".join(cut))
    Thread(target=run, daemon=True).start()
