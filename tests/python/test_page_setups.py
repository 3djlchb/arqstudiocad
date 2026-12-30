"""PAGESETUP: the Page Setup Manager, the window that writes a page, those of
another drawing, and what the command does (ADR 0074 D11)."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QMessageBox, QWidget
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, FakeView, Harness, harness
from test_plot_window import choose, of
from test_plot_window import write as write_number
from test_plotting import drawn

from arqstudiocad.core import (
    CadApplication,
    CadChangeSet,
    CadDocument,
    CadPlotPreview,
    CadPlotStyles,
    CadPlottedSheet,
)
from arqstudiocad.layout_making import GivenPaper
from arqstudiocad.page_setups import (
    FILING,
    FORBIDDEN,
    NONE,
    PageAsked,
    PageDraft,
    PageTools,
    SheetPage,
    as_seen,
    find_setup,
    name_problem,
    new_name,
    page_of,
    plotted_text,
    users,
)
from arqstudiocad.paths import sheet_template, title_blocks_template
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plot_table_tools import TableTools
from arqstudiocad.plotting import PlotLook, PlotSettings, draw, page_settings, preview
from arqstudiocad.sheet_templates import SheetTemplates, TemplateTools
from arqstudiocad.ui import page_setups_dialog, page_view
from arqstudiocad.ui.page_import_dialog import PageImportDialog
from arqstudiocad.ui.page_setup_editor import PageSetupEditor
from arqstudiocad.ui.page_setups_dialog import PageSetupsDialog
from arqstudiocad.ui.qt_services import FOR_NEW, QtUiServices

USUAL: GivenPaper = ((297.0, 210.0), (5.0, 5.0, 5.0, 5.0))
A4 = SheetPage(((297.0, 210.0), FILING), PlotSettings(plot_styles="monochrome.ctb"))
A1 = SheetPage(((841.0, 594.0), (5.0, 5.0, 5.0, 5.0)), PlotSettings())


class World:
    """A drawing with two sheets of A3, and what the windows do in it."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.application = CadApplication()
        self.document = self.application.create_document("House")
        self.first = drawn(self.document)
        self.document.delete_layout(self.document.layouts[0].id)
        self.second = self.document.copy_layout(self.first, "Details")[0]
        self.tables = PlotStyleLibrary(folder / "mine")
        self.reported: list[CadChangeSet] = []
        self.fronts: list[int] = []
        self.whole = self.told = 0
        self.drawing: Path | None = None
        self.files: list[Path] = []
        self.gone: list[int] = []
        self.templates = SheetTemplates(folder / "templates")

    def tools(self) -> PageTools:
        def report(changes: CadChangeSet) -> CadChangeSet:
            self.reported.append(changes)
            return changes

        def whole() -> None:
            self.whole += 1

        def told() -> None:
            self.told += 1

        def let_go(source: CadDocument) -> None:
            self.gone.append(source.id)
            self.application.close_document(source.id)

        return PageTools(
            styles=TableTools(
                self.document,
                self.first,
                self.tables,
                PlotLook(USUAL),
                told,
                lambda old, new: None,
                lambda name: name,
                None,
            ),
            usual=USUAL,
            report=report,
            bring_to_front=self.fronts.append,
            show_whole=whole,
            read=self.application.open_document,
            let_go=let_go,
            templates=TemplateTools(
                self.application,
                self.templates,
                sheet_template("en"),
                title_blocks_template("en"),
            ),
        )

    def manager(self, qtbot: QtBot) -> PageSetupsDialog:
        dialog = PageSetupsDialog(
            self.document,
            self.first,
            self.tools(),
            lambda: self.files,
            lambda: self.drawing,
            lambda: self.drawing,
        )
        qtbot.addWidget(dialog)
        dialog.show()
        return dialog

    def editor(self, qtbot: QtBot, draft: PageDraft) -> PageSetupEditor:
        sheet = of(self.document, self.first)
        dialog = PageSetupEditor(self.document, sheet, draft, self.tools(), lambda: self.files)
        qtbot.addWidget(dialog)
        dialog.show()
        settle(qtbot, dialog)
        return dialog


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def settle(qtbot: QtBot, dialog: PageSetupEditor | PageSetupsDialog) -> None:
    view = dialog.view if isinstance(dialog, PageSetupsDialog) else dialog.side.view
    qtbot.waitUntil(lambda: view.settled, timeout=5000)


