"""Lo que las fichas del Handbook repiten, ya en español y sin consultar a nadie: sus apartados, sus etiquetas y los
valores más comunes. Lo que no esté aquí se queda en inglés hasta que lo traduzca tu asistente."""
import difflib
import re

from .handbook import Section

TITLES = {"Biographical data": "Datos biográficos", "Physical description": "Descripción física",
          "Powers and abilities": "Poderes y habilidades", "Paraphernalia": "Parafernalia",
          "Bibliography": "Bibliografía"}

LABELS = {
    # datos biográficos
    "Real name": "Nombre real", "Other current aliases": "Otros alias actuales", "Former aliases": "Alias anteriores",
    "Dual identity": "Doble identidad", "Current occupation": "Ocupación actual",
    "Former occupation": "Ocupación anterior", "Former occupations": "Ocupaciones anteriores",
    "Citizenship": "Ciudadanía", "Citizenship (if applicable)": "Ciudadanía (si procede)",
    "Legal status": "Situación legal", "Place of birth": "Lugar de nacimiento", "Marital status": "Estado civil",
    "Known relatives": "Familiares conocidos", "Known confidants": "Confidentes conocidos",
    "Known allies": "Aliados conocidos", "Major allies": "Principales aliados", "Major enemies": "Principales enemigos",
    "Usual base of operations": "Base de operaciones habitual",
    "Former base of operations": "Base de operaciones anterior",
    "Former bases of operations": "Bases de operaciones anteriores",
    "Current group membership": "Grupos a los que pertenece", "Former group membership": "Grupos a los que perteneció",
    "Extent of education": "Nivel de estudios", "Education": "Estudios", "Extent of programming": "Programación",
    # los que han muerto o han sido destruidos
    "Aliases at time of death": "Alias al morir", "Other aliases at time of death": "Otros alias al morir",
    "Occupation at time of death": "Ocupación al morir", "Base of operations at time of death": "Base de operaciones al morir",
    "Group membership at time of death": "Grupos al morir", "Known confidants at time of death": "Confidentes al morir",
    "Place of death": "Lugar de la muerte", "Cause of death": "Causa de la muerte",
    "Aliases at time of destruction": "Alias al ser destruido",
    "Occupation at time of destruction": "Ocupación al ser destruido",
    "Base of operations at time of destruction": "Base de operaciones al ser destruido",
    "Group membership at time of destruction": "Grupos al ser destruido",
    "Place of destruction": "Lugar de la destrucción", "Cause of destruction": "Causa de la destrucción",
    "Place of creation": "Lugar de creación", "Place of construction": "Lugar de construcción",
    "Place of origin": "Lugar de origen",
    # seres y grupos
    "Population": "Población", "Government": "Gobierno", "Technology level": "Nivel tecnológico",
    "Cultural traits": "Rasgos culturales", "Leaders": "Líderes",
    "Names of other representatives": "Nombres de otros representantes",
    # descripción física
    "Height": "Altura", "Weight": "Peso", "Eyes": "Ojos", "Hair": "Pelo",
    "Other distinguishing features": "Otros rasgos distintivos", "Optical imaging sensors": "Sensores ópticos",
    "Feathers": "Plumas", "Note": "Nota",
    # poderes y habilidades
    "Intelligence": "Inteligencia", "Strength": "Fuerza", "Speed": "Velocidad", "Flight speed": "Velocidad de vuelo",
    "Air speed": "Velocidad en el aire", "Water speed": "Velocidad en el agua", "Stamina": "Aguante",
    "Durability": "Resistencia", "Agility": "Agilidad", "Reflexes": "Reflejos",
    "Fighting skills": "Habilidades de combate", "Special skills": "Habilidades especiales",
    "Special skills and abilities": "Habilidades y aptitudes especiales",
    "Superhuman physical powers": "Poderes físicos sobrehumanos",
    "Superhuman mental powers": "Poderes mentales sobrehumanos", "Special limitations": "Limitaciones especiales",
    "Source of superhuman powers": "Origen de los poderes sobrehumanos",
    "Source of superhuman power": "Origen del poder sobrehumano",
    # parafernalia
    "Costume specifications": "Características del traje", "Personal weaponry": "Armamento personal",
    "Special weaponry": "Armamento especial", "Other accessories": "Otros accesorios", "Transportation": "Transporte",
    "Design and manufacture of paraphernalia": "Diseño y fabricación de la parafernalia",
    "Design and manufacture of monster": "Diseño y fabricación del monstruo",
    # bibliografía
    "First appearance": "Primera aparición", "Origin issue": "Número de origen", "Origin issues": "Números de origen",
    "Significant issues": "Números destacados",
}

