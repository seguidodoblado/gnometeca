"""El panel de Uatu: la conversación con tu asistente (por ACP) en la propia ventana, sobre un fondo que tú eliges.

No decide nada: cada permiso que pide el agente se enseña con sus propias opciones y se contesta con la que pulses."""
import json
import re
from pathlib import Path
from threading import Thread

from .. import quota
from ..acp import AcpClient, prompt_content, select_options
from ..chatmarkup import Table, blocks
from ..i18n import _
from .widgets import Gdk, GLib, Gtk, Pango, gi, icon_button, later, pick_icon

gi.require_version("Graphene", "1.0")
from gi.repository import Graphene

# con el que se empieza la primera vez; luego, el último que elijas. El que ofrece el agente por defecto puede ser otro
PREFERRED_MODEL = "opencode/deepseek-v4.1-flash-free"
MAX_ART_BYTES = 2_000_000
PERMISSION_LABELS = {"allow_once": _("Permitir una vez"), "allow_always": _("Permitir siempre"),
                     "reject_once": _("Rechazar"), "reject_always": _("Rechazar siempre")}
STATUS_ICONS = {"pending": "…", "in_progress": "▶", "completed": "✓", "failed": "✗"}


class Backdrop(Gtk.Widget):
    """El fondo del panel: un arte ASCII (.txt), dibujado con el color del texto del tema, o una imagen. Se ajusta al
    panel sin deformarse, muy tenue. Sin archivo, o si no se puede leer, no se pinta nada."""

    def __init__(self, path: str, opacity: int):
        super().__init__(hexpand=True, vexpand=True, can_target=False)
        self.alpha = max(1, min(opacity, 100)) / 100
        self.layout = self.texture = None
        self.problem = ""
        if path:
            try:
                self._load(Path(path))
            except (OSError, GLib.Error) as error:
                self.problem = str(error)

    def _load(self, path: Path):
        if path.suffix.lower() != ".txt":
            self.texture = Gdk.Texture.new_from_filename(str(path))
            return
        if path.stat().st_size > MAX_ART_BYTES:
            raise OSError(_("El arte ASCII es demasiado grande."))
        self.layout = self.create_pango_layout(path.read_text(encoding="utf-8", errors="replace").rstrip("\n"))
        font = Pango.FontDescription()
        font.set_family("monospace")
        font.set_absolute_size(8 * Pango.SCALE)
        self.layout.set_font_description(font)

    def do_snapshot(self, snapshot):
        width, height = self.get_width(), self.get_height()
        if self.layout is not None:
            art_width, art_height = self.layout.get_pixel_size()
        elif self.texture is not None:
            art_width, art_height = self.texture.get_width(), self.texture.get_height()
        else:
            return
        if min(width, height, art_width, art_height) <= 0:
            return
        scale = min(width / art_width, height / art_height) * 0.96
        left, top = (width - art_width * scale) / 2, (height - art_height * scale) / 2
        snapshot.push_opacity(self.alpha)
        snapshot.save()
        snapshot.translate(Graphene.Point().init(left, top))
        snapshot.scale(scale, scale)
        if self.layout is not None:
            snapshot.append_layout(self.layout, self.get_color())
        else:
            snapshot.append_texture(self.texture, Graphene.Rect().init(0, 0, art_width, art_height))
        snapshot.restore()
        snapshot.pop()


def tool_detail(call: dict) -> str:
    """Lo que va a hacer o ha hecho una herramienta, entero: la orden, o sus datos de entrada."""
    raw = call.get("rawInput")
    if isinstance(raw, dict) and raw.get("command"):
        return str(raw["command"])
    if raw:
        return json.dumps(raw, ensure_ascii=False, indent=1)
    return "\n".join(str(place.get("path")) for place in call.get("locations") or [] if place.get("path"))


