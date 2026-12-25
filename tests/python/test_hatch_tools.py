"""The hatch tools of a custom palette (ADR 0070 D5, ADR 0058 D5; delivery
5c): made of a pattern, a color or a gradient, or of a hatch dragged there,
changed in Palette Settings and used."""

import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QDrag, QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent
from PySide6.QtWidgets import QApplication, QFormLayout, QLabel, QWidget
from pytestqt.qtbot import QtBot
from test_custom_palettes import (
    customize,
    dock,
    drop,
    make,
    palette_with,
    saved,
    tools_of,
)

from arqstudiocad.commands.hatch import parse_color
from arqstudiocad.core import CadColor, CadDocument, CadHatchLook
from arqstudiocad.events import CommandMessage
from arqstudiocad.hatch_patterns import HatchPattern, PatternLine, bundled_patterns
from arqstudiocad.hatch_settings import GradientFill, HatchSettings, SolidFill
from arqstudiocad.tool_hatches import pattern_in, settings_of_tool, tool_with, with_pattern
from arqstudiocad.tool_palettes import HATCH, LIST, Tool, ToolHatch
from arqstudiocad.ui.custom_palettes import CustomPalettes
from arqstudiocad.ui.custom_palettes_page import CustomPalettesPage
from arqstudiocad.ui.hatch_properties import MANAGE
from arqstudiocad.ui.hatch_tool_form import bundled, tool_icon
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.tool_drag import entities_mime
from arqstudiocad.ui.tool_palette_view import two_lines

BRICK = next(p for p in bundled_patterns() if p.name.upper() == "LINES-45")
OTHER = next(p for p in bundled_patterns() if p.name.upper() == "GRID-SQUARE")
OWN = HatchPattern("MY_FLOOR", "Floor", (PatternLine(0.5, (1, 2), 0.0, 60.0, (3.0, -2.0)),))
RED = CadColor.from_index(1)


# The tool and the file


@pytest.mark.parametrize(
    "tool",
    [
        tool_with(BRICK, "a"),
        tool_with(OWN, "b"),
        tool_with(SolidFill("Wood", CadColor.from_rgb(10, 20, 30)), "c"),
        tool_with(GradientFill("Sky", "SPHERICAL", (RED, RED), 0.5, False), "d"),
        Tool(HATCH, label="e", pattern="LINES-45", scale=2.5, rotation=30, layer="W", color="3"),
        Tool(
            HATCH,
            hatch=ToolHatch(
                "lines",
                spacing=3,
                double=True,
                background="5",
                background_transparency=20,
                transparency=0,
                islands="outer",
            ),
        ),
    ],
)
def test_a_tool_is_read_back_as_it_was_written(tool: Tool) -> None:
    written = json.loads(json.dumps(tool.to_json()))
    assert Tool.from_json(written) == tool


@pytest.mark.parametrize(
    "wrong",
    [
        {"fill": "smoke"},
        {"scale": 0},
        {"spacing": -1},
        {"transparency": 95},
        {"colors": ["1"]},
        {"gradient": "SQUARE"},
        {"lines": [[1, 2]]},
        {"islands": 3},
    ],
)
def test_a_tool_that_cannot_be_so_is_kept_as_it_was_read(wrong: dict[str, Any]) -> None:
    data = {"kind": "hatch", "label": "x", "pattern": "LINES-45"} | wrong
    tool = Tool.from_json(data)
    assert not tool.known
    assert tool.to_json() == data


def test_a_tool_sets_the_hatch_and_not_how_its_areas_are_looked_for() -> None:
    last = HatchSettings(gap=3.0, separate=True, color=RED, origin=(5.0, 5.0))
    tool = Tool(HATCH, pattern="lines-45", scale=2.0, rotation=90.0, layer="Walls", color="ByLayer")
    settings = settings_of_tool(tool, bundled(), last)
    assert settings is not None
    assert settings.pattern == BRICK
    assert (settings.scale, settings.layer) == (2.0, "Walls")
    assert settings.angle == pytest.approx(math.pi / 2)
    assert settings.color == CadColor.by_layer()
    assert settings.gap == 3.0 and settings.separate
    assert settings.origin == (0.0, 0.0)
    assert last.pattern is None and last.color == RED, "the last one is as it was"
    assert settings_of_tool(Tool(HATCH, pattern="NONE"), bundled(), last) is None


def test_a_tool_keeps_the_lines_of_a_pattern_that_is_not_ours() -> None:
    tool = tool_with(OWN, "Floor")
    kept = pattern_in(tool, {})
    assert kept is not None and kept.lines == OWN.lines
    back = with_pattern(tool, BRICK)
    assert back.hatch is not None and back.hatch.lines == ()
    assert pattern_in(back, bundled()) == BRICK


