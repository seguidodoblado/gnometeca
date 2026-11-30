"""Menú «Preguntar en el chat» y la barra para copiar el mensaje y la portada."""
from .. import chatapps
from ..i18n import _
from .widgets import Gdk, Gio, GLib, GObject, Gtk, icon_button, pick_icon


class ChatAppsMixin:
    def _installed_chats(self) -> list[chatapps.ChatApp]:
        return chatapps.installed(info.get_id() or "" for info in Gio.AppInfo.get_all())

    def _ask_controls(self):
        """«Preguntar a Uatu» y, pegada a él, una flecha con las aplicaciones de chat que tengas instaladas."""
        apps = self._installed_chats()
        if not apps:
            return self.ask_button
        popover = Gtk.Popover()
        entries = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=6, margin_bottom=6,
                          margin_start=6, margin_end=6)
        self.chat_buttons = {}
        for app in apps:
            button = Gtk.Button(label=_("Preguntar en {app}").format(app=app.name), has_frame=False)
            button.get_child().set_xalign(0)
            button.connect("clicked", lambda _b, chosen=app: (popover.popdown(), self._ask_chat(chosen)))
            entries.append(button)
            self.chat_buttons[app.name] = button
        popover.set_child(entries)
        arrow = Gtk.MenuButton(icon_name=pick_icon("pan-down-symbolic"), popover=popover, tooltip_text=_(
            "Preguntar en el chat de tu suscripción, con la aplicación de escritorio"))
        self.ask_button.bind_property("sensitive", arrow, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        box = Gtk.Box(css_classes=["linked"])
        box.append(self.ask_button)
        box.append(arrow)
        return box

    def _chat_bar(self):
        self.chat_bar = Gtk.Box(spacing=8, visible=False)
        self.chat_hint = Gtk.Label(xalign=0, wrap=True, hexpand=True)
        self.copy_message_button = icon_button(("edit-copy-symbolic",), _("Copiar mensaje"))
        self.copy_message_button.connect("clicked", lambda _b: self._copy_chat_message())
        self.copy_cover_button = icon_button(("image-x-generic-symbolic", "insert-image-symbolic"), _("Copiar portada"))
        self.copy_cover_button.connect("clicked", lambda _b: self._copy_chat_cover())
        close = Gtk.Button(icon_name=pick_icon("window-close-symbolic"), tooltip_text=_("Cerrar"), has_frame=False)
        close.connect("clicked", lambda _b: self.chat_bar.set_visible(False))
        for widget in (self.chat_hint, self.copy_message_button, self.copy_cover_button, close):
            self.chat_bar.append(widget)
        return self.chat_bar

    def _chat_message(self) -> str:
        return chatapps.message(self._fields(), self.candidates)

    def _copy_chat_message(self):
        self.get_clipboard().set(self._chat_message())
        self.chat_hint.set_text(_("Mensaje copiado: pégalo en el chat con Ctrl+V."))

    def _copy_chat_cover(self) -> bool:
        if self.image is None:
            return False
        try:
            texture = Gdk.Texture.new_from_filename(str(self.image))
        except GLib.Error as error:
            self.chat_hint.set_text(_("No se pudo copiar la portada: {error}").format(error=error.message))
            return False
        # declarada como Gdk.Texture: con su subtipo, otras aplicaciones no la reciben como imagen
        self.get_clipboard().set(GObject.Value(Gdk.Texture, texture))
        self.chat_hint.set_text(_("Portada copiada: pégala en el chat con Ctrl+V."))
        return True

    def _ask_chat(self, app: chatapps.ChatApp):
        """El mensaje llega escrito con el enlace y la portada queda en el portapapeles. No se envía nada: lo haces tú
        en el chat."""
        if self.image is None:
            return
        self.chat_bar.set_visible(True)
        if self._copy_chat_cover():
            self.chat_hint.set_text(_("{app}: el mensaje ya está escrito. Comprueba que estás en un chat, pega la "
                                      "portada con Ctrl+V y envíalo.").format(app=app.name))
        self._launch_chat(app, chatapps.link(app, self._chat_message()))

    def _launch_chat(self, app: chatapps.ChatApp, url: str):
        def done(launcher, result):
            try:
                launcher.launch_finish(result)
            except GLib.Error as error:
                self.chat_hint.set_text(_("No se pudo abrir {app}: {error}").format(app=app.name, error=error.message))
        Gtk.UriLauncher.new(url).launch(self, None, done)
