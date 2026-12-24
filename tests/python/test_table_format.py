"""The Format and Number groups of the Table Editor tab (ADR 0069 D5): what
they do to the cells selected, what they show of the first one, their panels
of colors, their keys and the list of number formats."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QToolButton, QWidget
from pytestqt.qtbot import QtBot
from test_table_editor import A3, B2, B3, C4, TITLE, Key
from test_table_tools import Editor
from test_workspaces import ribbon

from arqstudiocad.block_tables import template_table
from arqstudiocad.core import (
    CadBlockData,
    CadColor,
    CadDocument,
    CadError,
    CadNumberFormat,
    CadTableCell,
)
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import table_format
from arqstudiocad.ui.color_picker import ColorPickerDialog
from arqstudiocad.ui.ribbon import IconList
from arqstudiocad.ui.table_format import (
    COLUMNS,
    CURRENCY,
    PERCENT,
    ColorPanel,
    NumberFormatList,
    format_at,
    number_formats,
    palette,
)
from arqstudiocad.ui.table_tools import SizeField
from arqstudiocad.workspaces import (
    CONTROL_PREFIX,
    TABLE_NUMBER_FORMAT,
    TABLE_TEXT_HEIGHT,
    RibbonGroup,
)

CTRL = Qt.KeyboardModifier.ControlModifier
BLUE, RED = CadColor.from_rgb(74, 144, 208), CadColor.from_index(1)


class Format(Editor):
    """The tab over the cells ``A B C``, ``1 2 3`` and ``4 5 6``."""

    def cell(self, row: int, column: int) -> CadTableCell:
        return self.document.table_cell(self.table, row, column)

    def shown(self) -> list[str]:
        return [self.cell(row, column).shown for row in (2, 3) for column in range(3)]

    def button(self, name: str) -> QToolButton:
        groups = ribbon(self.window).tab_groups("table_editor")
        named = {b.objectName(): b for group in groups for b in group.buttons}
        return named[f"ribbon_button_{name}"]

    def panel(self, name: str) -> ColorPanel:
        menu = self.button(f"panel_{name}").menu()
        assert isinstance(menu, ColorPanel)
        menu.aboutToShow.emit()
        return menu

    @property
    def numbers(self) -> NumberFormatList:
        found = ribbon(self.window).findChild(NumberFormatList)
        assert found is not None
        return found

    @property
    def height(self) -> SizeField:
        return self.field(TABLE_TEXT_HEIGHT)

    def select(self, start: object = B3, end: object = C4) -> None:
        self.click(start)  # type: ignore[arg-type]
        self.drag(start, end)  # type: ignore[arg-type]


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Format]:
    yield Format(qtbot)
    set_language("en")


def test_the_letters_are_made_bold_italic_and_underlined_all_as_the_first_is_not(
    table: Format,
) -> None:
    table.click(B3)
    table.run("bold")
    assert table.pressed() == {"top", "center", "bold"}
    table.select()
    table.run("bold")
    assert not table.cell(2, 1).bold and not table.cell(3, 2).bold, "off, as the first had it"
    for how in ("bold", "italic", "underline"):
        table.run(how)
    for row, column in ((2, 1), (2, 2), (3, 1), (3, 2)):
        cell = table.cell(row, column)
        assert cell.bold and cell.italic and cell.underline
        assert cell.text == cell.shown == "123456"[3 * row + column - 6]
    assert table.pressed() == {"top", "center", "bold", "italic", "underline"}
    assert not table.cell(2, 0).bold
    table.click(A3)
    assert table.pressed() == {"top", "center"}
    # What is written next in the cell is as it was.
    table.click(B3)
    table.type("9")
    table.key(Key.Key_Return)
    assert table.cell(2, 1).text == "9" and table.cell(2, 1).bold


def test_the_keys_work_while_a_cell_is_selected_and_as_it_is_written(table: Format) -> None:
    actions = table.window.table_tools.actions
    keys = {name: actions[f"table:{name}"].shortcut().toString() for name in ("bold", "italic")}
    assert keys == {"bold": "Ctrl+B", "italic": "Ctrl+I"}
    assert not actions["table:bold"].isEnabled(), "the keys are nobody's without a cell"
    table.click(B3)
    assert actions["table:bold"].isEnabled()
    assert not table.cells.wants(QKeyEvent(QKeyEvent.Type.KeyPress, Key.Key_B, CTRL, "\x02")), (
        "left for the shortcut"
    )
    table.type("new")
    actions["table:underline"].trigger()
    assert not table.cells.writing
    assert table.cell(2, 1).text == "new" and table.cell(2, 1).underline
    table.key(Key.Key_Escape)
    assert not actions["table:bold"].isEnabled()


def test_an_empty_cell_has_no_letters_to_change_and_it_is_said(table: Format) -> None:
    table.click(B3)
    table.key(Key.Key_Delete)
    done = len(table.steps)
    table.run("bold")
    assert table.said.startswith("Write the cell first")
    assert "bold" not in table.pressed() and len(table.steps) == done
    # Beside others that say something it is passed over: they are what
    # goes on and off.
    table.select()
    table.run("bold")
    assert table.cell(3, 1).bold and len(table.steps) == done + 1
    table.run("bold")
    assert not table.cell(3, 1).bold
    table.key(Key.Key_Delete)
    done = len(table.steps)
    table.window.command_window.history.clear()
    table.run("underline")
    assert table.said.startswith("Write the cell first") and len(table.steps) == done


def test_the_text_s_height_is_typed_or_goes_step_by_step(table: Format) -> None:
    table.select()
    assert table.height.field.text() == "4.5"
    assert table.height.label.text() == "Ht."
    table.run("grow_text")
    assert table.height.field.text() == "5"
    table.run("shrink_text")
    table.run("shrink_text")
    assert table.cell(3, 2).height == 4.0 and table.cell(2, 0).height == 4.5
    field = table.height.field
    field.setFocus()
    field.selectAll()
    field.insert("12")
    field.returnPressed.emit()
    field.editingFinished.emit()
    assert table.cell(2, 1).height == table.cell(3, 2).height == 12
    grid = table.document.table_grid(table.table)
    assert grid.rows[2] - grid.rows[3] > 12, "the row makes room for it"


def test_the_panels_give_the_texts_and_the_cells_a_color(table: Format) -> None:
    table.select()
    ink = table.panel("table_text_color")
    assert [b.text() for b in ink.named.values()] == ["Automatic", "More colors…"]
    assert len(ink.buttons) == len(palette()) == 7 * COLUMNS
    ink.buttons[3 * COLUMNS + 1].click()
    assert table.cell(2, 1).color == table.cell(3, 2).color == BLUE
    ink.named["style"].click()
    assert table.cell(2, 1).color == table.cell(2, 0).color != BLUE

    fill = table.panel("table_fill")
    names = ["Fill of the table style", "No fill", "More colors…"]
    assert [b.text() for b in fill.named.values()] == names
    fill.buttons[-1].click()
    assert table.cell(2, 1).fill == palette()[-1] and table.cell(2, 0).fill is None
    fill.named["none"].click()
    assert table.cell(2, 1).fill is None
    table.window.change_language("es")
    assert table.panel("table_fill").named["none"].text() == "Sin relleno"


def test_a_panel_tells_no_fill_from_the_style_s(qtbot: QtBot) -> None:
    picked: list[CadColor | None] = []
    parent = QWidget()
    qtbot.addWidget(parent)
    panel = ColorPanel(parent, True, picked.append, lambda: None)
    panel.aboutToShow.emit()
    for name in ("none", "style"):
        panel.named[name].click()
    assert picked == [CadColor.none(), None]


def test_any_other_color_is_asked_for(table: Format, monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[CadColor | None] = []

    class Picker:
        DialogCode = ColorPickerDialog.DialogCode
        answer = ColorPickerDialog.DialogCode.Accepted

        def __init__(self, now: CadColor | None, **rest: object) -> None:
            assert isinstance(rest["document"], CadDocument)
            given.append(now)

        def exec(self) -> object:
            return self.answer

        def selected_color(self) -> CadColor:
            return RED

    monkeypatch.setattr(table_format, "ColorPickerDialog", Picker)
    table.click(B3)
    fill = table.panel("table_fill")
    fill.named["more"].click()
    fill.named["more"].click()
    assert table.cell(2, 1).fill == RED
    assert given == [None, RED], "it starts at the one the cell has"
    Picker.answer = ColorPickerDialog.DialogCode.Rejected
    table.click(A3)
    fill.named["more"].click()
    assert table.cell(2, 0).fill is None


def test_the_arrows_go_along_the_panel_s_colors(table: Format, qtbot: QtBot) -> None:
    table.click(B3)
    fill = table.panel("table_fill")
    fill.show()

    def press(key: Key) -> None:
        fill.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))

    first, last = fill.buttons[1], fill.buttons[-1]
    first.setFocus()
    press(Key.Key_Down)
    assert fill.focusWidget() is fill.buttons[1 + COLUMNS]
    press(Key.Key_Right)
    assert fill.focusWidget() is fill.buttons[2 + COLUMNS]
    press(Key.Key_Up)
    press(Key.Key_Up)
    assert fill.focusWidget() is fill.named["none"]
    last.setFocus()
    press(Key.Key_Down)
    assert fill.focusWidget() is fill.named["more"]
    fill.close()


def test_the_icons_have_a_bar_of_the_cell_s_color(table: Format) -> None:
    def bar(name: str) -> tuple[int, int, int, int]:
        icon = table.button(f"panel_{name}").icon()
        picture = icon.pixmap(16, 16).toImage()
        color = picture.pixelColor(picture.width() // 2, picture.height() * 14 // 16)
        return color.red(), color.green(), color.blue(), color.alpha()

    table.click(B3)
    assert bar("table_fill")[3] == 0, "none"
    table.window.table_tools.set_fill(BLUE)
    assert bar("table_fill")[:3] == BLUE.rgb
    table.click(A3)
    assert bar("table_fill")[3] == 0
    table.window.change_theme("light" if table.window.theme == "dark" else "dark")
    table.click(B3)
    assert bar("table_fill")[:3] == BLUE.rgb


def test_the_borders_are_shown_hidden_or_the_style_s(table: Format) -> None:
    table.select()
    menu = table.button("menu_table_borders").menu()
    assert isinstance(menu, IconList) and len(menu.items) == 7

    done = len(table.steps)
    menu.aboutToShow.emit()
    for name in ("No Borders", "Outside Borders", "Borders of the Table Style"):
        next(b for b in menu.buttons if b.text() == name).click()
    assert len(table.steps) == done + 3
    table.run("borders_style")
    assert len(table.steps) == done + 3, "they are the style's already"


def test_clear_formats_leaves_the_cells_as_the_style_has_them(table: Format) -> None:
    before = table.cell(2, 1)
    table.click(B3)
    for tool in ("bold", "grow_text", "currency", "borders_none"):
        table.run(tool)
    table.window.table_tools.set_fill(BLUE)
    assert table.cell(2, 1) != before
    table.run("clear_format")
    assert table.cell(2, 1) == before


def test_numbers_are_shown_in_a_format_and_kept_as_they_were_typed(table: Format) -> None:
    table.select()
    assert table.numbers.currentText() == "General"
    table.run("currency")
    assert table.shown() == ["1", "$ 2.00", "$ 3.00", "4", "$ 5.00", "$ 6.00"]
    assert table.numbers.currentText() == "Currency, $" and "thousands" in table.pressed()
    table.run("more_decimals")
    assert table.cell(2, 1).shown == "$ 2.000"
    assert table.numbers.currentText() == "Currency, $", "whatever its decimals"
    table.run("fewer_decimals")
    table.run("percent")
    assert table.cell(2, 1).shown == "200%"
    # The bar and the cell opened say what was typed.
    table.numbers.chosen.emit(CadNumberFormat("area", after=" m²"))
    assert table.cell(2, 1).shown == "2.00 m²"
    assert table.numbers.currentText() == "Area, m²"
    assert table.window.formula_bar.field.toPlainText() == "2"
    table.type("1234.5")
    table.key(Key.Key_Return)
    table.click(B3)
    table.run("thousands")
    assert table.cell(2, 1).shown == "1,234.50 m²" and table.cell(2, 1).text == "1234.5"
    assert table.numbers.currentText() == "Area, m²", "with its commas too"
    table.numbers.chosen.emit(None)
    assert table.cell(2, 1).shown == "1234.5" and table.cell(2, 1).number is None


def test_the_list_gives_each_format_and_the_keyboard_back(table: Format) -> None:
    table.click(B3)
    box = table.numbers
    names = [box.itemText(row) for row in range(box.count())]
    assert names == [name for name, _format in number_formats()]
    for row, (name, number) in enumerate(number_formats()):
        box.setCurrentIndex(row)
        box.activated.emit(row)
        assert table.cell(2, 1).number == number, name
        assert box.currentIndex() == format_at(number) == row
        assert table.window.focusWidget() is table.view
    assert table.cell(2, 1).shown == "2.00 m³"
    table.edit(
        lambda d: d.set_table_number_format(
            table.table, (2, 1, 2, 1), CadNumberFormat(before="No. ")
        )
    )
    table.click(A3)
    table.click(B3)
    assert box.currentIndex() == -1 and box.placeholderText() == "Custom format"


def test_what_the_table_cannot_do_is_said(table: Format) -> None:
    layer = table.document.current_layer.id
    table.edit(lambda d: d.set_layer_locked(layer, True))
    table.click(B3)
    table.run("bold")
    assert table.said == "This table is on a locked layer."
    assert "bold" not in table.pressed()
    table.edit(lambda d: d.set_layer_locked(layer, False))
    style = table.document.text_style("Standard")
    assert style is not None
    table.edit(lambda d: d.set_text_style("Standard", style.replace(height=3.0)))
    table.click(B3)
    table.run("grow_text")
    assert table.said == "The text style of these cells has a fixed height."


def test_a_table_of_blocks_takes_how_it_looks_and_keeps_its_numbers(table: Format) -> None:
    document = table.document
    line, _ = document.add_line((0, 200), (1, 200))
    document.create_block("CHAIR", (0, 200), [line])
    document.set_block_data("CHAIR", CadBlockData(category="Seats", cost="12.5", currency="USD"))
    table.edit(lambda d: d.insert_block("CHAIR", (300, 300))[1])
    made, changes = document.add_block_table((0, 100), template_table("budget"))
    table.window.session.report(document, changes)
    grid = document.table_grid(made)
    table.table = made
    [(row, column), *_] = [
        (row, column)
        for row in range(len(grid.rows) - 1)
        for column in range(len(grid.columns) - 1)
        if table.cell(row, column).hold == "tied" and table.cell(row, column).text
    ]
    assert table.cells.select(made, row, column)
    table.run("bold")
    table.window.table_tools.set_fill(BLUE)
    assert table.cell(row, column).bold and table.cell(row, column).fill == BLUE
    done = len(table.steps)
    for tool in ("currency", "thousands", "more_decimals"):
        table.window.command_window.history.clear()
        table.run(tool)
        assert "Configure Block Table" in table.said, tool
    assert len(table.steps) == done
    assert not table.pressed() & {"currency", "thousands"}


def test_a_cell_is_written_as_it_looks(table: Format) -> None:
    table.click(B3)
    for how in ("bold", "italic", "underline"):
        table.run(how)
    table.window.table_tools.set_fill(CadColor.from_rgb(255, 255, 255))
    table.key(Key.Key_F2)
    editor = table.cells.editor
    assert editor is not None
    style = editor.styleSheet()
    for rule in ("font-weight: bold", "font-style: italic", "text-decoration: underline"):
        assert rule in style
    assert "background: rgb(255, 255, 255)" in style
    assert "color: rgb(0, 0, 0)" in style.replace("background: ", ""), "read over its fill"


def test_the_title_is_formatted_whole(table: Format) -> None:
    table.click(TITLE)
    table.run("bold")
    table.window.table_tools.set_fill(BLUE)
    assert table.cell(0, 0).bold and table.cell(0, 2).fill == BLUE


def test_a_format_is_kept_in_the_file(table: Format, tmp_path: Path) -> None:
    table.select(B2, C4)
    for tool in ("bold", "currency", "grow_text"):
        table.run(tool)
    table.window.table_tools.set_fill(BLUE)
    kept = [table.cell(row, column) for row in (1, 2, 3) for column in (0, 1, 2)]
    for name in ("table.dwg", "table.dxf"):
        table.document.save(tmp_path / name)
        table.show(table.window.session.open_document(tmp_path / name))
        [entity] = table.document.get_entities()
        table.table = entity.id
        read = [table.cell(row, column) for row in (1, 2, 3) for column in (0, 1, 2)]
        assert read == kept, name


def test_the_core_refuses_what_no_cell_can_have(table: Format) -> None:
    box, document = (2, 1, 2, 1), table.document
    with pytest.raises(CadError, match="format"):
        table.edit(lambda d: d.set_table_text_height(table.table, box, -1.0))
    with pytest.raises(ValueError, match="sideways"):
        document.set_table_borders(table.table, box, "sideways")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="roman"):
        CadNumberFormat("roman")  # type: ignore[arg-type]
    assert repr(CURRENCY) == 'CadNumberFormat("currency", 2, True, "$ ", "")'
    assert PERCENT != CURRENCY and CadColor.none().kind == "none"


def test_a_group_with_rows_of_its_own_says_where_they_start() -> None:
    height = CONTROL_PREFIX + "h"
    names = (height, "A", "B", "C", "D")
    group = RibbonGroup(
        "g", lambda: "G", names, in_row=frozenset(names), row_starts=frozenset({height, "B"})
    )
    assert group.rows() == [((height, "A"), 2), (("B", "C", "D"), 3)]
    with pytest.raises(ValueError, match="starts no row"):
        RibbonGroup("g", lambda: "G", names, row_starts=frozenset({"A"}))


def test_the_groups_stand_as_their_mockup(table: Format) -> None:
    table.click(B3)
    groups = {g.group.name: g for g in ribbon(table.window).tab_groups("table_editor")}
    shown = groups["table_format"].controls
    assert set(shown) == {TABLE_TEXT_HEIGHT}
    assert set(groups["table_number"].controls) == {TABLE_NUMBER_FORMAT}

    def top(name: str) -> int:
        button = table.button(name)
        return button.mapTo(table.window, button.rect().topLeft()).y()

    rows = [
        ("table_grow_text", "table_shrink_text"),
        ("panel_table_text_color", "panel_table_fill", "menu_table_borders"),
        ("table_clear_format", "table_bold", "table_italic", "table_underline"),
    ]
    tops = [{top(name) for name in row} for row in rows]
    assert all(len(each) == 1 for each in tops)
    assert [*tops[0]] < [*tops[1]] < [*tops[2]]
