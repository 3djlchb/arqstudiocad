"""The predefined designs in the Insert Table dialog (ADR 0069 D6, delivery
6b2): the gallery, the parts shown, the rows numbered and added up, the
preview of it all, and the table TABLE makes."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QWidget
from pytestqt.qtbot import QtBot
from test_block_tables import furnished, rows_of, with_blocks
from test_insert_table_dialog import START, opened, put, said, with_dialog
from test_tables import drawing, followed

from arqstudiocad.core import CadDocument
from arqstudiocad.events import Drag
from arqstudiocad.table_designs import COLORS, Design, Kept, design_name, write_kept
from arqstudiocad.tables import MOST_CELLS, TableDialogState
from arqstudiocad.ui import insert_table_dialog
from arqstudiocad.ui.insert_table_dialog import InsertTableDialog
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.qt_services import QtUiServices
from arqstudiocad.ui.table_design import DESIGNS_SETTING, DesignCard

BLUE: Design = ("medium1", COLORS["blue"])
GREEN: Design = ("light2", COLORS["green"])


def card(dialog: InsertTableDialog, design: Design | None) -> DesignCard:
    return next(each for each in dialog.gallery.cards if each.design == design)


def chosen(dialog: InsertTableDialog) -> list[Design | None]:
    return [each.design for each in dialog.gallery.cards if each.isChecked()]


def fills(dialog: InsertTableDialog) -> set[tuple[int, int, int]]:
    """The colors of the preview's cells."""
    assert dialog.preview.sample is not None
    return {color.display_rgb() for _box, color in dialog.preview.sample[1]}


def items(dialog: InsertTableDialog) -> list[str]:
    return [dialog.style_list.itemText(at) for at in range(dialog.style_list.count())]


def with_design(document: CadDocument) -> CadDocument:
    """``document`` with BLUE made from Standard, its current style."""
    document.use_table_design("Standard", BLUE, "Medium 1 blue")
    return document


# The dialog.


def test_a_design_is_shown_and_made_only_on_ok(qtbot: QtBot) -> None:
    document = drawing()[1]
    dialog = opened(qtbot, document=document)
    assert chosen(dialog) == [None], "Standard has none"
    assert not dialog.look_box.isEnabled()
    assert fills(dialog) == set()
    card(dialog, BLUE).click()
    assert chosen(dialog) == [BLUE]
    assert dialog.look_box.isEnabled()
    assert COLORS["blue"] in fills(dialog)
    assert (dialog.style_list.currentText(), items(dialog)) == (
        "Medium 1 blue",
        ["Medium 1 blue", "Standard"],
    )
    state = dialog.state()
    assert (state.style, state.design, state.design_name) == ("Standard", BLUE, "Medium 1 blue")
    assert document.table_styles() == ["Standard"], "still not made"
    # Its own item changes nothing; another takes its place.
    dialog.style_list.activated.emit(0)
    assert dialog.state() == state
    card(dialog, GREEN).click()
    assert items(dialog) == ["Light 2 green", "Standard"]
    # The style of the list, or the first card: without any design.
    dialog.style_list.setCurrentIndex(1)
    dialog.style_list.activated.emit(1)
    assert dialog.state() == START
    assert (chosen(dialog), items(dialog)) == ([None], ["Standard"])
    card(dialog, GREEN).click()
    card(dialog, None).click()
    assert dialog.state() == START


def test_a_design_the_drawing_has_is_its_table_style(qtbot: QtBot) -> None:
    document = with_design(drawing()[1])
    dialog = opened(qtbot, replace(START, style="Medium 1 blue"), document)
    assert chosen(dialog) == [BLUE] and dialog.look_box.isEnabled()
    assert dialog.gallery.cards[0].name == "Standard", "the style under it"
    card(dialog, GREEN).click()
    assert (dialog.state().style, dialog.state().design) == ("Standard", GREEN)
    card(dialog, BLUE).click()
    assert (dialog.state().style, dialog.state().design) == ("Medium 1 blue", None)
    assert items(dialog) == ["Medium 1 blue", "Standard"]
    assert dialog.style_list.currentText() == "Medium 1 blue"
    card(dialog, None).click()
    assert dialog.state().style == "Standard"
    # Made from another style, it is another one.
    document.create_table_style("Mine")
    dialog._use_style("Mine")
    assert dialog.gallery.cards[0].name == "Mine"
    card(dialog, BLUE).click()
    assert (dialog.state().style, dialog.state().design) == ("Mine", BLUE)


