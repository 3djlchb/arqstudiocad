"""The Table Style Manager (TABLESTYLE, ADR 0069 D6): the core's table styles
from Python, the manager and what it refuses, the New and Modify window with
its cell styles and previews, and the gears that open it."""

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_commands import FakeUi, harness
from test_insert_table_dialog import START
from test_workspaces import make_window

from arqstudiocad.core import (
    CadApplication,
    CadChangeSet,
    CadColor,
    CadDocument,
    CadError,
    CadNumberFormat,
)
from arqstudiocad.events import CommandCancelled
from arqstudiocad.table_styles import (
    BOTTOM,
    INSIDE_H,
    LEFT,
    NEW,
    TOP,
    TableStyle,
    copy_style,
    free_name,
    sample_rows,
)
from arqstudiocad.ui.dialog_look import LABEL, Fieldset
from arqstudiocad.ui.insert_table_dialog import InsertTableDialog
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.table_preview import StylePreview
from arqstudiocad.ui.table_style_editor import NameDialog, TableStyleEditor, ask_name, edge_buttons
from arqstudiocad.ui.table_styles_dialog import USED, TableStylesDialog

RED = CadColor.from_index(1)
OK = QDialogButtonBox.StandardButton.Ok


def drawing() -> CadDocument:
    """Standard current with a table, and Areas, a copy of it, with one."""
    document = CadApplication().create_document("tables")
    document.create_table_style("Areas", "Standard")
    for x, style in ((0.0, "Standard"), (500.0, "Areas")):
        document.add_table((x, 0.0), 3, 40.0, 2, style=style)
    document.create_table_style("Spare", "Standard")
    return document


def tables(document: CadDocument) -> list[int]:
    return [each.id for each in document.get_entities()]


def texts(preview: StylePreview) -> list[str]:
    """What the cells of ``preview`` say."""
    return [] if preview.sample is None else [text[6] for text in preview.sample[3]]


class Manager(TableStylesDialog):
    """The manager with its questions answered, and what it reported."""

    def __init__(self, document: CadDocument) -> None:
        self.reported: list[CadChangeSet] = []
        self.answers: list[tuple[str, str] | None] = []
        self.asked: list[tuple[str, str, list[str]]] = []
        self.warnings: list[str] = []
        self.confirms = True
        #: What the Modify window returns (None: Cancel), and what it was shown.
        self.edits: list[TableStyle | None] = []
        self.edited: list[tuple[str, str, int]] = []
        super().__init__(document, self.reported.append)

    def edit_style(
        self, title: str, name: str, settings: TableStyle, uses: int
    ) -> TableStyle | None:
        self.edited.append((title, name, uses))
        return self.edits.pop(0) if self.edits else settings

    def ask(
        self,
        title: str,
        name: str,
        taken: list[str],
        likes: list[str] | None = None,
        like: str = "",
    ) -> tuple[str, str] | None:
        self.asked.append((title, name, taken))
        return self.answers.pop(0) if self.answers else (name, like)

    def confirm(self, question: str) -> bool:
        return self.confirms

    def _warn(self, error: Exception) -> None:
        self.warnings.append(str(error))


@pytest.fixture
def manager(qtbot: QtBot) -> Manager:
    made = Manager(drawing())
    qtbot.addWidget(made)
    return made


class Editor(TableStyleEditor):
    """The Modify window of Areas with its questions answered."""

    def __init__(self, document: CadDocument, uses: int = 1) -> None:
        self.answers: list[tuple[str, str] | None] = []
        self.asked: list[tuple[str, list[str], str]] = []
        self.colors: list[CadColor | None] = []
        self.reported: list[CadChangeSet] = []
        settings = document.table_style_settings("Areas")
        super().__init__(document, "Areas", settings, "Areas", self.reported.append, uses)

    def ask(
        self,
        title: str,
        name: str,
        taken: list[str],
        likes: list[str] | None = None,
        like: str = "",
    ) -> tuple[str, str] | None:
        self.asked.append((name, taken, like))
        return self.answers.pop(0) if self.answers else (name, like)

    def pick_color(self, current: CadColor) -> CadColor | None:
        return self.colors.pop(0)


