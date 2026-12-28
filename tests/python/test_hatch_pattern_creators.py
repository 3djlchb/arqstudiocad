"""The two ways of making a hatch pattern (ADR 0070 D2, delivery 2b): by
lines, and from objects of the drawing."""

import math
from collections.abc import Callable
from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QToolTip, QWidget
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, Harness, harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, CadDocument, Point
from arqstudiocad.events import CommandCancelled, CommandFinished
from arqstudiocad.hatch_patterns import (
    DRAFTING,
    MODEL,
    HatchPattern,
    PatternLine,
    bundled_patterns,
    parse_patterns,
    strokes,
)
from arqstudiocad.i18n import set_language
from arqstudiocad.pattern_drafts import MOST_LINES, PatternDraft, Stroke, strokes_of, tiling
from arqstudiocad.pattern_library import file_of
from arqstudiocad.ui.hatch_manager import HatchManager
from arqstudiocad.ui.hatch_patterns_page import PatternsPage
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.pattern_drawing_dialog import PatternDrawingDialog
from arqstudiocad.ui.pattern_lines_dialog import (
    ANGLE,
    COPY,
    DASHES,
    REMOVE,
    SPACING,
    PatternLinesDialog,
    line_of,
    row_of,
)

type Segment = tuple[float, float, float, float]


def bundled(name: str) -> HatchPattern:
    return next(p for p in bundled_patterns() if p.name == name)


def document(name: str = "tile") -> CadDocument:
    return CadApplication().create_document(name)


def square(doc: CadDocument, side: float = 40, at: Point = (0, 0)) -> list[int]:
    x, y = at
    corners = [(x, y), (x + side, y), (x + side, y + side), (x, y + side)]
    return [doc.add_line(a, corners[(i + 1) % 4])[0] for i, a in enumerate(corners)]


# By lines.


@pytest.mark.parametrize(
    ("cells", "column"),
    [
        (("x", "0", "0", "3", "0", ""), ANGLE),
        (("0", "0", "nan", "3", "0", ""), 2),
        (("0", "0", "0", "0", "0", ""), SPACING),
        (("0", "0", "0", "3", "0", "4 a"), DASHES),
        (("0", "0", "0", "3", "0", "1 -1 1 -1 1 -1 1"), DASHES),
        (("0", "0", "0", "3", "0", "0"), DASHES),
        (("0", "0", "0", "3", "0", "inf -1"), DASHES),
    ],
)
def test_what_is_wrong_in_a_row_is_found(cells: tuple[str, ...], column: int) -> None:
    line, bad, why = line_of(cells)
    assert (line, bad) == (None, column) and why


def test_a_row_is_a_family_of_lines() -> None:
    line = PatternLine(math.radians(30), (1, 2), 5, 3.5, (8, -4, 0, -4))
    cells = row_of(line)
    assert cells == ("30", "1", "2", "3.5", "5", "8 -4 0 -4")
    assert line_of(cells)[0] == line
    whole, _column, _why = line_of(("45", "0", "0", "3", "0", " "))
    assert whole is not None and whole.dashes == ()


@pytest.fixture
def by_lines(qtbot: QtBot) -> PatternLinesDialog:
    made = PatternLinesDialog(None, "MY-PATTERN", {"TAKEN"})
    qtbot.addWidget(made)
    return made


def write(dialog: PatternLinesDialog, row: int, column: int, text: str) -> None:
    item = dialog.table.item(row, column)
    assert item is not None
    item.setText(text)


def test_a_pattern_is_written_by_lines(by_lines: PatternLinesDialog) -> None:
    assert by_lines.go.isEnabled(), "it begins with lines that are right"
    by_lines.add_row()
    for column, text in enumerate(("90", "0", "0", "6", "3", "4 -2")):
        write(by_lines, 1, column, text)
    by_lines.names.name.setText("site-mesh")
    made = by_lines.pattern()
    assert made.name == "SITE-MESH" and made.lines[0].angle == pytest.approx(math.pi / 4)
    assert made.lines[1] == PatternLine(math.pi / 2, (0, 0), 3, 6, (4, -2))
    assert made.comments == (DRAFTING,)
    by_lines.is_real.setChecked(True)
    assert by_lines.pattern().comments == (MODEL,) and by_lines.pattern().real
    [read], problems = parse_patterns(file_of([made]))
    assert not problems and read.lines == made.lines


