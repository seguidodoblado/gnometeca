"""Los poderes de ComicVine por familias (sin interfaz). La lista de ComicVine es cerrada y en inglés, con sus erratas
(«Chemical Absorbtion», «Reality Manpulation»): se reconocen por ese nombre. Están los 128
de su recurso `/powers` (2026-12-04), que no dice la familia; los que añada después van a «otros»."""
from collections.abc import Sequence

GROUPS = {
    "body": ("Adaptive", "Agility", "Berserker Strength", "Chameleon", "Chemical Absorbtion", "Chemical Absorption",
             "Chemical Secretion", "Claws", "Controlled Bone Growth", "Density Control", "Duplication", "Elasticity",
             "Enhance Mutation", "Feral", "Genetic Manipulation", "Healing", "Immortal", "Invisibility",
             "Invulnerability", "Longevity", "Phasing / Ghost", "Pheromone Control", "Poisonous", "Power Mimicry",
             "Prehensile Hair", "Shape Shifter", "Size Manipulation", "Stamina", "Sub-Mariner", "Super Eating",
             "Super Strength"),
    "mind": ("Animal Control", "Danger Sense", "Emotion Control", "Empathy", "Hypnosis", "Illusion Casting",
             "Intellect", "Mesmerize", "Possession", "Postcognition", "Precognition", "Psionic", "Psychic",
             "Psychometry", "Radar Sense", "Super Hearing", "Super Sight", "Super Smell", "Synaesthesia",
             "Technopathy", "Telekinesis", "Telepathy", "Voice-induced Manipulation"),
    "energy": ("Blast Power", "Darkness Manipulation", "Earth Manipulation", "Electricity Control",
               "Electronic Disruption", "Electronic interaction", "Energy Absorption", "Energy Based Constructs",
               "Energy Manipulation", "Energy Shield", "Energy-Enhanced Strike", "Fire Control", "Flame Breath",
               "Force Field", "Gravity control", "Heat Generation", "Heat Vision", "Holographic Projection",
               "Ice Breath", "Ice Control", "Inertia Absorption", "Light Projection", "Magnetism",
               "Matter Absorption", "Plant Control", "Radiation", "Sand manipulation", "Sonic Scream",
               "Vibration Wave", "Water Control", "Weather Control", "Willpower-Based Constructs", "Wind Bursts"),
    "mystic": ("Astral Projection", "Blood Control", "Cosmic Awareness", "Darkforce Manipulation", "Death Touch",
               "Dimensional Manipulation", "Divine Powers", "Hellfire Control", "Magic", "Necromancy",
               "Penance Stare", "Probability Manipulation", "Reality Manipulation", "Reality Manpulation",
               "Sense Death", "Shadowmeld", "Siphon Abilities", "Siphon Lifeforce", "Soul Absorption",
               "Time Manipulation", "Vampirism"),
    "movement": ("Flight", "Levitation", "Super Speed", "Teleport", "Time Travel", "Wall Clinger", "Webslinger"),
    "combat": ("Escape Artist", "Marksmanship", "Stealth", "Swordsmanship", "Tracking", "Unarmed Combat",
               "Weapon Master"),
    "gear": ("Animation", "Gadgets", "Implants", "Insanely Rich", "Leadership", "Omni-lingual", "Power Item",
             "Power Suit"),
}
OTHER = "other"
_FAMILY = {name.casefold(): family for family, names in GROUPS.items() for name in names}


def family(english: str) -> str:
    return _FAMILY.get(english.strip().casefold(), OTHER)


def split(line: str) -> list[str]:
    """Los poderes de la línea «Powers: a, b, c»."""
    return [name.strip() for name in line.partition(":")[2].split(",") if name.strip()]


def grouped(english: Sequence[str], shown: Sequence[str]) -> list[tuple[str, list[tuple[str, str]]]]:
    """(familia, [(como se ve, en inglés)]) en el orden de `GROUPS`. Si la traducción no trae los mismos que el
    original, no se sabe cuál es cuál: se clasifica por lo que se ve."""
    pairs = zip(shown, english if len(english) == len(shown) else shown, strict=True)
    found: dict[str, list[tuple[str, str]]] = {}
    for name, source in dict.fromkeys(pairs):
        found.setdefault(family(source), []).append((name, source))
    return [(key, found[key]) for key in (*GROUPS, OTHER) if key in found]
