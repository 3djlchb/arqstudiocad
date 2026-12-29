"""Making and changing layouts by command (ADR 0072 D6; delivery 5): LAYOUT,
LAYOUTNEW and PAGESETUP."""

from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from layout_samples import sheet_file
from test_commands import FakeUi, FakeView, Harness, harness

from arqstudiocad.core import CadApplication, CadDocument, CadLayout
from arqstudiocad.events import ViewportsChanged
from arqstudiocad.layout_making import (
    ChosenLayouts,
    DrawLayout,
    GivenPaper,
    Picture,
    device_text,
    free_name,
    layout_picture,
    next_name,
    page_text,
    paper_name,
    valid_page,
)

A4: GivenPaper = ((297.0, 210.0), (5.0, 5.0, 5.0, 5.0))


def model(ui: Any = None, unit: int = 6) -> tuple[Harness, CadDocument]:
    """A new drawing in metres with 10 by 6 of them drawn."""
    h = harness(ui)
    document = h.session.new_document()
    document.set_units(document.units.replace(insertion_units=unit))
    document.add_line((0, 0), (10, 6))
    return h, document


def names(document: CadDocument) -> list[str]:
    return [layout.name for layout in document.layouts]


def front(document: CadDocument) -> CadLayout:
    return next(each for each in document.layouts if each.id == document.front_layout)


def undone(h: Harness, document: CadDocument, steps: int = 1) -> None:
    for _ in range(steps):
        h.session.report(document, document.undo())


# Names and papers


def test_names_are_the_first_free(tmp_path: Path) -> None:
    _, document = model()
    assert names(document) == ["Layout1"] and next_name(document) == "Layout2"
    document.add_layout("LAYOUT2", *A4)
    assert next_name(document) == "Layout3"
    assert free_name(document, "Plan") == "Plan"
    assert free_name(document, "layout1") == "layout1 (2)"
    document.add_layout("Layout1 (2)", *A4)
    assert free_name(document, "Layout1") == "Layout1 (3)"


def test_papers_are_said_by_their_name() -> None:
    assert paper_name((420.0, 297.0)) == "A3" == paper_name((297.0, 420.0))
    assert paper_name((431.8, 279.4)) == "ANSI B" and paper_name((400.0, 300.0)) is None
    assert page_text((420.0, 297.0)) == "A3, landscape, 420 x 297 mm"
    assert page_text((300.0, 400.5)) == "Custom, portrait, 300 x 400.5 mm"


@pytest.mark.parametrize(
    ("size", "margins", "good"),
    [
        ((420, 297), (0, 0, 0, 0), True),
        ((420, 297), (200, 100, 219, 196), True),
        ((420, 297), (200, 0, 220, 0), False),
        ((420, 297), (0, 100, 0, 197), False),
        ((420, 297), (-1, 0, 0, 0), False),
        ((0, 297), (0, 0, 0, 0), False),
        ((20001, 297), (0, 0, 0, 0), False),
    ],
)
def test_a_page_is_valid_where_the_core_takes_it(size: Any, margins: Any, good: bool) -> None:
    _, document = model()
    assert valid_page(size, margins) is good
    if good:
        document.add_layout("B", size, margins)
    else:
        with pytest.raises(Exception, match="paper size"):
            document.add_layout("B", size, margins)


# LAYOUTNEW


def test_a_new_layout_shows_the_whole_model_at_a_usual_scale() -> None:
    h, document = model()
    h.runner.context.layout_paper = lambda: ((420.0, 297.0), (5.0, 5.0, 5.0, 5.0))
    steps = len(document.undo_history)
    h.run("LAYOUTNEW")
    assert names(document) == ["Layout1", "Layout2"] and h.runner.active is None
    layout = front(document)
    assert layout.name == "Layout2" and layout.paper_size == pytest.approx((420, 297))
    (viewport,) = document.layout_viewports(layout.id)
    # 10 m by 6 m in 410 by 287: at 1:25 they would be 400 by 240.
    assert viewport.reduction == pytest.approx(25) and viewport.locked and viewport.on
    assert (viewport.width, viewport.height) == pytest.approx((410, 287))
    assert viewport.view_center == pytest.approx((5.0, 3.0))
    assert "Layout Layout2: A3, landscape, 420 x 297 mm, a viewport at 1:25." in h.messages()
    assert len(document.undo_history) == steps + 1, "one step"
    undone(h, document)
    assert names(document) == ["Layout1"] and document.front_layout is None


