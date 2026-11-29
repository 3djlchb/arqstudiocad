"""Resolve the vector shapes and letters complex linetypes draw, for the
Rust viewport: a shape from the user's SHX file when there is one, else
our own drawing of it (``linetype_shapes``); a text in the built-in
font."""

from __future__ import annotations

from typing import TYPE_CHECKING

from arqstudiocad._core import text_strokes
from arqstudiocad.ui.linetype_shapes import builtin_shape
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
    """Every shape and text of the drawing's complex linetypes as strokes,
    in the view API's transfer format; a shape neither the user's SHX file
    nor we can draw is left out, its linetype drawn by its dashes."""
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
            if kind == "text":
                paths = [[a, b] for a, b in text_strokes(name) if a != b]
            elif kind == "shape":
                glyph = shape_strokes(shape_file, name)
                own = [list(path) for path in glyph[2]] if glyph is not None else None
                paths = [path for path in own or builtin_shape(name) or [] if len(path) > 1]
            else:
                continue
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
