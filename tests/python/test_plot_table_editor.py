"""The editor of a plot style table, the manager of them all and their small
windows, alone and in the windows that plot (ADR 0074 D3)."""

import os
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QMessageBox
from pytestqt.qtbot import QtBot
from test_page_setups import World
from test_plot_window import Tools, choose, has_red, made, of, seen_red, settle, window, write

from arqstudiocad.core import CadDocument, CadPlotStyles
from arqstudiocad.page_setups import PageDraft, page_of
from arqstudiocad.plot_style_editing import INKED, TableEdit, chosen_text
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plot_table_tools import TableTools, missing_tables, users_of
from arqstudiocad.ui import plot_table_dialogs, plot_table_manager, plot_table_window
from arqstudiocad.ui.plot_fields import MANAGE, NEW
from arqstudiocad.ui.plot_table_dialogs import NewTableDialog, WidthsDialog
from arqstudiocad.ui.plot_table_editor import MORE, PlotTableEditor
from arqstudiocad.ui.plot_table_manager import TableManager
from arqstudiocad.ui.plot_table_window import PlotTableWindow, manage_tables

OFFICE = CadPlotStyles.office().with_width([1], 50).with_width([3], 13)
RED = (255, 0, 0)


# The table, without a window


def test_the_colors_chosen_say_something_together() -> None:
    edit = TableEdit(OFFICE)
    assert edit.colors == (7,) and edit.shared(lambda style: style.width) == (None,)
    edit.colors = (1, 2, 3, 4)
    assert edit.shared(lambda style: style.width) == (50, None, 13), "each once"
    assert edit.widths_used == {50, 13} and edit.changed_colors == 249
    edit.set_width(25)
    assert edit.widths_used == {25} and edit.style(5).width is None
    edit.undo()
    assert edit.table == OFFICE and not edit.can_undo


def test_what_is_dragged_is_undone_as_one() -> None:
    edit = TableEdit(OFFICE)
    for percent in (90, 70, 40):
        edit.set_value("screening", percent, dragged=True)
    edit.settle()
    edit.set_value("screening", 30, dragged=True)
    edit.colors = (1,)
    edit.set_value("screening", 20, dragged=True)
    said = []
    while edit.can_undo:
        edit.undo()
        said.append((edit.style(7).screening, edit.style(1).screening))
    assert said == [(30, 100), (40, 100), (100, 100)]
    edit.set_value("screening", 100)
    assert not edit.can_undo, "nothing changed"
    edit.set_value("screening", 50, dragged=True)
    edit.set_value("screening", 60, dragged=True)
    edit.undo()
    edit.set_value("screening", 80, dragged=True)
    assert edit.can_undo, "another, after undoing"


def test_a_color_chosen_is_not_in_gray() -> None:
    edit = TableEdit(CadPlotStyles.grayscale())
    edit.set_color(RED)
    assert edit.style(7).ink == RED and not edit.style(7).grayscale
    edit.reset()
    assert edit.style(7) == CadPlotStyles.screened(100).style(7)


def test_the_colors_chosen_are_said() -> None:
    assert [chosen_text(each) for each in ((), (3,), (3, 1, 2), (1, 3))] == [
        "No color chosen",
        "Color 3",
        "Colors 1 to 3",
        "2 colors",
    ]


# The editor


def editor(
    qtbot: QtBot, folder: Path, name: str = "Office.ctb", table: CadPlotStyles = OFFICE
) -> tuple[PlotTableEditor, PlotStyleLibrary, list[str]]:
    tables = PlotStyleLibrary(folder)
    if name == "Office.ctb":
        tables.save(name, table)
    found = tables.find(name)
    assert found is not None
    widget = PlotTableEditor(tables, name, found, ["A-01"], 0.25)
    qtbot.addWidget(widget)
    told: list[str] = []
    widget.changed.connect(lambda: told.append("changed"))
    widget.saved.connect(told.append)
    widget.closed.connect(lambda: told.append("closed"))
    widget.show()
    return widget, tables, told