def test_a_new_layout_asks_what_the_drawing_does_not_say() -> None:
    ui = FakeUi(scale_unit_answer=6)
    h, document = model(ui, unit=0)
    h.run("LAYOUTNEW")
    assert ui.asked == ["scale unit"] and document.scale_unit == 6
    assert document.layout_viewports(front(document).id)[0].reduction is not None
    undone(h, document)
    assert document.scale_unit is None, "in the same step"
    # Without an answer there is one, at no scale.
    ui.scale_unit_answer = None
    h.run("LAYOUTNEW")
    viewport = document.layout_viewports(front(document).id)[0]
    assert viewport.reduction is None and not viewport.locked
    assert h.messages()[-1] == "Layout Layout2: A4, landscape, 297 x 210 mm."


def test_escape_while_it_asks_leaves_nothing() -> None:
    h, document = model(unit=0)
    h.run("LAYOUTNEW")
    assert h.runner.active == "LAYOUTNEW", "the unit, on the command line"
    h.runner.cancel()
    assert names(document) == ["Layout1"] and document.front_layout is None
    assert not document.in_group
    # From a layout, back to it.
    h.session.show_layout(document, document.layouts[0].id)
    h.run("LAYOUTNEW")
    h.runner.cancel()
    assert names(document) == ["Layout1"] and front(document).name == "Layout1"


# LAYOUT


def test_new_asks_its_name_and_refuses_one_taken() -> None:
    h, document = model()
    h.run("LAYOUT", "N", "LAYOUT1")
    assert h.runner.active == "LAYOUT" and names(document) == ["Layout1"]
    assert "There is a layout Layout1 already." in h.messages()
    h.runner.execute("Ground floor")
    assert front(document).name == "Ground floor"
    h.run("LO", "N", "")
    assert names(document)[-1] == "Layout2"


def test_a_name_that_cannot_be_leaves_everything_as_it_was() -> None:
    h, document = model()
    h.run("LAYOUT", "N", "a/b")
    assert h.runner.active is None and names(document) == ["Layout1"]
    assert not document.in_group and document.front_layout is None


def test_copy_puts_it_beside_and_in_front(tmp_path: Path) -> None:
    h = harness()
    document = h.session.open_document(sheet_file(tmp_path, True, flags=0x8000, twist=0.0))
    h.run("LAYOUT", "N", "Last")
    h.run("LAYOUT", "C", "Layout1", "")
    assert names(document) == ["Layout1", "Layout1 (2)", "Last"]
    assert front(document).name == "Layout1 (2)"
    first, copy = document.layouts[:2]
    assert copy.paper_size == first.paper_size and copy.margins == first.margins
    was, now = document.layout_viewports(first.id), document.layout_viewports(copy.id)
    assert [v.reduction for v in now] == [v.reduction for v in was] and len(now) == 1
    undone(h, document)
    assert names(document) == ["Layout1", "Last"]


def test_rename_delete_and_set() -> None:
    h, document = model()
    h.run("LAYOUT", "N", "B")
    h.run("LAYOUT", "R", "", "b2")
    assert names(document) == ["Layout1", "b2"], "the one in front is the default"
    h.run("LAYOUT", "R", "B2", "B2")
    assert names(document) == ["Layout1", "B2"], "its capitals alone"
    h.run("LAYOUT", "S", "none")
    assert "There is no layout none." in h.messages()
    h.runner.execute("layout1")
    assert front(document).name == "Layout1"
    h.run("LAYOUT", "D", "")
    assert names(document) == ["B2"] and document.front_layout is None, "Model"
    h.run("LAYOUT", "D", "B2")
    assert names(document) == ["B2"] and h.messages()[-1] == "A drawing always has one layout."
    undone(h, document)
    assert names(document) == ["Layout1", "B2"]


