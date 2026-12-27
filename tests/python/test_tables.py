"""-TABLE (ADR 0069 D3, delivery 3a): AutoCAD's prompts, the table under
its title and header, a window for what is left to Auto, the table styles,
one undo step, and the preview following the cursor."""

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from pytestqt.qtbot import QtBot
from test_commands import Harness, harness
from test_point_input import mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, CadDocument, CadError
from arqstudiocad.events import CommandCancelled, CommandFinished
from arqstudiocad.i18n import set_language
from arqstudiocad.tables import TableShape
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.ui.viewport import Viewport

type Paths = list[list[tuple[float, float]]]

COLUMNS = "Enter number of columns [Auto(A)] <5>:"
ROWS = "Enter number of data rows [Auto(A)] <1>:"
INSERTION = "Specify insertion point [Style(S)/Width(W)/Height(H)]:"
FIRST = "Specify first corner [Style(S)/Width(W)/Height(H)]:"


def drawing() -> tuple[Harness, CadDocument]:
    h = harness()
    h.session.new_document()
    document = h.session.active
    assert document is not None
    return h, document


def only(document: CadDocument) -> tuple[float, float, float, float]:
    """The box of the one table in ``document``: left, bottom, right, top."""
    [entity] = document.get_entities()
    assert entity.kind == "ACAD_TABLE"
    box = entity.bounds
    assert box is not None
    (left, bottom), (right, top) = box.min, box.max
    return round(left, 6), round(bottom, 6), round(right, 6), round(top, 6)


def test_enter_takes_autocad_s_five_columns_and_one_row() -> None:
    h, document = drawing()
    steps = len(list(document.undo_history))
    h.run("-TABLE")
    assert h.messages()[-1] == (
        'Current table style: "Standard"  Cell width: 63.5000  Cell height: 1 line(s)'
    )
    assert h.prompts()[-1] == COLUMNS
    h.run("")
    assert h.prompts()[-1] == ROWS
    h.run("")
    assert h.prompts()[-1] == INSERTION
    h.run("100,200")
    assert h.of(CommandFinished)[-1].name == "-TABLE"
    # 11 for the title, 9 for the header and 9 for the row.
    assert only(document) == (100, 171, 417.5, 200)
    assert len(list(document.undo_history)) == steps + 1
    assert list(document.undo_history)[-1] == "TABLE"
    h.run("UNDO")
    assert document.get_entities() == []
    h.run("REDO")
    assert only(document) == (100, 171, 417.5, 200)


def test_the_width_and_the_height_are_asked_and_remembered() -> None:
    h, document = drawing()
    h.run("-TABLE", "3", "2", "W", "20", "H", "3")
    assert h.prompts()[-1] == INSERTION
    h.run("0,0")
    # Rows of three lines: 4.5 x (4/3 + 2 x 5/3) + 3.
    assert only(document) == (0, -68, 60, 0)
    h.run("-TABLE")
    assert "Cell width: 20.0000  Cell height: 3 line(s)" in h.messages()[-1]
    assert h.prompts()[-1] == "Enter number of columns [Auto(A)] <3>:"
    h.run("")
    assert h.prompts()[-1] == "Enter number of data rows [Auto(A)] <2>:"


def test_auto_leaves_to_the_window_what_was_not_given() -> None:
    h, document = drawing()
    h.run("-TABLE", "A", "A")
    assert h.prompts()[-1] == FIRST
    h.run("0,0")
    assert h.prompts()[-1] == "Specify second corner:"
    h.run("200,-50")  # three columns of 63.5, and 30 for rows of 9
    assert only(document) == (0, -47, 190.5, 0)
    h.run("UNDO")
    h.run("-TABLE", "4", "A", "200,0", "0,-50")
    assert only(document) == (0, -47, 200, 0)
    h.run("UNDO")
    h.run("-TABLE")
    assert h.prompts()[-1] == "Enter number of columns [Auto(A)] <4>:"
    h.run("A", "2", "0,0", "200,55")  # 35 for two rows: 16.5 each
    assert only(document) == (0, 2, 190.5, 55)
    # What the window decided is not what the user asked for: 4 stays.
    h.run("-TABLE")
    assert h.prompts()[-1] == "Enter number of columns [Auto(A)] <4>:"


def test_what_is_no_number_of_columns_or_rows_is_asked_again() -> None:
    h, document = drawing()
    h.run("-TABLE", "2.5")
    assert h.messages()[-1] == "Enter a whole number from 1 to 256."
    h.run("257")
    assert h.messages()[-1] == "Enter a whole number from 1 to 256."
    assert h.prompts()[-1] == COLUMNS
    h.run("256", "1000", "0,0")
    assert h.of(CommandCancelled)
    assert "a table has at most 100000 cells" in " ".join(h.messages())
    assert document.get_entities() == []


