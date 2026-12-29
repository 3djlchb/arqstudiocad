"""Application events and the event bus (contract §7, ADR 0013 D5.5).

Events are frozen dataclasses: facts about what happened, never requests.
The core never calls Python; the application turns each change set it gets
from the core into a :class:`DocumentChanged`, and so on. This module has no
Qt: :mod:`arqstudiocad.ui.event_bridge` re-emits events as Qt signals.

Handlers run synchronously, in subscription order, on the publishing thread.
A handler that raises is logged and does not stop the others. An event
published from inside a handler is delivered after the current one has
reached every handler, so every handler sees events in the same order.
"""

import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from arqstudiocad.core import CadBounds2, CadChangeSet, CadGridSnap, CadUnits
from arqstudiocad.dimensions import AngularShape, ChainShape, DimensionShape, RadialShape
from arqstudiocad.dynamic_input import DynamicInput, Measure
from arqstudiocad.splines import SplineShape
from arqstudiocad.tables import TableShape
from arqstudiocad.tracking import PolarSettings

__all__ = [
    "ActiveDocumentChanged",
    "ActiveLayerChanged",
    "AnnotationsChanged",
    "AutoScaleChanged",
    "BlockRenamed",
    "BlockSaved",
    "BlockUsed",
    "CommandCancelled",
    "CommandFinished",
    "CommandMessage",
    "CommandPrompt",
    "CommandStarted",
    "DocumentChanged",
    "DocumentClosed",
    "DocumentOpened",
    "DocumentSaved",
    "DraftingChanged",
    "Drag",
    "Event",
    "EventBus",
    "GridSnapChanged",
    "LanguageChanged",
    "LineweightDisplayChanged",
    "MenuBarChanged",
    "NavigationDisplayChanged",
    "OptionsChanged",
    "PlotStylesChanged",
    "SelectionChanged",
    "Subscription",
    "TransparencyDisplayChanged",
    "UnitsChanged",
    "ViewportsChanged",
    "ViewportsScaled",
    "VisualStyleChanged",
    "WorkFinished",
    "WorkStarted",
]

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Event:
    """Base of every event; subscribing to it receives them all."""


@dataclass(frozen=True, slots=True)
class DocumentOpened(Event):
    """A document was created (``path`` is None) or opened from a file."""

    document_id: int
    name: str
    path: Path | None


@dataclass(frozen=True, slots=True)
class DocumentSaved(Event):
    """A document was written to ``path``."""

    document_id: int
    path: Path


@dataclass(frozen=True, slots=True)
class BlockSaved(Event):
    """Block editor ``editor_id`` was saved into block ``name`` of document
    ``document_id`` (ADR 0023 D3); the editor is unmodified now."""

    editor_id: int
    document_id: int
    name: str


@dataclass(frozen=True, slots=True)
class BlockRenamed(Event):
    """Block ``old`` of document ``document_id`` is called ``new`` now
    (RENAME, ADR 0025 step 8c): the Blocks palette follows it."""

    document_id: int
    old: str
    new: str


@dataclass(frozen=True, slots=True)
class BlockUsed(Event):
    """Block ``name`` of document ``source_id``, at ``path`` (None if never
    saved), was created with BLOCK or inserted with INSERT: ``how`` is
    ``"created"``, ``"inserted"`` or ``"template"`` (inserted from the
    Blocks palette's template). The palette's Recent source lists it
    (ADR 0025 D1)."""

    source_id: int
    name: str
    path: Path | None
    how: str


@dataclass(frozen=True, slots=True)
class DocumentClosed(Event):
    """A document was closed."""

    document_id: int


@dataclass(frozen=True, slots=True)
class ActiveDocumentChanged(Event):
    """Another document became the one commands act on; None when none is open."""

    document_id: int | None


@dataclass(frozen=True, slots=True)
class DocumentChanged(Event):
    """A document changed; ``changes`` names what, so views update only that."""

    document_id: int
    changes: CadChangeSet


@dataclass(frozen=True, slots=True)
class GridSnapChanged(Event):
    """A document's grid or snap settings changed (02.18): kept in the
    drawing, but no edit of it."""

    document_id: int
    settings: CadGridSnap


