"""Layouts (ADR 0072) through the Python API: the sheets of paper a drawing
keeps, their page, and the viewports that show model space on them."""

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from layout_samples import sheet

from arqstudiocad.core import (
    CadApplication,
    CadBounds2,
    CadChangeSet,
    CadCircle,
    CadDocument,
    CadHatchLook,
    CadLayout,
    CadLayoutViewport,
    EntityNotFoundError,
)


def test_a_new_drawing_opens_on_model_and_has_a_sheet_without_a_page() -> None:
    document = CadApplication().create_document("nueva")
    (layout,) = document.layouts
    assert isinstance(layout, CadLayout)
    assert layout.name == "Layout1"
    assert layout.paper_size is None and layout.paper is None
    assert document.layout_viewports(layout.id) == []
    assert document.front_layout is None, "Model"


def test_a_sheets_page(tmp_path: Path) -> None:
    (layout,) = sheet(tmp_path).layouts
    assert layout.paper_size == (420.0, 297.0)
    assert layout.margins == (5.0, 6.0, 7.0, 8.0)
    assert layout.paper is not None
    assert layout.paper.min == (-5.0, -6.0)
    assert layout.paper.max == (415.0, 291.0)
    assert layout.unit == 1.0 and not layout.in_inches
    assert (layout.paper_name, layout.printer, layout.plot_styles) == ("", "", "")
    assert repr(layout) == f'CadLayout(id={layout.id}, name="Layout1")'


def test_a_sheets_viewports_without_its_own(tmp_path: Path) -> None:
    document = sheet(tmp_path)
    (layout,) = document.layouts
    (view,) = document.layout_viewports(layout.id)
    assert isinstance(view, CadLayoutViewport)
    assert (view.center, view.width, view.height) == ((160.0, 110.0), 300.0, 200.0)
    assert (view.view_center, view.view_height) == ((4.0, 3.0), 10.0)
    assert view.view_direction == (0.0, 0.0, 1.0) and view.view_target == (0.0, 0.0, 0.0)
    assert view.view_twist == pytest.approx(math.radians(30.0))
    assert view.factor == pytest.approx(20.0)
    assert view.reduction == pytest.approx(50.0), "1:50"
    assert view.on and view.locked and not view.perspective
    assert view.visual_style == "2dwireframe"
    assert view.frozen_layers == [] and view.boundary is None
    assert view == document.layout_viewports(layout.id)[0], "a value"
    assert document.get_entity(view.id).kind == "VIEWPORT"


def test_reading_sheets_is_no_edit(tmp_path: Path) -> None:
    document = sheet(tmp_path)
    document.layout_viewports(document.layouts[0].id)
    assert not document.is_modified and not document.can_undo


def test_no_such_layout_is_refused() -> None:
    document = CadApplication().create_document("nueva")
    with pytest.raises(ValueError, match="no layout 1"):
        document.layout_viewports(1)


