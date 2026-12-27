"""The drawing's blocks in the cells of any table (ADR 0069 D10): Block in
Cell, the data of a row's block, and the functions behind them, in the user's
language and as the drawing keeps them."""

import contextlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from test_block_tables import Blocks
from test_budget_panel import furnish
from test_table_editor import A3, B3, C4, SHIFT, Key
from test_table_tools import Editor, names
from test_workspaces import ribbon

from arqstudiocad.block_tables import datum_words
from arqstudiocad.core import CadBlockData, CadDocument, CadError
from arqstudiocad.i18n import set_language, tr
from arqstudiocad.ui import function_library as words
from arqstudiocad.ui.cell_formulas import in_english, in_language
from arqstudiocad.ui.choose_block_dialog import ChooseBlockDialog
from arqstudiocad.ui.table_editor import cell_hold_message
from arqstudiocad.ui.table_tools import tool_labels

TITLE = (75, -5)


class Furnished(Editor):
    """The table of the tools' tests, in a drawing with blocks."""

    def __init__(self, qtbot: QtBot) -> None:
        super().__init__(qtbot)
        furnish(self.document)

    def high(self, row: int) -> float:
        rows = self.document.table_grid(self.table).rows
        return abs(rows[row + 1] - rows[row])

    def block(self, row: int, column: int) -> str | None:
        return self.document.table_cell(self.table, row, column).block

    def at(self, row: int, column: int) -> tuple[float, float]:
        grid = self.document.table_grid(self.table)
        x, y = grid.columns[column : column + 2], grid.rows[row : row + 2]
        return sum(x) / 2, sum(y) / 2

    def shift_click(self, world: tuple[float, float]) -> None:
        self.click(world, SHIFT)

    def write(self, *texts: tuple[int, int, str]) -> None:
        self.edit(lambda d: d.set_table_cells(self.table, texts))


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Furnished]:
    yield Furnished(qtbot)
    set_language("en")


# The formulas in the user's language


@pytest.mark.parametrize(
    ("kept", "shown"),
    [
        ('=BLOCK("Door")', '=BLOQUE("Door")'),
        ('=BLOCK.DATA(A3,"Type")', '=BLOQUE.DATO(A3,"Tipo")'),
        ('=BLOCK.DATA(BLOCK("Type"),"Code")', '=BLOQUE.DATO(BLOQUE("Type"),"Código")'),
        ('=BLOCK.DATA("a;(""b",  "Cost" )*2', '=BLOQUE.DATO("a;(""b",  "Costo" )*2'),
        (
            '=IF(BLOCK.COUNT(A3)>1,BLOCK.DATA(A3,"Name"),"Name")',
            '=SI(BLOQUE.CANT(A3)>1,BLOQUE.DATO(A3,"Nombre"),"Name")',
        ),
        # What is worked out, or is of another function, is not a datum's name.
        ('=BLOCK.DATA("Type","Co"&"de")', '=BLOQUE.DATO("Type","Co"&"de")'),
        ('=BLOCK.DATA(A3,"Type"&B3)', '=BLOQUE.DATO(A3,"Type"&B3)'),
        ('=BLOCK.DATA(A3,B3&"Type")', '=BLOQUE.DATO(A3,B3&"Type")'),
        ('=BLOCK.DATA(A3,"Weight")', '=BLOQUE.DATO(A3,"Weight")'),
        ('=BLOCK.DATA(IF(A3,"Type"),"Type")', '=BLOQUE.DATO(SI(A3,"Type"),"Tipo")'),
        ('=BLOCK.DATA({1,"Type"},"Type")', '=BLOQUE.DATO({1,"Type"},"Tipo")'),
        (
            '=BLOCK.DATA(A3,"Name")&BLOCK.DATA(A3,"Supplier")',
            '=BLOQUE.DATO(A3,"Nombre")&BLOQUE.DATO(A3,"Proveedor")',
        ),
        ('BLOCK.DATA(A3,"Type")', 'BLOCK.DATA(A3,"Type")'),
    ],
)
def test_the_data_are_named_in_the_user_s_language(kept: str, shown: str) -> None:
    set_language("es")
    assert in_language(kept) == shown
    assert in_english(shown) == kept
    set_language("en")
    assert in_language(kept) == kept == in_english(kept)


