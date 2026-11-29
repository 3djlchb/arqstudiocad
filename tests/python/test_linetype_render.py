from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from arqstudiocad._core import CadDocument, text_strokes
from arqstudiocad.ui import linetype_render, linetype_shapes


def test_available_shape_linetypes_are_converted_to_view_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = type(
        "Document",
        (),
        {
            "get_linetype_definition_details": lambda _self: [
                (
                    "GAS",
                    "Gas line",
                    [2.0, -1.0],
                    [
                        (0, "shape", "GAS", "symbols.shx", 0.5, 0.25, "relative", 0.1, -0.2),
                        (1, "text", "GAS", "STANDARD", 1.0, 0.0, "upright", 0.0, 0.0),
                    ],
                ),
                (
                    "MISSING",
                    "Missing shape",
                    [1.0, -1.0],
                    [(0, "shape", "NOPE", "none.shx", 1.0, 0.0, "relative", 0.0, 0.0)],
                ),
            ]
        },
    )()
    monkeypatch.setattr(
        linetype_render,
        "shape_strokes",
        lambda shape_file, name: (
            (
                7,
                name,
                (((0.0, 0.0), (1.0, 0.0), (0.5, 1.0)),),
            )
            if (shape_file, name) == ("symbols.shx", "GAS")
            else None
        ),
    )

    glyphs = linetype_render.linetype_shape_glyphs(document)

    # The shape from its file; the text in the built-in font; the shape
    # nobody can draw left out.
    assert glyphs[0] == (
        "GAS",
        0,
        0.5,
        0.25,
        "relative",
        0.1,
        -0.2,
        [[(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)]],
    )
    assert glyphs[1][:7] == ("GAS", 1, 1.0, 0.0, "upright", 0.0, 0.0)
    assert glyphs[1][7], "the letters are drawn"
    assert len(glyphs) == 2


def _document(items: list[tuple[object, ...]]) -> Any:
    """A stand-in document holding one linetype of `items`."""
    return type(
        "Document",
        (),
        {
            "get_linetype_definition_details": lambda _self: [
                ("LT", "", [1.0, -1.0], items),
            ]
        },
    )()


def test_a_shape_without_its_file_is_drawn_by_our_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(linetype_render, "shape_strokes", lambda _file, _name: None)
    item = (0, "shape", "circ1", "ltypeshp.shx", 2.54, 0.0, "relative", -2.54, 0.0)
    (glyph,) = linetype_render.linetype_shape_glyphs(_document([item]))
    assert glyph[:7] == ("LT", 0, 2.54, 0.0, "relative", -2.54, 0.0)
    assert glyph[7] == linetype_shapes.builtin_shape("CIRC1")
    # The user's file comes first.
    mine = (((0.0, 0.0), (3.0, 3.0)),)
    monkeypatch.setattr(linetype_render, "shape_strokes", lambda _file, name: (1, name, mine))
    (glyph,) = linetype_render.linetype_shape_glyphs(_document([item]))
    assert glyph[7] == [[(0.0, 0.0), (3.0, 3.0)]]


def test_every_shape_of_the_bundled_catalog_has_our_drawing() -> None:
    root = Path(__file__).resolve().parents[2]
    text = (root / "resources" / "linetypes" / "OpenCADStudio.lin").read_text(encoding="utf-8")
    names = {
        item[2].upper()
        for _name, _description, _pattern, items in CadDocument.parse_linetype_file_full(text)
        for item in items
        if item[1] == "shape"
    }
    assert names, "the catalog has complex linetypes"
    missing = {name for name in names if linetype_shapes.builtin_shape(name) is None}
    assert not missing, missing


def test_a_linetypes_text_is_one_unit_tall_on_its_baseline() -> None:
    strokes = text_strokes("HW")
    ys = [y for segment in strokes for _x, y in segment]
    xs = [x for segment in strokes for x, _y in segment]
    assert strokes and min(ys) == pytest.approx(0.0, abs=1e-9)
    assert max(ys) == pytest.approx(1.0, abs=1e-9)
    assert min(xs) >= 0.0 and max(xs) > 1.0, "two letters side by side"


def test_drainage_arrows_point_as_their_descriptions_draw_them() -> None:
    # DRAINAGE "---->" turns RIGHT_ARROW by 180°, DRAINAGE2 "----<" does
    # not: unturned, the arrowhead's open side lies ahead of its tip.
    (path,) = linetype_shapes.builtin_shape("RIGHT_ARROW") or []
    tip = path[1]
    assert tip == (0.0, 0.0)
    assert all(x > tip[0] for x, _y in (path[0], path[2])), "points back, to -x"
