"""The Insert Table dialog (ADR 0069 D3, delivery 3b): AutoCAD's fields,
what a window decides, each row's cell style, the preview of the table as it
will be, what it refuses, and TABLE with it: a point or a window, what it
remembers, its button and its place in the menu."""

from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from unittest.mock import ANY

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QWidget
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_commands import Harness, harness
from test_dynamic_input import keys
from test_point_input import mouse, plan
from test_tables import drawing, followed, only
from ui_fakes import QuietUi

from arqstudiocad.block_table_setup import OwnTemplates
from arqstudiocad.core import CadApplication, CadChangeSet, CadColor, CadDocument
from arqstudiocad.events import CommandCancelled, CommandFinished, Drag
from arqstudiocad.i18n import set_language
from arqstudiocad.tables import MOST_CELLS, TableDialogState
from arqstudiocad.ui import insert_table_dialog
from arqstudiocad.ui.insert_table_dialog import InsertTableDialog, SizeRow, insert_table
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.qt_services import QtUiServices
from arqstudiocad.ui.table_preview import MOST_SCALE, TablePreview

START = TableDialogState("Standard", ("title", "header", "data"), 63.5)
OK = QDialogButtonBox.StandardButton.Ok
CANCEL = QDialogButtonBox.StandardButton.Cancel


def opened(
    qtbot: QtBot, state: TableDialogState = START, document: CadDocument | None = None
) -> InsertTableDialog:
    dialog = InsertTableDialog(document or drawing()[1], state)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def put(row: SizeRow, text: str) -> None:
    """``text`` typed over what the row's field holds."""
    line = row.field.lineEdit()
    line.setText(text)
    line.textEdited.emit(text)


def said(dialog: InsertTableDialog) -> list[str]:
    """What the preview's cells say."""
    return [says for says, _box, _ratio, _color in dialog.preview.names()]


def two_styles(folder: Path) -> Path:
    """A drawing with a second table style, Plain: no header, and its texts
    twice as high as Standard's."""
    path = folder / "styles.dxf"
    drawing()[1].save(path)
    text = path.read_text(encoding="utf-8")
    start = text.index("  0\nTABLESTYLE\n", text.index("\nOBJECTS\n"))
    standard = text[start : text.index("\n  0\n", start) + 1]
    handle = standard.split("\n")[3]
    plain = standard.replace(f"\n{handle}\n", "\nFF0\n", 1)
    for old, new in (
        ("\n  3\nStandard\n", "\n  3\nPlain\n"),
        ("\n281\n0\n", "\n281\n1\n"),
        ("\n140\n4.5\n", "\n140\n9.0\n"),
        ("\n140\n6.0\n", "\n140\n12.0\n"),
    ):
        assert old in plain
        plain = plain.replace(old, new)
    entry = f"  3\nStandard\n350\n{handle}\n"
    assert text.count(entry) == 1
    seed = text.index("$HANDSEED\n  5\n") + len("$HANDSEED\n  5\n")
    text = text[:seed] + "FFF" + text[text.index("\n", seed) :]
    text = text.replace(standard, standard + plain).replace(entry, f"  3\nPlain\n350\nFF0\n{entry}")
    path.write_text(text, encoding="utf-8")
    return path


# The dialog.


