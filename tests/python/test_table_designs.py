"""The Design group of the Table Editor tab (ADR 0069 D6): the gallery of
predefined designs, its color, the user's own, and the parts shown."""

import json
from collections.abc import Iterator
from functools import partial
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QContextMenuEvent, QEnterEvent, QFocusEvent, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QWidget
from pytestqt.qtbot import QtBot
from test_table_editor import A3
from test_table_tools import Editor
from test_workspaces import ribbon

from arqstudiocad.core import CadColor, CadDocument, CadError
from arqstudiocad.i18n import set_language
from arqstudiocad.table_designs import (
    COLORS,
    FIRST,
    GROUPS,
    Design,
    Kept,
    design_name,
    group_designs,
    next_name,
    read_kept,
    write_kept,
)
from arqstudiocad.table_styles import cell_name, is_of_design
from arqstudiocad.ui.table_design import (
    CARD,
    COLUMNS,
    WAIT,
    DesignCard,
    DesignPanel,
    DesignParts,
    paint_design,
)
from arqstudiocad.ui.table_format import ColorPanel
from arqstudiocad.ui.table_style_editor import TableStyleEditor
from arqstudiocad.ui.table_tools import TableTools

ORANGE: Design = ("dark2", COLORS["orange"])


class Sheet(Editor):
    @property
    def tools(self) -> TableTools:
        return self.window.table_tools


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Sheet]:
    made = Sheet(qtbot)
    made.click(A3)
    yield made
    set_language("en")


@pytest.fixture
def gallery(table: Sheet, qtbot: QtBot) -> DesignPanel:
    return opened(table, qtbot)


def opened(table: Sheet, qtbot: QtBot) -> DesignPanel:
    panel = DesignPanel(table.window, table.tools)
    qtbot.addWidget(panel)
    panel.popup(QPoint(0, 0))
    qtbot.waitUntil(panel.isVisible)
    return panel


def card(panel: DesignPanel, name: str) -> DesignCard:
    return next(card for row in panel.gallery.rows for card in row if card.name == name)


def style(table: Sheet) -> str | None:
    return table.document.table_style_of(table.table)


def test_the_designs_are_named_without_commas() -> None:
    names = [design_name(d) for group in GROUPS for d in group_designs(group)]
    assert len(set(names)) == len(names) == 8 * COLUMNS
    assert names[:2] == ["Light 1 black", "Light 1 blue"]
    assert design_name(("medium3", (1, 2, 255))) == "Medium 3 #0102FF"
    assert design_name(ORANGE) == "Dark 2 orange"
    set_language("es")
    assert design_name(FIRST) == "Medio 1 azul"
    set_language("en")


def test_the_kept_ones_are_read_back_and_the_damaged_left_out() -> None:
    kept = [Kept("Mine", ORANGE), Kept("My design 1", FIRST)]
    assert read_kept(write_kept(kept)) == kept
    assert next_name(kept) == "My design 2"
    for damaged in (None, 3, "{", "3", '[["a"]]', '[["a", "dark9", [1, 2, 3]]]'):
        assert read_kept(damaged) == []
    assert read_kept(json.dumps([["a", "dark1", [1, 2, 256]], ["", "dark1", [1, 2, 3]]])) == []


def test_a_design_is_given_colored_and_taken_out_in_one_step_each(table: Sheet) -> None:
    tools, steps = table.tools, len(table.steps)
    assert tools.look == {"design": None, "base": None, "options": None}
    assert not tools.actions["table:remove_design"].isEnabled()
    icon = tools.actions["table:design_color"].icon().cacheKey()
    tools.set_design(ORANGE, design_name(ORANGE))
    assert style(table) == "Dark 2 orange"
    assert tools.look is not None and tools.look["design"] == ORANGE
    assert tools.color("table:design_color") == CadColor.from_rgb(*ORANGE[1])
    assert tools.actions["table:design_color"].icon().cacheKey() != icon
    tools.set_design_color(CadColor.from_index(1))
    assert style(table) == "Dark 2 #FF0000"
    assert table.document.table_styles() == ["Dark 2 #FF0000", "Standard"], "the other one goes"
    tools.set_design_color(None)
    assert len(table.steps) == steps + 2
    table.run("remove_design")
    assert (style(table), table.document.table_styles()) == ("Standard", ["Standard"])
    assert len(table.steps) == steps + 3
    assert table.cells.cell == (2, 0), "the table is still being edited"
    # A color alone gives the first design.
    tools.set_design_color(CadColor.from_rgb(0, 0, 255))
    assert style(table) == "Medium 1 #0000FF"
    for _ in range(4):
        table.document.undo()
    assert (style(table), table.document.table_styles()) == ("Standard", ["Standard"])