def test_a_window_of_no_size_makes_nothing() -> None:
    h, document = drawing()
    h.run("-TABLE", "A", "A", "5,5", "5,9")
    assert document.get_entities() == []
    assert "the window has no size" in " ".join(h.messages())


def test_the_style_option_lists_and_checks_the_names() -> None:
    h, document = drawing()
    h.run("-TABLE", "2", "1", "S")
    assert h.prompts()[-1] == "Enter table style name or [?] <Standard>:"
    h.run("?")
    assert h.messages()[-1] == "Table styles: Standard"
    h.run("Doors")
    assert h.messages()[-1] == 'Cannot find table style "Doors".'
    h.run("standard")
    assert h.prompts()[-1] == INSERTION
    assert document.current_table_style() == "Standard"
    h.run("0,0")
    assert only(document) == (0, -29, 127, 0)


def test_the_command_speaks_spanish() -> None:
    h, document = drawing()
    set_language("es")
    try:
        h.run("-TABLA")
        assert h.messages()[-1].startswith('Estilo de tabla actual: "Standard"')
        h.run("2", "1", "0,0")
    finally:
        set_language("en")
    assert only(document) == (0, -29, 127, 0)


def test_the_core_makes_a_table_with_its_texts_and_saves_it(tmp_path: Path) -> None:
    app = CadApplication()
    document = app.create_document("Doors")
    entity, changes = document.add_table(
        (0, 0), 2, 30.0, 1, texts=[["Doors"], ["Code", "Width"], ["P1", "0.90"]]
    )
    assert changes.created == (entity,)
    for name in ("table.dwg", "table.dxf"):
        path = tmp_path / name
        document.save(path)
        read = app.open_document(path)
        assert [e.kind for e in read.get_entities()] == ["ACAD_TABLE"]
        read.explode_entities([entity])
        texts = {e.text.content for e in read.get_entities() if e.text is not None}
        assert texts == {"Doors", "Code", "Width", "P1", "0.90"}


def test_the_core_refuses_a_missing_style() -> None:
    document = CadApplication().create_document("Doors")
    with pytest.raises(CadError, match="no table style"):
        document.set_current_table_style("Doors")
    with pytest.raises(CadError, match="no table style"):
        document.add_table((0, 0), 2, 30.0, 1, style="Doors")


def followed(viewport: Viewport, at: tuple[float, float]) -> tuple[TableShape, Paths]:
    """The table shown with the cursor at ``at``, each line of it
    drawn by the viewport."""
    mouse(viewport, QEvent.Type.MouseMove, at)
    drag, target = viewport._dragged, viewport._target
    assert drag is not None and drag.table is not None and target is not None
    table = drag.table
    paths = viewport.view.table_outlines(
        target,
        table.columns,
        table.column_width,
        table.data_rows,
        table.row_lines,
        corner=table.corner,
        style=table.style,
        row_kinds=table.row_kinds,
        extras=table.extras,
    )
    shown = {i.points for i in viewport.overlay().items if isinstance(i, Stroke)}
    assert len(paths) >= 6
    assert {tuple(path) for path in paths} <= shown
    return table, paths


def test_the_viewport_draws_the_table_following_the_cursor(qtbot: QtBot, tmp_path: Path) -> None:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    viewport = plan(window, tmp_path)
    for typed in ("-TABLE", "2", "1"):
        window.runner.execute(typed)
    table, paths = followed(viewport, (10.0, 60.0))
    assert (table.columns, table.data_rows, table.corner) == (2, 1, None)
    xs = [x for path in paths for x, _ in path]
    ys = [y for path in paths for _, y in path]
    assert (min(xs), min(ys)) == pytest.approx(viewport.view.to_screen(10.0, 60.0)), (
        "its corner at the cursor"
    )
    window.runner.cancel()

    for typed in ("-TABLE", "2", "A"):
        window.runner.execute(typed)
    mouse(viewport, QEvent.Type.MouseButtonPress, (5.0, 5.0))
    _, paths = followed(viewport, (95.0, 65.0))
    xs = [x for path in paths for x, _ in path]
    left, right = (viewport.view.to_screen(x, 0.0)[0] for x in (5.0, 95.0))
    assert (min(xs), max(xs)) == pytest.approx((left, right)), "its columns fill the window"
    mouse(viewport, QEvent.Type.MouseButtonPress, (95.0, 65.0))
    document = window.session.active
    assert document is not None and document.undo_history[-1] == "TABLE"
