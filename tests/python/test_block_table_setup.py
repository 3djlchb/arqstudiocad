"""What Configure Block Table does to a table's configuration (ADR 0069 D9,
delivery 4c): fields put in, taken out and moved; rows and groups moved among
their mates; a block changed for another, taken out and put back; the
categories; the user's own templates; and the search for a block."""

import json

import pytest
from test_budget_panel import furnish

from arqstudiocad.block_table_setup import (
    BLOCK_FIELDS,
    ORDER,
    TABLE_FIELDS,
    BlockSearch,
    BlockTableRow,
    OwnTemplates,
    block_facts,
    blocks_in,
    categories,
    changed,
    field_label,
    fields_of,
    mates,
    move_column,
    move_row,
    put,
    reach,
    swapped,
    table_rows,
    taken_out,
    with_block_back,
    with_category,
    with_column,
    with_field,
    with_free_column,
    without_block,
    without_field,
)
from arqstudiocad.block_tables import template_table
from arqstudiocad.core import CadApplication, CadBlockData, CadBlockTable, CadDocument


def furnished() -> CadDocument:
    document = CadApplication().create_document("a")
    furnish(document)
    return document


def grouped() -> CadDocument:
    """The furnished drawing, its furniture in two subcategories."""
    document = furnished()
    for name, sub in (("SILLA", "Seats"), ("SOFA", "Seats"), ("MESA", "Tables")):
        data = document.block_data(name)
        assert data is not None
        document.set_block_data(
            name,
            CadBlockData(
                category="Furniture",
                subcategory=sub,
                type=data.type,
                cost=data.cost,
                currency=data.currency,
            ),
        )
    return document


def rows_of(document: CadDocument, config: CadBlockTable) -> list[BlockTableRow]:
    return table_rows(document.block_table_sample(config))


def row_named(rows: list[BlockTableRow], name: str, kind: str = "block") -> BlockTableRow:
    [found] = [row for row in rows if (row.kind, row.name) == (kind, name)]
    return found


BUDGET = template_table("budget")


# Columns.


def test_every_field_is_listed_once_and_named() -> None:
    assert sorted((*BLOCK_FIELDS, *TABLE_FIELDS)) == sorted(ORDER)
    assert len({field_label(name) for name in ORDER}) == len(ORDER) == 15
    assert field_label("text3") == "Free text"


def test_changed_keeps_the_rest() -> None:
    config = changed(BUDGET, title="Other", hidden=["A"], turn=1, costless="with")
    assert (config.title, config.hidden, config.turn, config.costless) == (
        "Other",
        ["A"],
        1,
        "with",
    )
    assert changed(config, title="Budget", hidden=[], turn=0, costless="apart") == BUDGET


def test_a_field_enters_where_it_belongs() -> None:
    config = with_field(BUDGET, "name")
    fields = fields_of(config)
    assert fields[fields.index("name") - 1] == "type"
    assert fields_of(with_field(without_field(BUDGET, "number"), "number"))[0] == "number"
    # After the nearest before it, wherever the user put that one.
    moved = move_column(without_field(BUDGET, "model"), "type", 0)
    assert fields_of(with_field(moved, "model"))[:3] == ["type", "number", "item"]
    only = changed(BUDGET, columns=[("amount", "Amount", 10.0)])
    assert fields_of(with_field(only, "code")) == ["code", "amount"]
    for name in ORDER:
        [column] = [
            c for c in with_field(without_field(BUDGET, name), name).columns if c[0] == name
        ]
        assert column[1] and column[2] > 0


def test_free_columns_are_numbered_and_last() -> None:
    config, first = with_free_column(BUDGET)
    config, second = with_free_column(config)
    assert (first, second) == ("text1", "text2")
    assert fields_of(config)[-2:] == ["text1", "text2"]
    assert config.columns[-1][1] == "Remarks"
    assert with_free_column(without_field(config, "text1"))[1] == "text3"
    # The last known field stays before them.
    assert fields_of(with_field(without_field(config, "amount"), "amount"))[-3] == "amount"


