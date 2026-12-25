"""Custom palettes, as AutoCAD's tool palettes (ADR 0058 D5 to D8): the
user's own palettes of tools, each tool a button that does one thing, and
palette groups, one shown at a time.

The tools are of five kinds:
- a command, run as AutoCAD's macro (``^C^C_LINE``: cancel, then LINE);
- a block, inserted through INSERT, from the drawing or from a file;
- a hatch, made through HATCH as the tool says (ADR 0070 D5);
- a text, a heading between tools;
- a separator, a line between tools.

They are the user's, for every session and workspace, kept in one JSON
file (D8), and taken to another computer by exporting some of them to a
file of the same form and importing it there (D14). The file is read
defensively: a tool of a kind this version does not know is kept as it
was, shown greyed with the reason, and written back unchanged; a file that
cannot be read is left alone and the user starts with none, never with
the file overwritten."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any, Literal, cast

from arqstudiocad.user_files import keep_aside, write_whole

_log = logging.getLogger(__name__)

#: The kinds of tool.
COMMAND, BLOCK, HATCH, TEXT, SEPARATOR = "command", "block", "hatch", "text", "separator"
KINDS = (COMMAND, BLOCK, HATCH, TEXT, SEPARATOR)
#: How a palette shows its tools: icons only, icons with their names, a list.
ICONS, ICONS_TEXT, LIST = "icons", "icons_text", "list"
VIEW_STYLES = (ICONS, ICONS_TEXT, LIST)
#: The icons' sizes in pixels: small, medium, large.
ICON_SIZES = (16, 24, 32)
#: The file in the user's settings folder they are kept in (D8).
PALETTES_FILE = "custom_palettes.json"
#: The file's format, written in it.
FORMAT = 1
#: The first group, which holds every palette.
ALL_GROUP = 1


@dataclass(frozen=True)
class ToolHatch:
    """What a hatch tool fills with, beside the ``pattern``, the ``scale``,
    the angle (``rotation``), the ``color`` and the ``layer`` of its
    :class:`Tool`, of which no color or no layer is the current one.

    A pattern that does not come with the application is kept whole:
    ``about``, ``notes`` and ``lines``, each its angle, its base, how far the
    next one is, along and across, and its dashes. Colors are typed as in
    the command line, "" for none; transparencies are in percent, None as the
    layer's, or as the hatch's behind it."""

    fill: Literal["solid", "gradient", "pattern", "lines"] = "pattern"
    #: The scale is the one that suits the pattern in each drawing.
    automatic: bool = True
    about: str = ""
    notes: tuple[str, ...] = ()
    lines: tuple[tuple[float, ...], ...] = ()
    spacing: float = 1.0
    double: bool = False
    gradient: str = "LINEAR"
    colors: tuple[str, str] = ("63,110,140", "255,255,255")
    centered: bool = True
    background: str = ""
    background_transparency: int | None = None
    transparency: int | None = None
    islands: Literal["normal", "outer", "ignore"] = "normal"

    def to_json(self) -> dict[str, Any]:
        """All but the scale, which the tool says; what is as usual is not
        written."""
        usual = ToolHatch()
        return {
            each.name: value
            for each in fields(self)
            if each.name != "automatic"
            and (value := getattr(self, each.name)) != getattr(usual, each.name)
        }

    @staticmethod
    def from_json(data: Mapping[str, Any]) -> ToolHatch:
        """What a tool's ``data`` says; ValueError when it cannot be so."""
        # Not at start-up, but for whoever has such a tool.
        from arqstudiocad.hatch_settings import GRADIENTS

        usual = ToolHatch()
        spacing = _number(data, "spacing", usual.spacing)
        colors = _texts(data, "colors", usual.colors)
        scale = data.get("scale")
        if (
            spacing <= 0
            or len(colors) != 2
            or (scale is not None and _number(data, "scale", 1) <= 0)
        ):
            raise ValueError("hatch")
        return ToolHatch(
            fill=cast(Any, _one_of(data, "fill", FILLS)),
            automatic=scale is None,
            about=_text(data, "about"),
            notes=_texts(data, "notes", ()),
            lines=tuple(_line(line) for line in _items(data.get("lines"))),
            spacing=spacing,
            double=data.get("double") is True,
            gradient=_one_of(data, "gradient", GRADIENTS),
            colors=(colors[0], colors[1]),
            centered=data.get("centered") is not False,
            background=_text(data, "background"),
            background_transparency=_percent(data, "background_transparency"),
            transparency=_percent(data, "transparency"),
            islands=cast(Any, _one_of(data, "islands", ISLANDS)),
        )


