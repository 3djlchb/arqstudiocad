"""Several sheets plotted at once, and the page setups with a name where a
sheet is plotted (ADR 0074 D1, D6): PUBLISH, the list of the Plot window, and
what a page setup says of a sheet."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QStyledItemDelegate
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, Harness
from test_plot_window import A4, Tools, answers, choose, has_red, made, making, of, settle
from test_plotting import texts

from arqstudiocad.commands import Outcome
from arqstudiocad.core import CadColor, CadDocument, CadPage
from arqstudiocad.layout_making import DEFAULT_PAPER
from arqstudiocad.page_setups import NONE, find_setup, page_of
from arqstudiocad.plot_asking import PlotAnswer, PlotChoices, PlotDraft, PlotTools
from arqstudiocad.plot_sheets import as_setup, files_of, setup_of, setup_problem, sheet_text
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plotting import (
    PlotLook,
    PlotSettings,
    PlotSheet,
    alike,
    is_kept,
    page_settings,
    plot,
    suggested_path,
)
from arqstudiocad.ui.dialog_look import Ticks
from arqstudiocad.ui.plot_dialog import PlotDialog
from arqstudiocad.ui.plot_setup_group import SetupNameDialog

ON, OFF = Qt.CheckState.Checked, Qt.CheckState.Unchecked


def house(tmp_path: Path) -> tuple[Harness, FakeUi, CadDocument, list[int]]:
    """A drawing with two sheets, A-02 and A-03, that show a red wall."""
    h, ui, document, first = made(tmp_path)
    for each in document.layouts:
        if each.id != first:
            document.delete_layout(each.id)
    second = document.copy_layout(first, "A-03")[0]
    document.bring_to_front(first)
    return h, ui, document, [first, second]


# The files


def test_each_sheet_has_a_file_of_its_name(tmp_path: Path) -> None:
    path = tmp_path / "House.pdf"
    assert files_of(path, ["A", "B"], False) == [path]
    assert files_of(path, ["A"], True) == [path]
    names = [each.name for each in files_of(path, ["A", "b/c", "b:c", "a"], True)]
    assert names == ["House-A.pdf", "House-b_c.pdf", "House-b_c (2).pdf", "House-a (2).pdf"]


# PUBLISH


def test_publish_makes_one_pdf_of_every_sheet(tmp_path: Path) -> None:
    h, ui, document, ids = house(tmp_path)

    def others(draft: PlotDraft, tools: PlotTools) -> PlotAnswer:
        how = replace(page_settings(of(document, ids[1])), plot_styles="monochrome.ctb")
        _, now = making(choices=PlotChoices(opens=True))(draft, tools)
        return "make", replace(now, others={ids[1]: how})

    shown = answers(ui, others)
    h.run("PUBLISH")
    (first,) = shown
    assert first.sheets == tuple(ids) and first.path == tmp_path / "House.pdf"
    pdf = first.path.read_bytes()
    assert pdf.count(b"/MediaBox") == 2
    red = [each for each in texts(pdf) if "1 0 0 RG" in each]
    assert len(red) == 1, "each as it was chosen"
    assert ui.asked[-1] == "open House.pdf"
    assert any("House.pdf: 2 sheets." in said for said in h.messages())
    assert [each.plot_styles for each in document.layouts] == ["", "monochrome.ctb"]


def test_a_pdf_for_each_sheet(tmp_path: Path) -> None:
    h, ui, _, _ = house(tmp_path)
    answers(ui, making(choices=PlotChoices(apart=True, opens=True)))
    h.run("PUBLISH")
    made_ = sorted(each.name for each in tmp_path.glob("*.pdf"))
    assert made_ == ["House-A-02.pdf", "House-A-03.pdf"]
    assert (tmp_path / made_[0]).read_bytes().count(b"/MediaBox") == 1
    assert b"House - A-03" in (tmp_path / made_[1]).read_bytes()
    assert ui.asked[-1] == "open House-A-02.pdf"
    assert any(said.endswith("2 PDFs.") for said in h.messages())


def test_what_is_kept_of_several_is_one_step(tmp_path: Path) -> None:
    h, ui, document, ids = house(tmp_path)

    def turned(draft: PlotDraft, tools: PlotTools) -> PlotAnswer:
        _, now = making(upside_down=True)(draft, tools)
        return "make", replace(now, others={ids[1]: PlotSettings(upside_down=True)})

    answers(ui, turned)
    h.run("PUBLISH")
    assert [each.plots_upside_down for each in document.layouts] == [True, True]
    h.session.report(document, document.undo())
    assert [each.plots_upside_down for each in document.layouts] == [False, False]


def test_none_is_written_when_one_cannot_be(tmp_path: Path) -> None:
    h, ui, document, ids = house(tmp_path)
    document.add_layout("Empty", (420.0, 297.0), (5.0,) * 4)
    empty = document.layouts[-1].id

    def hopeless(draft: PlotDraft, _tools: PlotTools) -> PlotAnswer:
        extents = PlotSettings(area="extents")
        choices = PlotChoices(apart=True)
        return "make", replace(draft, others={empty: extents}, choices=choices)

    shown = answers(ui, hopeless, lambda _draft, _tools: None)
    h.run("PUBLISH")
    assert shown[1].problem == "The layout Empty has nothing to plot with these settings."
    assert shown[1].sheets == (*ids, empty), "as it was left"
    assert list(tmp_path.glob("*.pdf")) == []


def test_what_to_know_is_said_once(tmp_path: Path) -> None:
    h, ui, _, ids = house(tmp_path)

    def off(draft: PlotDraft, tools: PlotTools) -> PlotAnswer:
        _, now = making(plot_styles="Old.ctb", offset=(500.0, 0.0))(draft, tools)
        how = PlotSettings(plot_styles="old.ctb", offset=(500.0, 0.0))
        return "make", replace(now, others={ids[1]: how})

    answers(ui, off)
    h.run("PUBLISH")
    said = h.messages()
    assert sum("ctb is not among your plot styles" in each for each in said) == 1
    assert "Part of these layouts is off the paper: A-02, A-03." in said


def test_the_sheet_that_is_seen_is_the_one_picked_on(tmp_path: Path) -> None:
    h, ui, document, ids = house(tmp_path)

    def pick(draft: PlotDraft, _tools: PlotTools) -> PlotAnswer:
        return "pick", replace(draft, layout=ids[1], others={ids[0]: PlotSettings(paper=A4)})

    shown = answers(ui, pick, lambda _draft, _tools: None)
    h.run("PUBLISH", "50,50", "250,200")
    assert shown[1].layout == ids[1] and shown[1].settings.area == (50.0, 50.0, 250.0, 200.0)
    assert shown[1].others[ids[0]].paper == A4
    assert document.front_layout == ids[1]
    assert ui.asked == ["plot A-02", "plot A-03"]


def test_publish_needs_a_layout(tmp_path: Path) -> None:
    h, ui, document, _ = house(tmp_path)
    h.session.show_layout(document, None)
    answers(ui, lambda _draft, _tools: None)
    h.run("PUBLISH")
    assert ui.asked == ["plot A-02"], "from the model too"


# What a page setup says of a sheet


def test_a_whole_sheet_on_another_paper_goes_there_and_back(tmp_path: Path) -> None:
    _, _, document, ids = house(tmp_path)
    how = PlotSettings(paper=A4, scale=None, offset=None, plot_styles="monochrome.ctb")
    setup = setup_of(of(document, ids[0]), how, DEFAULT_PAPER)
    assert setup.paper == (A4, NONE)
    assert setup.how.area == (-10.0, -10.0, 410.0, 287.0), "its paper, on the sheet"
    document.put_page_setup("Small", setup.core())
    small = find_setup(document, "small")
    assert small is not None
    for layout in ids:
        assert alike(as_setup(small, of(document, layout), DEFAULT_PAPER, PlotSettings()), how)
    # Given to a sheet it is that sheet too, as large on the same paper.
    look = PlotLook()
    before = plot(document, [PlotSheet(ids[0], how)], look).sheets[0]
    document.use_page_setup([ids[1]], "Small")
    after = plot(document, [PlotSheet(ids[1], page_settings(of(document, ids[1])))], look).sheets[0]
    assert (after.paper, after.scale, after.fits) == (before.paper, before.scale, before.fits)


def test_a_page_setup_brings_its_margins_and_keeps_the_layers(tmp_path: Path) -> None:
    _, _, document, ids = house(tmp_path)
    sheet = of(document, ids[0])
    box = (0.0, 0.0, 100.0, 100.0)
    wide = page_of(sheet, DEFAULT_PAPER)
    wide = replace(wide, paper=(wide.paper[0], (50.0,) * 4), how=PlotSettings(area=box, scale=None))
    document.put_page_setup("Wide", wide.core())
    setup = find_setup(document, "Wide")
    assert setup is not None
    how = as_setup(setup, sheet, DEFAULT_PAPER, PlotSettings(layers=False))
    assert how.paper is None and how.margins == (50.0,) * 4 and not how.layers
    assert not is_kept(sheet, how) and not alike(how, replace(how, margins=None))
    assert setup_of(sheet, how, DEFAULT_PAPER).paper == wide.paper
    scales = [
        plot(document, [PlotSheet(sheet.id, each)], PlotLook()).sheets[0].scale
        for each in (how, replace(how, margins=None))
    ]
    assert scales == pytest.approx([1.97, 2.77]), "fitted in what each leaves free"
    whole = replace(how, area="layout", scale=1.0, offset=(0.0, 0.0))
    assert is_kept(sheet, whole), "a whole sheet goes corner on corner"


def test_margins_that_are_not_kept_are_said(tmp_path: Path) -> None:
    h, ui, document, ids = house(tmp_path)
    answers(ui, making(area="extents", scale=None, offset=None, margins=(50.0,) * 4))
    h.run("PLOT")
    assert h.messages()[-1].startswith("Settings kept in A-02, but for the margins")
    assert of(document, ids[0]).plot_area == "extents"


def test_the_names_a_page_setup_may_be_kept_by(tmp_path: Path) -> None:
    _, _, document, ids = house(tmp_path)
    assert setup_problem(document, " ") == "Give it a name."
    assert setup_problem(document, "New") == ""
    document.put_page_setup("Office", page_of(of(document, ids[0]), DEFAULT_PAPER).core())
    assert setup_problem(document, "office") == "", "it is replaced"
    document.use_page_setup(ids, "Office")
    assert "use the one by that name: 2" in setup_problem(document, " office ")


def test_a_sheet_in_a_few_words(tmp_path: Path) -> None:
    tables = PlotStyleLibrary(tmp_path)
    own = (420.0, 297.0)
    assert sheet_text(PlotSettings(), own, tables) == "A3 · no table"
    named = PlotSettings(paper=(500.0, 300.0), plot_styles="monochrome.ctb")
    assert sheet_text(named, own, tables) == "500 x 300 · monochrome.ctb"
    assert sheet_text(replace(named, styled=False), own, tables) == "500 x 300 · no table"
    assert sheet_text(PlotSettings(plot_styles="x.ctb"), own, tables) == "x.ctb is missing"


def test_the_window_keeps_a_page_setup(tmp_path: Path) -> None:
    h, ui, document, ids = house(tmp_path)
    how = PlotSettings(paper=A4, scale=None, offset=None)

    def adding(_draft: PlotDraft, tools: PlotTools) -> None:
        assert tools.add_setup(ids[1], "Small", how) == "Small made."
        assert tools.add_setup(ids[1], "small", replace(how, upside_down=True)) == "small made."

    answers(ui, adding)
    h.run("PLOT")
    (small,) = document.page_setups
    assert small.name == "small" and small.plots_upside_down and small.paper_size == A4
    assert is_kept(of(document, ids[1]), PlotSettings()), "the sheet is as it was"


# The window


def window(
    qtbot: QtBot,
    tmp_path: Path,
    prepare: Callable[[CadDocument, list[int]], object] = lambda _d, _ids: None,
    **draft: Any,
) -> tuple[PlotDialog, Tools, CadDocument, list[int]]:
    _, _, document, ids = house(tmp_path)
    prepare(document, ids)
    if draft.get("sheets") == "all":
        draft["sheets"] = tuple(ids)
    tools = Tools(tmp_path / "mine")
    sheet = of(document, ids[0])
    draft = {"path": suggested_path(document, sheet), "choices": PlotChoices(), **draft}
    dialog = PlotDialog(
        document,
        sheet,
        PlotDraft(page_settings(sheet), **draft),
        tools.of(document, ids[0]),
        lambda: [],
    )
    qtbot.addWidget(dialog)
    dialog.show()
    settle(qtbot, dialog)
    return dialog, tools, document, ids


def rows(dialog: PlotDialog) -> list[str]:
    items = dialog.sheets.list
    return [items.item(row).text() for row in range(items.count())]


def test_the_list_of_sheets_unfolds(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _, _, ids = window(qtbot, tmp_path)
    assert not dialog.unfolded and dialog.draft.sheets is None
    assert dialog.file.text() == str(tmp_path / "House-A-02.pdf")
    width = dialog.width()
    dialog.several.click()
    assert dialog.unfolded and dialog.draft.sheets == (ids[0],)
    assert dialog.width() > width or dialog.width() == dialog.screen().availableSize().width()
    assert rows(dialog) == ["A-02\nA3 · no table", "A-03\nA3 · no table", "Model\nA4 · no table"]
    assert not dialog.sheets.all.isChecked()
    dialog.sheets.all.click()
    assert dialog.draft.sheets == tuple(ids) and dialog.sheets.all.isChecked()
    assert dialog.file.text() == str(tmp_path / "House.pdf"), "it is no longer of one"
    assert dialog.make.text() == "Make PDF"
    dialog.sheets.apart.click()
    assert dialog.make.text() == "Make 2 PDFs"
    assert dialog.draft.choices == PlotChoices(apart=True)
    for row in range(2):
        dialog.sheets.list.item(row).setCheckState(OFF)
    assert not dialog.make.isEnabled() and not dialog.sheets.all.isChecked()
    dialog.sheets.list.item(1).setCheckState(ON)
    assert dialog.make.isEnabled() and dialog.make.text() == "Make PDF"
    assert dialog.file.text() == str(tmp_path / "House-A-03.pdf")
    dialog.several.click()
    assert dialog.draft.sheets is None, "the one that is seen"
    assert dialog.file.text() == str(tmp_path / "House-A-02.pdf")


def test_a_file_of_yours_is_not_called_another_thing(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _, _, _ = window(qtbot, tmp_path, path=tmp_path / "Mine.pdf")
    dialog.several.click()
    dialog.sheets.all.click()
    assert dialog.draft.path == tmp_path / "Mine.pdf"
    (tmp_path / "b").mkdir()
    other, _, _, _ = window(qtbot, tmp_path / "b")
    other.file.setText("Typed")
    other.several.click()
    other.sheets.all.click()
    assert other.draft.path == tmp_path / "b" / "Typed.pdf"


def test_each_sheet_keeps_what_was_chosen_for_it(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _, document, ids = window(qtbot, tmp_path, sheets=())
    choose(dialog.fields.paper, "A4")
    choose(dialog.fields.table, "monochrome.ctb")
    assert rows(dialog)[0] == "A-02\nA4 · monochrome.ctb"
    settle(qtbot, dialog)
    assert not has_red(dialog.view)
    dialog.sheets.list.setCurrentRow(1)
    settle(qtbot, dialog)
    assert dialog.windowTitle() == "Plot - A-03" and has_red(dialog.view)
    assert dialog.fields.settings == page_settings(of(document, ids[1]))
    assert dialog.fields.paper.currentData() == "A3"
    dialog.fields.upside_down.click()
    draft = dialog.draft
    assert draft.layout == ids[1] and draft.settings.upside_down
    assert draft.others[ids[0]].plot_styles == "monochrome.ctb"
    assert draft.how(of(document, ids[0])).paper == A4
    dialog.layers.click()
    assert not any(dialog.draft.how(each).layers for each in document.layouts)
    dialog.sheets.list.setCurrentRow(0)
    settle(qtbot, dialog)
    assert dialog.fields.settings.paper == A4 and not dialog.fields.upside_down.isChecked()
    assert rows(dialog)[1] == "A-03\nA3 · no table"
    assert dialog.draft.others[ids[1]].upside_down


def test_sheets_that_differ_are_seen_so(qtbot: QtBot, tmp_path: Path) -> None:
    def prepare(document: CadDocument, ids: list[int]) -> None:
        document.change_page(ids[1:], CadPage((841.0, 594.0), (5.0,) * 4))
        document.bring_to_front(ids[1])
        document.add_line((0.0, 0.0), (300.0, 280.0))

    dialog, _, _, ids = window(qtbot, tmp_path, prepare, sheets=(0,))
    assert not dialog.sheets.all.isChecked()
    before = dialog.view.grab().toImage()
    dialog.sheets.list.setCurrentRow(1)
    settle(qtbot, dialog)
    assert dialog.view.grab().toImage() != before
    fields = dialog.fields
    assert fields.paper.currentData() == "A1" and fields.own == (841.0, 594.0)
    corner = [float(field.lineEdit().text()) for field in fields.box[2:]]
    assert corner[0] > 800.0 and corner[1] > 550.0, "where its paper is"
    # The colors of the other, counted late, are not those of this one.
    dialog.desk._counted(ids[0], Outcome(((), 0, 0)))
    assert dialog.desk._colors is None


def test_sheets_alike_are_each_its_own(qtbot: QtBot, tmp_path: Path) -> None:
    def prepare(document: CadDocument, ids: list[int]) -> None:
        document.bring_to_front(ids[1])
        document.add_line((0.0, 0.0), (300.0, 280.0))

    dialog, _, _, _ = window(qtbot, tmp_path, prepare, sheets=())
    before = dialog.view.grab().toImage()
    dialog.sheets.list.setCurrentRow(1)
    settle(qtbot, dialog)
    assert dialog.view.grab().toImage() != before


def test_a_filled_square_has_its_tick(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _, _, _ = window(qtbot, tmp_path, sheets="all")
    rows_ = dialog.sheets.list
    ticked = rows_.grab().toImage()
    rows_.setItemDelegate(QStyledItemDelegate(rows_))
    assert rows_.grab().toImage() != ticked
    for row in range(2):
        rows_.item(row).setCheckState(OFF)
    plain = rows_.grab().toImage()
    rows_.setItemDelegate(Ticks(rows_))
    assert rows_.grab().toImage() == plain, "only a filled one"


def test_every_sheet_is_ticked_as_it_opens(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _, _, ids = window(qtbot, tmp_path, sheets="all")
    assert dialog.draft.sheets == tuple(ids) and dialog.sheets.all.isChecked()


def test_another_paper_has_its_own_margins(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _, _, _ = window(qtbot, tmp_path)
    dialog.fields.take(replace(dialog.fields.settings, margins=(50.0,) * 4))
    choose(dialog.fields.paper, "A4")
    assert dialog.fields.settings.paper == A4 and dialog.fields.settings.margins is None


def test_a_table_for_every_layout_is_for_those_changed_too(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _, _, ids = window(qtbot, tmp_path, sheets=())
    dialog.fields.upside_down.click()
    dialog.sheets.list.setCurrentRow(1)
    choose(dialog.fields.table, "monochrome.ctb")
    dialog.fields.everywhere.click()
    kept = dialog.draft.others[ids[0]]
    assert kept.plot_styles == "monochrome.ctb" and kept.upside_down
    assert rows(dialog)[0] == "A-02\nA3 · monochrome.ctb"


def test_a_missing_table_stands_out(qtbot: QtBot, tmp_path: Path) -> None:
    def prepare(document: CadDocument, ids: list[int]) -> None:
        document.set_plot_styles(ids, "Old.ctb")

    dialog, _, _, _ = window(qtbot, tmp_path, prepare, sheets=())
    assert rows(dialog)[1] == "A-03\nOld.ctb is missing"
    items = dialog.sheets.list
    wrong = items.item(1).foreground().color()
    choose(dialog.fields.table, "monochrome.ctb")
    assert items.item(0).foreground().color() != wrong


def test_a_page_setup_is_chosen_for_the_sheet(qtbot: QtBot, tmp_path: Path) -> None:
    small = PlotSettings(paper=A4, scale=None, offset=None, plot_styles="monochrome.ctb")

    def prepare(document: CadDocument, ids: list[int]) -> None:
        page = setup_of(of(document, ids[0]), small, DEFAULT_PAPER)
        document.put_page_setup("Small", page.core())

    dialog, _, _, _ = window(qtbot, tmp_path, prepare, sheets=())
    names = dialog.setups.names
    assert [names.itemText(n) for n in range(names.count())] == ["<None>", "Small"]
    assert names.currentText() == "<None>"
    choose(names, "Small")
    assert dialog.fields.settings == small and names.currentText() == "Small"
    assert dialog.fields.fit.isChecked() and dialog.fields.paper.currentData() == "A4"
    dialog.sheets.list.setCurrentRow(1)
    assert names.currentText() == "<None>", "each sheet has its own"
    dialog.sheets.list.setCurrentRow(0)
    assert names.currentText() == "Small"
    dialog.fields.upside_down.click()
    assert names.currentText() == "<None>", "it is not that one any more"
    dialog.fields.upside_down.click()
    assert names.currentText() == "Small"
    choose(names, "")
    assert names.currentText() == "<None>" and dialog.fields.settings == small
    dialog.sheets.list.setCurrentRow(1)
    dialog.sheets.list.setCurrentRow(0)
    assert names.currentText() == "<None>"


def test_the_one_a_layout_has_is_shown(qtbot: QtBot, tmp_path: Path) -> None:
    def prepare(document: CadDocument, ids: list[int]) -> None:
        document.put_page_setup("Office", page_of(of(document, ids[0]), DEFAULT_PAPER).core())
        document.use_page_setup(ids[:1], "Office")

    dialog, _, _, _ = window(qtbot, tmp_path, prepare)
    assert dialog.setups.names.currentText() == "Office"


def test_what_is_chosen_is_kept_by_a_name(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def prepare(document: CadDocument, ids: list[int]) -> None:
        page = page_of(of(document, ids[0]), DEFAULT_PAPER).core()
        for name in ("Free", "Used"):
            document.put_page_setup(name, page)
        document.use_page_setup(ids[1:], "Used")

    dialog, tools, document, ids = window(qtbot, tmp_path, prepare)
    choose(dialog.fields.paper, "A4")
    said: list[tuple[str, bool]] = []

    def execute(asked: SetupNameDialog) -> int:
        assert asked.name == "Plot on A4"
        for name in ("", "Used", "free", "Plot on A4"):
            asked.typed.setText(name)
            said.append((asked.said.text(), asked.ok.isEnabled()))
        document.put_page_setup(
            asked.name,
            setup_of(of(document, ids[0]), dialog.fields.settings, DEFAULT_PAPER).core(),
        )
        return 1

    monkeypatch.setattr(SetupNameDialog, "exec", execute)
    dialog.setups.make.click()
    assert said == [
        ("Give it a name.", False),
        ("Layouts that use the one by that name: 1. Give it another.", False),
        ("There is one by that name, which no layout uses: it is replaced.", True),
        ("It keeps the paper, the area, the scale, the offset and the table.", True),
    ]
    assert tools.setups == [(ids[0], "Plot on A4", dialog.fields.settings)]
    assert dialog.said.text() == "Plot on A4 made"
    assert dialog.setups.names.currentText() == "Plot on A4"


def test_files_that_exist_are_asked_for_at_once(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog, _, _, ids = window(qtbot, tmp_path, sheets=())
    dialog.sheets.all.click()
    dialog.sheets.apart.click()
    asked: list[str] = []

    def question(*args: Any) -> QMessageBox.StandardButton:
        asked.append(args[2])
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", question)
    for name in ("House-A-02.pdf", "House-A-03.pdf"):
        (tmp_path / name).write_bytes(b"mine")
        dialog.make.click()
    assert asked == [
        "House-A-02.pdf already exists. Replace it?",
        "Files that exist already: 2. Replace them?",
    ]
    assert dialog.answer is None
    for name in ("House-A-02.pdf", "House-A-03.pdf"):
        (tmp_path / name).unlink()
    dialog.make.click()
    assert dialog.answer is not None and dialog.answer[1].sheets == tuple(ids)


def test_the_editor_counts_the_colors_of_the_sheet_seen(qtbot: QtBot, tmp_path: Path) -> None:
    def prepare(document: CadDocument, ids: list[int]) -> None:
        document.set_plot_styles(ids, "monochrome.ctb")
        document.bring_to_front(ids[1])
        line, _ = document.add_line((0.0, 0.0), (50.0, 50.0))
        document.set_entity_color([line], CadColor.from_index(5))

    dialog, _, _, _ = window(qtbot, tmp_path, prepare, sheets=())
    counted = []
    for row in range(2):
        dialog.sheets.list.setCurrentRow(row)
        dialog.fields.edit.click()
        assert dialog.desk.editor is not None
        assert not dialog.sheets.isEnabled() and not dialog.several.isEnabled()
        qtbot.waitUntil(lambda: dialog.desk._colors is not None, timeout=5000)
        counted.append(dialog.desk._colors)
        dialog.desk.close_editor()
        assert dialog.sheets.isEnabled()
    assert counted[0] != counted[1]
