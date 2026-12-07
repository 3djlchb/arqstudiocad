"""How points are picked: running object snaps, ORTHO, the cursor
(ADR 0016 D5). No Qt: the status bar, the viewport and the commands share
it through the session, and every change is a ``DraftingChanged`` event.
"""

from arqstudiocad.events import DraftingChanged, EventBus
from arqstudiocad.points import DEFAULT_SNAPS, NO_SNAP, SNAP_KEYS, Point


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
        #: Where the cursor is, in world coordinates: the direction of a
        #: distance typed alone (direct distance entry).
        self.cursor: Point | None = None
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
        if on != self._ortho:
            self._ortho = on
            self._publish()

    def _publish(self) -> None:
        self._bus.publish(DraftingChanged(self._osnap, self.snaps, self._ortho, self._otrack))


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