@pytest.fixture
def editor(qtbot: QtBot) -> Editor:
    made = Editor(drawing())
    qtbot.addWidget(made)
    return made


def pick(choice: object, index: int) -> None:
    """``index`` of a list chosen, as the user would."""
    choice.setCurrentIndex(index)  # type: ignore[attr-defined]
    choice.activated.emit(index)  # type: ignore[attr-defined]


def put(number: object, text: str) -> None:
    line = number.lineEdit()  # type: ignore[attr-defined]
    line.setText(text)
    line.textEdited.emit(text)


# The core.


def test_the_core_lists_makes_changes_renames_and_deletes_table_styles(tmp_path: Path) -> None:
    document = drawing()
    assert document.table_style_summaries() == [("Areas", 1), ("Spare", 0), ("Standard", 1)]
    settings = document.table_style_settings("Areas")
    title, header, data = settings["cells"]
    assert [cell["id"] for cell in settings["cells"]] == [1, 2, 3]
    assert (title["merge"], header["merge"], data["data"]) == (True, False, True)
    assert len(data["borders"]) == 6 and data["borders"][TOP]["linetype"] == "ByBlock"
    table = tables(document)[1]
    before = document.table_grid(table)
    data["height"], data["fill"] = 9.0, RED
    data["format"] = CadNumberFormat(decimals=1)
    data["borders"][BOTTOM] = {
        "shown": True,
        "weight": 50,
        "linetype": "ByLayer",
        "color": RED,
        "double": 1.5,
    }
    document.change_table_style("Areas", settings)
    assert document.undo_name == "TABLESTYLE"
    assert document.table_style_settings("Areas") == settings
    assert document.table_grid(table) != before, "made again"
    history = document.undo_history
    document.change_table_style("Areas", settings)
    assert document.undo_history == history, "nothing changes"
    document.set_current_table_style("Areas")
    document.rename_table_style("Areas", "Rooms")
    document.delete_table_style("Spare")
    path = tmp_path / "tables.dwg"
    document.save(path)
    read = CadApplication().open_document(path)
    assert read.table_style_summaries() == [("Rooms", 1), ("Standard", 1)]
    assert read.current_table_style() == "Rooms", "it is in the drawing's variables"
    assert read.table_style_settings("Rooms") == settings


def test_the_core_refuses_what_a_table_style_cannot_be() -> None:
    document = drawing()
    settings = document.table_style_settings("Areas")
    undo = document.undo_history
    for refused in (
        lambda: document.create_table_style("areas"),
        lambda: document.rename_table_style("Standard", "Mine"),
        lambda: document.delete_table_style("Areas"),
        lambda: document.delete_table_style("Standard"),
        lambda: document.table_style_settings("None"),
    ):
        with pytest.raises(CadError):
            refused()
    settings["cells"][2]["height"] = -1.0
    with pytest.raises(CadError):
        document.change_table_style("Areas", settings)
    with pytest.raises(CadError):
        document.table_style_sample("Areas", (1.0,), [(0, ["x"])], settings)
    assert document.undo_history == undo


# The sample.


def test_the_sample_has_a_row_for_the_first_own_cell_style_or_the_chosen_one() -> None:
    style = drawing().table_style_settings("Areas")
    assert [cell for cell, _texts in sample_rows(style)] == [0, 1, 2, 2, 2, 2]
    for name in ("Total", "Note"):
        style["cells"].append({**style["cells"][2], "id": NEW, "name": name})
    assert sample_rows(style)[-1][0] == 3
    assert sample_rows(style, 4)[-1][0] == 4
    assert sample_rows(style, 1)[-1][0] == 3, "Header is not one's own"


def test_a_copy_of_a_style_is_apart_from_it() -> None:
    style = drawing().table_style_settings("Areas")
    copy = copy_style(style)
    copy["cells"][0]["borders"][TOP]["shown"] = False
    copy["cells"][0]["name"] = "x"
    copy["cells"].pop()
    assert style == drawing().table_style_settings("Areas")
    assert free_name("Total", ["total", "Total 2"]) == "Total 3"
    assert free_name("Total", []) == "Total"


# The manager.