def test_the_layouts_are_listed_with_their_page() -> None:
    h, document = model()
    document.add_layout("B", (297.0, 420.0))
    h.run("LAYOUT", "?")
    assert h.messages()[-2:] == ["Layout1: without a paper", "B: A3, portrait, 297 x 420 mm"]


def test_what_is_announced_follows_the_layouts() -> None:
    h, document = model()
    told: list[int] = []
    h.session.bus.subscribe(ViewportsChanged, lambda event: told.append(event.document_id))
    made, changes = document.add_layout("B", *A4)
    h.session.report(document, changes)
    h.session.show_layout(document, made)
    assert len(told) == 2
    h.session.edit(document, lambda d: d.rename_layout(made, "C"))
    assert len(told) == 3
    h.session.edit(document, lambda d: d.set_page(made, (420.0, 297.0)))
    assert len(told) == 3, "its page is not its name"
    undone(h, document, 3)
    assert len(told) == 5, "renamed back, and gone"


# Template and Saveas


def template(folder: Path) -> Path:
    """A drawing with the sheets A and B."""
    source = CadApplication().create_document("source")
    source.add_line((0, 0), (10, 6))
    for name, size in (("A", (420.0, 297.0)), ("B", (297.0, 210.0))):
        made, _ = source.add_layout(name, size)
        source.bring_to_front(made)
        source.add_viewports([((0, 0), (100, 80))])
        source.add_line((0, 100), (50, 100))
    source.delete_layout(source.layouts[0].id)
    path = folder / "office.dwg"
    source.save(path)
    return path


def test_layouts_come_from_a_template_chosen_by_their_picture(tmp_path: Path) -> None:
    seen: list[Picture | None] = []

    def both(source: CadDocument, draw: DrawLayout) -> ChosenLayouts:
        if "A" not in names(source):
            return "another"
        for each in source.layouts:
            draw(each.id, seen.append)
        return [each.id for each in source.layouts]

    ui = FakeUi(layout_template=template(tmp_path), layouts_answer=both)
    h, document = model(ui)
    steps = len(document.undo_history)
    h.run("LAYOUT", "T")
    assert names(document) == ["Layout1", "A", "B"] and front(document).name == "A"
    assert len(document.undo_history) == steps + 1
    assert len(seen) == 2
    for picture in seen:
        assert picture is not None
        width, height, pixels = picture
        assert (width, height) == (220, 160) and len(pixels) == 4 * 220 * 160
        assert len(set(zip(*[iter(pixels)] * 4, strict=True))) > 2, "the paper, and what is on it"
    for layout in document.layouts[1:]:
        assert len(document.layout_viewports(layout.id)) == 1
    # Again: the same drawing, without asking which, the names numbered.
    h.run("LAYOUT", "T")
    assert ui.asked.count("layout template") == 1
    assert names(document)[-2:] == ["A (2)", "B (2)"]
    assert h.session.app.document_ids() == [document.id], "the template is closed"
    undone(h, document, 2)
    assert names(document) == ["Layout1"] and document.front_layout is None


def test_another_drawing_may_be_chosen_and_all_of_it_cancelled(tmp_path: Path) -> None:
    answers: list[ChosenLayouts | None] = ["another", "another", None]
    ui = FakeUi(layout_template=template(tmp_path), layouts_answer=lambda *_: answers.pop(0))
    h, document = model(ui)
    h.run("LAYOUT", "T")
    assert ui.asked == ["layouts", "layout template", "layouts", "layout template", "layouts"]
    assert names(document) == ["Layout1"] and h.runner.active is None
    ui.layout_template = None
    answers.append("another")
    h.run("LAYOUT", "T")
    assert ui.asked[-1] == "layout template" and names(document) == ["Layout1"]


def test_a_template_by_name_on_the_command_line(tmp_path: Path) -> None:
    h, document = model()
    h.run("LAYOUT", "T", str(template(tmp_path)), "b")
    assert names(document) == ["Layout1", "B"]
    h.run("LAYOUT", "T", str(tmp_path / "none.dwg"))
    assert h.runner.active is None and "none.dwg" in h.messages()[-1]