def test_the_first_thing_wrong_is_told_where_it_is(by_lines: PatternLinesDialog) -> None:
    by_lines.duplicate_row(0)
    write(by_lines, 1, SPACING, "0")
    assert by_lines.error.text() == "Row 2, Spacing: it cannot be 0."
    assert not by_lines.go.isEnabled()
    shown = by_lines.view.picture
    assert shown.hot is None, "the row chosen is not drawn"
    by_lines.table.setCurrentCell(0, ANGLE)
    assert shown.hot == 0
    write(by_lines, 0, DASHES, "4 b")
    assert by_lines.error.text().startswith("Row 1, Dashes")
    by_lines.table.setCurrentCell(1, ANGLE)
    write(by_lines, 1, SPACING, "5")
    assert shown.hot == 0, "the only one drawn, though the second row"
    write(by_lines, 0, DASHES, "")
    assert shown.hot == 1 and not by_lines.error.text() and by_lines.go.isEnabled()
    by_lines.names.name.setText("taken")
    assert not by_lines.go.isEnabled() and by_lines.names.error.text()


def test_rows_are_copied_and_removed_by_their_signs(by_lines: PatternLinesDialog) -> None:
    write(by_lines, 0, ANGLE, "10")
    by_lines.table.cellClicked.emit(0, COPY)
    write(by_lines, 1, ANGLE, "20")
    assert [row[ANGLE] for row in by_lines.rows()] == ["10", "20"]
    # With the keyboard too.
    by_lines.table.setCurrentCell(0, REMOVE)
    QTest.keyClick(by_lines.table, Qt.Key.Key_Space)
    assert [row[ANGLE] for row in by_lines.rows()] == ["20"]
    by_lines.table.cellClicked.emit(0, REMOVE)
    assert len(by_lines.rows()) == 1, "the last one stays"


def test_the_picture_follows_what_is_typed(by_lines: PatternLinesDialog) -> None:
    by_lines.show()
    by_lines.table.setCurrentCell(0, ANGLE)
    item = by_lines.table.item(0, ANGLE)
    assert item is not None
    by_lines.table.editItem(item)
    [editor] = [e for e in by_lines.table.findChildren(QLineEdit) if e.isVisible()]
    editor.selectAll()
    QTest.keyClicks(editor, "12")
    assert by_lines.rows()[0][ANGLE] == "12", "before the cell is left"
    editor.home(False)
    QTest.keyClicks(editor, "34")
    assert editor.text() == "3412" == by_lines.rows()[0][ANGLE], "where the cursor is"
    picture, span = by_lines.view.picture, by_lines.view.picture.span
    picture.zoom(0.5)
    write(by_lines, 0, SPACING, "4")
    assert picture.span == pytest.approx(span / 2), "it stays as it was zoomed"
    write(by_lines, 0, SPACING, "4000")
    assert picture.span > 4000, "but not when nothing of it would be seen"


def test_it_begins_with_what_is_asked(by_lines: PatternLinesDialog) -> None:
    rows = []
    for start in by_lines.starts:
        start.click()
        assert by_lines.go.isEnabled()
        rows.append(len(by_lines.rows()))
    assert rows == [1, 2, 1, 1]
    assert by_lines.pattern().lines[0].dashes[0] == 0, "dots"


def test_what_is_not_changed_is_not_rounded(qtbot: QtBot) -> None:
    was = replace(bundled("WOOD-END"), name="MY-WOOD", author="Someone", comments=(MODEL, "Kept"))
    dialog = PatternLinesDialog(was, was.name, set())
    qtbot.addWidget(dialog)
    assert dialog.is_real.isChecked()
    write(dialog, 0, SPACING, "7")
    made = dialog.pattern()
    assert made.lines[1:] == was.lines[1:] and made.lines[0].across == 7
    assert (made.author, made.comments) == ("Someone", ("Kept", MODEL))