def test_it_lists_the_styles_and_says_what_each_is(manager: Manager) -> None:
    assert manager.names() == ["Areas", "Spare", "Standard"]
    assert manager.selected() == "Standard"
    marked = [manager.list.item(at).text().startswith("▸") for at in range(3)]
    assert marked == [False, False, True]
    assert manager._current.text() == "Current table style: Standard"
    expected = {
        # Whether Set Current, Rename… and Delete do, and why not the last.
        "Standard": (False, False, False, "Standard is not deleted."),
        "Areas": (True, True, False, "It is in use: it cannot be deleted."),
        "Spare": (True, True, True, ""),
    }
    for name, state in expected.items():
        manager.select(name)
        buttons = (manager.set_current_button, manager.rename_button, manager.delete_button)
        assert (*(button.isEnabled() for button in buttons), manager.why.text()) == state, name
        assert manager.preview_title.text() == f"Preview of: {name}"
        assert "Kitchen" in texts(manager.preview)
    assert manager.usage.text() == "No table is in it."
    manager.select("Areas")
    assert manager.usage.text() == "1 table of the drawing is in it."


def test_the_list_may_show_only_those_in_use_and_the_current_one(manager: Manager) -> None:
    pick(manager.filter, USED)
    assert manager.names() == ["Areas", "Standard"]
    manager._document.set_current_table_style("Spare")
    manager.refresh()
    assert manager.names() == ["Areas", "Spare", "Standard"]


def test_the_current_one_is_not_deleted(manager: Manager) -> None:
    manager.select("Spare")
    manager.set_current_button.click()
    assert manager._document.current_table_style() == "Spare"
    assert manager.selected() == "Spare" and not manager.set_current_button.isEnabled()
    assert manager.why.text() == "It is the current one: it cannot be deleted."
    manager.delete_selected()  # with its key
    assert len(manager.reported) == 1 and manager.warnings == []


def test_new_makes_a_style_on_its_window_s_ok_alone(manager: Manager) -> None:
    document = manager._document
    pick(manager.filter, USED)
    manager.select("Areas")
    manager.edits = [None]
    manager.new_button.click()
    assert manager.asked == [
        ("Create New Table Style", "Copy of Areas", ["Areas", "Spare", "Standard"])
    ]
    assert manager.edited == [("New Table Style: Copy of Areas", "Areas", 0)]
    assert manager.reported == []
    made = document.table_style_settings("Areas")
    made["up"] = True
    manager.edits, manager.answers = [made], [("Notes", "Standard")]
    manager.new_button.click()
    assert manager.selected() == "Notes", "in use by none, it is listed"
    assert document.table_style_settings("Notes")["up"]
    document.undo()
    assert document.table_styles() == ["Areas", "Spare", "Standard"], "one undo step"


def test_modify_makes_the_tables_again_in_one_step(manager: Manager) -> None:
    document = manager._document
    manager.select("Areas")
    settings = document.table_style_settings("Areas")
    manager.modify_button.click()  # OK with nothing changed
    assert manager.edited == [("Modify Table Style: Areas", "Areas", 1)]
    assert manager.reported == []
    settings["cells"][2]["height"] = 12.0
    manager.edits = [settings]
    manager.list.itemDoubleClicked.emit(manager.list.currentItem())
    assert len(manager.reported) == 1
    assert document.table_style_settings("Areas") == settings
    settings["cells"][2]["height"] = -1.0
    manager.edits = [settings]
    manager.modify_button.click()
    assert manager.warnings and len(manager.reported) == 1


def test_rename_and_delete(manager: Manager) -> None:
    document = manager._document
    manager.select("Areas")
    manager.answers = [None, ("Rooms", "")]
    manager.rename_button.click()
    assert manager.asked[0] == ("Rename Table Style", "Areas", ["Spare", "Standard"])
    assert manager.reported == []
    manager.rename_button.click()
    assert manager.selected() == "Rooms" and len(manager.reported) == 1
    manager.select("Spare")
    manager.confirms = False
    manager.delete_button.click()
    assert "Spare" in document.table_styles()
    manager.confirms = True
    manager.delete_button.click()
    assert document.table_styles() == ["Rooms", "Standard"]
    assert manager.selected() == "Standard"


# The names.