# Our sheets (D7)


def sheets(kept: list[str], *chosen: str) -> Callable[..., ChosenLayouts]:
    """Answers with the layouts called so, and keeps the names offered."""

    def answer(source: CadDocument, _: object) -> ChosenLayouts:
        kept[:] = names(source)
        return [each.id for each in source.layouts if each.name in chosen]

    return answer


def test_our_sheets_are_offered_first_and_show_the_model() -> None:
    offered: list[str] = []
    ui = FakeUi(layouts_answer=sheets(offered, "A3 with title block"))
    h, document = model(ui)
    steps = len(document.undo_history)
    h.run("LAYOUT", "T")
    assert ui.asked == ["layouts"], "no drawing is asked for"
    assert offered[0] == "A4 with title block" and len(offered) == 7
    assert names(document) == ["Layout1", "A3 with title block"]
    assert len(document.undo_history) == steps + 1
    (viewport,) = document.layout_viewports(front(document).id)
    usual = [reduction for _, reduction in document.usual_scales()]
    assert viewport.reduction is not None and viewport.locked
    assert min(abs(viewport.reduction / each - 1) for each in usual) < 1e-9
    bounds = document.model_bounds
    assert bounds is not None
    middle = [(a + b) / 2 for a, b in zip(bounds.min, bounds.max, strict=True)]
    assert viewport.view_center == pytest.approx(middle)
    scale = document.scale_name(viewport.reduction)
    assert h.messages()[-1].endswith(f"420 x 297 mm, a viewport at {scale}.")
    # The title block is one object, and each of its data another.
    assert "Title block A3" in document.block_names
    kinds = Counter(each.kind for each in document.get_entities())
    assert (kinds["INSERT"], kinds["TEXT"]) == (1, 6)
    undone(h, document, 1)
    assert names(document) == ["Layout1"]


def test_our_sheets_have_no_scale_when_nobody_says_the_unit() -> None:
    h, document = model(FakeUi(layouts_answer=sheets([], "A3 with title block")), unit=0)
    h.run("LAYOUT", "T")
    (viewport,) = document.layout_viewports(front(document).id)
    assert viewport.reduction is None and not viewport.locked
    assert viewport.view_center == pytest.approx((5.0, 3.0)), "all of the model all the same"


def test_a_sheet_of_ours_without_viewports_has_none() -> None:
    ui = FakeUi(layouts_answer=sheets([], "A2 with title block and no viewports"))
    h, document = model(ui)
    h.run("LAYOUT", "T")
    assert document.layout_viewports(front(document).id) == []
    assert h.messages()[-1].endswith("A2, landscape, 594 x 420 mm.")


def test_our_sheets_come_back_after_a_drawing(tmp_path: Path) -> None:
    offered: list[list[str]] = []
    answers: list[ChosenLayouts | None] = ["another", "included", None]

    def answer(source: CadDocument, _: object) -> ChosenLayouts | None:
        offered.append(names(source))
        return answers.pop(0)

    ui = FakeUi(layout_template=template(tmp_path), layouts_answer=answer)
    h, _ = model(ui)
    h.run("LAYOUT", "T")
    assert ui.asked == ["layouts", "layout template", "layouts", "layouts"]
    assert offered[1] == ["A", "B"] and offered[0] == offered[2] != offered[1]


def test_enter_is_for_our_sheets_on_the_command_line() -> None:
    h, document = model()
    h.run("LAYOUT", "T", "", "A4 with title block")
    assert names(document) == ["Layout1", "A4 with title block"]


def test_a_drawing_s_viewports_keep_what_they_showed(tmp_path: Path) -> None:
    h, document = model()
    h.run("LAYOUT", "T", str(template(tmp_path)), "a")
    source = CadApplication().open_document(template(tmp_path))
    ((brought,), (theirs,)) = (
        d.layout_viewports(d.layouts[at].id) for d, at in ((document, 1), (source, 0))
    )
    assert (brought.view_center, brought.view_height) == (theirs.view_center, theirs.view_height)