@dataclass(frozen=True, slots=True)
class UnitsChanged(Event):
    """A document's units changed (ADR 0053): by UNITS, an edit, or by
    undoing or redoing one."""

    document_id: int
    units: CadUnits


@dataclass(frozen=True, slots=True)
class VisualStyleChanged(Event):
    """A viewport of a document was given another visual style (ADR 0057
    D7). Kept in the drawing, but no edit of it."""

    document_id: int


@dataclass(frozen=True, slots=True)
class ViewportsChanged(Event):
    """A document's tiled viewports changed (ADR 0052): a layout chosen,
    two joined, or another one made current. Or another tab came to the
    front, or a viewport of a sheet was entered or left (ADR 0072). Kept in
    the drawing, but no edit of it."""

    document_id: int


@dataclass(frozen=True, slots=True)
class AnnotationsChanged(Event):
    """How a document's annotations are seen in the model is another: its
    current scale, all of them or only those with it, or its linetypes (ADR
    0073 D5, D8). Kept in the drawing, but no edit of it."""

    document_id: int


@dataclass(frozen=True, slots=True)
class ViewportsScaled(Event):
    """Viewports of a sheet were given a scale that some annotations seen
    through them lack (ADR 0073 D4)."""

    document_id: int
    viewports: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class AutoScaleChanged(Event):
    """ANNOAUTOSCALE was turned on or off (ADR 0073 D4): the user's setting,
    the same for every drawing."""

    on: bool


@dataclass(frozen=True, slots=True)
class LineweightDisplayChanged(Event):
    """A document's lineweights were shown or hidden (LWDISPLAY, ADR 0047
    D1): kept in the drawing, but no edit of it."""

    document_id: int
    shown: bool


@dataclass(frozen=True, slots=True)
class MenuBarChanged(Event):
    """The menu bar was shown or hidden (MENUBAR, ADR 0049 D5): the user's
    setting, the Ribbon layout's; the Classic layout always shows it."""

    shown: bool


@dataclass(frozen=True, slots=True)
class TransparencyDisplayChanged(Event):
    """Transparency was shown or hidden (TRANSPARENCYDISPLAY, ADR 0048 D1):
    the user's setting, the same for every drawing, no edit of any."""

    shown: bool


@dataclass(frozen=True, slots=True)
class NavigationDisplayChanged(Event):
    """The view cube, the navigation bar, the viewport controls or the world
    axes were shown or hidden (NAVVCUBE, NAVBAR, VPCONTROL, UCSICON, ADR
    0050 D1): the user's settings, the same in every viewport, no edit of
    any drawing. What shows now, all four."""

    view_cube: bool
    navigation_bar: bool
    viewport_controls: bool
    world_axes: bool


@dataclass(frozen=True, slots=True)
class SelectionChanged(Event):
    """The selected entities of a document."""

    document_id: int
    entity_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ActiveLayerChanged(Event):
    """The layer new entities go to."""

    document_id: int
    layer_id: int


@dataclass(frozen=True, slots=True)
class CommandStarted(Event):
    """A command began; ``name`` is its English name, e.g. ``"LINE"``."""

    name: str


@dataclass(frozen=True, slots=True)
class CommandFinished(Event):
    """A command ended normally."""

    name: str


