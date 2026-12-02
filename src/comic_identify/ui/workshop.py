"""Cómo se abre el taller de fichas desde la ventana principal: uno solo, en la ficha que se pide."""
from .taller import Workshop


class WorkshopMixin:
    def _open_workshop(self, path: str | None = None, pages: list[int] | None = None):
        """Abre el taller (o lo trae al frente) y, si se indica, en esa ficha."""
        shop = getattr(self, "workshop", None)
        if shop is None or not shop.get_visible():
            self.workshop = shop = Workshop(self, on_saved=self._workshop_saved)
        shop.present()
        if path is not None:
            shop.show_entry(path, pages or [])

    def _workshop_saved(self):
        """Tras guardar en el taller: la ficha que se está viendo se pone al día."""
        buttons = getattr(self, "_cat_source_buttons", {})
        if buttons.get("Juego de rol") is not None and buttons["Juego de rol"].get_active() \
                and self.preview_stack.get_visible_child_name() == "catalog":
            self._cat_show_rpg()