def take(widget: PlotTableEditor, what: str, value: object) -> None:
    """The user takes ``value`` from the list of ``what``."""
    values = widget.lists[what]
    index = next(at for at in range(values.count()) if values.values[at] == value)
    values.setCurrentIndex(index)
    values.activated.emit(index)


def counted(widget: PlotTableEditor) -> bool:
    """Whether the colors of the sheet are known."""
    return not widget.all


def shown(widget: PlotTableEditor, what: str) -> str:
    return widget.lists[what].currentText()


def test_the_fields_show_and_change_the_colors_chosen(qtbot: QtBot, tmp_path: Path) -> None:
    widget, _, told = editor(qtbot, tmp_path)
    widget.choose((1,))
    assert widget.which.text() == "Color 1" and shown(widget, "color") == "Black"
    assert shown(widget, "width") == "0.5 mm" and shown(widget, "linetype") == "The object's"
    widget.choose((1, 2, 3))
    assert shown(widget, "width") == "Several" and shown(widget, "color") == "Black"
    take(widget, "width", 70)
    take(widget, "linetype", 19)
    take(widget, "end", 2)
    take(widget, "join", 1)
    take(widget, "fill", 64)
    take(widget, "pen", 3)
    take(widget, "virtual_pen", 200)
    take(widget, "color", RED)
    assert told == ["changed"] * 8
    take(widget, "pen", 3)
    assert told == ["changed"] * 8, "that is what it said"
    for color in (1, 2, 3):
        style = widget.table.style(color)
        assert (style.width, style.linetype, style.end, style.join) == (70, 19, 2, 1)
        assert (style.fill, style.pen, style.virtual_pen, style.color) == (64, 3, 200, RED)
    assert widget.table.style(4) == OFFICE.style(4)
    assert shown(widget, "width") == "0.7 mm" and shown(widget, "color") == "Red"
    widget.reset.click()
    assert widget.table.style(1) == CadPlotStyles.screened(100).style(1)
    for _ in range(9):
        assert widget.undo.isEnabled()
        widget.undo.click()
    assert widget.table == OFFICE and not widget.undo.isEnabled()


def test_a_box_some_have_goes_to_all(qtbot: QtBot, tmp_path: Path) -> None:
    widget, _, _ = editor(qtbot, tmp_path)
    widget.choose((1,))
    box = widget.checks["grayscale"]
    box.click()
    assert box.isChecked() and widget.table.style(1).grayscale
    widget.choose((1, 2))
    assert not box.isChecked()
    box.click()
    assert box.isChecked() and widget.table.style(2).grayscale
    box.click()
    assert not widget.table.style(1).grayscale and not widget.table.style(2).grayscale


def test_the_screening_is_slid_and_typed(qtbot: QtBot, tmp_path: Path) -> None:
    widget, _, _ = editor(qtbot, tmp_path)
    widget.screening.setValue(60)
    widget.screening.setValue(40)
    assert widget.table.style(7).screening == 40 and widget.percent.lineEdit().text() == "40"
    widget.choose((7,))
    widget.screening.setValue(30)
    widget.undo.click()
    assert widget.table.style(7).screening == 40, "chosen again, it is another change"
    write(widget.percent, "25")
    assert widget.table.style(7).screening == 25 and widget.screening.value() == 25
    QTest.keyClick(widget.percent.lineEdit(), Qt.Key.Key_Return)
    write(widget.percent, "101")
    QTest.keyClick(widget.percent.lineEdit(), Qt.Key.Key_Return)
    # On the way to 101 there was 10.
    assert widget.table.style(7).screening == 10 and widget.percent.lineEdit().text() == "10"