#: What a hatch tool may say of its fill and of its islands, the usual one
#: first.
FILLS = ("pattern", "solid", "gradient", "lines")
ISLANDS = ("normal", "outer", "ignore")


@dataclass(frozen=True)
class Tool:
    """One tool of a palette. ``label`` is its name on the palette;
    the rest is what its kind uses: a command's ``macro``; a block's
    ``block``, the file it comes from (``source``, empty for the drawing),
    ``scale``, ``rotation`` in degrees and ``explode``; a hatch's
    ``pattern``, ``scale``, ``rotation`` (its angle), ``layer``, ``color``
    and the rest of its ``hatch``. A command's or a block's ``layer`` and
    ``color`` (``ByLayer``, ``ByBlock``, an index or ``r,g,b``) are
    those of the object it was dragged from: kept, and used once the core can
    set them for one command (D14). ``raw`` keeps a tool of an unknown kind
    as it was read."""

    kind: str
    label: str = ""
    macro: str = ""
    block: str = ""
    source: str = ""
    pattern: str = ""
    scale: float = 1.0
    rotation: float = 0.0
    explode: bool = False
    layer: str = ""
    color: str = ""
    hatch: ToolHatch | None = None
    raw: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.kind == HATCH and self.hatch is None and self.raw is None:
            # Said by its pattern alone: at the scale it says.
            object.__setattr__(self, "hatch", ToolHatch(automatic=False))

    @property
    def known(self) -> bool:
        return self.kind in KINDS and self.raw is None

    def to_json(self) -> dict[str, Any]:
        if self.raw is not None:
            return dict(self.raw)
        data: dict[str, Any] = {"kind": self.kind}
        if self.kind != SEPARATOR:
            data["label"] = self.label
        if self.kind == COMMAND:
            data["macro"] = self.macro
        elif self.kind == BLOCK:
            data |= {
                "block": self.block,
                "source": self.source,
                "scale": self.scale,
                "rotation": self.rotation,
                "explode": self.explode,
            }
        elif self.kind == HATCH:
            hatch = self.hatch or ToolHatch()
            scale = None if hatch.automatic else self.scale
            data |= {"pattern": self.pattern, "scale": scale, "rotation": self.rotation}
            data |= hatch.to_json()
        if self.kind in (COMMAND, BLOCK, HATCH):
            data |= {k: v for k, v in (("layer", self.layer), ("color", self.color)) if v}
        return data

    @staticmethod
    def from_json(data: object) -> Tool:
        """A tool read back; one this version cannot use is kept as read."""
        if not isinstance(data, Mapping):
            return Tool("unknown", raw={"value": data})
        kind = data.get("kind")
        if kind not in KINDS:
            return Tool(str(kind), label=str(data.get("label", "")), raw=dict(data))
        try:
            hatch = ToolHatch.from_json(data) if kind == HATCH else None
            automatic = hatch is not None and hatch.automatic
            return Tool(
                kind,
                label=_text(data, "label"),
                macro=_text(data, "macro"),
                block=_text(data, "block"),
                source=_text(data, "source"),
                pattern=_text(data, "pattern"),
                scale=1.0 if automatic else _number(data, "scale", 1.0),
                rotation=_number(data, "rotation", 0.0),
                explode=bool(data.get("explode", False)),
                layer=_text(data, "layer"),
                color=_text(data, "color"),
                hatch=hatch,
            )
        except ValueError:
            return Tool(str(kind), label=str(data.get("label", "")), raw=dict(data))


