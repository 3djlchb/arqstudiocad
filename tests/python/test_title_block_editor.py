"""The window that writes a title block (ADR 0074 D13), and what it does in the
templates and in the sheets of the drawing."""

from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot
from test_own_templates import answers, edits, group_of, pick
from test_page_setups import USUAL, World
from test_plot_window import of
from test_title_blocks import made, texts, write

from arqstudiocad.core import CadLayout, CadLine, CadPage
from arqstudiocad.sheet_templates import SheetTemplate
from arqstudiocad.template_draft import TemplateDraft
from arqstudiocad.title_blocks import FRAME, LINES, every_title, own_titles, said_of
from arqstudiocad.title_draft import Point
from arqstudiocad.title_placing import in_front, take_off
from arqstudiocad.ui.dialog_look import Choice, NumberField
from arqstudiocad.ui.page_setups_dialog import PageSetupsDialog
from arqstudiocad.ui.sheet_template_editor import SheetTemplateEditor
from arqstudiocad.ui.title_block_editor import TitleBlockEditor
from arqstudiocad.ui.title_view import Tool

LEFT = Qt.MouseButton.LeftButton


class Bench:
    """The window over the drawing of ``world``."""

    def __init__(
        self,
        world: World,
        qtbot: QtBot,
        now: SheetTemplate | None = None,
        start: SheetTemplate | None = None,
        used: tuple[str, ...] = (),
    ) -> None:
        tools = world.tools()
        self.editor = TitleBlockEditor(
            world.document,
            tools,
            every_title(tools.templates),
            "Mine" if now is None else now.name,
            now,
            start,
            used,
        )
        qtbot.addWidget(self.editor, before_close_func=lambda editor: editor.done(0))
        self.editor.show()
        self.view, self.qtbot = self.editor.view, qtbot
        self.settle()

    def settle(self) -> None:
        self.qtbot.waitUntil(lambda: self.view.settled, timeout=10000)

    def pixel(self, point: Point) -> QPoint:
        return self.view.pixel_of(point).toPoint()

    def click(self, *points: Point) -> None:
        for point in points:
            QTest.mouseClick(self.view, LEFT, pos=self.pixel(point))

    def drag(self, start: Point, end: Point) -> None:
        QTest.mousePress(self.view, LEFT, pos=self.pixel(start))
        QTest.mouseMove(self.view, self.pixel(end))
        QTest.mouseRelease(self.view, LEFT, pos=self.pixel(end))

    @property
    def lines(self) -> list[tuple[Point, Point]]:
        return [
            (each.geometry.start, each.geometry.end)
            for each in self.editor.draft.parts
            if isinstance(each.geometry, CadLine)
        ]

    @property
    def words(self) -> list[str]:
        return [each.text.content for each in self.editor.draft.parts if each.text is not None]


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def type_in(field: NumberField, text: str) -> None:
    field.setFocus()
    field.lineEdit().selectAll()
    QTest.keyClicks(field.lineEdit(), text)
    QTest.keyClick(field, Qt.Key.Key_Return)


def pick_row(choice: Choice, row: int) -> None:
    choice.setCurrentIndex(row)
    choice.activated.emit(row)


# Drawing it


def test_lines_are_drawn_and_take_what_is_near(world: World, qtbot: QtBot) -> None:
    bench = Bench(world, qtbot)
    editor, view = bench.editor, bench.view
    assert editor.tools[Tool.CHOOSE].isChecked() and not editor.undo.isEnabled()
    assert editor.said.text() == "Choose a line, a text or a piece of data."
    editor.tools[Tool.LINE].click()
    assert editor.said.text() == "First point."
    # The left edge takes it, and a line that hardly leans is straight.
    bench.click((0.6, 20.1))
    assert editor.said.text() == "Next point; Esc ends the line."
    bench.click((89.8, 21.0), (90.3, 0.5))
    assert bench.lines == [((0.0, 20.0), (90.0, 20.0)), ((90.0, 20.0), (90.0, 0.0))]
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert editor.said.text() == "First point." and editor.tools[Tool.LINE].isChecked()
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert editor.tools[Tool.CHOOSE].isChecked()
    # Off the paper, it stays on it.
    editor.tools[Tool.LINE].click()
    bench.click((150.0, 40.0), (150.0, 60.0))
    assert bench.lines[-1] == ((150.0, 40.0), (150.0, 50.0))
    QTest.mouseClick(view, Qt.MouseButton.RightButton)
    assert not view.started
    editor.undo.click()
    assert len(bench.lines) == 2