def test_a_name_another_has_is_not_taken(qtbot: QtBot) -> None:
    asks = NameDialog("New", "Copy of A", ["A", "B", "Copy of B"], ["A", "B"], "A")
    qtbot.addWidget(asks)
    ok = asks.buttons.button(OK)
    assert asks.chosen() == ("Copy of A", "A") and ok.isEnabled()
    assert asks.like is not None
    pick(asks.like, 1)
    assert asks.chosen() == ("Copy of B 2", "B"), "the proposal follows, free"
    for name in ("copy of b", "  "):
        asks.name.setText(name)
        assert not ok.isEnabled()
        assert bool(asks.error.text()) == bool(name.strip())
    asks.name.setText("Mine")
    pick(asks.like, 0)
    assert asks.chosen() == ("Mine", "A"), "one typed stays"


# The New and Modify window.


def test_a_click_on_a_row_opens_its_cell_style(editor: Editor) -> None:
    assert editor.cells.currentText() == "Data" and editor.preview.marked == [2, 3, 4, 5]
    editor.show()
    preview = editor.preview
    top, bottom = preview.rows[1]
    scale, corner = preview.placed()
    middle = round(corner.y() + (top + bottom) / 2 * scale)
    at = QPoint(preview.width() // 2, middle)
    QTest.mouseClick(preview, Qt.MouseButton.RightButton, pos=at)
    assert editor.cells.currentText() == "Data"
    QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=at)
    assert editor.cells.currentText() == "Header" and preview.marked == [1]
    assert preview.row_at(0) is None and preview.row_at(preview.height() - 1) is None
    assert not editor.rename_cell_button.isEnabled() and not editor.delete_cell_button.isEnabled()


def test_the_rows_go_up_in_the_preview_too(editor: Editor) -> None:
    first = editor.preview.rows[0]
    assert first[0] == 0.0
    pick(editor.direction, 1)
    assert editor.values()["up"]
    assert editor.preview.rows[0][1] == pytest.approx(editor.preview.sample[0][1])  # type: ignore[index]


def test_general_sets_the_cell_style_chosen_alone(editor: Editor) -> None:
    before = editor.values()
    editor.choose(1)
    editor.colors = [RED]
    pick(editor.fill, editor.fill.count() - 1)
    pick(editor.alignment, 8)
    pick(editor.type, 0)
    put(editor.across, "2.5")
    put(editor.up, "0")
    editor.merge.click()
    header = editor.values()["cells"][1]
    assert (header["fill"], header["alignment"], header["data"]) == (RED, 9, True)
    assert (header["across"], header["up"], header["merge"]) == (2.5, 0.0, True)
    assert editor.values()["cells"][0] == before["cells"][0]
    pick(editor.fill, 0)
    assert editor.values()["cells"][1]["fill"] is None
    # Another cell style shows its own.
    editor.choose(2)
    assert editor.across.lineEdit().text() == "1.5" and not editor.merge.isChecked()


def test_the_format_and_its_decimals(editor: Editor) -> None:
    assert editor.format.currentText() == "General" and not editor.decimals.isEnabled()
    pick(editor.format, 2)
    assert editor.cell()["format"] == CadNumberFormat(thousands=True)
    pick(editor.decimals, 0)
    assert editor.cell()["format"] == CadNumberFormat(decimals=0, thousands=True)
    assert editor.format.currentText() == "Number with commas"
    said = texts(editor.preview)
    assert "18" in said and "18.40" not in said, "the preview shows it"
    editor.cell()["format"], editor.cell()["foreign_format"] = None, True
    editor.choose(2)
    assert editor.format.currentText() == "Custom"
    pick(editor.format, editor.format.count() - 1)
    assert editor.cell()["foreign_format"], "what it had"
    pick(editor.format, 0)
    assert not editor.cell()["foreign_format"] and editor.cell()["format"] is None


