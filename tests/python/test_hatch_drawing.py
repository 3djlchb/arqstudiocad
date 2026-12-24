"""A drawing's hatches seen and picked through the Python API (ADR 0070 D3)."""

from pathlib import Path

import pytest

from arqstudiocad.core import CadApplication, CadDocument, CadView

DARK = (33, 40, 48)
RED = (255, 0, 0)
# Lines 1 apart, level, the first through the origin.
LINES = "52 0 41 1 77 0 78 1 53 0 43 0 44 0 45 0 46 1 79 0"


def hatched(path: Path, fill: str) -> CadDocument:
    """A drawing with one red hatch, a square of 10 at the origin."""
    corners = "10 0 20 0 10 10 20 0 10 10 20 10 10 0 20 10"
    codes = (
        "0 SECTION 2 ENTITIES 0 HATCH 8 0 62 1 10 0 20 0 30 0 210 0 220 0 230 1 2 P "
        f"70 {0 if fill else 1} 71 0 91 1 92 2 72 0 73 1 93 4 {corners} 97 0 75 0 76 1 "
        f"{fill} 98 0 0 ENDSEC 0 EOF"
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
