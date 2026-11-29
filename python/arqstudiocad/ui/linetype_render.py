"""Resolve vector shapes used by complex linetypes for the Rust viewport."""

from __future__ import annotations

from typing import TYPE_CHECKING

from arqstudiocad.ui.shx_shapes import shape_strokes

if TYPE_CHECKING:
    from arqstudiocad.core import CadDocument

ComplexGlyph = tuple[
    str,
    int,
    float,
    float,
    str,
    float,
    float,
    list[list[tuple[float, float]]],
]


def linetype_shape_glyphs(document: CadDocument) -> list[ComplexGlyph]:
    """Return available SHX shape strokes in the view API's transfer format."""
    result: list[ComplexGlyph] = []
    for (
        linetype,
        _description,
        _pattern,
        complex_items,
    ) in document.get_linetype_definition_details():
        for (
            segment,
            kind,
            name,
            shape_file,
            scale,
            rotation,
            mode,
            offset_x,
            offset_y,
        ) in complex_items:
            if kind != "shape":
                continue
            glyph = shape_strokes(shape_file, name)
            if glyph is None:
                continue
            paths = [list(path) for path in glyph[2] if len(path) > 1]
            if paths:
                result.append(
                    (
                        linetype,
                        segment,
                        scale,
                        rotation,
                        mode,
                        offset_x,
                        offset_y,
                        paths,
                    )
                )
    return result