def test_a_number_that_cannot_be_is_said_and_not_accepted(editor: Editor) -> None:
    ok = editor.buttons.button(OK)
    hint = "OK updates the table in this style, in one undo step."
    assert editor.says.text() == hint and ok.isEnabled()
    for field, text, says in (
        (editor.height_field, "0", "Text height: a number greater than 0."),
        (editor.up, "-1", "Vertical margin: a number not less than 0."),
        (editor.across, "x", "Horizontal margin: a number not less than 0."),
    ):
        put(field, text)
        assert editor.says.text() == says and not ok.isEnabled()
        put(field, "2")
        assert editor.says.text() == hint and ok.isEnabled()
    put(editor.height_field, "0")
    editor.choose(0)
    assert ok.isEnabled(), "another cell style shows its own, which can be"
    # What only the core knows.
    editor.cell()["text_style"] = "Gone"
    editor._changed()
    assert "Gone" in editor.says.text() and not ok.isEnabled()


def needs_letters(editor: Editor) -> None:
    """Skips where there are no fonts: every letter is then a box as wide."""
    letters = editor.fontMetrics()
    if letters.horizontalAdvance("i") == letters.horizontalAdvance("W"):
        pytest.skip("no fonts here")


def test_its_labels_take_no_more_room_than_they_need(editor: Editor) -> None:
    needs_letters(editor)
    editor.show()
    labels = [label for box in editor.findChildren(Fieldset) for label in box.labels]
    assert len({label.width() for label in labels}) == 1 and labels[0].width() < LABEL


def test_how_many_tables_it_updates_is_said(qtbot: QtBot) -> None:
    for uses, says in ((0, ""), (3, "OK updates the 3 tables in this style, in one undo step.")):
        made = Editor(drawing(), uses)
        qtbot.addWidget(made)
        assert made.says.text() == says


def test_text_has_its_style_height_color_and_angle(editor: Editor) -> None:
    document = editor._document
    document.create_text_style("Fixed")
    fixed = document.text_style("Fixed")
    assert fixed is not None
    document.set_text_style("Fixed", fixed.replace(height=3.0))
    editor.choose(2)
    pick(editor.text_style, editor.text_style.findText("Fixed"))
    assert editor.cell()["text_style"] == "Fixed"
    assert not editor.height_field.isEnabled(), "the style gives every text's"
    assert editor.height_field.lineEdit().text() == "3"
    assert editor.cell()["height"] == 4.5
    pick(editor.text_style, editor.text_style.findText("Standard"))
    put(editor.height_field, "7")
    assert editor.cell()["height"] == 7.0
    pick(editor.text_color, 2)
    assert editor.cell()["color"] == RED
    pick(editor.angle, 1)
    assert editor.cell()["turn"] == math.pi / 2
    assert math.pi / 2 in editor.preview.turns and 0.0 in editor.preview.turns
    editor.cell()["turn"] = math.radians(30)
    editor.choose(2)
    assert editor.angle.currentText() == "30°"


def test_a_text_style_renamed_or_deleted_meanwhile_is_followed(editor: Editor) -> None:
    document = editor._document
    document.create_text_style("One")
    editor.choose(2)
    pick(editor.text_style, editor.text_style.findText("One"))
    editor.open_text_styles = lambda: document.rename_text_style("One", "Two")  # type: ignore[assignment,method-assign]
    editor.text_styles_button.click()
    assert editor.cell()["text_style"] == "Two" == editor.text_style.currentText()
    editor.open_text_styles = lambda: document.delete_text_style("Two")  # type: ignore[assignment,method-assign]
    editor.text_styles_button.click()
    assert editor.cell()["text_style"] == "Standard"
    assert editor.buttons.button(OK).isEnabled()


def test_borders_take_the_properties_chosen_when_pressed(editor: Editor) -> None:
    before = editor.values()["cells"][2]["borders"]
    pick(editor.weight, editor.weight.findData(50))
    pick(editor.linetype, 1)
    pick(editor.border_color, 2)
    editor.double.click()
    put(editor.gap, "0.8")
    assert editor.values()["cells"][2]["borders"] == before, "nothing pressed yet"
    names = [button.edges.name for button in editor.edge_buttons]
    assert names == [edges.name for edges in edge_buttons()] and len(names) == 8
    editor.edge_buttons[names.index("Left Border")].click()
    now = editor.values()["cells"][2]["borders"]
    given = {"shown": True, "weight": 50, "linetype": "ByLayer", "color": RED, "double": 0.8}
    assert now[LEFT] == given
    assert [each for at, each in enumerate(now) if at != LEFT] == [
        each for at, each in enumerate(before) if at != LEFT
    ]
    editor.edge_buttons[names.index("No Borders")].click()
    assert not any(each["shown"] for each in editor.cell()["borders"])
    editor.double.click()
    editor.edge_buttons[names.index("Inside Borders")].click()
    shown = [at for at, each in enumerate(editor.cell()["borders"]) if each["shown"]]
    assert shown == [INSIDE_H, 4] and editor.cell()["borders"][INSIDE_H]["double"] is None


