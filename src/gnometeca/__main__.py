import sys


def main() -> None:
    import os

    from . import i18n, legacy
    for note in legacy.migrate():   # antes de leer los ajustes: si vienes del nombre anterior, tus datos pasan a la carpeta nueva
        print(f"gnometeca: {note}", file=sys.stderr)
    from .settings import Settings
    # El idioma de Ajustes manda; con «Sistema» se recupera el $LANGUAGE original (los reinicios lo heredan)
    original = os.environ.setdefault("GNOMETECA_SYSTEM_LANGUAGE", os.environ.get("LANGUAGE", ""))
    language = Settings.load().language or original
    if language:
        os.environ["LANGUAGE"] = language
    else:
        os.environ.pop("LANGUAGE", None)
    i18n.install()
    from .cli import dispatch
    image = dispatch(sys.argv[1:])   # las órdenes de texto terminan aquí, sin cargar GTK
    from .ui.gui import run_gui
    run_gui(image)


if __name__ == "__main__":
    main()