def test_a_column_takes_a_heading_and_a_width() -> None:
    config = with_column(BUDGET, "type", says="What", width=20)
    assert [c for c in config.columns if c not in BUDGET.columns] == [("type", "What", 20.0)]
    assert with_column(BUDGET, "type", says="").columns[4][1] == ""


def test_what_is_carried_goes_to_the_gap() -> None:
    assert put("abcd", "a", 0) == put("abcd", "a", 1) == ["a", "b", "c", "d"]
    assert put("abcd", "a", 3) == ["b", "c", "a", "d"]
    assert put("abcd", "a", 4) == ["b", "c", "d", "a"]
    assert put("abcd", "d", 1) == ["a", "d", "b", "c"]
    assert fields_of(move_column(BUDGET, "amount", 0))[:2] == ["amount", "number"]


# Rows.


def test_a_block_moves_in_its_group_and_leaves_the_order_by_hand() -> None:
    document = grouped()
    rows = rows_of(document, BUDGET)
    sofa = row_named(rows, "SOFA")
    assert [row.name for row in mates(rows, sofa)] == ["SOFA", "SILLA"]
    config = move_row(BUDGET, rows, sofa, 2)
    assert config.order == "hand"
    after = blocks_in(rows_of(document, config))
    before = blocks_in(rows)
    at = before.index("SOFA")
    assert after == [*before[:at], "SILLA", "SOFA", *before[at + 2 :]]
    # The order by hand is kept by the next move, in another group.
    lamp = row_named(rows_of(document, config), "MESA")
    assert mates(rows_of(document, config), lamp) == [lamp]


def test_a_group_moves_with_all_its_rows() -> None:
    document = grouped()
    document.set_block_data("INODORO", CadBlockData(category="Baths", cost="9", currency="USD"))
    rows = rows_of(document, BUDGET)
    names = [row.name for row in rows if row.kind == "heading"]
    assert names == ["baths", "furniture", "furniture/seats", "furniture/tables", "", "?"]
    furniture = row_named(rows, "furniture", "heading")
    assert [row.name for row in mates(rows, furniture)] == ["baths", "furniture"]
    top, bottom = reach(rows, furniture)
    assert top == furniture.top
    assert bottom == row_named(rows, "", "heading").top, "its subtotals too"
    seats = row_named(rows, "furniture/seats", "heading")
    assert reach(rows, seats)[1] == row_named(rows, "furniture/tables", "heading").top
    config = move_row(BUDGET, rows, furniture, 0)
    config = move_row(config, rows_of(document, config), seats, 2)
    after = [row.name for row in rows_of(document, config) if row.kind == "heading"]
    assert after == ["furniture", "furniture/tables", "furniture/seats", "baths", "", "?"]
    assert config.order == "type", "the blocks go as they did"


def test_the_last_groups_and_the_table_s_own_rows_do_not_move() -> None:
    document = grouped()
    rows = rows_of(document, BUDGET)
    for row in rows:
        fixed = row.kind not in ("heading", "block") or row.name in ("", "?")
        assert (mates(rows, row) == []) == fixed, row
    # Nor the subcategory without a name.
    document.set_block_data(
        "MESA", CadBlockData(category="Furniture", type="Mesa", cost="1", currency="USD")
    )
    rows = rows_of(document, BUDGET)
    assert mates(rows, row_named(rows, "furniture/", "heading")) == []


def test_a_row_the_user_added_goes_with_its_group() -> None:
    document = grouped()
    table, _ = document.add_block_table((0, 0), BUDGET)
    last = len(document.table_grid(table).rows) - 1
    document.set_table_cells(table, [(last, 0, "Mine")], True)
    rows = table_rows(document.block_table_sample(BUDGET, table=table))
    assert rows[-1].kind == "own" and mates(rows, rows[-1]) == []
    group = BlockTableRow(0, 1, "heading", "a", "")
    own = BlockTableRow(2, 3, "own", "", "")
    inner = [group, BlockTableRow(1, 2, "block", "X", "a"), own]
    assert reach([*inner, BlockTableRow(3, 4, "heading", "ab", "")], group) == (0, 3)
    assert reach([*inner, BlockTableRow(3, 4, "block", "Y", "ab")], group) == (0, 3)