def rows(dialog: PageSetupsDialog) -> list[tuple[str, ...]]:
    def text(row: int, column: int) -> str:
        item = dialog.list.item(row, column)
        assert item is not None
        return item.text().strip()

    return [
        tuple(text(row, column) for column in range(3)) for row in range(dialog.list.rowCount())
    ]


def write(field: Any, text: str) -> None:
    if not isinstance(field, QLineEdit):
        write_number(field, text)
        return
    field.selectAll()
    QTest.keyClicks(field, text)


def pick(dialog: PageSetupsDialog, name: str) -> None:
    for row in range(dialog.list.rowCount()):
        item = dialog.list.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) == name:
            dialog.list.setCurrentCell(row, 0)
            return
    raise AssertionError(name)


def edits(
    monkeypatch: pytest.MonkeyPatch, change: Callable[[PageSetupEditor], object]
) -> list[PageDraft]:
    """Has the editor accept once ``change`` was done in it, and cancel when
    that says so; what it was opened with."""
    opened: list[PageDraft] = []

    def run(dialog: PageSetupEditor) -> int:
        opened.append(dialog.draft)
        if change(dialog) is False:
            return QDialog.DialogCode.Rejected
        assert dialog.ok.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PageSetupEditor, "exec", run)
    return opened


# What a page is


def test_a_page_goes_to_the_core_and_comes_back(world: World) -> None:
    document = world.document
    odd = PlotSettings(
        area=(10.0, 20.0, 110.0, 90.0),
        scale=0.5,
        offset=(3.0, 4.0),
        upside_down=True,
        plot_styles="Office.ctb",
        styled=False,
        lineweights=False,
        scale_lineweights=True,
        transparency=False,
        paper_on_top=False,
    )
    for page in (A4, A1, SheetPage(A4.paper, odd, shown=True)):
        document.put_page_setup("One", page.core(), "One" if document.page_setups else None)
        (setup,) = document.page_setups
        read = page_of(setup, USUAL)
        assert (read.how, read.shown) == (page.how, page.shown)
        assert read.paper[0] == pytest.approx(page.paper[0])
        assert read.paper[1] == pytest.approx(page.paper[1])
    # A page that says nothing of transparency goes on saying nothing.
    document.change_page([world.first], replace(A4, unsaid=True).core())
    assert of(document, world.first).plots_transparency is None
    unsaid = replace(A4, how=replace(A4.how, transparency=False), unsaid=True)
    document.change_page([world.first], unsaid.core())
    assert of(document, world.first).plots_transparency is False


@pytest.mark.parametrize(
    "page",
    [
        A4,
        A1,
        SheetPage(((500.0, 200.0), NONE), PlotSettings()),
        SheetPage(A4.paper, PlotSettings(scale=0.5, offset=None)),
        SheetPage(A4.paper, PlotSettings(scale=None, offset=None)),
        SheetPage(A4.paper, PlotSettings(offset=None)),
        SheetPage(A4.paper, PlotSettings(scale=0.5, offset=(20.0, 30.0), upside_down=True)),
        SheetPage(A4.paper, PlotSettings(area="extents", scale=None, offset=None)),
        SheetPage(A4.paper, PlotSettings(area=(60.0, 60.0, 200.0, 160.0), offset=(5.0, 5.0))),
    ],
)
def test_a_sheet_is_seen_as_it_will_be(world: World, page: SheetPage) -> None:
    document, layout, look = world.document, world.first, PlotLook(USUAL)
    place = (300, 220), 0.5, (10.0, 10.0)
    now = document.layout_with(layout, page.core())
    how, other = as_seen(now, page.how)
    before = draw(preview(document, layout, None, look), how, look, *place, other)
    document.change_page([layout], page.core())
    sheet = of(document, layout)
    after = draw(preview(document, layout, None, look), page_settings(sheet), look, *place)
    assert before[1] == after[1], "dot by dot"
    assert before[0].paper == pytest.approx(after[0].paper)
    assert any(before[1]) and (now.paper, now.margins) == (sheet.paper, sheet.margins)