def test_the_colors_of_the_sheet_go_first(qtbot: QtBot, tmp_path: Path) -> None:
    widget, _, _ = editor(qtbot, tmp_path)
    assert widget.all and not widget.of_sheet.isEnabled()
    chosen: list[bool] = []
    widget.list.chosen.connect(lambda: chosen.append(True))
    widget.show_colors({3: 1, 1: 5, 7: 5}, 2)
    assert not chosen, "not by the user"
    assert list(widget.list.rows.colors) == [1, 7, 3] and widget.of_sheet.isChecked()
    assert widget.edit.colors == (7,)
    row = widget.list.rows.index(0)
    assert widget.list.rows.data(row) == "Color 1 · 0.5 mm · 5 obj."
    assert "with one: 2" in widget.true_colors.text()
    widget.quick[INKED].click()
    assert widget.all and widget.edit.colors == INKED and widget.quick[INKED].isChecked()
    widget.of_sheet.click()
    assert widget.list.colors == (1, 7, 3)
    model, flag = widget.list.selectionModel(), QItemSelectionModel.SelectionFlag
    model.select(widget.list.rows.index(2), flag.ClearAndSelect)
    assert widget.which.text() == "Color 3" and shown(widget, "width") == "0.13 mm"
    model.clearSelection()
    assert widget.which.text() == "Color 3" and len(widget.list.colors) == 1, "there is always one"


def test_colors_chosen_meanwhile_stay(qtbot: QtBot, tmp_path: Path) -> None:
    widget, _, _ = editor(qtbot, tmp_path)
    widget.choose((9,))
    widget.show_colors({1: 5}, 0)
    assert widget.all and widget.edit.colors == (9,)


def test_what_the_table_is(qtbot: QtBot, tmp_path: Path) -> None:
    widget, _, _ = editor(qtbot, tmp_path)
    widget.tabs.setCurrentIndex(1)
    said = {key: label.text() for key, label in widget.facts.items()}
    assert (said["file"], said["folder"]) == ("Office.ctb", str(tmp_path))
    assert (said["users"], said["changed"]) == ("A-01", "249 of 255 colors")
    QTest.keyClicks(widget.description, "Pens")
    assert widget.table.description == "Pens"
    assert not widget.factor.isEnabled()
    widget.scaled.click()
    write(widget.factor, "2.5")
    assert widget.table.linetype_scale == 2.5
    widget.scaled.click()
    assert widget.table.linetype_scale is None


def test_it_is_kept_with_ok_and_not_with_cancel(qtbot: QtBot, tmp_path: Path) -> None:
    widget, tables, told = editor(qtbot, tmp_path)
    take(widget, "width", 70)
    widget.cancel.click()
    assert told == ["changed", "closed"] and tables.find("Office.ctb") == OFFICE
    widget.ok.click()
    assert told[2:] == ["Office.ctb", "closed"]
    kept = tables.find("Office.ctb")
    assert kept is not None and kept.style(7).width == 70
    widget.ok.click()
    assert told[4:] == ["closed"], "nothing to keep"


def test_one_of_ours_is_kept_as_yours(qtbot: QtBot, tmp_path: Path) -> None:
    widget, tables, told = editor(qtbot, tmp_path, "monochrome.ctb")
    assert "kept as yours" in widget.note.text()
    take(widget, "width", 70)
    widget.ok.click()
    assert told == ["changed", "monochrome mine.ctb", "closed"]
    assert tables.find("monochrome.ctb") == CadPlotStyles.monochrome()
    assert tables.whose("monochrome mine.ctb") == "own" and not widget.note.text()


