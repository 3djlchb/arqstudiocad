"""Tiled viewports (ADR 0052) through the Python API: model space split into
viewports kept in the drawing, each with its own view, grid and snap."""

from pathlib import Path
from typing import Any

import pytest

from arqstudiocad.core import CadApplication, CadError, CadGridSnap, CadView


def drawing() -> Any:
    document = CadApplication().create_document("ventanas")
    document.add_line((0, 0), (100, 0))
    document.add_circle((50, 30), 20)
    return document


def corners(tile: tuple[int, tuple[float, float], tuple[float, float]]) -> tuple[float, ...]:
    _, low, high = tile
    return (*low, *high)


def near(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return all(abs(x - y) <= 1e-9 for x, y in zip(a, b, strict=True))


def test_the_twelve_layouts_by_name() -> None:
    names = CadApplication().create_document("x").viewport_layouts()
    assert names[:3] == ["single", "two-vertical", "two-horizontal"]
    assert len(names) == 12
    document = drawing()
    for name in names:
        shown = document.apply_viewport_layout(name)
        area = sum((h[0] - lo[0]) * (h[1] - lo[1]) for _, lo, h in shown)
        assert abs(area - 1.0) < 1e-9, name
    with pytest.raises(ValueError):
        document.apply_viewport_layout("five")


def test_a_layout_is_no_edit_and_the_largest_is_current() -> None:
    document = CadApplication().create_document("vacio")
    first = document.current_viewport
    shown = document.apply_viewport_layout("four-left")
    assert len(shown) == 4
    assert shown[0][0] == first == document.current_viewport
    assert near(corners(shown[0]), (0.0, 0.0, 2 / 3, 1.0)), "the large one, left"
    assert document.viewports == shown
    assert not document.can_undo, "no undo step"
    assert document.is_modified, "but modified, as AutoCAD"


def test_each_view_keeps_its_own_viewport_and_grid() -> None:
    document = drawing()
    left, right = (tile[0] for tile in document.apply_viewport_layout("two-vertical"))
    view_left = CadView(document, 200, 100)
    view_right = CadView(document, 200, 100, right)
    assert view_left.viewport is None and view_right.viewport == right
    view_right.see_from((1.0, 0.0, 0.0))
    view_left.zoom_at(10, 10, 2.0)
    # A view opened again shows what each viewport keeps.
    again = CadView(document, 200, 100, right).view_direction
    assert again == pytest.approx((1.0, 0.0, 0.0))
    assert CadView(document, 200, 100, left).view_direction == pytest.approx((0.0, 0.0, 1.0))
    document.set_grid_snap_of(right, CadGridSnap().replace(snap=True))
    assert document.grid_snap_of(right).snap
    assert not document.grid_snap.snap, "the current one is the left"
    document.set_current_viewport(right)
    assert document.current_viewport == right
    assert document.grid_snap.snap
    with pytest.raises(ValueError):
        CadView(document, 10, 10, 999_999)


def test_undo_leaves_the_viewports_as_they_are() -> None:
    document = drawing()
    document.add_line((0, 0), (1, 1))
    shown = document.apply_viewport_layout("three-above")
    document.undo()
    assert document.viewports == shown


def test_join_and_unknown_viewports() -> None:
    document = drawing()
    a, b, c, d = (tile[0] for tile in document.apply_viewport_layout("four-equal"))
    with pytest.raises(CadError):
        document.join_viewports(a, d)
    document.join_viewports(b, a)
    assert [tile[0] for tile in document.viewports] == [b, c, d]
    with pytest.raises(CadError):
        document.set_current_viewport(12345)
    with pytest.raises(ValueError):
        document.grid_snap_of(12345)


@pytest.mark.parametrize("suffix", [".dwg", ".dxf"])
def test_the_viewports_are_saved(tmp_path: Path, suffix: str) -> None:
    document = drawing()
    shown = document.apply_viewport_layout("three-right")
    document.set_current_viewport(shown[2][0])
    expected = document.viewports
    path = tmp_path / f"ventanas{suffix}"
    document.save(str(path))
    read = CadApplication().open_document(str(path))
    assert [tile[0] for tile in read.viewports] == [tile[0] for tile in expected]
    for got, want in zip(read.viewports, expected, strict=True):
        assert near(corners(got), corners(want))