def test_names(world: World) -> None:
    document = world.document
    assert new_name(document) == "Setup1"
    document.put_page_setup("setup1", A4.core())
    assert new_name(document) == "Setup2"
    assert name_problem(document, "Other") == "" == name_problem(document, "SETUP1", "setup1")
    assert "another" in name_problem(document, " Setup1 ")
    assert name_problem(document, "  ") and name_problem(document, "x" * 256)
    for each in FORBIDDEN:
        assert name_problem(document, f"a{each}b"), each
        with pytest.raises(Exception, match="cannot be the name"):
            document.put_page_setup(f"a{each}b", A4.core())
    assert users(document, "") == []


def test_what_is_plotted_is_said() -> None:
    said = {
        "Layout, 1:1": PlotSettings(),
        "Layout, 1:2": PlotSettings(scale=0.5),
        "Extents, fitted to the paper": PlotSettings(area="extents", scale=None),
        "Window, 2:1": PlotSettings(area=(0.0, 0.0, 1.0, 1.0), scale=2.0),
    }
    assert [plotted_text(how) for how in said.values()] == list(said)


# The manager


def test_the_manager_says_what_there_is(qtbot: QtBot, world: World) -> None:
    document = world.document
    document.put_page_setup("Review", A4.core())
    document.put_page_setup("Final", A1.core())
    document.use_page_setup([world.second], "Review")
    dialog = world.manager(qtbot)
    a3 = "A3, landscape, 420 x 297 mm"
    assert rows(dialog) == [
        ("✓ None: own settings", a3, ""),
        ("Final", "A1, landscape, 841 x 594 mm", ""),
        ("Review", "A4, landscape, 297 x 210 mm", "1 layout"),
    ]
    assert dialog.chosen == "" and not dialog.use.isEnabled()
    assert not dialog.everywhere.isEnabled() and not dialog.remove.isEnabled()
    assert dialog.details.title() == "Own settings of A-02"
    pick(dialog, "Review")
    assert dialog.details.title() == "Review"
    assert [label.text() for label in dialog.says] == [
        "A4, landscape, 297 x 210 mm",
        "25, 10, 10, 10 mm: left, bottom, right, top",
        "Layout, 1:1",
        "monochrome.ctb",
        "—",
    ]
    settle(qtbot, dialog)
    assert dialog.view.marked == FILING
    # The other layout uses it.
    dialog.layouts.setCurrentIndex(1)
    dialog.layouts.activated.emit(1)
    assert world.fronts == [world.second]
    assert dialog.chosen == "Review" and rows(dialog)[2][0] == "✓ Review"
    assert not dialog.use.isEnabled() and dialog.everywhere.isEnabled()
    assert document.undo_name != "PAGESETUP" or not world.reported, "looking changes nothing"


def test_one_is_used_by_a_layout_and_by_all(qtbot: QtBot, world: World) -> None:
    document = world.document
    document.put_page_setup("Final", A1.core())
    dialog = world.manager(qtbot)
    pick(dialog, "Final")
    dialog.use.click()
    assert [each.page_setup for each in document.layouts] == ["Final", ""]
    assert of(document, world.first).paper_size == (841.0, 594.0)
    assert dialog.notice.text() == "A-02 uses Final." and dialog.fit.isHidden()
    assert world.whole == 1, "the sheet in front has another size"
    dialog.everywhere.click()
    assert [each.page_setup for each in document.layouts] == ["Final", "Final"]
    assert not dialog.everywhere.isEnabled() and rows(dialog)[1][2] == "2 layouts"
    assert len(world.reported) == 2
    document.undo()
    assert [each.page_setup for each in document.layouts] == ["Final", ""], "each a step"
    # The own settings again, as it is.
    pick(dialog, "")
    dialog.use.click()
    sheet = of(document, world.first)
    assert sheet.page_setup == "" and sheet.paper_size == (841.0, 594.0)
    # Clicked twice, it is used.
    pick(dialog, "Final")
    dialog.list.itemDoubleClicked.emit(dialog.list.item(1, 0))
    assert of(document, world.first).page_setup == "Final"


