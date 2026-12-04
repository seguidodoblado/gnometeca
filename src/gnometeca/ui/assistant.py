"""Asistente de IA (panel de conversación con OpenCode)."""
from pathlib import Path

from .. import assistant
from ..assistant import PROMPT, build_prompt, greeting_prompt, in_character, prepare_workspace
from ..i18n import _
from .constants import ASSISTANT_ICONS, ASSISTANT_WIDTH
from .uatu import UatuChat
from .widgets import Gio, GLib, pick_icon


class AssistantMixin:
    def _show_assistant_name(self):
        """El nombre elegido, en los botones que lo llevan."""
        name = self.settings.shown_name
        self._show_assistant_icon(self.ask_button.icon_widget)
        self.ask_button.label_widget.set_text(_("Preguntar a {name}").format(name=name))
        self.assistant_back.label_widget.set_text(_("Volver a {name}").format(name=name))

    def _show_assistant_icon(self, image):
        """El icono elegido en Ajustes; sin él, o si el archivo ya no está, el de Uatu. Un «…-symbolic.svg» toma el color
        del tema, como los demás iconos."""
        path = self.settings.assistant_icon
        if path and Path(path).is_file():
            image.set_from_gicon(Gio.FileIcon.new(Gio.File.new_for_path(path)))
            image.set_pixel_size(20)   # un dibujo propio, a 16, casi no se distingue
        else:
            image.set_from_icon_name(pick_icon(*ASSISTANT_ICONS))
            image.set_pixel_size(-1)

    def _ask_ai(self, _button):
        if self.image is None:
            return
        work = Path(GLib.get_user_cache_dir()) / "gnometeca" / "ai"
        try:
            prepare_workspace(self.image, work)
            image_name = next(work.glob("portada.*")).name
            prompt = in_character(build_prompt(image_name, self.settings.prompt), self.settings.assistant_name,
                                  self.settings.assistant_personality)
        except OSError as error:
            self.status.set_text(_("No se pudo preparar el asistente: {error}").format(error=error))
            return
        self._open_chat(work, list(assistant.AGENT_COMMAND), prompt, work / image_name)

    def _open_chat(self, work: Path, command: list[str], prompt: str, image: Path):
        """La conversación, por ACP. Los permisos los pide el agente según su configuración."""
        self._drop_assistant()

        def remember(model: str):
            self.settings.assistant_model = model
            self.settings.save()
            self._show_identify_models()
        chat = UatuChat(command, work, prompt, image, self.settings.assistant_model,
                        self.settings.assistant_background, self.settings.assistant_opacity, remember,
                        name=self.settings.shown_name,
                        greeting=greeting_prompt(self.settings.assistant_name, self.settings.assistant_personality,
                                                 self.settings.assistant_greeting))
        self.preview_stack.add_named(chat, "assistant")
        self.assistant_box = chat
        self._open_preview(self.settings.shown_name, "", "assistant", ASSISTANT_WIDTH)

    def _drop_assistant(self):
        """Cierra la sesión y el proceso del agente."""
        if self.assistant_box is not None:
            self.assistant_box.shutdown()
            self.preview_stack.remove(self.assistant_box)
            self.assistant_box = None
        self.assistant_back.set_visible(False)

    def _save_assistant(self, _button):
        buffer = self.prompt_view.get_buffer()
        prompt = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()
        self.settings.prompt = prompt or PROMPT
        self.settings.save()
        self.assistant_info.set_text(_("Mensaje guardado.") if prompt else
                                     _("El mensaje estaba vacío y se usa el de la aplicación."))
