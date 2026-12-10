"""The grid and the snap a drawing keeps (milestone 02.18), from Python:
AutoCAD's template's in a new drawing, kept in the file as AutoCAD keeps
them, no edit, and refused when they cannot be kept."""

import math
from pathlib import Path

import pytest

from arqstudiocad.core import CadApplication, CadError, CadGridSnap


@pytest.fixture
def app() -> CadApplication:
    return CadApplication()


def test_a_new_drawing_has_autocad_s_template() -> None:
    doc = CadApplication().create_document("rejilla")
    settings = doc.grid_snap
    assert settings == CadGridSnap(), "the defaults are the template's"
    assert settings.grid and not settings.snap
    assert settings.grid_spacing == settings.snap_spacing == (0.5, 0.5)
    assert (settings.grid_major, settings.adaptive, settings.isoplane) == (5, True, "left")
    assert settings.beyond_limits, "GRIDDISPLAY 3, as AutoCAD's since 2018"
    assert not (settings.isometric or settings.subdivide)


def test_replace_changes_only_what_it_is_given() -> None:
    base = CadGridSnap()
    changed = base.replace(snap=True, snap_spacing=(0.25, 1.0), isoplane="top")
    assert (changed.snap, changed.snap_spacing, changed.isoplane) == (True, (0.25, 1.0), "top")
    assert changed.replace() == changed
    assert changed.replace(snap=False, snap_spacing=(0.5, 0.5), isoplane="left") == base
    with pytest.raises(ValueError, match="isoplane"):
        base.replace(isoplane="front")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="isoplane"):
        CadGridSnap(isoplane="up")  # type: ignore[arg-type]


@pytest.mark.parametrize("ext", ["dxf", "dwg"])
def test_kept_in_the_file_and_no_edit(app: CadApplication, tmp_path: Path, ext: str) -> None:
    doc = app.create_document("rejilla")
    settings = CadGridSnap(
        grid=False,
        snap=True,
        grid_spacing=(2.0, 3.0),
        snap_spacing=(0.25, 0.75),
        snap_base=(1.0, -1.0),
        snap_angle=math.radians(30),
        isometric=True,
        isoplane="right",
        grid_major=10,
        adaptive=False,
        subdivide=True,
        beyond_limits=False,
        follow_ucs=True,
    )
    doc.set_grid_snap(settings)
    assert doc.grid_snap == settings
    assert doc.is_modified is False, "not an edit"
    assert doc.undo_history == [], "no undo step"
    path = tmp_path / f"rejilla.{ext}"
    doc.save(path)
    again = app.open_document(path).grid_snap
    assert again == settings
    assert again.snap_angle == pytest.approx(math.radians(30)), "radians (ADR 0010)"


@pytest.mark.parametrize(
    "changes",
    [
        {"snap_spacing": (0.0, 1.0)},
        {"snap_spacing": (1.0, -2.0)},
        {"grid_spacing": (-1.0, 1.0)},
        {"grid_spacing": (math.nan, 1.0)},
        {"snap_base": (math.inf, 0.0)},
        {"snap_angle": math.nan},
        {"grid_major": 0},
        {"grid_major": 101},
    ],
)
def test_what_cannot_be_kept_raises_and_nothing_changes(changes: dict[str, object]) -> None:
    doc = CadApplication().create_document("rejilla")
    before = doc.grid_snap
    with pytest.raises(CadError):
        doc.set_grid_snap(before.replace(**changes))  # type: ignore[arg-type]
    assert doc.grid_snap == before


def test_the_limits_are_read_from_the_file(app: CadApplication, tmp_path: Path) -> None:
    codes = ["0", "SECTION", "2", "HEADER"]
    codes += ["9", "$LIMMIN", "10", "-1.5", "20", "2"]
    codes += ["9", "$LIMMAX", "10", "420", "20", "297"]
    codes += ["0", "ENDSEC", "0", "SECTION", "2", "ENTITIES", "0", "ENDSEC", "0", "EOF", ""]
    path = tmp_path / "limites.dxf"
    path.write_text("\n".join(codes), encoding="ascii")
    assert app.open_document(path).limits == ((-1.5, 2.0), (420.0, 297.0))


def test_autocad_s_active_viewport_is_read(app: CadApplication, tmp_path: Path) -> None:
    """A DXF whose `*Active` viewport holds the grid and the snap by
    AutoCAD's group codes, the angle in degrees."""
    vport = ["0", "VPORT", "2", "*Active", "70", "0"]
    vport += ["13", "1", "23", "2", "14", "0.25", "24", "0.5", "15", "5", "25", "10"]
    vport += ["50", "30", "60", "3", "61", "4"]
    vport += ["75", "1", "76", "0", "77", "1", "78", "1"]
    codes = ["0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "VPORT", "70", "1"]
    codes += [*vport, "0", "ENDTAB", "0", "ENDSEC"]
    codes += ["0", "SECTION", "2", "ENTITIES", "0", "ENDSEC", "0", "EOF", ""]
    path = tmp_path / "autocad.dxf"
    path.write_text("\n".join(codes), encoding="ascii")
    settings = app.open_document(path).grid_snap
    assert (settings.grid, settings.snap) == (False, True)
    assert settings.snap_base == (1.0, 2.0)
    assert (settings.snap_spacing, settings.grid_spacing) == ((0.25, 0.5), (5.0, 10.0))
    assert settings.snap_angle == pytest.approx(math.radians(30))
    assert (settings.isometric, settings.isoplane) == (True, "top")
    assert (settings.beyond_limits, settings.adaptive, settings.subdivide) == (True, True, False)
    assert settings.grid_major == 4
