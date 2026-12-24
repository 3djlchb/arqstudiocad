"""A table's grips and its rows, and its cells', in the Properties palette
(ADR 0069 D5, delivery 5d)."""

import itertools
from collections.abc import Iterator
from unittest.mock import patch

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtWidgets import QTreeWidgetItem
from pytestqt.qtbot import QtBot
from test_table_editor import A3, B3, C4, Key
from test_table_tools import LETTER_C, Editor

from arqstudiocad.block_tables import template_table
from arqstudiocad.core import CadColor, CadGrip
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import properties_panel, text_dialog
from arqstudiocad.ui.color_picker import ColorPickerDialog
from arqstudiocad.ui.overlay import Overlay, Stroke
from arqstudiocad.ui.property_grid import EDIT_IN_DIALOG, Property
from arqstudiocad.ui.table_editor import Side
from arqstudiocad.ui.table_properties import OF_STYLE, cell_sections


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Editor]:
    yield Editor(qtbot)
    set_language("en")


def pick(table: Editor) -> None:
    """Selects the table itself."""
    table.key(Key.Key_Escape)
    table.window.session.select(table.document, [table.table])


def shown(table: Editor) -> dict[str, dict[str, str]]:
    sections = table.window.properties_panel.grid.sections()
    return {title: dict(rows) for title, rows in sections}


def give(table: Editor, key: str, value: object) -> None:
    table.window.properties_panel.grid.property_edited.emit(key, value)


def sizes(table: Editor) -> tuple[list[float], list[float]]:
    grid = table.document.table_grid(table.table)

    def of(edges: list[float]) -> list[float]:
        return [round(abs(b - a), 6) for a, b in itertools.pairwise(edges)]

    return of(grid.columns), of(grid.rows)


def grip(table: Editor, index: int) -> CadGrip:
    found = [g for g in table.view.grips if g.kind == "TBL" and g.vertex_index == index]
    return found[0]


# The table's grips


def test_a_column_is_stretched_by_its_grip(table: Editor) -> None:
    pick(table)
    kinds = [g.kind for g in table.view.grips]
    assert kinds == ["INS"] + ["TBL"] * (3 + 4 + 1)
    done = len(table.steps)
    table.click(grip(table, 0).point)
    assert table.view.hot == grip(table, 0)
    table.click((70, 10))
    assert sizes(table)[0] == [70.0, 50.0, 50.0]
    assert table.steps[done:] == ["GRIP"]
    assert table.window.session.selection(table.document) == (table.table,)
    # A row, typed; then all of it by its corner.
    table.click(grip(table, 5).point)
    table.window.runner.execute("0,-40")
    assert sizes(table)[1] == [11.0, 9.0, 20.0, 9.0]
    table.click(grip(table, 7).point)
    table.window.runner.execute("340,-98")
    assert sizes(table) == ([140.0, 100.0, 100.0], [22.0, 18.0, 40.0, 18.0])


def test_a_grip_that_leaves_no_column_is_refused_and_asked_again(table: Editor) -> None:
    pick(table)
    table.click(grip(table, 1).point)
    table.click((40, 0))
    assert "The object cannot take that shape." in table.window.command_window.history.toPlainText()
    assert table.window.runner.active == "GRIP"
    table.click((90, 0))
    assert sizes(table)[0] == [50.0, 40.0, 50.0]


def test_a_copy_is_made_with_the_new_size(table: Editor) -> None:
    pick(table)
    before = len(table.document.get_entities())
    table.click(grip(table, 0).point)
    for answer in ("C", "80,0", "X"):
        table.window.runner.execute(answer)
    assert sizes(table)[0] == [50.0, 50.0, 50.0]
    assert len(table.document.get_entities()) == before + 1


def test_the_table_is_seen_as_the_grip_would_leave_it(table: Editor) -> None:
    def lines() -> int:
        out = Overlay()
        table.view._dimension_items(out, (255, 255, 255, 255))
        return len([i for i in out.items if isinstance(i, Stroke)])

    pick(table)
    table.click(grip(table, 0).point)
    table.mouse(QEvent.Type.MouseMove, (80, 5))
    assert lines() == 4 + 5
    table.mouse(QEvent.Type.MouseMove, (-20, 5))
    assert lines() == 0, "there would be no column"


def test_a_double_click_on_a_grip_fits_its_column_or_its_row(table: Editor) -> None:
    table.window.session.edit(
        table.document, lambda d: d.set_table_sizes(table.table, rows=[(2, 30.0)])
    )
    pick(table)
    done = len(table.steps)
    table.double_click(grip(table, 0).point)
    columns, rows = sizes(table)
    assert columns[0] < 12 and columns[1:] == [50.0, 50.0] and rows[2] == 30.0
    assert table.steps[done:] == ["TABLEDIT"]
    assert table.window.runner.active is None and table.view.hot is None
    table.double_click(grip(table, 5).point)
    assert sizes(table) == (columns, [11.0, 9.0, 9.0, 9.0])
    table.double_click(grip(table, 7).point)
    assert max(sizes(table)[0]) < 12


