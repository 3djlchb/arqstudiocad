"""The predefined designs of a table (ADR 0069 D6): the families of the core,
each in the colors of the gallery, their names, and those the user keeps."""

import json
from collections.abc import Iterable
from typing import NamedTuple, TypedDict

from arqstudiocad.i18n import tr

type Rgb = tuple[int, int, int]
#: A family, as the core names it, and a color.
type Design = tuple[str, Rgb]

#: The families of each group of the gallery, as the core names them.
GROUPS = {
    "light": ("light1", "light2", "light3"),
    "medium": ("medium1", "medium2", "medium3"),
    "dark": ("dark1", "dark2"),
}
#: The colors of the gallery, by name.
COLORS: dict[str, Rgb] = {
    "black": (0x26, 0x26, 0x26),
    "blue": (0x4A, 0x90, 0xD0),
    "orange": (0xE8, 0x76, 0x2C),
    "gray": (0x9A, 0x9A, 0x9A),
    "yellow": (0xF0, 0xB4, 0x00),
    "indigo": (0x3F, 0x67, 0xBE),
    "green": (0x69, 0xA6, 0x44),
}
#: The one a color is given to in a table with none.
FIRST: Design = ("medium1", COLORS["blue"])


class LookOptions(TypedDict):
    """Which parts of its design a table shows."""

    header: bool
    bands: bool
    columns: bool
    first: bool
    last: bool


#: What a new table shows.
USUAL: LookOptions = {
    "header": True,
    "bands": True,
    "columns": False,
    "first": False,
    "last": False,
}


class TableLook(TypedDict):
    """A table's design, the table style it had before, and what it shows;
    None when its table style has no such parts."""

    design: Design | None
    base: str | None
    options: LookOptions | None


class Kept(NamedTuple):
    """A design of the user's."""

    name: str
    design: Design


def group_names() -> dict[str, str]:
    """The groups of the gallery, as it names them."""
    return {
        "light": tr("Light Designs"),
        "medium": tr("Medium Designs"),
        "dark": tr("Dark Designs"),
    }


def hex_of(color: Rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*color)


def design_name(design: Design) -> str:
    """What the interface calls ``design``, and its table style: no commas,
    which a table style's name cannot have."""
    family, color = design
    names = {
        "black": tr("black"),
        "blue": tr("blue"),
        "orange": tr("orange"),
        "gray": tr("gray"),
        "yellow": tr("yellow"),
        "indigo": tr("indigo"),
        "green": tr("green"),
    }
    known = next((names[name] for name, each in COLORS.items() if each == color), hex_of(color))
    number = family[-1]
    match family[:-1]:
        case "light":
            return tr("Light {number} {color}", number=number, color=known)
        case "medium":
            return tr("Medium {number} {color}", number=number, color=known)
        case _:
            return tr("Dark {number} {color}", number=number, color=known)


def group_designs(group: str) -> list[Design]:
    """Those of a group: a row for each family."""
    return [(family, color) for family in GROUPS[group] for color in COLORS.values()]


def read_kept(text: object) -> list[Kept]:
    """The user's designs, from what the settings keep; what is damaged is
    left out."""
    try:
        said = json.loads(text) if isinstance(text, str) else []
    except ValueError:
        return []
    families = {family for group in GROUPS.values() for family in group}
    kept = []
    for each in said if isinstance(said, list) else []:
        match each:
            case [str(name), str(family), [int(r), int(g), int(b)]] if family in families:
                if name and all(0 <= channel <= 255 for channel in (r, g, b)):
                    kept.append(Kept(name, (family, (r, g, b))))
    return kept


def write_kept(kept: Iterable[Kept]) -> str:
    """What the settings keep of the user's designs."""
    return json.dumps([[each.name, each.design[0], list(each.design[1])] for each in kept])


def next_name(kept: Iterable[Kept]) -> str:
    """The name of the user's next design."""
    taken = {each.name for each in kept}
    number = 1
    while (name := tr("My design {number}", number=number)) in taken:
        number += 1
    return name


__all__ = [
    "COLORS",
    "FIRST",
    "GROUPS",
    "USUAL",
    "Design",
    "Kept",
    "LookOptions",
    "Rgb",
    "TableLook",
    "design_name",
    "group_designs",
    "group_names",
    "hex_of",
    "next_name",
    "read_kept",
    "write_kept",
]
