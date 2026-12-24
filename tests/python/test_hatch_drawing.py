"""A drawing's hatches seen and picked through the Python API (ADR 0070 D3)."""

import math
from pathlib import Path

import pytest

from arqstudiocad.core import CadApplication, CadDocument, CadView, gradient_shades

DARK = (33, 40, 48)
RED = (255, 0, 0)
# Lines 1 apart, level, the first through the origin.
LINES = "52 0 41 1 77 0 78 1 53 0 43 0 44 0 45 0 46 1 79 0"


def hatched(path: Path, fill: str, gradient: str = "") -> CadDocument:
    """A drawing with one red hatch, a square of 10 at the origin."""
    corners = "10 0 20 0 10 10 20 0 10 10 20 10 10 0 20 10"
    codes = (
        "0 SECTION 2 ENTITIES 0 HATCH 8 0 62 1 10 0 20 0 30 0 210 0 220 0 230 1 2 P "
        f"70 {0 if fill else 1} 71 0 91 1 92 2 72 0 73 1 93 4 {corners} 97 0 75 0 76 1 "
        f"{fill} 98 0 {gradient} 0 ENDSEC 0 EOF"
    )
    path.write_text("\n".join(codes.split()) + "\n", encoding="ascii")
    return CadApplication().open_document(path)


@pytest.mark.parametrize("fill", ["", LINES])
def test_a_hatch_is_seen_and_picked_by_what_it_fills(tmp_path: Path, fill: str) -> None:
    doc = hatched(tmp_path / "hatch.dxf", fill)
    view = CadView(doc, 300, 300)
    view.background = DARK
    assert view.zoom_extents()
    image = view.render()

    def lit(y: float) -> bool:
        """Whether something red is seen at (3.3, y)."""
        x, row = (int(v) for v in view.to_screen(3.3, y))
        at = [((row + d) * view.width + x) * 4 for d in (-1, 0, 1)]
        return any(image[i] > 2 * image[i + 1] for i in at)

    assert lit(4.0)
    assert lit(4.5) == (not fill), "between two lines of the pattern"
    assert doc.pick((3.3, 4.0), 0.1) is not None
    assert (doc.pick((3.3, 4.5), 0.1) is None) == bool(fill)


def test_a_gradient_goes_from_one_color_to_the_other(tmp_path: Path) -> None:
    fill = (
        "450 1 451 0 460 0 461 0 452 0 462 0 453 2 463 0 63 1 421 16711680 "
        "463 1 63 5 421 255 470 LINEAR"
    )
    doc = hatched(tmp_path / "gradient.dxf", "", fill)
    view = CadView(doc, 300, 300)
    view.background = DARK
    assert view.zoom_extents()
    image = view.render()

    def seen(x: float) -> tuple[int, int]:
        """How red and how blue it is at (x, 5)."""
        column, row = (int(v) for v in view.to_screen(x, 5.0))
        at = (row * view.width + column) * 4
        return image[at], image[at + 2]

    for x, red in ((0.5, 242), (5.0, 127), (9.5, 13)):
        assert seen(x) == pytest.approx((red, 255 - red), abs=2)
    assert doc.pick((3.3, 4.5), 0.1) is not None


def test_the_shades_of_a_gradient_s_picture() -> None:
    """Row by row from the top: from the first color, 0, to the second."""
    wide, high = 40, 20

    def rows(name: str, angle: float = 0.0, centered: bool = True) -> list[bytes]:
        shades = gradient_shades(name, angle, centered, wide, high)
        assert shades is not None and len(shades) == wide * high
        return [shades[at : at + wide] for at in range(0, len(shades), wide)]

    linear = rows("LINEAR")
    assert set(linear) == {linear[0]} and list(linear[0]) == sorted(linear[0])
    assert linear[0][0] < 8 and linear[0][-1] > 247
    up = rows("LINEAR", math.pi / 2)
    assert [row[0] for row in up] == sorted((row[0] for row in up), reverse=True)
    middle = rows("SPHERICAL")[high // 2][wide // 2]
    assert middle > 240 and rows("INVSPHERICAL")[high // 2][wide // 2] == 255 - middle
    assert rows("SPHERICAL", centered=False) != rows("SPHERICAL")
    assert gradient_shades("NONE SUCH", 0.0, True, wide, high) is None