def test_grips_with_no_room_are_not_shown(table: Editor) -> None:
    pick(table)
    assert len(table.view._shown_grips()) == 9
    table.view.zoom(0.02)
    assert [g.kind for g in table.view._shown_grips()] == ["INS"]


def test_a_table_on_a_locked_layer_has_no_grips(table: Editor) -> None:
    layer = table.document.get_layers()[0].id
    pick(table)
    table.window.session.edit(table.document, lambda d: d.set_layer_locked(layer, True))
    assert table.view.grips == ()


# The cells' grips


def middle(table: Editor, side: Side) -> QPointF:
    x, y = {name: at for name, at in table.cells._grips()}[side]
    return QPointF(x, y)


def pull(table: Editor, side: Side, world: tuple[float, float]) -> None:
    """Drags a grip of the cells selected."""
    start, end = middle(table, side), table.view.screen_point(world)
    assert table.cells.press(start, None)
    table.cells.drag(end)
    table.cells.release()


def test_the_cells_grips_change_their_columns_and_their_rows(table: Editor) -> None:
    table.click(B3)
    done = len(table.steps)
    pull(table, "columns", (130, -24))
    assert sizes(table)[0] == pytest.approx([50.0, 80.0, 50.0], abs=0.5)
    pull(table, "rows", (75, -40))
    assert sizes(table)[1] == pytest.approx([11.0, 9.0, 20.0, 9.0], abs=0.5)
    assert len(table.steps) == done + 2
    # Several, in the proportion they have.
    table.key(Key.Key_Escape)
    table.drag(A3, B3)
    pull(table, "columns", (260, -24))
    assert sizes(table)[0] == pytest.approx([100.0, 160.0, 50.0], abs=1.0)
    assert table.cells.cells == (2, 0, 2, 1)


def test_a_cell_s_grip_past_its_other_side_leaves_it_very_narrow(table: Editor) -> None:
    table.click(B3)
    pull(table, "columns", (-200, -24))
    assert 0 < sizes(table)[0][1] < 1


def test_a_cell_s_grip_only_pressed_changes_nothing(table: Editor) -> None:
    table.click(B3)
    at, done = middle(table, "columns"), len(table.steps)
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        table.mouse(kind, B3, shift=_from(table, at))
    assert table.cells.press(at, None)
    table.cells.release()
    assert table.cells.cells == (2, 1, 2, 1) and len(table.steps) == done
    # Twice, it fits them.
    table.mouse(QEvent.Type.MouseButtonDblClick, B3, shift=_from(table, at))
    assert sizes(table)[0][1] < 12
    assert not table.cells.writing


def _from(table: Editor, at: QPointF) -> tuple[float, float]:
    base = table.view.screen_point(B3)
    return at.x() - base.x(), at.y() - base.y()


def test_a_small_cell_has_no_grips(table: Editor) -> None:
    table.click(B3)
    assert [side for side, _ in table.cells._grips()] == ["columns", "rows"]
    table.view.zoom(0.1)
    assert table.cells._grips() == []


# The table's properties


def test_the_table_s_section_says_its_style_and_its_sizes(table: Editor) -> None:
    pick(table)
    assert shown(table)["Table"] == {
        "Table style": "Standard",
        "Rows": "4",
        "Columns": "3",
        "Table width": "150.0000",
        "Table height": "38.0000",
    }
    assert not {"Rows", "Columns"} & set(shown(table)["General"])
    give(table, "table.width", "300")
    give(table, "table.height", "76")
    assert sizes(table) == ([100.0] * 3, [22.0, 18.0, 18.0, 18.0])
    assert table.steps[-1] == "PROPERTIES"
    give(table, "table.width", "wide")
    assert table.said == "Error: wide is not a number."
    give(table, "table.width", "0")
    assert table.said == "Rows and columns need a size greater than 0."
    assert shown(table)["Table"]["Table width"] == "300.0000"


def test_rows_and_columns_are_added_and_only_the_empty_ones_taken_out(table: Editor) -> None:
    pick(table)
    done = len(table.steps)
    give(table, "table.rows", "6")
    give(table, "table.columns", "4")
    assert [len(each) for each in sizes(table)] == [4, 6]
    assert len(table.steps) == done + 2
    give(table, "table.rows", "4")
    give(table, "table.columns", "3")
    assert [len(each) for each in sizes(table)] == [3, 4]
    give(table, "table.rows", "3")
    assert table.said == "The last rows are not empty: delete them with Delete Rows."
    give(table, "table.columns", "2")
    assert table.said == "The last columns are not empty: delete them with Delete Columns."
    give(table, "table.rows", "0")
    assert table.said == "The table needs at least one row."
    give(table, "table.rows", "2.5")
    assert table.said == "Error: 2.5 is not a number."
    assert len(table.steps) == done + 4


