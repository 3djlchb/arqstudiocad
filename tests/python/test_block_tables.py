"""Tables made from the drawing's blocks (ADR 0069 D9, delivery 4b): the
same groups, numbers and amounts as the Budget panel, the templates of the
Insert Table dialog with their preview, TABLE placing one, the table
following the blocks with undo, and a double click opening the block's data
or saying where the cell comes from."""

from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLineEdit
from pytestqt.qtbot import QtBot
from test_budget_panel import furnish
from test_commands import Harness, harness
from test_insert_table_dialog import START, opened, said, two_styles
from test_point_input import mouse
from test_table_editor import Key, Sheet
from ui_fakes import QuietUi

from arqstudiocad import block_tables
from arqstudiocad.block_tables import DATA, TEMPLATES, WIDTHS, template_table, tied_message
from arqstudiocad.budget import Budget, BudgetRow, budget_of
from arqstudiocad.core import CadApplication, CadBlockData, CadBlockTable, CadDocument, CadError
from arqstudiocad.events import CommandFinished
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.block_data_dialog import BlockDataDialog, edit_block_data, text_of
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.ui.table_editor import cell_hold_message
from arqstudiocad.ui.table_preview import MARGIN


@pytest.fixture
def spanish() -> Iterator[None]:
    set_language("es")
    yield
    set_language("en")


def furnished() -> CadDocument:
    document = CadApplication().create_document("a")
    furnish(document)
    return document


def rows_of(document: CadDocument, table: int) -> list[list[str]]:
    """What the table's cells say, a line for each row; a block's is empty,
    and so is one merged with the one before."""
    grid = document.table_grid(table)
    said = [
        [document.table_cell(table, row, column).text for column in range(len(grid.columns) - 1)]
        for row in range(len(grid.rows) - 1)
    ]
    for top, left, _bottom, right in grid.merged:
        said[top][left + 1 : right + 1] = [""] * (right - left)
    return said


def panel_lines(budget: Budget) -> list[list[str]]:
    """What the Budget panel shows, as the table's cells: number, item, the
    picture's own, code, type, model, material, supplier, unit, quantity,
    cost and amount."""
    register = budget.register
    assert register is not None
    lines, count = [], 0

    def heading(number: str, name: str) -> None:
        lines.append(["", number, name, *[""] * 9])

    def rows(found: list[BudgetRow]) -> None:
        nonlocal count
        for row in found:
            count += 1
            cost = amount = ""
            if row.cost is not None:
                assert row.amount is not None and row.currency is not None
                cost = register.cost_text(row.cost, row.currency)
                amount = register.cost_text(row.amount, row.currency)
            lines.append(
                [
                    *(str(count), row.number, "", row.code, row.item, row.model),
                    *(row.material, row.supplier, "each", str(row.quantity), cost, amount),
                ]
            )

    def sums(name: str, found: dict[str, str]) -> None:
        for code, amount in found.items():
            lines.append([name, *[""] * 10, register.cost_text(amount, code)])

    for group in budget.groups:
        name = group.category or "No category"
        heading(group.number, name)
        for part in group.subgroups:
            inner = part.subcategory or "No subcategory"
            heading(part.number, inner)
            rows(part.rows)
            sums(f"Subtotal {inner}", part.subtotals)
        if not group.subgroups:
            rows(group.rows)
        sums(f"Subtotal {name}", group.subtotals)
    if budget.without_cost:
        heading("", "Without cost")
        rows(budget.without_cost)
    sums("Total", budget.totals)
    return lines


