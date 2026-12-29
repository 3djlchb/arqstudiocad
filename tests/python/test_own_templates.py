"""One's own templates of sheets (ADR 0074 D12): their files, writing one, and
what they do from the page setups' window."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, harness
from test_page_setups import USUAL, World
from test_plot_window import choose, of

from arqstudiocad.core import CadApplication, CadDocument
from arqstudiocad.layout_making import (
    DEFAULT_PAPER,
    PICTURE,
    ChosenLayouts,
    DrawLayout,
    Picture,
)
from arqstudiocad.layout_viewports import printable
from arqstudiocad.page_setups import find_setup, page_of
from arqstudiocad.paths import sheet_template
from arqstudiocad.sheet_templates import (
    SheetAsked,
    SheetTemplate,
    SheetTemplates,
    TemplateTools,
    blank_sheet,
    made_with,
    opened,
    sheet_alone,
    templates_of,
    wearing,
    windows_in,
)
from arqstudiocad.template_draft import TemplateDraft
from arqstudiocad.ui.page_import_dialog import ImportDialog
from arqstudiocad.ui.page_setup_editor import PageSetupEditor
from arqstudiocad.ui.page_setups_dialog import PageSetupsDialog
from arqstudiocad.ui.sheet_template_editor import SheetTemplateEditor
from arqstudiocad.ui.template_dialog import TemplateDialog

A2: tuple[float, float] = (594.0, 420.0)
A3: tuple[float, float] = (420.0, 297.0)


def drafting(app: CadApplication) -> TemplateTools:
    """What writing a template needs."""
    return TemplateTools(app, SheetTemplates(), Path())


def frames(document: CadDocument, layout: int) -> list[tuple[float, float]]:
    return [(each.width, each.height) for each in document.layout_viewports(layout)]


# Their files


def test_they_are_drawings_in_the_users_folder(tmp_path: Path) -> None:
    app, library = CadApplication(), SheetTemplates(tmp_path / "mine")
    assert library.own() == [] == SheetTemplates().own()
    sheet = blank_sheet(app, DEFAULT_PAPER, "x")
    made = library.save(sheet, " Lámina A4 ")
    assert made == SheetTemplate("Lámina A4", tmp_path / "mine" / "Lámina A4.dwg")
    assert made.own and library.find("LÁMINA A4") == made and library.own() == [made]
    (tmp_path / "mine" / "notes.txt").write_text("not one")
    library.save(sheet, "alfa")
    assert [each.name for each in library.own()] == ["alfa", "Lámina A4"]
    # Changed: in its place, and called something else.
    library.save(sheet, "Zeta", now="ALFA")
    assert [each.name for each in library.own()] == ["Lámina A4", "Zeta"]
    assert library.free_name("Zeta") == "Zeta 2" and library.free_name("Beta") == "Beta"
    with pytest.raises(OSError):
        library.remove("Zeta", lambda _path: False)
    binned: list[Path] = []

    def bins(path: Path) -> bool:
        binned.append(path)
        return True

    library.remove("zeta", bins)
    assert binned == [tmp_path / "mine" / "Zeta.dwg"]
    with pytest.raises(OSError):
        library.remove("Nobody", lambda _path: True)
    with pytest.raises(OSError):
        SheetTemplates().save(sheet, "x")


def test_what_one_may_be_called(tmp_path: Path) -> None:
    library = SheetTemplates(tmp_path)
    library.save(blank_sheet(CadApplication(), DEFAULT_PAPER, "x"), "Office")
    for wrong in ("", "  ", "a/b", "con", "x.", "a=b", "a,b"):
        assert library.name_problem(wrong), wrong
    assert "another" in library.name_problem("OFFICE")
    assert library.name_problem("OFFICE", "office") == "" == library.name_problem("Sheet A3 v2")


def test_ours_are_the_sheets_shipped() -> None:
    app = CadApplication()
    source = app.open_document(sheet_template("en"))
    ours = templates_of(source)
    assert len(ours) == 7 and not any(each.own for each in ours)
    with opened(app, ours[2]) as (again, sheet):
        assert sheet.name == ours[2].name and again.id != source.id
    assert app.document_ids() == [source.id], "let go of"


# Writing one


def test_viewports_fill_what_is_printed() -> None:
    box = ((0.0, 0.0), (110.0, 60.0))
    assert windows_in(box, 0) == [] and windows_in(box, 1) == [box]
    assert windows_in(box, 2) == [((0.0, 0.0), (50.0, 60.0)), ((60.0, 0.0), (110.0, 60.0))]
    assert windows_in(box, 3) == [
        ((0.0, 0.0), (50.0, 60.0)),
        ((60.0, 35.0), (110.0, 60.0)),
        ((60.0, 0.0), (110.0, 25.0)),
    ]


def test_one_from_nothing(tmp_path: Path) -> None:
    app = CadApplication()
    draft = TemplateDraft(drafting(app), "Mine", DEFAULT_PAPER)
    assert [each.name for each in draft.document.layouts] == ["Mine"]
    assert draft.windows == 1 and frames(draft.document, draft.sheet.id) == [(287.0, 200.0)]
    assert not draft.drawn
    draft.set_windows(2)
    assert frames(draft.document, draft.sheet.id) == [(138.5, 200.0)] * 2
    # Those asked for fill any paper.
    draft.set_page(replace(draft.page, paper=(A3, (10.0,) * 4)))
    assert draft.sheet.paper_size == A3
    assert frames(draft.document, draft.sheet.id) == [(195.0, 277.0)] * 2
    draft.set_windows(0)
    assert frames(draft.document, draft.sheet.id) == []
    draft.call("Other")
    assert draft.sheet.name == "Other"
    draft.close()
    assert app.document_ids() == []


def test_one_from_a_sheet_leaves_the_drawing(tmp_path: Path) -> None:
    world = World(tmp_path)
    app, document = world.application, world.document
    before = document.undo_history
    draft = TemplateDraft(drafting(app), "Mine", USUAL, document, world.first)
    assert draft.windows is None
    was = frames(document, world.first)
    assert frames(draft.document, draft.sheet.id) == was
    # On a smaller paper they are trimmed, and what is drawn is there.
    draft.set_page(replace(draft.page, paper=DEFAULT_PAPER))
    box = printable(draft.sheet)
    assert box is not None and draft.document.viewports_cut(draft.sheet.id) == []
    assert frames(draft.document, draft.sheet.id) != was
    assert document.undo_history == before and of(document, world.first).paper_size != A4
    draft.close()


A4 = DEFAULT_PAPER[0]


def test_what_is_drawn_comes_with_it() -> None:
    app = CadApplication()
    source = app.open_document(sheet_template("en"))
    titled = next(each for each in source.layouts if "A3" in each.name)
    draft = TemplateDraft(drafting(app), "Mine", DEFAULT_PAPER, source, titled.id)
    assert not draft.drawn, "its title block is known"
    source.bring_to_front(titled.id)
    source.add_line((0.0, 0.0), (9.0, 9.0))
    draft = TemplateDraft(drafting(app), "Mine", DEFAULT_PAPER, source, titled.id)
    assert draft.drawn
    alone, left_out = sheet_alone(app, source, titled.id, "Alone")
    assert not left_out and [each.name for each in alone.layouts] == ["Alone"]


# In a drawing


def test_a_sheet_wears_the_page_of_a_template(tmp_path: Path) -> None:
    world = World(tmp_path)
    document, first, second = world.document, world.first, world.second
    template = SheetTemplate("Office", tmp_path / "Office.dwg")
    page = replace(page_of(of(document, first), USUAL), paper=(A2, (7.0,) * 4))

    def give(layouts: list[int], **changes: Any) -> str:
        called, steps = wearing(document, layouts, template, replace(page, **changes), USUAL)
        for step in steps:
            step(document)
        return called

    assert give([first]) == "Office"
    assert of(document, first).paper_size == A2 and of(document, first).page_setup == "Office"
    assert made_with(document, "OFFICE") == [of(document, first)]
    give([second])
    assert len(document.page_setups) == 1, "it says the same"
    # Another page: one that others use is not theirs to change…
    assert give([second], paper=(A3, (7.0,) * 4)) != "Office"
    assert of(document, first).paper_size == A2 and of(document, second).paper_size == A3
    # …but of those that use it, it is.
    assert give([first], paper=(A4, (7.0,) * 4)) == "Office"
    assert of(document, first).paper_size == A4
    # Ours say nothing in the sheet: they never change.
    ours = replace(template, name="Ours", layout="Ours")
    for step in wearing(document, [first], ours, page, USUAL)[1]:
        step(document)
    assert made_with(document, "Office") == [of(document, second)]
    assert made_with(document, "Ours") == []


def test_which_it_was_made_with_is_undone_too() -> None:
    document = CadApplication().create_document("x")
    sheet = document.layouts[0].id
    changes = document.set_sheet_template([sheet], "Office")
    assert not changes.is_empty and document.is_modified
    document.undo()
    assert document.sheet_template(sheet) is None and not document.undo_history
    document.begin_group("PAGESETUP")
    document.set_sheet_template([sheet], "Office")
    document.rename_layout(sheet, "A")
    document.end_group()
    document.undo()
    assert document.sheet_template(sheet) is None


def test_a_new_sheet_is_made_with_one(tmp_path: Path) -> None:
    ui = FakeUi()
    h = harness(ui)
    h.runner.context.sheet_templates = tmp_path / "mine"
    document = h.session.new_document()
    document.set_scale_unit(6)
    document.add_line((0.0, 0.0), (20.0, 10.0))
    draft = TemplateDraft(drafting(h.session.app), "Office", DEFAULT_PAPER)
    draft.set_page(replace(draft.page, paper=(A3, (10.0,) * 4)))
    template = SheetTemplates(tmp_path / "mine").save(draft.document, "Office")
    draft.close()
    h.session.show_layout(document, document.layouts[0].id)
    ui.page_answer = lambda *_: SheetAsked(template)
    before = document.undo_history
    h.run("PAGESETUP")
    made = document.layouts[-1]
    assert (made.name, made.paper_size, made.page_setup) == ("Office", A3, "Office")
    assert document.front_layout == made.id and made_with(document, "Office") == [made]
    (viewport,) = document.layout_viewports(made.id)
    assert viewport.locked and viewport.reduction == pytest.approx(50.0)
    assert len(document.undo_history) == len(before) + 1, "one step"
    ours = templates_of(h.session.app.open_document(sheet_template("en")))[0]
    open_now = h.session.app.document_ids()
    ui.page_answer = lambda *_: SheetAsked(ours)
    h.run("PAGESETUP")
    assert document.layouts[-1].name == ours.name and h.session.app.document_ids() == open_now
    gone = replace(template, path=tmp_path / "gone.dwg")
    ui.page_answer = lambda *_: SheetAsked(gone)
    h.run("PAGESETUP")
    assert "cannot be read" in h.messages()[-1] and len(document.layouts) == 3
    assert h.session.app.document_ids() == open_now


def test_layout_from_template_offers_them_first(tmp_path: Path) -> None:
    ui = FakeUi()
    h = harness(ui)
    h.runner.context.sheet_templates = tmp_path / "mine"
    document = h.session.new_document()
    document.set_scale_unit(6)
    document.add_line((0.0, 0.0), (20.0, 10.0))
    sheet = blank_sheet(h.session.app, (A3, (10.0,) * 4), "Office")
    template = SheetTemplates(tmp_path / "mine").save(sheet, "Office")
    drawn: list[Picture | None] = []

    def choose(source: CadDocument, draw: DrawLayout) -> ChosenLayouts:
        draw(template.path, drawn.append)
        draw(source.layouts[0].id, drawn.append)
        return [template.path, source.layouts[0].id]

    ui.layouts_answer = choose
    before, open_now = document.undo_history, h.session.app.document_ids()
    h.run("LAYOUT", "Template")
    assert h.session.app.document_ids() == open_now, "they are let go of"
    assert ui.own_templates == [template.path]
    assert [each is not None and each[:2] for each in drawn] == [PICTURE, PICTURE]
    first, second = document.layouts[-2:]
    assert first.name == "Office" == first.page_setup and made_with(document, "Office") == [first]
    assert second.name == "A4 with title block" and document.front_layout == first.id
    assert len(document.undo_history) == len(before) + 1, "one step"
    # One that cannot be read leaves nothing of the others.
    template.path.write_bytes(b"no longer one")
    ui.layouts_answer = lambda source, _draw: [source.layouts[0].id, template.path]
    count = len(document.layouts)
    h.run("LAYOUT", "Template")
    assert "cannot be read" in " ".join(h.messages()) and len(document.layouts) == count


def test_its_window_shows_them(qtbot: QtBot, tmp_path: Path) -> None:
    source = CadApplication().open_document(sheet_template("en"))
    path = tmp_path / "Office.dwg"
    dialog = TemplateDialog(source, [path], lambda _what, _show: None)
    qtbot.addWidget(dialog)
    assert dialog.list.item(0).text() == "Office\nMy template"
    assert dialog.chosen == [path] and dialog.list.count() == 8


# The window


def group_of(world: World, qtbot: QtBot) -> PageSetupsDialog:
    dialog = world.manager(qtbot)
    group = dialog.templates
    qtbot.waitUntil(lambda: not group._undrawn and not group._drawing, timeout=10000)
    return dialog


def pick(dialog: PageSetupsDialog, name: str) -> None:
    names = [each.name for each in dialog.templates.templates]
    dialog.templates.list.setCurrentRow(names.index(name))


def edits(
    monkeypatch: pytest.MonkeyPatch, *does: Callable[[SheetTemplateEditor], None]
) -> list[SheetTemplateEditor]:
    """Has the editor do each of ``does`` and be accepted."""
    left, seen = list(does), []

    def run(editor: SheetTemplateEditor) -> int:
        seen.append(editor)
        editor.show()
        left.pop(0)(editor)
        if editor.isVisible():
            editor.ok.click()
        return editor.result()

    monkeypatch.setattr(SheetTemplateEditor, "exec", run)
    return seen


def office(world: World) -> SheetTemplate:
    draft = TemplateDraft(drafting(world.application), "Office", USUAL)
    draft.set_page(replace(draft.page, paper=(A2, (10.0,) * 4)))
    try:
        return world.templates.save(draft.document, "Office")
    finally:
        draft.close()


def test_the_window_shows_the_users_first(qtbot: QtBot, tmp_path: Path) -> None:
    world = World(tmp_path)
    office(world)
    dialog = group_of(world, qtbot)
    group = dialog.templates
    assert [each.own for each in group.templates] == [True] + [False] * 7
    first = group.list.item(0)
    assert first.text() == "Office\nA2" and "594 x 420" in first.toolTip()
    assert not first.icon().isNull()
    assert group.remove.isEnabled()
    group.list.setCurrentRow(1)
    assert not group.remove.isEnabled() and group.modify.isEnabled()
    open_now = world.application.document_ids()
    assert open_now == [world.document.id], "they are let go of"


def test_using_one_gives_the_sheet_its_page(qtbot: QtBot, tmp_path: Path) -> None:
    world = World(tmp_path)
    office(world)
    dialog = group_of(world, qtbot)
    pick(dialog, "Office")
    dialog.templates.use.click()
    assert of(world.document, world.first).page_setup == "Office" == dialog.chosen
    assert dialog.notice.text() == "A-02 uses Office."
    assert of(world.document, world.first).paper_size == A2
    dialog.templates.sheet.click()
    assert isinstance(dialog.asked, SheetAsked) and dialog.asked.template.name == "Office"
    assert not dialog.isVisible()


def test_one_is_made_from_the_sheet_in_front(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    dialog = group_of(world, qtbot)

    def change(editor: SheetTemplateEditor) -> None:
        assert editor.name.text() == "My sheet" and editor.base.currentData() == "sheet"
        assert editor.windows.currentText().startswith("As they are: 1")
        editor.name.setText("a/b")
        editor.name.textEdited.emit("a/b")
        assert not editor.ok.isEnabled() and editor.said.text()
        editor.name.setText("Office")
        editor.name.textEdited.emit("Office")
        assert editor.ok.isEnabled() and not editor.said.text()
        choose(editor.paper, "A2")
        assert editor.draft.sheet.paper_size == A2 and editor.lying.isChecked()
        editor.upright.click()
        assert editor.draft.sheet.paper_size == (420.0, 594.0)
        assert "A2, portrait" in editor.side.header.text()
        choose(editor.windows, 3)
        assert len(editor.draft.document.layout_viewports(editor.draft.sheet.id)) == 3
        assert editor.windows.findData(None) < 0, "there are no others to leave"

    edits(monkeypatch, change)
    dialog.templates.new.click()
    made = world.templates.find("Office")
    assert made is not None and dialog.templates.chosen == made
    assert dialog.notice.text() == "Template Office saved."
    with opened(world.application, made) as (source, sheet):
        assert (sheet.name, sheet.paper_size) == ("Office", (420.0, 594.0))
        assert len(source.layout_viewports(sheet.id)) == 3


def test_what_it_starts_as(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path)
    dialog = group_of(world, qtbot)
    titled = next(each for each in dialog.templates.templates if "A2" in each.name)

    def change(editor: SheetTemplateEditor) -> None:
        choose(editor.base, "nothing")
        assert editor.windows.currentText() == "One" and not editor.draft.drawn
        choose(editor.paper, "A1")
        assert editor.side.notice_bar.isHidden(), "nothing is drawn on it"
        editor.base.setCurrentIndex(editor.base.findText(titled.name))
        editor.base.activated.emit(editor.base.currentIndex())
        assert not editor.draft.drawn and editor.draft.sheet.paper_size == A2
        editor.draft.document.add_line((0.0, 0.0), (9.0, 9.0))
        assert editor.side.notice_bar.isHidden()
        choose(editor.paper, "A3")
        assert "stays as it was" in editor.side.notice.text()
        choose(editor.paper, "A2")
        assert editor.side.notice_bar.isHidden()

    edits(monkeypatch, change)
    dialog.templates.new.click()
    assert world.templates.find("My sheet") is not None
    assert world.application.document_ids() == [world.document.id]


def test_its_page_is_written_as_any_other(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    before = world.document.undo_history
    office(world)
    dialog = group_of(world, qtbot)

    def page(editor: PageSetupEditor) -> int:
        assert editor.fields.pick.isHidden()
        editor.fields.change(plot_styles="monochrome.ctb")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PageSetupEditor, "exec", page)

    def change(editor: SheetTemplateEditor) -> None:
        assert editor.base.isHidden() and "Office" in editor.windowTitle()
        editor.change_page.click()
        assert "monochrome.ctb" in editor.says.text()

    edits(monkeypatch, change)
    pick(dialog, "Office")
    dialog.templates.modify.click()
    made = world.templates.find("Office")
    assert made is not None and len(world.templates.own()) == 1
    with opened(world.application, made) as (_, sheet):
        assert sheet.plot_styles == "monochrome.ctb"
    assert world.document.undo_history == before


def answers(monkeypatch: pytest.MonkeyPatch, *names: str) -> list[str]:
    """Has the questions be answered with the buttons called ``names``."""
    left, asked = list(names), []

    def run(box: QMessageBox) -> int:
        asked.append(box.text())
        wanted = left.pop(0)
        next(each for each in box.buttons() if each.text() == wanted).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", run)
    return asked


def test_the_sheets_made_with_it_change_when_wanted(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    document = world.document
    office(world)
    dialog = group_of(world, qtbot)
    pick(dialog, "Office")
    dialog.templates.use.click()

    def rename(editor: SheetTemplateEditor) -> None:
        editor.name.setText("Studio")
        choose(editor.paper, "A3")

    def smaller(editor: SheetTemplateEditor) -> None:
        choose(editor.paper, "A4")

    edits(monkeypatch, rename, smaller)
    asked = answers(monkeypatch, "Only the Template", "Change the Sheets")
    pick(dialog, "Office")
    dialog.templates.modify.click()
    assert asked == ["These sheets were made with it: A-02."]
    assert of(document, world.first).paper_size == A2, "as it was"
    assert made_with(document, "Studio") == [of(document, world.first)]
    pick(dialog, "Studio")
    dialog.templates.modify.click()
    assert of(document, world.first).paper_size == A4
    assert of(document, world.first).page_setup == "Studio"
    assert find_setup(document, "Office") is not None


def test_one_of_ours_is_copied_to_be_changed(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    dialog = group_of(world, qtbot)
    ours = dialog.templates.templates[0]

    def change(editor: SheetTemplateEditor) -> None:
        assert editor.name.text() == ours.name and editor.base.currentText() == ours.name

    edits(monkeypatch, change)
    dialog.templates.list.setCurrentRow(0)
    dialog.templates.modify.click()
    made = world.templates.find(ours.name)
    assert made is not None and made.own


def test_one_is_taken_away(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path)
    office(world)
    dialog = group_of(world, qtbot)
    pick(dialog, "Office")
    dialog.templates.use.click()
    buttons = QMessageBox.StandardButton
    said = [buttons.No, buttons.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: said.pop(0))
    monkeypatch.setattr(
        "arqstudiocad.ui.sheet_templates_group.move_to_bin", lambda path: path.unlink() is None
    )
    dialog.templates.remove.click()
    assert world.templates.find("Office") is not None
    dialog.templates.remove.click()
    assert world.templates.own() == [] and dialog.notice.text() == "Office is in the bin."
    assert of(world.document, world.first).page_setup == "Office", "the sheet stays"


def test_those_of_another_drawing_come_in(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    office(world)
    other = world.application.create_document("Plans")
    other.rename_layout(other.layouts[0].id, "Office")
    for name in ("Details", "Not this one"):
        other.add_layout(name, A3, (5.0,) * 4)
    other.save(tmp_path / "Plans.dwg")
    world.application.close_document(other.id)
    dialog = group_of(world, qtbot)
    world.drawing = tmp_path / "Plans.dwg"

    def run(asked: ImportDialog) -> int:
        texts = [asked.list.item(row).text() for row in range(asked.list.count())]
        assert "it comes in as Office 2" in texts[0] and "A3" in texts[1]
        asked.list.item(2).setCheckState(asked.list.item(2).checkState().Unchecked)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ImportDialog, "exec", run)
    dialog.templates.bring.click()
    qtbot.waitUntil(lambda: dialog.notice.text().startswith("Templates imported"), timeout=10000)
    assert dialog.notice.text() == "Templates imported: Office 2, Details."
    assert [each.name for each in world.templates.own()] == ["Details", "Office", "Office 2"]
    assert dialog.templates.chosen == world.templates.find("Details")


def test_a_template_that_cannot_be_read_is_said(qtbot: QtBot, tmp_path: Path) -> None:
    world = World(tmp_path)
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "Broken.dwg").write_bytes(b"not a drawing")
    dialog = group_of(world, qtbot)
    pick(dialog, "Broken")
    dialog.templates.use.click()
    assert dialog.notice.text().startswith("Broken cannot be read")
