"""Custom palettes in the window (ADR 0058 D5 to D8): Palette Settings'
second page makes them, each one a palette of the window with the custom
mark, its tools buttons that run a command or insert a block; palette
groups; kept in the user's file and opened again on start; exported and
imported, and tools made by dropping on a palette a command of the ribbon,
a block of the Blocks palette or objects of the drawing (D14)."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PySide6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QDrag, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QLineEdit, QToolButton
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadColor
from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import set_language
from arqstudiocad.tool_palettes import (
    ALL_GROUP,
    BLOCK,
    COMMAND,
    HATCH,
    ICONS,
    LIST,
    SEPARATOR,
    TEXT,
    Tool,
    command_tool,
)
from arqstudiocad.ui.block_drag import block_mime, dragged_block, dragged_block_source
from arqstudiocad.ui.custom_palettes import CustomPalettes
from arqstudiocad.ui.custom_palettes_page import CustomPalettesPage
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.palette_layout import RIGHT, TAB, docked_at
from arqstudiocad.ui.palettes_dialog import NAME, PaletteSettingsDialog
from arqstudiocad.ui.tool_drag import (
    command_mime,
    dragged_command,
    dragged_entities,
    entities_mime,
)
from arqstudiocad.ui.tool_palette_view import ToolPaletteDock, tool_problem
from arqstudiocad.ui.viewport import Viewport


def make(qtbot: QtBot, folder: Path) -> MainWindow:
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    ui = QuietUi()
    window = MainWindow(settings, ui=ui, palettes_file=folder / "custom_palettes.json")
    ui.panel_for = window.show_panel
    qtbot.addWidget(window)
    window.resize(1600, 800)
    window.show()
    qtbot.waitExposed(window)
    return window


def customize(window: MainWindow) -> tuple[PaletteSettingsDialog, CustomPalettesPage]:
    assert window.show_palettes("custom")
    dialog = window.palettes_dialog
    assert dialog is not None
    page = dialog.custom
    assert isinstance(page, CustomPalettesPage)
    return dialog, page


def dock(window: MainWindow, palette_id: int) -> ToolPaletteDock:
    found = window.custom_palettes.docks[palette_id]
    assert window.panels[f"p{palette_id}"] is found
    return found


def saved(folder: Path) -> Any:
    return json.loads((folder / "custom_palettes.json").read_text(encoding="utf-8"))


def named(page: CustomPalettesPage, name: str) -> None:
    page.name_edit.setText(name)
    page.name_edit.editingFinished.emit()


# Opening the page


def test_customize_opens_palette_settings_at_custom_palettes(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    window.command_window.submit("CUSTOMIZE")
    assert isinstance(window.ui, QuietUi) and window.ui.palette_pages == ["custom"]
    dialog, _page = customize(window)
    assert dialog.isVisible() and dialog.pages.currentIndex() == 1
    assert dialog.pages.tabText(1) == "Custom Palettes"
    window.show_palettes()
    assert dialog.pages.currentIndex() == 0, "PALETTES: the first page"


def test_customize_asks_the_ui_for_the_custom_page_or_says_it_cannot() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("CUSTOMIZE")
    assert ui.asked == ["palettes custom"]
    h = harness()
    h.run("CUSTOMIZE")
    assert h.of(CommandCancelled) == [
        CommandCancelled("CUSTOMIZE", "Palette Settings is not available here.")
    ]


def test_customize_is_personalizar_in_spanish(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    try:
        set_language("es")
        found = window.runner.registry.find("PERSONALIZAR")
        assert found is not None and found is window.runner.registry.find("CUSTOMIZE")
    finally:
        set_language("en")


# Making palettes


def test_a_new_palette_opens_as_a_tab_on_the_right_in_front_with_the_custom_mark(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    dialog, page = customize(window)
    assert page.choose_one.isVisible() and page.no_palettes.isVisible()
    page.new_palette()
    (palette,) = window.custom_palettes.model.palettes
    assert palette.name == "New Palette" and page.chosen == palette.id
    assert page.name_edit.hasFocus() or page.name_edit.selectedText() == "New Palette"
    named(page, "Walls")
    new = dock(window, palette.id)
    assert new.windowTitle() == "Walls"
    assert window.panel_open(new) and not new.isFloating()
    assert window.palette_mode(new) == TAB and window.palette_location(new) == RIGHT
    assert new in docked_at(window, RIGHT), "in front of its tabs"
    # A row in Palette Layout, the custom mark as its icon, before the
    # command line.
    order = dialog.order()
    assert order[-2:] == [palette.key, "command_line"]
    item = dialog.items[palette.key]
    assert item.text(NAME) == "Walls" and not item.icon(NAME).isNull()
    assert item.checkState(NAME) == Qt.CheckState.Checked
    assert window.command_actions["PALETTES"].text() == "Active Palettes (5)"
    assert page.palette_list.item(0).text() == "Walls (0)"
    assert saved(tmp_path)["palettes"] == [
        {"id": 1, "name": "Walls", "view": "icons_text", "icon_size": 24, "tools": []}
    ]
    # Its title bar is the panels': folded, pinned, closed as they are.
    assert new in window.auto_hide.title_bars


def test_deleting_a_palette_takes_its_dock_and_row_away(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    dialog, page = customize(window)
    page.new_palette()
    page.new_palette()
    first, second = window.custom_palettes.model.palettes
    gone = dock(window, first.id)
    page.choose(first.id)
    page.delete_palette()
    assert [p.id for p in window.custom_palettes.model.palettes] == [second.id]
    assert first.key not in window.panels and first.key not in dialog.items
    assert gone not in window.auto_hide.title_bars
    assert first.key not in window.palette_order()
    assert page.chosen is None and page.choose_one.isVisible()
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    assert first.key not in str(settings.value("panels/palette_order"))
    assert [p["id"] for p in saved(tmp_path)["palettes"]] == [second.id]
    # Pressing a closed palette's box still works for the one left.
    dialog.set_open(second.key, False)
    assert not window.panel_open(dock(window, second.id))


def test_palettes_are_reordered_on_the_page(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    _dialog, page = customize(window)
    for name in ("A", "B", "C"):
        page.new_palette()
        named(page, name)
    model = window.custom_palettes.model
    model.move_palette(3, 0)
    page._palettes_moved()  # as a drop does, from the list's rows
    assert [p.name for p in model.palettes] == ["A", "B", "C"], "the list's order wins"
    item = page.palette_list.takeItem(2)
    page.palette_list.insertItem(0, item)
    page._palettes_moved()
    assert [p.name for p in model.palettes] == ["C", "A", "B"]
    custom = [n for n in window.palette_order() if n in ("p1", "p2", "p3")]
    assert custom == ["p3", "p1", "p2"], "the window's tabs follow"


# Tools


def test_tools_are_added_from_each_kind_and_shown_on_the_palette(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    document = window.session.new_document()
    line, _ = document.add_line((0, 0), (1, 1))
    window.session.edit(document, lambda d: d.create_block("Door", (0, 0), [line])[1])
    _dialog, page = customize(window)
    page.new_palette()
    commands = page.offered(COMMAND)
    line_offer = next(o for o in commands if o.tool.macro == "^C^C_LINE")
    assert (line_offer.group, line_offer.label) == ("Draw", "Line")
    assert len({o.tool.macro for o in commands}) == len(commands), "each command once"
    (door,) = page.offered(BLOCK)
    assert door.tool == Tool(BLOCK, label="Door", block="Door")
    assert door.group == "This drawing"
    page.choose_kind(TEXT)
    assert page.kind == TEXT and page.offers.topLevelItemCount() == 1
    assert not page.kinds.isTabEnabled(2), "+ Hatch waits for hatches"
    for offer in (page.offered(TEXT)[0], line_offer, page.offered(SEPARATOR)[0], door):
        page.add_tool(offer.tool)
    palette = page.chosen_palette()
    assert palette is not None
    assert [t.kind for t in palette.tools] == [TEXT, COMMAND, SEPARATOR, BLOCK]
    assert page.tool_index == 3, "the tool added is chosen"
    view = dock(window, palette.id).view
    heading, line_button, separator, door_button = view.buttons
    assert heading is None and separator is None
    assert line_button is not None and line_button.text() == "Line"
    assert not line_button.icon().isNull()
    assert door_button is not None and door_button.toolTip() == "Insert block Door"
    assert page.look.palette_shown == palette, "the preview shows it too"
    assert page.palette_list.item(0).text() == "New Palette (4)"


def test_tools_are_removed_moved_and_their_properties_edited(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    _dialog, page = customize(window)
    page.new_palette()
    for tool in (command_tool("LINE", "Line"), command_tool("CIRCLE", "Circle"), Tool(SEPARATOR)):
        page.add_tool(tool)
    page.move_tool(2, 0)
    palette = page.chosen_palette()
    assert palette is not None
    assert [t.kind for t in palette.tools] == [SEPARATOR, COMMAND, COMMAND]
    assert page.tool_index == 0
    assert page.form.rowCount() == 1, "a separator has no properties"
    page.choose_tool(2)
    macro = page.properties.findChild(QLineEdit, "macro")
    assert isinstance(macro, QLineEdit) and macro.text() == "^C^C_CIRCLE"
    macro.setText("^C^C_CIRCLE;2P")
    macro.editingFinished.emit()
    label = page.properties.findChild(QLineEdit, "label")
    assert isinstance(label, QLineEdit)
    label.setText("Circle by 2 points")
    label.editingFinished.emit()
    palette = page.chosen_palette()
    assert palette is not None
    assert palette.tools[2] == Tool(COMMAND, label="Circle by 2 points", macro="^C^C_CIRCLE;2P")
    remove = page.tool_list.itemWidget(page.tool_list.item(0)).findChild(QToolButton, "remove")
    assert isinstance(remove, QToolButton)
    remove.click()
    palette = page.chosen_palette()
    assert palette is not None and [t.label for t in palette.tools] == [
        "Line",
        "Circle by 2 points",
    ]
    tools = saved(tmp_path)["palettes"][0]["tools"]
    assert tools[1]["macro"] == "^C^C_CIRCLE;2P"


def test_a_block_tool_edits_its_scale_rotation_and_explode(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    _dialog, page = customize(window)
    page.new_palette()
    page.add_tool(Tool(BLOCK, label="Door", block="Door"))
    scale = page.properties.findChild(QDoubleSpinBox, "scale")
    rotation = page.properties.findChild(QDoubleSpinBox, "rotation")
    explode = page.properties.findChild(QCheckBox, "explode")
    assert isinstance(scale, QDoubleSpinBox) and isinstance(rotation, QDoubleSpinBox)
    assert isinstance(explode, QCheckBox)
    scale.setValue(2.5)
    rotation = page.properties.findChild(QDoubleSpinBox, "rotation")
    assert isinstance(rotation, QDoubleSpinBox)
    rotation.setValue(90)
    explode = page.properties.findChild(QCheckBox, "explode")
    assert isinstance(explode, QCheckBox)
    explode.setChecked(True)
    palette = page.chosen_palette()
    assert palette is not None
    assert palette.tools[0] == Tool(
        BLOCK, label="Door", block="Door", scale=2.5, rotation=90.0, explode=True
    )


def test_the_view_options_change_how_the_palette_shows_its_tools(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    _dialog, page = customize(window)
    page.new_palette()
    page.add_tool(command_tool("LINE", "Line"))
    palette = page.chosen_palette()
    assert palette is not None
    assert page.view_buttons[palette.view].isChecked() and page.size_buttons[24].isChecked()

    def button() -> QToolButton:
        assert palette is not None
        found = dock(window, palette.id).view.buttons[0]
        assert found is not None
        return found

    assert button().toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon
    page.view_buttons[ICONS].click()
    assert button().toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    page.view_buttons[LIST].click()
    assert button().toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    page.size_buttons[32].click()
    assert button().iconSize().width() == 32
    assert page.size_buttons[32].text() == "Large"
    stored = saved(tmp_path)["palettes"][0]
    assert (stored["view"], stored["icon_size"]) == (LIST, 32)


def test_tools_that_cannot_be_used_are_shown_greyed(qtbot: QtBot, tmp_path: Path) -> None:
    (tmp_path / "custom_palettes.json").write_text(
        json.dumps(
            {
                "palettes": [
                    {
                        "id": 1,
                        "name": "Later",
                        "tools": [
                            {"kind": "hatch", "label": "Brick", "pattern": "AR-B816"},
                            {"kind": "camera", "label": "Camera"},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    window = make(qtbot, tmp_path)
    hatch, camera = dock(window, 1).view.buttons
    assert hatch is not None and not hatch.isEnabled()
    assert hatch.toolTip() == "Hatch tools work once hatches exist."
    assert camera is not None and not camera.isEnabled()
    assert "camera" in camera.toolTip()
    _dialog, page = customize(window)
    page.choose(1)
    page.choose_tool(1)
    assert page.form.rowCount() == 1, "no properties to edit"
    page.add_tool(Tool(TEXT, label="x"))
    tools = saved(tmp_path)["palettes"][0]["tools"]
    assert tools[1] == {"kind": "camera", "label": "Camera"}, "written back unchanged"


# Running tools


def test_a_command_tool_cancels_and_types_its_macro(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    window.session.new_document()
    _dialog, page = customize(window)
    page.new_palette()
    page.add_tool(command_tool("CIRCLE", "Circle"))
    page.add_tool(Tool(COMMAND, label="2P", macro="^C^C_CIRCLE;2P"))
    palette = page.chosen_palette()
    assert palette is not None
    circle, two_points = dock(window, palette.id).view.buttons
    assert circle is not None and two_points is not None
    window.command_window.submit("LINE")
    assert window.runner.active == "LINE"
    circle.click()
    assert window.runner.active == "CIRCLE", "LINE cancelled first"
    two_points.click()
    assert window.runner.active == "CIRCLE"
    prompt = window.runner.prompt
    assert prompt is not None and "first end point" in prompt.message.lower()


def test_a_block_tool_inserts_its_block(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    document = window.session.new_document()
    line, _ = document.add_line((0, 0), (1, 1))
    window.session.edit(document, lambda d: d.create_block("Door", (0, 0), [line])[1])
    before = {e.id for e in document.get_entities()}
    _dialog, page = customize(window)
    page.new_palette()
    page.add_tool(Tool(BLOCK, label="Door", block="Door", scale=2.0, rotation=90.0))
    palette = page.chosen_palette()
    assert palette is not None
    (button,) = dock(window, palette.id).view.buttons
    assert button is not None
    button.click()
    assert window.runner.active == "INSERT"
    window.runner.answer_point((5.0, 5.0))
    assert window.runner.active is None
    (insert,) = [e for e in document.get_entities() if e.id not in before]
    assert insert.kind == "INSERT"
    # Its line from 0,0 to 1,1, twice as long and turned a quarter.
    bounds = document.get_entity(insert.id).bounds
    assert bounds is not None
    assert [round(v, 6) for v in (*bounds.min[:2], *bounds.max[:2])] == [3.0, 5.0, 5.0, 7.0]


def test_a_text_tool_does_nothing(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    window.custom_palettes.run(Tool(TEXT, label="x"))
    window.custom_palettes.run(Tool(HATCH, label="x"))
    assert window.runner.active is None


# Groups


def test_showing_a_group_opens_its_palettes_and_closes_the_other_custom_ones(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    _dialog, page = customize(window)
    for name in ("Walls", "Doors", "Furniture"):
        page.new_palette()
        named(page, name)
    walls, doors, furniture = window.custom_palettes.model.palettes
    page.new_group()
    page.group_name.setText("Plan")
    page.group_name.editingFinished.emit()
    group = page.group_chosen
    assert group != ALL_GROUP
    page.member_boxes[walls.id].setChecked(True)
    page.member_boxes[doors.id].setChecked(True)
    assert window.custom_palettes.model.in_group(group) == (walls.id, doors.id)
    layers_open = window.panel_open(window.layers_panel)
    page.show_group(group)
    assert window.panel_open(dock(window, walls.id))
    assert window.panel_open(dock(window, doors.id))
    assert not window.panel_open(dock(window, furniture.id))
    assert window.panel_open(window.layers_panel) == layers_open, "built-ins as they were"
    assert window.custom_palettes.model.shown == group
    page.show_group(ALL_GROUP)
    assert window.panel_open(dock(window, furniture.id))
    # A new palette joins the group shown.
    page.show_group(group)
    page.new_palette()
    assert len(window.custom_palettes.model.in_group(group)) == 3
    assert saved(tmp_path)["shown"] == group
    page.delete_group()
    assert [g.id for g in window.custom_palettes.model.groups] == [ALL_GROUP]


# Kept


def test_palettes_their_layout_and_which_are_open_come_back_on_start(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    dialog, page = customize(window)
    for name in ("Walls", "Doors"):
        page.new_palette()
        named(page, name)
    page.add_tool(command_tool("LINE", "Line"))
    walls, doors = window.custom_palettes.model.palettes
    window.close_panel(dock(window, walls.id))
    dialog.set_location(doors.key, "left")
    window.close()
    again = make(qtbot, tmp_path)
    assert [p.name for p in again.custom_palettes.model.palettes] == ["Walls", "Doors"]
    assert not again.panel_open(dock(again, walls.id))
    assert again.panel_open(dock(again, doors.id))
    assert dock(again, doors.id).windowTitle() == "Doors"
    assert again._palette_locations[doors.key] == "left"
    assert again.palette_order()[-3:] == [walls.key, doors.key, "command_line"]
    (line,) = dock(again, doors.id).view.buttons
    assert line is not None and line.text() == "Line"


def test_without_a_file_palettes_last_the_session(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    assert window.custom_palettes.path is None
    _dialog, page = customize(window)
    page.new_palette()
    assert len(window.custom_palettes.docks) == 1


def test_the_page_speaks_the_interface_language(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    dialog, page = customize(window)
    try:
        set_language("es")
        window.retranslate()
        assert dialog.pages.tabText(1) == "Paletas personalizadas"
        assert page.view_buttons[ICONS].text() == "Solo iconos"
        assert page.size_buttons[16].text() == "Pequeño"
    finally:
        set_language("en")
        window.retranslate()


def test_a_block_from_a_file_that_is_not_there_is_greyed(tmp_path: Path) -> None:
    there = tmp_path / "doors.dwg"
    there.write_bytes(b"")
    gone = tmp_path / "gone.dwg"
    assert tool_problem(Tool(BLOCK, label="D", block="D", source=str(there))) is None
    assert tool_problem(Tool(BLOCK, label="D", block="D", source=str(gone))) == (
        f"The file {gone} cannot be found."
    )
    assert tool_problem(Tool(BLOCK, label="D", block="D")) is None, "the drawing's: told on use"


def test_with_no_arrangement_kept_custom_palettes_start_closed(
    qtbot: QtBot, tmp_path: Path
) -> None:
    (tmp_path / "custom_palettes.json").write_text(
        json.dumps({"palettes": [{"id": 1, "name": "Walls"}]}), encoding="utf-8"
    )
    window = make(qtbot, tmp_path)
    assert not window.arrangement_restored
    walls = dock(window, 1)
    assert not window.panel_open(walls) and walls.windowTitle() == "Walls"
    assert window.palette_mode(walls) == TAB and window.palette_location(walls) == RIGHT


# Exporting and importing (D14)


def test_a_palette_exported_here_is_imported_in_another_window(
    qtbot: QtBot, tmp_path: Path, monkeypatch: Any
) -> None:
    here, there = tmp_path / "here", tmp_path / "there"
    here.mkdir()
    there.mkdir()
    window = make(qtbot, here)
    _dialog, page = customize(window)
    assert not page.export_button.isEnabled(), "nothing to export yet"
    page.new_palette()
    named(page, "Walls")
    page.add_tool(command_tool("LINE", "Line"))
    assert page.export_button.isEnabled() and page.export_palette_action.isEnabled()
    exported_to = tmp_path / "walls.json"
    asked: list[str] = []

    def ask(name: str) -> Path:
        asked.append(name)
        return exported_to

    monkeypatch.setattr(page, "ask_export_path", ask)
    page.export_palette()
    assert asked == ["Walls"] and exported_to.is_file()
    assert page.file_note.text() == "1 palettes exported to walls.json."

    other = make(qtbot, there)
    _dialog, other_page = customize(other)
    other_page.new_palette()
    named(other_page, "Walls")
    monkeypatch.setattr(other_page, "ask_import_path", lambda: exported_to)
    other_page.import_palettes()
    model = other.custom_palettes.model
    assert [p.name for p in model.palettes] == ["Walls", "Walls (2)"]
    imported = model.palettes[1]
    assert imported.tools == (command_tool("LINE", "Line"),)
    assert other_page.chosen == imported.id and other_page.name_edit.text() == "Walls (2)"
    assert dock(other, imported.id).isVisible(), "its dock made and open"
    front = docked_at(other, RIGHT)
    assert dock(other, imported.id) in front and dock(other, model.palettes[0].id) not in front
    assert [p["name"] for p in saved(there)["palettes"]] == ["Walls", "Walls (2)"], "kept"
    assert other_page.file_note.text() == "1 palettes imported from walls.json."
    contents = json.loads(exported_to.read_text(encoding="utf-8"))
    contents["palettes"].append({"name": "no id"})
    exported_to.write_text(json.dumps(contents), encoding="utf-8")
    other_page.import_palettes()
    assert other_page.file_note.text() == (
        "1 palettes imported from walls.json. 1 could not be read."
    )


def test_a_group_exports_with_its_palettes(qtbot: QtBot, tmp_path: Path, monkeypatch: Any) -> None:
    window = make(qtbot, tmp_path)
    _dialog, page = customize(window)
    for name in ("Walls", "Doors", "Notes"):
        page.new_palette()
        named(page, name)
    page.new_group()
    group = window.custom_palettes.model.groups[-1]
    walls, doors, _notes = window.custom_palettes.model.palettes
    page.member_boxes[walls.id].setChecked(True)
    page.member_boxes[doors.id].setChecked(True)
    assert page.export_group_action.text() == "Group «New Group»…"
    path = tmp_path / "group.json"
    monkeypatch.setattr(page, "ask_export_path", lambda _name: path)
    page.export_group()
    written = json.loads(path.read_text(encoding="utf-8"))
    assert [p["name"] for p in written["palettes"]] == ["Walls", "Doors"]
    assert [g["id"] for g in written["groups"]] == [group.id]


def test_a_file_that_cannot_be_imported_is_said_and_changes_nothing(
    qtbot: QtBot, tmp_path: Path, monkeypatch: Any
) -> None:
    window = make(qtbot, tmp_path)
    _dialog, page = customize(window)
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    monkeypatch.setattr(page, "ask_import_path", lambda: bad)
    page.import_palettes()
    assert window.custom_palettes.model.palettes == []
    assert page.file_note.isVisible()
    assert page.file_note.text().startswith("bad.json could not be imported: ")
    empty = tmp_path / "empty.json"
    empty.write_text('{"palettes": []}', encoding="utf-8")
    monkeypatch.setattr(page, "ask_import_path", lambda: empty)
    page.import_palettes()
    assert page.file_note.text() == "empty.json could not be imported: it holds no palettes"
    monkeypatch.setattr(page, "ask_import_path", lambda: None)
    page.import_palettes()
    assert window.custom_palettes.model.palettes == [], "cancelled"


# Dropping tools on a palette (D14)


def palette_with(window: MainWindow, *tools: Tool) -> ToolPaletteDock:
    model = window.custom_palettes.model
    palette = model.new_palette("Mine")
    from dataclasses import replace

    model.update(replace(palette, tools=tools))
    window.custom_palettes_changed(palette.id)
    found = dock(window, palette.id)
    assert found.isVisible()
    return found


def drop(on: ToolPaletteDock, mime: QMimeData, at: QPoint | None = None) -> None:
    where = QPointF(at if at is not None else QPoint(on.width() // 2, on.height() - 5))
    event = QDropEvent(
        where,
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    on.dropEvent(event)


def tools_of(window: MainWindow, palette_id: int) -> tuple[Tool, ...]:
    return window.custom_palettes.model.palette(palette_id).tools


def test_a_ribbon_command_dropped_on_a_palette_becomes_its_tool_where_dropped(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    target = palette_with(window, command_tool("CIRCLE", "Circle"))
    assert target.acceptDrops()
    drop(target, command_mime("LINE"))
    assert tools_of(window, target.palette_id) == (
        command_tool("CIRCLE", "Circle"),
        command_tool("LINE", "Line"),
    ), "after the last, dropped below it"
    first = target.view.widgets[0]
    before = target.view.mapTo(target, first.geometry().topLeft()) + QPoint(1, 1)
    drop(target, command_mime("MOVE"), before)
    assert [t.macro for t in tools_of(window, target.palette_id)] == [
        "^C^C_MOVE",
        "^C^C_CIRCLE",
        "^C^C_LINE",
    ], "before the tool it was dropped on"
    assert saved(tmp_path)["palettes"][0]["tools"][0]["macro"] == "^C^C_MOVE"
    assert len(target.view.buttons) == 3, "the dock shows them"


def test_a_tool_dropped_past_a_rows_end_goes_before_the_next_row(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    target = palette_with(
        window, command_tool("LINE", "Line"), Tool(SEPARATOR), command_tool("ARC", "Arc")
    )
    line = target.view.widgets[0]
    at = line.mapTo(target.view, line.rect().center()) + QPoint(line.width(), 0)
    assert target.view.index_at(at) == 1, "right of the first row: before the separator"
    assert target.view.index_at(QPoint(0, target.view.height() + 50)) == 3, "below all: last"


def test_a_palette_takes_only_what_makes_tools(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    plain = QMimeData()
    plain.setText("LINE")
    assert not CustomPalettes.takes(plain)
    for mime in (command_mime("LINE"), block_mime(1, "Door"), entities_mime(1, (2,))):
        assert CustomPalettes.takes(mime)
    target = palette_with(window)
    drop(target, plain)
    assert tools_of(window, target.palette_id) == ()


def test_a_block_dropped_from_the_blocks_palette_keeps_where_it_comes_from(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    document = window.session.new_document()
    line, _ = document.add_line((0, 0), (1, 1))
    window.session.edit(document, lambda d: d.create_block("Door", (0, 0), [line])[1])
    assert window.show_panel("blocks")
    panel = window.blocks_panel
    row = panel.table.topLevelItem(0)
    assert row is not None
    payload = panel.table.mimeData([row])
    assert dragged_block(payload) == (document.id, "Door")
    assert dragged_block_source(payload) == "", "the drawing's own"
    target = palette_with(window)
    drop(target, payload)
    drop(target, block_mime(document.id, "Window", "/blocks/windows.dwg"))
    assert tools_of(window, target.palette_id) == (
        Tool(BLOCK, label="Door", block="Door"),
        Tool(BLOCK, label="Window", block="Window", source="/blocks/windows.dwg"),
    )


def test_objects_dropped_make_tools_as_autocads(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    document = window.session.new_document()
    line, _ = document.add_line((0, 0), (10, 0))
    document.set_entity_color([line], CadColor.from_index(1))
    circle, _ = document.add_circle((5, 5), 1)
    window.session.edit(document, lambda d: d.create_block("Door", (0, 0), [circle])[1])
    insert, _ = document.insert_block("Door", (3, 3), 2.0, 0.5)
    dims, _ = document.add_dimension((0, 0), (10, 0), (5, 3))
    target = palette_with(window)
    drop(target, entities_mime(document.id, (line, insert, dims[0])))
    made = tools_of(window, target.palette_id)
    assert made[0] == Tool(COMMAND, label="Line", macro="^C^C_LINE", layer="0", color="1")
    assert made[1].kind == BLOCK and made[1].block == "Door" and made[1].source == ""
    assert made[1].scale == 2.0 and abs(made[1].rotation - 28.64789) < 1e-4
    assert made[1].layer == "0" and made[1].color == "ByLayer"
    assert made[2].macro == "^C^C_DIMLINEAR"


def test_a_block_reference_of_a_saved_drawing_inserts_from_the_drawing_itself(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    document = window.session.new_document()
    path = tmp_path / "plan.dxf"
    window.session.save(document, path)
    # Made after saving: only the drawing in use has it, not its file.
    line, _ = document.add_line((0, 0), (1, 1))
    window.session.edit(document, lambda d: d.create_block("Door", (0, 0), [line])[1])
    insert, _ = document.insert_block("Door", (3, 3))
    target = palette_with(window)
    drop(target, entities_mime(document.id, (insert,)))
    (tool,) = tools_of(window, target.palette_id)
    assert tool.source == str(path), "where it comes from, for other drawings"
    before = {e.id for e in document.get_entities()}
    window.custom_palettes.run(tool)
    assert window.runner.active == "INSERT"
    window.runner.answer_point((5.0, 5.0))
    assert [e.kind for e in document.get_entities() if e.id not in before] == ["INSERT"]


def test_objects_that_make_no_tool_are_told(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    document = window.session.new_document()
    line, _ = document.add_line((0, 0), (10, 0))
    target = palette_with(window)
    other = window.session.new_document()
    drop(target, entities_mime(document.id, (line,)))
    assert window.session.active is other
    assert tools_of(window, target.palette_id) == ()
    assert window.statusBar().currentMessage() == "Only objects of the drawing in use make tools."

    hatch = SimpleNamespace(kind="HATCH", layer="0", color=CadColor.by_layer(), details=[])
    assert window.custom_palettes.entity_tool(hatch, other) is None  # type: ignore[arg-type]
    xline = SimpleNamespace(kind="XLINE", layer="0", color=CadColor.by_layer(), details=[])
    assert window.runner.registry.find("XLINE") is None
    assert window.custom_palettes.entity_tool(xline, other) is None, "no XLINE here yet"  # type: ignore[arg-type]


# Dragging onto a palette (D14)


def drawing_view(window: MainWindow) -> Viewport:
    document = window.session.active
    assert document is not None
    viewport = window.viewport_for(document)
    assert isinstance(viewport, Viewport)
    return viewport


def test_the_selection_is_dragged_from_one_of_its_objects_while_a_palette_is_open(
    qtbot: QtBot, tmp_path: Path, monkeypatch: Any
) -> None:
    window = make(qtbot, tmp_path)
    document = window.session.new_document()
    line, _ = document.add_line((0, 0), (10, 0))
    window.session.select(document, [line])
    viewport = drawing_view(window)
    assert viewport.selected == (line,)
    monkeypatch.setattr(viewport, "pick_at", lambda _at: line)
    started: list[QDrag] = []
    monkeypatch.setattr(CustomPalettes, "start_drag", staticmethod(started.append))
    press, far = QPoint(100, 100), QPoint(130, 100)

    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=press)
    QTest.mouseMove(viewport, far)
    assert started == [], "no custom palette open: a window, as before"
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=far)

    palette_with(window)
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=press)
    QTest.mouseMove(viewport, far)
    assert len(started) == 1
    assert dragged_entities(started[0].mimeData()) == (document.id, (line,))
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=far)

    monkeypatch.setattr(viewport, "pick_at", lambda _at: None)
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=press)
    QTest.mouseMove(viewport, far)
    assert len(started) == 1, "from empty space: a window"
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=far)


def ribbon_button(window: MainWindow, name: str) -> QToolButton:
    found = [
        b
        for b in window.findChildren(QToolButton, f"ribbon_button_{name}")
        if b.isVisibleTo(window)
    ]
    assert found
    return found[0]


def test_a_ribbon_command_is_dragged_while_a_palette_is_open(
    qtbot: QtBot, tmp_path: Path, monkeypatch: Any
) -> None:
    window = make(qtbot, tmp_path)
    window.session.new_document()
    started: list[QDrag] = []
    monkeypatch.setattr(CustomPalettes, "start_drag", staticmethod(started.append))
    button = ribbon_button(window, "line")
    press, far = QPoint(5, 5), QPoint(40, 5)
    QTest.mousePress(button, Qt.MouseButton.LeftButton, pos=press)
    QTest.mouseMove(button, far)
    QTest.mouseRelease(button, Qt.MouseButton.LeftButton, pos=press)
    assert started == [] and window.runner.active == "LINE", "no palette open: a click"
    window.command_window.escape()

    palette_with(window)
    QTest.mousePress(button, Qt.MouseButton.LeftButton, pos=press)
    QTest.mouseMove(button, far)
    assert len(started) == 1 and dragged_command(started[0].mimeData()) == "LINE"
    assert not button.isDown()