def test_the_budget_s_table_is_the_budget_panel_s() -> None:
    document = furnished()
    # Codes in natural order, subcategories, and ties of every kind.
    for name, code, sub in (
        ("SILLA", "P10", "Seats"),
        ("MESA", "P2", ""),
        ("SOFA", "", "seats"),
    ):
        data = document.block_data(name)
        assert data is not None
        document.set_block_data(
            name,
            CadBlockData(
                code=code,
                category=data.category,
                subcategory=sub,
                type="Thing",
                model="M",
                material=data.material,
                supplier=data.supplier,
                cost=data.cost,
                currency=data.currency,
            ),
        )
    for name, sub in (("Ñandú", "Árbol"), ("arbol", "arbol"), ("Zorro", "Zinc"), ("P10", "")):
        line, _ = document.add_line((0, 50), (1, 50))
        document.create_block(name, (0, 50), [line])
        cost = str(Decimal("0.35") * len(name))
        document.set_block_data(
            name,
            CadBlockData(category="élite", subcategory=sub, type=name, cost=cost, currency="USD"),
        )
    table, _ = document.add_block_table((100, 0), template_table("budget"))
    found = rows_of(document, table)
    assert found[0] == ["Budget", *[""] * 11]
    assert found[1][:2] == ["Serial", "No."]
    expected = panel_lines(budget_of(document))
    assert found[2:] == expected
    assert len(expected) > 20
    # The table's own pictures are no references to the blocks.
    assert panel_lines(budget_of(document)) == expected


def test_the_core_gives_back_how_a_table_is_made() -> None:
    document = furnished()
    config = CadBlockTable(
        "Doors",
        [("name", "Name", 10.0), ("text1", "Notes", 5.0)],
        grouping="supplier",
        order="hand",
        blocks=["SOFA"],
        costless="out",
        hidden=["MESA"],
        turn=5,
        labels={"no_supplier": "Nobody's"},
    )
    assert config.turn == 1, "in quarters"
    table, changes = document.add_block_table((0, 0), config)
    assert changes.created == (table,)
    assert document.block_table(table) == config
    assert [row[0] for row in rows_of(document, table)][:4] == [
        "Doors",
        "Name",
        "Muebles SA",
        "SILLA",
    ]
    assert document.tied_cell(table, 3, 0) == ("SILLA", "name")
    assert document.tied_cell(table, 2, 0) == (None, "name")
    assert document.tied_cell(table, 3, 1) is None, "the user's"
    assert document.table_cell(table, 3, 0).hold == "tied"
    document.set_block_table(table, template_table("legend"))
    assert rows_of(document, table)[1] == ["Symbol", "Description"]
    plain, _ = document.add_table((500, 0), 2, 30.0, 1)
    assert document.block_table(plain) is None
    assert document.tied_cell(plain, 0, 0) is None
    with pytest.raises(CadError, match="does not follow"):
        document.set_block_table(plain, config)
    for wrong in (
        {"grouping": "color"},
        {"order": "size"},
        {"costless": "maybe"},
        {"columns": [("weight", "Weight", 1.0)]},
    ):
        given = {"title": "", "columns": [("name", "", 1.0)], **wrong}
        with pytest.raises(ValueError, match="named"):
            CadBlockTable(**given)  # type: ignore[arg-type]


def test_every_template_makes_its_table(spanish: None) -> None:
    document = furnished()
    heads, kept = {}, {}
    for template in TEMPLATES:
        table, _ = document.add_block_table((0, 0), template_table(template))
        rows = rows_of(document, table)
        heads[rows[0][0]] = rows[1]
        kept[template] = rows[2:]
    assert list(heads) == ["Presupuesto", "Simbolog\u00eda", "Cuadro de cantidades"]
    assert heads["Presupuesto"] == [
        "N.\u00ba",
        "\u00cdtem",
        "Bloque",
        "C\u00f3digo",
        "Partida",
        "Modelo",
        "Material",
        "Proveedor",
        "Und.",
        "Cant.",
        "P. unit.",
        "Parcial",
    ]
    assert heads["Simbolog\u00eda"] == ["S\u00edmbolo", "Descripci\u00f3n"]
    assert len(heads["Cuadro de cantidades"]) == 8
    # A legend has the blocks and nothing else: no groups, sums or total.
    assert len(kept["legend"]) == len(document.block_quantities)
    assert set(DATA) <= {*WIDTHS, "category", "subcategory"}
    # Its words are kept: they do not change with the language.
    set_language("en")
    document.insert_block("SOFA", (0, 0))
    [table] = [e.id for e in document.get_entities() if e.kind == "ACAD_TABLE"][:1]
    assert rows_of(document, table)[-1][0] == "Total"
    assert "Sin costo" in [row[2] for row in rows_of(document, table)]


# The dialog.