def test_a_datum_may_be_written_in_any_way() -> None:
    set_language("es")
    for written in ("codigo", " CÓDIGO ", "Code"):
        gives = in_english(f'=bloque.dato(A3;"{written}")')
        assert gives.lower() == '=block.data(a3;"code")', written
    assert in_english('=block.data(A3,"Tipo")') == '=block.data(A3,"Type")'
    assert in_english('=BLOQUE.DATO(A3;"Tipo') == '=BLOCK.DATA(A3;"Type")'
    set_language("en")


def test_every_datum_is_one_the_core_knows(table: Furnished) -> None:
    data = CadBlockData(
        code="S1",
        type="Chair",
        category="Furniture",
        subcategory="Seats",
        model="Mo",
        cost="12.5",
        currency="USD",
    )
    table.edit(lambda d: d.set_block_data("SILLA", data))
    known = {
        **{"Name": "SILLA", "Code": "S1", "Type": "Chair", "Category": "Furniture"},
        **{"Subcategory": "Seats", "Model": "Mo", "Material": "", "Supplier": "", "Cost": "12.50"},
    }
    assert [*datum_words()] == [*known]
    for language in ("en", "es"):
        table.window.change_language(language)
        for word, gives in known.items():
            for said in (word, tr(word)):
                # Joined from two, the interface does not change it.
                table.write((2, 0, f'=BLOCK.DATA("silla","{said[:2]}"&"{said[2:]}")'))
                cell = table.document.table_cell(table.table, 2, 0)
                assert cell.shown == gives, (language, said)


def test_their_examples_are_of_a_block_of_the_window(table: Furnished) -> None:
    [functions] = [group for name, group in words.library().items() if name == "blocks"]
    cells, blocks = words.example_cells(), words.example_blocks()
    gives = [table.document.work_out(f"={each.example}", cells, blocks) for each in functions]
    assert gives == ["Door-100", "Door", "4"]
    # Not those of the drawing.
    assert table.document.work_out('=BLOCK("SILLA")', cells, blocks) == "####"
    assert table.document.work_out('=BLOCK("Door-100")', cells) == "####"


# Block in Cell


def test_the_block_of_a_cell_is_chosen_seeing_it(table: Furnished) -> None:
    before, steps = table.says(), len(table.steps)
    row, other = table.high(2), table.high(3)
    table.click(B3)
    table.ui.row_blocks = [(["MESA", "SILLA"], True)]
    table.run("block_in_cell")
    assert table.ui.cell_blocks == [None] and table.ui.row_answers == ["", ""]
    assert table.text(2, 1) == '=BLOCK("SILLA")' and table.block(2, 1) == "SILLA"
    assert table.steps[steps:] == ["TABLEDIT"], "one step, whatever was tried"
    assert "Block SILLA in the cell." in table.said
    # High enough to see it, and the others as they were.
    assert (
        row
        < table.high(2)
        == pytest.approx(14 / 4.5 * table.document.table_cell(table.table, 2, 1).height)
    )
    assert table.high(3) == other
    assert "block_in_cell" in table.pressed()
    assert table.cells.cell == (2, 1), "it is still selected"
    # Another, or the same: from the one there is.
    table.ui.row_blocks = [(["MESA", "SILLA"], True), (["MESA"], False), (["MESA"], True)]
    table.run("block_in_cell")
    assert table.ui.cell_blocks[-1] == "SILLA" and len(table.steps) == steps + 1
    table.run("block_in_cell")
    assert table.block(2, 1) == "SILLA" and len(table.steps) == steps + 1
    assert not table.document.in_group
    table.run("block_in_cell")
    assert table.block(2, 1) == "MESA" and len(table.steps) == steps + 2
    for _ in range(2):
        table.window.runner.execute("UNDO")
    assert table.says() == before and table.high(2) == row
    table.click(C4)
    assert "block_in_cell" not in table.pressed()


