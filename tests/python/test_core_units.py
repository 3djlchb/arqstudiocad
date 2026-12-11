"""The drawing's units (milestone 04.2, ADR 0053), from Python: a new
drawing's as acadiso.dwt's without units, kept in the file as AutoCAD keeps
them, set as an edit, one undo step, refused when they cannot be kept, and
announced by the session when they change."""

import math
from pathlib import Path
from typing import Literal, get_args

import pytest

from arqstudiocad.core import CadApplication, CadError, CadUnits
from arqstudiocad.events import EventBus, UnitsChanged
from arqstudiocad.session import Session

LengthType = Literal["scientific", "decimal", "engineering", "architectural", "fractional"]
AngleType = Literal["decimal_degrees", "deg_min_sec", "grads", "radians", "surveyor"]

#: Every unit changed from a new drawing's, each to its own value.
CHANGED = CadUnits(
    length_type="architectural",
    length_precision=5,
    angle_type="surveyor",
    angle_precision=3,
    angle_base=math.pi / 2,
    clockwise=True,
    insertion_units=6,
    lighting="american",
    unit_mode=1,
)


@pytest.fixture
def app() -> CadApplication:
    return CadApplication()


def test_a_new_drawing_has_acadiso_s_units_without_units() -> None:
    units = CadApplication().create_document("unidades").units
    assert units == CadUnits(), "the defaults are a new drawing's"
    assert (units.length_type, units.length_precision) == ("decimal", 4)
    assert (units.angle_type, units.angle_precision) == ("decimal_degrees", 0)
    assert (units.angle_base, units.clockwise) == (0.0, False)
    assert units.insertion_units == 0, "unitless (2026-11-29)"
    assert (units.lighting, units.unit_mode) == ("international", 0)


def test_replace_changes_only_what_it_is_given() -> None:
    base = CadUnits()
    changed = base.replace(length_type="fractional", angle_base=1.0, lighting="american")
    assert (changed.length_type, changed.angle_base, changed.lighting) == (
        "fractional",
        1.0,
        "american",
    )
    assert changed.replace() == changed
    assert changed.replace(length_type="decimal", angle_base=0.0, lighting="international") == base
    for name, value in [
        ("length_type", "metric"),
        ("angle_type", "degrees"),
        ("lighting", "generic"),
    ]:
        with pytest.raises(ValueError, match=name):
            base.replace(**{name: value})  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=name):
            CadUnits(**{name: value})  # type: ignore[arg-type]


def test_every_name_is_its_own() -> None:
    lengths: tuple[LengthType, ...] = get_args(LengthType)
    angles: tuple[AngleType, ...] = get_args(AngleType)
    for length in lengths:
        assert CadUnits(length_type=length).length_type == length
    for angle in angles:
        assert CadUnits(angle_type=angle).angle_type == angle
    assert CadUnits(lighting="american").lighting == "american"
    assert CadUnits(lighting="international").lighting == "international"
    assert len(lengths) == len(angles) == 5


@pytest.mark.parametrize("ext", ["dxf", "dwg"])
def test_kept_in_the_file(app: CadApplication, tmp_path: Path, ext: str) -> None:
    doc = app.create_document("unidades")
    doc.set_units(CHANGED)
    assert doc.units == CHANGED
    path = tmp_path / f"unidades.{ext}"
    doc.save(path)
    again = app.open_document(path).units
    assert again == CHANGED
    assert again.angle_base == pytest.approx(math.pi / 2), "radians (ADR 0010)"


def test_setting_them_is_an_edit_undone_and_redone(app: CadApplication) -> None:
    doc = app.create_document("unidades")
    changes = doc.set_units(CHANGED)
    assert changes.document_changed and not changes.is_empty
    assert doc.is_modified, "an edit, as AutoCAD's UNITS"
    assert doc.undo_name == "UNITS"
    doc.undo()
    assert doc.units == CadUnits()
    doc.redo()
    assert doc.units == CHANGED


def test_the_same_units_change_nothing(app: CadApplication) -> None:
    doc = app.create_document("unidades")
    assert doc.set_units(CadUnits()).is_empty
    assert not doc.is_modified and doc.undo_history == [], "no undo step"


@pytest.mark.parametrize(
    "changes",
    [
        {"length_precision": 9},
        {"angle_precision": 9},
        {"angle_base": math.nan},
        {"angle_base": math.inf},
        {"insertion_units": -1},
        {"insertion_units": 25},
        {"unit_mode": 2},
    ],
)
def test_what_cannot_be_kept_raises_and_nothing_changes(changes: dict[str, object]) -> None:
    doc = CadApplication().create_document("unidades")
    with pytest.raises(CadError):
        doc.set_units(CHANGED.replace(**changes))  # type: ignore[arg-type]
    assert doc.units == CadUnits()
    assert not doc.is_modified and doc.undo_history == []


def test_the_session_announces_a_change_its_undo_and_redo() -> None:
    bus = EventBus()
    said: list[UnitsChanged] = []
    bus.subscribe(UnitsChanged, said.append)
    session = Session(bus)
    doc = session.new_document()
    session.set_units(doc, CHANGED)
    assert said == [UnitsChanged(doc.id, CHANGED)]
    session.set_units(doc, CHANGED)
    view = session.edit(doc, lambda d: d.save_named_view("Planta", (0, 0, 1), (0, 0), 10, 10))
    assert view.document_changed, "an edit of the drawing itself"
    assert len(said) == 1, "not for the same units, nor for another edit"
    session.report(doc, doc.undo())
    assert len(said) == 1, "undoing the view leaves the units"
    session.report(doc, doc.undo())
    assert said[-1] == UnitsChanged(doc.id, CadUnits()), "undone"
    session.report(doc, doc.redo())
    assert said[-1] == UnitsChanged(doc.id, CHANGED), "redone"
    assert len(said) == 3