def test_several_tables_change_together(table: Editor) -> None:
    other, changes = table.document.add_table((400, 0), 2, 50.0, 2)
    table.window.session.report(table.document, changes)
    table.window.session.select(table.document, [table.table, other])
    now = shown(table)["Table"]
    assert (now["Rows"], now["Columns"], now["Table width"]) == ("4", "*Varies*", "*Varies*")
    done = len(table.steps)
    give(table, "table.width", "200")
    widths = [table.document.table_grid(id).columns[-1] for id in (table.table, other)]
    assert widths == pytest.approx([200.0, 200.0]) and len(table.steps) == done + 1


def test_a_table_of_the_blocks_has_as_many_rows_as_they_say(table: Editor) -> None:
    config = template_table("quantities")
    made, changes = table.document.add_block_table((0, -200), config)
    table.window.session.report(table.document, changes)
    table.window.session.select(table.document, [made])
    grid = table.window.properties_panel.grid
    rows = {
        item.text(0): bool(item.flags() & Qt.ItemFlag.ItemIsEditable)
        for top in range(grid.tree.topLevelItemCount())
        for item in _children(grid.tree.topLevelItem(top))
    }
    assert (rows["Rows"], rows["Columns"], rows["Table width"]) == (False, False, True)


def _children(top: QTreeWidgetItem | None) -> list[QTreeWidgetItem]:
    children = [] if top is None else [top.child(i) for i in range(top.childCount())]
    return [child for child in children if child is not None]


# The cells' properties


def test_the_palette_follows_the_cells_selected(table: Editor) -> None:
    panel = table.window.properties_panel
    table.click(B3)
    assert panel.grid.caption.text() == "Cell B3"
    assert shown(table) == {
        "Cell": {
            "Cell style": "By row/column",
            "Cell width": "50.0000",
            "Cell height": "9.0000",
            "Alignment": "Top center",
            "Background fill": "No fill",
            "Horizontal cell margin": "1.5000",
            "Vertical cell margin": "1.5000",
            "Cell locking": "Unlocked",
        },
        "Content": {
            "Contents": "2",
            "Text style": "Standard",
            "Text height": "4.5000",
            "Text color": "ByBlock",
            "Text rotation": "0°",
        },
    }
    table.drag(B3, C4)
    assert panel.grid.caption.text() == "Cells B3:C4"
    assert "Contents" not in shown(table)["Content"]
    table.click(LETTER_C[0], shift=LETTER_C[1])
    assert shown(table)["Cell"]["Cell height"] == "*Varies*"
    table.key(Key.Key_Escape)
    assert "Cell" not in shown(table), "the drawing's, once the table is left"
    # Undone while it is selected, it is told.
    table.click(B3)
    table.run("right")
    assert shown(table)["Cell"]["Alignment"] == "Top right"
    table.window.runner.execute("UNDO")
    assert shown(table)["Cell"]["Alignment"] == "Top center"


@pytest.mark.parametrize(
    ("key", "value", "section", "name", "says"),
    [
        ("kind", 1, "Cell", "Cell style", "Title"),
        ("width", "70", "Cell", "Cell width", "70.0000"),
        ("height", "20", "Cell", "Cell height", "20.0000"),
        ("alignment", 6, "Cell", "Alignment", "Middle right"),
        ("fill", CadColor.from_index(3), "Cell", "Background fill", "Green"),
        ("margin_across", "2", "Cell", "Horizontal cell margin", "2.0000"),
        ("margin_up", "0", "Cell", "Vertical cell margin", "0.0000"),
        ("locks", (False, True), "Cell", "Cell locking", "Format locked"),
        ("text_style", "Notes", "Content", "Text style", "Notes"),
        ("text_height", "6", "Content", "Text height", "6.0000"),
        ("text_color", CadColor.from_index(1), "Content", "Text color", "Red"),
        ("rotation", 3, "Content", "Text rotation", "270°"),
    ],
)
def test_a_property_is_given_to_all_the_cells_selected(
    table: Editor, key: str, value: object, section: str, name: str, says: str
) -> None:
    table.window.session.edit(table.document, lambda d: d.create_text_style("Notes"))
    table.drag(B3, C4)
    before = shown(table)
    done = len(table.steps)
    give(table, f"cell.{key}", value)
    after = shown(table)
    assert after[section][name] == says != before[section][name]
    assert len(table.steps) == done + 1
    assert table.cells.cells == (2, 1, 3, 2)
    table.click(A3)
    if key != "height":  # its row's
        assert shown(table)[section][name] == before[section][name], "no other cell"