def _text(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ValueError(key)
    return value


def _number(data: Mapping[str, Any], key: str, default: float) -> float:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValueError(key)
    return float(value)


def _texts(data: Mapping[str, Any], key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = data.get(key, default)
    if not isinstance(value, list | tuple) or not all(isinstance(each, str) for each in value):
        raise ValueError(key)
    return tuple(value)


def _one_of(data: Mapping[str, Any], key: str, known: tuple[str, ...]) -> str:
    value = data.get(key, known[0])
    if value not in known:
        raise ValueError(key)
    return str(value)


def _percent(data: Mapping[str, Any], key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 90:
        raise ValueError(key)
    return value


def _line(value: Any) -> tuple[float, ...]:
    """A family of a pattern's lines; one that the next is on is none."""
    if not isinstance(value, list) or len(value) < 5:
        raise ValueError("lines")
    line = tuple(_number({"lines": each}, "lines", 0.0) for each in value)
    if line[4] == 0:
        raise ValueError("lines")
    return line


def command_tool(command: str, label: str) -> Tool:
    """A tool that runs ``command``, as AutoCAD writes its macro."""
    return Tool(COMMAND, label=label, macro=f"^C^C_{command}")


#: The command that draws an object of each kind (its DXF name), for a tool
#: made by dragging the object onto a palette, as AutoCAD's (D14).
ENTITY_COMMANDS = {
    "LINE": "LINE",
    "XLINE": "XLINE",
    "RAY": "RAY",
    "CIRCLE": "CIRCLE",
    "ARC": "ARC",
    "ELLIPSE": "ELLIPSE",
    "LWPOLYLINE": "PLINE",
    "POLYLINE": "PLINE",
    "SPLINE": "SPLINE",
    "POINT": "POINT",
    "TEXT": "TEXT",
    "MTEXT": "MTEXT",
    "REGION": "REGION",
    "DIMENSION_LINEAR": "DIMLINEAR",
    "DIMENSION_ALIGNED": "DIMALIGNED",
    "DIMENSION_RADIUS": "DIMRADIUS",
    "DIMENSION_DIAMETER": "DIMDIAMETER",
    "DIMENSION_ANGULAR_2LINE": "DIMANGULAR",
    "DIMENSION_ANGULAR_3POINT": "DIMANGULAR",
    "DIMENSION_ORDINATE": "DIMORDINATE",
}


def macro_inputs(macro: str) -> tuple[bool, list[str]]:
    """What a command tool types: whether it cancels first (``^C``), then
    each input it sends, as AutoCAD reads a macro: ``;`` and a space are
    Enter; ``_`` before a word asks for the English command, which is how
    commands are typed here anyway."""
    cancel = False
    text = macro.strip()
    while text[:2].upper() == "^C":
        cancel = True
        text = text[2:]
    inputs: list[str] = []
    for part in text.replace(";", " ").split(" "):
        if part:
            inputs.append(part[1:] if part.startswith("_") and len(part) > 1 else part)
    return cancel, inputs


def macro_command(macro: str) -> str:
    """The command a macro runs first: its icon on the palette."""
    _cancel, inputs = macro_inputs(macro)
    return inputs[0].lstrip("-'").upper() if inputs else ""


@dataclass(frozen=True)
class ToolPalette:
    """A palette of tools, with how it shows them."""

    id: int
    name: str
    tools: tuple[Tool, ...] = ()
    view: str = ICONS_TEXT
    icon_size: int = 24

    @property
    def key(self) -> str:
        """Its name among the window's palettes (``p3``)."""
        return f"p{self.id}"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "view": self.view,
            "icon_size": self.icon_size,
            "tools": [tool.to_json() for tool in self.tools],
        }


@dataclass(frozen=True)
class PaletteGroup:
    """A named set of palettes, as AutoCAD's palette groups."""

    id: int
    name: str
    palettes: tuple[int, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "palettes": list(self.palettes)}


@dataclass
class ToolPalettes:
    """Every custom palette and group of the user; ``shown``, the group
    shown last. Changed only through its methods, which keep it whole: the
    first group holds every palette, a group names only palettes that
    exist."""

    palettes: list[ToolPalette] = field(default_factory=list)
    groups: list[PaletteGroup] = field(default_factory=list)
    shown: int = ALL_GROUP
    #: False when read from a file that could not be read: saving sets that
    #: file aside first, never writing over it.
    readable: bool = True
    #: The palettes and groups of the file this version could not read,
    #: written back as they were.
    unread_palettes: list[Any] = field(default_factory=list)
    unread_groups: list[Any] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not any(g.id == ALL_GROUP for g in self.groups):
            self.groups.insert(0, PaletteGroup(ALL_GROUP, ""))
        self._repair()

    def _repair(self) -> None:
        ids = tuple(p.id for p in self.palettes)
        self.groups = [
            replace(g, palettes=ids)
            if g.id == ALL_GROUP
            else replace(g, palettes=tuple(i for i in g.palettes if i in ids))
            for g in self.groups
        ]
        if not any(g.id == self.shown for g in self.groups):
            self.shown = ALL_GROUP

    # Palettes

    def palette(self, palette_id: int) -> ToolPalette:
        return next(p for p in self.palettes if p.id == palette_id)

    def by_key(self, key: str) -> ToolPalette | None:
        return next((p for p in self.palettes if p.key == key), None)

    @staticmethod
    def _next_id(ids: Iterable[int]) -> int:
        return max(ids, default=0) + 1

    def new_palette(self, name: str) -> ToolPalette:
        """A new empty palette, in the group shown too."""
        palette = ToolPalette(self._next_id(p.id for p in self.palettes), name)
        self.palettes.append(palette)
        self.groups = [
            replace(g, palettes=(*g.palettes, palette.id)) if g.id == self.shown else g
            for g in self.groups
        ]
        self._repair()
        return palette

    def remove_palette(self, palette_id: int) -> None:
        self.palettes = [p for p in self.palettes if p.id != palette_id]
        self._repair()

    def update(self, palette: ToolPalette) -> None:
        """Puts ``palette`` in place of the one with its id."""
        self.palettes = [palette if p.id == palette.id else p for p in self.palettes]

    def move_palette(self, palette_id: int, index: int) -> None:
        moved = self.palette(palette_id)
        rest = [p for p in self.palettes if p.id != palette_id]
        rest.insert(max(0, min(index, len(rest))), moved)
        self.palettes = rest

    # Groups

    def group(self, group_id: int) -> PaletteGroup:
        return next(g for g in self.groups if g.id == group_id)

    def new_group(self, name: str) -> PaletteGroup:
        group = PaletteGroup(self._next_id(g.id for g in self.groups), name)
        self.groups.append(group)
        return group

    def rename_group(self, group_id: int, name: str) -> None:
        self.groups = [replace(g, name=name) if g.id == group_id else g for g in self.groups]

    def remove_group(self, group_id: int) -> None:
        """Removes a group, never the first; its palettes stay."""
        if group_id != ALL_GROUP:
            self.groups = [g for g in self.groups if g.id != group_id]
            self._repair()

    def set_member(self, group_id: int, palette_id: int, member: bool) -> None:
        """Puts ``palette_id`` in or out of a group; the first holds all."""
        if group_id == ALL_GROUP:
            return
        self.groups = [
            replace(
                g,
                palettes=tuple(
                    [i for i in g.palettes if i != palette_id] + ([palette_id] if member else [])
                ),
            )
            if g.id == group_id
            else g
            for g in self.groups
        ]
        self._repair()

    def in_group(self, group_id: int) -> tuple[int, ...]:
        return self.group(group_id).palettes

    # The file

    def to_json(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "shown": self.shown,
            "palettes": [p.to_json() for p in self.palettes] + self.unread_palettes,
            "groups": [g.to_json() for g in self.groups] + self.unread_groups,
        }

    @staticmethod
    def from_json(data: object) -> ToolPalettes:
        """The palettes of a file's contents; a palette or group that
        cannot be read is left out (and logged), the rest kept."""
        if not isinstance(data, Mapping):
            raise ValueError("not an object")
        palettes: list[ToolPalette] = []
        unread_palettes: list[Any] = []
        for item in _items(data.get("palettes")):
            try:
                palette = _palette(item)
            except (ValueError, TypeError, KeyError, AttributeError):
                _log.warning("A custom palette could not be read: %r", item)
                unread_palettes.append(item)
                continue
            if any(p.id == palette.id for p in palettes):
                _log.warning("A custom palette repeats id %d", palette.id)
                unread_palettes.append(item)
            else:
                palettes.append(palette)
        groups: list[PaletteGroup] = []
        unread_groups: list[Any] = []
        for item in _items(data.get("groups")):
            try:
                groups.append(
                    PaletteGroup(
                        _id(item["id"]),
                        str(item.get("name", "")),
                        tuple(_id(i) for i in _items(item.get("palettes"))),
                    )
                )
            except (ValueError, TypeError, KeyError, AttributeError):
                _log.warning("A palette group could not be read: %r", item)
                unread_groups.append(item)
        shown = data.get("shown", ALL_GROUP)
        return ToolPalettes(
            palettes,
            groups,
            shown if isinstance(shown, int) else ALL_GROUP,
            unread_palettes=unread_palettes,
            unread_groups=unread_groups,
        )


def unique_name(name: str, taken: Iterable[str]) -> str:
    """``name``, or ``name (2)``, ``name (3)``… when it is taken already
    (compared without case)."""
    used = {t.casefold() for t in taken}
    if name.casefold() not in used:
        return name
    index = 2
    while f"{name} ({index})".casefold() in used:
        index += 1
    return f"{name} ({index})"


def exported(
    palettes: ToolPalettes, palette_ids: Iterable[int], group_id: int | None = None
) -> dict[str, Any]:
    """The contents of a file of exported palettes (D14): the palettes
    ``palette_ids``, in their order, and the group ``group_id`` with them
    (never the first group, which holds all and needs no exporting)."""
    wanted = set(palette_ids)
    chosen = [p.to_json() for p in palettes.palettes if p.id in wanted]
    groups = [
        replace(g, palettes=tuple(i for i in g.palettes if i in wanted)).to_json()
        for g in palettes.groups
        if g.id == group_id and g.id != ALL_GROUP
    ]
    return {"format": FORMAT, "palettes": chosen, "groups": groups}


@dataclass(frozen=True)
class Imported:
    """What an import added: the new palettes and groups, and how many of
    the file's palettes could not be read."""

    palettes: tuple[ToolPalette, ...]
    groups: tuple[PaletteGroup, ...]
    unread: int


def import_into(palettes: ToolPalettes, data: object) -> Imported:
    """Adds to ``palettes`` those of an exported file's contents (D14),
    each as a new palette, in the group shown too, as one made here; a name
    already used gets a number after it, never replacing anything. The
    file's groups come as new groups of the palettes added. Raises
    ValueError when the contents hold no palette that can be read."""
    read = ToolPalettes.from_json(data)
    if not read.palettes:
        raise ValueError("no palettes")
    ids: dict[int, int] = {}
    added: list[ToolPalette] = []
    for palette in read.palettes:
        name = unique_name(palette.name, (p.name for p in palettes.palettes))
        made = palettes.new_palette(name)
        made = replace(palette, id=made.id, name=name)
        palettes.update(made)
        ids[palette.id] = made.id
        added.append(made)
    groups: list[PaletteGroup] = []
    for group in read.groups:
        if group.id == ALL_GROUP:
            continue
        name = unique_name(group.name, (g.name for g in palettes.groups))
        made_group = palettes.new_group(name)
        for old in group.palettes:
            if old in ids:
                palettes.set_member(made_group.id, ids[old], True)
        groups.append(palettes.group(made_group.id))
    return Imported(tuple(added), tuple(groups), len(read.unread_palettes))


def read_exported(path: Path) -> object:
    """The contents of an exported file, as read; OSError or ValueError
    when it cannot be read."""
    return json.loads(path.read_text(encoding="utf-8"))


def write_exported(contents: Mapping[str, Any], path: Path) -> None:
    """Writes an exported file whole or not at all."""
    write_whole(path, contents)


def _items(value: object) -> Iterator[Any]:
    return iter(value) if isinstance(value, list) else iter(())


def _id(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("id")
    return value


def _palette(item: Any) -> ToolPalette:
    view = item.get("view", ICONS_TEXT)
    size = item.get("icon_size", 24)
    return ToolPalette(
        _id(item["id"]),
        str(item.get("name", "")),
        tuple(Tool.from_json(t) for t in _items(item.get("tools"))),
        view if view in VIEW_STYLES else ICONS_TEXT,
        size if size in ICON_SIZES else 24,
    )


def load(path: Path) -> ToolPalettes:
    """The palettes kept in ``path``; none when it does not exist or cannot
    be read (logged; the file is not touched)."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ToolPalettes()
    except OSError:
        _log.warning("The custom palettes could not be read from %s", path, exc_info=True)
        return ToolPalettes(readable=False)
    try:
        return ToolPalettes.from_json(json.loads(text))
    except (ValueError, TypeError):
        _log.warning("The custom palettes file %s is not valid; it is left as it is", path)
        return ToolPalettes(readable=False)


def save(palettes: ToolPalettes, path: Path) -> None:
    """Writes ``palettes`` to ``path`` whole or not at all: to a file
    beside it first, then put in its place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not palettes.readable:
        # The file read at start could not be: kept aside, not lost.
        keep_aside(path)
        palettes.readable = True
    write_whole(path, palettes.to_json())