def test_delete_takes_the_block_away(table: Furnished, tmp_path: Path) -> None:
    table.write((2, 0, '=BLOCK("SILLA")'))
    # Without our formula it is as AutoCAD puts it.
    path = tmp_path / "blocks.dxf"
    table.document.save(path)
    text = path.read_text(encoding="utf-8")
    assert "ARQSTUDIOCAD_FORMULA" in text
    path.write_text(text.replace("ARQSTUDIOCAD_FORMULA", "ANOTHER_PROGRAM"), encoding="utf-8")
    table.click(A3)
    table.key(Key.Key_Delete)
    assert table.block(2, 0) is None and table.text(2, 0) == ""
    table.show(table.window.session.open_document(path))
    table.view.zoom_extents()
    assert table.block(2, 0) == "SILLA" and table.text(2, 0) == ""
    # Its data are asked for as those of one of ours.
    table.click(B3)
    table.run("data_name")
    assert table.document.table_cell(table.table, 2, 1).shown == "SILLA"
    # Opened and left, it stays.
    table.double_click(A3)
    table.key(Key.Key_Return)
    assert table.block(2, 0) == "SILLA"
    table.click(A3)
    table.key(Key.Key_Delete)
    assert table.block(2, 0) is None


def test_a_row_high_enough_stays_and_so_do_those_of_a_merged_cell(table: Furnished) -> None:
    table.edit(lambda d: d.set_table_sizes(table.table, rows=[(2, 40.0)]))
    table.click(A3)
    table.ui.row_blocks = [(["MESA"], True)]
    table.run("block_in_cell")
    assert table.high(2) == pytest.approx(40)
    table.edit(lambda d: d.set_table_sizes(table.table, rows=[(2, 9.0)]))
    low = table.high(2)
    table.edit(lambda d: d.merge_table_cells(table.table, (2, 1, 3, 1), "all"))
    table.click(B3)
    table.ui.row_blocks = [(["SILLA"], True)]
    table.run("block_in_cell")
    assert table.block(2, 1) == "SILLA" and table.high(2) == low


def test_what_cannot_be_done_is_said(table: Furnished, monkeypatch: pytest.MonkeyPatch) -> None:
    table.run("block_in_cell")  # with no cell, nothing
    table.run("data_type")
    table.window.table_tools._configure()
    table.write((2, 1, '=BLOCK("MESA")'))
    table.click(A3)
    table.ui.row_blocks = [([], False)]
    with monkeypatch.context() as patch:
        patch.setattr(table.cells, "available", lambda: False)
        table.run("block_in_cell")
        table.run("data_type")
    assert table.ui.row_blocks and table.text(2, 0) == "1", "a command is running"
    table.write((2, 1, "2"))
    # The core's reason stays in the window, with no step.
    refused = CadError("no")

    def fail(*_given: object) -> None:
        raise refused

    steps = len(table.steps)
    table.ui.row_blocks = [(["MESA"], True)]
    with monkeypatch.context() as patch:
        patch.setattr(CadDocument, "set_table_cells", fail)
        table.run("block_in_cell")
    assert table.ui.row_answers == ["Error: no"]
    assert table.says()[2] == "1 2 3" and len(table.steps) == steps
    assert not table.document.in_group
    layer = table.document.current_layer.id
    table.edit(lambda d: d.set_layer_locked(layer, True))
    table.run("block_in_cell")
    assert table.said == "This table is on a locked layer."
    assert "block_in_cell" not in table.pressed(), "its click does not press it"


