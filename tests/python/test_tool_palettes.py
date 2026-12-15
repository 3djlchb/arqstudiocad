"""Custom palettes' model and file (ADR 0058 D5, D7, D8, D14): palettes of
tools, palette groups, kept as one JSON file read defensively, exported
and imported."""

import json
import logging
from pathlib import Path

import pytest

from arqstudiocad.tool_palettes import (
    ALL_GROUP,
    BLOCK,
    COMMAND,
    ENTITY_COMMANDS,
    HATCH,
    LIST,
    SEPARATOR,
    TEXT,
    Tool,
    ToolPalette,
    ToolPalettes,
    command_tool,
    exported,
    import_into,
    load,
    macro_command,
    macro_inputs,
    read_exported,
    save,
    unique_name,
    write_exported,
)

# Macros


@pytest.mark.parametrize(
    ("macro", "cancel", "inputs"),
    [
        ("^C^C_LINE", True, ["LINE"]),
        ("^c^cCIRCLE;2P", True, ["CIRCLE", "2P"]),
        ("ZOOM E", False, ["ZOOM", "E"]),
        ("  _-VPORTS;J  ", False, ["-VPORTS", "J"]),
        ("^C^C", True, []),
        ("_", False, ["_"]),
    ],
)
def test_a_macro_reads_as_autocad_reads_it(macro: str, cancel: bool, inputs: list[str]) -> None:
    assert macro_inputs(macro) == (cancel, inputs)


def test_a_command_tool_writes_autocads_macro_and_shows_its_command() -> None:
    tool = command_tool("RECTANG", "Rectangle")
    assert tool == Tool(COMMAND, label="Rectangle", macro="^C^C_RECTANG")
    assert macro_command(tool.macro) == "RECTANG"
    assert macro_command("^C^C_-insert;Door") == "INSERT"
    assert macro_command("") == ""


# Palettes and groups


def test_a_new_palette_gets_a_new_id_and_joins_the_group_shown() -> None:
    palettes = ToolPalettes()
    assert [g.id for g in palettes.groups] == [ALL_GROUP], "the first group is always there"
    first = palettes.new_palette("Walls")
    group = palettes.new_group("Interiors")
    palettes.shown = group.id
    second = palettes.new_palette("Furniture")
    assert (first.id, second.id) == (1, 2)
    assert (first.key, second.key) == ("p1", "p2")
    assert palettes.in_group(ALL_GROUP) == (1, 2), "the first holds every palette"
    assert palettes.in_group(group.id) == (2,)


def test_groups_keep_only_palettes_that_exist_and_the_first_holds_all() -> None:
    palettes = ToolPalettes()
    a = palettes.new_palette("A")
    b = palettes.new_palette("B")
    group = palettes.new_group("G")
    palettes.set_member(group.id, a.id, True)
    palettes.set_member(group.id, b.id, True)
    palettes.set_member(group.id, a.id, False)
    assert palettes.in_group(group.id) == (b.id,)
    palettes.set_member(ALL_GROUP, a.id, False)
    assert palettes.in_group(ALL_GROUP) == (a.id, b.id), "the first group cannot lose one"
    palettes.shown = group.id
    palettes.remove_palette(b.id)
    assert palettes.in_group(group.id) == ()
    assert palettes.in_group(ALL_GROUP) == (a.id,)
    palettes.remove_group(ALL_GROUP)
    assert palettes.group(ALL_GROUP), "never removed"
    palettes.remove_group(group.id)
    assert palettes.shown == ALL_GROUP, "the group shown went"
    palettes.rename_group(ALL_GROUP, "x")


def test_palettes_move_and_are_replaced_by_id() -> None:
    palettes = ToolPalettes()
    for name in "ABC":
        palettes.new_palette(name)
    palettes.move_palette(3, 0)
    assert [p.name for p in palettes.palettes] == ["C", "A", "B"]
    palettes.move_palette(3, 99)
    assert [p.name for p in palettes.palettes] == ["A", "B", "C"]
    palettes.update(palettes.palette(2).__class__(2, "Bee"))
    assert palettes.palette(2).name == "Bee"
    assert palettes.by_key("p2") is palettes.palette(2)
    assert palettes.by_key("layers") is None


# The file


def example() -> ToolPalettes:
    palettes = ToolPalettes()
    walls = palettes.new_palette("Muros")
    tools = (
        Tool(TEXT, label="Dibujo"),
        command_tool("LINE", "Línea"),
        Tool(SEPARATOR),
        Tool(BLOCK, label="Puerta", block="Puerta", source="", scale=2.0, rotation=90.0),
        Tool(HATCH, label="Ladrillo", pattern="AR-B816", scale=0.5, rotation=45.0),
    )
    palettes.update(walls.__class__(walls.id, walls.name, tools, LIST, 32))
    group = palettes.new_group("Planta")
    palettes.set_member(group.id, walls.id, True)
    palettes.shown = group.id
    return palettes