def seen_with(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, CadPlotStyles | None]]:
    """The sheets drawn for the view from now on, and the table of each."""
    shown: list[tuple[int, CadPlotStyles | None]] = []

    def drawing(
        document: CadDocument, layout: int, table: CadPlotStyles | None, look: PlotLook
    ) -> CadPlotPreview:
        shown.append((layout, table))
        return preview(document, layout, table, look)

    monkeypatch.setattr(page_view, "preview", drawing)
    return shown


def test_the_sheet_is_drawn_again_only_when_it_is_another(
    qtbot: QtBot, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = world.document
    document.put_page_setup("Final", A1.core())
    document.put_page_setup("Review", A4.core())
    document.put_page_setup("Plain", replace(A4, how=replace(A4.how, styled=False)).core())
    shown = seen_with(monkeypatch)
    dialog = world.manager(qtbot)
    placed: list[CadPlottedSheet] = []
    dialog.view.placed.connect(placed.append)
    settle(qtbot, dialog)
    pick(dialog, "Final")
    settle(qtbot, dialog)
    assert shown == [(world.first, None)], "only its paper is another"
    assert placed[-1].paper == (841.0, 594.0) and placed[-1].fits, "on its paper"
    pick(dialog, "Review")
    settle(qtbot, dialog)
    assert len(shown) == 2 and shown[1][1] is not None
    assert placed[-1].paper == (297.0, 210.0) and placed[-1].fits, "smaller than the one it has"
    pick(dialog, "Plain")
    settle(qtbot, dialog)
    assert shown[2:] == [(world.first, None)], "without its table"
    pick(dialog, "Review")
    dialog.use.click()
    settle(qtbot, dialog)
    drawings = len(shown)
    dialog.fit.click()
    settle(qtbot, dialog)
    assert len(shown) == drawings + 1, "its viewports are others"


def test_viewports_that_are_cut_are_fitted_if_wanted(qtbot: QtBot, world: World) -> None:
    document = world.document
    document.put_page_setup("Review", A4.core())
    document.put_page_setup("Final", A1.core())
    dialog = world.manager(qtbot)
    before = document.layout_viewports(world.first)[0]
    pick(dialog, "Review")
    dialog.use.click()
    assert dialog.notice.text() == "1 viewport is partly out of what is printed."
    assert not dialog.fit.isHidden()
    dialog.leave.click()
    assert dialog.notice_bar.isHidden() and document.viewports_cut(world.first)
    dialog.say("Another thing.")
    assert dialog.fit.isHidden() and dialog.leave.isHidden()
    dialog.everywhere.click()
    assert dialog.notice.text().startswith("1 viewport"), "of the other, whose paper changed"
    dialog.fit.click()
    assert not document.viewports_cut(world.second) and document.viewports_cut(world.first)
    assert dialog.fit.isHidden() and "fit on the paper" in dialog.notice.text()
    after = document.layout_viewports(world.second)[0]
    assert after.reduction == pytest.approx(before.reduction) and after.width < before.width
    document.undo()
    assert document.viewports_cut(world.second), "a step of its own"


def test_a_new_one_is_made_and_used(
    qtbot: QtBot, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = world.document
    document.put_page_setup("Final", A1.core())
    steps = len(document.undo_history)
    dialog = world.manager(qtbot)
    pick(dialog, "Final")

    def change(editor: PageSetupEditor) -> None:
        assert editor.base.currentData() == "Final", "it starts as the one chosen"
        assert editor.use.isChecked() and editor.use.isVisibleTo(editor)
        write(editor.name, "Site")
        editor.fields.portrait.click()

    opened = edits(monkeypatch, change)
    dialog.add.click()
    assert opened[0].typed == "Setup1" and opened[0].page.paper[0] == (841.0, 594.0)
    sheet = of(document, world.first)
    assert sheet.page_setup == "Site" and sheet.paper_size == (594.0, 841.0)
    assert dialog.chosen == "Site" and dialog.notice.text() == "A-02 uses Site."
    assert len(document.undo_history) == steps + 1, "made and used, one step"
    # Not used, it is only made; and cancelled, nothing is.
    edits(monkeypatch, lambda editor: editor.use.click())
    dialog.add.click()
    assert find_setup(document, "Setup1") and of(document, world.first).page_setup == "Site"
    assert dialog.notice.text() == "Setup1 made."
    edits(monkeypatch, lambda _editor: False)
    dialog.add.click()
    assert len(document.page_setups) == 3 and len(document.undo_history) == steps + 2


def test_one_is_changed_with_the_layouts_that_use_it(
    qtbot: QtBot, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = world.document
    document.put_page_setup("Final", A1.core())
    document.use_page_setup([world.first, world.second], "Final")
    dialog = world.manager(qtbot)

    def change(editor: PageSetupEditor) -> None:
        assert editor.said.text() == "2 layouts use it, and change too."
        assert not editor.use.isVisibleTo(editor) and not editor.base.isVisibleTo(editor)
        write(editor.name, "Delivery")
        editor.fields.lineweights.setEnabled(True)
        editor.fields.over.click()

    edits(monkeypatch, change)
    dialog.modify.click()
    assert [each.name for each in document.page_setups] == ["Delivery"]
    assert [each.page_setup for each in document.layouts] == ["Delivery", "Delivery"]
    assert not any(each.paper_on_top for each in document.layouts)
    assert dialog.notice.text() == "Delivery changed." and dialog.chosen == "Delivery"
    # The settings of a layout alone: it uses none any more.
    pick(dialog, "")

    def own(editor: PageSetupEditor) -> None:
        assert not editor.name.isEnabled() and editor.draft.typed is None
        assert editor.said.text() == "Only A-02 changes."
        choose(editor.fields.paper, "A2")

    edits(monkeypatch, own)
    dialog.list.itemDoubleClicked.emit(dialog.list.item(0, 0))
    first, second = (of(document, each) for each in (world.first, world.second))
    assert (first.page_setup, first.paper_size) == ("", (594.0, 420.0))
    assert (second.page_setup, second.paper_size) == ("Delivery", (841.0, 594.0))


def test_one_is_removed_when_it_is_said_so(
    qtbot: QtBot, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = world.document
    document.put_page_setup("Final", A1.core())
    document.use_page_setup([world.first], "Final")
    dialog = world.manager(qtbot)
    asked: list[str] = []

    def ask(answer: QMessageBox.StandardButton) -> None:
        def question(*args: Any) -> QMessageBox.StandardButton:
            asked.append(args[2])
            return answer

        monkeypatch.setattr(QMessageBox, "question", question)

    ask(QMessageBox.StandardButton.No)
    dialog.remove.click()
    assert document.page_setups and "keep their paper" in asked[0]
    ask(QMessageBox.StandardButton.Yes)
    dialog.remove.click()
    assert not document.page_setups and dialog.chosen == ""
    sheet = of(document, world.first)
    assert (sheet.page_setup, sheet.paper_size) == ("", (841.0, 594.0))


def test_what_the_core_refuses_is_said_and_undone(qtbot: QtBot, world: World) -> None:
    dialog = world.manager(qtbot)
    steps = world.document.undo_history

    def made(document: CadDocument) -> CadChangeSet:
        return document.put_page_setup("One", A4.core())

    def refused(document: CadDocument) -> CadChangeSet:
        return document.use_page_setup([world.first], "Nobody")

    dialog.do("One", "done", made, refused)
    assert "Nobody" in dialog.notice.text() and not world.document.page_setups
    assert world.document.undo_history == steps and not world.document.in_group
    assert not world.reported


# Those of another drawing


def other_drawing(world: World, *names: str) -> Path:
    other = world.application.create_document("Other")
    for name in names:
        other.put_page_setup(name, A4.core())
    path = world.folder / "Other.dwg"
    world.application.save_document(other.id, path)
    world.application.close_document(other.id)
    return path


def test_some_are_imported(qtbot: QtBot, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    document = world.document
    document.put_page_setup("Final", A1.core())
    world.drawing = other_drawing(world, "Final", "Review", "Site")
    dialog = world.manager(qtbot)
    listed: list[str] = []

    def run(window: PageImportDialog) -> int:
        listed.extend(window.list.item(row).text() for row in range(window.list.count()))
        assert window.chosen == ["Final", "Review", "Site"] and window.all.isChecked()
        window.all.click()
        assert not window.chosen and not window.bring.isEnabled()
        window.all.click()
        window.list.item(2).setCheckState(Qt.CheckState.Unchecked)
        assert not window.all.isChecked() and window.bring.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PageImportDialog, "exec", run)
    dialog.bring.click()
    assert not dialog.isEnabled(), "while it is read"
    qtbot.waitUntil(lambda: bool(world.gone), timeout=5000)
    assert listed[0].endswith("There is one already: it comes in as Final (2)")
    assert listed[1] == "Review\nA4, landscape, 297 x 210 mm · monochrome.ctb"
    names = [each.name for each in document.page_setups]
    assert names == ["Final", "Final (2)", "Review"] and dialog.isEnabled()
    assert dialog.notice.text() == "Page setups imported: Final (2), Review."
    assert dialog.chosen == "Review" and len(world.reported) == 1


def test_a_drawing_with_none_or_that_cannot_be_read(qtbot: QtBot, world: World) -> None:
    dialog = world.manager(qtbot)
    dialog.bring.click()
    assert dialog.isEnabled() and dialog.notice_bar.isHidden(), "none was chosen"
    world.drawing = other_drawing(world)
    dialog.bring.click()
    qtbot.waitUntil(lambda: bool(world.gone), timeout=5000)
    assert dialog.notice.text() == "Other.dwg has no page setups."
    world.drawing = world.folder / "bad.dwg"
    world.drawing.write_bytes(b"nothing")
    dialog.bring.click()
    qtbot.waitUntil(dialog.isEnabled, timeout=5000)
    assert dialog.notice.text().startswith("bad.dwg cannot be read:")


def test_one_read_as_the_window_closes_is_let_go(qtbot: QtBot, world: World) -> None:
    world.drawing = other_drawing(world, "Final")
    dialog = world.manager(qtbot)
    dialog.bring.click()
    dialog.done(0)
    assert len(world.gone) == 1


# The window that writes one


def test_the_fields_of_a_page(qtbot: QtBot, world: World) -> None:
    page = page_of(of(world.document, world.first), USUAL)
    dialog = world.editor(qtbot, PageDraft("", "New", page, True))
    fields = dialog.fields
    quick = {button.text(): button for button in fields.quick.buttons()}
    assert [name for name, button in quick.items() if button.isChecked()] == ["A3"]
    assert dialog.side.header.text() == "A3, landscape, 420 x 297 mm · at its size, 1:1"
    assert not fields.everywhere.isVisibleTo(dialog)
    # A sheet on its own paper is as it is.
    own = (fields.fit, fields.scale, fields.each, fields.center, *fields.offset)
    assert not any(widget.isEnabled() for widget in own)
    choose(fields.area, "extents")
    assert all(widget.isEnabled() for widget in own)
    fields.fit.click()
    quick["A4"].click()
    assert fields.page_now.paper[0] == (297.0, 210.0), "lying as it was"
    fields.portrait.click()
    choose(fields.area, "layout")
    assert fields.plotted_size == pytest.approx((210.0, 297.0)), "that of the paper it has now"
    assert fields.own == (210.0, 297.0) and dialog.side.view._paper == (210.0, 297.0)
    # Its size and its margins, written.
    write(fields.sides[0], "500")
    QTest.keyClick(fields.sides[0].lineEdit(), Qt.Key.Key_Tab)
    assert fields.own == (500.0, 297.0) and fields.landscape.isChecked()
    assert not any(button.isChecked() for button in quick.values())
    assert fields.paper.currentText().startswith("Custom")
    choose(fields.margin, "filing")
    assert fields.page_now.paper[1] == FILING
    write(fields.margins[3], "20")
    assert fields.page_now.paper[1] == (25.0, 10.0, 10.0, 20.0)
    assert [field.lineEdit().text() for field in fields.margins] == ["25", "10", "10", "20"]
    QTest.keyClick(fields.margins[3].lineEdit(), Qt.Key.Key_Tab)
    assert fields.margin.currentData() == "custom"
    settle(qtbot, dialog)
    assert dialog.side.view.marked == (25.0, 10.0, 10.0, 20.0)
    fields.shown.click()
    fields.over.click()
    draft = dialog.draft
    assert draft.page.shown and not draft.page.how.paper_on_top and draft.use
    assert draft.page.how.paper is None, "it is the sheet's own"


def test_a_page_that_cannot_be_is_said(qtbot: QtBot, world: World) -> None:
    world.document.put_page_setup("Final", A1.core())
    page = page_of(of(world.document, world.first), USUAL)
    dialog = world.editor(qtbot, PageDraft("", "New", page, True))
    assert dialog.ok.isEnabled() and dialog.windowTitle() == "Page Setup: New"
    write(dialog.name, "final")
    assert not dialog.ok.isEnabled() and "another page setup" in dialog.said.text()
    write(dialog.name, "Site")
    assert dialog.ok.isEnabled() and not dialog.said.text()
    write(dialog.fields.margins[0], "418")
    assert not dialog.ok.isEnabled() and "nothing to print" in dialog.said.text()
    write(dialog.fields.margins[0], "8")
    assert dialog.ok.isEnabled()


def test_a_new_one_starts_from_what_is_wanted(qtbot: QtBot, world: World) -> None:
    world.document.put_page_setup("Final", replace(A1, shown=True).core())
    page = page_of(of(world.document, world.first), USUAL)
    dialog = world.editor(qtbot, PageDraft("", "New", page, True))
    assert dialog.base.currentData() is None
    choose(dialog.base, "Final")
    now = dialog.fields.page_now
    assert (now.paper, now.how, now.shown) == (A1.paper, A1.how, True)
    choose(dialog.base, "")
    assert dialog.fields.page_now == SheetPage(USUAL, PlotSettings())
    dialog.base.setCurrentIndex(0)
    dialog.base.activated.emit(0)
    assert dialog.fields.page_now == page


def test_a_missing_table_is_brought_in(
    qtbot: QtBot, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = replace(A1, how=replace(A1.how, plot_styles="Office.ctb"))
    world.document.put_page_setup("Final", page.core())
    manager = world.manager(qtbot)
    pick(manager, "Final")
    assert manager.says[3].text() == "Office.ctb (missing)"
    settle(qtbot, manager)
    shown = seen_with(monkeypatch)
    dialog = world.editor(qtbot, PageDraft("", "New", page))
    assert "Office.ctb is missing" in dialog.side.notice.text()
    file = world.folder / "Office.ctb"
    file.write_bytes(CadPlotStyles.grayscale().file())
    world.files = [file]
    dialog.side.remedies["find"].click()
    assert dialog.side.notice_bar.isHidden() and world.told == 1
    settle(qtbot, dialog)
    assert [table is None for _, table in shown] == [True, False], "drawn with it"
    dialog.fields.change(plot_styles="Other.ctb")
    dialog.side.remedies["monochrome"].click()
    assert dialog.fields.settings.plot_styles == "monochrome.ctb"
    dialog.fields.change(area="extents", scale=4.0)
    settle(qtbot, dialog)
    assert "is cut" in dialog.side.notice.text()
    dialog.side.remedies["fit"].click()
    assert dialog.fields.settings.scale is None
    dialog.fields.change(scale=0.1, offset=(-30.0, 0.0))
    settle(qtbot, dialog)
    dialog.side.remedies["center"].click()
    assert dialog.fields.settings.offset is None


# Picking in the drawing, and the command


def test_the_windows_go_on_after_picking(
    qtbot: QtBot, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog = world.manager(qtbot)
    dialog.layouts.setCurrentIndex(1)
    dialog.layouts.activated.emit(1)

    def change(editor: PageSetupEditor) -> None:
        write(editor.name, "Part")
        choose(editor.fields.area, "window")
        assert editor.picks and editor.result() == QDialog.DialogCode.Accepted

    edits(monkeypatch, change)
    dialog.add.click()
    asked = dialog.asked
    assert isinstance(asked, PageAsked) and not world.document.page_setups, "nothing is made yet"
    assert (asked.layout, asked.draft.typed, asked.draft.use) == (world.second, "Part", True)
    again = world.manager(qtbot)
    opened = edits(monkeypatch, lambda _editor: None)
    again.resume(asked)
    qtbot.waitUntil(lambda: bool(opened), timeout=5000)
    assert opened[0] == asked.draft
    assert of(world.document, world.second).page_setup == "Part" and again.asked is None


def of_command(
    tmp_path: Path, answer: Callable[..., PageAsked | None]
) -> tuple[Harness, FakeUi, CadDocument, int]:
    ui = FakeUi(the_view=FakeView())
    ui.page_answer = answer
    h = harness(ui)
    h.runner.context.plot_styles = PlotStyleLibrary(tmp_path / "mine")
    document = h.session.new_document()
    return h, ui, document, drawn(document)


def test_the_command_picks_and_goes_back(tmp_path: Path) -> None:
    shown: list[PageAsked | None] = []

    def answer(
        document: CadDocument, _tools: PageTools, asked: PageAsked | None
    ) -> PageAsked | None:
        shown.append(asked)
        assert document.entered_viewport is None, "on the paper"
        if asked is not None:
            return None
        return PageAsked(others[0], "", PageDraft("", "Part", A4, True))

    h, ui, document, layout = of_command(tmp_path, answer)
    others = document.copy_layout(layout, "Other")
    h.session.show_layout(document, layout)
    viewport = document.layout_viewports(layout)[0]
    h.session.enter_viewport(document, viewport.id)
    h.run("PAGESETUP", "50,50", "250,200")
    assert document.front_layout == others[0], "it is picked on the one chosen there"
    first, second = shown
    assert first is None and second is not None
    how = second.draft.page.how
    assert (how.area, how.scale, how.offset) == ((50.0, 50.0, 250.0, 200.0), None, None)
    assert how.plot_styles == "monochrome.ctb" and second.draft.typed == "Part"
    assert ui.asked.count("page of A-02") == 2 and h.runner.active is None


def test_what_the_windows_may_do_in_the_drawing(tmp_path: Path) -> None:
    done: list[object] = []

    def answer(document: CadDocument, tools: PageTools, _asked: object) -> None:
        tools.report(document.change_page([document.layouts[1].id], A4.core()))
        tools.show_whole()
        other, changes = document.add_layout("B", *USUAL)
        tools.report(changes)
        tools.bring_to_front(other)
        done.append(document.front_layout == other)
        path = tmp_path / "x.dwg"
        document_app.save_document(document.id, path)
        source = tools.read(path)
        done.append([each.name for each in source.layouts])
        tools.let_go(source)

    h, ui, document, layout = of_command(tmp_path, answer)
    document_app = h.session.app
    h.run("PAGESETUP")
    assert done == [True, ["Layout1", "A-02", "B"]]
    assert of(document, layout).paper_size == (297.0, 210.0)
    assert isinstance(ui.the_view, FakeView) and ui.the_view.extents == 1
    assert len(h.session.app.documents()) == 1


def test_a_new_layout_shows_it_only_when_wanted(tmp_path: Path) -> None:
    h, ui, _, _ = of_command(tmp_path, lambda *_: None)
    h.run("LAYOUTNEW")
    assert not [each for each in ui.asked if each.startswith("page of")]
    ui.page_for_new = True
    h.run("LAYOUTNEW")
    assert ui.asked[-1] == "page of Layout3"


def test_the_services_show_it_and_remember(
    qtbot: QtBot, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = QSettings(str(world.folder / "s.ini"), QSettings.Format.IniFormat)
    parent = QWidget()
    qtbot.addWidget(parent)
    ui = QtUiServices(parent, settings=settings)
    sheet = of(world.document, world.first)
    seen: list[PageSetupsDialog] = []

    def run(dialog: PageSetupsDialog) -> int:
        qtbot.addWidget(dialog)
        seen.append(dialog)
        dialog.for_new.click()
        dialog.done(0)
        return 0

    monkeypatch.setattr(PageSetupsDialog, "exec", run)
    resumed: list[PageAsked] = []
    monkeypatch.setattr(PageSetupsDialog, "resume", lambda _dialog, asked: resumed.append(asked))
    assert not ui.wants_page_setup()
    assert ui.page_setups(world.document, sheet, world.tools(), None) is None
    assert ui.wants_page_setup() and settings.contains(FOR_NEW) and not resumed
    asked = PageAsked(world.first, "", PageDraft("", "Part", A4))
    ui.page_setups(world.document, sheet, world.tools(), asked)
    assert not ui.wants_page_setup() and resumed == [asked]
    file = world.folder / "x.dwt"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a, **_k: (str(file), ""))
    assert seen[0]._choose_drawing() == file
    assert ui.last_folder == str(world.folder)


def test_the_marks_are_told_apart() -> None:
    assert page_setups_dialog.MARK.strip() == "✓" and not page_setups_dialog.NO_MARK.strip()
