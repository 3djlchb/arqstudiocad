"""How points are picked: running object snaps, ORTHO, polar tracking, the
snap's type and PolarSnap's distance, Dynamic Input (ADR 0062), the cursor
(ADR 0016 D5, milestones 02.17 and 02.18). The snap itself, on or off, its
spacing and style, is the drawing's
(:class:`~arqstudiocad.core.CadGridSnap`). No Qt: the status bar, the
viewport and the commands share it through the session, and every change
is a ``DraftingChanged`` event.
"""

import math
from dataclasses import replace

from arqstudiocad.dynamic_input import DynamicInput
from arqstudiocad.events import DraftingChanged, EventBus
from arqstudiocad.points import DEFAULT_SNAPS, NO_SNAP, SNAP_KEYS, Point
from arqstudiocad.snapping import SNAP_TYPES, SnapType
from arqstudiocad.tracking import MAX_ADDITIONAL, PolarSettings

#: The increment angles the status bar's POLAR menu offers, in degrees:
#: AutoCAD's, and 1° (maintainer, 2026-12-10).
POLAR_INCREMENTS = (90.0, 45.0, 30.0, 22.5, 18.0, 15.0, 10.0, 5.0, 1.0)
#: Polar tracking's increment at first (POLARANG), as AutoCAD's: 90°.
DEFAULT_POLAR_INCREMENT = math.pi / 2


class Drafting:
    """The drafting settings of one window."""

    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._osnap = True
        self._snaps = DEFAULT_SNAPS
        #: The same, in AutoCAD's order: asked for at every cursor move.
        self._ordered = _ordered(DEFAULT_SNAPS)
        self._ortho = False
        self._otrack = True
        self._polar = True
        self._polar_settings = PolarSettings(DEFAULT_POLAR_INCREMENT)
        self._snap_type: SnapType = "grid"
        self._polar_distance = 0.0
        self._dynamic_input = DynamicInput()
        #: Where the cursor is, in world coordinates: the direction of a
        #: distance typed alone (direct distance entry).
        self.cursor: Point | None = None
        #: Where polar tracking points the cursor, when it holds it on a
        #: polar path: a distance typed alone goes that way, not the
        #: cursor's.
        self.polar_toward: Point | None = None
        #: A snap typed at a point prompt (``END``…): it alone applies to the
        #: next point, whatever the running snaps.
        self.override: str | None = None

    @property
    def osnap(self) -> bool:
        """Whether the running snaps are on (F3)."""
        return self._osnap

    @property
    def snaps(self) -> tuple[str, ...]:
        """The running snaps chosen, by AutoCAD's key, in AutoCAD's order."""
        return self._ordered

    @property
    def ortho(self) -> bool:
        """Whether ORTHO is on (F8)."""
        return self._ortho

    @property
    def otrack(self) -> bool:
        """Whether object snap tracking is on (F11), as AutoCAD's at first."""
        return self._otrack

    @property
    def polar(self) -> bool:
        """Whether polar tracking is on (F10), as AutoCAD's at first."""
        return self._polar

    @property
    def polar_increment(self) -> float:
        """Polar tracking's increment angle (POLARANG), in radians: the
        paths go at its multiples."""
        return self._polar_settings.increment

    @property
    def polar_settings(self) -> PolarSettings:
        """Polar tracking's angles and how they are measured (the Drafting
        Settings window's Polar Tracking tab)."""
        return self._polar_settings

    @property
    def snap_type(self) -> SnapType:
        """The snap's type (SNAPTYPE, milestone 02.18): ``"grid"``, to the
        snap's points, as AutoCAD's at first; or ``"polar"``, PolarSnap."""
        return self._snap_type

    @property
    def polar_distance(self) -> float:
        """PolarSnap's increment (POLARDIST); 0, as at first, takes the
        snap's X spacing."""
        return self._polar_distance

    def set_snap_type(self, snap_type: str) -> None:
        """The snap's type; one but ``"grid"`` and ``"polar"`` is an
        error."""
        if snap_type not in SNAP_TYPES:
            raise ValueError(f"unknown snap type: {snap_type!r}")
        if snap_type != self._snap_type:
            self._snap_type = "polar" if snap_type == "polar" else "grid"
            self._publish()

    def set_polar_distance(self, distance: float) -> None:
        """PolarSnap's increment; one not finite or below 0 is an error."""
        if not (math.isfinite(distance) and distance >= 0.0):
            raise ValueError(f"polar distance out of range: {distance!r}")
        if distance != self._polar_distance:
            self._polar_distance = distance
            self._publish()

    @property
    def dynamic_input(self) -> DynamicInput:
        """Dynamic Input's settings (DYNMODE, DYNPICOORDS, DYNPIFORMAT, ADR
        0062 D1): on at first, next points relative and polar."""
        return self._dynamic_input

    def set_dynamic_input(self, settings: DynamicInput) -> None:
        if settings != self._dynamic_input:
            self._dynamic_input = settings
            self._publish()

    def tracking(self, snaps: tuple[str, ...] | None = None) -> tuple[bool, bool, bool]:
        """What tracks the next point: object snap tracking (on, with the
        running snaps on, or with a snap typed for it), Extension and
        Parallel (running or typed). ``snaps``: :meth:`active_snaps`, if
        the caller has it already."""
        if snaps is None:
            snaps = self.active_snaps()
        otrack = self._otrack and bool(snaps)
        return otrack, "EXT" in snaps, "PAR" in snaps

    def active_snaps(self) -> tuple[str, ...]:
        """The snaps that apply to the next point: the typed one (none for
        None, ``NON``), else the running ones when they are on, else none."""
        if self.override == NO_SNAP:
            return ()
        if self.override is not None:
            return (self.override,)
        return self.snaps if self._osnap else ()

    def set_osnap(self, on: bool) -> None:
        if on != self._osnap:
            self._osnap = on
            self._publish()

    def set_snaps(self, keys: set[str] | frozenset[str]) -> None:
        """Chooses the running snaps; unknown keys are an error."""
        unknown = set(keys) - set(SNAP_KEYS)
        if unknown:
            raise ValueError(f"unknown object snaps: {sorted(unknown)}")
        if frozenset(keys) != self._snaps:
            self._snaps = frozenset(keys)
            self._ordered = _ordered(self._snaps)
            self._publish()

    def set_otrack(self, on: bool) -> None:
        if on != self._otrack:
            self._otrack = on
            self._publish()

    def set_ortho(self, on: bool) -> None:
        """ORTHO; turning it on turns polar tracking off, as AutoCAD's."""
        if on != self._ortho:
            self._ortho = on
            if on:
                self._polar = False
            self._publish()

    def set_polar(self, on: bool) -> None:
        """Polar tracking; turning it on turns ORTHO off, as AutoCAD's."""
        if on != self._polar:
            self._polar = on
            if on:
                self._ortho = False
            self._publish()

    def set_polar_increment(self, radians: float) -> None:
        """Polar tracking's increment; one that is not finite, or not more
        than nothing and less than a turn, is an error."""
        self.set_polar_settings(replace(self._polar_settings, increment=radians))

    def set_polar_settings(self, settings: PolarSettings) -> None:
        """Polar tracking's angles. The increment as for
        :meth:`set_polar_increment`; an additional angle not finite, or
        more than :data:`~arqstudiocad.tracking.MAX_ADDITIONAL` of them, is
        an error. The additional angles are kept within a turn, each once,
        in the order given; those turned off, only if listed."""
        if not _is_increment(settings.increment):
            raise ValueError(f"polar increment out of range: {settings.increment!r}")
        if not all(math.isfinite(a) for a in settings.additional):
            raise ValueError(f"additional polar angle not finite: {settings.additional!r}")
        additional = tuple(dict.fromkeys(a % math.tau for a in settings.additional))
        if len(additional) > MAX_ADDITIONAL:
            raise ValueError(f"more than {MAX_ADDITIONAL} additional polar angles")
        if not all(math.isfinite(a) for a in settings.off):
            raise ValueError(f"polar angle turned off not finite: {settings.off!r}")
        # Matched within a turn: 40° turned off is -320° too.
        off = tuple(
            a
            for a in additional
            if any(math.isclose(_apart_angles(a, o), 0.0, abs_tol=1e-12) for o in settings.off)
        )
        settings = replace(settings, additional=additional, off=off)
        if settings != self._polar_settings:
            self._polar_settings = settings
            self._publish()

    def _publish(self) -> None:
        self._bus.publish(
            DraftingChanged(
                self._osnap,
                self.snaps,
                self._ortho,
                self._otrack,
                self._polar,
                self._polar_settings,
                self._snap_type,
                self._polar_distance,
                self._dynamic_input,
            )
        )