class Answer(Gtk.Box):
    """Una respuesta del asistente, que llega por trozos: texto con formato y tablas de verdad."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.shown: list = []
        self.source = ""

    def add_text(self, piece: str):
        self.source += piece
        found = blocks(self.source)
        same = 0   # lo que no ha cambiado no se toca: no se pierde lo que tengas seleccionado
        while same < min(len(found), len(self.shown)) and found[same] == self.shown[same]:
            same += 1
        # el último trozo de texto crece en su misma etiqueta
        if (same == len(self.shown) - 1 and same < len(found) and not isinstance(found[same], Table)
                and not isinstance(self.shown[same], Table)):
            self.get_last_child().set_markup(found[same].markup)
            self.shown[same] = found[same]
            same += 1
        for _extra in self.shown[same:]:
            self.remove(self.get_last_child())
        for block in found[same:]:
            self.append(self._table(block) if isinstance(block, Table) else self._text(block.markup))
        self.shown = found

    @staticmethod
    def _text(markup: str, *css: str, **properties) -> Gtk.Label:
        label = Gtk.Label(xalign=0, yalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True,
                          css_classes=list(css), max_width_chars=properties.pop("max_width_chars", 60), **properties)
        label.set_markup(markup)
        return label

    def _table(self, table: Table) -> Gtk.Grid:
        grid = Gtk.Grid(css_classes=["uatu-table"])
        columns = len(table.header)
        lines = [table.header, *table.rows]
        for column in range(columns):
            # cada columna no baja de lo que ocupa su palabra más larga (hasta un tope): una columna de rótulos no se
            # parte letra a letra cuando la de al lado es muy larga
            words = [word for line in lines for word in re.sub(r"<[^>]+>", "", line[column]).split()]
            least = min(max(map(len, words), default=1), 14 if columns < 4 else 8)
            for row, line in enumerate(lines):
                css = ["uatu-cell", *(["uatu-head"] if row == 0 else [])]
                grid.attach(self._text(line[column], *css, width_chars=least, max_width_chars=48,
                                       hexpand=column == columns - 1), column, row, 1, 1)
        return grid


class UatuChat(Gtk.Box):
    """Una sesión con el agente. `first` y `image` son el primer mensaje, que se envía solo si el modelo que toca ha
    quedado puesto; si no, espera a que elijas uno."""

    def __init__(self, command: list[str], work: Path, first: str, image: Path, model: str, background: str,
                 opacity: int, on_model, login_shell: bool = True, name: str = "Uatu", greeting: str = ""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.first, self.image, self.on_model = first, image, on_model
        self.name = name
        self.greeting, self.greeting_turn = greeting, False   # antes del encargo, la bienvenida
        self._greeted = False
        self.wanted = model or PREFERRED_MODEL
        self.models: list[tuple[str, str]] = []
        self.client = None
        self.busy = False
        self.closed = False
        self.sent_first = False
        self._setting_model = False
        self._answer = None
        self.tools: dict[str, tuple] = {}
        self.permissions: list = []
        self._build(background, opacity)
        try:
            self.client = AcpClient(command, work, lambda u: later(self._update, u),
                                    lambda i, p: later(self._permission, i, p), lambda d: later(self._exited, d),
                                    login_shell=login_shell)
        except OSError as error:
            self._note(_("No se pudo lanzar el asistente: {error_message}").format(error_message=error), "error")
            return
        self._activity(_("Conectando…"))
        self.client.start(lambda problem: later(self._ready, problem))

    # ---- Construcción -------------------------------------------------------------------
    def _build(self, background: str, opacity: int):
        top = Gtk.Box(spacing=8)
        top.append(Gtk.Label(label=_("Modelo:"), css_classes=["dim-label"]))
        self.model_list = Gtk.DropDown(hexpand=True, sensitive=False, enable_search=True,
                                       expression=Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        if hasattr(self.model_list, "set_search_match_mode"):   # GTK 4.12; antes solo se busca por el principio
            # los identificadores empiezan por el proveedor: «free» o «haiku» van en medio o al final
            self.model_list.set_search_match_mode(Gtk.StringFilterMatchMode.SUBSTRING)
        self.model_list.connect("notify::selected", self._model_picked)
        top.append(self.model_list)
        self.append(top)
        self.transcript = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8, margin_bottom=8,
                                  margin_start=8, margin_end=12)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, css_classes=["uatu-chat"])
        scroll.set_child(self.transcript)
        # con el alto mínimo, el de serie, una petición larga (un guion entero) creía caber: no se podía bajar hasta
        # sus botones
        scroll.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        self._follow = True   # se queda abajo mientras no subas a leer
        adjustment = scroll.get_vadjustment()
        adjustment.connect("value-changed", lambda a: setattr(
            self, "_follow", a.get_value() >= a.get_upper() - a.get_page_size() - 40))
        adjustment.connect("changed", lambda a: self._follow and a.set_value(a.get_upper()))
        self.backdrop = Backdrop(background, opacity)
        area = Gtk.Overlay(vexpand=True, hexpand=True)
        area.set_child(self.backdrop)   # detrás: la conversación va superpuesta y es la que manda
        area.add_overlay(scroll)
        area.set_measure_overlay(scroll, True)
        self.append(area)
        if self.backdrop.problem:
            self._note(_("No se pudo cargar el fondo: {error}").format(error=self.backdrop.problem), "dim-label")
        self.activity = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, visible=False,
                                  css_classes=["dim-label"])
        self.append(self.activity)
        bottom = Gtk.Box(spacing=6)
        self.entry = Gtk.Entry(hexpand=True, placeholder_text=_("Pregunta algo más…"), sensitive=False)
        self.entry.connect("activate", lambda _e: self._send_typed())
        self.send_button = Gtk.Button(icon_name=pick_icon("mail-send-symbolic", "go-next-symbolic"),
                                      tooltip_text=_("Enviar"), sensitive=False)
        self.send_button.connect("clicked", lambda _b: self._send_typed())
        self.stop_button = icon_button(("process-stop-symbolic", "window-close-symbolic"), _("Detener"), visible=False)
        self.stop_button.connect("clicked", lambda _b: self.client.cancel())
        for widget in (self.entry, self.send_button, self.stop_button):
            bottom.append(widget)
        self.append(bottom)

    # ---- Piezas de la conversación ------------------------------------------------------
    def _add(self, widget):
        self._answer = None   # lo siguiente que diga el asistente va debajo de esto
        self.transcript.append(widget)
        return widget

    @staticmethod
    def _label(text: str = "", *css: str):
        return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True,
                         max_width_chars=60, css_classes=list(css))

    def _note(self, text: str, css: str = "dim-label"):
        return self._add(self._label(text, css))

    def _activity(self, text: str):
        self.activity.set_text(text)
        self.activity.set_visible(bool(text))

    def _enable(self):
        ready = self.client is not None and not self.closed and bool(self.client.session_id)
        self.model_list.set_sensitive(ready and not self.busy and bool(self.models))
        self.entry.set_sensitive(ready and not self.busy and self.sent_first)
        self.send_button.set_sensitive(ready and not self.busy and self.sent_first)
        self.send_button.set_visible(not self.busy)
        self.stop_button.set_visible(self.busy)

    # ---- Inicio y modelo ----------------------------------------------------------------
    def _ready(self, problem: str):
        if self.closed:
            return
        self._activity("")
        if problem:
            self._note(_("No se pudo iniciar el asistente: {error}").format(error=problem), "error")
            return
        self.models = select_options(self.client.config.get("model") or {})
        self._show_models()
        if not self.models:   # sin lista de modelos no hay nada que elegir
            self._send_first()
        elif self.wanted in dict(self.models):
            self._change_model(self.wanted, then=self._send_first)
        else:
            self._wait_for_model(_("El modelo «{model}» no está disponible.").format(model=self.wanted))

    def use(self, model: str):
        """El modelo elegido en Ajustes, también en esta conversación. Ocupado o sin conectar, vale para lo siguiente."""
        self.wanted = model
        if (self.client is not None and not self.busy and model in dict(self.models)
                and model != self.client.current("model")):
            self._change_model(model, remember=False)

    def _show_models(self):
        self._setting_model = True
        values = [value for value, _name in self.models]
        self.model_list.set_model(Gtk.StringList.new(values))
        if self.client.current("model") in values:
            self.model_list.set_selected(values.index(self.client.current("model")))
        self._setting_model = False
        self._enable()

    def _wait_for_model(self, why: str):
        """Nunca se envía la portada con un modelo que no has elegido: se espera a que lo confirmes."""
        self._note(why + " " + _("Elige un modelo arriba y pulsa el botón."), "warning")
        button = Gtk.Button(label=_("Identificar con este modelo"), halign=Gtk.Align.START,
                            css_classes=["suggested-action"])

        def go(_button):
            if not self.busy and not self.sent_first:
                button.set_visible(False)
                self.on_model(self.client.current("model"))
                self._send_first()
        button.connect("clicked", go)
        self._add(button)
        self._enable()

    def _model_picked(self, *_args):
        if self._setting_model or self.client is None:
            return
        index = self.model_list.get_selected()
        if 0 <= index < len(self.models) and self.models[index][0] != self.client.current("model"):
            self._change_model(self.models[index][0], remember=self.sent_first)

    def _change_model(self, value: str, then=None, remember: bool = True):
        self.busy = True
        self._enable()
        self.stop_button.set_visible(False)

        def changed(problem: str):
            if self.closed:
                return
            self.busy = False
            self._show_models()
            if problem:
                if then is not None:
                    self._wait_for_model(problem)
                else:
                    self._note(problem, "error")
                return
            if remember:
                self.on_model(value)
            if then is not None:
                then()
        self.client.set_option("model", value, lambda problem: later(changed, problem))

    # ---- Turnos -------------------------------------------------------------------------
    def _send_first(self):
        if self.greeting and not self.greeting_turn:
            self.greeting_turn = True
            self._greeted = False
            self._prompt(prompt_content(self.greeting))
            return
        self._send_task()

    def _greeting_done(self, stop: str, problem: str):
        """Acabado el saludo, el encargo sale solo; si lo has detenido, espera a que lo pidas."""
        self.greeting, self.greeting_turn = "", False
        if problem == quota.message():   # sin cuota no se manda la portada: se espera a que elijas otro modelo
            self._note(problem, "error")
            self._wait_for_model(_("No se ha enviado la portada."))
            return
        if stop == "cancelled":
            self._wait_for_model(_("Saludo detenido."))
            return
        if problem or not self._greeted:
            self._note(_("El asistente no ha saludado: se empieza igualmente."), "warning")
        self._send_task()

    def _send_task(self):
        try:
            content = prompt_content(self.first, self.image, self.client.image_capable)
        except OSError as error:
            self._note(_("No se pudo preparar el asistente: {error}").format(error=error), "error")
            return
        if not self.client.image_capable:
            self._note(_("El agente dice que no admite imágenes: solo recibe la ruta de la portada."), "warning")
        self.sent_first = True
        self._note(_("Portada enviada. Modelo: {model}").format(model=self.client.current("model") or "—"))
        self._prompt(content)

    def _send_typed(self):
        text = self.entry.get_text().strip()
        if not text or self.busy or not self.sent_first:
            return
        self.entry.set_text("")
        bubble = self._label(text, "uatu-mine")
        bubble.set_halign(Gtk.Align.END)
        self._add(bubble)
        self._follow = True
        self._prompt(prompt_content(text))

    def _prompt(self, content: list[dict]):
        self.busy = True
        self._enable()
        self._activity(_("{name} está observando…").format(name=self.name))
        self.client.prompt(content, lambda stop, problem: later(self._turn_done, stop, problem))

    def _turn_done(self, stop: str, problem: str):
        if self.closed:
            return
        self.busy = False
        self._activity("")
        self._expire_permissions()
        if self.greeting_turn:
            self._greeting_done(stop, problem)
            return
        if problem == quota.message():
            self._note(problem, "error")
        elif problem:
            self._note(_("El asistente ha fallado: {error}").format(error=problem), "error")
        elif stop == "cancelled":
            self._note(_("La respuesta se ha detenido. Escribe para continuar."), "warning")
        elif stop and stop != "end_turn":
            self._note(_("La respuesta ha terminado antes de tiempo ({reason}).").format(reason=stop), "warning")
        self._enable()

    def _update(self, update: dict):
        if self.closed:
            return
        kind = update.get("sessionUpdate")
        content = update.get("content")
        if kind == "agent_message_chunk" and isinstance(content, dict):
            if self._answer is None:
                answer = self._add(Answer())
                self._answer = answer
            self._answer.add_text(content.get("text", ""))
            self._greeted = self._greeted or bool(content.get("text", "").strip())
        elif kind == "agent_thought_chunk":
            self._activity(_("Pensando…"))
        elif kind in ("tool_call", "tool_call_update"):
            self._tool(update)

    def _tool(self, update: dict):
        """Una línea por herramienta, con su estado: también las que el agente ejecuta sin preguntar."""
        ident = update.get("toolCallId", "")
        call, label = self.tools.get(ident, ({}, None))
        call = {**call, **{key: value for key, value in update.items() if value not in (None, "", [], {})}}
        if label is None:
            label = self._add(self._label("", "uatu-tool"))
        self.tools[ident] = (call, label)
        detail = tool_detail(call)
        first_line = (detail or str(call.get("title", ""))).strip().split("\n")[0]
        shown = f"{call.get('title') or call.get('kind') or ''}: {first_line}" if call.get("kind") != "execute" else (
            first_line)
        label.set_text(f"{STATUS_ICONS.get(call.get('status', 'pending'), '…')} {shown[:200]}")
        label.set_tooltip_text(detail[:4000] or None)
        self._activity(_("Usando herramientas…"))

    # ---- Permisos -----------------------------------------------------------------------
    def _permission(self, ident, params: dict):
        if self.closed:
            return
        call = params.get("toolCall") or {}
        call = {**self.tools.get(call.get("toolCallId", ""), ({}, None))[0], **call}
        if self.greeting_turn:   # para saludar no hace falta nada: se deniega sin molestarte
            refused = next((option.get("optionId") for option in params.get("options") or []
                            if str(option.get("kind", "")).startswith("reject")), None)
            self.client.answer_permission(ident, refused)
            return
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["uatu-permission"])
        card.append(self._label(_("Tu asistente pide permiso ({kind}):").format(kind=call.get("kind") or "—"),
                                "heading"))
        detail = self._label(tool_detail(call) or str(call.get("title", "")), "uatu-command")
        card.append(detail)   # entera, sin recortar: es lo que vas a autorizar
        buttons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=6)
        card.append(buttons)
        made = []

        def answer(option, text):
            self.client.answer_permission(ident, option)
            for button in made:
                button.set_sensitive(False)
            card.append(self._label(text, "dim-label"))
            self.permissions.remove(entry)

        for option in params.get("options") or []:
            text = PERMISSION_LABELS.get(option.get("kind"), option.get("name", ""))
            button = Gtk.Button(label=text, tooltip_text=option.get("name"))
            chosen = (option.get("optionId"), f"→ {text}")
            button.connect("clicked", lambda _b, c=chosen: answer(*c))
            made.append(button)
            buttons.append(button)
        entry = (card, made)
        self.permissions.append(entry)
        self._add(card)
        self._follow = True
        self._activity(_("Esperando tu respuesta…"))

    def _expire_permissions(self):
        for card, buttons in self.permissions:
            for button in buttons:
                button.set_sensitive(False)
            card.append(self._label(_("Sin contestar: el turno ha terminado."), "dim-label"))
        self.permissions.clear()

    # ---- Fin ----------------------------------------------------------------------------
    def _exited(self, detail: str):
        if self.closed:
            return
        self.busy = False
        self._activity("")
        self._expire_permissions()
        self._note(_("El asistente se ha cerrado. Pulsa × y vuelve a preguntar. {error}").format(error=detail), "error")
        self.client.session_id = ""
        self._enable()

    def shutdown(self):
        """Cierra el agente sin bloquear la ventana."""
        self.closed = True
        if self.client is not None:
            Thread(target=self.client.close, daemon=True).start()
