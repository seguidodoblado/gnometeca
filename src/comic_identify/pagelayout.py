"""Las cuentas de la ventana de páginas (sin interfaz): dónde queda cada una, apiladas y centradas, y cuánto hay que
desplazarse para que al cambiar el zoom no se mueva lo que hay bajo el ratón."""
from collections.abc import Sequence

GAP = 12                          # entre una página y la siguiente
MIN_ZOOM, MAX_ZOOM = 0.08, 4.0
STEP = 1.15                       # cada muesca de la rueda

Size = tuple[int, int]


def scaled(size: Size, zoom: float) -> Size:
    return max(1, round(size[0] * zoom)), max(1, round(size[1] * zoom))


def clamp(zoom: float) -> float:
    return min(MAX_ZOOM, max(MIN_ZOOM, zoom))


def fit_width(sizes: Sequence[Size], width: int) -> float:
    """El zoom con el que la página más ancha ocupa todo el ancho."""
    return clamp(width / max(w for w, _h in sizes))


def whole_page(size: Size, room: Size) -> float:
    """El zoom con el que la página entera cabe en `room`."""
    return clamp(min(room[0] / size[0], room[1] / size[1]))


def view_size(sizes: Sequence[Size], first: int, room: Size, margin: int, least: int) -> Size:
    """Lo que debe medir la zona de las páginas, sin pasar de `room`: justo lo que ocupa la página `first` entera y, con
    más páginas, todo el alto que haga falta para seguir con las siguientes. `margin`: el aire a los lados."""
    zoom = whole_page(sizes[first], (room[0] - margin, room[1]))
    width = max(least, round(scaled(sizes[first], zoom)[0]) + margin)
    return min(width, room[0]), min(room[1], content(sizes, zoom)[1])


def content(sizes: Sequence[Size], zoom: float) -> Size:
    shown = [scaled(size, zoom) for size in sizes]
    return max(w for w, _h in shown), sum(h for _w, h in shown) + GAP * (len(shown) - 1)


def origin(sizes: Sequence[Size], zoom: float, index: int, view_width: int) -> tuple[float, float]:
    """La esquina de la página `index`: cada una centrada en lo más ancho entre el contenido y la ventana."""
    wide = max(content(sizes, zoom)[0], view_width)
    top = sum(scaled(size, zoom)[1] + GAP for size in sizes[:index])
    return (wide - scaled(sizes[index], zoom)[0]) / 2, top


def locate(sizes: Sequence[Size], zoom: float, view_width: int, x: float, y: float) -> tuple[int, float, float]:
    """Qué hay en el punto (x, y) del contenido: la página (la anterior, si es un hueco) y la posición dentro de ella,
    de 0 a 1 (fuera de ese margen, si el punto queda a un lado)."""
    index = 0
    for number in range(len(sizes)):
        if y >= origin(sizes, zoom, number, view_width)[1]:
            index = number
    left, top = origin(sizes, zoom, index, view_width)
    width, height = scaled(sizes[index], zoom)
    return index, (x - left) / width, (y - top) / height


def zoomed_scroll(sizes: Sequence[Size], old: float, new: float, view: Size, scroll: tuple[float, float],
                  pointer: tuple[float, float]) -> tuple[float, float]:
    """El desplazamiento tras pasar del zoom `old` al `new` para que bajo `pointer` (en la ventana) siga lo mismo, sin
    salirse del contenido."""
    index, fx, fy = locate(sizes, old, view[0], scroll[0] + pointer[0], scroll[1] + pointer[1])
    left, top = origin(sizes, new, index, view[0])
    width, height = scaled(sizes[index], new)
    total = content(sizes, new)
    return tuple(min(max(0.0, at - mouse), max(0.0, whole - seen))
                 for at, mouse, whole, seen in zip((left + fx * width, top + fy * height), pointer, total, view,
                                                   strict=True))