# Blocks.


def test_another_block_takes_the_row_and_its_place() -> None:
    document = furnished()
    config = template_table("legend")
    rows = rows_of(document, config)
    names = blocks_in(rows)
    data = document.block_data("ROTULO")
    assert data is not None
    new = swapped(config, rows, names[1], "ROTULO", data)
    assert new is not None
    assert blocks_in(rows_of(document, new)) == [names[0], "ROTULO", *names[2:]]
    assert taken_out(new, document) == [names[1]]
    # The one that was comes back by the same way, and nothing is left over.
    again = swapped(new, rows_of(document, new), "ROTULO", names[1], CadBlockData())
    assert again is not None
    assert blocks_in(rows_of(document, again)) == names
    assert again.hidden == ["ROTULO"] and again.added == [names[1]]
    # Itself changes nothing, and one that has its row is refused.
    assert swapped(config, rows, names[1], names[1], CadBlockData()) == config
    assert swapped(config, rows, names[1], names[2], CadBlockData()) is None


def test_a_new_row_goes_where_the_order_says() -> None:
    document = furnished()
    config = template_table("legend")
    rows = rows_of(document, config)
    new = swapped(config, rows, None, "ROTULO", CadBlockData())
    assert new is not None and new.order == "type" and new.hidden == []
    assert "ROTULO" in blocks_in(rows_of(document, new))
    hand = changed(config, order="hand", blocks=blocks_in(rows))
    new = swapped(hand, rows, None, "ROTULO", CadBlockData())
    assert new is not None
    assert blocks_in(rows_of(document, new)) == [*blocks_in(rows), "ROTULO"]


def test_a_block_chosen_is_shown_whatever_was_left_out() -> None:
    document = furnished()
    config = changed(BUDGET, costless="out", skipped=["SANITARIOS", "Other"], hidden=["inodoro"])
    rows = rows_of(document, config)
    data = document.block_data("INODORO")
    assert data is not None and "INODORO" not in blocks_in(rows)
    new = swapped(config, rows, None, "INODORO", data)
    assert new is not None and "INODORO" in blocks_in(rows_of(document, new))
    assert (new.skipped, new.costless, new.hidden) == (["Other"], "apart", [])
    lamp = document.block_data("LAMPARA")
    assert lamp is not None
    assert swapped(config, rows, "SILLA", "ROTULO", lamp).costless == "out"  # type: ignore[union-attr]


def test_a_row_taken_out_can_be_put_back() -> None:
    document = furnished()
    config = without_block(BUDGET, "SILLA")
    assert "SILLA" not in blocks_in(rows_of(document, config))
    assert taken_out(config, document) == ["SILLA"]
    assert with_block_back(config, "SILLA", placed=True) == BUDGET
    # One the drawing does not place, too.
    added = changed(BUDGET, added=["ROTULO"])
    config = without_block(added, "ROTULO")
    assert (config.added, config.hidden) == ([], ["ROTULO"])
    assert with_block_back(config, "ROTULO", placed=False) == added
    # One that is gone, or of a category not shown, is not offered.
    config = changed(BUDGET, hidden=["GONE", "silla", "INODORO"], skipped=["sanitarios"])
    assert taken_out(config, document) == ["SILLA"]


def test_the_categories_and_their_ticks() -> None:
    document = furnished()
    names = [("Mobiliario", True), ("Sanitarios", True), ("", True)]
    found = categories(BUDGET, document)
    assert [(name.capitalize(), shown) for name, shown in found] == names
    config = with_category(with_category(BUDGET, "sanitarios", False), "", False)
    assert [shown for _name, shown in categories(config, document)] == [True, False, False]
    assert "INODORO" not in blocks_in(rows_of(document, config))
    assert with_category(with_category(config, "Sanitarios", True), "", True) == BUDGET


# The user's templates.