def _made_on(d: CadDocument) -> dict[str, Callable[[], Any]]:
    """Every way of making objects, each by itself."""

    def line(y: float = 0.0) -> int:
        return d.add_line((0.0, y), (10.0, y))[0]

    def circle(x: float = 5.0) -> int:
        return d.add_circle((x, 0.0), 2.0)[0]

    def square() -> int:
        corners = [((0.0, 0.0), 0.0), ((8.0, 0.0), 0.0), ((8.0, 8.0), 0.0), ((0.0, 8.0), 0.0)]
        return d.add_polyline(corners, closed=True)[0]

    def boxes() -> tuple[int, int]:
        first, _ = d.add_box((0.0, 0.0, 0.0), (4.0, 4.0, 4.0))
        return first, d.add_box((2.0, 2.0, 0.0), (6.0, 6.0, 4.0))[0]

    def block() -> int:
        name = f"B{len(d.block_names)}"
        return d.create_block(name, (0.0, 0.0), [line(), square()])[0]

    def hatched() -> int:
        areas, _ = d.hatch_areas_of([square()], "normal", True, 0.0)
        return d.add_hatches(areas, CadHatchLook())[0][0]

    return {
        "text": lambda: d.add_text("A", (0.0, 0.0), 2.0, 0.0),
        "mtext": lambda: d.add_mtext("A", (0.0, 0.0), 2.0, 0.0, 0.0),
        "point": lambda: d.add_point((1.0, 1.0, 0.0)),
        "copy": lambda: d.copy_entities([line(), block()], (5.0, 5.0)),
        "mirror": lambda: d.mirror_entities([line(3.0)], (0.0, 0.0), (1.0, 0.0)),
        "array": lambda: d.rectangular_array([line()], 2, 2, 5.0, 5.0, 0.0),
        "polar": lambda: d.polar_array([circle()], (0.0, 0.0), 3, math.tau),
        "offset": lambda: d.offset_polyline(square(), 1.0, (4.0, 4.0)),
        "break": lambda: d.break_entity(line(), (3.0, 0.0), (6.0, 0.0)),
        "trim": lambda: d.trim_entity(line(), (5.0, 0.0), [circle()]),
        "fillet": lambda: d.fillet_entities(
            line(), (1.0, 0.0), d.add_line((0.0, 0.0), (0.0, 9.0))[0], (0.0, 1.0), 1.0
        ),
        "divide": lambda: d.divide(line(), 4),
        "block": block,
        "explode": lambda: d.explode_entities([block()]),
        "region": lambda: d.make_regions([square()]),
        "boundary": lambda: d.make_boundaries([(4.0, 4.0)], [square()], True, False),
        "hatch": hatched,
        "hatch boundary": lambda: d.make_hatch_boundaries([hatched()], False, False),
        "extrude": lambda: d.extrude([square()], 3.0),
        "union": lambda: d.union_solids(boxes()),
        "subtract": lambda: d.subtract_solids([boxes()[0]], [boxes()[1]]),
        "dimension": lambda: d.add_dimension((0.0, 0.0), (9.0, 0.0), (4.0, 3.0)),
        "radius": lambda: d.add_radial_dimension((5.0, 0.0), 2.0, (9.0, 1.0)),
        "center": lambda: d.add_center_mark(circle()),
        "table": lambda: d.add_table((0.0, 0.0), 2, 10.0, 2),
        "geometry": lambda: d.add_geometry(CadCircle((0.0, 0.0), 1.0)),
    }


@pytest.mark.parametrize("name", ["hoja.dwg", "hoja.dxf"])
def test_whatever_makes_objects_makes_them_on_the_paper(tmp_path: Path, name: str) -> None:
    document = sheet(tmp_path)
    (layout,) = document.layouts
    model = [entity.id for entity in document.get_entities()]
    document.bring_to_front(layout.id)
    everything = CadBounds2((-1e6, -1e6), (1e6, 1e6))
    for way, make in _made_on(document).items():
        before = {entity.id for entity in document.get_entities()}
        made = make()
        after = {entity.id for entity in document.get_entities()}
        assert after - before, way
        changes = made[-1] if isinstance(made, tuple) else None
        if isinstance(changes, CadChangeSet):
            assert set(changes.created) <= after, way
        assert document.entity_count == len(model), f"{way}: nothing in the model"
        assert after - before <= set(document.query_entities(everything)), way
    count = len(document.get_entities())
    path = tmp_path / name
    document.save(path)
    again = CadApplication().open_document(path)
    assert again.entity_count == len(model)
    again.bring_to_front(again.layouts[0].id)
    assert len(again.get_entities()) == count


def test_entering_a_viewport(tmp_path: Path) -> None:
    document = sheet(tmp_path)
    (layout,) = document.layouts
    (viewport,) = document.layout_viewports(layout.id)
    assert document.current_layout is None is document.entered_viewport
    with pytest.raises(EntityNotFoundError):
        document.enter_viewport(viewport.id)
    document.bring_to_front(layout.id)
    assert document.current_layout == layout.id
    assert [entity.id for entity in document.get_entities()] == [viewport.id]
    document.enter_viewport(viewport.id)
    assert document.entered_viewport == viewport.id
    assert document.front_layout == layout.id and document.current_layout is None
    assert viewport.id not in [entity.id for entity in document.get_entities()]
    document.enter_viewport(None)
    assert document.current_layout == layout.id
    assert not document.can_undo, "no edit"