def test_the_parts_shown_change_the_table(qtbot: QtBot) -> None:
    dialog = opened(qtbot, replace(START, data_rows=4))
    card(dialog, BLUE).click()
    assert [c.isChecked() for c in (dialog.bands, dialog.first, dialog.last)] == [
        True,
        False,
        False,
    ]
    banded = fills(dialog)
    dialog.bands.setChecked(False)
    assert fills(dialog) < banded
    dialog.last.setChecked(True)
    dialog.first.setChecked(True)
    assert dialog.state().look == {
        "header": True,
        "bands": False,
        "columns": False,
        "first": True,
        "last": True,
    }
    again = opened(qtbot, dialog.state())
    assert not again.bands.isChecked() and again.first.isChecked() and again.last.isChecked()
    assert chosen(again) == [BLUE] and items(again)[0] == "Medium 1 blue"


def test_the_rows_are_numbered_and_added_up(qtbot: QtBot) -> None:
    dialog = opened(qtbot, replace(START, data_rows=3))
    assert dialog.note.text().startswith("5 columns \u00d7 5 rows.")
    dialog.number.setChecked(True)
    assert said(dialog)[:3] == ["Title", "#", "Header"]
    assert [text for text in said(dialog) if text.isdigit()] == ["1", "2", "3"]
    assert dialog.note.text().startswith("5 columns \u00d7 5 rows. Size: 272 "), "one is narrower"
    dialog.total.setChecked(True)
    assert dialog.preview.sample is not None
    texts = [text[6] for text in dialog.preview.sample[3]]
    assert texts[-5:] == ["Total", "0", "0", "0", "0"]
    assert dialog.note.text().startswith("5 columns \u00d7 6 rows.")
    state = dialog.state()
    assert state.number and state.total
    extras = state.shape().extras
    assert extras is not None
    assert (extras["number"], extras["total"], extras["sheet"]) == ("#", "Total", None)
    again = opened(qtbot, state)
    assert again.number.isChecked() and again.total.isChecked()
    dialog.from_blocks.setChecked(True)
    assert not dialog.number.isEnabled() and not dialog.total.isEnabled()


