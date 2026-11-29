from __future__ import annotations

import pytest

from arqstudiocad.ui import linetype_render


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

    assert glyphs == [
        (
            "GAS",
            0,
            0.5,
            0.25,
            "relative",
            0.1,
            -0.2,
            [[(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)]],
        )
    ]