# From a drawing.


def rounded(lines: tuple[PatternLine, ...], tile: float) -> set[Segment]:
    """The strokes seen in a window of one tile and a bit, as segments."""
    window = [[(0.0, 0.0, 0.0), (tile, 0.0, 0.0), (tile, tile, 0.0), (0.0, tile, 0.0)]]
    found = strokes(lines, window)
    assert found is not None
    return {
        tuple(round(v, 4) + 0.0 for p in sorted((a, b)) for v in p)  # type: ignore[misc]
        for a, b in found
    }


def test_objects_are_repeated_in_their_tile() -> None:
    shape: dict[int, list[Stroke]] = {1: [((2, 3), (8, 3), False)], 2: [((5, 1), (5, 9), False)]}
    made = tiling(shape, 10, 10)
    assert made.turned == 0 and len(made.lines) == 2
    assert rounded(made.lines, 10) == {(2, 3, 8, 3), (5, 1, 5, 9)}


def test_the_sides_of_a_tile_are_there_once() -> None:
    doc = document()
    found = strokes_of(doc, square(doc), 16, (0, 0))
    assert len(tiling(found, 40, 40).lines) == 2
    assert len(tiling(found, 50, 50).lines) == 4, "four where they do not meet"


def test_a_line_turned_is_told_and_a_curve_is_not() -> None:
    slanted: Stroke = ((1, 1), (7.3, 5.17), False)
    made = tiling({1: [slanted]}, 10, 10)
    assert made.turned == 1 and 0 < made.most < math.radians(1)
    assert tiling({1: [(*slanted[:2], True)]}, 10, 10).turned == 0


def test_there_is_a_most_of_lines() -> None:
    many: list[Stroke] = [((0, i * 0.01), (1, i * 0.01), False) for i in range(MOST_LINES + 1)]
    made = tiling({1: many}, 100, 100)
    assert made.too_many and not made.lines
    assert len(tiling({1: many[1:]}, 100, 100).lines) == MOST_LINES


def test_the_tile_is_marked_by_any_two_corners() -> None:
    draft = PatternDraft("A")
    marked = draft.with_tile((3, 1), (1, 5), 1000)
    assert (marked.corner, marked.size) == ((1, 1), (2000, 4000))
    assert draft.with_tile((3, 1), (3, 5), 1) is draft


def drawing_dialog(qtbot: QtBot, doc: CadDocument, draft: PatternDraft) -> PatternDrawingDialog:
    made = PatternDrawingDialog(doc, draft, {"TAKEN"})
    qtbot.addWidget(made)
    return made


def test_a_pattern_is_made_of_objects(qtbot: QtBot) -> None:
    doc = document()
    ids = [*square(doc, at=(100, 50)), doc.add_circle((120, 70), 10)[0]]
    dialog = drawing_dialog(qtbot, doc, PatternDraft("TILE", "A tile", tuple(ids)))
    assert dialog.size_typed() == (40, 40)
    assert dialog.report.text() == "Objects: 5 of 5. Families of lines: 18."
    assert dialog.warning.text() == ""
    made = dialog.pattern()
    assert (made.name, made.description, made.real) == ("TILE", "A tile", True)
    dialog.pieces[8].click()
    assert len(dialog.pattern().lines) == 10
    # The circle, by its line; the tile's corner is 0,0 whatever the drawing's.
    k, zero = dialog.objects._place()
    at = QPoint(round(zero.x() + 30 * k), round(zero.y() - 20 * k))
    assert dialog.objects.under(QPointF(at)) == ids[4]
    QTest.mouseClick(dialog.objects, Qt.MouseButton.LeftButton, pos=at)
    assert len(dialog.pattern().lines) == 2
    assert dialog.report.text().startswith("Objects: 4 of 5.")
    QTest.mouseClick(dialog.objects, Qt.MouseButton.LeftButton, pos=at)
    assert len(dialog.pattern().lines) == 10
    middle = QPoint(round(zero.x() + 20 * k), round(zero.y() - 20 * k))
    assert dialog.objects.under(QPointF(middle)) is None