def test_an_own_cell_style_is_made_renamed_and_deleted(editor: Editor) -> None:
    editor.choose(1)
    editor.new_cell_button.click()
    name, taken, like = editor.asked[0]
    assert (name, like) == ("Copy of Header", "Header")
    assert {"Title", "_TITLE", "Data", "_DATA"} <= set(taken)
    made = editor.cell()
    assert (made["id"], made["name"], editor.cells.currentText()) == (NEW, name, name)
    assert editor.preview.marked == [6], "the sample's last row is in it"
    editor.answers = [("Total", "")]
    editor.rename_cell_button.click()
    assert editor.cells.currentText() == "Total"
    assert "Copy of Header" not in editor.asked[1][1], "it may keep its own"
    document = editor._document
    document.change_table_style("Areas", editor.values())
    assert [cell["name"] for cell in document.table_style_settings("Areas")["cells"]][3:] == [
        "Total"
    ]
    editor.delete_cell_button.click()
    assert editor.cells.currentText() == "Data" and len(editor.values()["cells"]) == 3
    editor.answers = [None]
    editor.new_cell_button.click()
    assert len(editor.values()["cells"]) == 3


def test_its_text_on_a_filled_cell_keeps_its_color(editor: Editor) -> None:
    preview = editor.preview
    ink = preview.palette()
    ink.setColor(QPalette.ColorRole.Base, QColor("white"))
    ink.setColor(QPalette.ColorRole.Text, QColor("black"))
    preview.setPalette(ink)
    white = CadColor.from_rgb(255, 255, 255)
    assert preview._ink(white) == QColor("black"), "the ground would hide it"
    assert preview._ink(white, True) == QColor("white")
    editor.choose(0)
    editor.cell()["fill"] = RED
    editor._changed()
    assert preview.sample is not None
    width = preview.sample[0][0]
    assert preview._filled(width / 2, preview.rows[0][1] / 2)
    assert not preview._filled(width / 2, preview.rows[2][1])


# Where it opens.


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    return make_window(qtbot)


def test_the_tables_group_has_its_gear_and_the_menu_its_entry(window: MainWindow) -> None:
    ran: list[bool] = []
    window.command_actions["TABLESTYLE"].triggered.connect(lambda: ran.append(True))
    gear = {g.group.name: g for g in ribbon_groups(window)}["tables"].gear
    assert gear is not None
    gear.click()
    assert ran == [True]
    entries = [action.text() for action in window._format_menu.actions()]
    assert "Ta&ble Style…" in entries


def test_tablestyle_and_its_alias_open_the_manager() -> None:
    for typed in ("TABLESTYLE", "TS"):
        ui = FakeUi()
        h = harness(ui)
        h.run("NEW", typed)
        assert ui.asked == ["table styles"] and h.of(CommandCancelled) == [], typed
    h = harness()
    h.run("NEW", "TABLESTYLE")
    assert h.of(CommandCancelled)[-1] == CommandCancelled(
        "TABLESTYLE", "The Table Style Manager is not available here."
    )


class Inserting(InsertTableDialog):
    """Insert Table whose manager does what the test says."""

    def show_table_styles(self) -> None:
        self.managed()

    def managed(self) -> None:
        """Replaced in each test."""


