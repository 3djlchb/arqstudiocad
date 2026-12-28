"""Making and changing the viewports of a layout by command (ADR 0072 D4, D5;
delivery 4): MVIEW, VPSCALE and their question for the model's unit."""

import math
from pathlib import Path
from typing import Any

import pytest
from layout_samples import sheet_file
from test_commands import FakeUi, FakeView, Harness, harness

from arqstudiocad.core import CadApplication, CadDocument, CadError, CadLayoutViewport
from arqstudiocad.layout_viewports import (
    chosen_viewports,
    doubtful_unit,
    nearest_scale,
    printable,
    scale_text,
)


def on_sheet(folder: Path, ui: Any = None) -> tuple[Harness, CadDocument]:
    """The A3 of the samples in front, with its viewport at 1:50; its model is
    in metres, 10 by 6."""
    h = harness(ui)
    document = h.session.open_document(sheet_file(folder, True, flags=0x8000, twist=0.0))
    document.bring_to_front(None)
    document.add_line((0, 0), (10, 6))
    document.bring_to_front(document.layouts[0].id)
    return h, document


def viewports(document: CadDocument) -> list[CadLayoutViewport]:
    return document.layout_viewports(document.layouts[0].id)


def last(document: CadDocument) -> CadLayoutViewport:
    return viewports(document)[-1]


def frame(viewport: CadLayoutViewport) -> tuple[float, float, float, float]:
    (x, y), w, h = viewport.center, viewport.width / 2, viewport.height / 2
    return tuple(round(side, 6) for side in (x - w, y - h, x + w, y + h))  # type: ignore[return-value]


def without_unit(document: CadDocument) -> None:
    document.set_units(document.units.replace(insertion_units=0))