# valores enteros que no dependen del contexto; en los demás casos decide quien traduzca
VALUES = {
    "none": "Ninguno", "none known": "Ninguno conocido", "none revealed": "Ninguno revelado",
    "unrevealed": "Sin revelar", "unknown": "Desconocido", "not applicable": "No procede",
    "inapplicable": "No procede", "same": "Igual", "same as above": "Igual que arriba",
    "single": "Soltero/a", "married": "Casado/a", "divorced": "Divorciado/a", "widowed": "Viudo/a",
    "normal": "Normal", "above normal": "Superior a lo normal", "no criminal record": "Sin antecedentes penales",
    "blue": "Azul", "brown": "Castaño", "black": "Negro", "green": "Verde", "red": "Rojo", "blond": "Rubio",
    "blonde": "Rubio", "white": "Blanco", "gray": "Gris", "grey": "Gris",
}


def canonical(label: str) -> str:
    """La etiqueta tal como la escribe el libro: corrige los deslices de la lectura («Srigin issue»). Solo para las que
    no se conocen y se parecen mucho a una conocida."""
    if label in LABELS:
        return label
    close = difflib.get_close_matches(label, LABELS, n=1, cutoff=0.88)
    return close[0] if close else label


def common(value: str) -> str:
    """El valor en español si es de los que se repiten; vacío si no."""
    return VALUES.get(value.strip().rstrip(".").lower(), "")


# 6' 2", 5' 9 1/2" o 6'. Si detrás de los pies queda un número que no se entiende como pulgadas, no se convierte nada:
# vale más una medida sin convertir que una falsa
_FEET = re.compile(r"(?<![\d.,])(\d{1,3}) ?['’′]"
                   r"(?:(?: ?(\d{1,2}(?:\.\d+)?)(?: ?(½|1/2))? ?(?:[\"”″]|''))|(?! ?\d))")
_MARK = re.compile(r"\d ?['’′\"”″°]")   # una marca de pies o pulgadas que se ha quedado sin entender
_WEIGHT = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?) ?([lI1|]bs?\b\.?|pounds?\b|tons?\b)", re.IGNORECASE)
# la lectura confunde la «l» de «lbs» con una «I», un «1» o una barra
_UNITS_ONLY = re.compile(r"(?:\d|[.,;()/ -]|\b(?:m|kg|t)\b)+")
MEASURES = ("Height", "Weight")


def _number(value: float, decimals: int) -> str:
    return f"{value:.{decimals}f}".replace(".", ",")


def metric(label: str, value: str) -> str:
    """La altura y el peso en el sistema métrico, calculados aquí: pies y pulgadas a metros, libras a kilos y toneladas
    de EE. UU. a toneladas. Lo que no se reconozca queda como estaba, y las demás etiquetas no se tocan."""
    if canonical(label) not in MEASURES:
        return value
    heights = _FEET.sub(lambda m: _number((int(m[1]) * 12 + float(m[2] or 0) + (0.5 if m[3] else 0)) * 0.0254, 2)
                        + " m", value)
    if not _MARK.search(heights):   # todo o nada: a medias saldría un dato falso («6' 8 '» -> «6' 2,44 m»)
        value = heights

    def weight(found):
        amount = float(found[1].replace(",", ""))
        if found[2].lower().startswith("ton"):
            return _number(amount * 0.90718474, 1) + " t"
        kilos = amount * 0.45359237
        return _number(kilos, 0 if kilos >= 10 else 1) + " kg"
    return _WEIGHT.sub(weight, value)


def resolved(label: str, value: str) -> str:
    """El valor en español si no hace falta traductor (se repite, o es solo una medida); vacío si lo hace."""
    if known := common(value):
        return known
    converted = metric(label, value)
    return converted if converted != value and _UNITS_ONLY.fullmatch(converted) else ""


def pending(sections: list[Section]) -> list[tuple[str, str]]:
    """Los (etiqueta, valor) que quedan por traducir, en orden; las medidas van ya convertidas."""
    return [(label, metric(label, value)) for section in sections for label, value in section.fields
            if value and not resolved(label, value)]


def localize(sections: list[Section], values: list[str] | None = None) -> list[Section]:
    """La ficha con lo que se sabe en español. `values`: los pendientes ya traducidos, en el orden de `pending`."""
    rest = iter(values or [])
    found = []
    for section in sections:
        fields = []
        for label, value in section.fields:
            shown = resolved(label, value) or (next(rest, metric(label, value)) if value else value)
            name = canonical(label)
            fields.append((LABELS.get(name, label), shown))
        found.append(Section(TITLES.get(section.title, section.title), fields))
    return found