@dataclass(frozen=True, slots=True)
class CommandCancelled(Event):
    """A command was cancelled (Esc) or failed; ``reason`` is technical English."""

    name: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class Drag:
    """What a point prompt shows following the cursor (ADR 0016 D3): the
    entities, moved, rotated, scaled or mirrored as the point picked at
    that moment would leave them, from the prompt's base point; or, for
    ``"rectangle"``, the rectangle RECTANG would draw from the base point
    to it; for ``"window"`` and ``"crossing"``, the selection rectangle
    from the first corner to it, blue and solid or green and dashed."""

    kind: Literal[
        "move",
        "rotate",
        "scale",
        "mirror",
        "rectangle",
        "stretch",
        "ellipse",
        "array_rect",
        "spline",
        "dimension",
        "radial_dimension",
        "angular_dimension",
        "chained_dimension",
        "dimension_grip",
        "table_grip",
        "table",
        "window",
        "crossing",
        "viewport",
        "viewport_grip",
    ]
    entity_ids: tuple[int, ...] = ()
    #: Whether a rubber band joins the base point to the cursor.
    band: bool = True
    #: A rectangle's: the direction of its length, radians, and its length
    #: and width when they are given (the point then only picks the quarter);
    #: its corners' fillet radius or chamfer distances, one of them at most.
    rotation: float = 0.0
    size: tuple[float, float] | None = None
    fillet: float = 0.0
    chamfer: tuple[float, float] = (0.0, 0.0)
    #: A layout's viewport being made (ADR 0072 D4), about the cursor: its
    #: ``size``, its scale and what it shows, a picture's width, height and
    #: pixels; or the rectangle of the model framed so far.
    label: str = ""
    picture: tuple[int, int, bytes] | None = None
    frame: tuple[tuple[float, float], tuple[float, float]] | None = None
    #: ELLIPSE's (ADR 0040): its center, the end of the first axis drawn,
    #: the other semi-axis once known, and the arc's start, from the first
    #: axis, once known, and whether as a parameter; the cursor gives the rest.
    ellipse: (
        tuple[tuple[float, float], tuple[float, float], float | None, float | None, bool] | None
    ) = None
    #: SPLINE's (ADR 0042): its points so far and settings; the cursor
    #: gives the next point or the end tangent.
    spline: SplineShape | None = None
    #: DIMLINEAR's and DIMALIGNED's (ADR 0059): the dimension so far; the
    #: cursor gives where its line goes.
    dimension: DimensionShape | None = None
    #: DIMRADIUS's and DIMDIAMETER's (ADR 0059 delivery 5b): the arc or
    #: circle measured; the cursor gives where the text goes.
    radial: RadialShape | None = None
    #: DIMANGULAR's (ADR 0059 delivery 6b): what it measures; the cursor
    #: gives where its arc goes.
    angular: AngularShape | None = None
    #: DIMBASELINE's and DIMCONTINUE's (ADR 0059 delivery 7a): the base
    #: dimension and its shared point; the cursor gives the new point.
    chain: ChainShape | None = None
    #: TABLE's (ADR 0069 D3): the table so far; the cursor gives its first
    #: corner, or its window's second one.
    table: TableShape | None = None
    #: A dimension's grip being dragged (ADR 0059 D5), or a table's (ADR
    #: 0069 D5): its index and where
    #: it is; the cursor moves it as far as from the prompt's base point.
    grip: tuple[int, tuple[float, float]] | None = None
    #: Selection provenance captured once, rather than queried per mouse move.
    crossing: tuple[tuple[int, CadBounds2], ...] = ()
    polygons: tuple[tuple[int, tuple[tuple[float, float], ...]], ...] = ()
    #: ARRAYRECT's rows, columns and signed spacings, fixed before orientation.
    array: tuple[int, int, float, float] | None = None
    #: ROTATE's and SCALE's Reference: the reference angle (radians) the
    #: cursor's direction is turned from, or the reference length its
    #: distance is divided by; None without one.
    reference: float | None = None


@dataclass(frozen=True, slots=True)
class CommandPrompt(Event):
    """A running command asks for input; ``text`` is ready to show,
    translated, e.g. ``"Zoom [Extents(E)/In(I)/Out(O)] <E>:"``. With
    ``point``, it asks for a point the viewport may pick; ``base`` is the
    last point, for ORTHO and the rubber band, and ``drag`` what follows the
    cursor. With ``entity``, it asks for one object the viewport may pick;
    with ``select``, for objects to select."""

    name: str
    text: str
    point: bool = False
    base: tuple[float, float] | None = None
    drag: Drag | None = None
    entity: bool = False
    multiple: bool = False
    polygon: tuple[tuple[float, float], ...] = ()
    spatial: bool = False
    select: bool = False
    #: How ``polygon`` is drawn ("window", "crossing" or "fence"), and
    #: whether a select prompt removes what is selected.
    outline: str = "crossing"
    remove: bool = False
    #: What the point gives: itself, its distance from ``base`` or its
    #: direction; and what an angle prompt's zero is turned by from ANGBASE,
    #: in radians (Dynamic Input's fields, ADR 0062).
    measures: Measure = "point"
    angle_turn: float = 0.0
    #: The prompt beside the cursor: ``text`` without its options, which
    #: are ``(key, as shown)`` each; and the default as typed, "" with none.
    tip: str = ""
    options: tuple[tuple[str, str], ...] = ()
    default: str = ""


