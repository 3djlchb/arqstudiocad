"""Group Order, of the Table Editor tab (ADR 0069 D5): the window, what the
ribbon shows after it, and that it is kept."""

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLineEdit
from pytestqt.qtbot import QtBot
from test_table_editor import A3
from test_table_tools import Editor
from test_workspaces import ribbon

from arqstudiocad.ui import group_order_dialog
from arqstudiocad.ui.group_order_dialog import GroupOrderDialog
from arqstudiocad.ui.ribbon_preview import button_icon
from arqstudiocad.workspaces import CAD, TABLE_EDITOR, Arrangement

TAB = next(tab for tab in CAD.ribbon if tab.context == TABLE_EDITOR)
NAMES = tuple(group.name for group in TAB.groups)


@pytest.fixture
def table(qtbot: QtBot) -> Editor:
    return Editor(qtbot)


def dialog(qtbot: QtBot, table: Editor, arrangement: Arrangement = ()) -> GroupOrderDialog:
    window = table.window
    actions = {**window.toolbar_actions, **window.table_tools.actions}
    made = GroupOrderDialog(TAB, arrangement, actions)
    qtbot.addWidget(made)
    made.show()
    return made


def shown(table: Editor) -> list[str]:
    names = [group.group.name for group in ribbon(table.window).groups]
    return [name for name in names if name in NAMES]


def fields(table: Editor) -> set[str]:
    """What the tab's fields say."""
    groups = [g for g in ribbon(table.window).groups if g.group.name in NAMES]
    return {field.text() for group in groups for field in group.findChildren(QLineEdit)}


def test_the_groups_move_and_the_preview_follows(qtbot: QtBot, table: Editor) -> None:
    window = dialog(qtbot, table)
    assert window.order() == NAMES == tuple(window.preview.groups())
    assert window.preview.chosen_group() == NAMES[0]
    assert not window.up_button.isEnabled() and not window.default_button.isEnabled()
    window.down_button.click()
    moved = (NAMES[1], NAMES[0], *NAMES[2:])
    assert window.order() == moved == tuple(window.preview.groups())
    assert window.preview.chosen_group() == NAMES[0], "the moved one stays chosen"
    assert window.up_button.isEnabled() and window.default_button.isEnabled()
    window.group_list.setCurrentRow(len(NAMES) - 1)
    assert not window.down_button.isEnabled()
    window.up_button.click()
    assert window.order()[-2:] == (NAMES[-1], NAMES[-2])
    # Dragged, as its model moves them.
    model = window.group_list.model()
    assert model.moveRow(model.index(-1, 0), 3, model.index(-1, 0), 0)
    assert window.order()[0] == NAMES[3] == window.preview.groups()[0]
    window.default_button.click()
    assert window.order() == NAMES and not window.default_button.isEnabled()


def test_the_preview_has_the_icons_and_not_the_fields(qtbot: QtBot, table: Editor) -> None:
    window = dialog(qtbot, table, (("table_data", ()), ("table_close", ())))
    assert window.order()[:3] == ("table_data", "table_close", NAMES[0]), "the rest after"
    found = dict(zip(window.preview.groups(), window.preview.buttons(), strict=True))
    data = ("subtotals", "total_row", "sort_up", "sort_down", "fill_down")
    assert found["table_data"] == [f"table:{tool}" for tool in data]
    assert "menu:table_insert" in found["table_rows_and_columns"]
    actions = table.window.table_tools.actions
    rows = next(group for group in TAB.groups if group.name == "table_rows_and_columns")
    for button, own in (("menu:table_insert", "insert"), ("menu:table_delete", "delete_rows")):
        icon = button_icon(button, rows, actions).pixmap(16, 16).toImage()
        assert icon == actions[f"table:{own}"].icon().pixmap(16, 16).toImage(), "its list's"
    assert not any(name.startswith("control:") for names in found.values() for name in names)


def test_enter_gives_the_order(qtbot: QtBot, table: Editor) -> None:
    window = dialog(qtbot, table)
    box = window.findChild(QDialogButtonBox)
    assert box is not None and box.button(QDialogButtonBox.StandardButton.Ok).isDefault()
    enter = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(window.group_list, enter)
    assert window.result() == QDialog.DialogCode.Accepted


def answer(monkeypatch: pytest.MonkeyPatch, *orders: tuple[str, ...] | None) -> list[Arrangement]:
    """What the window is given, answered with ``orders`` in turn."""
    given: list[Arrangement] = []
    left = [*orders]

    def ask(_tab: object, arrangement: Arrangement, *_: object) -> tuple[str, ...] | None:
        given.append(arrangement)
        return left.pop(0)

    monkeypatch.setattr(group_order_dialog, "ask_group_order", ask)
    return given


def test_the_ribbon_takes_the_order_and_the_table_stays(
    table: Editor, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = QSettings(str(tmp_path / "own.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(table.window.workspaces, "_settings", settings)
    back = tuple(reversed(NAMES))
    given = answer(monkeypatch, back, None, NAMES)
    written: list[str] = []
    table.window.table_tools.order_groups.disconnect()
    table.window.table_tools.order_groups.connect(lambda: written.append(table.text(2, 0)))
    table.window.table_tools.order_groups.connect(table.window.show_group_order)
    table.click(A3)
    table.key(Qt.Key.Key_F2)
    table.type("x")
    assert shown(table) == list(NAMES)
    said = fields(table)
    assert len(said - {""}) >= 3
    table.run("group_order")
    assert shown(table) == list(back)
    tabs = ribbon(table.window)
    assert tabs.tabs[tabs.currentIndex()].name == TAB.name
    assert table.cells.cell == (2, 0), "the cell stays selected"
    assert fields(table) == said, "the fields made again too"
    kept = tuple((name, ()) for name in back)
    assert table.window.workspaces.tab_arrangement(CAD.name, TAB.name) == kept
    table.run("group_order")
    assert shown(table) == list(back), "cancelled"
    table.run("group_order")
    assert shown(table) == list(NAMES)
    assert given == [(), kept, kept]
    assert written[0].endswith("x"), "what was being written, written before the window"
    assert settings.allKeys() == [], "the default is no setting"


def test_nothing_without_a_table(table: Editor, monkeypatch: pytest.MonkeyPatch) -> None:
    given = answer(monkeypatch)
    table.window.show_group_order()
    assert given == []