def test_a_property_goes_back_to_the_table_style(table: Editor) -> None:
    table.window.session.edit(table.document, lambda d: d.create_text_style("Notes"))
    table.click(B3)
    before = shown(table)
    for key, value in (
        ("fill", CadColor.from_index(3)),
        ("text_color", CadColor.from_index(1)),
        ("text_style", "Notes"),
    ):
        give(table, f"cell.{key}", value)
    assert shown(table) != before
    for key in ("fill", "text_color", "text_style"):
        give(table, f"cell.{key}", OF_STYLE)
    assert shown(table) == before


def test_what_is_typed_wrong_or_locked_is_said(table: Editor) -> None:
    table.click(B3)
    done = len(table.steps)
    give(table, "cell.margin_up", "wide")
    assert table.said == "Error: wide is not a number."
    give(table, "cell.margin_up", "-1")
    assert table.said.startswith("Error: ")
    assert shown(table)["Cell"]["Vertical cell margin"] == "1.5000"
    assert len(table.steps) == done
    give(table, "cell.locks", (True, True))
    give(table, "cell.rotation", 1)
    assert table.said == "The format of one of the cells is locked."
    assert shown(table)["Content"]["Text rotation"] == "0°"
    layer = table.document.get_layers()[0].id
    table.window.session.edit(table.document, lambda d: d.set_layer_locked(layer, True))
    grid = table.window.properties_panel.grid
    with patch.object(grid, "show_sections", wraps=grid.show_sections) as again:
        give(table, "cell.contents", "x")
    assert table.said == "This table is on a locked layer."
    assert again.called, "what was typed is taken back"


def test_a_cell_s_contents_are_written_from_the_palette(
    table: Editor, monkeypatch: pytest.MonkeyPatch
) -> None:
    table.click(B3)
    give(table, "cell.contents", "Door")
    assert table.says()[2] == "1 Door 3"
    table.window.session.edit(
        table.document, lambda d: d.set_table_cells(table.table, [(2, 1, "one\ntwo")])
    )
    assert shown(table)["Content"]["Contents"] == "one ¶ two"
    tools = table.window.table_tools
    (contents, *_) = cell_sections(table.document, tools, lambda color: [])[1].rows
    assert isinstance(contents, Property) and contents.dialog
    asked: list[str] = []

    def answer(parent: object, title: str, text: str = "") -> str:
        asked.append(text)
        return "three\nfour"

    monkeypatch.setattr(text_dialog, "ask_text", answer)
    give(table, "cell.contents", EDIT_IN_DIALOG)
    assert asked == ["one\ntwo"]
    assert table.document.table_cell(table.table, 2, 1).text == "three\nfour"


def test_more_colors_opens_the_picker_with_the_cell_s(table: Editor) -> None:
    table.click(B3)
    blue = CadColor.from_index(5)
    give(table, "cell.fill", blue)
    seen: list[CadColor | None] = []

    class Picker:
        DialogCode = ColorPickerDialog.DialogCode

        def __init__(self, current: CadColor | None, document: object, parent: object) -> None:
            assert document is not None
            seen.append(current)

        def exec(self) -> object:
            return self.DialogCode.Accepted if len(seen) == 1 else self.DialogCode.Rejected

        def selected_color(self) -> CadColor:
            return CadColor.from_index(2)

    with patch.object(properties_panel, "ColorPickerDialog", Picker):
        give(table, "cell.fill", properties_panel._PICK_COLOR)
        assert shown(table)["Cell"]["Background fill"] == "Yellow"
        give(table, "cell.fill", properties_panel._PICK_COLOR)
    assert seen == [blue, CadColor.from_index(2)]
    assert shown(table)["Cell"]["Background fill"] == "Yellow"


def test_the_cells_of_another_drawing_are_not_shown(table: Editor) -> None:
    table.click(B3)
    tools, cells = table.window.table_tools, table.cells
    table.window.session.new_document()
    assert "Cell" not in shown(table)
    # Not even before the tools know the drawing is another.
    cells.select(table.table, 2, 1)
    with patch.object(tools, "_cells", cells):
        assert tools.cells is cells and cells.cells is not None
        assert table.window.properties_panel._cells() is None


def test_the_names_are_translated(table: Editor) -> None:
    table.window.change_language("es")
    table.click(B3)
    assert shown(table)["Celda"]["Bloqueo de celda"] == "Desbloqueada"
    give(table, "cell.kind", 2)
    assert shown(table)["Celda"]["Estilo de celda"] == "Encabezado"
