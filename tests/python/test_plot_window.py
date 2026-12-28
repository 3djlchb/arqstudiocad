"""PLOT and PREVIEW: what the command does with what the Plot window answers,
and the window, its fields and its view (ADR 0074 D1)."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, cast

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, Harness, harness
from test_layout_making_window import menu_of, window_with
from test_plotting import box, drawn, texts

from arqstudiocad.core import CadDocument, CadLayout, CadPlotStyles
from arqstudiocad.plot_asking import (
    PlotAnswer,
    PlotChoices,
    PlotDraft,
    PlotTools,
    size_text,
)
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plot_table_tools import TableTools
from arqstudiocad.plotting import (
    PlotLook,
    PlotSettings,
    is_kept,
    keep,
    page_settings,
    sheets_of,
)
from arqstudiocad.ui import plot_dialog
from arqstudiocad.ui.plot_dialog import PlotDialog
from arqstudiocad.ui.qt_services import QtUiServices

A4 = (297.0, 210.0)


def of(document: CadDocument, layout: int) -> CadLayout:
    return next(each for each in sheets_of(document) if each.id == layout)


def made(tmp_path: Path) -> tuple[Harness, FakeUi, CadDocument, int]:
    ui = FakeUi()
    h = harness(ui)
    h.runner.context.plot_styles = PlotStyleLibrary(tmp_path / "mine")
    document = h.session.new_document()
    layout = drawn(document)
    h.session.save(document, tmp_path / "House.dwg")
    return h, ui, document, layout


def answers(ui: FakeUi, *said: Callable[[PlotDraft, PlotTools], PlotAnswer | None]) -> list[Any]:
    """Has the window say each of ``said`` in turn; what it was shown."""
    shown: list[PlotDraft] = []
    left = list(said)

    def answer(draft: PlotDraft, tools: PlotTools) -> PlotAnswer | None:
        shown.append(draft)
        return left.pop(0)(draft, tools)

    ui.plot_answer = answer
    return shown


def making(**changes: Any) -> Callable[[PlotDraft, PlotTools], PlotAnswer]:
    """The window closed to make the PDF, with these settings."""
    choices = changes.pop("choices", PlotChoices())

    def answer(draft: PlotDraft, _tools: PlotTools) -> PlotAnswer:
        return "make", replace(
            draft, settings=replace(draft.settings, **changes), choices=choices, problem=""
        )

    return answer


# The command


def test_plot_makes_the_pdf_and_keeps_what_was_changed(tmp_path: Path) -> None:
    h, ui, document, layout = made(tmp_path)
    shown = answers(ui, making(plot_styles="monochrome.ctb", scale=0.5, offset=None))
    h.run("PLOT")
    (first,) = shown
    assert first.path == tmp_path / "House-A-02.pdf" and first.choices is None
    assert first.settings == PlotSettings() and not first.enlarged
    pdf = first.path.read_bytes()
    assert box(pdf) == (420.0, 297.0) and "1 0 0 RG" not in texts(pdf)[0]
    kept = page_settings(of(document, layout))
    assert (kept.plot_styles, kept.scale, kept.offset) == ("monochrome.ctb", 0.5, None)
    h.session.report(document, document.undo())
    assert page_settings(of(document, layout)) == PlotSettings(), "one step"
    # As it was, nothing is changed, so nothing is to be undone.
    answers(ui, making())
    before = document.undo_history
    h.run("PRINT")
    assert document.undo_history == before


def test_what_is_changed_is_kept_only_when_wanted(tmp_path: Path) -> None:
    h, ui, document, layout = made(tmp_path)
    loose = PlotChoices(keeps=False, opens=True)
    answers(ui, making(plot_styles="monochrome.ctb", choices=loose))
    h.run("PLOT")
    assert of(document, layout).plot_styles == ""
    assert ui.asked[-1] == "open House-A-02.pdf"


def test_another_paper_is_not_kept_and_it_is_said(tmp_path: Path) -> None:
    h, ui, document, layout = made(tmp_path)
    answers(ui, making(paper=A4, scale=0.5, offset=None, transparency=False))
    h.run("PLOT")
    assert box((tmp_path / "House-A-02.pdf").read_bytes()) == A4
    sheet = of(document, layout)
    assert sheet.paper_size == (420.0, 297.0) and sheet.plots_transparency is False
    assert (sheet.plot_area, sheet.plot_scale) == ("layout", 1.0)
    assert "The other paper was not" in h.messages()[-1]


def test_a_window_is_picked_and_the_plot_window_comes_back(tmp_path: Path) -> None:
    h, ui, document, layout = made(tmp_path)

    def pick(draft: PlotDraft, _tools: PlotTools) -> PlotAnswer:
        return "pick", replace(draft, settings=replace(draft.settings, lineweights=False))

    shown = answers(ui, pick, making())
    h.run("PREVIEW", "50,50", "250,200")
    first, second = shown
    assert first.enlarged and not second.enlarged
    how = second.settings
    assert (how.area, how.scale, how.offset) == ((50.0, 50.0, 250.0, 200.0), None, None)
    assert not how.lineweights, "the rest is as it was left"
    assert page_settings(of(document, layout)).area == (50.0, 50.0, 250.0, 200.0)


def test_a_pdf_that_cannot_be_made_brings_the_window_back(tmp_path: Path) -> None:
    h, ui, document, _ = made(tmp_path)

    def nowhere(draft: PlotDraft, _tools: PlotTools) -> PlotAnswer:
        settings = replace(draft.settings, plot_styles="grayscale.ctb")
        return "make", replace(draft, path=tmp_path / "no" / "x.pdf", settings=settings)

    shown = answers(ui, nowhere, lambda _draft, _tools: None)
    h.run("PLOT")
    assert "x.pdf could not be written" in shown[1].problem
    assert shown[1].settings.plot_styles == "grayscale.ctb"
    assert document.layouts[0].plot_styles == "", "cancelled"
    assert h.runner.active is None


def test_the_window_may_change_the_drawing_meanwhile(tmp_path: Path) -> None:
    h, ui, document, layout = made(tmp_path)
    said: list[str] = []

    def changing(draft: PlotDraft, tools: PlotTools) -> None:
        everywhere = tools.styles.use_everywhere
        assert everywhere is not None
        said.append(tools.keep(layout, replace(draft.settings, upside_down=True)))
        said.append(everywhere("grayscale.ctb"))

    answers(ui, changing)
    h.run("PLOT")
    assert said == ["Settings kept in A-02.", "Plot styles of every layout: grayscale.ctb."]
    assert of(document, layout).plots_upside_down
    assert {each.plot_styles for each in document.layouts} == {"grayscale.ctb"}


def test_without_windows_it_is_asked() -> None:
    typed = harness()
    drawn(typed.session.new_document())
    typed.run("PLOT")
    assert "Detailed plot configuration?" in typed.prompts()[-1], "without windows it is asked"


def test_what_is_kept_is_what_is_read(tmp_path: Path) -> None:
    _, _, document, layout = made(tmp_path)
    how = PlotSettings(
        area="extents",
        scale=None,
        offset=(3.0, 4.0),
        upside_down=True,
        plot_styles="monochrome.ctb",
        styled=False,
        lineweights=False,
        scale_lineweights=True,
        transparency=False,
        paper_on_top=False,
    )
    assert not is_kept(of(document, layout), how)
    keep(document, of(document, layout), how)
    assert page_settings(of(document, layout)) == how and is_kept(of(document, layout), how)
    keep(document, of(document, layout), PlotSettings())
    sheet = of(document, layout)
    assert is_kept(sheet, PlotSettings(scale=None, offset=None)), "fitted to itself"
    fresh, _ = document.add_layout("A-03", (420.0, 297.0), (5.0,) * 4)
    keep(document, of(document, fresh), PlotSettings(lineweights=False))
    assert of(document, fresh).plots_transparency is None, "not said, as it was"
    with pytest.raises(ValueError):
        document.set_plot_setup(
            layout,
            "",
            uses_plot_styles=True,
            lineweights=True,
            scale_lineweights=False,
            transparency=None,
            paper_on_top=True,
            placing=("model", None, None, False),
        )


# The window


class Tools:
    """What the window did to the drawing."""

    def __init__(self, folder: Path) -> None:
        self.tables = PlotStyleLibrary(folder)
        self.kept: list[tuple[int, PlotSettings]] = []
        self.setups: list[tuple[int, str, PlotSettings]] = []
        self.everywhere: list[str] = []
        self.renamed: list[tuple[str, str]] = []
        self.told = 0
        #: What is answered when the model's unit is asked, and how often.
        self.unit: int | Literal["units"] | None = None
        self.asked = 0

    def of(self, document: CadDocument, layout: int) -> PlotTools:
        def keeps(sheet: int, how: PlotSettings) -> str:
            self.kept.append((sheet, how))
            return "kept"

        def adds(sheet: int, name: str, how: PlotSettings) -> str:
            self.setups.append((sheet, name, how))
            return f"{name} made"

        def everywhere(name: str) -> str:
            self.everywhere.append(name)
            return f"{name} everywhere"

        def told() -> None:
            self.told += 1

        def renamed(old: str, new: str) -> None:
            self.renamed.append((old, new))

        look = PlotLook()
        styles = TableTools(
            document, layout, self.tables, look, told, renamed, lambda name: name, everywhere
        )

        def asks() -> int | Literal["units"] | None:
            self.asked += 1
            if isinstance(self.unit, int):
                document.set_scale_unit(self.unit)
            return self.unit

        return PlotTools(styles, keeps, adds, asks)


def window(
    qtbot: QtBot, tmp_path: Path, files: tuple[Path, ...] = (), **settings: Any
) -> tuple[PlotDialog, Tools]:
    _, _, document, layout = made(tmp_path)
    tools = Tools(tmp_path / "mine")
    draft = PlotDraft(replace(PlotSettings(), **settings), tmp_path / "House.pdf", PlotChoices())
    told = tools.of(document, layout)
    dialog = PlotDialog(document, of(document, layout), draft, told, lambda: list(files))
    qtbot.addWidget(dialog)
    dialog.show()
    settle(qtbot, dialog)
    return dialog, tools


def settle(qtbot: QtBot, dialog: PlotDialog) -> None:
    qtbot.waitUntil(lambda: dialog.view.settled, timeout=5000)


def choose(combo: Any, data: object) -> None:
    index = combo.findData(data)
    assert index >= 0, data
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def write(field: Any, text: str) -> None:
    field.lineEdit().selectAll()
    QTest.keyClicks(field.lineEdit(), text)


def warned(dialog: PlotDialog) -> tuple[str, list[str]]:
    """What the bar says, and what it offers."""
    if dialog.side.notice_bar.isHidden():
        return "", []
    return dialog.side.notice.text(), [
        name for name, button in dialog.side.remedies.items() if not button.isHidden()
    ]


def test_it_opens_with_the_sheet_as_it_is(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    fields = dialog.fields
    assert dialog.windowTitle() == "Plot - A-02"
    assert dialog.side.header.text() == "A3, landscape, 420 x 297 mm · at its size, 1:1"
    assert warned(dialog) == ("", [])
    assert fields.paper.currentData() == "A3" and fields.landscape.isChecked()
    assert fields.area.currentData() == "layout"
    assert [field.lineEdit().text() for field in fields.box] == ["-10", "-10", "410", "287"]
    assert not any(field.isEnabled() for field in fields.box)
    assert fields.scale.currentText() == "1:1" and not fields.scaled.isEnabled()
    assert fields.lineweights.isChecked() and not fields.lineweights.isEnabled()
    draft = dialog.draft
    assert draft.settings == PlotSettings() and draft.path == tmp_path / "House.pdf"


def test_another_paper_warns_and_mends_itself(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    choose(dialog.fields.paper, "A4")
    settle(qtbot, dialog)
    assert dialog.fields.settings.paper == A4
    assert warned(dialog) == ("It does not fit on A4 and is cut.", ["fit"])
    dialog.side.remedies["fit"].click()
    settle(qtbot, dialog)
    assert (dialog.fields.settings.scale, dialog.fields.settings.offset) == (None, None)
    assert dialog.side.header.text().endswith("reduced to 70.7 %")
    assert dialog.fields.scale.currentText() == "70.71 %"
    assert warned(dialog)[0] == "", "nothing says the unit of the model, so no scale does"
    assert dialog.fields.scaled.isEnabled()
    dialog.fields.portrait.click()
    assert dialog.fields.settings.paper == (210.0, 297.0)
    dialog.fields.landscape.click()
    choose(dialog.fields.paper, "A3")
    assert dialog.fields.settings.paper is None, "its own"


def test_a_reduced_scale_is_told(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    document = dialog._document
    document.set_units(document.units.replace(insertion_units=4))
    choose(dialog.fields.scale, 0.5)
    settle(qtbot, dialog)
    assert warned(dialog) == ("What is at 1:20 comes out at 1:40 on this paper.", [])


def test_an_offset_out_of_the_paper_is_centered(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    write(dialog.fields.offset[0], "30")
    settle(qtbot, dialog)
    assert dialog.fields.settings.offset == (30.0, 0.0)
    assert warned(dialog) == ("With that offset, part of it is off the paper.", ["center"])
    dialog.side.remedies["center"].click()
    settle(qtbot, dialog)
    assert dialog.fields.settings.offset is None and warned(dialog)[0] == ""
    assert not dialog.fields.offset[0].isEnabled() and dialog.fields.center.isChecked()
    dialog.fields.center.click()
    assert dialog.fields.settings.offset == (0.0, 0.0)


def test_the_numbers_are_written_as_they_are_read(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path, area=(50.0, 50.0, 250.0, 200.0), scale=None, offset=None)
    fields = dialog.fields
    assert fields.area.currentData() == "window" and fields.fit.isChecked()
    write(fields.box[2], "150")
    assert fields.settings.area == (50.0, 50.0, 150.0, 200.0)
    write(fields.box[2], "20")
    assert fields.settings.area == (50.0, 50.0, 150.0, 200.0), "it may go on: 200"
    fields.box[2].lineEdit().editingFinished.emit()
    assert fields.settings.area == (20.0, 50.0, 50.0, 200.0)
    assert [fields.box[i].lineEdit().text() for i in (0, 2)] == ["20", "50"], "turned about"
    write(fields.box[1], "x")
    fields.box[1].lineEdit().editingFinished.emit()
    assert fields.box[1].lineEdit().text() == "50", "no number"
    write(fields.each, "4")
    assert fields.settings.scale == 0.25 and not fields.fit.isChecked()
    assert fields.scale.currentText() == "1:4"
    write(fields.each, "2.0")
    assert fields.settings.scale == 0.5
    assert fields.each.lineEdit().text() == "2.0", "left alone while it is written"
    fields.each.lineEdit().editingFinished.emit()
    assert fields.each.lineEdit().text() == "2"
    fields.each.lineEdit().setText("-4")
    fields.each.lineEdit().textEdited.emit("-4")
    assert fields.settings.scale == 0.5, "no scale"
    fields.each.lineEdit().editingFinished.emit()
    fields.fit.click()
    how = fields.settings
    assert (how.scale, how.offset) == (None, None)
    fields.fit.click()
    assert fields.settings.scale == 1.0
    choose(fields.area, "layout")
    assert fields.settings == PlotSettings()


def test_the_options_are_their_boxes(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    fields = dialog.fields
    for check in (fields.styled, fields.lineweights, fields.transparency, fields.upside_down):
        check.click()
    assert fields.settings == PlotSettings(
        styled=False, lineweights=False, transparency=False, upside_down=True
    )
    for check in (dialog.layers, dialog.opens, dialog.keeps):
        check.click()
    assert dialog.draft.choices == PlotChoices(layers=False, opens=True, keeps=False)
    assert not dialog.draft.settings.layers


def test_picking_closes_it_with_what_was_chosen(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path, plot_styles="monochrome.ctb")
    choose(dialog.fields.area, "window")
    assert dialog.answer is not None and dialog.answer[0] == "pick"
    assert dialog.answer[1].settings.plot_styles == "monochrome.ctb"
    assert not dialog.isVisible()


def seen_red(dialog: PlotDialog) -> bool:
    return has_red(dialog.view)


def has_red(view: QWidget) -> bool:
    image = view.grab().toImage()
    return any(
        color.red() - color.green() > 60 and color.red() - color.blue() > 60
        for y in range(image.height())
        for x in range(0, image.width(), 3)
        if (color := QColor(image.pixel(x, y)))
    )


def test_the_view_shows_what_the_table_does(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    assert seen_red(dialog)
    choose(dialog.fields.table, "monochrome.ctb")
    settle(qtbot, dialog)
    assert not seen_red(dialog)
    assert dialog.fields.note.text() == "True colors are not changed by the table."
    dialog.fields.styled.click()
    settle(qtbot, dialog)
    assert seen_red(dialog), "without plot styles"


def test_a_missing_table_is_found_or_another_used(qtbot: QtBot, tmp_path: Path) -> None:
    file = tmp_path / "Office.ctb"
    file.write_bytes(CadPlotStyles.monochrome().file())
    dialog, tools = window(qtbot, tmp_path, (file,), plot_styles="office.ctb")
    text, offered = warned(dialog)
    assert text.startswith("office.ctb is missing") and offered == ["find", "monochrome"]
    assert dialog.fields.table.currentText() == "office.ctb (missing)" and seen_red(dialog)
    dialog.side.remedies["find"].click()
    settle(qtbot, dialog)
    assert tools.told == 1 and warned(dialog)[0] == "" and not seen_red(dialog)
    assert dialog.fields.table.currentText() == "Office.ctb"
    choose(dialog.fields.table, "")
    dialog.fields.bring.click()
    assert dialog.fields.settings.plot_styles == "Office.ctb"
    assert "was among your plot styles already" in dialog.fields.note.text()
    other, _ = window(qtbot, tmp_path, plot_styles="gone.ctb")
    other.side.remedies["monochrome"].click()
    assert other.fields.settings.plot_styles == "monochrome.ctb"


def test_one_of_your_tables_is_replaced_only_when_you_say(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "Office.ctb").write_bytes(CadPlotStyles.monochrome().file())
    file = tmp_path / "Office.ctb"
    file.write_bytes(CadPlotStyles.grayscale().file())
    dialog, _ = window(qtbot, tmp_path, (file,))
    for answer, there in (
        (QMessageBox.StandardButton.No, CadPlotStyles.monochrome()),
        (QMessageBox.StandardButton.Yes, CadPlotStyles.grayscale()),
    ):
        monkeypatch.setattr(QMessageBox, "question", lambda *_args, answer=answer: answer)
        dialog.fields.bring.click()
        assert (mine / "Office.ctb").read_bytes() == there.file()


def test_applying_and_giving_it_to_every_layout(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, tools = window(qtbot, tmp_path, plot_styles="monochrome.ctb")
    dialog.fields.everywhere.click()
    assert tools.everywhere == ["monochrome.ctb"]
    assert dialog.fields.note.text() == "monochrome.ctb everywhere"
    dialog.apply.click()
    assert (
        tools.kept == [(dialog._sheet.id, dialog.fields.settings)] and dialog.said.text() == "kept"
    )
    dialog.fields.upside_down.click()
    assert dialog.said.text() == "", "changed since"
    choose(dialog.fields.table, "")
    assert not dialog.fields.everywhere.isEnabled()


def test_making_it_asks_before_replacing_a_file(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog, _ = window(qtbot, tmp_path)
    dialog.file.setText("Other")
    (tmp_path / "Other.pdf").write_bytes(b"mine")
    asked: list[str] = []

    def question(*args: Any) -> QMessageBox.StandardButton:
        asked.append(args[2])
        yes = len(asked) > 1
        return QMessageBox.StandardButton.Yes if yes else QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", question)
    dialog.make.click()
    assert dialog.answer is None and dialog.isVisible()
    dialog.make.click()
    assert asked == ["Other.pdf already exists. Replace it?"] * 2
    assert dialog.answer is not None and dialog.answer[0] == "make"
    assert dialog.answer[1].path == tmp_path / "Other.pdf"


def test_the_file_is_chosen(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dialog, _ = window(qtbot, tmp_path)
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(tmp_path / "Set"), "")
    )
    dialog.browse.click()
    assert dialog.draft.path == tmp_path / "Set.pdf"
    dialog.file.clear()
    assert dialog.draft.path == tmp_path / "House.pdf", "the one suggested"


def test_what_went_wrong_is_said_until_something_changes(qtbot: QtBot, tmp_path: Path) -> None:
    _, _, document, layout = made(tmp_path)
    draft = PlotDraft(PlotSettings(paper=A4), tmp_path / "x.pdf", enlarged=True, problem="No room.")
    tools = Tools(tmp_path / "mine").of(document, layout)
    dialog = PlotDialog(document, of(document, layout), draft, tools, lambda: [])
    qtbot.addWidget(dialog)
    dialog.show()
    settle(qtbot, dialog)
    assert warned(dialog) == ("No room.", []) and dialog.enlarged
    dialog.larger.click()
    assert not dialog.enlarged and dialog.larger.text() == "Enlarge the view"
    dialog.fields.upside_down.click()
    settle(qtbot, dialog)
    assert warned(dialog)[0].startswith("It does not fit")


def paper_on(dialog: PlotDialog) -> tuple[int, int]:
    """The first and the last white pixels across the middle."""
    image = dialog.view.grab().toImage()
    row = [
        x
        for x in range(image.width())
        if QColor(image.pixel(x, image.height() // 2 + 40)).lightness() > 250
    ]
    return row[0], row[-1]


def test_the_view_is_zoomed_and_moved(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    view = dialog.view
    left, right = paper_on(dialog)
    assert left == 20 and right == view.width() - 21
    view.zoom_by(0.5)
    settle(qtbot, dialog)
    small = paper_on(dialog)
    assert small[1] - small[0] == pytest.approx((right - left) / 2, abs=2)
    middle = QPoint(view.width() // 2, view.height() // 2)
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=middle)
    QTest.mouseMove(view, middle + QPoint(30, 0))
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=middle + QPoint(30, 0))
    settle(qtbot, dialog)
    assert paper_on(dialog)[0] == small[0] + 30
    before = view._place()
    at = QPointF(100.0, 100.0)
    view.zoom_by(2.0, at)
    now = view._place()
    for i, side in enumerate((at.x(), at.y())):
        was = (side - before.corner[i]) / before.zoom
        assert (side - now.corner[i]) / now.zoom == pytest.approx(was), "stays under the cursor"
    view.zoom_whole()
    settle(qtbot, dialog)
    assert paper_on(dialog) == (left, right)


def test_another_paper_is_seen_whole(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    dialog.view.zoom_by(0.5)
    choose(dialog.fields.paper, "A2")
    settle(qtbot, dialog)
    left, right = paper_on(dialog)
    assert (left, right) == (20, dialog.view.width() - 21)


def test_a_tab_is_plotted_from_its_menu(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main, document, space, tabs = window_with(qtbot, tmp_path, "B")
    asked: list[str] = []

    def plot(_document: Any, sheet: CadLayout, *_more: Any) -> None:
        asked.append(sheet.name)

    monkeypatch.setattr(main.runner.context.ui, "plot", plot)
    menu_of(main, tabs, 2)["Plot…"].trigger()
    assert asked == ["B"] and space.front == document.layouts[1].id
    menu_of(main, tabs, tabs.ids.index(None))["Plot…"].trigger()
    assert asked == ["B", "Model"] and space.front is None
    keys = main.command_actions["PLOT"].shortcut().toString()
    assert keys == "Ctrl+P"


def test_sizes_are_said() -> None:
    assert [size_text(s) for s in (1.0, 0.7071, 2.0)] == [
        "at its size, 1:1",
        "reduced to 70.7 %",
        "enlarged to 200 %",
    ]


def test_the_window_remembers_its_choices(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    seen: list[PlotDraft] = []

    def ask(_d: Any, _s: Any, draft: PlotDraft, *_more: Any) -> PlotAnswer:
        seen.append(draft)
        return "make", replace(draft, choices=PlotChoices(False, True, False, True))

    monkeypatch.setattr(plot_dialog, "ask_plot", ask)
    nothing = cast(Any, None)
    draft = PlotDraft(PlotSettings(), tmp_path / "x.pdf")
    for _ in range(2):
        QtUiServices(parent, settings=settings).plot(nothing, nothing, draft, nothing)
        settings.sync()
    assert [each.choices for each in seen] == [PlotChoices(), PlotChoices(False, True, False, True)]