def test_it_says_what_is_missing(qtbot: QtBot) -> None:
    doc = document()
    ids = tuple(square(doc))
    text, _changes = doc.add_text("A", (0, 0), 2, 0)
    assert not drawing_dialog(qtbot, doc, PatternDraft("A")).go.isEnabled()
    useless = drawing_dialog(qtbot, doc, PatternDraft("A", ids=(text,)))
    assert useless.warning.text().startswith("Those objects cannot be used")
    dialog = drawing_dialog(qtbot, doc, PatternDraft("A", ids=ids))
    assert dialog.go.isEnabled()
    for entity in ids:
        dialog.turn_out(entity)
    assert dialog.warning.text() == "Take in one object at least." and not dialog.go.isEnabled()
    dialog.turn_out(ids[0])
    dialog.width_field.lineEdit().setText("0")
    assert dialog.warning.text() == "The tile needs a width and a height."
    assert not dialog.go.isEnabled()
    dialog.width_field.lineEdit().setText("40")
    assert dialog.go.isEnabled()
    dialog.names.name.setText("TAKEN")
    assert not dialog.go.isEnabled()


def test_a_flat_object_needs_the_other_side_typed(qtbot: QtBot) -> None:
    doc = document()
    line = doc.add_line((0, 0), (30, 0))[0]
    dialog = drawing_dialog(qtbot, doc, PatternDraft("A", ids=(line,)))
    assert dialog.width_field.lineEdit().text() == "30" and not dialog.go.isEnabled()
    dialog.height_field.lineEdit().setText("20")
    assert dialog.go.isEnabled()
    [made] = dialog.pattern().lines
    assert abs(made.across) == pytest.approx(20)


def test_a_turned_line_is_told(qtbot: QtBot) -> None:
    doc = document()
    line = doc.add_line((1, 1), (7.3, 5.17))[0]
    draft = PatternDraft("A", ids=(line,)).with_tile((0, 0), (10, 10), 1)
    says = drawing_dialog(qtbot, doc, draft).warning.text()
    assert says.startswith("One line was turned ") and says.endswith(" from tile to tile.")


def test_it_goes_on_with_what_it_had(qtbot: QtBot) -> None:
    doc = document()
    ids = tuple(square(doc))
    dialog = drawing_dialog(qtbot, doc, PatternDraft("A", ids=ids))
    dialog.names.description.setText("Floor")
    dialog.pieces[32].click()
    dialog.tile_shown.setChecked(False)
    dialog.turn_out(ids[0])
    assert dialog.picking() is None
    dialog.pick_tile.click()
    kept = dialog.picking()
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert kept == PatternDraft(
        "A", "Floor", ids, frozenset({ids[0]}), pieces=32, tile_shown=False, pick="tile"
    )
    # A size typed is kept for other objects; their own is not.
    dialog.height_field.lineEdit().setText("70")
    dialog.pick_objects.click()
    kept = dialog.picking()
    assert kept is not None and (kept.size, kept.pick) == ((40, 70), "objects")
    again = drawing_dialog(qtbot, doc, kept)
    assert again.size_typed() == (40, 70) and again.pieces[32].isChecked()
    assert again.picking() is None and again.view.picture.tile is None