def test_from_the_blocks_has_its_templates_and_uses_no_size(qtbot: QtBot) -> None:
    dialog = opened(qtbot, document=furnished())
    assert dialog.empty.isChecked() and not dialog.template.isVisible()
    dialog.from_blocks.setChecked(True)
    assert dialog.template.isVisible()
    assert [dialog.template.itemText(k) for k in range(3)] == ["Budget", "Legend", "Quantities"]
    boxes = (dialog.insertion_box, dialog.sizes_box, dialog.kinds_box)
    assert not any(box.isEnabled() for box in boxes)
    assert said(dialog)[:3] == ["Budget", "Serial", "No."]
    assert "Subtotal Mobiliario" in said(dialog)
    assert dialog.note.text().startswith("7 blocks. Size: 414 \u00d7 ")
    assert dialog.preview.pictures
    scale, corner = dialog.preview.placed()
    assert scale * 414 == pytest.approx(dialog.preview.width() - 2 * MARGIN)
    assert corner.y() == MARGIN, "from its top, when not all of it is seen"
    dialog.template.setCurrentIndex(1)
    dialog.template.activated.emit(1)
    assert said(dialog)[:3] == ["Legend", "Symbol", "Description"]
    dialog.columns.field.lineEdit().setText("none")
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted.value
    assert dialog.state() == replace(START, from_blocks=True, template="legend")
    dialog.empty.setChecked(True)
    assert all(box.isEnabled() for box in boxes)
    assert dialog.preview.pictures == [] and "Data" in said(dialog)


def test_it_opens_as_it_was_and_says_when_there_are_no_blocks(qtbot: QtBot) -> None:
    state = replace(START, from_blocks=True, template="quantities")
    dialog = opened(qtbot, state)
    assert dialog.from_blocks.isChecked()
    assert dialog.template.currentText() == "Quantities"
    assert dialog.note.text() == "No block is placed in model space yet."
    assert dialog.state() == state


def test_a_table_higher_than_the_preview_is_seen_from_its_top(qtbot: QtBot) -> None:
    document = furnished()
    for k in range(20):
        line, _ = document.add_line((0, k), (1, k))
        document.create_block(f"B{k}", (0, k), [line])
    dialog = opened(qtbot, replace(START, from_blocks=True), document)
    scale, corner = dialog.preview.placed()
    assert scale * 414 == pytest.approx(dialog.preview.width() - 2 * MARGIN), "still read"
    assert corner.y() == MARGIN
    assert "B19" in said(dialog)


def test_a_long_text_is_wrapped_in_the_preview(qtbot: QtBot) -> None:
    document = furnished()
    data = CadBlockData(type="A chair with a very long description of what it is")
    document.set_block_data("SILLA", data)
    dialog = opened(qtbot, replace(START, from_blocks=True), document)
    lines = [line for line in said(dialog) if line and line in data.type]
    assert len(lines) > 1 and " ".join(lines) == data.type


def test_nothing_is_cut_in_spanish(qtbot: QtBot, spanish: None) -> None:
    dialog = opened(qtbot, replace(START, from_blocks=True), furnished())
    QApplication.processEvents()
    assert dialog.from_blocks.text() == "Desde los bloques"
    for widget in (dialog.empty, dialog.from_blocks, dialog.template_label):
        assert widget.width() >= widget.sizeHint().width(), widget.text()


# TABLE.


def with_blocks(**answer: object) -> tuple[Harness, CadDocument, QuietUi]:
    ui = QuietUi(table_dialog=[{"from_blocks": True, **answer}, None])
    h = harness(ui)
    h.session.new_document()
    document = h.session.active
    assert document is not None
    furnish(document)
    return h, document, ui


