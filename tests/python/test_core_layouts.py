"""Layouts (ADR 0072) through the Python API: the sheets of paper a drawing
keeps, their page, and the viewports that show model space on them."""

import math
from pathlib import Path

import pytest
from layout_samples import sheet

from arqstudiocad.core import CadApplication, CadLayout, CadLayoutViewport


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
