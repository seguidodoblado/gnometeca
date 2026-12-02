"""Copias de seguridad y restauración."""
import sys
from pathlib import Path
from threading import Thread

from .. import __version__, rpgimages, settings
from .. import backup as backup_module
from ..i18n import _, ngettext
from .widgets import (
    Gio,
    GLib,
    Gtk,
    icon_button,
    later,
)


def trash(path: Path) -> None:
    Gio.File.new_for_path(str(path)).trash(None)


def _megabytes(files: list[Path]) -> float:
    return sum(found.stat().st_size for found in files if found.is_file()) / 1_000_000


class BackupMixin:
    def _backup_dir(self) -> Path | None:
        text = self.settings.backup_dir.strip()
        return Path(text).expanduser() if text else None

    def _refresh_backup_info(self):
        folder = self._backup_dir()
        self.backup_now_button.set_sensitive(folder is not None)
        self.backup_restore_button.set_sensitive(folder is not None)
        if folder is None:
            self.backup_info.set_text(_("Elige una carpeta para activar las copias."))
            return
        backups = backup_module.list_backups(folder)
        if not backups:
            self.backup_info.set_text(_("Todavía no hay copias en esa carpeta."))
            return
        last = backups[0]
        self.backup_info.set_text(_("{backups_count} copia(s). La última: {last_created:%d/%m/%Y %H:%M} ({get}).").format(backups_count=len(backups), last_created=last.created, get=backup_module.KIND_LABELS.get(last.kind, last.kind)))

    def _choose_backup_dir(self, _button):
        Gtk.FileDialog(title=_("Carpeta de las copias de seguridad")).select_folder(self, None, self._backup_dir_chosen)

    def _backup_dir_chosen(self, dialog, result):
        try:
            self.backup_entry.set_text(dialog.select_folder_finish(result).get_path())
        except GLib.Error:
            pass  # Selección cancelada.

    def _save_backup_settings(self, _button):
        self.settings.backup_dir = self.backup_entry.get_text().strip()
        self.settings.backup_keep = self.backup_keep.get_value_as_int()
        self.settings.save()
        self._refresh_backup_info()

    def _backup_now(self, _button):
        folder = self._backup_dir()
        if folder is None:
            return
        if self.indexing:
            self.backup_info.set_text(_("Hay una indexación en marcha: espera a que termine para copiar."))
            return
        self.backup_now_button.set_sensitive(False)
        self.backup_info.set_text(_("Copiando…"))

        def run():
            try:
                archive = backup_module.create(folder, backup_module.MANUAL, version=__version__)
            except backup_module.BackupError as error:
                later(self._backup_done, None, error)
            else:
                later(self._backup_done, archive, None)
        Thread(target=run, daemon=True).start()

    def _backup_done(self, archive, error):
        self.backup_now_button.set_sensitive(True)
        if error is not None:
            self.backup_info.set_text(_("No se pudo copiar: {error}").format(error=error))
            return
        self._refresh_backup_info()
        self.backup_info.set_text(_("Copia guardada: {archive_name}. {get_text}").format(archive_name=archive.name, get_text=self.backup_info.get_text()))

    # ---- Imágenes sin usar -------------------------------------------------------------------
    @staticmethod
    def _unused_pictures() -> list[Path] | None:
        return rpgimages.unused(settings.RPG_INDEX, (settings.HANDBOOK_INDEX,))

    def _refresh_pictures(self, done: str = ""):
        found = self._unused_pictures()
        self.pictures_button.set_sensitive(bool(found))
        self.convert_button.set_visible(bool(rpgimages.older(settings.RPG_INDEX, (settings.HANDBOOK_INDEX,))))
        if found is None:
            text = (_("No hay índice de tus libros del juego de rol, o no se entiende: no se toca ninguna imagen.")
                    if rpgimages.folder(settings.RPG_INDEX).exists() else _("No hay imágenes sin usar."))
        elif not found:
            text = _("No hay imágenes sin usar.")
        else:
            text = ngettext("{count} imagen sin usar ({size:.1f} MB).", "{count} imágenes sin usar ({size:.1f} MB).",
                            len(found)).format(count=len(found), size=_megabytes(found))
        self.pictures_info.set_text(f"{done} {text}" if done else text)

    def _pictures_in_use(self) -> bool:
        """Con el taller o el extractor abiertos puede haber una imagen elegida que aún no está en ninguna ficha."""
        return any(window is not None and window.get_visible()
                   for window in (getattr(self, "workshop", None), getattr(self, "extractor", None)))

    def _confirm_convert_pictures(self, _button):
        if self._pictures_in_use():
            self.pictures_info.set_text(_("Cierra antes el taller de fichas y la extracción de imágenes."))
            return
        found = rpgimages.older(settings.RPG_INDEX, (settings.HANDBOOK_INDEX,))
        if not found:
            self._refresh_pictures()
            return
        dialog = Gtk.AlertDialog(
            message=ngettext("¿Pasar {count} imagen a WebP?", "¿Pasar {count} imágenes a WebP?",
                             len(found)).format(count=len(found)),
            detail=_("Ahora ocupan {size:.1f} MB. Se pierde un detalle que a simple vista no se nota. Las originales "
                     "quedan como imágenes sin usar hasta que las mandes a la papelera.").format(size=_megabytes(found)),
            buttons=[_("Cancelar"), _("Convertir")], cancel_button=0, default_button=0, modal=True)

        def chosen(source, result):
            try:
                answer = source.choose_finish(result)
            except GLib.Error:
                return   # se cerró sin elegir
            if answer == 1:
                self._convert_pictures()
        dialog.choose(self, None, chosen)

    def _convert_pictures(self):
        if self._pictures_in_use():
            return
        self.convert_button.set_sensitive(False)
        self.pictures_button.set_sensitive(False)
        self.pictures_info.set_text(_("Convirtiendo…"))

        def done(text):
            self.convert_button.set_sensitive(True)
            self._refresh_pictures(text)

        def run():
            try:
                count, saved = rpgimages.to_webp(settings.RPG_INDEX, (settings.HANDBOOK_INDEX,))
            except (OSError, ValueError) as error:
                later(done, _("No se pudo convertir: {error}").format(error=error))
                return
            later(done, ngettext("{count} imagen en WebP, {size:.1f} MB menos.",
                                 "{count} imágenes en WebP, {size:.1f} MB menos.", count).format(
                count=count, size=saved / 1_000_000))
        Thread(target=run).start()

    def _confirm_clean_pictures(self, _button):
        if self._pictures_in_use():
            self.pictures_info.set_text(_("Cierra antes el taller de fichas y la extracción de imágenes."))
            return
        found = self._unused_pictures()
        if not found:
            self._refresh_pictures()
            return
        dialog = Gtk.AlertDialog(
            message=ngettext("¿Mandar {count} imagen sin usar a la papelera?",
                             "¿Mandar {count} imágenes sin usar a la papelera?", len(found)).format(count=len(found)),
            detail=_("Ocupan {size:.1f} MB y ninguna ficha las usa. Las que sí se usan no se tocan.").format(
                size=_megabytes(found)),
            buttons=[_("Cancelar"), _("A la papelera")], cancel_button=0, default_button=0, modal=True)

        def chosen(source, result):
            try:
                answer = source.choose_finish(result)
            except GLib.Error:
                return   # se cerró sin elegir
            if answer == 1:
                self._clean_pictures(found)
        dialog.choose(self, None, chosen)

    def _clean_pictures(self, asked: list[Path]):
        if self._pictures_in_use():
            return
        still = set(self._unused_pictures() or ())   # entre la pregunta y la respuesta puede haber cambiado
        gone, problem = 0, ""
        for picture in asked:
            if picture not in still:
                continue
            try:
                trash(picture)
                gone += 1
            except (GLib.Error, OSError) as error:
                problem = str(error)
        done = ngettext("{count} imagen a la papelera.", "{count} imágenes a la papelera.", gone).format(count=gone)
        if problem:
            done = _("{done} No se pudo con todas: {error}").format(done=done, error=problem)
        self._refresh_pictures(done)

    def _auto_backup(self, _window) -> bool:
        """Al cerrar: una copia automática si algo ha cambiado desde la última. La ventana desaparece al momento y la
        copia termina por detrás; la aplicación no sale hasta que está hecha. Nunca impide cerrar."""
        if self.closing:
            return True   # ya se está cerrando
        folder = self._backup_dir()
        if folder is None or self.indexing:
            return False
        try:
            if backup_module.unchanged_since_last(folder):
                return False
        except (backup_module.BackupError, OSError) as error:
            self._backup_failed(error)
            return False
        if self._layout_timer:   # un ancho recién movido, antes de copiar los ajustes
            GLib.source_remove(self._layout_timer)
            self._remember_layout()
        self.closing = True
        for other in Gtk.Window.list_toplevels():
            if other is not self and other.get_transient_for() is self:
                other.set_visible(False)
        self.set_visible(False)
        keep = self.settings.backup_keep

        def run():
            try:
                backup_module.create(folder, backup_module.AUTO, version=__version__)
                backup_module.prune(folder, keep)
            except (backup_module.BackupError, OSError) as error:
                self._backup_failed(error)
            finally:
                later(self.destroy)
        Thread(target=run).start()   # no es «daemon»: aunque algo cierre antes el bucle, la copia se termina
        return True

    @staticmethod
    def _backup_failed(error):
        print(_("Copia de seguridad automática fallida: {error}").format(error=error), file=sys.stderr)

    def _open_restore(self, _button):
        folder = self._backup_dir()
        if folder is None:
            return
        if self.indexing:
            self.backup_info.set_text(_("Hay una indexación en marcha: espera a que termine para restaurar."))
            return
        backups = backup_module.list_backups(folder)
        if not backups:
            self.backup_info.set_text(_("No hay copias que restaurar en esa carpeta."))
            return
        window = Gtk.Window(title=_("Restaurar una copia"), transient_for=self, modal=True, default_width=640,
                            default_height=460)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12,
                      margin_start=14, margin_end=14)
        window.set_child(box)
        box.append(Gtk.Label(xalign=0, wrap=True, label=(
            _("Elige la copia. Antes de sustituir nada se comprueba que está íntegra y se guarda una copia del "
            "estado actual («antes de restaurar»), por si te arrepientes."))))
        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        for info in backups:
            what = ", ".join(info.names)
            row = Gtk.Label(xalign=0, wrap=True, margin_top=4, margin_bottom=4, margin_start=6, label=(
                f"{info.created:%d/%m/%Y %H:%M:%S} · {backup_module.KIND_LABELS.get(info.kind, info.kind)} · "
                f"{info.size / 1_048_576:.1f} MB\n{what}"))
            listing.append(row)
        scroll = Gtk.ScrolledWindow(vexpand=True, has_frame=True)
        scroll.set_child(listing)
        box.append(scroll)
        info_label = Gtk.Label(xalign=0, wrap=True)
        box.append(info_label)
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel = icon_button(("process-stop-symbolic", "window-close-symbolic"), _("Cancelar"))
        restore = icon_button(("document-revert-symbolic", "edit-undo-symbolic"), _("Restaurar"), sensitive=False)
        restore.add_css_class("destructive-action")
        buttons.append(cancel)
        buttons.append(restore)
        box.append(buttons)
        cancel.connect("clicked", lambda _b: window.close())
        listing.connect("row-selected", lambda _l, row: restore.set_sensitive(row is not None))

        def do_restore(_button):
            row = listing.get_selected_row()
            if row is None:
                return
            archive = backups[row.get_index()].path
            restore.set_sensitive(False)
            cancel.set_sensitive(False)
            info_label.set_text(_("Restaurando…"))

            def run():
                try:
                    result = backup_module.restore(archive, version=__version__)
                except backup_module.BackupError as error:
                    later(failed, error)
                else:
                    later(done, result)

            def failed(error):
                info_label.set_text(_("No se ha restaurado nada: {error}").format(error=error))
                cancel.set_sensitive(True)
                restore.set_sensitive(True)

            def done(result):
                window.close()
                self._reload_settings()
                self._refresh_gcd()
                self._refresh_marvel()
                self._refresh_tebeosfera()
                self._handbook_index = None   # el restaurado: con el de antes en memoria, se escribiría encima
                self._refresh_handbook()
                self._rpg_index = None
                self._refresh_rpg()
                self._refresh_library()
                self._refresh_backup_info()
                self.backup_info.set_text(
                    _("Restaurado: {result_restored}. Estado anterior guardado en «{name}».").format(result_restored=', '.join(result.restored), name=result.safety.name if result.safety else _("ninguna copia (no había datos)")))
            Thread(target=run, daemon=True).start()
        restore.connect("clicked", do_restore)
        window.present()