def test_it_opens_with_autocad_s_fields_filled_from_the_state(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    assert dialog.windowTitle() == "Insert Table"
    assert dialog.style_list.currentText() == "Standard"
    assert dialog.by_point.isChecked() and not dialog.by_window.isChecked()
    rows = (dialog.columns, dialog.width_row, dialog.rows, dialog.lines)
    assert [r.label.text() for r in rows] == [
        "Columns:",
        "Column width:",
        "Data rows:",
        "Row height:",
    ]
    assert [r.field.lineEdit().text() for r in rows] == ["5", "63.5", "1", "1"]
    assert [k.currentText() for k in dialog.kinds] == ["Title", "Header", "Data"]
    assert all(r.field.isVisible() for r in rows), "all given with a point"
    assert not any(r.auto.isVisible() or r.give.isVisible() for r in rows)
    assert dialog.show_preview.isChecked() and dialog.preview.isVisible()
    assert dialog.state() == START


def test_a_window_decides_one_of_each_pair(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    dialog.by_window.setChecked(True)
    pairs = (dialog.columns, dialog.width_row, dialog.rows, dialog.lines)
    assert [r.auto.isVisible() for r in pairs] == [False, True, True, False], (
        "the columns and the row height are given, as AutoCAD's"
    )
    assert [r.field.isVisible() for r in pairs] == [True, False, False, True]
    assert all(r.give.isVisible() for r in pairs)
    assert dialog.width_row.auto.placeholderText() == "Auto"
    shape = dialog.state().shape()
    assert (shape.columns, shape.data_rows, shape.row_lines) == (5, None, 1)
    dialog.width_row.give.setChecked(True)
    dialog.rows.give.setChecked(True)
    assert [r.auto.isVisible() for r in pairs] == [True, False, False, True]
    shape = dialog.state().shape()
    assert (shape.columns, shape.column_width, shape.data_rows) == (None, 63.5, 1)
    dialog.by_point.setChecked(True)
    shape = dialog.state().shape()
    assert (shape.columns, shape.data_rows) == (5, 1), "a point decides nothing"


def test_the_preview_is_the_table_and_follows_each_change(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    assert dialog.note.text() == "5 columns \u00d7 3 rows. Size: 317.5 \u00d7 29 units."
    assert said(dialog) == ["Title"] + ["Header"] * 5 + ["Data"] * 5
    put(dialog.columns, "2")
    put(dialog.width_row, "40")
    put(dialog.rows, "3")
    dialog.kinds[0].setCurrentIndex(1)
    dialog.kinds[0].activated.emit(1)
    assert said(dialog) == ["Header"] * 4 + ["Data"] * 6
    assert dialog.note.text() == "2 columns \u00d7 5 rows. Size: 80 \u00d7 45 units."
    scale, corner = dialog.preview.placed()
    assert scale == MOST_SCALE, "a small table grows so much and no more"
    assert corner.x() * 2 + 80 * scale == pytest.approx(dialog.preview.width()), "in the middle"
    put(dialog.lines, "2")
    assert dialog.note.text() == "2 columns \u00d7 5 rows. Size: 80 \u00d7 67.5 units."
    put(dialog.columns, "1")
    assert dialog.note.text().startswith("1 column \u00d7 5 rows.")
    dialog.by_window.setChecked(True)
    assert dialog.note.text() == "1 column \u00d7 5 rows. The window decides what is Auto."


def test_a_name_that_does_not_fit_or_is_not_read_is_left_out(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    put(dialog.columns, "1")
    # As wide as takes one name and not the other, whatever the font.
    metrics, ratio = dialog.preview._letters(4.5 * MOST_SCALE)
    data, header = (metrics.horizontalAdvance(says) * ratio for says in ("Data", "Header"))
    put(dialog.width_row, str((data + header) / 2 / MOST_SCALE + 3))  # and its margins
    assert dialog.preview.placed()[0] == MOST_SCALE
    assert "Data" in said(dialog) and "Header" not in said(dialog)
    put(dialog.rows, "60")
    assert said(dialog) == [], "too small to be read"
    put(dialog.rows, "5000")
    assert dialog.preview.sample is not None
    assert len(dialog.preview.sample[2]) == 4, "of very many cells, the outline"


def test_the_preview_is_drawn_in_the_theme_s_text_color(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    scale, corner = dialog.preview.placed()
    image = dialog.preview.grab().toImage()
    ratio = image.devicePixelRatio()
    ink = dialog.preview.palette().text().color()
    left = image.pixelColor(int(corner.x() * ratio), int((corner.y() + 15 * scale) * ratio))
    assert left.rgb() == ink.rgb(), "ByBlock, its left border"
    ground = image.pixelColor(int(3 * ratio), int(3 * ratio))
    assert ground.rgb() == dialog.preview.palette().base().color().rgb()


def test_a_color_the_ground_would_hide_is_drawn_as_text(qtbot: QtBot) -> None:
    preview = TablePreview()
    qtbot.addWidget(preview)
    base, text = preview.palette().base().color(), preview.palette().text().color()
    hidden = CadColor.from_rgb(base.red(), base.green(), base.blue())
    assert preview._ink(hidden) == text
    assert preview._ink(CadColor.from_rgb(200, 30, 30)) == QColor(200, 30, 30)
    look = preview.palette()
    look.setColor(QPalette.ColorRole.Base, QColor(200, 30, 30))
    preview.setPalette(look)
    for color in (CadColor.by_block(), CadColor.by_layer()):
        assert preview._ink(color) == text, "what the drawing will give it"


def test_the_preview_can_be_left_out(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    size = dialog.sizeHint()
    dialog.show_preview.setChecked(False)
    QApplication.processEvents()
    assert not dialog.preview.isVisible() and not dialog.note.isVisible()
    assert dialog.state().preview is False
    assert dialog.sizeHint() == size, "its room is kept"


@pytest.mark.parametrize(
    "row, typed, says",
    [
        ("columns", "0", "Columns: a whole number from 1 to 256."),
        ("columns", "257", "Columns: a whole number from 1 to 256."),
        ("columns", "2.5", "Columns: a whole number from 1 to 256."),
        ("width_row", "0", "Column width: a number greater than 0."),
        ("width_row", "63,5", "Column width: a number greater than 0."),
        ("rows", "", "Data rows: a whole number from 1 to 100000."),
        ("lines", "-1", "Row height: a whole number from 1 to 100000."),
    ],
)
def test_what_cannot_be_is_said_and_keeps_it_open(
    qtbot: QtBot, row: str, typed: str, says: str
) -> None:
    dialog = opened(qtbot)
    note = dialog.note.text()
    put(getattr(dialog, row), typed)
    assert dialog.note.text() == note, "the last table stays in view"
    assert dialog.error.text() == "", "said on OK, not while typing"
    dialog.buttons.button(OK).click()
    assert dialog.isVisible() and dialog.error.text() == says
    put(getattr(dialog, row), "3")
    assert dialog.error.text() == ""
    dialog.buttons.button(OK).click()
    assert dialog.result() == QDialog.DialogCode.Accepted.value


def test_too_many_cells_are_refused_and_what_is_auto_is_not_looked_at(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    put(dialog.columns, "200")
    put(dialog.rows, str(MOST_CELLS // 200 - 2))
    assert dialog.problem() is None, "as many as a table has"
    put(dialog.rows, str(MOST_CELLS // 200 - 1))
    dialog.buttons.button(OK).click()
    assert dialog.isVisible()
    assert dialog.error.text() == "A table has at most 100000 cells."
    put(dialog.rows, "none")
    dialog.by_window.setChecked(True)
    dialog.buttons.button(OK).click()
    assert dialog.result() == QDialog.DialogCode.Accepted.value, "the window decides the rows"


def test_the_arrows_count_one_by_one(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    put(dialog.columns, "99")
    dialog.columns.field.stepUp()
    dialog.columns.field.stepUp()
    assert dialog.state().columns == 101
    for end, step in (("256", dialog.columns.field.stepUp), ("1", dialog.columns.field.stepDown)):
        put(dialog.columns, end)
        step()
        assert dialog.columns.field.lineEdit().text() == end


def test_a_style_brings_its_rows_cell_styles_and_its_look(qtbot: QtBot, tmp_path: Path) -> None:
    document = CadApplication().open_document(two_styles(tmp_path))
    state = replace(START, row_kinds=("data", "data", "title"))
    dialog = opened(qtbot, state, document)
    assert [dialog.style_list.itemText(k) for k in range(2)] == ["Plain", "Standard"]
    assert dialog.style_list.currentText() == "Standard"
    assert [k.currentData() for k in dialog.kinds] == ["data", "data", "title"]
    dialog.style_list.setCurrentText("Plain")
    dialog.style_list.activated.emit(0)
    assert dialog.state().style == "Plain"
    assert dialog.state().row_kinds == ("title", "data", "data"), "it has no header"
    assert dialog.note.text().endswith("Size: 317.5 \u00d7 49 units."), "19, 15 and 15 high"


def test_insert_table_gives_the_state_or_none(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = drawing()[1]

    def pick(self: InsertTableDialog) -> int:
        put(self.columns, "7")
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(InsertTableDialog, "exec", pick)
    state = insert_table(document, START)
    assert state is not None and state.columns == 7
    monkeypatch.setattr(InsertTableDialog, "exec", lambda self: QDialog.DialogCode.Rejected.value)
    assert insert_table(document, START) is None


def test_cancel_and_the_window_s_services(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    dialog = opened(qtbot)
    dialog.buttons.button(CANCEL).click()
    assert dialog.result() == QDialog.DialogCode.Rejected.value
    seen: list[tuple[object, ...]] = []
    monkeypatch.setattr(insert_table_dialog, "insert_table", lambda *given: seen.append(given))
    parent, document = QWidget(), drawing()[1]
    qtbot.addWidget(parent)
    QtUiServices(parent).insert_table(document, START, print)
    assert seen == [(document, START, parent, OwnTemplates(keep=ANY), print, [])]


@pytest.fixture
def spanish() -> Iterator[None]:
    set_language("es")
    yield
    set_language("en")


def test_it_speaks_spanish_and_nothing_is_cut(qtbot: QtBot, spanish: None) -> None:
    dialog = opened(qtbot)
    assert dialog.windowTitle() == "Insertar tabla"
    assert dialog.note.text() == "5 columnas \u00d7 3 filas. Tama\u00f1o: 317.5 \u00d7 29 unidades."
    assert said(dialog)[:2] == ["T\u00edtulo", "Encabezado"]
    widths = []
    for window in (False, True):
        dialog.by_window.setChecked(window)
        widths.append(dialog.minimumSizeHint().width())
        QApplication.processEvents()
        for row in (dialog.columns, dialog.width_row, dialog.rows, dialog.lines):
            label = row.label
            assert label.width() >= label.sizeHint().width(), label.text()
    assert widths[1] <= widths[0], "the window's buttons take no more room"


# TABLE.


def with_dialog(*answers: dict[str, object] | None) -> tuple[Harness, CadDocument, QuietUi]:
    ui = QuietUi(table_dialog=list(answers))
    h = harness(ui)
    h.session.new_document()
    document = h.session.active
    assert document is not None
    return h, document, ui


def test_the_dialog_s_table_goes_at_a_point_in_one_undo_step() -> None:
    h, document, ui = with_dialog({"columns": 3, "column_width": 20.0, "data_rows": 2})
    steps = len(list(document.undo_history))
    h.run("TABLE")
    assert ui.table_shown == [START], "AutoCAD's first values"
    assert h.prompts()[-1] == "Specify insertion point:"
    h.run("10,100")
    assert only(document) == (10, 62, 70, 100), "seen while it is scaled and turned"
    assert ui.cells_written == []
    assert h.prompts()[-1] == "Specify scale factor <1.0000>:"
    h.run("")
    assert h.prompts()[-1] == "Specify rotation angle <0>:"
    h.run("")
    assert only(document) == (10, 62, 70, 100)
    assert len(ui.cells_written) == 1, "its title opens at the end"
    assert h.of(CommandFinished)[-1].name == "TABLE"
    assert len(list(document.undo_history)) == steps + 1


def test_the_table_is_scaled_and_turned_about_its_point() -> None:
    h, document, ui = with_dialog({"columns": 3, "column_width": 20.0, "data_rows": 2}, None)
    steps = len(list(document.undo_history))
    h.run("TABLE", "10,100", "0.5", "90")
    assert only(document) == pytest.approx((10, 100, 29, 130)), "half as big, a quarter turned"
    assert len(list(document.undo_history)) == steps + 1
    h.run("UNDO")
    assert document.get_entities() == []
    h.run("TABLE")
    assert ui.table_shown[-1].column_width == 20, "as given, not as scaled"


@pytest.mark.parametrize("answers", [(), ("2",)])
def test_cancelled_at_its_scale_or_its_rotation_there_is_no_table(
    answers: tuple[str, ...],
) -> None:
    h, document, ui = with_dialog({"columns": 3})
    steps = list(document.undo_history)
    h.run("TABLE", "0,0", *answers)
    assert len(document.get_entities()) == 1
    h.runner.cancel()
    assert document.get_entities() == [] and list(document.undo_history) == steps
    assert ui.cells_written == []


def test_the_rows_cell_styles_reach_the_table() -> None:
    h, document, _ui = with_dialog({"row_kinds": ("header", "data", "data")})
    h.run("TB", "0,0", "", "")
    left, bottom, right, top = only(document)
    assert (right - left, top - bottom) == (317.5, 27), "a header row, 9 high, for the title's 11"


def test_a_window_gives_what_the_dialog_left_to_it() -> None:
    h, document, _ui = with_dialog({"window": True, "columns": 4})
    h.run("TABLE")
    assert h.prompts()[-1] == "Specify first corner:"
    h.run("0,0")
    assert h.prompts()[-1] == "Specify second corner:"
    h.run("200,-60")
    assert only(document) == (0, -56, 200, 0), "4 columns of 50; 4 data rows of 9"
    h, document, _ui = with_dialog({"window": True, "row_kinds": ("header", "data", "data")})
    h.run("TABLE", "0,0", "200,-60")
    assert only(document) == (0, -54, 200, 0), "the title's row a header, 9 high"


def test_the_style_made_current_from_the_dialog_is_not_the_one_chosen_after() -> None:
    class Managing(QuietUi):
        """Makes Other current in the manager and then chooses Standard."""

        def insert_table(
            self,
            document: CadDocument,
            state: TableDialogState,
            report: Callable[[CadChangeSet], object],
        ) -> TableDialogState | None:
            report(document.create_table_style("Other"))
            report(document.set_current_table_style("Other"))
            return state

    h = harness(Managing())
    h.run("NEW", "TABLE", "0,0", "", "")
    document = h.session.active
    assert document is not None
    assert document.current_table_style() == "Standard"
    [table] = document.get_entities()
    assert document.table_style_of(table.id) == "Standard"


def test_the_style_chosen_makes_the_table_and_is_the_current_one(tmp_path: Path) -> None:
    h, _document, ui = with_dialog({"style": "Plain", "row_kinds": ("title", "data", "data")}, None)
    document = h.session.open_document(two_styles(tmp_path))
    h.run("TABLE", "0,0", "", "")
    assert ui.table_shown[0].style == "Standard"
    assert only(document) == (0, -49, 317.5, 0)
    assert document.current_table_style() == "Plain", "as with -TABLE's Style"
    h.run("TABLE")
    assert (ui.table_shown[1].style, ui.table_shown[1].row_kinds) == (
        "Plain",
        ("title", "data", "data"),
    )


def test_the_viewport_draws_it_in_the_style_chosen(qtbot: QtBot, tmp_path: Path) -> None:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    document = window.session.open_document(two_styles(tmp_path))
    QApplication.processEvents()
    viewport = window.viewports[document.id]
    window.runner.execute("-TABLE")  # a command to place it for
    for typed in ("5", "1"):
        window.runner.execute(typed)
    shape = replace(START, style="Plain").shape()
    viewport._dragged = Drag("table", band=False, table=shape)
    _, paths = followed(viewport, (10.0, 60.0))
    assert viewport._target is not None
    usual = viewport.view.table_outlines(viewport._target, 5, 63.5, 1)
    assert len(paths) == len(usual) and paths != usual


def test_cancel_makes_nothing_and_remembers_nothing() -> None:
    h, document, ui = with_dialog(None, None)
    h.run("TABLE")
    assert h.of(CommandCancelled) and document.get_entities() == []
    h.run("TABLE")
    assert ui.table_shown == [START, START]


def test_what_was_given_is_remembered_and_shared_with_the_prompts() -> None:
    h, document, ui = with_dialog(
        {"columns": 3, "column_width": 20.0, "data_rows": 4, "row_lines": 2, "preview": False},
        {"window": True, "fix_columns": False, "fix_rows": True, "columns": 9, "data_rows": 7},
        None,
    )
    h.run("TABLE")
    h.runner.cancel()  # at the point: OK was given all the same
    assert document.get_entities() == []
    h.run("-TABLE")
    assert h.prompts()[-1] == "Enter number of columns [Auto(A)] <3>:"
    h.runner.cancel()
    h.run("TABLE", "0,0", "70,-100")
    shown = ui.table_shown[-1]
    assert (shown.columns, shown.column_width, shown.data_rows, shown.row_lines) == (3, 20, 4, 2)
    assert shown.preview is False
    h.run("TABLE")
    shown = ui.table_shown[-1]
    assert (shown.window, shown.fix_columns, shown.fix_rows) == (True, False, True)
    assert (shown.columns, shown.data_rows) == (3, 7), "not the columns left to the window"


def test_without_an_interface_it_asks() -> None:
    h, document = drawing()
    h.run("TABLE", "2", "1", "0,0")
    assert only(document) == (0, -29, 127, 0)
    set_language("es")
    try:
        h.run("TABLA")
        assert h.prompts()[-1].endswith("<2>:")
    finally:
        set_language("en")


def test_the_viewport_draws_it_with_the_dialog_s_rows(qtbot: QtBot, tmp_path: Path) -> None:
    ui = QuietUi(table_dialog=[{"columns": 2, "row_kinds": ("header", "header", "data")}])
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    viewport = plan(window, tmp_path)
    window.command_actions["TABLE"].trigger()
    table, paths = followed(viewport, (10.0, 60.0))
    assert table.row_kinds == ("header", "header", "data") and table.style == "Standard"
    document = window.session.active
    assert document is not None
    usual = viewport.view.table_outlines((10.0, 60.0), 2, table.column_width, 1)
    assert len(paths) == len(usual)
    assert paths != usual, "a header row is not merged across, as the title's is"
    mouse(viewport, QEvent.Type.MouseButtonPress, (10.0, 60.0))
    # Its scale and its rotation are typed beside the cursor, and shown.
    mouse(viewport, QEvent.Type.MouseMove, (12.0, 60.0))
    assert "Specify scale factor <1.0000>" in [each.text for each in viewport.overlay().labels]
    [table_id] = [e.id for e in document.get_entities() if e.kind == "ACAD_TABLE"]
    assert viewport._dragged == Drag("scale", (table_id,))
    keys(viewport, "2\n")
    mouse(viewport, QEvent.Type.MouseMove, (10.0, 70.0))
    assert "Specify rotation angle <0>" in [each.text for each in viewport.overlay().labels]
    assert viewport._dragged == Drag("rotate", (table_id,), reference=0.0)
    keys(viewport, "90\n")
    assert document.undo_history[-1] == "TABLE"
    box = document.get_entity(table_id).bounds
    assert box is not None and box.min == pytest.approx((10, 60))
    assert box.max[1] - box.min[1] == pytest.approx(4 * table.column_width)


def test_annotate_has_a_tables_group_and_draw_a_table(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    groups = {g.group.name: g for g in ribbon_groups(window)}
    group = groups["tables"].group
    assert (group.commands, group.large) == (("TABLE",), frozenset({"TABLE"}))
    action = window.command_actions["TABLE"]
    actions = window._draw_menu.actions()
    assert actions.index(action) == actions.index(window.command_actions["REGION"]) + 1
    assert (action.text(), action.statusTip()) == ("Ta&ble\u2026", "TABLE")
    assert not action.icon().isNull()