def test_the_objects_say_what_a_click_does(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = document()
    ids = tuple(square(doc))
    dialog = drawing_dialog(qtbot, doc, PatternDraft("A", ids=ids))
    said: list[str] = []
    monkeypatch.setattr(QToolTip, "showText", lambda _at, text, _of: said.append(text))
    k, zero = dialog.objects._place()
    at = QPoint(round(zero.x() + 20 * k), round(zero.y()))
    for _ in range(2):
        QApplication.sendEvent(dialog.objects, QHelpEvent(QEvent.Type.ToolTip, at, at))
        dialog.turn_out(ids[0])
    assert said == ["Click to leave it out", "Click to take it in"]


# The manager.


def opened(qtbot: QtBot, doc: CadDocument | None = None, draft: PatternDraft | None = None) -> (
    tuple[PatternsPage, list[list[str]]]
):  # fmt: skip
    kept: list[list[str]] = []
    own = HatchPattern("MINE", "One of mine", (PatternLine(0, (0, 0), 0, 3),))

    def keep(patterns: list[HatchPattern]) -> None:
        kept.append([p.name for p in patterns])

    made = PatternsPage(bundled_patterns(), [own], [], keep, None, doc, draft)
    qtbot.addWidget(made)
    return made, kept


def runs[D: QWidget](
    monkeypatch: pytest.MonkeyPatch, dialog: type[D], act: Callable[[D], object], good: bool = True
) -> None:
    """``dialog`` does ``act`` in place of the user."""

    def run(asks: D) -> int:
        act(asks)
        return QDialog.DialogCode.Accepted if good else QDialog.DialogCode.Rejected

    monkeypatch.setattr(dialog, "exec", run)


def test_new_by_lines_is_kept_and_chosen(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    dialog, kept = opened(qtbot)
    assert not dialog.new_from_drawing.isEnabled(), "without a drawing"
    dialog.search.setText("BRICK")
    dialog.turn(30)
    dialog.scale.lineEdit().setText("2")
    names: list[str] = []
    runs(monkeypatch, PatternLinesDialog, lambda asks: names.append(asks.names.name.text()))
    dialog.new_by_lines.trigger()
    assert names == ["MY-PATTERN"] and kept == [["MINE", "MY-PATTERN"]]
    chosen = dialog.gallery.pattern()
    assert chosen is not None and chosen.name == "MY-PATTERN" and dialog.is_mine(chosen)
    assert dialog.degrees() == 0 and dialog.factor() == 1
    dialog.new_by_lines.trigger()
    assert names[-1] == "MY-PATTERN-2"
    dialog.undo_link.linkActivated.emit("undo")
    assert kept[-1] == ["MINE", "MY-PATTERN"]
    runs(monkeypatch, PatternLinesDialog, lambda _asks: None, good=False)
    count = len(kept)
    dialog.new_by_lines.trigger()
    assert len(kept) == count


def test_a_double_click_changes_mine_and_copies_others(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog, kept = opened(qtbot)
    copied: list[bool] = []
    monkeypatch.setattr(PatternsPage, "duplicate", lambda _self: copied.append(True))

    def change(asks: PatternLinesDialog) -> None:
        assert asks.names.good(), "its own name is not taken"
        write(asks, 0, SPACING, "9")
        asks.names.name.setText("WIDE")

    runs(monkeypatch, PatternLinesDialog, change)
    dialog.gallery.choose("GROUND")
    assert not dialog.modify_button.isEnabled()
    dialog.gallery.itemDoubleClicked.emit(dialog.gallery.currentItem())
    assert copied == [True] and not kept
    dialog.gallery.choose("MINE")
    assert dialog.modify_button.isEnabled()
    dialog.gallery.itemDoubleClicked.emit(dialog.gallery.currentItem())
    assert copied == [True] and kept == [["WIDE"]]
    assert dialog.mine[0].lines[0].across == 9


def test_from_a_drawing_it_closes_to_pick(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = document()
    dialog, kept = opened(qtbot, doc)
    runs(monkeypatch, PatternDrawingDialog, lambda asks: asks.pick_objects.click(), good=False)
    dialog.show()
    with qtbot.waitSignal(dialog.done, timeout=0):
        dialog.new_from_drawing.trigger()
    assert dialog.picking is not None and dialog.picking.pick == "objects" and not kept
    # Opened again with it, the other dialog comes up by itself.
    draft = replace(dialog.picking, ids=tuple(square(doc)), pick=None)
    again, kept = opened(qtbot, doc, draft)
    runs(monkeypatch, PatternDrawingDialog, lambda asks: asks.names.name.setText("FLOOR"))
    again.show()
    qtbot.waitUntil(lambda: kept == [["MINE", "FLOOR"]], timeout=2000)
    assert again.picking is None


# The command.


class Picking(FakeUi):
    """The manager, asking for something to be picked each time it opens."""

    def __init__(self, *asks: PatternDraft) -> None:
        super().__init__()
        self.asks = list(asks)
        self.given: list[PatternDraft | None] = []
        self.selected: Callable[[], object] = list
        self.seen: list[object] = []

    def show_hatch_patterns(self, draft: PatternDraft | None = None) -> PatternDraft | bool:
        self.given.append(draft)
        self.seen.append(self.selected())
        return self.asks.pop(0) if self.asks else True


def with_tile(ui: FakeUi) -> tuple[Harness, CadDocument]:
    h = harness(ui)
    h.run("NEW")
    doc = h.session.active
    assert doc is not None
    square(doc)
    doc.add_text("A", (10, 10), 2, 0)
    return h, doc


def test_the_command_picks_the_objects() -> None:
    asked = PatternDraft("A", ids=(99,), out=frozenset({99}), pick="objects")
    ui = Picking(asked, asked)
    h, doc = with_tile(ui)
    steps = list(doc.undo_history)
    ui.selected = lambda: h.session.selection(doc)
    h.run("HATCHPATTERNS", "ALL", "")
    lines = {e.id for e in doc.get_entities() if e.kind == "LINE"}
    given = ui.given[1]
    assert given is not None and set(given.ids) == lines
    assert (given.name, given.out, given.pick) == ("A", frozenset(), None)
    assert "Objects a pattern cannot be made of, left out: 1." in h.messages()
    # None selected: those it had stay.
    h.run("")
    assert ui.given[2] == replace(asked, pick=None)
    assert h.of(CommandFinished)[-1].name == "HATCHPATTERNS"
    assert list(doc.undo_history) == steps and not any(ui.seen)


def test_the_command_marks_the_tile() -> None:
    ui = Picking(PatternDraft("A", ids=(1,), pick="tile"))
    h, doc = with_tile(ui)
    doc.set_units(doc.units.replace(insertion_units=6))  # Metres.
    h.run("HATCHPATTERNS")
    assert h.prompts()[-1] == "Specify first corner of the tile:"
    h.run("30,40", "30,90")
    assert h.messages()[-1] == "The tile needs a width and a height."
    h.run("10,90")
    given = ui.given[1]
    assert given is not None and given.corner == (10, 40) and given.pick is None
    assert given.size == (20_000, 50_000) and given.ids == (1,)


def test_a_pattern_is_measured_by_the_unit_that_was_said() -> None:
    doc = document()
    doc.set_units(doc.units.replace(insertion_units=4))
    line, _changes = doc.add_line((1, 1), (3, 1))
    assert strokes_of(doc, [line], 16, (1, 1)) == {line: [((0, 0), (2, 0), False)]}
    doc.set_scale_unit(6)  # It was drawn in metres.
    assert strokes_of(doc, [line], 16, (1, 1)) == {line: [((0, 0), (2000, 0), False)]}


def test_esc_while_picking_leaves_it() -> None:
    ui = Picking(PatternDraft("A", pick="tile"))
    h, _doc = with_tile(ui)
    h.run("HATCHPATTERNS")
    h.runner.cancel()
    assert h.of(CommandCancelled)[-1].name == "HATCHPATTERNS" and len(ui.given) == 1


def test_the_window_gives_the_drawing_and_the_draft(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    window.session.new_document()
    draft = PatternDraft("A", pick="tile")
    seen: list[tuple[bool, PatternDraft | None]] = []

    def run(asks: HatchManager) -> int:
        seen.append((asks.patterns.new_from_drawing.isEnabled(), asks.patterns._draft))
        asks.patterns.picking = draft
        return 0

    monkeypatch.setattr(HatchManager, "exec", run)
    assert window.show_hatch_patterns(draft) == draft
    assert seen == [(True, draft)]


def test_they_are_in_spanish(qtbot: QtBot) -> None:
    set_language("es")
    try:
        lines = PatternLinesDialog(None, "A", set())
        qtbot.addWidget(lines)
        write(lines, 0, SPACING, "0")
        assert lines.error.text() == "Fila 1, Separación: no puede ser 0."
        assert drawing_dialog(qtbot, document(), PatternDraft("A")).windowTitle() == (
            "Crear patrón desde un dibujo"
        )
    finally:
        set_language("en")