def test_an_error_in_the_choice_leaves_no_group(
    table: Furnished, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_given: object, **_named: object) -> bool:
        raise RuntimeError("no window")

    monkeypatch.setattr(table.ui, "choose_row_block", fail)
    table.click(A3)
    with contextlib.suppress(RuntimeError):
        table.run("block_in_cell")
    assert not table.document.in_group and table.says()[2] == "1 2 3"


def test_one_tried_and_left_leaves_nothing(table: Furnished) -> None:
    table.click(A3)
    table.ui.row_blocks = [(["MESA"], True), (["SILLA", "MESA"], True)]
    table.run("block_in_cell")
    table.edit(lambda d: d.set_table_sizes(table.table, rows=[(2, 10.0)]))
    low, steps = table.high(2), len(table.steps)
    table.window.runner.context.message("before")
    table.run("block_in_cell")
    assert (table.high(2), len(table.steps), table.said) == (low, steps, "before")


def test_a_locked_cell_says_so(table: Furnished) -> None:
    table.edit(lambda d: d.lock_table_cells(table.table, (2, 0, 2, 0), True, False))
    table.click(A3)
    table.run("block_in_cell")
    assert table.said == cell_hold_message("locked") and table.ui.cell_blocks == []


def test_what_was_being_written_is_written_first(table: Furnished) -> None:
    table.click(B3)
    table.type("new")
    table.ui.row_blocks = [([], False)]
    table.run("block_in_cell")
    assert table.text(2, 1) == "new" and not table.cells.writing


def test_the_window_is_of_the_cell(qtbot: QtBot, table: Furnished) -> None:
    for was in (None, "SILLA"):
        dialog = ChooseBlockDialog(table.document, was, (), lambda name: "", cell=True)
        qtbot.addWidget(dialog)
        assert dialog.windowTitle() == "The cell's block" and dialog.now == was


# The data of the row's block


def test_the_data_are_of_the_nearest_block_of_each_row(table: Furnished) -> None:
    table.write((2, 0, '=BLOCK("SILLA")'), (3, 2, '=BLOCK("MESA")'))
    steps = len(table.steps)
    table.click(B3)
    table.shift_click(table.at(3, 1))
    table.run("data_name")
    assert [table.text(row, 1) for row in (2, 3)] == [
        '=BLOCK.DATA(A3,"Name")',
        '=BLOCK.DATA(C4,"Name")',
    ]
    shown = [table.document.table_cell(table.table, row, 1).shown for row in (2, 3)]
    assert shown == ["SILLA", "MESA"] and len(table.steps) == steps + 1
    table.run("data_quantity")
    assert table.text(2, 1) == "=BLOCK.COUNT(A3)"
    assert table.document.table_cell(table.table, 2, 1).shown == "9"
    # Of two as near, the first; and never its own.
    table.write((2, 2, '=BLOCK("MESA")'), (2, 1, '=BLOCK("PUERTA")'))
    table.click(B3)
    table.run("data_code")
    assert table.text(2, 1) == '=BLOCK.DATA(A3,"Code")'
    # The nearest, not the first.
    table.write((2, 1, '=BLOCK("MESA")'))
    table.click(table.at(2, 2))
    table.run("data_name")
    assert table.text(2, 2) == '=BLOCK.DATA(B3,"Name")'
    table.click(B3)
    # A row without one is left as it is.
    table.write((3, 2, "6"), (3, 1, "5"))
    table.shift_click(table.at(3, 1))
    table.run("data_cost")
    assert table.text(2, 1) == '=BLOCK.DATA(A3,"Cost")' and table.text(3, 1) == "5"
    steps = len(table.steps)
    table.click(table.at(3, 0))
    table.run("data_type")
    assert table.said == "Put a block in this row first, with Block in Cell."
    assert len(table.steps) == steps


