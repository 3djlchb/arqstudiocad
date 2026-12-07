"""Object snap tracking, Extension and Parallel (milestone 02.16): what is
acquired and where tracking takes the point, without Qt."""

import math

import pytest

from arqstudiocad.drafting import Drafting
from arqstudiocad.events import EventBus
from arqstudiocad.tracking import (
    MAX_ACQUIRED,
    AcquiredParallel,
    AcquiredPoint,
    ArcExtension,
    ArcPath,
    LineExtension,
    LinePath,
    Tracked,
    Tracker,
)


def close(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return math.dist(a, b) < 1e-9


def tracker(*items: AcquiredPoint | AcquiredParallel) -> Tracker:
    t = Tracker()
    for item in items:
        t.toggle(item)
    return t


def track(
    t: Tracker,
    cursor: tuple[float, float],
    *,
    otrack: bool = True,
    ext: bool = False,
    par: bool = False,
    base: tuple[float, float] | None = None,
) -> Tracked | None:
    return t.track(cursor, 1.0, otrack=otrack, ext=ext, par=par, base=base)


END = AcquiredPoint("END", (10.0, 5.0))


# OTRACK: horizontal and vertical paths from acquired points


def test_a_point_gives_a_horizontal_path() -> None:
    found = track(tracker(END), (30.0, 5.6))
    assert found is not None and close(found.point, (30.0, 5.0))
    assert found.paths == (LinePath("END", (10.0, 5.0), (1.0, 0.0)),)
    assert found.labels == (("END", 20.0, 0.0),), "its snap, distance and angle"


def test_and_a_vertical_one_either_way() -> None:
    found = track(tracker(END), (9.5, -20.0))
    assert found is not None and close(found.point, (10.0, -20.0))
    assert found.labels == (("END", 25.0, 270.0),)
    found = track(tracker(END), (-15.0, 5.2))
    assert found is not None and found.labels == (("END", 25.0, 180.0),)


def test_no_path_out_of_the_aperture_or_at_the_point_itself() -> None:
    assert track(tracker(END), (30.0, 6.5)) is None, "1.5 off a path"
    assert track(tracker(END), (10.4, 5.3)) is None, "the point is the snap's"
    assert track(Tracker(), (30.0, 5.0)) is None, "nothing acquired"


def test_otrack_off_gives_no_paths() -> None:
    assert track(tracker(END), (30.0, 5.0), otrack=False) is None


def test_two_paths_crossing_near_the_cursor_give_their_crossing() -> None:
    other = AcquiredPoint("MID", (40.0, 30.0))
    found = track(tracker(END, other), (39.4, 5.7))
    assert found is not None and close(found.point, (40.0, 5.0))
    assert {p.kind for p in found.paths if isinstance(p, LinePath)} == {"END", "MID"}
    assert sorted(found.labels) == [("END", None, 0.0), ("MID", None, 270.0)]


def test_one_points_two_paths_do_not_cross_at_it() -> None:
    found = track(tracker(END), (30.0, 5.1))
    assert found is not None and len(found.paths) == 1


def test_the_closest_path_wins() -> None:
    other = AcquiredPoint("CEN", (60.0, 5.8))
    found = track(tracker(END, other), (30.0, 5.7))
    assert found is not None and found.paths == (LinePath("CEN", (60.0, 5.8), (-1.0, 0.0)),)


# Acquiring


def test_acquiring_again_lets_it_go() -> None:
    t = tracker(END)
    t.toggle(AcquiredPoint("END", (10.0, 5.0)))
    assert t.acquired == ()


def test_at_most_seven_are_kept_the_oldest_dropped() -> None:
    t = tracker(*(AcquiredPoint("END", (float(i), 0.0)) for i in range(MAX_ACQUIRED + 2)))
    assert len(t.acquired) == MAX_ACQUIRED == 7
    first = t.acquired[0]
    assert isinstance(first, AcquiredPoint) and first.point == (2.0, 0.0)
    t.clear()
    assert not t.acquired


def test_a_line_is_the_same_wherever_it_was_acquired() -> None:
    a = AcquiredParallel((0.0, 0.0), (10.0, 10.0), (2.0, 2.0))
    b = AcquiredParallel((10.0, 10.0), (0.0, 0.0), (7.0, 7.0))
    t = tracker(a)
    t.toggle(b)
    assert t.acquired == ()
    assert a == AcquiredParallel((0.0, 0.0), (10.0, 10.0), (5.0, 5.0))


# Extension


LINE_END = AcquiredPoint("END", (10.0, 10.0), LineExtension((0.0, 0.0), (10.0, 10.0)))


def test_a_lines_extension_runs_past_its_end() -> None:
    found = track(tracker(LINE_END), (20.3, 19.8), otrack=False, ext=True)
    assert found is not None and close(found.point, (20.05, 20.05))
    assert found.labels[0][0] == "EXT" and found.labels[0][2] == pytest.approx(45.0)
    assert found.labels[0][1] == pytest.approx(math.hypot(10.05, 10.05))


def test_not_back_along_the_line_nor_without_extension() -> None:
    assert track(tracker(LINE_END), (5.0, 5.2), otrack=False, ext=True) is None
    assert track(tracker(LINE_END), (20.3, 19.8), otrack=False, ext=False) is None


def test_extension_and_tracking_cross() -> None:
    other = AcquiredPoint("END", (30.0, 0.0))
    found = track(tracker(LINE_END, other), (30.4, 29.6), ext=True)
    assert found is not None and close(found.point, (30.0, 30.0))
    assert {label[0] for label in found.labels} == {"EXT", "END"}


def test_an_arcs_extension_runs_round_its_circle() -> None:
    # A quarter circle from 0° to 90°, radius 10, acquired at its end (0,10).
    arc = ArcExtension((0.0, 0.0), 10.0, 0.0, math.pi / 2, (0.0, 10.0))
    t = tracker(AcquiredPoint("END", (0.0, 10.0), arc))
    cursor = (10.3 * math.cos(math.radians(135)), 10.3 * math.sin(math.radians(135)))
    found = track(t, cursor, otrack=False, ext=True)
    assert found is not None
    assert close(found.point, (10 * math.cos(math.radians(135)), 10 * math.sin(math.radians(135))))
    assert found.paths == (ArcPath((0.0, 0.0), 10.0, (0.0, 10.0)),)
    kind, along, angle = found.labels[0]
    assert kind == "EXT" and along == pytest.approx(10 * math.pi / 4)
    assert angle == pytest.approx(135.0)


def test_not_on_the_arc_itself() -> None:
    arc = ArcExtension((0.0, 0.0), 10.0, 0.0, math.pi / 2, (0.0, 10.0))
    t = tracker(AcquiredPoint("END", (0.0, 10.0), arc))
    on_arc = (10.2 * math.cos(math.radians(45)), 10.2 * math.sin(math.radians(45)))
    assert track(t, on_arc, otrack=False, ext=True) is None


# Parallel


DIAGONAL = AcquiredParallel((0.0, 0.0), (10.0, 10.0), (5.0, 5.0))


def test_parallel_runs_through_the_last_point() -> None:
    found = track(tracker(DIAGONAL), (60.4, 69.6), otrack=False, par=True, base=(50.0, 60.0))
    assert found is not None and close(found.point, (60.0, 70.0))
    assert found.labels[0][0] == "PAR" and found.labels[0][2] == pytest.approx(45.0)
    found = track(tracker(DIAGONAL), (40.0, 50.3), otrack=False, par=True, base=(50.0, 60.0))
    assert found is not None and found.labels[0][2] == pytest.approx(225.0), "either way"


def test_parallel_needs_a_last_point_and_the_switch() -> None:
    assert track(tracker(DIAGONAL), (60.4, 69.6), otrack=False, par=True) is None
    assert track(tracker(DIAGONAL), (60.4, 69.6), otrack=False, base=(50.0, 60.0)) is None


# What tracks the next point


def test_tracking_follows_the_running_snaps_and_f11() -> None:
    d = Drafting(EventBus())
    assert d.otrack, "on at first, as AutoCAD's"
    assert d.tracking() == (True, False, False)
    d.set_snaps({"END", "EXT", "PAR"})
    assert d.tracking() == (True, True, True)
    d.set_otrack(False)
    assert d.tracking() == (False, True, True)
    d.set_otrack(True)
    d.set_osnap(False)
    assert d.tracking() == (False, False, False), "F3 off: nothing to track from"
    d.override = "EXT"
    assert d.tracking() == (True, True, False), "a snap typed for one point"
