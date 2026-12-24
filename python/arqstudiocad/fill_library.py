"""The user's own colors and gradients for the hatches (ADR 0070 D2): one
JSON file in their settings folder, for every drawing, beside that of their
patterns. The files they are exported to are the same.

It is read defensively: what is right is taken, and a file with something
wrong in it is kept under another name before it is written again."""

import json
import logging
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from arqstudiocad.core import CadColor, CadError
from arqstudiocad.hatch_settings import GRADIENTS, GradientFill, SolidFill
from arqstudiocad.user_files import keep_aside, write_whole

_log = logging.getLogger(__name__)

#: The file in the user's settings folder.
FILLS_FILE = "hatch_fills.json"
#: The file's format, written in it.
FORMAT = 1
#: The longest a name is.
MAX_NAME = 60


@dataclass
class FillLibrary:
    """The user's colors and gradients, and whether their file was read
    whole."""

    solids: list[SolidFill] = field(default_factory=list)
    gradients: list[GradientFill] = field(default_factory=list)
    readable: bool = True


def load(path: Path) -> FillLibrary:
    """What is kept in ``path``: nothing when it does not exist, what is
    right when something in it is not (logged)."""
    try:
        library = read(path)
    except FileNotFoundError:
        return FillLibrary()
    except (OSError, ValueError):
        _log.warning("The hatch colors %s could not be read", path, exc_info=True)
        return FillLibrary(readable=False)
    if not library.readable:
        _log.warning("Something is wrong in the hatch colors %s", path)
    return library


def save(library: FillLibrary, path: Path) -> None:
    """Writes ``library`` to ``path`` whole or not at all; OSError when it
    cannot be."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not library.readable:
        keep_aside(path)
        library.readable = True
    write(library.solids, library.gradients, path)


def read(path: Path) -> FillLibrary:
    """What ``path`` has; ValueError when it is not one of these files,
    OSError when it cannot be read."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, Mapping) or data.get("format") != FORMAT:
        raise ValueError("format")
    library = FillLibrary()
    for each in _list(data, "solids", library):
        _add(library.solids, each, _solid, library)
    for each in _list(data, "gradients", library):
        _add(library.gradients, each, _gradient, library)
    return library


def write(solids: Iterable[SolidFill], gradients: Iterable[GradientFill], path: Path) -> None:
    """Writes them to ``path``; OSError when it cannot be."""
    write_whole(
        path,
        {
            "format": FORMAT,
            "solids": [{"name": s.name, "color": _color_data(s.color)} for s in solids],
            "gradients": [
                {
                    "name": g.name,
                    "figure": g.figure,
                    "colors": [_color_data(color) for color in g.colors],
                    "angle": g.angle,
                    "centered": g.centered,
                }
                for g in gradients
            ],
        },
    )


def clean_name(text: str) -> str:
    """``text`` as a name: without what is not seen, nor spaces around."""
    return "".join(c for c in " ".join(text.split()) if c.isprintable())[:MAX_NAME].strip()


def same_name(one: str, other: str) -> bool:
    """Whether they are the same name, whatever the letters' case."""
    return one.casefold() == other.casefold()


def free_name(name: str, taken: Iterable[str]) -> str:
    """``name``, or it with the first number nobody of ``taken`` has."""
    used = {each.casefold() for each in taken}
    found, number = name, 1
    while found.casefold() in used:
        number += 1
        after = f" ({number})"
        found = name[: MAX_NAME - len(after)].rstrip() + after
    return found


# What is in a file.


def _list(data: Mapping[str, Any], key: str, library: FillLibrary) -> Sequence[Any]:
    found = data.get(key, [])
    if isinstance(found, list):
        return found
    library.readable = False
    return []


def _add[F: (SolidFill, GradientFill)](
    found: list[F], data: Any, made: Any, library: FillLibrary
) -> None:
    """Adds what ``made`` makes of ``data``, if it is right."""
    try:
        fill = made(data)
        if any(same_name(fill.name, each.name) for each in found):
            raise ValueError("repeated")
    except (CadError, KeyError, TypeError, ValueError, OverflowError):
        library.readable = False
        return
    found.append(fill)


def _solid(data: Any) -> SolidFill:
    return SolidFill(_name(data["name"]), _color(data["color"]))


def _gradient(data: Any) -> GradientFill:
    first, second = data["colors"]
    figure, angle, centered = data["figure"], float(data["angle"]), data["centered"]
    if figure not in GRADIENTS or not math.isfinite(angle) or not isinstance(centered, bool):
        raise ValueError("gradient")
    return GradientFill(
        _name(data["name"]), figure, (_color(first), _color(second)), angle, centered
    )


def _name(text: Any) -> str:
    if not isinstance(text, str) or not text or clean_name(text) != text:
        raise ValueError("name")
    return text


def _color(data: Any) -> CadColor:
    if "index" in data:
        return CadColor.from_index(data["index"])
    red, green, blue = data["rgb"]
    return CadColor.from_rgb(red, green, blue)


def _color_data(color: CadColor) -> dict[str, Any]:
    if color.index is not None:
        return {"index": color.index}
    return {"rgb": list(color.display_rgb())}