def test_the_gallery_has_every_design_and_the_tables_chosen(table: Sheet, qtbot: QtBot) -> None:
    panel = opened(table, qtbot)
    assert [len(row) for row in panel.gallery.rows] == [1] + [COLUMNS] * 8
    assert [c.name for row in panel.gallery.rows for c in row if c.isChecked()] == ["Standard"]
    assert not panel.remove_button.isEnabled()
    panel.close()
    table.tools.set_design(ORANGE, design_name(ORANGE))
    panel.popup(QPoint(0, 0))
    assert [c.name for row in panel.gallery.rows for c in row if c.isChecked()] == ["Dark 2 orange"]
    qtbot.waitUntil(lambda: panel.gallery.verticalScrollBar().value() > 0)
    panel.gallery.rows[-1][0].setFocus()
    QTest.keyClick(panel.gallery.rows[-1][0], Qt.Key.Key_Down)
    assert panel.focusWidget() is panel.remove_button
    panel.remove_button.click()
    assert style(table) == "Standard"
    assert not panel.isVisible()
    # The first is the table style a design goes back to.
    table.edit(lambda d: d.create_table_style("Mine"))
    table.edit(lambda d: d.set_table_style(table.table, "Mine"))
    table.tools.set_design(ORANGE, design_name(ORANGE))
    panel.popup(QPoint(0, 0))
    assert panel.gallery.rows[0][0].name == "Mine"


def test_the_table_shows_the_one_pointed_at(
    table: Sheet, gallery: DesignPanel, qtbot: QtBot
) -> None:
    steps, undo = len(table.steps), table.document.undo_name
    card(gallery, "Dark 1 green").pointed.emit()
    qtbot.waitUntil(lambda: style(table) == "Dark 1 green")
    card(gallery, "Dark 1 green").left.emit()
    card(gallery, "Light 2 blue").pointed.emit()
    qtbot.waitUntil(lambda: style(table) == "Light 2 blue")
    assert table.document.table_styles() == ["Light 2 blue", "Standard"]
    card(gallery, "Light 2 blue").left.emit()
    qtbot.waitUntil(lambda: style(table) == "Standard")
    card(gallery, "Light 2 blue").pointed.emit()
    qtbot.waitUntil(lambda: style(table) == "Light 2 blue")
    gallery.close()
    assert (style(table), table.document.table_styles()) == ("Standard", ["Standard"])
    assert (table.document.undo_name, len(table.steps)) == (undo, steps), "nothing was done"
    # Closed, it shows nothing, and a step begun since is another's.
    card(gallery, "Dark 1 green").pointed.emit()
    table.document.begin_group("MOVE")
    qtbot.wait(3 * WAIT)
    assert style(table) == "Standard"
    table.document.end_group()


def test_the_mouse_and_the_keyboard_point_at_a_card(
    table: Sheet, gallery: DesignPanel, qtbot: QtBot
) -> None:
    green = card(gallery, "Dark 1 green")
    shown: list[str] = []
    green.pointed.connect(lambda: shown.append("on"))
    green.left.connect(lambda: shown.append("off"))
    over = QPointF(9, 9)
    for event in (
        QEnterEvent(over, over, over),
        QEvent(QEvent.Type.Leave),
        QFocusEvent(QEvent.Type.FocusIn),
        QFocusEvent(QEvent.Type.FocusOut),
    ):
        QApplication.sendEvent(green, event)
    assert shown == ["on", "off"] * 2


def test_what_is_being_written_is_kept_and_a_locked_table_left(table: Sheet, qtbot: QtBot) -> None:
    table.type("7")
    table.tools.try_design(ORANGE, design_name(ORANGE))
    assert style(table) == "Dark 2 orange"
    table.tools.stop_trying()
    assert (style(table), table.text(2, 0)) == ("Standard", "7")
    table.tools.try_design(ORANGE, design_name(ORANGE))
    table.tools.set_design(FIRST, design_name(FIRST))
    table.document.undo()
    assert style(table) == "Standard", "the one tried is no step"
    layer = table.document.current_layer.id
    table.edit(lambda d: d.set_layer_locked(layer, True))
    table.tools.try_design(ORANGE, design_name(ORANGE))
    assert style(table) == "Standard"
    with pytest.raises(CadError):
        table.document.cancel_group()  # none was begun