# Using it


def room(window: MainWindow) -> CadDocument:
    document = window.session.new_document()
    corners = [(0.0, 0.0), (1000.0, 0.0), (1000.0, 800.0), (0.0, 800.0)]
    for start, end in zip(corners, corners[1:] + corners[:1], strict=True):
        document.add_line(start, end)
    return document


def hatches(document: CadDocument) -> list[CadHatchLook]:
    looks = [document.hatch_look(e.id) for e in document.get_entities() if e.kind == "HATCH"]
    return [look for look in looks if look is not None]


def test_a_click_on_the_tool_fills_areas_and_the_next_hatch_is_as_the_last(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    tool = Tool(HATCH, label="Red", color="1", hatch=ToolHatch("solid", transparency=40))
    target = palette_with(window, tool)
    document = room(window)
    button = target.view.buttons[0]
    assert button is not None
    assert button.toolTip() == "Hatch with Red"
    button.click()
    assert window.runner.active == "HATCH"
    assert button.isChecked()
    assert target.hint.text() == "Click an area of the drawing to fill it."
    window.runner.answer_point((500.0, 400.0))
    qtbot.waitUntil(lambda: not window.runner.busy, timeout=5000)
    window.runner.execute("")
    qtbot.waitUntil(lambda: window.runner.active is None, timeout=5000)
    (look,) = hatches(document)
    assert (look.kind, look.transparency) == ("solid", 40)
    assert not button.isChecked()
    assert target.hint.text().startswith("Drag a selected hatch")
    window.runner.context.ui.show_hatching = window.show_hatching  # type: ignore[union-attr, method-assign]
    window.runner.execute("HATCH")
    qtbot.waitUntil(lambda: window.hatch_tools.making is not None, timeout=5000)
    making = window.hatch_tools.making
    assert making is not None and making.settings.kind == "pattern", "as if no tool was used"


def test_a_tool_whose_pattern_or_layer_is_not_here_tells_it(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    room(window)
    heard: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda event: heard.append(event.text))
    window.custom_palettes.run(Tool(HATCH, label="x", pattern="GONE"))
    assert window.runner.active is None
    assert any("There is no pattern called GONE." in each for each in heard)
    window.custom_palettes.run(Tool(HATCH, label="x", pattern="LINES-45", layer="Walls"))
    assert "There is no layer called Walls." in heard
    assert window.runner.active == "HATCH", "it goes to the current one"


def test_each_tool_shows_what_it_fills_with(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    look = QApplication.palette()
    red = Tool(HATCH, color="1", hatch=ToolHatch("solid"))
    icon = tool_icon(red, QSize(32, 32), look)
    assert icon is not None
    assert icon.pixmap(32, 32).toImage().pixelColor(16, 16).red() > 200
    assert tool_icon(Tool(HATCH, pattern="GONE"), QSize(32, 32), look) is None
    assert not window.custom_palettes.icon_of(Tool(HATCH, pattern="GONE")).isNull()


# Dragging a hatch there


def drawn(window: MainWindow, tool: Tool) -> tuple[CadDocument, int]:
    """A room hatched by ``tool``."""
    document = room(window)
    settings = settings_of_tool(tool, bundled(), HatchSettings())
    assert settings is not None
    window.custom_palettes.run(tool)
    window.runner.answer_point((500.0, 400.0))
    window.runner.execute("")
    (hatch,) = [e.id for e in document.get_entities() if e.kind == "HATCH"]
    return document, hatch


def test_a_hatch_dropped_on_a_palette_becomes_a_tool_that_makes_it_again(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path)
    tool = Tool(
        HATCH,
        pattern="LINES-45",
        scale=7.0,
        rotation=30.0,
        color="1",
        hatch=ToolHatch(automatic=False, background="5", transparency=25),
    )
    document, hatch = drawn(window, tool)
    heard: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda event: heard.append(event.text))
    target = palette_with(window)
    drop(target, entities_mime(document.id, (hatch,)))
    (made,) = tools_of(window, target.palette_id)
    assert (made.pattern, made.color) == ("LINES-45", "1")
    assert (made.scale, made.rotation) == pytest.approx((7.0, 30.0))
    assert made.hatch is not None and not made.hatch.automatic
    assert (made.hatch.background, made.hatch.transparency) == ("5", 25)
    assert heard == [f"Tool added to Mine: {made.label}"]
    assert Tool.from_json(saved(tmp_path)["palettes"][0]["tools"][0]) == made
    window.custom_palettes.run(made)
    window.runner.answer_point((500.0, 400.0))
    window.runner.execute("")
    first, second = hatches(document)
    assert second.pattern is not None and first.pattern is not None
    assert second.pattern[0] == first.pattern[0]
    assert (second.angle, second.scale) == pytest.approx((first.angle, first.scale))
    assert (second.background, second.transparency) == (first.background, first.transparency)


def test_a_scale_that_was_automatic_stays_so(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    document, hatch = drawn(window, tool_with(BRICK, "x"))
    (info,) = document.get_entities([hatch])
    made = window.custom_palettes.entity_tool(info, document)
    assert made is not None and made.hatch is not None and made.hatch.automatic


@pytest.mark.parametrize("view", ["icons", LIST])
def test_while_dragging_the_palette_says_where_it_goes(
    qtbot: QtBot, tmp_path: Path, view: str
) -> None:
    window = make(qtbot, tmp_path)
    document, hatch = drawn(window, tool_with(BRICK, "x"))
    target = palette_with(window, tool_with(BRICK, "One"), tool_with(OTHER, "Two"))
    model = window.custom_palettes.model
    model.update(replace(model.palette(target.palette_id), view=view))
    window.custom_palettes_changed(target.palette_id)
    mime = entities_mime(document.id, (hatch,))
    enter = QDragEnterEvent(
        QPoint(target.width() // 2, target.height() - 60),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    target.dragEnterEvent(enter)
    move = QDragMoveEvent(
        QPoint(target.width() // 2, target.height() - 60),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    target.dragMoveEvent(move)
    assert target.mark.isVisible() and target.mark.line is not None
    assert target.hint.text() == "Drop to add the tool."
    target.dragLeaveEvent(QDragLeaveEvent())
    assert not target.mark.isVisible()
    assert target.hint.text().startswith("Drag a selected hatch")


def test_a_hatch_is_dragged_with_its_picture_and_name(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = make(qtbot, tmp_path)
    document, hatch = drawn(window, tool_with(BRICK, "x"))
    palette_with(window)
    drags: list[QDrag] = []
    monkeypatch.setattr(CustomPalettes, "start_drag", staticmethod(drags.append))
    window.custom_palettes.drag_objects(window, document.id, (hatch,))
    (drag,) = drags
    assert drag.pixmap().deviceIndependentSize().width() > 60


# Palette Settings


@pytest.fixture
def page(qtbot: QtBot, tmp_path: Path) -> CustomPalettesPage:
    window = make(qtbot, tmp_path)
    room(window).create_layer("Walls")
    _dialog, page = customize(window)
    page.new_palette()
    page.choose_kind(HATCH)
    page.window_used = window  # type: ignore[attr-defined]
    return page


def in_form(page: CustomPalettesPage, name: str) -> Any:
    return page.properties.findChild(QWidget, name)


def names(page: CustomPalettesPage) -> list[str]:
    rows = []
    for n in range(page.form.rowCount()):
        item = page.form.itemAt(n, QFormLayout.ItemRole.LabelRole)
        label = None if item is None else item.widget()
        rows.append(label.text() if isinstance(label, QLabel) else "")
    return rows


def pick(page: CustomPalettesPage, name: str, row: int) -> None:
    box = in_form(page, name)
    box.setCurrentIndex(row)
    box.activated.emit(row)


def typed(page: CustomPalettesPage, name: str, text: str) -> None:
    box = in_form(page, name)
    box.setText(text)
    box.editingFinished.emit()


def the_tool(page: CustomPalettesPage) -> Tool:
    tool = page.tool()
    assert tool is not None
    return tool


def test_everything_to_fill_with_is_offered_and_found(page: CustomPalettesPage) -> None:
    groups = {offer.group for offer in page.offer_items}
    assert {"Bundled", "Solids", "Gradients"} <= groups
    assert not page.search.isHidden()

    def seen() -> list[str]:
        rows = range(page.offers.topLevelItemCount())
        return [
            page.offer_items[n].tool.pattern
            for n in rows
            if not page.offers.topLevelItem(n).isHidden()  # type: ignore[union-attr]
        ]

    page.search.setText("lines-45")
    assert "LINES-45" in seen() and len(seen()) < 9
    page.search.setText("zzzz")
    assert seen() == [] and not page.nothing.isHidden()
    page.choose_kind("text")
    assert page.nothing.isHidden() and page.search.isHidden()


def test_only_what_the_tool_uses_is_shown(page: CustomPalettesPage) -> None:
    page.add_tool(tool_with(BRICK, "a"))
    assert names(page) == [
        "Name",
        "Pattern",
        "Angle",
        "Scale",
        "Color",
        "Background color",
        "Transparency",
        "Layer",
    ]
    page.add_tool(tool_with(SolidFill("Red", RED), "b"))
    assert names(page) == ["Name", "Color", "Transparency", "Layer"]
    page.add_tool(tool_with(GradientFill("g", "LINEAR", (RED, RED)), "c"))
    assert names(page) == [
        "Name",
        "Figure",
        "First color",
        "Second color",
        "Angle",
        "Transparency",
        "Layer",
    ]


def test_the_properties_of_a_hatch_tool_are_changed(page: CustomPalettesPage) -> None:
    page.add_tool(tool_with(BRICK, "a"))
    assert in_form(page, "scale").text() == ""
    assert in_form(page, "scale").placeholderText() == "Automatic"
    typed(page, "scale", "2.5")
    typed(page, "rotation", "45°")
    typed(page, "transparency", "30")
    layer = in_form(page, "layer")
    pick(page, "layer", layer.findData("Walls"))
    color = in_form(page, "color")
    pick(page, "color", color.findData("1"))
    background = in_form(page, "background")
    pick(page, "background", background.findData("5"))
    tool = the_tool(page)
    assert (tool.scale, tool.rotation, tool.layer, tool.color) == (2.5, 45.0, "Walls", "1")
    assert tool.hatch is not None
    assert (tool.hatch.transparency, tool.hatch.background) == (30, "5")
    assert not tool.hatch.automatic
    pattern = in_form(page, "pattern")
    rows = [n for n in range(pattern.count()) if pattern.itemData(n) == OTHER]
    pick(page, "pattern", rows[0])
    assert the_tool(page).pattern == OTHER.name
    typed(page, "scale", "")
    hatch = the_tool(page).hatch
    assert hatch is not None and hatch.automatic


def test_a_number_that_cannot_be_is_told_and_nothing_changes(page: CustomPalettesPage) -> None:
    page.add_tool(tool_with(BRICK, "a"))
    before = the_tool(page)
    bar = page.window_used.statusBar()  # type: ignore[attr-defined]
    typed(page, "scale", "0")
    assert bar.currentMessage() == "The scale and the spacing must be greater than 0."
    assert in_form(page, "scale").text() == ""
    typed(page, "rotation", "x")
    assert "x is not a number" in bar.currentMessage()
    assert the_tool(page) == before


def test_the_manager_gives_the_tool_another_filling(page: CustomPalettesPage) -> None:
    answers: list[SolidFill | None] = [None, SolidFill("Red", RED)]
    window = page.window_used  # type: ignore[attr-defined]
    window.choose_filling = lambda: answers.pop(0)
    page.add_tool(tool_with(BRICK, "a"))
    pattern = in_form(page, "pattern")
    pick(page, "pattern", pattern.findData(MANAGE))
    assert in_form(page, "pattern").currentData() == BRICK, "given up: as it was"
    pick(page, "pattern", in_form(page, "pattern").findData(MANAGE))
    tool = the_tool(page)
    assert tool.hatch is not None and tool.hatch.fill == "solid"
    assert parse_color(tool.color) == RED
    assert tool.label == "a"


def test_the_keyboard_stays_in_its_row(page: CustomPalettesPage, qtbot: QtBot) -> None:
    page.add_tool(tool_with(BRICK, "a"))
    page.window().show()
    page.window().activateWindow()
    box = in_form(page, "rotation")
    box.setFocus()
    qtbot.waitUntil(box.hasFocus)
    box.setText("15")
    qtbot.keyClick(box, Qt.Key.Key_Return)  # type: ignore[no-untyped-call]
    assert the_tool(page).rotation == 15.0
    qtbot.waitUntil(lambda: in_form(page, "rotation").hasFocus())


def test_a_name_takes_two_lines_at_most(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path)
    metrics = window.fontMetrics()
    text = two_lines("Brick with half a bond and a very long name", metrics, 80)
    assert text.count("\n") == 1
    assert all(metrics.horizontalAdvance(line) <= 80 for line in text.split("\n"))
    assert two_lines("Brick", metrics, 80) == "Brick"
    target = palette_with(window, tool_with(BRICK, "Brick with half a bond"))
    button = dock(window, target.palette_id).view.buttons[0]
    assert button is not None and button.accessibleName() == "Brick with half a bond"
    assert QPointF(button.pos()).x() >= 0