def test_two_corners_make_one_that_shows_the_whole_model(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    h.run("MVIEW", "10,10", "210,130")
    made = last(document)
    assert len(viewports(document)) == 2 and frame(made) == (10, 10, 210, 130)
    # 10 m by 6 m fit 200 by 120 at 1:50, just.
    assert made.reduction == pytest.approx(50) and made.locked and made.on
    assert made.view_center == pytest.approx((5.0, 3.0))
    assert h.session.selection(document) == (made.id,)
    h.run("U")
    assert len(viewports(document)) == 1, "one step"


def test_a_corner_that_gives_no_size_is_asked_again(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    h.run("MVIEW", "10,10", "10,130")
    assert h.runner.active == "MVIEW" and len(viewports(document)) == 1
    h.runner.execute("60,130")
    assert frame(last(document)) == (10, 10, 60, 130)


def test_fit_takes_what_the_printer_reaches(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    layout = document.layouts[0]
    box = printable(layout)
    assert box is not None and layout.paper is not None
    h.run("MVIEW", "")
    (x0, y0), (x1, y1) = box
    assert frame(last(document)) == pytest.approx((x0, y0, x1, y1))
    # The margins: left 5, bottom 6, right 7, top 8 millimetres.
    low, high = layout.paper.min, layout.paper.max
    assert (x0 - low[0], y0 - low[1], high[0] - x1, high[1] - y1) == pytest.approx((5, 6, 7, 8))


@pytest.mark.parametrize(
    ("answers", "count"),
    [(("2", ""), 2), (("2", "H"), 2), (("3", ""), 3), (("3", "A"), 3), (("4",), 4)],
)
def test_several_share_a_rectangle_with_a_gap(
    tmp_path: Path, answers: tuple[str, ...], count: int
) -> None:
    h, document = on_sheet(tmp_path)
    h.run("MVIEW", *answers, "10,10", "210,130")
    made = [frame(viewport) for viewport in viewports(document)[1:]]
    assert len(made) == count == len(set(made))
    assert (min(b[0] for b in made), min(b[1] for b in made)) == (10, 10)
    assert (max(b[2] for b in made), max(b[3] for b in made)) == (210, 130)
    for a in made:
        for b in made:
            apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
            assert a == b or apart
    h.run("U")
    assert len(viewports(document)) == 1, "one step for all"


def test_the_arrangements_are_those_of_vports(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    h.run("MVIEW", "2", "H", "", "")
    top, bottom = sorted(viewports(document)[1:], key=lambda v: -v.center[1])
    assert top.center[0] == bottom.center[0] and top.center[1] > bottom.center[1]
    h.run("U")
    h.run("MVIEW", "3", "L", "", "")
    large = max(viewports(document)[1:], key=lambda v: v.width * v.height)
    assert large.center[0] == min(v.center[0] for v in viewports(document)[1:])


def test_on_off_and_lock_change_those_selected(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    viewport = viewports(document)[0]
    assert viewport.on and not viewport.locked
    h.session.select(document, (viewport.id,))
    h.run("MVIEW", "OFF")
    assert not viewports(document)[0].on
    h.session.select(document, (viewport.id,))
    h.run("MVIEW", "ON")
    assert viewports(document)[0].on
    h.session.select(document, (viewport.id,))
    h.run("MVIEW", "L", "")
    assert viewports(document)[0].locked
    h.session.select(document, (viewport.id,))
    h.run("MVIEW", "L", "OFF")
    assert not viewports(document)[0].locked
    line, _ = document.add_line((350, 250), (400, 250))
    h.session.clear_selection(document)
    h.session.select(document, (line,))
    h.run("MVIEW", "OFF")
    assert viewports(document)[0].on, "a line has nothing to hide"


def test_it_is_only_for_a_layout_and_works_on_its_paper(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    document.bring_to_front(None)
    h.run("MVIEW")
    assert h.runner.active is None
    h.run("VPSCALE")
    assert h.runner.active is None
    document.bring_to_front(document.layouts[0].id)
    h.session.enter_viewport(document, viewports(document)[0].id)
    h.run("MVIEW", "10,10", "210,130")
    assert document.entered_viewport is None and len(viewports(document)) == 2


def test_vpscale_gives_any_scale_and_locks(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    viewport = viewports(document)[0]
    h.session.select(document, (viewport.id,))
    middle = viewport.view_center
    for typed, reduction in (("1:75", 75), ("0.02", 50), ("120", 120), ("1/20", 20)):
        h.run("VPSCALE", typed)
        now = viewports(document)[0]
        assert now.reduction == pytest.approx(reduction), typed
        assert now.locked and now.view_center == pytest.approx(middle)
        assert h.session.selection(document) == (viewport.id,), "still selected"
    h.run("U")
    assert viewports(document)[0].reduction == pytest.approx(120), "one step each"
    h.run("VPSCALE", "large")
    assert h.runner.active == "VPSCALE", "asked again"
    h.runner.execute("")
    assert viewports(document)[0].reduction == pytest.approx(120), "Enter keeps it"


def test_vpscale_acts_on_the_one_entered(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    viewport = viewports(document)[0].id
    h.session.enter_viewport(document, viewport)
    assert [v.id for v in chosen_viewports(h.session, document)] == [viewport]
    h.run("VPSCALE", "1:100")
    assert viewports(document)[0].reduction == pytest.approx(100)
    assert document.entered_viewport == viewport


# What a unit of the model is (P3)


def test_without_units_it_asks_once_and_keeps_it(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    without_unit(document)
    assert document.model_unit is None and viewports(document)[0].reduction is None
    h.run("MVIEW", "10,10", "210,130")
    assert h.runner.active == "MVIEW", "the unit"
    h.runner.execute("M")
    made = last(document)
    assert made.reduction == pytest.approx(50) and document.scale_unit == 6
    assert document.units.insertion_units == 0, "the drawing's are not touched"
    h.run("MVIEW", "10,140", "210,260")
    assert h.runner.active is None and len(viewports(document)) == 3, "once"
    for name in ("again.dwg", "again.dxf"):
        path = tmp_path / name
        h.session.save(document, path)
        again = CadApplication().open_document(path)
        assert again.scale_unit == 6 and again.model_unit == 1000.0, name
    h.run("U", "U")
    assert document.scale_unit is None and len(viewports(document)) == 1, "with its viewport"


def test_a_house_larger_than_life_is_doubted(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    layout, room = document.layouts[0], (200.0, 120.0)
    assert not doubtful_unit(document, layout, room, (10.0, 6.0)), "ten metres"
    document.set_units(document.units.replace(insertion_units=4))
    assert doubtful_unit(document, layout, room, (10.0, 6.0)), "ten millimetres"
    assert not doubtful_unit(document, layout, room, (150.0, 60.0)), "a small part"
    assert not doubtful_unit(document, layout, room, (0.0, 0.0)), "nothing drawn"
    h.run("MVIEW", "10,10", "210,130", "M")
    assert last(document).reduction == pytest.approx(50)
    assert document.units.insertion_units == 4
    h.run("U")
    # Said to be millimeters indeed: a small thing, not doubted again.
    h.run("MVIEW", "10,10", "210,130", "MM")
    assert document.scale_unit == 4
    h.run("MVIEW", "10,140", "210,260")
    assert h.runner.active is None and len(viewports(document)) == 3


def test_with_a_window_the_unit_is_a_dialogs(tmp_path: Path) -> None:
    ui = FakeUi()
    h, document = on_sheet(tmp_path, ui)
    without_unit(document)
    h.run("MVIEW", "10,10", "210,130")
    made = last(document)
    assert ui.asked == ["scale unit"] and made.reduction is None and not made.locked
    assert scale_text(document, made).endswith("×")  # noqa: RUF001 (a factor)
    assert document.scale_unit is None
    # Without one there is no scale.
    h.run("VPSCALE")
    assert h.runner.active is None and ui.asked == ["scale unit"] * 2
    ui.scale_unit_answer = 6
    h.run("VPSCALE", "1:100")
    assert last(document).reduction == pytest.approx(100) and document.scale_unit == 6


# New: a view of the model placed on the sheet


def test_new_places_a_view_of_the_model(tmp_path: Path) -> None:
    view = FakeView()
    h, document = on_sheet(tmp_path, FakeUi(the_view=view))
    h.run("MVIEW", "NE")
    assert document.front_layout is None and view.extents == 1, "the model, whole"
    h.runner.execute("1,1")
    h.runner.execute("5,5")
    # Wrong: again, before Enter.
    h.runner.execute("0,0")
    h.runner.execute("4,2")
    prompt = h.runner.prompt
    assert prompt is not None and prompt.drag is not None
    assert prompt.drag.frame == ((0.0, 0.0), (4.0, 2.0))
    h.runner.execute("")
    assert document.front_layout == document.layouts[0].id and view.views == ["frame"]
    prompt = h.runner.prompt
    assert prompt is not None and prompt.drag is not None and prompt.drag.size is not None
    # 4 m by 2 m in 60 % of the printable 408 by 283: 1:20 is the largest.
    assert prompt.drag.label == "1:20" and prompt.drag.size == pytest.approx((200.0, 100.0))
    assert "1:100" in [option.key for option in prompt.menu], "a right click's"
    h.runner.execute("1:50")
    h.runner.execute("S")
    h.runner.execute("1:40")
    assert h.runner.prompt is not None and h.runner.prompt.drag is not None
    assert h.runner.prompt.drag.size == pytest.approx((100.0, 50.0))
    h.runner.execute("300,200")
    made = last(document)
    assert frame(made) == (250, 175, 350, 225)
    assert made.reduction == pytest.approx(40) and made.locked
    assert made.view_center == pytest.approx((2.0, 1.0))
    assert made.view_height == pytest.approx(2.0)
    h.run("U")
    assert len(viewports(document)) == 1


def test_the_scale_a_view_is_placed_at_is_in_the_list(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path, FakeUi(the_view=FakeView()))
    before = [scale.name for scale in document.scale_list().scales]
    assert "1:35" not in before
    h.run("MVIEW", "NE")
    for said in ("1,1", "5,3", "", "S", "1:35", "300,200"):
        h.runner.execute(said)
    made = last(document)
    assert made.reduction == pytest.approx(35) and made.locked
    assert "1:35" in [scale.name for scale in document.scale_list().scales]
    h.run("U")
    assert [scale.name for scale in document.scale_list().scales] == before, "in one step"
    assert len(viewports(document)) == 1


def test_new_given_up_goes_back_to_the_sheet(tmp_path: Path) -> None:
    view = FakeView()
    h, document = on_sheet(tmp_path, FakeUi(the_view=view))
    h.run("MVIEW", "NE", "0,0")
    h.runner.cancel()
    assert document.front_layout == document.layouts[0].id
    assert view.views == ["frame"] and len(viewports(document)) == 1, "the model's as it was"


# What a scale is


def test_the_nearest_scale_shows_as_much(tmp_path: Path) -> None:
    _, document = on_sheet(tmp_path)
    assert nearest_scale(document, 50.0) is None and nearest_scale(document, None) is None
    assert nearest_scale(document, 98.3) == ("1:100", 100.0)
    assert nearest_scale(document, 101.0) == ("1:125", 125.0)
    assert nearest_scale(document, 1e9) is None


def test_a_refusal_changes_nothing(tmp_path: Path) -> None:
    _, document = on_sheet(tmp_path)
    viewport = viewports(document)[0]
    for wrong in ({"reduction": 0.0}, {"factor": math.nan}, {"direction": (0.0, 0.0, 0.0)}):
        with pytest.raises((CadError, ValueError)):
            document.change_viewports([viewport.id], **wrong)
        assert viewports(document)[0] == viewport