def test_a_click_gives_the_one_pointed_at_in_one_step(
    table: Sheet, gallery: DesignPanel, qtbot: QtBot
) -> None:
    card(gallery, "Medium 2 yellow").pointed.emit()
    qtbot.waitUntil(lambda: style(table) == "Medium 2 yellow")
    card(gallery, "Medium 2 yellow").click()
    assert not gallery.isVisible()
    assert style(table) == "Medium 2 yellow"
    table.document.undo()
    assert style(table) == "Standard"


def test_the_arrows_go_over_the_cards(table: Sheet, gallery: DesignPanel) -> None:
    rows = gallery.gallery.rows
    rows[0][0].setFocus()

    def press(key: Qt.Key) -> QWidget | None:
        QTest.keyClick(gallery.focusWidget() or gallery, key)
        return gallery.focusWidget()

    assert press(Qt.Key.Key_Down) is rows[1][0]
    assert press(Qt.Key.Key_Right) is rows[1][1]
    assert press(Qt.Key.Key_Down) is rows[2][1]
    assert press(Qt.Key.Key_Up) is rows[1][1]
    assert press(Qt.Key.Key_Up) is rows[0][0], "the last of a shorter row"
    assert press(Qt.Key.Key_Up) is rows[0][0]
    bar = gallery.gallery.verticalScrollBar()
    rows[1][3].setFocus()
    for row in rows[2:]:
        assert press(Qt.Key.Key_Down) is row[3]
    assert (foot := bar.value()) > 0, "the list follows"
    for _ in range(6 * COLUMNS):
        press(Qt.Key.Key_Left)
    assert gallery.focusWidget() is rows[2][3]
    assert bar.value() < foot
    rows[8][3].setFocus()
    assert press(Qt.Key.Key_Down) is gallery.close_button
    rows[8][3].setFocus()
    QTest.keyClick(gallery, Qt.Key.Key_Return)
    assert style(table) == rows[8][3].name


def test_the_users_designs_are_kept_for_every_drawing(
    table: Sheet, qtbot: QtBot, tmp_path: Path
) -> None:
    settings = QSettings(str(tmp_path / "own.ini"), QSettings.Format.IniFormat)
    tools = table.tools
    tools._settings = settings
    table.run("save_design")
    assert tools.kept_designs() == [], "there is none to keep"
    tools.set_design(ORANGE, design_name(ORANGE))
    table.run("save_design")
    table.run("save_design")
    kept = [Kept("My design 1", ORANGE)]
    assert tools.kept_designs() == kept, "once"
    tools.set_design(None)
    panel = opened(table, qtbot)
    assert [c.name for c in panel.gallery.rows[0]] == ["My design 1"]
    assert panel.gallery.rows[0][0]._own and not panel.gallery.rows[1][0]._own
    panel.gallery.rows[0][0].click()
    assert style(table) == "My design 1"
    panel.popup(QPoint(0, 0))
    panel.gallery.rows[0][0].forgotten.emit()
    assert tools.kept_designs() == []
    assert panel.gallery.rows[0][0].name == "Standard"


def test_the_parts_are_shown_and_hidden(table: Sheet, qtbot: QtBot) -> None:
    parts = DesignParts(table.tools)
    qtbot.addWidget(parts)
    parts.show()
    enabled = [name for name, box in parts.boxes.items() if box.isEnabled()]
    assert enabled == ["total"], "the others are of a design"
    assert parts.note.isVisible()
    table.tools.set_design(ORANGE, design_name(ORANGE))
    assert not parts.note.isVisible()
    on = [name for name, box in parts.boxes.items() if box.isChecked()]
    assert on == ["header", "bands"]
    for name in ("header", "bands", "columns", "first", "last"):
        before = dict(table.document.table_look(table.table)["options"] or {})
        parts.boxes[name].click()
        after = table.document.table_look(table.table)["options"]
        assert after == {**before, name: not before[name]}
        assert parts.boxes[name].isChecked() == (not before[name])
    parts.boxes["total"].click()
    assert "total_row" in table.pressed()
    assert parts.boxes["total"].isChecked()
    parts.boxes["total"].click()
    assert not parts.boxes["total"].isChecked()
    table.run("total_row")
    assert parts.boxes["total"].isChecked()
    table.leave_by_click()
    assert not any(box.isEnabled() for box in parts.boxes.values())
    assert not parts.note.isVisible(), "there is no table"