def test_a_layout_is_saved_alone_to_be_a_template(tmp_path: Path) -> None:
    path = tmp_path / "mine.dwg"
    h, document = model(FakeUi(save_path=path))
    h.run("LAYOUTNEW")
    h.run("LAYOUT", "SA", "")
    saved = CadApplication().open_document(path)
    assert names(saved) == ["Layout2"] and saved.front_layout == saved.layouts[0].id
    assert len(saved.layout_viewports(saved.layouts[0].id)) == 1
    assert saved.entity_count == 0, "the model is empty"
    assert saved.units.insertion_units == 6
    assert names(document) == ["Layout1", "Layout2"], "this one as it was"


def test_a_picture_is_of_the_whole_sheet(tmp_path: Path) -> None:
    source = CadApplication().open_document(template(tmp_path))
    width, height, pixels = layout_picture(source, source.layouts[1].id, A4, (100, 100))
    middle = 4 * (width * (height // 4) + width // 2)
    assert tuple(pixels[middle : middle + 3]) == (255, 255, 255), "the paper"
    assert tuple(pixels[:3]) != (255, 255, 255), "around it"


# PAGESETUP


def test_a_page_typed() -> None:
    h, document = model()
    h.run("PAGESETUP")
    assert "Only a layout has a page" in h.messages()[-1]
    h.run("LAYOUTNEW")
    h.run("PAGESETUP", "ansi  b", "")
    assert front(document).paper_size == pytest.approx((431.8, 279.4))
    assert front(document).margins == pytest.approx((5, 5, 5, 5)), "as they were"
    h.run("PAGESETUP", "nothing", "500x300,5", "P")
    assert "nothing is not a paper." in h.messages()
    assert front(document).paper_size == pytest.approx((300.5, 500))
    h.run("PAGESETUP", "", "L")
    assert front(document).paper_size == pytest.approx((500, 300.5))
    undone(h, document, 3)
    assert front(document).paper_size == pytest.approx((297, 210))
    # From inside a viewport, on the paper.
    viewport = document.layout_viewports(front(document).id)[0]
    h.session.enter_viewport(document, viewport.id)
    h.run("PAGESETUP", "A2", "")
    assert document.entered_viewport is None


def test_the_page_changes_as_it_is_chosen_and_cancel_gives_it_back() -> None:
    seen: list[tuple[float, float] | None] = []
    view = FakeView()
    ui = FakeUi(the_view=view)
    h, document = model(ui)
    h.run("LAYOUTNEW")
    steps = len(document.undo_history)

    def try_two(show: Any) -> bool:
        for size in ((420.0, 297.0), (594.0, 420.0)):
            show((size, (5.0, 5.0, 5.0, 5.0)))
            seen.append(front(document).paper_size)
        return answer

    ui.page_answer = try_two
    answer = False
    h.run("PAGESETUP")
    assert seen == [pytest.approx((420, 297)), pytest.approx((594, 420))]
    assert front(document).paper_size == pytest.approx((297, 210))
    assert len(document.undo_history) == steps and not document.in_group
    answer = True
    h.run("PAGESETUP")
    assert front(document).paper_size == pytest.approx((594, 420))
    assert len(document.undo_history) == steps + 1, "one step, however many were tried"
    assert h.messages()[-1] == "Page: A2, landscape, 594 x 420 mm."


def test_a_block_has_no_layouts() -> None:
    h, document = model()
    document.create_block("Door", (0, 0), [document.add_line((0, 0), (1, 0))[0]])
    h.session.open_block_editor(document, "Door")
    for command in ("LAYOUTNEW", "LAYOUT", "PAGESETUP"):
        h.run(command)
        assert h.runner.active is None and h.messages()[-1] == "A block has no layouts."


def test_without_a_printer_there_is_a_dash() -> None:
    assert device_text("") == "—" == device_text("none_device")
    assert device_text("DWG To PDF.pc3") == "DWG To PDF.pc3"