def test_a_merged_block_is_that_of_all_its_rows(table: Furnished) -> None:
    table.write((2, 0, '=BLOCK("SILLA")'))
    table.edit(lambda d: d.merge_table_cells(table.table, (2, 0, 3, 0), "all"))
    table.click(table.at(2, 1))
    table.shift_click(table.at(3, 1))
    table.run("data_name")
    assert [table.text(row, 1) for row in (2, 3)] == ['=BLOCK.DATA(A3,"Name")'] * 2
    # What it is written in, merged, takes the block of its first row.
    table.edit(lambda d: d.merge_table_cells(table.table, (2, 2, 3, 2), "all"))
    table.write((2, 1, '=BLOCK("MESA")'), (3, 1, '=BLOCK("SOFA")'))
    table.click(table.at(2, 2))
    table.run("data_name")
    assert table.text(2, 2) == '=BLOCK.DATA(B3,"Name")'


def test_each_datum_has_its_item(table: Furnished) -> None:
    set_language("es")
    table.write((2, 0, '=BLOCK("SILLA")'))
    table.click(B3)
    labels = tool_labels()
    for word, said in datum_words().items():
        assert labels[f"table:data_{word.lower()}"] == said
        table.run(f"data_{word.lower()}")
        assert table.text(2, 1) == f'=BLOCK.DATA(A3,"{word}")'


# A table made from the blocks


def test_in_a_table_of_blocks_a_picture_is_its_row_s(qtbot: QtBot) -> None:
    blocks = Blocks(qtbot)
    row = blocks.row("SILLA")
    blocks.click(blocks.middle(row, 2))
    blocks.ui.row_blocks = [(["ROTULO"], True)]
    blocks.window.table_tools.actions["table:block_in_cell"].trigger()
    config = blocks.document.block_table(blocks.table)
    assert config is not None and config.added == ["ROTULO"] and blocks.ui.cell_blocks == []
    blocks.click(blocks.middle(blocks.row("MESA"), 4))
    blocks.window.table_tools.actions["table:block_in_cell"].trigger()
    assert blocks.said.startswith("The table fills that cell")
    blocks.window.table_tools.actions["table:data_type"].trigger()
    assert blocks.said == cell_hold_message("tied")


def test_a_column_added_to_it_takes_the_data(qtbot: QtBot) -> None:
    blocks = Blocks(qtbot)
    blocks.window.session.edit(
        blocks.document, lambda d: d.insert_table_columns(blocks.table, 4, 1, True)
    )
    row = blocks.row("SILLA")
    blocks.click(blocks.middle(row, 5))
    blocks.window.table_tools.actions["table:data_name"].trigger()
    cell = blocks.document.table_cell(blocks.table, row, 5)
    assert cell.text == f'=BLOCK.DATA(C{row + 1},"Name")' and cell.shown == "SILLA"


# In the ribbon and the menu


def test_the_group_and_the_menu_have_them(table: Furnished, qtbot: QtBot) -> None:
    groups = ribbon(table.window).tab_groups("table_editor")
    [group] = [group for group in groups if group.title.text() == "Blocks"]
    assert group.group.commands == ("table:block_in_cell", "menu:table_data", "table:configure")
    [data] = group.group.dropdowns
    assert data.items == (
        *(f"table:data_{word.lower()}" for word in datum_words()),
        "table:data_quantity",
    )
    configure = table.window.table_tools.actions["table:configure"]
    table.click(TITLE)
    assert not configure.isEnabled()
    menu = names(table.window.table_tools.menu())
    assert "block_in_cell" in menu and "configure" not in menu
    blocks = Blocks(qtbot)
    blocks.click(blocks.middle(0, 0))
    tools = blocks.window.table_tools
    assert tools.actions["table:configure"].isEnabled()
    asked: list[int] = []
    tools.configure.disconnect()
    tools.configure.connect(asked.append)
    tools.actions["table:configure"].trigger()
    assert asked == [blocks.table] and names(tools.menu())[-1] == "configure"