def test_the_group_is_in_the_tab(table: Sheet) -> None:
    group = next(
        g for g in ribbon(table.window).tab_groups("table_editor") if g.group.name == "table_design"
    )
    names = [g.group.name for g in ribbon(table.window).tab_groups("table_editor")]
    at = names.index("table_design")
    assert (names[at - 1], names[at + 1]) == ("table_data", "table_configuration")
    panel = group.name_panel
    assert panel is not None
    panel.aboutToShow.emit()
    assert isinstance(panel.controls["control:table_design"], DesignParts)
    assert "Parts of the design" not in [label.text() for label in panel.findChildren(QLabel)]


def test_its_color_is_always_one(table: Sheet, qtbot: QtBot) -> None:
    """There is no color of the table style for a design."""
    given: list[CadColor | None] = []
    panel = ColorPanel(table.window, False, given.append, lambda: None, any_way=False)
    qtbot.addWidget(panel)
    panel.popup(QPoint(0, 0))
    assert list(panel.named) == ["more"]
    panel.buttons[0].setFocus()
    QTest.keyClick(panel, Qt.Key.Key_Up)
    assert panel.focusWidget() is panel.named["more"]
    button = next(
        b
        for g in ribbon(table.window).tab_groups("table_editor")
        for b in g.buttons
        if isinstance(b.menu(), ColorPanel) and g.group.name == "table_design"
    )
    menu = button.menu()
    assert isinstance(menu, ColorPanel)
    menu.popup(QPoint(0, 0))
    assert list(menu.named) == ["more"]
    menu.close()


def test_only_the_users_designs_are_taken_out(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[list[str]] = []

    class Menu(QMenu):
        def exec(self, *_at: object) -> None:  # type: ignore[override]
            opened.append([action.text() for action in self.actions()])
            self.actions()[0].trigger()

    monkeypatch.setattr("arqstudiocad.ui.table_design.QMenu", Menu)
    for own in (False, True):
        made = DesignCard(ORANGE, "One", own)
        qtbot.addWidget(made)
        gone: list[bool] = []
        made.forgotten.connect(partial(gone.append, True))
        at = QPoint(5, 5)
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at, at)
        QApplication.sendEvent(made, event)
        assert gone == [True] * own
    assert opened == [["Remove from My Designs"]]


def test_a_design_drawn_small(qtbot: QtBot) -> None:
    def drawn(design: Design | None) -> QImage:
        image = QImage(CARD, QImage.Format.Format_RGB32)
        painter = QPainter(image)
        paint_design(painter, image.rect(), design)
        painter.end()
        return image

    def seen(image: QImage, x: int, y: int) -> tuple[int, int, int]:
        color = image.pixelColor(x, y)
        return color.red(), color.green(), color.blue()

    dark = drawn(ORANGE)
    rows, grid = CadDocument.table_design_thumb(*ORANGE)
    fills = [fill.display_rgb() for fill, _ink, _line in rows if fill is not None]
    assert [seen(dark, 1, y) for y in (2, 11, 20, 29, 38)] == fills
    assert grid is None
    white = drawn(("medium2", COLORS["blue"]))
    assert seen(white, 1, 9) == (255, 255, 255), "the line under its header"
    assert seen(white, 4, 5) == (255, 255, 255), "what it says"
    assert seen(white, 4, 14) == (0x16, 0x16, 0x16)
    plain = drawn(None)
    assert seen(plain, 1, 2) == (255, 255, 255)
    assert seen(plain, 11, 3) == (0x16, 0x16, 0x16), "its lines"
    with pytest.raises(ValueError, match="dark9"):
        CadDocument.table_design_thumb("dark9", (0, 0, 0))


def test_the_cell_styles_of_a_design_keep_their_names(table: Sheet) -> None:
    document, orange = table.document, design_name(ORANGE)
    with pytest.raises(CadError, match="not a valid"):
        document.set_table_design(table.table, ORANGE, "a,b")
    table.tools.set_design(ORANGE, orange)
    settings = document.table_style_settings(orange)
    of_design = [cell for cell in settings["cells"] if is_of_design(cell, settings)]
    assert len(of_design) == 7
    window = TableStyleEditor(document, orange, settings, orange, lambda changes: None, 1)
    for at, cell in enumerate(settings["cells"]):
        window.cells.setCurrentIndex(at)
        window.cells.activated.emit(at)
        assert not window.rename_cell_button.isEnabled(), cell["name"]
    set_language("es")
    assert [cell_name(cell) for cell in of_design][:3] == ["Banda 1", "Banda 2", "Columna lateral"]
    set_language("en")
    # One of the user's that happens to be called so is as any other.
    plain = document.table_style_settings("Standard")
    own = {**plain["cells"][2], "id": 0, "name": "Total"}
    plain["cells"].append(own)  # type: ignore[arg-type]
    assert not is_of_design(plain["cells"][-1], plain)
