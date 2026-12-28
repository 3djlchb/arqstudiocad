"""Plotting the model (ADR 0074 D5): its page in the drawing, the commands
with the Model tab in front, and the Plot window for it."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, FakeView, Harness, harness
from test_plot_window import Tools, answers, choose, making, settle, warned
from test_plotting import box, texts

from arqstudiocad.core import CadColor, CadDocument, CadPage, InvalidGeometryError
from arqstudiocad.i18n import set_language
from arqstudiocad.layout_making import DEFAULT_PAPER
from arqstudiocad.model_plotting import fitting, model_scale_text, model_scales
from arqstudiocad.page_setups import find_setup, name_problem
from arqstudiocad.plot_asking import PlotAnswer, PlotChoices, PlotDraft, PlotTools
from arqstudiocad.plot_sheets import as_setup, setup_of, setup_problem
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plot_table_tools import missing_tables, users_of
from arqstudiocad.plotting import (
    PlotLook,
    PlotSettings,
    PlotSheet,
    is_kept,
    name_of,
    page_settings,
    plot,
    sheets_of,
    suggested_path,
)
from arqstudiocad.ui.plot_dialog import PlotDialog

METRES, MILLIMETRES = 6, 4
#: As the model is plotted when nobody said how.
FITTED = PlotSettings(area="extents", scale=None, offset=None)
A3, A4 = (420.0, 297.0), (297.0, 210.0)


def house(tmp_path: Path, unit: int | None = METRES) -> tuple[Harness, FakeUi, CadDocument]:
    """A drawing in metres, its model in front: a red wall 20 m long, another
    10 m high."""
    ui = FakeUi()
    ui.the_view = None
    h = harness(ui)
    h.runner.context.plot_styles = PlotStyleLibrary(tmp_path / "mine")
    document = h.session.new_document()
    if unit is not None:
        document.set_scale_unit(unit)
    walls, _ = document.create_layer("Walls")
    document.set_layer_color(walls, CadColor.from_index(1))
    for end in ((20.0, 0.0), (0.0, 10.0)):
        line, _ = document.add_line((0.0, 0.0), end)
        document.set_entity_layer([line], walls)
    h.session.save(document, tmp_path / "House.dwg")
    return h, ui, document


def page(**settings: Any) -> CadPage:
    usual: dict[str, Any] = {"area": "extents", "scale": None, "offset": None}
    return CadPage(*DEFAULT_PAPER, **{**usual, **settings})


# Its page


def test_the_model_is_one_more_sheet_with_a_page_of_its_own(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    model = document.model_layout
    assert sheets_of(document) == [*document.layouts, model]
    assert model.is_model and not document.layouts[0].is_model
    assert name_of(model) == "Model" and (model.paper_size, model.unit) == (None, 1000.0)
    assert page_settings(model) == FITTED and is_kept(model, FITTED)
    document.set_model_page(page(scale=0.01, area=(1.0, 2.0, 3.0, 4.0), scale_lineweights=True))
    how = page_settings(document.model_layout)
    assert (how.scale, how.area) == (0.01, (1.0, 2.0, 3.0, 4.0))
    assert not how.scale_lineweights, "at 1:100 there would be none"
    # Its paper is its page's too, said or not.
    assert is_kept(document.model_layout, replace(how, paper=DEFAULT_PAPER[0]))
    assert is_kept(document.model_layout, replace(how, margins=DEFAULT_PAPER[1]))
    assert not is_kept(document.model_layout, replace(how, paper=A3))
    document.undo()
    assert document.model_layout == model, "one step"
    with pytest.raises(InvalidGeometryError):
        document.set_model_page(page(scale=-1.0))


def test_a_window_is_measured_on_the_plane_that_is_seen(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    assert document.seen_from_plan((3.0, 4.0)) == (3.0, 4.0)
    shown = document.model_shown
    assert shown is None or shown[0] < shown[2]


def test_what_names_a_table_is_said(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    document.set_model_page(page(plot_styles="Office.ctb"))
    assert users_of(document, "office.ctb") == ["Model"]
    assert missing_tables(document, PlotStyleLibrary(tmp_path / "mine")) == ["Office.ctb"]


def test_its_file_has_its_name(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    set_language("es")
    assert suggested_path(document, document.model_layout) == tmp_path / "House-Modelo.pdf"
    set_language("en")
    assert suggested_path(document, document.model_layout) == tmp_path / "House-Model.pdf"


def test_the_scales_are_those_of_the_drawing(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    scales = model_scales(document)
    assert dict(scales)["1:100"] == 0.01 and [s for _, s in scales] == sorted(
        (s for _, s in scales), reverse=True
    )
    assert model_scale_text(document, 0.02) == "1:50"
    # 20 m on 400 mm are 1:50, and 10 m on 200 too; a hair less, and not.
    size = (20000.0, 10000.0)
    assert fitting(scales, size, (400.0, 200.0)) == ("1:50", 0.02)
    smaller = fitting(scales, size, (400.0, 199.0))
    assert smaller is not None and smaller[1] < 0.02
    assert fitting([], size, (400.0, 200.0)) is None


def test_what_the_screen_shows_is_plotted(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    sheet = PlotSheet(document.model_layout.id, replace(FITTED, area="display"))
    whole = plot(document, [sheet], PlotLook(given=DEFAULT_PAPER)).sheets[0]
    part = plot(
        document, [sheet], PlotLook(given=DEFAULT_PAPER, shown=(0.0, 0.0, 2.0, 1.0))
    ).sheets[0]
    assert part.scale == pytest.approx(10.0 * whole.scale)
    assert whole.paper == DEFAULT_PAPER[0]


# The commands


def test_plot_with_the_model_in_front_plots_it_and_keeps_how(tmp_path: Path) -> None:
    h, ui, document = house(tmp_path)
    shown = answers(ui, making(scale=0.01, offset=None, plot_styles="monochrome.ctb"))
    h.run("PLOT")
    assert ui.asked == ["plot Model"]
    assert shown[0].settings == FITTED and shown[0].path == tmp_path / "House-Model.pdf"
    pdf = shown[0].path.read_bytes()
    assert box(pdf) == DEFAULT_PAPER[0] and "1 0 0 RG" not in texts(pdf)[0]
    assert "scale 1:100." in h.messages()[-1]
    how = page_settings(document.model_layout)
    assert (how.scale, how.plot_styles) == (0.01, "monochrome.ctb")
    assert document.model_layout.paper_size == DEFAULT_PAPER[0]
    h.session.report(document, document.undo())
    assert page_settings(document.model_layout) == FITTED, "one step"
    # As it was, nothing is changed, so nothing is to be undone.
    answers(ui, making())
    before = document.undo_history
    h.run("PLOT")
    assert document.undo_history == before


def test_every_scale_offered_is_kept(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    for name, scale in model_scales(document):
        document.set_model_page(page(scale=scale))
        assert is_kept(document.model_layout, replace(FITTED, scale=scale)), name


def test_its_page_setup_is_made_in_the_drawing(tmp_path: Path) -> None:
    h, ui, document = house(tmp_path)

    def adds(draft: PlotDraft, tools: PlotTools) -> PlotAnswer:
        how = replace(draft.settings, scale=0.02)
        assert tools.add_setup(document.model_layout.id, "Site", how) == "Site made."
        return "make", replace(draft, choices=None)

    answers(ui, adds)
    h.run("PLOT")
    (made,) = document.model_page_setups
    assert (made.name, page_settings(made).scale) == ("Site", 0.02)
    assert page_settings(document.model_layout) == FITTED, "the model is not given it"


def test_another_paper_is_kept_in_its_page(tmp_path: Path) -> None:
    h, ui, document = house(tmp_path)
    answers(ui, making(paper=A3))
    h.run("PLOT")
    assert document.model_layout.paper_size == A3
    assert is_kept(document.model_layout, FITTED), h.messages()


def test_a_window_of_the_model_is_picked_on_it(tmp_path: Path) -> None:
    h, ui, document = house(tmp_path)
    document.add_layout("A-01", *DEFAULT_PAPER)
    model = document.model_layout.id

    def pick(draft: PlotDraft, _tools: PlotTools) -> PlotAnswer:
        h.session.show_layout(document, document.layouts[0].id)
        return "pick", replace(draft, layout=model)

    shown = answers(ui, pick, making())
    h.run("PLOT", "1,1", "11,6")
    assert document.front_layout is None, "it is picked where it is"
    assert shown[1].settings.area == (1.0, 1.0, 11.0, 6.0)


def test_the_units_are_said_with_the_drawings_own(tmp_path: Path) -> None:
    h, ui, _ = house(tmp_path, None)

    def says(draft: PlotDraft, _tools: PlotTools) -> PlotAnswer:
        return "units", draft

    shown = answers(ui, says, making())
    h.run("PLOT")
    assert len(shown) == 2, "and it comes back"


def test_the_unit_is_asked_and_kept(tmp_path: Path) -> None:
    h, ui, document = house(tmp_path, None)
    ui.scale_unit_answer = METRES

    def asks(draft: PlotDraft, tools: PlotTools) -> PlotAnswer:
        assert tools.ask_unit() == METRES
        return "make", replace(draft, choices=PlotChoices())

    answers(ui, asks)
    h.run("PLOT")
    assert document.scale_unit == METRES


def test_what_it_shows_is_what_the_view_does(tmp_path: Path) -> None:
    h, ui, _ = house(tmp_path)
    ui.the_view = FakeView()
    seen = []

    def looks(draft: PlotDraft, tools: PlotTools) -> PlotAnswer:
        seen.append(tools.styles.look.shown)
        return making(area="display")(draft, tools)

    answers(ui, looks)
    h.run("PLOT")
    # The middle at 5,6 and 60 by 40.
    assert seen == [(-25.0, -14.0, 35.0, 26.0)]


def test_a_model_with_nothing_is_not_plotted(tmp_path: Path) -> None:
    h, ui, document = house(tmp_path)
    h.session.edit(document, lambda d: d.delete_entities([e.id for e in d.get_entities()]))
    shown = answers(ui, making(), lambda _draft, _tools: None)
    h.run("PLOT")
    assert shown[1].problem == "The model has nothing to plot with these settings."


def test_it_is_plotted_with_the_sheets(tmp_path: Path) -> None:
    h, ui, document = house(tmp_path)
    first = document.layouts[0]
    h.session.show_layout(document, first.id)
    line, _ = document.add_line((0.0, 0.0), (100.0, 50.0))
    both = (first.id, document.model_layout.id)

    def answer(draft: PlotDraft, _tools: PlotTools) -> PlotAnswer:
        return "make", replace(draft, sheets=both, choices=PlotChoices(apart=True))

    answers(ui, answer)
    h.run("PUBLISH")
    names = sorted(each.name for each in tmp_path.glob("*.pdf"))
    assert names == [f"House-{first.name}.pdf", "House-Model.pdf"], line


def typed(tmp_path: Path, *lines: str, unit: int | None = METRES) -> tuple[Harness, CadDocument]:
    h, _, document = house(tmp_path, unit)
    h.runner.context.ui = None
    h.run("-PLOT", *lines)
    return h, document


def test_the_model_is_plotted_on_the_command_line(tmp_path: Path) -> None:
    h, _ = typed(tmp_path, "N", "", "", "Y")
    assert "Enter a layout name, or Model" in "\n".join(h.prompts())
    assert (tmp_path / "House-Model.pdf").exists()
    assert "Plotted" in h.messages()[-1]


def test_it_is_typed_at_a_scale(tmp_path: Path) -> None:
    lines = ("Y", "model", "A4", "", "N", "E", "1:100", "C", "N", "Y", "Y", "Y", "", "Y")
    h, _ = typed(tmp_path, *lines)
    assert "scale 1:100." in "\n".join(h.messages()), h.messages()
    asked = "\n".join(h.prompts())
    assert "Scale lineweights" not in asked and "Layout(L)" not in asked
    assert "Display(D)/Extents(E)/Window(W)" in asked
    assert box((tmp_path / "House-Model.pdf").read_bytes())[0] in A4


def test_its_scale_is_said_as_the_drawing_says_it(tmp_path: Path) -> None:
    inches = 1
    h, ui, _ = house(tmp_path, inches)
    answers(ui, making(scale=1.0 / 48.0))
    h.run("PLOT")
    assert """scale 1/4" = 1'-0".""" in "\n".join(h.messages())


def test_a_scale_that_is_typed_needs_the_unit(tmp_path: Path) -> None:
    lines = ("Y", "Model", "A4", "", "N", "E", "1:100", "M", "C", "N", "Y", "Y", "Y", "", "Y")
    h, document = typed(tmp_path, *lines, unit=None)
    assert document.scale_unit == METRES, h.prompts()
    assert "scale 1:100." in "\n".join(h.messages())


# The page setups


def test_its_page_setups_are_told_from_those_of_the_sheets(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    document.put_model_page_setup("Site", page(scale=0.005))
    document.put_page_setup("Sheet", CadPage(A3))
    assert [each.name for each in document.model_page_setups] == ["Site"]
    assert find_setup(document, "site") is None
    found = find_setup(document, "site", of_model=True)
    assert found is not None and found.is_model
    assert name_problem(document, "SITE"), "a name is one's only"
    assert setup_problem(document, "Site", of_model=True) == "", "it is replaced"
    assert "another page setup" in setup_problem(document, "Sheet", of_model=True)
    assert "another page setup" in setup_problem(document, "Site")


def test_a_page_setup_of_the_sheets_gives_the_model_its_paper(tmp_path: Path) -> None:
    _, _, document = house(tmp_path)
    document.put_page_setup("Sheet", CadPage(A3, (1.0,) * 4, plot_styles="office.ctb", scale=0.5))
    setup, model = find_setup(document, "Sheet"), document.model_layout
    assert setup is not None
    how = as_setup(setup, model, DEFAULT_PAPER, replace(FITTED, layers=False))
    assert how == replace(
        FITTED, paper=A3, margins=(1.0,) * 4, plot_styles="office.ctb", layers=False
    )
    # One of its own says all.
    at = replace(FITTED, scale=0.01, area="display", paper=A3)
    document.put_model_page_setup("Own", setup_of(model, at, DEFAULT_PAPER).core())
    own = find_setup(document, "Own", of_model=True)
    assert own is not None and as_setup(own, model, DEFAULT_PAPER, FITTED) == at


# The window


def window(
    qtbot: QtBot, tmp_path: Path, unit: int | None = METRES, **changes: Any
) -> tuple[PlotDialog, Tools]:
    _, _, document = house(tmp_path, unit)
    model = document.model_layout
    tools = Tools(tmp_path / "mine")
    told = tools.of(document, model.id)
    look = PlotLook(given=DEFAULT_PAPER, shown=(0.0, 0.0, 5.0, 4.0))
    told = replace(told, styles=replace(told.styles, look=look))
    draft = PlotDraft(replace(FITTED, **changes), tmp_path / "House-Model.pdf", PlotChoices())
    dialog = PlotDialog(document, model, draft, told, list)
    qtbot.addWidget(dialog)
    dialog.show()
    settle(qtbot, dialog)
    return dialog, tools


def test_the_window_for_the_model(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, tools = window(qtbot, tmp_path)
    fields = dialog.fields
    assert dialog.windowTitle() == "Plot - Model"
    assert dialog.apply.text() == "Apply to the model"
    areas = [fields.area.itemData(at) for at in range(fields.area.count())]
    assert areas == ["extents", "display", "window"]
    assert not fields.scaled.isEnabled()
    assert fields.fit.isChecked() and fields.center.isChecked()
    names = [fields.scale.itemText(at) for at in range(fields.scale.count())]
    assert {"1:50", "1:100"} <= set(names)
    # Without fitting, the largest scale at which it fits.
    fields.fit.click()
    settle(qtbot, dialog)
    assert fields.scale.currentText() == "1:75"
    assert dialog.side.header.text().endswith("1:75") and warned(dialog) == ("", [])
    choose(fields.area, "display")
    settle(qtbot, dialog)
    assert fields.plotted_box == (0.0, 0.0, 5.0, 4.0)
    dialog.apply.click()
    assert tools.kept[-1][0] == document_model(dialog)


def document_model(dialog: PlotDialog) -> int:
    return dialog._document.model_layout.id


def test_what_does_not_fit_is_offered_the_scale_that_does(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path, scale=0.1, offset=(3.0, 4.0))
    text, buttons = warned(dialog)
    assert "does not fit" in text and buttons == ["scale", "fit"]
    assert dialog.side.remedies["scale"].text() == "Use 1:75"
    dialog.side.remedies["scale"].click()
    settle(qtbot, dialog)
    assert dialog.fields.settings == replace(FITTED, scale=1.0 / 75.0), "in the middle"
    assert warned(dialog) == ("", [])


def test_the_window_closes_for_the_units(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, tools = window(qtbot, tmp_path, unit=None)
    tools.unit = "units"
    choose(dialog.fields.scale, 0.01)
    assert dialog.answer == ("units", dialog.draft) and not dialog.isVisible()


def test_a_scale_needs_the_models_unit(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, tools = window(qtbot, tmp_path, unit=None)
    fields = dialog.fields
    assert dialog.side.header.text().endswith("fitted to the paper")
    assert not fields.each.isEnabled()
    choose(fields.scale, 0.01)
    assert tools.asked == 1 and fields.settings.scale is None, "without an answer, none"
    tools.unit = METRES
    choose(fields.scale, 0.01)
    settle(qtbot, dialog)
    assert tools.asked == 2 and fields.settings.scale == 0.01
    size = fields.plotted_size
    assert size is not None and size[0] == pytest.approx(20000.0)
    assert dialog.side.header.text().endswith("1:100") and fields.each.isEnabled()
    choose(fields.scale, 0.02)
    assert tools.asked == 2, "once"


def test_from_a_sheet_to_the_model_and_back(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, _ = window(qtbot, tmp_path)
    document, model = dialog._document, document_model(dialog)
    dialog.several.click()
    rows = dialog.sheets.list
    last = rows.item(rows.count() - 1)
    assert last.text().startswith("Model\n") and last.checkState() == Qt.CheckState.Checked
    assert not dialog.sheets.all.isChecked()
    dialog.sheets.all.click()
    assert set(dialog.sheets.ticked) == {*(each.id for each in document.layouts), model}
    dialog.sheets.all.click()
    assert dialog.sheets.ticked == (model,), "all the sheets are the layouts"
    dialog.see(document.layouts[0].id)
    areas = [dialog.fields.area.itemData(at) for at in range(dialog.fields.area.count())]
    assert areas == ["layout", "extents", "window"]
    assert dialog.apply.text() == "Apply to layout"
    dialog.see(model)
    assert dialog.fields.settings.area == "extents" and dialog.fields.of_model


def test_its_page_setups_in_the_window(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog, tools = window(qtbot, tmp_path)
    document = dialog._document
    document.put_model_page_setup("Site", page(scale=0.005, plot_styles="office.ctb"))
    document.put_page_setup("Sheet", CadPage(A3))
    dialog._follow()
    names = dialog.setups.names
    assert [names.itemText(at) for at in range(names.count())] == ["<None>", "Site", "Sheet"]
    choose(names, "Site")
    assert dialog.fields.settings.scale == 0.005 and names.currentText() == "Site"
    choose(names, "Sheet")
    assert dialog.fields.settings == replace(FITTED, paper=A3, margins=(0.0,) * 4)
    assert names.currentText() == "Sheet"
    dialog.fields.change(lineweights=False)
    assert names.currentText() == "<None>"
    asked: list[Any] = []

    def run(dialog_asked: Any, does: Callable[[], object]) -> None:
        asked.append((dialog_asked.name, dialog_asked.said.text()))
        dialog_asked.typed.setText("site")
        asked.append(dialog_asked.said.text())
        does()

    monkeypatch.setattr("arqstudiocad.ui.plot_dialog.run", run)
    dialog.setups.make.click()
    assert asked[0][0] == "Model on A3" and asked[1] == "There is one by that name: it is replaced."
    assert tools.setups[-1][:2] == (document_model(dialog), "site")