def test_the_total_counts_among_the_cells(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    columns = 20
    put(dialog.columns, str(columns))
    put(dialog.rows, str(MOST_CELLS // columns - 2))
    assert dialog.problem() is None
    dialog.total.setChecked(True)
    assert dialog.problem() is not None


def test_the_tab_key_stops_once_at_the_designs(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    rows = dialog.gallery.rows
    stops = [c for c in dialog.gallery.cards if c.focusPolicy() & Qt.FocusPolicy.TabFocus]
    assert stops == [card(dialog, None)]
    stops[0].setFocus()

    def press(key: Qt.Key) -> QWidget | None:
        focused = dialog.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, key)
        return dialog.focusWidget()

    assert press(Qt.Key.Key_Left) is rows[-1][-1], "round"
    assert press(Qt.Key.Key_Right) is rows[0][0]
    assert press(Qt.Key.Key_Down) is rows[1][0]
    assert press(Qt.Key.Key_Right) is rows[1][1]
    stops = [c for c in dialog.gallery.cards if c.focusPolicy() & Qt.FocusPolicy.TabFocus]
    assert stops == [rows[1][1]]
    assert chosen(dialog) == [None], "gone to, not picked"
    for key, at in ((Qt.Key.Key_Space, rows[1][1]), (Qt.Key.Key_Return, rows[1][2])):
        at.setFocus()
        press(key)
        assert dialog.isVisible() and chosen(dialog) == [at.design]
    rows[2][2].click()
    stops = [c for c in dialog.gallery.cards if c.focusPolicy() & Qt.FocusPolicy.TabFocus]
    assert stops == [rows[2][2]]
    rows[-1][3].setFocus()
    assert press(Qt.Key.Key_Down) is dialog.show_preview
    rows[1][1].setFocus()
    press(Qt.Key.Key_Escape)
    assert dialog.result() == QDialog.DialogCode.Rejected.value and not dialog.isVisible()


def test_a_style_the_drawing_has_not_is_shown_without_a_design(qtbot: QtBot) -> None:
    dialog = opened(qtbot, replace(START, style="Gone"))
    assert items(dialog) == ["Gone", "Standard"]
    assert (dialog.style_list.currentText(), dialog.gallery.cards[0].name) == ("Gone", "Gone")
    assert not dialog.look_box.isEnabled()


def test_the_users_designs_are_there(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    mine = Kept("Mine", ("dark1", (200, 30, 30)))
    dialog = InsertTableDialog(drawing()[1], START, kept=[mine])
    qtbot.addWidget(dialog)
    first = dialog.gallery.cards[0]
    assert (first.name, first.design) == ("Mine", mine.design)
    assert not first._own, "it is taken out in the Design group"
    first.click()
    assert dialog.state().design_name == "Mine"
    # From the settings of the window.
    seen: list[tuple[object, ...]] = []
    monkeypatch.setattr(insert_table_dialog, "insert_table", lambda *given: seen.append(given))
    settings = QSettings()
    settings.setValue(DESIGNS_SETTING, write_kept([mine]))
    parent = QWidget()
    qtbot.addWidget(parent)
    QtUiServices(parent, settings=settings).insert_table(drawing()[1], START, print)
    settings.remove(DESIGNS_SETTING)
    assert seen[0][-1] == [mine]


def test_the_dialog_is_given_the_users_designs(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    mine = Kept("Mine", ("dark1", (200, 30, 30)))

    def pick(self: InsertTableDialog) -> int:
        self.gallery.cards[0].click()
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(InsertTableDialog, "exec", pick)
    state = insert_table_dialog.insert_table(drawing()[1], START, kept=[mine])
    assert state is not None and state.design == mine.design


def test_the_manager_keeps_the_design_unless_another_is_made_current(qtbot: QtBot) -> None:
    document = drawing()[1]
    document.create_table_style("Mine")
    dialog = opened(qtbot, document=document)
    card(dialog, BLUE).click()
    dialog.show_table_styles = lambda: None  # type: ignore[method-assign]
    dialog.manage_styles.click()
    assert dialog.state().design == BLUE

    def make_it() -> None:
        with_design(document)
        document.set_current_table_style("Standard")

    dialog.show_table_styles = make_it  # type: ignore[method-assign]
    dialog.manage_styles.click()
    assert (dialog.state().style, dialog.state().design) == ("Medium 1 blue", None), "made there"

    def use_mine() -> None:
        document.set_current_table_style("Mine")

    card(dialog, GREEN).click()
    dialog.show_table_styles = use_mine  # type: ignore[method-assign]
    dialog.manage_styles.click()
    assert (dialog.state().style, dialog.state().design) == ("Mine", None)


def test_the_table_of_the_blocks_is_shown_in_the_design(qtbot: QtBot) -> None:
    dialog = opened(qtbot, replace(START, from_blocks=True), furnished())
    assert dialog.preview.pictures
    plain = fills(dialog)
    card(dialog, BLUE).click()
    banded = fills(dialog)
    assert COLORS["blue"] in banded - plain
    dialog.bands.setChecked(False)
    assert fills(dialog) < banded
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted.value


# TABLE.


def test_table_makes_the_design_and_the_table_in_it() -> None:
    look = {**START.look, "first": True}
    answer = {
        "columns": 3,
        "data_rows": 2,
        "design": BLUE,
        "design_name": design_name(BLUE),
        "look": look,
        "number": True,
        "total": True,
    }
    h, document, ui = with_dialog(answer, None)
    h.run("TABLE", "0,0", "", "")
    [table] = document.get_entities()
    assert document.table_style_of(table.id) == "Medium 1 blue" == document.current_table_style()
    found = document.table_look(table.id)
    assert found is not None
    assert (found["design"], found["base"], found["options"]) == (BLUE, "Standard", look)
    assert [row[0] for row in rows_of(document, table.id)] == [
        "",
        "#",
        "=SERIAL()",
        "=SERIAL()",
        "Total",
    ]
    # The next one starts as this one was.
    h.run("TABLE")
    shown = ui.table_shown[-1]
    assert (shown.style, shown.design, shown.look) == ("Medium 1 blue", None, look)
    assert shown.number and shown.total


def test_a_window_and_the_blocks_take_the_design_too() -> None:
    answer = {"design": BLUE, "design_name": "Medium 1 blue"}
    h, document, _ui = with_dialog({"window": True, "columns": 4, "total": True, **answer})
    h.run("TABLE", "0,0", "200,-60")
    [table] = document.get_entities()
    assert document.table_style_of(table.id) == "Medium 1 blue"
    assert table.bounds is not None
    assert table.bounds.min[1] >= -60 - 1e-9, "the total is in the window"
    assert rows_of(document, table.id)[-1][0] == "Total"
    look = {**START.look, "bands": False}
    h, document, _ui = with_blocks(look=look, **answer)
    h.run("TABLE", "0,0", "", "")
    [table] = [e for e in document.get_entities() if e.kind == "ACAD_TABLE"]
    found = document.table_look(table.id)
    assert found is not None
    assert (found["design"], found["options"]) == (BLUE, look)


def test_the_cursor_carries_what_the_table_has(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    document = window.session.new_document()
    window.runner.execute("-TABLE")
    for typed in ("5", "1"):
        window.runner.execute(typed)
    viewport = window.viewports[document.id]

    def outline(state: TableDialogState) -> int:
        viewport._dragged = Drag("table", band=False, table=state.shape())
        return len(followed(viewport, (10.0, 60.0))[1])

    assert outline(replace(START, total=True)) > outline(START)