def _ordered(keys: frozenset[str]) -> tuple[str, ...]:
    return tuple(k for k in SNAP_KEYS if k in keys)


def snaps_text(keys: tuple[str, ...] | frozenset[str]) -> str:
    """The running snaps as the user's settings keep them: their keys in
    AutoCAD's order, comma-separated (milestone 02.16). Kept as text, not
    AutoCAD's OSMODE bits, so a snap added later needs no new bit."""
    return ",".join(k for k in SNAP_KEYS if k in keys)


def snaps_from_text(text: object) -> frozenset[str] | None:
    """The running snaps :func:`snaps_text` kept; None if there is nothing
    to read. A key this version does not know is left out, so settings
    written by a later version still open."""
    if not isinstance(text, str):
        return None
    return frozenset(k.strip().upper() for k in text.split(",")) & frozenset(SNAP_KEYS)


def _is_increment(radians: float) -> bool:
    return math.isfinite(radians) and 0.0 < radians < math.tau


def angle_text(radians: float) -> str:
    """An angle as the user's settings keep it: in degrees, as AutoCAD
    shows POLARANG, ``22.5`` rather than radians."""
    return repr(round(math.degrees(radians), 9))


def polar_increment_text(radians: float) -> str:
    """Polar tracking's increment as the user's settings keep it."""
    return angle_text(radians)


def _angle_from_text(text: str) -> float | None:
    try:
        radians = math.radians(float(text))
    except ValueError:
        return None
    return radians if math.isfinite(radians) else None


def polar_increment_from_text(text: object) -> float | None:
    """The increment :func:`polar_increment_text` kept, in radians; None if
    there is nothing to read or it is not an increment."""
    if not isinstance(text, str):
        return None
    radians = _angle_from_text(text)
    return radians if radians is not None and _is_increment(radians) else None


def additional_angles_text(angles: tuple[float, ...]) -> str:
    """The additional polar angles as the user's settings keep them: in
    degrees, comma-separated (POLARADDANG keeps them so, semicolons)."""
    return ",".join(angle_text(a) for a in angles)


def additional_angles_from_text(text: object) -> tuple[float, ...] | None:
    """The angles :func:`additional_angles_text` kept, in radians; None if
    there is nothing to read. An unreadable one is left out, and those past
    :data:`~arqstudiocad.tracking.MAX_ADDITIONAL`."""
    if not isinstance(text, str):
        return None
    read = (_angle_from_text(part) for part in text.split(",") if part.strip())
    angles = tuple(dict.fromkeys(a % math.tau for a in read if a is not None))
    return angles[:MAX_ADDITIONAL]


def _apart_angles(a: float, b: float) -> float:
    """How far apart two angles are, in radians, the short way round."""
    apart = (a - b) % math.tau
    return min(apart, math.tau - apart)