def test_table_places_one_that_follows_the_blocks() -> None:
    h, document, ui = with_blocks(template="legend")
    steps = len(list(document.undo_history))
    h.run("TABLE")
    assert h.prompts()[-1] == "Specify insertion point:"
    h.run("100,200", "", "")
    assert h.of(CommandFinished)[-1].name == "TABLE"
    assert len(list(document.undo_history)) == steps + 1
    [table] = [e for e in document.get_entities() if e.kind == "ACAD_TABLE"]
    assert table.bounds is not None
    assert table.bounds.min[0] == pytest.approx(100) and table.bounds.max[1] == pytest.approx(200)
    assert ui.cells_written == [], "its title is not opened"
    before = rows_of(document, table.id)
    assert [row[1] for row in before[2:]].count("PUERTA") == 1
    # Without its last reference the block goes out; undone, it is back.
    doors = [e.id for e in document.get_entities() if dict(e.details).get("Block name") == "PUERTA"]
    changes = document.delete_entities(doors)
    assert table.id in changes.modified
    assert "PUERTA" not in [row[1] for row in rows_of(document, table.id)]
    h.run("UNDO")
    assert rows_of(document, table.id) == before
    h.run("TABLE")
    assert (ui.table_shown[-1].from_blocks, ui.table_shown[-1].template) == (True, "legend")


def test_it_is_scaled_and_turned_and_goes_on_following_them() -> None:
    h, document, _ui = with_blocks(template="legend")
    h.run("TABLE", "100,200", "2", "90")
    [table] = [e for e in document.get_entities() if e.kind == "ACAD_TABLE"]
    assert table.bounds is not None
    assert table.bounds.min == pytest.approx((100, 200))
    before = rows_of(document, table.id)
    assert "PUERTA" in [row[1] for row in before]
    size = table.bounds.max[1] - table.bounds.min[1]
    doors = [e.id for e in document.get_entities() if dict(e.details).get("Block name") == "PUERTA"]
    document.delete_entities(doors)
    assert "PUERTA" not in [row[1] for row in rows_of(document, table.id)]
    now = document.get_entity(table.id).bounds
    assert now is not None and now.max[1] - now.min[1] == pytest.approx(size), "as wide as it was"


def test_it_takes_the_table_style_chosen(tmp_path: Path) -> None:
    h, _document, _ui = with_blocks(style="Plain")
    document = h.session.open_document(two_styles(tmp_path))
    furnish(document)
    h.run("TABLE", "0,0", "", "")
    document.add_block_table((0, 0), template_table("budget"), style="Plain")
    document.add_block_table((0, 0), template_table("budget"), style="Standard")
    chosen, plain, standard = (
        document.table_grid(e.id).rows for e in document.get_entities() if e.kind == "ACAD_TABLE"
    )
    assert chosen == plain != standard


def test_a_drawing_without_blocks_is_told() -> None:
    ui = QuietUi(table_dialog=[{"from_blocks": True}])
    h = harness(ui)
    h.session.new_document()
    h.run("TABLE", "0,0")
    assert any("No block is placed in model space yet" in line for line in h.messages())
    assert h.session.active is not None
    [table] = h.session.active.get_entities()
    assert len(h.session.active.table_grid(table.id).rows) == 3


class Blocks(Sheet):
    """A window over the furnished drawing with its budget at (0, 0)."""

    def __init__(self, qtbot: QtBot) -> None:
        super().__init__(qtbot)
        self.document.delete_entities([self.table])
        furnish(self.document)
        self.table, changes = self.document.add_block_table((0, 0), template_table("budget"))
        self.window.session.report(self.document, changes)
        self.view.zoom_extents()

    def middle(self, row: int, column: int) -> tuple[float, float]:
        grid = self.document.table_grid(self.table)
        x, y = grid.columns[column : column + 2], grid.rows[row : row + 2]
        return sum(x) / 2, sum(y) / 2

    def row(self, block: str) -> int:
        rows = range(len(self.document.table_grid(self.table).rows) - 1)
        tied = [self.document.tied_cell(self.table, row, 4) for row in rows]
        return tied.index((block, "type"))


@pytest.fixture
def blocks(qtbot: QtBot) -> Blocks:
    return Blocks(qtbot)


def test_the_viewport_draws_its_lines_following_the_cursor(blocks: Blocks) -> None:
    blocks.ui.table_dialog.append({"from_blocks": True, "template": "legend"})
    blocks.window.runner.execute("TABLE")
    mouse(blocks.view, QEvent.Type.MouseMove, (100.0, 60.0))
    drag, at = blocks.view._dragged, blocks.view._target
    assert drag is not None and drag.table is not None and at is not None
    assert len(drag.table.lines) > 6
    shown = [i.points for i in blocks.view.overlay().items if isinstance(i, Stroke)]
    for x0, y0, x1, y1 in drag.table.lines:
        a = blocks.view.screen_point((at[0] + x0, at[1] - y0))
        b = blocks.view.screen_point((at[0] + x1, at[1] - y1))
        ends = pytest.approx((a.x(), a.y(), b.x(), b.y()))
        assert any(len(line) == 2 and (*line[0], *line[1]) == ends for line in shown)