@dataclass(frozen=True, slots=True)
class DraftingChanged(Event):
    """The running object snaps (on and which, by AutoCAD's key), ORTHO,
    object snap tracking or polar tracking (on, and its angles), the snap's
    type, PolarSnap's distance or Dynamic Input's settings changed (ADR
    0016 D5, milestones 02.17 and 02.18, ADR 0062)."""

    osnap: bool
    snaps: tuple[str, ...]
    ortho: bool
    otrack: bool
    polar: bool
    polar_settings: PolarSettings
    #: SNAPTYPE: ``"grid"`` or ``"polar"`` (PolarSnap).
    snap_type: str = "grid"
    #: POLARDIST: PolarSnap's increment; 0, the snap's X spacing.
    polar_distance: float = 0.0
    #: DYNMODE, DYNPICOORDS and DYNPIFORMAT.
    dynamic_input: DynamicInput = field(default_factory=DynamicInput)


@dataclass(frozen=True, slots=True)
class CommandMessage(Event):
    """A line for the command window's history, translated."""

    text: str


@dataclass(frozen=True, slots=True)
class WorkStarted(Event):
    """Long work began on a worker thread (opening, saving); ``message`` is
    translated, e.g. ``"Opening plano.dwg…"``."""

    message: str


@dataclass(frozen=True, slots=True)
class WorkFinished(Event):
    """The long work ended, well or not."""


@dataclass(frozen=True, slots=True)
class LanguageChanged(Event):
    """The interface language changed to ``code`` (e.g. ``"es"``)."""

    code: str


@dataclass(frozen=True, slots=True)
class OptionsChanged(Event):
    """User settings changed, from the Options dialog or a menu (ADR 0029
    D5): ``keys`` names each one, as the Options dialog's fields
    (``"language"``, ``"theme"``, ``"right_click"``)."""

    keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlotStylesChanged(Event):
    """The user's plot style tables changed: one was brought in (ADR 0074
    D2). What shows a sheet as plotted reads them again."""


type Handler[E: Event] = Callable[[E], None]


class Subscription:
    """What :meth:`EventBus.subscribe` returns: cancel it to stop receiving."""

    def __init__(self, bus: "EventBus", event_type: type[Event], handler: Handler[Event]) -> None:
        self._bus = bus
        self._entry = (event_type, handler)

    def cancel(self) -> None:
        """Stop receiving; cancelling twice is harmless."""
        self._bus._remove(self._entry)


class EventBus:
    """Delivers events to the handlers subscribed to their type."""

    def __init__(self) -> None:
        self._handlers: list[tuple[type[Event], Handler[Event]]] = []
        self._queue: deque[Event] = deque()
        self._delivering = False
        self._lock = threading.RLock()

    def subscribe[E: Event](self, event_type: type[E], handler: Handler[E]) -> Subscription:
        """Call ``handler`` with every event of ``event_type`` or a subclass."""
        entry = (event_type, handler)
        with self._lock:
            self._handlers.append(entry)  # type: ignore[arg-type]
        return Subscription(self, event_type, handler)  # type: ignore[arg-type]

    def publish(self, event: Event) -> None:
        """Deliver ``event`` to its handlers, now (or right after the event
        being delivered, if called from a handler)."""
        with self._lock:
            self._queue.append(event)
            if self._delivering:
                return
            self._delivering = True
        try:
            while True:
                with self._lock:
                    if not self._queue:
                        return
                    current = self._queue.popleft()
                    handlers = [h for t, h in self._handlers if isinstance(current, t)]
                for handler in handlers:
                    try:
                        handler(current)
                    except Exception:
                        log.exception("event handler failed on %r", current)
        finally:
            with self._lock:
                self._delivering = False

    def _remove(self, entry: tuple[type[Event], Handler[Event]]) -> None:
        with self._lock:
            if entry in self._handlers:
                self._handlers.remove(entry)