def test_it_is_kept_by_another_name(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    widget, tables, told = editor(qtbot, tmp_path)
    take(widget, "width", 70)
    accepts(monkeypatch, lambda asked: asked.typed.setText("Other"))
    widget.save_as.click()
    assert told == ["changed", "Other.ctb"] and widget.name == "Other.ctb"
    assert widget.facts["users"].text() == "No layout of this drawing"
    assert tables.find("Office.ctb") == OFFICE and tables.find("Other.ctb") == widget.table


def test_what_cannot_be_written_is_said(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    widget, tables, told = editor(qtbot, tmp_path)
    said: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: said.append(args[2]))
    take(widget, "width", 70)

    def full(*_args: object) -> None:
        raise OSError("the disk is full")

    monkeypatch.setattr(tables, "save", full)
    widget.ok.click()
    assert said == ["Office.ctb could not be written. the disk is full"]
    assert told == ["changed"], "it stays open"


def test_the_widths_are_edited_from_their_list(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    widget, _, _ = editor(qtbot, tmp_path)
    accepts(monkeypatch, lambda asked: asked._remove(asked.widths[1]))
    before = widget.table.widths
    take(widget, "width", MORE)
    assert widget.table.widths == [before[0], *before[2:]]
    assert shown(widget, "width") == "The object's", "nothing else was chosen"


# The small windows


def accepts(monkeypatch: pytest.MonkeyPatch, does: Callable[[Any], object]) -> None:
    """Has the next small windows be changed so, and accepted."""

    def answer(dialog: QDialog) -> int:
        does(dialog)
        return int(QDialog.DialogCode.Accepted)

    for each in (plot_table_dialogs._Asked,):
        monkeypatch.setattr(each, "exec", answer)


def test_widths_are_added_and_removed(qtbot: QtBot) -> None:
    dialog = WidthsDialog([25, 50], {50})
    qtbot.addWidget(dialog)
    dialog.show()
    assert not dialog.add.isEnabled() and not dialog.removes[50].isEnabled()
    for text, good in (("0.5", False), ("x", False), ("0", False), ("5.01", False), ("5", True)):
        dialog.typed.setText(text)
        assert dialog.add.isEnabled() == good, text
    dialog.typed.setText("0.1")
    choose(dialog.unit, 25.4)
    assert dialog.add.isEnabled()
    QTest.keyClick(dialog.typed, Qt.Key.Key_Return)
    assert dialog.widths == [25, 50, 254] and dialog.isVisible(), "Enter adds"
    dialog.removes[25].click()
    assert dialog.widths == [50, 254]
    QTest.keyClick(dialog.typed, Qt.Key.Key_Return)
    assert dialog.result() == QDialog.DialogCode.Accepted, "and then accepts"


def test_a_new_table_starts_as_wanted(qtbot: QtBot, tmp_path: Path) -> None:
    tables = PlotStyleLibrary(tmp_path)
    tables.save("Office.ctb", OFFICE)
    dialog = NewTableDialog(tables, now="Office.ctb")
    qtbot.addWidget(dialog)
    assert dialog.table == CadPlotStyles.office() and dialog.name.startswith("My pens 20")
    dialog.starts["scratch"].click()
    assert dialog.table == CadPlotStyles.screened(100) and not dialog.copied.isEnabled()
    dialog.starts["copy"].click()
    assert dialog.table == OFFICE
    dialog.typed.setText("office")
    assert not dialog.ok.isEnabled() and "another by that name" in dialog.said.text()
    copy = NewTableDialog(tables, "Office.ctb")
    qtbot.addWidget(copy)
    assert copy.name == "Office copy.ctb" and copy.table == OFFICE


# The manager


class Drawing:
    """A drawing with two layouts, and what the manager did to it."""

    def __init__(self, folder: Path) -> None:
        self.document: CadDocument
        _, _, self.document, self.layout = made(folder)
        self.tables = PlotStyleLibrary(folder / "mine")
        self.tables.save("Office.ctb", OFFICE.with_description("Our pens"))
        self.did: list[str] = []
        self.files: list[Path] = []

    def tools(self, layout: bool = True) -> TableTools:
        def renamed(old: str, new: str) -> None:
            self.document.rename_plot_styles(old, new)

        def use(name: str) -> str:
            self.did.append(f"use {name}")
            return name

        def everywhere(name: str) -> str:
            self.document.set_plot_styles([each.id for each in self.document.layouts], name)
            return f"{name} everywhere"

        return TableTools(
            self.document,
            self.layout if layout else None,
            self.tables,
            Tools(self.tables.folder or Path()).of(self.document, self.layout).styles.look,
            lambda: self.did.append("told"),
            renamed,
            use,
            everywhere,
        )

    def manager(self, qtbot: QtBot, now: str = "", layout: bool = True) -> TableManager:
        dialog = TableManager(self.tools(layout), now, lambda: self.files)
        qtbot.addWidget(dialog)
        dialog.show()
        return dialog


def pick(dialog: TableManager, name: str) -> None:
    item = dialog.list.findItems(name, Qt.MatchFlag.MatchExactly, plot_table_manager.NAME)[0]
    dialog.list.setCurrentItem(item)


def pressed(name: str, button: str, dialog: TableManager) -> None:
    """The table ``name`` is chosen, and then the button."""
    pick(dialog, name)
    getattr(dialog, button).click()


def test_the_manager_says_whose_they_are(qtbot: QtBot, tmp_path: Path) -> None:
    drawing = Drawing(tmp_path)
    document = drawing.document
    document.set_plot_styles([drawing.layout], "Office.ctb")
    document.set_plot_styles([document.layouts[0].id], "Lost.ctb")
    assert users_of(document, "OFFICE.ctb") == ["A-02"] and users_of(document, "") == []
    assert missing_tables(document, drawing.tables) == ["Lost.ctb"]
    (tmp_path / "mine" / "Broken.ctb").write_bytes(b"no")
    dialog = drawing.manager(qtbot, "Office.ctb")
    rows = [dialog.list.topLevelItem(at) for at in range(dialog.list.topLevelItemCount())]
    said = {row.text(1): (row.text(0), row.text(2), row.text(3)) for row in rows if row}
    assert said["Office.ctb"] == ("✓", "Yours", "1 layout")
    assert said["Lost.ctb"] == ("", "Missing", "1 layout")
    assert said["monochrome.ctb"] == ("", "The application's", "")
    buttons = (dialog.edit, dialog.copy, dialog.rename, dialog.remove, dialog.use)
    for name, may, words in (
        ("Office.ctb", (True, True, True, True, False), "Our pens"),
        ("monochrome.ctb", (True, True, False, False, True), "never changed"),
        ("Lost.ctb", (False, False, False, False, False), "not here"),
        ("Broken.ctb", (False, False, True, True, False), "cannot be read"),
    ):
        pick(dialog, name)
        assert tuple(button.isEnabled() for button in buttons) == may, name
        assert words in dialog.said.text()
    model = drawing.manager(qtbot, layout=False)
    pick(model, "Office.ctb")
    assert not model.use.isEnabled() and model.everywhere.isEnabled()


def test_a_table_is_named_again(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawing = Drawing(tmp_path)
    drawing.document.set_plot_styles([drawing.layout], "Office.ctb")
    dialog = drawing.manager(qtbot, "Office.ctb")
    accepts(monkeypatch, lambda asked: asked.typed.setText("Pens"))
    dialog.rename.click()
    assert users_of(drawing.document, "Pens.ctb") == ["A-02"]
    assert dialog.now == dialog.chosen == "Pens.ctb" and drawing.did == ["told"]
    dialog.rename.click()
    assert drawing.did == ["told"], "it is called that already"
    accepts(monkeypatch, lambda asked: asked.typed.setText("PENS"))
    dialog.rename.click()
    assert os.listdir(tmp_path / "mine") == ["PENS.ctb"]


def test_a_table_is_removed_once_you_say(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawing = Drawing(tmp_path)
    drawing.document.set_plot_styles([drawing.layout], "Office.ctb")
    dialog = drawing.manager(qtbot, "Office.ctb")
    asked: list[str] = []
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]

    def question(*args: Any) -> QMessageBox.StandardButton:
        asked.append(args[2])
        return answers.pop(0)

    def to_bin(path: Path) -> bool:
        path.unlink()
        return True

    monkeypatch.setattr(QMessageBox, "question", question)
    monkeypatch.setattr(plot_table_manager, "move_to_bin", to_bin)
    dialog.remove.click()
    assert drawing.tables.whose("Office.ctb") == "own" and "A-02" in asked[0]
    dialog.remove.click()
    assert drawing.tables.whose("Office.ctb") == "nobodys" and drawing.did == ["told"]
    assert dialog.chosen == "Office.ctb" and "not here" in dialog.said.text(), "still named"


def test_tables_are_made_and_brought_in(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawing = Drawing(tmp_path)
    dialog = drawing.manager(qtbot)

    def stay(asked: Any) -> None:
        asked.edits.setChecked(False)

    accepts(monkeypatch, stay)
    pick(dialog, "Office.ctb")
    dialog.copy.click()
    assert dialog.chosen == "Office copy.ctb" and dialog.isVisible() and dialog.edits is None
    found, office = drawing.tables.find(dialog.chosen), drawing.tables.find("Office.ctb")
    assert found == office is not None
    path = tmp_path / "Theirs.ctb"
    path.write_bytes(OFFICE.file())
    drawing.files = [path]
    dialog.bring.click()
    assert dialog.chosen == "Theirs.ctb" and drawing.did == ["told", "told"]
    accepts(monkeypatch, lambda asked: asked.typed.setText("Mine"))
    dialog.new.click()
    assert dialog.edits == "Mine.ctb" and not dialog.isVisible(), "to be edited"


def test_one_is_used(qtbot: QtBot, tmp_path: Path) -> None:
    drawing = Drawing(tmp_path)
    dialog = drawing.manager(qtbot)
    pick(dialog, "Office.ctb")
    dialog.everywhere.click()
    assert dialog.said.text() == "Office.ctb everywhere" and dialog.now == "Office.ctb"
    assert len(users_of(drawing.document, "Office.ctb")) == len(drawing.document.layouts)
    pick(dialog, "monochrome.ctb")
    dialog.use.click()
    assert dialog.uses == "monochrome.ctb" and dialog.edits is None


# The windows that plot


def test_a_table_is_edited_in_the_plot_window(qtbot: QtBot, tmp_path: Path) -> None:
    PlotStyleLibrary(tmp_path / "mine").save("Office.ctb", OFFICE)
    dialog, tools = window(qtbot, tmp_path, plot_styles="Office.ctb")
    assert not seen_red(dialog)
    dialog.fields.edit.click()
    widget = dialog.desk.editor
    assert widget is not None and not dialog.settings_side.isVisible()
    assert not any(button.isEnabled() for button in (dialog.make, dialog.cancel, dialog.apply))
    qtbot.waitUntil(partial(counted, widget), timeout=5000)
    widget.choose((1,))
    take(widget, "color", RED)
    settle(qtbot, dialog)
    assert seen_red(dialog), "the sheet follows, and nothing was kept"
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    settle(qtbot, dialog)
    assert dialog.desk.editor is None and dialog.isVisible() and not seen_red(dialog)
    assert dialog.settings_side.isVisible() and dialog.make.isEnabled() and tools.told == 0
    dialog.desk.edit("OFFICE.ctb")
    widget = dialog.desk.editor
    assert widget is not None
    widget.choose((1,))
    take(widget, "color", RED)
    widget.ok.click()
    settle(qtbot, dialog)
    assert seen_red(dialog) and tools.told == 1 and dialog.desk.editor is None
    assert dialog.fields.settings.plot_styles == "Office.ctb"


def test_one_of_ours_edited_is_chosen_as_yours(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path, plot_styles="monochrome.ctb")
    dialog.fields.edit.click()
    widget = dialog.desk.editor
    assert widget is not None
    take(widget, "width", 70)
    widget.ok.click()
    settle(qtbot, dialog)
    assert dialog.fields.table.currentText() == "monochrome mine.ctb"
    assert dialog.fields.settings.plot_styles == "monochrome mine.ctb"


def test_a_table_is_made_from_the_list(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog, tools = window(qtbot, tmp_path)
    assert not dialog.fields.edit.isEnabled(), "there is none"
    accepts(monkeypatch, lambda asked: asked.typed.setText("Mine"))
    choose(dialog.fields.table, NEW)
    assert dialog.fields.settings.plot_styles == "Mine.ctb" and tools.told == 1
    assert dialog.desk.editor is not None and dialog.desk.editor.name == "Mine.ctb"
    dialog.reject()
    assert dialog.isVisible() and dialog.fields.table.currentText() == "Mine.ctb"
    monkeypatch.setattr(plot_table_dialogs._Asked, "exec", lambda _asked: 0)
    choose(dialog.fields.table, NEW)
    assert dialog.fields.table.currentText() == "Mine.ctb", "cancelled"


def test_the_manager_from_the_list(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog, _ = window(qtbot, tmp_path, plot_styles="monochrome.ctb")
    steps: list[Callable[[TableManager], object]] = [
        lambda manager: None,
        partial(pressed, "grayscale.ctb", "use"),
        partial(pressed, "Screening 50%.ctb", "edit"),
    ]
    monkeypatch.setattr(TableManager, "exec", lambda manager: steps.pop(0)(manager))
    choose(dialog.fields.table, MANAGE)
    assert dialog.fields.table.currentText() == "monochrome.ctb", "closed"
    choose(dialog.fields.table, MANAGE)
    assert dialog.fields.settings.plot_styles == "grayscale.ctb"
    choose(dialog.fields.table, MANAGE)
    assert dialog.fields.settings.plot_styles == "Screening 50%.ctb"
    assert dialog.desk.editor is not None


def test_a_table_is_edited_in_a_page_setup(qtbot: QtBot, tmp_path: Path) -> None:
    world = World(tmp_path)
    world.tables.save("Office.ctb", OFFICE)
    world.document.set_plot_styles([world.first], "Office.ctb")
    sheet = of(world.document, world.first)
    dialog = world.editor(qtbot, PageDraft("", None, page_of(sheet, world.tools().usual)))
    assert not dialog.fields.everywhere.isVisible()
    dialog.fields.edit.click()
    widget = dialog.desk.editor
    assert widget is not None and not dialog.ok.isEnabled()
    qtbot.waitUntil(lambda: dialog.side.view.settled, timeout=5000)
    assert not has_red(dialog.side.view)
    widget.choose((1,))
    take(widget, "color", RED)
    qtbot.waitUntil(lambda: dialog.side.view.settled, timeout=5000)
    assert has_red(dialog.side.view), "the sheet follows"
    assert not dialog.ok.isEnabled(), "not until the table is done"
    widget.ok.click()
    qtbot.waitUntil(lambda: dialog.side.view.settled, timeout=5000)
    kept = world.tables.find("Office.ctb")
    assert dialog.ok.isEnabled() and kept is not None and kept.style(1).color == RED


# STYLESMANAGER


def test_the_command_goes_back_to_the_manager(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawing = Drawing(tmp_path)
    shown_first: list[str] = []
    steps: list[str] = ["edit", "use"]

    def managed(manager: TableManager) -> None:
        shown_first.append(manager.chosen)
        pressed("Office.ctb", steps.pop(0), manager)

    monkeypatch.setattr(TableManager, "exec", managed)
    monkeypatch.setattr(PlotTableWindow, "exec", lambda dialog: dialog.done(0))
    assert manage_tables(drawing.tools(), list) == "Office.ctb"
    assert drawing.did == ["use Office.ctb"] and shown_first == ["monochrome.ctb", "Office.ctb"]


def test_a_table_is_edited_beside_the_sheet(qtbot: QtBot, tmp_path: Path) -> None:
    drawing = Drawing(tmp_path)
    dialog = PlotTableWindow(drawing.tools(), "Office.ctb")
    qtbot.addWidget(dialog)
    dialog.show()
    side = dialog.side
    assert side is not None
    qtbot.waitUntil(lambda: side.view.settled and not dialog.editor.all, timeout=5000)
    assert side.header.text().startswith("A-02 · A3")
    take(dialog.editor, "width", 70)
    dialog.editor.ok.click()
    assert drawing.did == ["told"] and not dialog.isVisible()
    alone = PlotTableWindow(drawing.tools(layout=False), "Office.ctb")
    qtbot.addWidget(alone)
    assert alone.side is None and alone.size().width() == plot_table_window.ALONE[0]