def test_own_templates_are_kept_and_read_again() -> None:
    kept: list[str] = []
    own = OwnTemplates(keep=kept.append)
    config = changed(
        with_free_column(BUDGET)[0],
        order="hand",
        blocks=["B", "A"],
        groups=["x/y"],
        turn=3,
        headings=False,
        labels={"total": "Suma"},
    )
    own.save("Plan 10", BUDGET)
    own.save("Plan 2", config)
    assert own.names() == ["Plan 2", "Plan 10"]
    assert OwnTemplates(kept[-1]).tables == {"Plan 10": BUDGET, "Plan 2": config}
    own.save("plan 10", config)
    assert OwnTemplates(kept[-1]).tables == {"plan 10": config, "Plan 2": config}


@pytest.mark.parametrize("text", ["", "{", "[]", "7", '{"A": 3}', '{"A": {"columns": []}}'])
def test_a_damaged_template_is_left_out(text: str) -> None:
    assert OwnTemplates(text).tables == {}


def test_one_damaged_template_leaves_the_others() -> None:
    own = OwnTemplates()
    for name in ("good", "width", "field", "order"):
        own.save(name, BUDGET)
    parts = json.loads(own.text)
    parts["width"]["columns"][0][2] = -1
    parts["field"]["columns"][0][0] = "nothing"
    parts["order"]["order"] = "nothing"
    parts["good"]["later"] = 1
    assert OwnTemplates(json.dumps(parts)).tables == {"good": BUDGET}


# The search.


def found(document: CadDocument, search: BlockSearch) -> list[str]:
    return [block.name for block in block_facts(document) if search.finds(block)]


def test_any_word_in_any_datum_finds_a_block() -> None:
    document = furnished()
    document.set_block_data("LAMPARA", CadBlockData(type="Lámpara de pie", supplier="Óptica"))
    assert found(document, BlockSearch("LAMPARA pie")) == ["LAMPARA"]
    assert found(document, BlockSearch("optica")) == ["LAMPARA"]
    assert found(document, BlockSearch("madera muebles")) == ["SILLA"], "both words"
    assert found(document, BlockSearch("madera optica")) == []
    assert found(document, BlockSearch("50")) == [], "a cost is no name"
    assert len(found(document, BlockSearch("  "))) == len(document.block_names)


def test_the_filters_offer_what_the_others_leave() -> None:
    document = furnished()
    blocks = block_facts(document)
    search = BlockSearch()
    assert [name.lower() for _v, name in search.choices(blocks, "category")] == [
        *("mobiliario", "sanitarios", "")
    ]
    assert [v for v, _name in search.choices(blocks, "material")] == ["madera", ""]
    search = search.filtered("category", "sanitarios")
    assert found(document, search) == ["INODORO"]
    assert [v for v, _name in search.choices(blocks, "material")] == [""]
    assert len(search.choices(blocks, "category")) == 3, "another can be chosen"
    # What is chosen is always there, though the words leave none of it.
    lost = BlockSearch("silla", search.filters)
    assert "sanitarios" in [v for v, _name in lost.choices(blocks, "category")]
    search = search.filtered("subcategory", "").filtered("category", "")
    assert search.filters == ("", None, None, None), "a subcategory goes with its category"


def test_a_block_is_called_by_its_code_and_type() -> None:
    document = furnished()
    document.set_block_data(
        "SILLA", CadBlockData(code="M1", type="Silla", cost="50", currency="USD")
    )
    blocks = {block.name: block for block in block_facts(document)}
    assert (blocks["SILLA"].label, blocks["SILLA"].kind()) == ("M1", "M1 Silla")
    assert (blocks["PUERTA"].label, blocks["PUERTA"].kind()) == ("PUERTA", "PUERTA")
    assert (blocks["SILLA"].cost, blocks["SILLA"].quantity) == ("$ 50.00", 9)
    assert blocks["PUERTA"].cost == "" and blocks["ROTULO"].quantity == 0
    assert block_facts(document)[0].name == "SILLA", "those with a code first"