def test_insert_table_s_gear_brings_what_was_done_there(qtbot: QtBot) -> None:
    document = drawing()
    dialog = Inserting(document, START)
    qtbot.addWidget(dialog)
    pick(dialog.style_list, dialog.style_list.findText("Areas"))
    dialog.managed = lambda: None  # type: ignore[method-assign]
    dialog.manage_styles.click()
    assert dialog.state().style == "Areas", "nothing done: the one chosen stays"
    dialog.managed = lambda: document.set_current_table_style("Spare")  # type: ignore[assignment,method-assign]
    dialog.manage_styles.click()
    assert dialog.state().style == "Spare", "made current there"
    pick(dialog.style_list, dialog.style_list.findText("Areas"))
    dialog.managed = lambda: document.rename_table_style("Areas", "Rooms")  # type: ignore[assignment,method-assign]
    dialog.manage_styles.click()
    names = [dialog.style_list.itemText(at) for at in range(dialog.style_list.count())]
    assert names == ["Rooms", "Spare", "Standard"]
    assert dialog.state().style == "Spare", "it is no longer there"


def ink(preview: StylePreview, row: int, across: float) -> tuple[float, float]:
    """How wide and how tall the text is drawn in a row of ``preview``, in the
    part from ``across`` of it on."""
    scale, corner = preview.placed()
    top, bottom = (corner.y() + edge * scale for edge in preview.rows[row])
    picture = preview.grab().toImage()
    ground = preview.palette().color(QPalette.ColorRole.Base).name()
    left = round(corner.x() + (preview.width() - 2 * corner.x()) * across)
    dots = [
        (x, y)
        for x in range(left + 3, round(preview.width() - corner.x()) - 3)
        for y in range(round(top) + 3, round(bottom) - 3)
        if picture.pixelColor(x, y).name() != ground
    ]
    across_, down = zip(*dots, strict=True)
    return max(across_) - min(across_), max(down) - min(down)


def test_the_bar_is_drawn(editor: Editor) -> None:
    bar = editor.preview.bars()[0].center().toPoint()
    shown = editor.preview.grab().toImage().pixelColor(bar)
    assert shown.saturation() > 100, "the house orange"


def test_a_turned_text_is_drawn_turned(editor: Editor) -> None:
    needs_letters(editor)
    preview = editor.cell_preview
    wide, tall = ink(preview, 0, 0.55)
    assert wide > tall
    pick(editor.angle, 1)
    wide, tall = ink(preview, 0, 0.55)
    assert tall > wide


def test_a_border_in_a_linetype_is_dashed(editor: Editor) -> None:
    def gaps() -> int:
        """The dots of the ground along the preview's top border."""
        preview = editor.cell_preview
        _scale, corner = preview.placed()
        picture = preview.grab().toImage()
        ground = preview.palette().color(QPalette.ColorRole.Base).name()
        start, end = round(corner.x()) + 2, round(preview.width() - corner.x()) - 2
        rows = range(int(corner.y()) - 1, int(corner.y()) + 2)
        return min(
            sum(picture.pixelColor(x, y).name() == ground for x in range(start, end)) for y in rows
        )

    assert gaps() == 0
    editor._document.load_linetypes([("Dashes", "", [0.5, -0.25])])
    editor.cell()["borders"][TOP]["linetype"] = "Dashes"
    editor._changed()
    assert gaps() > 20


def test_the_previews_draw(manager: Manager, editor: Editor) -> None:
    linetypes = editor._document.get_linetypes()
    editor.cell()["borders"][TOP]["linetype"] = linetypes[0]
    editor.cell()["turn"] = math.pi / 2
    editor._changed()
    for preview in (manager.preview, editor.preview, editor.cell_preview):
        assert isinstance(preview, StylePreview)
        picture = preview.grab().toImage()
        colors = {
            picture.pixelColor(x, picture.height() // 2).name() for x in range(picture.width())
        }
        assert len(colors) > 1
    QApplication.processEvents()


def test_the_window_opens_them(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    document = drawing()
    dialog = TableStylesDialog(document, lambda _changes: None)
    qtbot.addWidget(dialog)
    accepted = QDialog.DialogCode.Accepted
    monkeypatch.setattr(TableStyleEditor, "exec", lambda _self: accepted)
    settings = document.table_style_settings("Areas")
    assert dialog.edit_style("t", "Areas", settings, 1) == settings
    monkeypatch.setattr(NameDialog, "exec", lambda _self: accepted)
    assert dialog.ask("t", "x", ["a"], ["a"], "a") == ("x", "a")
    assert ask_name("t", "x", ["a"]) == ("x", "")