def test_a_rectangle_is_four_lines(world: World, qtbot: QtBot) -> None:
    bench = Bench(world, qtbot)
    bench.editor.tools[Tool.RECTANGLE].click()
    assert bench.editor.said.text() == "First corner."
    bench.click((10.0, 10.0))
    assert bench.editor.said.text() == "Opposite corner."
    bench.click((60.0, 10.2))
    assert bench.lines == [], "it has no height"
    bench.click((60.0, 30.0))
    corners = [(10.0, 10.0), (60.0, 10.0), (60.0, 30.0), (10.0, 30.0)]
    assert bench.lines == list(zip(corners, corners[1:] + corners[:1], strict=True))
    QTest.keyClick(bench.view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert bench.lines == [], "one step"


def test_texts_and_data_are_written(world: World, qtbot: QtBot) -> None:
    bench = Bench(world, qtbot)
    editor = bench.editor
    editor.tools[Tool.TEXT].click()
    bench.click((20.0, 30.0))
    assert bench.words == ["Text"] and bench.view.tool is Tool.CHOOSE
    assert not editor.text.isHidden() and editor.line.isHidden()
    assert editor.kind.currentText() == "Fixed text"
    editor.content.setText("Client")
    editor.content.editingFinished.emit()
    editor.tools[Tool.DATUM].click()
    assert editor.said.text() == "Where the data starts: it is written on each sheet."
    bench.click((20.0, 10.0))
    editor.content.setText("  ")
    editor.content.editingFinished.emit()
    assert bench.words == ["Client", "Data"], "it says something"
    assert editor.said.text() == "Drag it, change it at the right, or press Delete."
    editor.content.setText("Who")
    editor.content.editingFinished.emit()
    assert bench.words == ["Client", "Who"]
    assert editor.kind.currentText() == "Data written on each sheet"
    type_in(editor.letters, "8")
    type_in(editor.at_x, "25")
    type_in(editor.at_y, "12.5")
    (_, who) = editor.draft.parts
    assert who.text is not None and who.text.height == 8.0 and who.text.anchor == (25.0, 12.5)
    pick_row(editor.kind, 0)
    assert not any(map(editor.draft.is_datum, editor.draft.parts))
    pick_row(editor.kind, 1)
    assert [editor.draft.is_datum(each) for each in editor.draft.parts] == [False, True]
    while editor.undo.isEnabled():
        editor.undo.click()
    assert bench.view.chosen is None and not editor.remove.isEnabled()


def test_a_part_is_chosen_moved_changed_and_removed(world: World, qtbot: QtBot) -> None:
    bench = Bench(world, qtbot)
    editor, view = bench.editor, bench.view
    editor.draft.add_lines([(40.0, 0.0), (40.0, 50.0)])
    view.follow()
    bench.click((100.0, 25.0))
    assert view.chosen is None and not editor.remove.isEnabled() and editor.line.isHidden()
    bench.drag((40.3, 25.0), (50.2, 25.0))
    assert bench.lines == [((50.0, 0.0), (50.0, 50.0))]
    assert not editor.line.isHidden() and editor.text.isHidden()
    assert editor.from_x.lineEdit().text() == "50"
    type_in(editor.to_y, "30")
    assert bench.lines == [((50.0, 0.0), (50.0, 30.0))]
    pick_row(editor.thick, 1)
    assert [each.layer for each in editor.draft.parts] == [FRAME]
    bench.click((100.0, 25.0), (50.0, 25.0))
    assert editor.thick.currentText() == "Thick"
    pick_row(editor.thick, 0)
    assert [each.layer for each in editor.draft.parts] == [LINES]
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert bench.lines == [] and view.chosen is None and editor.line.isHidden()
    editor.undo.click()
    bench.click((50.0, 10.0))
    editor.remove.click()
    assert bench.lines == []


def test_the_paper_is_moved_and_zoomed(world: World, qtbot: QtBot) -> None:
    bench = Bench(world, qtbot)
    before = bench.view.pixel_of((0.0, 0.0))
    at = bench.pixel((90.0, 25.0))
    QTest.mousePress(bench.view, LEFT, pos=at)
    QTest.mouseMove(bench.view, at + QPoint(30, 10))
    QTest.mouseRelease(bench.view, LEFT, pos=at + QPoint(30, 10))
    assert bench.view.pixel_of((0.0, 0.0)) == before + QPointF(30, 10)
    assert bench.editor.draft.parts == []
    point = bench.view.point_at(QPointF(at))
    assert bench.view.pixel_of(point).toPoint() == at


def test_its_size_and_its_place(world: World, qtbot: QtBot) -> None:
    bench = Bench(world, qtbot)
    editor = bench.editor
    assert editor.corner.isChecked() and editor.wide.lineEdit().text() == "180"
    type_in(editor.wide, "390")
    type_in(editor.high, "28")
    editor.strip.click()
    assert editor.draft.size == (390.0, 28.0) and editor.draft.strip
    type_in(editor.high, "2")
    assert editor.draft.size == (390.0, 28.0)
    assert editor.said.text() == "From 10 to 1200 mm." and editor.ok.isEnabled()
    assert editor.high.lineEdit().text() == "28"
    editor.wide.setFocus()
    editor.wide.stepUp()
    assert editor.draft.size == (400.0, 28.0), "a step is done at once"


# Its start and its end


def test_what_one_starts_as(world: World, qtbot: QtBot) -> None:
    document = world.document
    line, _ = document.add_line((0.0, 0.0), (100.0, 0.0))
    other, _ = document.add_line((0.0, 0.0), (0.0, 40.0))
    document.define_block("Town", (0.0, 0.0), [line, other], units=4)
    small, _ = document.add_line((0.0, 0.0), (1.0, 0.0))
    document.define_block("Speck", (0.0, 0.0), [small], units=4)
    tools = world.tools().templates
    office = made(tools)
    before = document.undo_history
    bench = Bench(world, qtbot, start=office)
    editor = bench.editor
    assert editor.base.currentText() == "Office" and bench.words == ["Client", "Who"]
    rows = [editor.base.itemText(row) for row in range(editor.base.count())]
    ours = ["Title block", "Title block along the foot"]
    assert rows == ["Nothing", "Office", *ours, "Block Speck", "Block Town"]
    pick_row(editor.base, 5)
    assert editor.draft.size == pytest.approx((100.0, 40.0)) and len(bench.lines) == 2
    pick_row(editor.base, 4)
    assert "cannot measure" in editor.said.text() and len(bench.lines) == 2
    pick_row(editor.base, 0)
    assert editor.draft.parts == [] and "cannot" not in editor.said.text()
    editor.cancel.click()
    assert document.undo_history == before and editor.made is None
    assert world.application.document_ids() == [document.id]


def test_it_is_kept_with_a_name_of_its_own(
    world: World, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    titles = own_titles(world.tools().templates)
    office = made(world.tools().templates)
    bench = Bench(world, qtbot, used=("Plan", "Roof"))
    editor = bench.editor
    assert editor.used.text() == "Used by: Plan, Roof."
    editor.name.selectAll()
    QTest.keyClicks(editor.name, "office")
    assert editor.said.text() == "There is another by that name." and not editor.ok.isEnabled()
    editor.name.clear()
    QTest.keyClicks(editor.name, "Studio")
    editor.ok.click()
    assert editor.made is not None and editor.made.name == "Studio"
    assert [each.name for each in titles.own()] == ["Office", "Studio"]
    # One changed keeps its place, called as is wanted.
    bench = Bench(world, qtbot, now=office)
    assert bench.editor.base.isHidden() and "Office" in bench.editor.windowTitle()
    assert bench.editor.used.text() == "Nothing uses it yet."
    bench.editor.name.setText("Workshop")
    bench.editor.ok.click()
    assert [each.name for each in titles.own()] == ["Studio", "Workshop"]
    monkeypatch.setattr(Path, "mkdir", _refuse)
    bench = Bench(world, qtbot)
    bench.editor.ok.click()
    assert bench.editor.isVisible() and "could not be kept" in bench.editor.said.text()
    bench.editor.cancel.click()


def _refuse(*_args: object, **_options: object) -> None:
    raise OSError("the disk is full")


def test_enter_writes_a_number_and_does_not_close_it(world: World, qtbot: QtBot) -> None:
    editor = Bench(world, qtbot).editor
    editor.wide.setFocus()
    editor.wide.lineEdit().selectAll()
    QTest.keyClicks(editor.wide.lineEdit(), "200")
    QTest.keyClick(editor.wide, Qt.Key.Key_Return)
    assert editor.draft.size == (200.0, 50.0) and editor.isVisible()


def test_closing_it_asks_before_losing_something(
    world: World, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    answer = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]

    def question(_parent: object, _title: str, text: str) -> QMessageBox.StandardButton:
        asked.append(text)
        return answer.pop(0)

    monkeypatch.setattr(QMessageBox, "question", question)
    bench = Bench(world, qtbot)
    bench.editor.close()
    assert not bench.editor.isVisible() and asked == []
    bench = Bench(world, qtbot)
    bench.editor.tools[Tool.LINE].click()
    bench.click((10.0, 10.0), (50.0, 10.0))
    bench.editor.close()
    assert bench.editor.isVisible() and asked == ["Close without saving the title block?"]
    bench.editor.cancel.click()
    assert not bench.editor.isVisible() and len(asked) == 2


# In the templates and in the sheets


def writes(
    monkeypatch: pytest.MonkeyPatch, *does: Callable[[TitleBlockEditor], None]
) -> list[TitleBlockEditor]:
    """Has the window do each of ``does`` and be accepted."""
    left, seen = list(does), []

    def run(editor: TitleBlockEditor) -> int:
        seen.append(editor)
        editor.show()
        left.pop(0)(editor)
        if editor.isVisible():
            editor.ok.click()
        return editor.result()

    monkeypatch.setattr(TitleBlockEditor, "exec", run)
    return seen


def choose_title(editor: SheetTemplateEditor, name: str) -> None:
    row = editor.titles.findText(name)
    assert row >= 0, name
    pick_row(editor.titles, row)


def foot_of(sheet: CadLayout) -> float:
    """Where the foot of its paper is: under what is printed."""
    assert sheet.paper is not None
    return sheet.paper.min[1]


def frames(editor: SheetTemplateEditor) -> list[tuple[float, float]]:
    """The lowest and the highest that each viewport is."""
    views = editor.draft.document.layout_viewports(editor.draft.sheet.id)
    foot = foot_of(editor.draft.sheet)
    return [
        (
            round(each.center[1] - each.height / 2 - foot, 3),
            round(each.center[1] + each.height / 2 - foot, 3),
        )
        for each in views
    ]


def test_a_template_is_given_one(
    world: World, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    made(world.tools().templates)
    dialog = group_of(world, qtbot)

    def change(editor: SheetTemplateEditor) -> None:
        editor.base.setCurrentIndex(editor.base.findData("nothing"))
        editor.base.activated.emit(editor.base.currentIndex())
        assert editor.titles.currentText() == "None"
        assert not editor.edit_title.isEnabled() and not editor.remove_title.isEnabled()
        choose_title(editor, "Office")
        assert editor.edit_title.isEnabled() and editor.remove_title.isEnabled()
        high = editor.draft.page.paper[0][1]
        assert frames(editor) == [(55.0, high - 15.0)], "its viewport makes room"
        assert editor.side.notice_bar.isHidden()
        choose_title(editor, "Title block")
        assert editor.edit_title.isEnabled() and not editor.remove_title.isEnabled()
        assert frames(editor) == [(57.0, high - 15.0)]
        pick_row(editor.titles, 0)
        assert editor.draft.title is None and editor.draft.document.block_names == []
        choose_title(editor, "Office")
        editor.name.setText("Plan")

    edits(monkeypatch, change)
    dialog.templates.new.click()
    pick(dialog, "Plan")
    # A sheet of the drawing where somebody drew is not covered.
    world.document.bring_to_front(world.first)
    world.document.add_line((0.0, 0.0), (9.0, 9.0))
    name = of(world.document, world.first).name
    dialog.templates.use.click()
    assert dialog.notice.text() == f"Without its title block, over what is drawn: {name}."
    assert said_of(world.document, world.first) is None


def test_a_sheet_is_given_that_of_a_template(world: World, qtbot: QtBot) -> None:
    document, tools = world.document, world.tools().templates
    template(world, "Plan", made(tools))
    empty(world)
    dialog = group_of(world, qtbot)
    pick(dialog, "Plan")
    before = document.undo_history
    dialog.templates.use.click()
    said = said_of(document, world.first)
    assert said is not None and said.name == "Office"
    assert len(document.undo_history) == len(before) + 1
    # Another page moves it, and in the same step.
    write(document, world.first, "Ana", "Who")
    before = document.undo_history
    document.put_page_setup("Large", _large())
    dialog._fill("Large")
    dialog.do("Large", "", lambda d: d.use_page_setup([world.first], "Large"))
    said = said_of(document, world.first)
    assert said is not None and said.paper == (594.0, 420.0)
    assert [each for each, _ in texts(document, world.first)] == ["Ana"]
    assert len(document.undo_history) == len(before) + 2
    # One that is in the bin is told of.
    own_titles(tools).own()[0].path.unlink()
    pick(dialog, "Plan")
    dialog.templates.use.click()
    assert dialog.notice.text() == "The title block Office is not among yours."


def _large() -> CadPage:
    return CadPage((594.0, 420.0), (0.0, 0.0, 0.0, 0.0))


def template(world: World, name: str, title: SheetTemplate) -> SheetTemplate:
    draft = TemplateDraft(world.tools().templates, name, USUAL)
    draft.set_title(title)
    try:
        return world.templates.save(draft.document, name)
    finally:
        draft.close()


def empty(world: World) -> None:
    """Leaves the sheets of the drawing with nothing."""
    for layout in (world.first, world.second):
        world.document.bring_to_front(layout)
        ids = [each.id for each in world.document.get_entities()]
        if ids:
            world.document.delete_entities(ids)


def test_a_viewport_on_the_paper_may_be_under_it(world: World, qtbot: QtBot) -> None:
    """One that is all in what is printed, and over the title block."""
    document = world.document
    template(world, "Plan", made(world.tools().templates))
    empty(world)
    dialog = group_of(world, qtbot)
    pick(dialog, "Plan")
    dialog.templates.use.click()
    assert "Block" not in dialog.notice.text() and not dialog.fit.isVisible()
    take_off(document, world.first)
    paper = of(document, world.first).printable
    assert paper is not None
    with in_front(document, world.first):
        document.add_viewports([(paper.min, paper.max)])
    assert document.viewports_cut(world.first) == []
    dialog.templates.use.click()
    assert dialog.notice.text() == "Viewports over the title block or out of its frame: 1."
    # The blocks of the sheets are no beginning for another.
    editor = Bench(world, qtbot).editor
    rows = [editor.base.itemText(row) for row in range(editor.base.count())]
    assert "Block Office" not in rows and "Block Frame A4" not in rows
    assert not any(each.startswith("Block ") for each in rows)


def test_viewports_under_it_are_told_of_and_fitted(world: World, qtbot: QtBot) -> None:
    document = world.document
    template(world, "Plan", made(world.tools().templates))
    empty(world)
    document.bring_to_front(world.first)
    paper = of(document, world.first).printable
    assert paper is not None
    document.add_viewports([(paper.min, paper.max)])
    dialog = group_of(world, qtbot)
    pick(dialog, "Plan")
    dialog.templates.use.click()
    assert dialog.notice.text() == "Viewports over the title block or out of its frame: 1."
    dialog.fit.click()
    (viewport,) = document.layout_viewports(world.first)
    low = viewport.center[1] - viewport.height / 2
    assert low - foot_of(of(document, world.first)) == pytest.approx(55.0)


def test_changing_one_changes_the_templates_and_the_sheets(
    world: World, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    document, tools = world.document, world.tools().templates
    template(world, "Plan", made(tools))
    empty(world)
    dialog = group_of(world, qtbot)
    pick(dialog, "Plan")
    dialog.templates.use.click()
    write(document, world.first, "Ana", "Who")
    before = document.undo_history
    sheet = of(document, world.first).name

    def title(editor: TitleBlockEditor) -> None:
        assert editor.used.text() == f"Used by: {sheet}, Plan."
        type_in(editor.wide, "150")
        editor.name.setText("Studio")

    def change(editor: SheetTemplateEditor) -> None:
        editor.edit_title.click()
        assert editor.titles.currentText() == "Studio"
        # What it changed stays although the template is not kept.
        editor.cancel.click()

    writes(monkeypatch, title)
    edits(monkeypatch, change)
    dialog.templates.modify.click()
    said = said_of(document, world.first)
    assert said is not None and (said.name, said.size) == ("Studio", (150.0, 40.0))
    assert [each for each, _ in texts(document, world.first)] == ["Ana"]
    assert len(document.undo_history) == len(before) + 1
    assert dialog.notice.text() == "Title block Studio saved."
    source = world.application.open_document(world.templates.own()[0].path)
    said = said_of(source, source.layouts[0].id)
    assert said is not None and said.name == "Studio"


def test_a_template_that_cannot_be_changed_is_told_of(
    world: World, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    template(world, "Plan", made(world.tools().templates))
    empty(world)
    dialog = group_of(world, qtbot)
    pick(dialog, "Plan")
    dialog.templates.use.click()

    def refuse(*_args: object) -> None:
        raise OSError("the disk is full")

    monkeypatch.setattr("arqstudiocad.ui.sheet_template_editor.change_templates", refuse)

    def change(editor: SheetTemplateEditor) -> None:
        editor.edit_title.click()
        assert editor.said.text() == "It could not be kept: the disk is full"
        editor.cancel.click()

    writes(monkeypatch, lambda editor: type_in(editor.wide, "150"))
    edits(monkeypatch, change)
    dialog.templates.modify.click()
    said = said_of(world.document, world.first)
    assert said is not None and said.size == (150.0, 40.0), "the sheets changed all the same"


def test_ours_are_copied_and_one_is_taken_away(
    world: World, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    titles = own_titles(world.tools().templates)
    dialog = group_of(world, qtbot)
    binned: list[Path] = []

    def thrown(path: Path) -> bool:
        binned.append(path)
        path.unlink()
        return True

    monkeypatch.setattr(
        "arqstudiocad.ui.sheet_template_editor.move_to_bin",
        thrown,
    )

    def yes(_parent: object, _title: str, _text: str) -> QMessageBox.StandardButton:
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", yes)

    def new(editor: TitleBlockEditor) -> None:
        assert editor.name.text() == "My title block" and editor.base.currentText() == "Nothing"

    def copy(editor: TitleBlockEditor) -> None:
        assert editor.name.text() == "Title block" and editor.base.currentText() == "Title block"

    def change(editor: SheetTemplateEditor) -> None:
        editor.new_title.click()
        assert editor.titles.currentText() == "My title block"
        choose_title(editor, "Title block")
        editor.edit_title.click()
        assert [each.name for each in titles.own()] == ["My title block", "Title block"]
        assert editor.titles.currentText() == "Title block" and editor.titles.currentData().own
        editor.remove_title.click()
        assert [each.stem for each in binned] == ["Title block"]
        # The template has it still, and nobody can change it.
        assert editor.titles.currentText() == "Title block"
        assert not editor.edit_title.isEnabled() and not editor.remove_title.isEnabled()
        editor.cancel.click()

    writes(monkeypatch, new, copy)
    edits(monkeypatch, change)
    dialog.templates.new.click()
    assert [each.name for each in titles.own()] == ["My title block"]


def test_sheets_made_with_a_template_get_its_title_block(
    world: World, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    document, tools = world.document, world.tools().templates
    template(world, "Plan", made(tools))
    empty(world)
    document.set_sheet_template([world.first, world.second], "Plan")
    dialog: PageSetupsDialog = group_of(world, qtbot)
    pick(dialog, "Plan")
    asked = answers(monkeypatch, "Change the Sheets")
    edits(monkeypatch, lambda editor: choose_title(editor, "Title block"))
    dialog.templates.modify.click()
    assert len(asked) == 1
    for layout in (world.first, world.second):
        said = said_of(document, layout)
        assert said is not None and (said.name, said.own) == ("Title block", False)
