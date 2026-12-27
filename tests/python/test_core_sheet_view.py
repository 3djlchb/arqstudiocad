"""A layout's sheet seen (ADR 0072, delivery 2) through the Python API:
``CadView`` with ``layout``."""

from pathlib import Path

import pytest
from layout_samples import sheet

from arqstudiocad.core import CadApplication, CadDocument, CadError, CadView

WHITE = (255, 255, 255)
DESK = (106, 106, 112)


def view_of(document: CadDocument, size: tuple[int, int] = (500, 400)) -> CadView:
    view = CadView(document, *size, layout=document.layouts[0].id)
    view.set_desk(DESK, WHITE, True, True)
    return view


def color(view: CadView, x: float, y: float) -> tuple[int, ...]:
    """The pixel under the point ``x``, ``y`` of the sheet."""
    at_x, at_y = view.to_screen(x, y)
    pixels = view.render()
    start = (int(at_y) * view.width + int(at_x)) * 4
    return tuple(pixels[start : start + 3])


def test_the_paper_lies_on_the_desk(tmp_path: Path) -> None:
    view = view_of(sheet(tmp_path))
    assert view.layout == view.document.layouts[0].id and view.viewport is None
    assert color(view, 380.0, 250.0) == WHITE
    assert tuple(view.render()[:3]) == DESK, "around the paper"
    view.set_desk(DESK, WHITE, False, False)
    assert tuple(view.render()[:3]) == WHITE, "without its edge, all is paper"


def test_a_viewport_shows_the_model_at_its_scale(tmp_path: Path) -> None:
    document = sheet(tmp_path, twist=0.0)
    view = view_of(document)
    (window,) = document.layout_viewports(document.layouts[0].id)
    # The model's (4, 3) is in the middle of the viewport, 20 mm a meter:
    # its line along X, 3 below, is seen 60 below.
    dark = [y for y in range(20, 200) if sum(color(view, 160.0, float(y))) < 380]
    assert any(abs(y - 50) <= 1 for y in dark), dark
    assert not any(80 < y < 200 for y in dark)
    (found,) = view.sheet_windows()
    assert found[0] == window.id and found[2] is None
    left, top, right, bottom = found[1]
    assert (left, bottom) == pytest.approx(view.to_screen(10.0, 10.0))
    assert (right, top) == pytest.approx(view.to_screen(310.0, 210.0))


def test_what_a_viewport_cannot_show_is_said(tmp_path: Path) -> None:
    flags = {"perspective": 0x8001, "off": 0x8000 | 0x20000}
    for why, value in flags.items():
        view = view_of(sheet(tmp_path, flags=value))
        assert [found[2] for found in view.sheet_windows()] == [why]
        assert view.sheet_scene_count == 0


def test_viewports_alike_share_what_they_draw(tmp_path: Path) -> None:
    document = sheet(tmp_path)
    assert view_of(document).sheet_scene_count == 1
    model = CadView(document, 100, 100)
    assert model.sheet_scene_count == 0 and model.sheet_windows() == []
    assert model.layout is None


def test_a_sheet_follows_the_model(tmp_path: Path) -> None:
    document = sheet(tmp_path, twist=0.0)
    view = view_of(document)
    before = view.render()
    assert view.update(document.add_circle((4.0, 3.0), 2.0)[1])
    assert view.render() != before


def test_the_sheet_keeps_how_it_is_seen(tmp_path: Path) -> None:
    document = sheet(tmp_path)
    view = view_of(document)
    assert not document.is_modified
    view.zoom_at(100.0, 100.0, 2.0)
    assert document.is_modified and not document.can_undo
    seen = view.to_screen(0.0, 0.0)
    assert view_of(document).to_screen(0.0, 0.0) == pytest.approx(seen)


def test_a_sheet_is_seen_from_above_only(tmp_path: Path) -> None:
    view = view_of(sheet(tmp_path))
    with pytest.raises(CadError):
        view.view = "swiso"
    with pytest.raises(CadError):
        view.visual_style = "hidden"
    with pytest.raises(CadError):
        view.turn((1.0, 1.0, 1.0))
    assert view.view == "top"


def test_a_layout_without_a_paper_is_shown_on_the_one_given() -> None:
    document = CadApplication().create_document("nueva")
    layout = document.layouts[0].id
    view = CadView(document, 500, 400, layout=layout, paper=((297.0, 210.0), (5.0, 5.0, 5.0, 5.0)))
    bounds = view.bounds
    assert bounds is not None
    assert bounds.max[0] - bounds.min[0] == pytest.approx(297.0)
    assert bounds.max[1] - bounds.min[1] == pytest.approx(210.0)
    assert document.layouts[0].paper is None, "nothing is written"
    assert not document.is_modified


def test_no_such_layout_is_refused() -> None:
    document = CadApplication().create_document("nueva")
    with pytest.raises(ValueError, match="no layout 1"):
        CadView(document, 100, 100, layout=1)
    with pytest.raises(CadError):
        document.bring_to_front(1)


def test_the_tab_in_front_is_saved_with_the_drawing(tmp_path: Path) -> None:
    application = CadApplication()
    for kind in ("dwg", "dxf"):
        document = application.create_document(kind)
        layout = document.layouts[0].id
        document.bring_to_front(layout)
        assert document.front_layout == layout
        assert document.is_modified and not document.can_undo
        path = tmp_path / f"front.{kind}"
        application.save_document(document.id, path)
        again = CadApplication().open_document(path)
        assert again.front_layout == again.layouts[0].id
        again.bring_to_front(None)
        assert again.front_layout is None