def test_the_file_reads_back_what_was_written(tmp_path: Path) -> None:
    path = tmp_path / "folder" / "custom_palettes.json"
    palettes = example()
    save(palettes, path)
    again = load(path)
    assert again.palettes == palettes.palettes
    assert again.groups == palettes.groups
    assert again.shown == palettes.shown
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["format"] == 1
    assert data["palettes"][0]["tools"][2] == {"kind": "separator"}
    assert not path.with_name(path.name + ".tmp").exists()


def test_no_file_is_no_palettes(tmp_path: Path) -> None:
    palettes = load(tmp_path / "none.json")
    assert palettes.palettes == [] and palettes.readable


def test_unknown_tools_and_bad_values_are_kept_as_read(tmp_path: Path) -> None:
    path = tmp_path / "p.json"
    data = {
        "format": 2,
        "shown": "x",
        "palettes": [
            {
                "id": 4,
                "name": "Later",
                "view": "gallery",
                "icon_size": 48,
                "tools": [
                    {"kind": "camera", "label": "Camera", "lens": 35},
                    {"kind": "block", "label": "Bad", "block": "B", "scale": "big"},
                    {"kind": "command", "label": "Fine", "macro": "LINE"},
                    7,
                ],
            },
            {"id": "five", "name": "unreadable"},
            "nonsense",
        ],
        "groups": [{"id": 9, "name": "G", "palettes": [4, 77]}, {"name": "no id"}],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    palettes = load(path)
    (palette,) = palettes.palettes
    assert (palette.id, palette.view, palette.icon_size) == (4, "icons_text", 24)
    camera, bad, fine, seven = palette.tools
    assert not camera.known and camera.kind == "camera" and camera.label == "Camera"
    assert not bad.known and bad.kind == BLOCK
    assert fine.known and fine.macro == "LINE"
    assert not seven.known
    assert palettes.in_group(9) == (4,), "a palette that is not there is dropped"
    assert palettes.shown == ALL_GROUP
    save(palettes, path)
    written = json.loads(path.read_text(encoding="utf-8"))["palettes"][0]["tools"]
    assert written[0] == {"kind": "camera", "label": "Camera", "lens": 35}, "unchanged"
    assert written[1]["scale"] == "big"
    assert written[3] == {"value": 7}
    again = json.loads(path.read_text(encoding="utf-8"))
    assert again["palettes"][1:] == [{"id": "five", "name": "unreadable"}, "nonsense"]
    assert again["groups"][-1] == {"name": "no id"}, "kept as read"


def test_an_unreadable_file_is_set_aside_never_overwritten(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "custom_palettes.json"
    path.write_text("{ not json", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        palettes = load(path)
    assert palettes.palettes == [] and not palettes.readable
    assert path.read_text(encoding="utf-8") == "{ not json", "left as it is"
    (tmp_path / "custom_palettes.unreadable.json").write_text("older", encoding="utf-8")
    palettes.new_palette("New")
    save(palettes, path)
    kept = tmp_path / "custom_palettes.unreadable-2.json"
    assert kept.read_text(encoding="utf-8") == "{ not json"
    assert (tmp_path / "custom_palettes.unreadable.json").read_text(encoding="utf-8") == "older"
    assert [p.name for p in load(path).palettes] == ["New"]
    assert palettes.readable
    save(palettes, path)
    assert not (tmp_path / "custom_palettes.unreadable-3.json").exists(), "set aside once"


def test_a_repeated_id_is_kept_aside(tmp_path: Path) -> None:
    path = tmp_path / "p.json"
    path.write_text(
        json.dumps({"palettes": [{"id": 1, "name": "A"}, {"id": 1, "name": "B"}]}),
        encoding="utf-8",
    )
    palettes = load(path)
    assert [p.name for p in palettes.palettes] == ["A"]
    assert palettes.unread_palettes == [{"id": 1, "name": "B"}]
    assert palettes.new_palette("C").id == 2


def test_a_file_that_is_not_an_object_reads_as_none(tmp_path: Path) -> None:
    path = tmp_path / "p.json"
    path.write_text("[1, 2]", encoding="utf-8")
    assert not load(path).readable


# A tool's layer and color (D14)


def test_a_tools_layer_and_color_are_kept_only_when_set() -> None:
    plain = command_tool("LINE", "Line")
    assert "layer" not in plain.to_json() and "color" not in plain.to_json()
    dragged = Tool(COMMAND, label="Line", macro="^C^C_LINE", layer="Walls", color="1")
    written = dragged.to_json()
    assert written["layer"] == "Walls" and written["color"] == "1"
    assert Tool.from_json(written) == dragged
    block = Tool(BLOCK, label="Door", block="Door", color="ByBlock")
    assert Tool.from_json(block.to_json()) == block
    assert "layer" not in Tool(TEXT, label="x", layer="Walls").to_json(), "only commands, blocks"
    odd = Tool.from_json({"kind": "command", "label": "x", "macro": "LINE", "layer": 3})
    assert not odd.known, "a layer that is not text is kept as read"


def test_every_object_kind_maps_to_a_command_that_exists() -> None:
    from arqstudiocad.commands.builtin import builtin_registry

    registry = builtin_registry()
    missing = sorted({c for c in ENTITY_COMMANDS.values() if registry.find(c) is None})
    # Those not written yet are refused when dragged, not offered broken.
    later = {"XLINE", "RAY", "POINT", "REGION", "DIMRADIUS", "DIMDIAMETER", "DIMANGULAR"}
    assert set(missing) <= later | {"DIMORDINATE"}
    assert ENTITY_COMMANDS["LWPOLYLINE"] == "PLINE"
    assert ENTITY_COMMANDS["DIMENSION_LINEAR"] == "DIMLINEAR"


# Exporting and importing (D14)


def sample() -> ToolPalettes:
    palettes = ToolPalettes()
    walls = palettes.new_palette("Walls")
    doors = palettes.new_palette("Doors")
    palettes.new_palette("Notes")
    palettes.update(replace_tools(walls.id, palettes, (command_tool("LINE", "Line"),)))
    palettes.update(
        replace_tools(doors.id, palettes, (Tool(BLOCK, label="Door", block="Door", scale=2.0),))
    )
    group = palettes.new_group("Building")
    palettes.set_member(group.id, walls.id, True)
    palettes.set_member(group.id, doors.id, True)
    return palettes


def replace_tools(palette_id: int, palettes: ToolPalettes, tools: tuple[Tool, ...]) -> ToolPalette:
    from dataclasses import replace

    return replace(palettes.palette(palette_id), tools=tools)


def test_a_palette_exports_alone_and_a_group_with_its_palettes() -> None:
    palettes = sample()
    walls, doors, _notes = palettes.palettes
    one = exported(palettes, (doors.id,))
    assert [p["name"] for p in one["palettes"]] == ["Doors"] and one["groups"] == []
    assert one["palettes"][0]["tools"][0]["block"] == "Door"
    building = palettes.groups[1]
    both = exported(palettes, building.palettes, building.id)
    assert [p["name"] for p in both["palettes"]] == ["Walls", "Doors"]
    assert both["groups"] == [{"id": building.id, "name": "Building", "palettes": [1, 2]}]
    everything = exported(palettes, (walls.id,), ALL_GROUP)
    assert everything["groups"] == [], "the first group is never exported"


def test_importing_adds_new_palettes_never_replacing_and_brings_the_groups(
    tmp_path: Path,
) -> None:
    source = sample()
    building = source.groups[1]
    path = tmp_path / "building.json"
    write_exported(exported(source, building.palettes, building.id), path)
    target = ToolPalettes()
    mine = target.new_palette("Doors")
    target.new_group("Building")
    added = import_into(target, read_exported(path))
    assert [p.name for p in target.palettes] == ["Doors", "Walls", "Doors (2)"]
    assert [p.id for p in added.palettes] == [2, 3], "new ids, after those there"
    assert target.palette(mine.id).tools == (), "the one there is untouched"
    assert target.palette(3).tools == (Tool(BLOCK, label="Door", block="Door", scale=2.0),)
    (group,) = added.groups
    assert group.name == "Building (2)" and group.palettes == (2, 3)
    assert target.in_group(ALL_GROUP) == (1, 2, 3)
    assert added.unread == 0
    again = import_into(target, read_exported(path))
    assert [p.name for p in again.palettes] == ["Walls (2)", "Doors (3)"]


def test_imported_palettes_join_the_group_shown() -> None:
    target = ToolPalettes()
    shown = target.new_group("Mine")
    target.shown = shown.id
    added = import_into(target, exported(sample(), (1,)))
    assert target.in_group(shown.id) == (added.palettes[0].id,)


def test_an_import_with_no_palette_is_refused_and_changes_nothing() -> None:
    target = ToolPalettes()
    target.new_palette("Mine")
    refused: list[object] = [{"format": 1, "palettes": []}, {"palettes": [{"name": "x"}]}, [], "x"]
    for contents in refused:
        with pytest.raises(ValueError):
            import_into(target, contents)
    assert [p.name for p in target.palettes] == ["Mine"] and len(target.groups) == 1


def test_an_import_counts_the_palettes_it_could_not_read() -> None:
    contents = exported(sample(), (1,))
    contents["palettes"].append({"name": "no id"})
    added = import_into(ToolPalettes(), contents)
    assert len(added.palettes) == 1 and added.unread == 1


def test_a_name_taken_gets_the_next_number() -> None:
    assert unique_name("Walls", []) == "Walls"
    assert unique_name("Walls", ["walls"]) == "Walls (2)", "case does not count"
    assert unique_name("Walls", ["Walls", "Walls (2)"]) == "Walls (3)"
    assert unique_name("", [""]) == " (2)"


def test_an_exported_file_is_written_whole(tmp_path: Path) -> None:
    path = tmp_path / "out.json"
    write_exported(exported(sample(), (1, 2)), path)
    assert not (tmp_path / "out.json.tmp").exists()
    assert json.loads(path.read_text(encoding="utf-8"))["format"] == 1
