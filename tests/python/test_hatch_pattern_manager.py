"""The Hatch Patterns manager and the user's own patterns (ADR 0070 D2,
delivery 2)."""

import logging
import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QWidget
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication
from arqstudiocad.hatch_patterns import (
    HatchPattern,
    PatternLine,
    PatternProblem,
    bundled_patterns,
    copied,
    drawing_patterns,
    free_name,
    parse_patterns,
    pictured_span,
    says_inches,
    strokes,
    usable_name,
)
from arqstudiocad.i18n import set_language
from arqstudiocad.pattern_library import PATTERNS_FILE, PatternLibrary, file_of, load, save
from arqstudiocad.ui.hatch_manager import HatchManager
from arqstudiocad.ui.hatch_patterns_page import (
    PatternNameDialog,
    PatternsPage,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.pattern_files_dialogs import (
    ExportPatternsDialog,
    ImportPatternsDialog,
    problem_text,
)
from arqstudiocad.ui.pattern_picture import AngleDial, PatternPicture, paint_pattern
from arqstudiocad.ui.pattern_texts import ALL, DRAWN, LOOKS_LIKE, MINE, described, group_names

SQUARE = [(-10, -10, 0), (10, -10, 0), (10, 10, 0), (-10, 10, 0)]


def bundled(name: str) -> HatchPattern:
    return next(p for p in bundled_patterns() if p.name == name)


def own(name: str = "MINE", about: str = "One of mine", across: float = 3) -> HatchPattern:
    return HatchPattern(name, about, (PatternLine(0, (0, 0), 0, across),))


# The patterns.


def test_the_bundled_ones_come_by_groups_and_say_their_sizes() -> None:
    patterns = bundled_patterns()
    assert {p.group for p in patterns} == set(group_names())
    real = {p.group: {q.real for q in patterns if q.group == p.group} for p in patterns}
    for group, sizes in real.items():
        assert sizes == ({None} if group == "John Hyslop" else {"real" in group}), group


def test_a_copy_keeps_the_picture_it_is_turned_to() -> None:
    pattern = bundled("BRICK-RUNNING")
    copy = copied(pattern, "MY-BRICK", "Mine", angle=0.4, scale=0.01)
    window = [[(x, y, b) for x, y, b in SQUARE]]
    straight = strokes(copy.lines, window)
    seen = strokes(pattern.lines, window, rotation=0.4, scale=0.01)
    assert straight and seen
    flat = [
        sorted((round(v, 6) for a, b in found for p in (a, b) for v in p))
        for found in (straight, seen)
    ]
    assert flat[0] == pytest.approx(flat[1], abs=1e-5)
    assert (copy.name, copy.author, copy.group) == ("MY-BRICK", "", "")
    assert copy.real is True


def test_a_copy_of_anothers_goes_on_saying_whose_it_is() -> None:
    copy = copied(bundled("MAZE-01"), "MY-MAZE", "Mine")
    again = copied(copy, "MY-MAZE-2", "Mine")
    [read], _problems = parse_patterns(file_of([again]))
    assert read.author == "John Hyslop"
    based = [c for c in read.comments if c.startswith("Based on")]
    assert based == ["Based on MAZE-01, drawn for QCAD, GPL-3.0-only"]


def test_names() -> None:
    assert usable_name("BRICK_2-a") and usable_name("X" * 34)
    for name in ("", "MY BRICK", "ÑANDÚ", "X" * 35, "A,B", "*A"):
        assert not usable_name(name), name
    assert free_name("A", set()) == "A"
    assert free_name("a", {"A", "A-2"}) == "a-3"
    long = free_name("X" * 34, {"X" * 34})
    assert long == "X" * 32 + "-2"


def test_inches_are_told_by_the_file() -> None:
    assert says_inches("; a\n ; %units=inch\n*A\n0,0,0,0,1\n")
    assert not says_inches(";%UNITS=MM\n*INCH, %UNITS=INCH\n0,0,0,0,1\n")


def test_a_picture_shows_some_of_each() -> None:
    for pattern in bundled_patterns():
        span = pictured_span(pattern.lines)
        side = span / 2
        window = [(-side, -side, 0.0), (side, -side, 0.0), (side, side, 0.0), (-side, side, 0.0)]
        found = strokes(pattern.lines, [window], limit=20_000)
        assert found is not None and len(found) >= 8, pattern.name


# The user's file.


def test_the_library_is_kept_and_read(tmp_path: Path) -> None:
    path = tmp_path / "new" / PATTERNS_FILE
    assert load(path).patterns == []
    mine = [own(), copied(bundled("MAZE-01"), "H", "Laberinto")]
    save(PatternLibrary(mine), path)
    again = load(path)
    assert again.readable
    assert [(p.name, p.description, p.author) for p in again.patterns] == [
        ("MINE", "One of mine", ""),
        ("H", "Laberinto", "John Hyslop"),
    ]


def test_a_file_with_something_wrong_is_kept_aside(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / PATTERNS_FILE
    text = "*GOOD\n0,0,0,0,1\n*BAD\n0,0,0,0,0\n"
    path.write_text(text)
    with caplog.at_level(logging.WARNING):
        library = load(path)
    assert [p.name for p in library.patterns] == ["GOOD"] and not library.readable
    assert "BAD" in caplog.text
    save(library, path)
    others = [f for f in tmp_path.iterdir() if f != path]
    assert [f.read_text() for f in others] == [text]
    save(library, path)
    assert len(list(tmp_path.iterdir())) == 2, "only the first time"


def test_what_cannot_be_kept_leaves_the_file(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("")
    with pytest.raises(OSError):
        save(PatternLibrary([own()]), tmp_path / "file" / PATTERNS_FILE)


# The drawing's.


def a_drawing(tmp_path: Path, metric: bool) -> Path:
    pairs: list[tuple[int, object]] = [
        (0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1015"),
        (9, "$MEASUREMENT"), (70, int(metric)), (0, "ENDSEC"),
        (0, "SECTION"), (2, "ENTITIES"), (0, "HATCH"), (8, "0"), (100, "AcDbEntity"),
        (100, "AcDbHatch"), (10, 0.0), (20, 0.0), (30, 0.0), (210, 0.0), (220, 0.0), (230, 1.0),
        (2, "OFFICE"), (70, 0), (71, 0), (91, 1), (92, 3), (72, 0), (73, 1), (93, 3),
        (10, 0.0), (20, 0.0), (10, 9.0), (20, 0.0), (10, 9.0), (20, 9.0), (97, 0),
        (75, 0), (76, 1), (52, 0.0), (41, 2.0), (77, 0), (78, 1),
        (53, 0.0), (43, 0.0), (44, 0.0), (45, 0.0), (46, 6.0), (79, 0), (98, 0),
        (0, "ENDSEC"), (0, "EOF"),
    ]  # fmt: skip
    path = tmp_path / f"{metric}.dxf"
    path.write_text("".join(f"{code}\n{value}\n" for code, value in pairs))
    return path


@pytest.mark.parametrize(("metric", "across"), [(True, 3), (False, 3 * 25.4)])
def test_the_drawings_are_read_in_millimetres(tmp_path: Path, metric: bool, across: float) -> None:
    document = CadApplication().open_document(str(a_drawing(tmp_path, metric)))
    [(pattern, uses)] = drawing_patterns(document)
    assert (pattern.name, uses) == ("OFFICE", 1)
    assert pattern.lines[0].across == pytest.approx(across)


# The texts.


def test_every_bundled_pattern_has_its_text() -> None:
    try:
        set_language("es")
        same = [p.name for p in bundled_patterns() if described(p) == p.description]
        assert same == ["ZIGZAG-LINES"]
        assert described(own()) == "One of mine"
        assert described(own(about="")) == "MINE"
    finally:
        set_language("en")
    # In English, as the file has it.
    assert all(described(p) == p.description for p in bundled_patterns())
    assert set(LOOKS_LIKE) <= {p.name for p in bundled_patterns()}


def test_every_problem_has_its_text() -> None:
    kinds = ("name", "repeated", "empty", "loose", "short", "number", "spacing")
    said = {problem_text(PatternProblem(7, kind)) for kind in kinds}
    assert len(said) == len(kinds) and all("7" in text for text in said)


# The manager.


class Shelf:
    """Where the manager keeps the user's patterns."""

    def __init__(self) -> None:
        self.kept: list[list[str]] = []
        self.full = False

    def keep(self, patterns: list[HatchPattern]) -> None:
        if self.full:
            raise OSError("no room")
        self.kept.append([p.name for p in patterns])


@pytest.fixture
def shelf() -> Shelf:
    return Shelf()


@pytest.fixture
def dialog(qtbot: QtBot, shelf: Shelf) -> PatternsPage:
    mine = [own(), copied(bundled("MAZE-01"), "MY-MAZE", "Labyrinth of mine")]
    drawn = [(own("OFFICE", ""), 3), (own("BRICK-RUNNING"), 2), (own("MINE"), 1)]
    made = PatternsPage(bundled_patterns(), mine, drawn, shelf.keep)
    qtbot.addWidget(made)
    return made


def counts(dialog: PatternsPage) -> dict[str, int]:
    return {key: int(row.text(1)) for key, row in dialog.groups.rows.items()}


def names(dialog: PatternsPage) -> list[str]:
    return [p.name for p in dialog.gallery.patterns()]


def chosen(dialog: PatternsPage) -> str:
    pattern = dialog.gallery.pattern()
    assert pattern is not None
    return pattern.name


def answer(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    about: str = "",
    marks: dict[str, bool] | None = None,
) -> list[tuple[str, list[tuple[str, bool]]]]:
    """Types ``name`` in the dialog that asks for one; what it proposed."""
    asked: list[tuple[str, list[tuple[str, bool]]]] = []

    def reply(
        _self: object, _title: str, _go: str, was: str, _about: str, _taken: object,
        checks: list[tuple[str, bool]] = [],  # noqa: B006
    ) -> tuple[str, str, list[bool]]:  # fmt: skip
        asked.append((was, list(checks)))
        on = [(marks or {}).get(text.split()[1], was_on) for text, was_on in checks]
        return name, about, on

    monkeypatch.setattr(PatternsPage, "ask_name", reply)
    return asked


def test_the_groups_count_what_is_found(dialog: PatternsPage) -> None:
    every = len(bundled_patterns()) + 3  # the drawing's two repeated are not shown
    assert counts(dialog)[ALL] == every == len(names(dialog))
    assert counts(dialog)[MINE] == 2 and counts(dialog)[DRAWN] == 1
    dialog.groups.setCurrentItem(dialog.groups.rows[MINE])
    assert names(dialog) == ["MINE", "MY-MAZE"]
    dialog.search.setText("maze")
    assert names(dialog) == ["MY-MAZE"]
    assert counts(dialog)[ALL] == 3 and counts(dialog)["John Hyslop"] == 2
    assert dialog.count.text() == f"1 of {every}"
    dialog.search.setText("nothing like it")
    assert names(dialog) == [] and not dialog.nothing.isHidden()
    assert not dialog.duplicate_button.isEnabled()


def test_it_is_found_by_the_name_autocad_gives_one_like_it(dialog: PatternsPage) -> None:
    dialog.search.setText("earth")
    assert "GROUND" in names(dialog)
    badges = {
        dialog.gallery.item(row).data(Qt.ItemDataRole.UserRole + 1)
        for row in range(dialog.gallery.count())
    }
    assert "≈ EARTH" in badges
    dialog.gallery.choose("GROUND")
    assert dialog.fact["like"].text() == "Like EARTH"


def test_like_which_of_autocad_is_said_when_there_is_one(dialog: PatternsPage) -> None:
    for name, seen in ((next(iter(LOOKS_LIKE)), True), ("MINE", False)):
        dialog.gallery.choose(name)
        assert dialog.facts.isRowVisible(dialog.fact["like"]) is seen


def test_only_the_users_can_be_changed(dialog: PatternsPage) -> None:
    for button in (dialog.modify_button, dialog.rename_button, dialog.delete_button):
        assert not button.isEnabled() and "duplicate" in button.toolTip()
    assert dialog.duplicate_button.isEnabled()
    dialog.gallery.choose("MY-MAZE")
    assert dialog.rename_button.isEnabled() and dialog.delete_button.isEnabled()
    assert dialog.fact["author"].text() == "You, from one by John Hyslop"
    dialog.gallery.choose("OFFICE")
    assert not dialog.rename_button.isEnabled()
    assert dialog.fact["uses"].text() == "Hatches with it: 3"
    # What comes with a later delivery is there, not enabled.
    assert not dialog.hatch_button.isEnabled(), "no drawing to hatch in"


def test_it_turns_by_any_angle(dialog: PatternsPage) -> None:
    dialog.angle.lineEdit().setText("22.5")
    assert dialog.picture.angle == pytest.approx(math.radians(22.5))
    dialog.angle.lineEdit().setText("-30")
    assert dialog.degrees() == 330
    dialog.angle.lineEdit().setText("abc")
    assert dialog.degrees() == 330, "the last good one"
    dialog.angles[45].click()
    assert dialog.degrees() == 45 and dialog.angles[45].isChecked()
    assert not dialog.angles[0].isChecked()
    dialog.scale.lineEdit().setText("0")
    assert dialog.picture.scale == 1
    dialog.scale.lineEdit().setText("2.5")
    assert dialog.picture.scale == 2.5
    # It stays from one pattern to the next.
    dialog.gallery.choose("MINE")
    assert dialog.picture.angle == pytest.approx(math.radians(45))


def test_the_arrows_go_around_the_circle(dialog: PatternsPage) -> None:
    dialog.angle.lineEdit().setText("359.5")
    dialog.angle.stepBy(1)
    assert dialog.angle.lineEdit().text() == "0.5"
    dialog.angle.stepBy(-1)
    assert dialog.degrees() == 359.5


def test_a_copy_is_kept_as_it_is_seen(
    dialog: PatternsPage, shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog.gallery.choose("BRICK-RUNNING")
    dialog.turn(30)
    dialog.scale.lineEdit().setText("2")
    asked = answer(monkeypatch, "SITE", "Of the site")
    dialog.duplicate()
    assert asked == [
        ("BRICK-RUNNING-2", [("Keep it turned 30°", True), ("Keep it at scale 2", False)])
    ]
    assert shelf.kept == [["MINE", "MY-MAZE", "SITE"]]
    assert chosen(dialog) == "SITE"
    straight, copy = bundled("BRICK-RUNNING").lines[0], dialog.mine[-1].lines[0]
    assert copy.angle - straight.angle == pytest.approx(math.radians(30))
    assert copy.across == straight.across
    # Not turned twice; the scale it does not have goes on.
    assert dialog.degrees() == 0 and dialog.factor() == 2
    dialog.undo_link.linkActivated.emit("undo")
    assert shelf.kept[-1] == ["MINE", "MY-MAZE"] == [p.name for p in dialog.mine]
    assert chosen(dialog) == "BRICK-RUNNING" and dialog.undo_link.isHidden()


def test_a_copy_can_be_left_straight(dialog: PatternsPage, monkeypatch: pytest.MonkeyPatch) -> None:
    dialog.gallery.choose("BRICK-RUNNING")
    dialog.turn(30)
    dialog.scale.lineEdit().setText("2")
    answer(monkeypatch, "SITE", marks={"it": False})
    dialog.duplicate()
    assert dialog.mine[-1].lines == bundled("BRICK-RUNNING").lines
    assert dialog.degrees() == 30


def test_a_copy_made_from_a_search_is_shown(
    dialog: PatternsPage, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = bundled("GROUND").group
    dialog.groups.setCurrentItem(dialog.groups.rows[group])
    dialog.search.setText("earth")
    answer(monkeypatch, "MY-GROUND")
    dialog.duplicate()
    assert dialog.search.text() == "" and dialog.groups.group() == MINE
    assert chosen(dialog) == "MY-GROUND"


def test_one_is_renamed_and_deleted(
    dialog: PatternsPage, shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog.gallery.choose("MY-MAZE")
    answer(monkeypatch, "TOOTH", "Another")
    dialog.rename()
    assert shelf.kept == [["MINE", "TOOTH"]]
    assert dialog.mine[1].author == "John Hyslop" and dialog.title.text() == "Another"
    questions: list[str] = []
    said = False

    def confirm(_self: object, question: str) -> bool:
        questions.append(question)
        return said

    monkeypatch.setattr(PatternsPage, "confirm", confirm)
    dialog.delete()
    assert len(shelf.kept) == 1 and "TOOTH" in questions[0]
    said = True
    dialog.delete()
    assert shelf.kept[-1] == ["MINE"]
    # A bundled one is neither, whatever key is pressed.
    dialog.gallery.choose("GROUND")
    dialog.delete()
    dialog.rename()
    assert len(shelf.kept) == 2
    dialog.undo()
    dialog.undo()
    assert [p.name for p in dialog.mine] == ["MINE", "MY-MAZE"]


def test_what_is_not_saved_does_not_change(
    dialog: PatternsPage, shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    warned: list[str] = []
    monkeypatch.setattr(PatternsPage, "_warn", lambda _self, text: warned.append(text))
    answer(monkeypatch, "SITE")
    shelf.full = True
    dialog.duplicate()
    assert "no room" in warned[0]
    assert len(dialog.mine) == 2 and dialog.undo_link.isHidden()
    shelf.full = False
    dialog.duplicate()
    shelf.full = True
    dialog.undo()
    assert len(warned) == 2 and len(dialog.mine) == 3 and not dialog.undo_link.isHidden()


def test_a_name_is_checked_as_it_is_typed(qtbot: QtBot) -> None:
    asks = PatternNameDialog("Duplicate", "Go", "A-2", "What", ["a", "B"])
    qtbot.addWidget(asks)
    assert asks.go.isEnabled() and asks.names.error.text() == ""
    for name, says in (("", "Type"), ("two words", "34"), ("b", "Another"), ("A", "Another")):
        asks.names.name.setText(name)
        assert says in asks.names.error.text() and not asks.go.isEnabled(), name
    asks.names.name.setText(" mine ")
    assert asks.go.isEnabled() and asks.names.values() == ("MINE", "What")


# Files.

FILE = """;%UNITS=INCH
*ROOF, A roof
0, 0,0, 0,2, 1,-1
*MINE, Another
0, 0,0, 0,1
*WALL, Wrong
0, 0,0, 0,0
"""


def test_patterns_are_imported(
    dialog: PatternsPage, shelf: Shelf, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "office.pat"
    path.write_text(FILE)
    monkeypatch.setattr(PatternsPage, "ask_import_path", lambda _self: path)
    inches = True

    def run(asks: ImportPatternsDialog) -> int:
        rows = [asks.list.item(row).text() for row in range(asks.list.count())]
        assert rows[0] == "ROOF\nA roof" and "MINE-2" in rows[1]
        assert rows[2].startswith("WALL\nLine 7: ")
        assert not asks.list.item(2).flags() & Qt.ItemFlag.ItemIsEnabled
        assert asks.go.text() == "Import 2" and asks.inches.isChecked()
        asks.list.item(1).setCheckState(Qt.CheckState.Unchecked)
        assert asks.go.text() == "Import 1"
        if not inches:
            asks.millimetres.click()
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(ImportPatternsDialog, "exec", run)
    dialog.import_patterns()
    assert shelf.kept == [["MINE", "MY-MAZE", "ROOF"]]
    line = dialog.mine[-1].lines[0]
    assert (line.across, *line.dashes) == pytest.approx((50.8, 25.4, -25.4))
    assert chosen(dialog) == "ROOF"
    dialog.undo()
    inches = False
    dialog.import_patterns()
    assert dialog.mine[-1].lines[0].across == 2


def test_two_that_would_get_the_same_name_do_not(qtbot: QtBot) -> None:
    patterns = [own("A"), own("A-2")]
    asks = ImportPatternsDialog("f", patterns, [], {"A"}, False)
    qtbot.addWidget(asks)
    assert [p.name for p in asks.chosen()] == ["A-2", "A-2-2"]


def test_a_file_that_is_none_is_told(
    dialog: PatternsPage, shelf: Shelf, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    warned: list[str] = []
    monkeypatch.setattr(PatternsPage, "_warn", lambda _self, text: warned.append(text))
    path = tmp_path / "none.pat"
    monkeypatch.setattr(PatternsPage, "ask_import_path", lambda _self: path)
    dialog.import_patterns()
    path.write_text("; nothing\n")
    dialog.import_patterns()
    assert ["none.pat" in text for text in warned] == [True, True] and shelf.kept == []


def test_patterns_are_exported(
    dialog: PatternsPage, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "out.pat"
    monkeypatch.setattr(PatternsPage, "ask_export_path", lambda _self: path)
    offered: list[list[str]] = []

    def run(asks: ExportPatternsDialog) -> int:
        items = [asks.list.item(row) for row in range(asks.list.count())]
        offered.append([item.text().split("\n")[0] for item in items])
        assert asks.text.toPlainText() == asks.contents()
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(ExportPatternsDialog, "exec", run)
    dialog.gallery.choose("MAZE-01")
    dialog.export_patterns()
    text = path.read_text()
    assert "%UNITS=MM" in text and "Based on MAZE-01" in text and "*MINE" not in text
    dialog.gallery.choose("MINE")
    dialog.export_patterns()
    patterns, problems = parse_patterns(path.read_text())
    assert [p.name for p in patterns] == ["MINE", "MY-MAZE"] and problems == []
    assert offered == [["MAZE-01", "MINE", "MY-MAZE"], ["MINE", "MY-MAZE"]]
    assert b"\r\n" in path.read_bytes()


# The pictures.


def painted(pattern: HatchPattern, span: float, **how: float) -> tuple[QImage, bool]:
    image = QImage(100, 100, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    whole = paint_pattern(
        painter,
        QRect(0, 0, 100, 100),
        pattern,
        span,
        QColor("black"),
        **how,  # type: ignore[arg-type]
    )
    painter.end()
    return image, whole


def dark(image: QImage, x: int, y: int) -> bool:
    return any(image.pixelColor(x, y + d).lightness() < 200 for d in (-1, 0, 1))


def test_a_pattern_is_painted_where_it_is() -> None:
    level = own(across=5)  # at 0 and, up and down, each 5: 50 pixels
    image, whole = painted(level, 10)
    assert whole and dark(image, 20, 50) and not dark(image, 20, 30)
    turned, _whole = painted(level, 10, angle=math.pi / 2)
    assert dark(turned, 50, 20) and not dark(turned, 20, 50)
    _image, whole = painted(own(across=1e-5), 10)
    assert not whole


def move(widget: QWidget, x: float, y: float) -> None:
    at, left = QPointF(x, y), Qt.MouseButton.LeftButton
    none = Qt.KeyboardModifier.NoModifier
    kind = QEvent.Type.MouseMove
    QApplication.sendEvent(widget, QMouseEvent(kind, at, at, left, left, none))


def test_the_picture_zooms_where_the_pointer_is(qtbot: QtBot) -> None:
    picture = PatternPicture()
    qtbot.addWidget(picture)
    picture.resize(240, 240)
    picture.show_pattern(own(across=5))
    before = picture.span
    at = QPointF(150, 60)

    def under() -> tuple[float, float]:
        unit, (x, y) = picture.span / 240, picture._middle
        return x + (at.x() - 120) * unit, y - (at.y() - 120) * unit

    there = under()
    picture.zoom(0.5, at)
    assert picture.span == before / 2 and under() == pytest.approx(there)
    QTest.mousePress(picture, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    was, unit = picture._middle, picture.span / 240
    move(picture, 120, 90)
    moved = picture._middle
    assert moved == pytest.approx((was[0] - 20 * unit, was[1] - 10 * unit))
    QTest.mouseRelease(picture, Qt.MouseButton.LeftButton, pos=QPoint(120, 90))
    move(picture, 10, 10)
    assert picture._middle == moved
    picture.fit()
    assert picture.span == before and picture._middle == (0, 0)


def test_the_dial_is_turned_with_the_mouse(qtbot: QtBot) -> None:
    dial = AngleDial()
    qtbot.addWidget(dial)
    turned: list[float] = []
    dial.turned.connect(turned.append)
    left, shift = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier
    QTest.mouseClick(dial, left, pos=QPoint(32, 4))
    QTest.mouseClick(dial, left, pos=QPoint(60, 50))
    QTest.mouseClick(dial, left, shift, pos=QPoint(60, 50))
    assert turned == [90, 327, 330]


# The window.


def test_the_command_opens_it_and_keeps_the_users(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / PATTERNS_FILE
    save(PatternLibrary([own()]), path)
    window = MainWindow(patterns_file=path, ui=QuietUi())
    qtbot.addWidget(window)
    opened: list[HatchManager] = []

    def run(asks: HatchManager) -> int:
        opened.append(asks)
        asks.patterns.gallery.choose("GROUND")
        asks.patterns.duplicate()
        return 0

    monkeypatch.setattr(HatchManager, "exec", run)
    answer(monkeypatch, "SOIL")
    assert window.show_hatch_patterns(), "without a drawing"
    assert [p.name for p in load(path).patterns] == ["MINE", "SOIL"]
    # Another window of the application changed them.
    save(PatternLibrary([own("OTHER")]), path)
    window.show_hatch_patterns()
    assert [p.name for p in load(path).patterns] == ["OTHER", "SOIL"]


def test_without_a_file_they_last_as_the_window(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    seen: list[int] = []

    def run(asks: HatchManager) -> int:
        seen.append(len(asks.patterns.mine))
        asks.patterns.duplicate()
        return 0

    monkeypatch.setattr(HatchManager, "exec", run)
    answer(monkeypatch, "SOIL")
    window.show_hatch_patterns()
    window.show_hatch_patterns()
    assert seen == [0, 1]


def test_no_button_closes_it_with_enter(dialog: PatternsPage) -> None:
    """Enter in the search is not a button's."""
    assert not any(b.autoDefault() or b.isDefault() for b in dialog.findChildren(QPushButton))