def test_a_double_click_opens_the_datum_in_the_block(blocks: Blocks) -> None:
    asked: list[tuple[str, str]] = []

    def edit(document: CadDocument, name: str, field: str = "") -> CadBlockData | None:
        asked.append((name, field))
        return CadBlockData(type="Stool", cost="10", currency="USD")

    blocks.ui.edit_block_data = edit  # type: ignore[method-assign]
    row = blocks.row("SILLA")
    blocks.double_click(blocks.middle(row, 11))
    assert asked == [("SILLA", "cost")]
    assert not blocks.cells.writing
    rows = rows_of(blocks.document, blocks.table)
    assert ["Stool", "9", "$ 10.00", "$ 90.00"] in [[r[4], *r[9:]] for r in rows]
    assert blocks.steps[-1] == "BLOCKDATA", "one step, the table's in it"
    blocks.window.runner.execute("UNDO")
    assert "Stool" not in [r[4] for r in rows_of(blocks.document, blocks.table)]


def test_what_is_no_datum_says_where_it_comes_from(blocks: Blocks) -> None:
    row = blocks.row("SILLA")
    for column, field in ((0, "number"), (9, "quantity")):
        blocks.double_click(blocks.middle(row, column))
        assert blocks.said == tied_message("SILLA", field)
        assert not blocks.cells.writing
    blocks.double_click(blocks.middle(2, 2))
    assert blocks.said == tied_message(None, "picture")
    # Nor is it typed over, nor emptied.
    before = rows_of(blocks.document, blocks.table)
    blocks.click(blocks.middle(row, 4))
    blocks.type("x")
    assert blocks.said == cell_hold_message("tied") and not blocks.cells.writing
    blocks.key(Key.Key_Delete)
    assert rows_of(blocks.document, blocks.table) == before
    # The title and the headings are the user's.
    blocks.double_click(blocks.middle(1, 4))
    assert blocks.written() == "Item"
    fields = [*WIDTHS, "name", "category"]
    assert len({tied_message("A", field) for field in fields}) == 4


def test_the_block_s_data_opens_at_the_datum(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    dialog = BlockDataDialog(furnished(), "SILLA")
    qtbot.addWidget(dialog)
    dialog.show()
    for field, editor in (
        ("cost", dialog.cost),
        ("type", dialog.fields.editors["type"]),
        ("material", dialog.fields.editors["material"]),
    ):
        dialog.go_to(field)
        line = editor.lineEdit() if isinstance(editor, QComboBox) else editor
        assert line is not None and line.selectedText() == line.text() != ""
    dialog.go_to("")
    for field in DATA.values():
        dialog.go_to(field)
    seen = []

    def shown(opened: BlockDataDialog) -> int:
        line = opened.fields.editors["material"]
        assert isinstance(line, QLineEdit)
        seen.append(line.selectedText())
        return 0

    monkeypatch.setattr(BlockDataDialog, "exec", shown)
    for field in ("material", ""):
        edit_block_data(furnished(), "SILLA", None, field)
    assert seen == [text_of(dialog.fields.editors["material"]), ""]


@pytest.mark.parametrize("name", ["table.dwg", "table.dxf"])
def test_it_is_live_when_read_again(tmp_path: Path, name: str) -> None:
    document = furnished()
    config = template_table("budget")
    table, _ = document.add_block_table((0, 0), config)
    document.save(tmp_path / name)
    read = CadApplication().open_document(tmp_path / name)
    assert read.block_table(table) == config
    assert rows_of(read, table) == rows_of(document, table)
    read.insert_block("SOFA", (0, 0))
    assert rows_of(read, table)[2:] == panel_lines(budget_of(read))


def test_every_field_has_its_heading() -> None:
    assert all(block_tables.heading(field) for field in WIDTHS)
