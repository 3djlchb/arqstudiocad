"""Layouts (ADR 0072) through the Python API: the sheets of paper a drawing
keeps, their page, and the viewports that show model space on them."""

import math
from pathlib import Path
from typing import Any

import pytest

from arqstudiocad.core import CadApplication, CadLayout, CadLayoutViewport


def viewport(number: int, center: tuple[float, float], **codes: float) -> list[str]:
    """A VIEWPORT on the paper, as DXF: 300 by 200, showing 10 units high."""
    x, y = center
    pairs = [
        (0, "VIEWPORT"),
        (5, f"FF{number}"),
        (100, "AcDbEntity"),
        (67, 1),
        (8, "0"),
        (100, "AcDbViewport"),
        *((10, x), (20, y), (30, 0.0), (40, 300.0), (41, 200.0)),
        *((68, number), (69, number)),
        *((12, codes.get("across", 0.0)), (22, codes.get("up", 0.0))),
        *((16, 0.0), (26, 0.0), (36, 1.0), (17, 0.0), (27, 0.0), (37, 0.0)),
        *((45, 10.0), (51, codes.get("twist", 0.0)), (90, int(codes.get("flags", 0x8000)))),
    ]
    return [line for code, value in pairs for line in (str(code), str(value))]


def sheet(folder: Path) -> Any:
    """A drawing in metres whose only sheet is an A3 with a locked viewport."""
    application = CadApplication()
    document = application.create_document("hojas")
    document.add_line((0, 0), (10, 0))
    path = folder / "hojas.dxf"
    application.save_document(document.id, path)
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    pairs = list(zip(lines[::2], lines[1::2], strict=True))

    units = pairs.index(("9", "$INSUNITS"))
    pairs[units + 1] = ("70", "6")
    page = pairs.index(("1", "Layout1"))
    settings = max(i for i in range(page) if pairs[i] == ("100", "AcDbPlotSettings"))
    given = {"40": "5", "41": "6", "42": "7", "43": "8", "44": "420", "45": "297", "72": "1"}
    pairs[settings + 1 : page] = [
        (code, given.get(code, value)) for code, value in pairs[settings + 1 : page]
    ]
    entities = pairs.index(("2", "ENTITIES"))
    end = pairs.index(("0", "ENDSEC"), entities)
    text = [line for pair in pairs[:end] for line in pair]
    text += viewport(1, (200.0, 140.0))
    text += viewport(2, (160.0, 110.0), across=4.0, up=3.0, twist=30.0, flags=0x8000 | 0x4000)
    text += [line for pair in pairs[end:] for line in pair]
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    return application.open_document(path)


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
