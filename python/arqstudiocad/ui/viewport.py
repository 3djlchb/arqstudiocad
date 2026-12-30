"""The viewport: a document drawn by the core and shown by Qt (ADR 0013, D5.3).

The core rasterizes the drawing into an image (``CadView``); this widget only
puts that image on screen, so no Python runs per entity. It renders at the
screen's physical resolution (high DPI) and again only when something
changed. Middle-button drag pans, the wheel zooms about the cursor, a
middle-button double click zooms to the extents, as in AutoCAD; a left
double click on an entity asks to edit it (a block: BEDIT, ADR 0023 D3).

Selection, as AutoCAD (ADR 0016 D3, D4): a click adds the entity under the
cursor and Shift+click removes it; a click in empty space starts a
rectangle, ended by a click at the opposite corner: left to right a window
(blue, solid: what lies wholly inside), right to left a crossing (green,
dashed: whatever it touches). Pressing in empty space and dragging draws a
lasso, a window lasso to the right and a crossing lasso to the left,
Space turning it to a crossing, a fence and a window again; with the lasso
off in Options, the drag is a rectangle (maintainer, 2026-12-10). While a
command's Remove is on, what is selected so is removed. Esc, as on the
command line, cancels the running command and empties the selection. What is selected is drawn
blue and whatever the cursor rests on thicker, as an overlay painted over
the image: hovering and selecting never re-render the drawing. The viewport
only asks for selection changes (its signals); the session decides and
tells it what is selected (:meth:`Viewport.show_selection`).

At a point prompt (ADR 0016 D5, D6) a click answers it instead: the point
under the cursor, taken to the object snap found there (its AutoCAD marker
and translated name are shown) or, with ORTHO and no snap, kept horizontal
or vertical from the last point, which a rubber band joins to the cursor.
An editing command's selection follows the cursor from that point, moved,
rotated, scaled or mirrored (its ``Drag``): the outlines are drawn through
a Qt transform, so the preview never re-renders the drawing either.

Selected entities show their grips (ADR 0016 D7), blue squares; a click
on one asks for a grip edit (:attr:`Viewport.grip_clicked`) instead of
selecting, and the hot grip turns red.

The viewport draws its own crosshair (:mod:`arqstudiocad.ui.crosshair`,
ADR 0029 D6) over the cached image, the system cursor hidden; a mouse move
repaints only the old and the new crosshair, never the drawing.

The model can be seen from AutoCAD's preset views (ADR 0030), in
wireframe: :meth:`Viewport.set_view`. In every view picking and selecting
work on what it shows, and a picked point falls on the XY plane, as
AutoCAD's with the World UCS; where the view sees that plane edge on, the
point is typed (:attr:`Viewport.point_refused`). Object snaps, ORTHO and
grips work in plan only, for now.

A right-click, the Menu key or Shift+F10 asks for the context menu
(:attr:`Viewport.context_requested`, ADR 0029 D1), a right-click when the
button is let go, whatever the platform; the window decides what
it does: the menu, a repeat (a right-click, by the user's preference), or
Enter during a command.

Keys typed in the viewport go to the command line (:attr:`Viewport.key_typed`),
as in AutoCAD, where typing anywhere answers the command.

Over the drawing, in its top right corner, are the view cube and the
navigation bar (ADR 0050 D3, D4; :mod:`arqstudiocad.ui.view_cube`), each of
which the user may hide (:meth:`Viewport.show_navigation`). A click on
them is never a selection nor a picked point, and the cursor is an arrow
over them: a face, a top corner or a compass letter sets its preset view;
Home sees the model from the SW isometric, all of it; Zoom asks for
RTZOOM (:attr:`Viewport.zoom_requested`), which zooms in real time with
the left button (:meth:`Viewport.set_zooming`), the cursor a magnifier;
Pan asks for PAN (:attr:`Viewport.pan_requested`), which
pans with the left button (:meth:`Viewport.set_panning`); Orbit asks for
3DORBIT (:attr:`Viewport.orbit_requested`), which orbits with it
(:meth:`Viewport.set_orbiting`), the cursor the Orbit sign. Dragging the
cube orbits as well; a click on it, let go where it was pressed, sets its
view. In its top left
corner are the viewport controls, AutoCAD's ``[-][Top · Parallel][2D
Wireframe]`` (ADR 0050 D2): a click on one asks for its menu
(:attr:`Viewport.menu_requested`), which the window opens.
"""

import contextlib
import logging
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Literal, NamedTuple

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QCursor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QGuiApplication,
    QImage,
    QInputMethodEvent,
    QKeyEvent,
    QMouseEvent,
    QNativeInterface,
    QPaintEngine,
    QPainter,
    QPaintEvent,
    QPlatformSurfaceEvent,
    QRegion,
    QResizeEvent,
    QShowEvent,
    QTransform,
    QWheelEvent,
    QWindow,
)
from PySide6.QtWidgets import QToolTip, QWidget

from arqstudiocad import dimensions, ellipses, splines
from arqstudiocad.commands.views import BUILT_STYLES, DEFAULT_STYLE, SHADED_STYLES
from arqstudiocad.core import (
    CadBounds2,
    CadChangeSet,
    CadDocument,
    CadEllipse,
    CadError,
    CadGridSnap,
    CadGrip,
    CadOtherPlaces,
    CadPlotStyles,
    CadRectangle,
    CadSnap,
    CadSpline,
    CadUnits,
    CadView,
    InvalidGeometryError,
)
from arqstudiocad.drafting import Drafting
from arqstudiocad.dynamic_input import (
    DynamicInput,
    Measure,
    PointerInput,
    angle_sweep,
    exact_values,
    held_point,
    live_values,
)
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import GivenPaper
from arqstudiocad.points import TRACKING_SNAPS, Point, ortho
from arqstudiocad.snapping import PLAIN_AXES, polar_step, snap_axes, snap_point
from arqstudiocad.tracking import (
    Acquired,
    AcquiredParallel,
    AcquiredPoint,
    ArcExtension,
    ArcPath,
    LineExtension,
    LinePath,
    PolarSettings,
    Tracked,
    Tracker,
)
from arqstudiocad.ui.block_drag import dragged_block
from arqstudiocad.ui.command_help import help_for
from arqstudiocad.ui.command_icons import orbit_cursor, zoom_cursor
from arqstudiocad.ui.crosshair import (
    Crosshair,
    crosshair_color,
    crosshair_rects,
    crosshair_strokes,
    ink_on,
)
from arqstudiocad.ui.custom_mark import palette_theme
from arqstudiocad.ui.grid import grid_colors
from arqstudiocad.ui.help_popup import Side, help_popups
from arqstudiocad.ui.layout_paper import PAPER_COLOR
from arqstudiocad.ui.linetype_render import linetype_shape_glyphs
from arqstudiocad.ui.other_places import other_places_items
from arqstudiocad.ui.overlay import (
    RGBA,
    AffineMap,
    Fill,
    Label,
    Outlines,
    Overlay,
    Stroke,
    marker,
    rectangle,
    rgba,
    to_core,
)
from arqstudiocad.ui.overlay import paint as paint_overlay
from arqstudiocad.ui.pointer_fields import (
    Band,
    PromptTip,
    TooltipLook,
    dynamic_input_items,
    tooltip_box,
)
from arqstudiocad.ui.sheet_overlay import (
    SCALES_DROP,
    SCALES_HALF,
    as_picture,
    maximized_items,
    placing_items,
    restore_hit,
    scale_tags,
    scales_mark,
    stretching_items,
)
from arqstudiocad.ui.table_editor import TableCells
from arqstudiocad.ui.view_cube import (
    BAR_PADDING,
    PRESET_DIRECTIONS,
    Controls,
    Hit,
    State,
    Target,
)
from arqstudiocad.ui.view_cube import controls as navigation_controls
from arqstudiocad.ui.view_cube import hit as control_hit
from arqstudiocad.ui.view_turn import (
    SLOW_STEP,
    TURN_SECONDS,
    Vector,
    ease,
    orbited,
    same,
    turned,
    unit,
)
from arqstudiocad.ui.viewport_menus import bracket_words
from arqstudiocad.ui.world_axes import world_axes_overlay

if TYPE_CHECKING:
    from arqstudiocad.ui.hatch_preview import HatchPreview
    from arqstudiocad.ui.missing_scales_notice import Pointed

#: LWDEFAULT at first: the width of a lineweight ``Default``, in millimetres
#: (ADR 0047 D2).
LINEWEIGHT_DEFAULT_MM = 0.25
#: AutoCAD's lineweights, in millimetres: the choices for LWDEFAULT.
LINEWEIGHTS_MM = (
    0.0, 0.05, 0.09, 0.13, 0.15, 0.18, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5,
    0.53, 0.6, 0.7, 0.8, 0.9, 1.0, 1.06, 1.2, 1.4, 1.58, 2.0, 2.11,
)  # fmt: skip
#: The display scale in model space, in percent: 100 at first, from 25 to
#: 400 (ADR 0047 D2).
LINEWEIGHT_SCALE = 100
LINEWEIGHT_SCALES = (25, 400)

#: How much one wheel notch (120 eighths of a degree) zooms, in percent:
#: the default of Options > User preferences > Zoom, and its bounds.
WHEEL_PERCENT = 25
WHEEL_PERCENTS = (5, 100)
#: The zoom factor of one notch by default.
WHEEL_STEP = 1 + WHEEL_PERCENT / 100

#: Half the side of the pick box, in logical pixels, by default (AutoCAD's
#: PICKBOX is 3), and its bounds: Options > Selection's Pickbox size.
PICK_PIXELS = 4
PICKBOXES = (1, 20)

#: How far the mouse must move, in logical pixels, before a press becomes a
#: window instead of a click.
DRAG_PIXELS = 4
#: How far apart, in logical pixels, a lasso's corners are taken.
LASSO_STEP = 6
#: The lasso's kinds in the order Space turns them, as AutoCAD's.
LASSO_KINDS = ("window", "crossing", "fence")

#: Selected entities and the window rectangle (OpenCADStudio's blue).
SELECTED = QColor(30, 144, 255)
#: The crossing rectangle.
CROSSING = QColor(60, 200, 90)
#: How opaque the window and crossing fills are, 0 to 255.
FILL_ALPHA = 40
#: Over this many entities, the core paints their outlines all at once. For
#: fewer, laying an image of the whole view costs more than their strokes.
MANY_OUTLINES = 200

#: Half the side of the snap aperture, in logical pixels (AutoCAD's
#: APERTURE is 10).
SNAP_PIXELS = 10
#: Half the size of a snap marker, in logical pixels.
MARKER_PIXELS = 6
#: No tracking: object snap tracking, Extension and Parallel all off.
_NO_TRACKING = (False, False, False)
#: How long the cursor rests on a snap point before object snap tracking
#: acquires it, in milliseconds (milestone 02.16).
ACQUIRE_MS = 400
#: Half the size of an acquired point's plus sign, in logical pixels.
ACQUIRED_PIXELS = 4
#: A tiled viewport's frame (ADR 0052 D4, mockup C): the current one's in
#: the selection blue of a dark and of a light theme, the others' grey.
FRAME_DARK: RGBA = (10, 155, 224, 255)
FRAME_LIGHT: RGBA = (11, 111, 166, 255)
FRAME_IDLE: RGBA = (74, 85, 96, 255)
#: How wide the border of the viewport entered is drawn (ADR 0072 D4).
ENTERED_WIDTH = 3.0
#: The most pixels, wide or high, of the picture of a view being placed.
MOST_PICTURE = 900
#: Half the side of a grip, in logical pixels (AutoCAD's GRIPSIZE is 5).
GRIP_PIXELS = 5
#: The hot grip, the one being edited (AutoCAD's red).
HOT = QColor(230, 40, 40)

#: Snap markers and their names (AutoCAD's AutoSnap color).
MARKER = QColor(255, 200, 0)
#: The marker's half size and the aperture's half side, smallest and
#: largest, in logical pixels (AutoCAD's APERTURE takes 1 to 50).
MARKER_SIZES = (1, 20)
APERTURES = (1, 50)
#: Where AutoSnap's tooltip goes from the crosshair, below and to the right,
#: and the room round its text, in logical pixels.
TOOLTIP_OFFSET = (16.0, 20.0)
TOOLTIP_PADDING = 3.0


@dataclass(frozen=True)
class AutoSnap:
    """How object snaps show, as AutoCAD's Drafting options (milestone
    02.16): the marker, the magnet that locks the crosshair on the snap
    point, the tooltip naming it (AUTOSNAP's 1, 4 and 2), the aperture box
    (APBOX), the marker's half size and the aperture's half side (APERTURE),
    in logical pixels. The user's, not the drawing's."""

    marker: bool = True
    magnet: bool = True
    tooltip: bool = True
    aperture_box: bool = False
    marker_size: int = MARKER_PIXELS
    aperture: int = SNAP_PIXELS


#: Forces viewports to present with the GPU on this backend (``opengl``,
#: ``vulkan``), skipping the choice at start (ADR 0034 D5): for tests and
#: developers. X11 only for now.
GPU_VIEWPORT_ENV = "ARQ_GPU_VIEWPORT"
#: The longest a viewport shown again waits for X11 to expose its window
#: before it paints without that, in milliseconds.
EXPOSE_WAIT_MS = 100

_log = logging.getLogger(__name__)


def snap_name(kind: str) -> str:
    """A snap's name in the interface language."""
    names = {
        "END": tr("Endpoint"),
        "MID": tr("Midpoint"),
        "CEN": tr("Center"),
        "GCE": tr("Geometric Center"),
        "NOD": tr("Node"),
        "QUA": tr("Quadrant"),
        "INT": tr("Intersection"),
        "EXT": tr("Extension"),
        "INS": tr("Insertion"),
        "PER": tr("Perpendicular"),
        "TAN": tr("Tangent"),
        "NEA": tr("Nearest"),
        "APP": tr("Apparent Intersection"),
        "PAR": tr("Parallel"),
        "POLAR": tr("Polar"),
        "RELPOLAR": tr("Relative Polar"),
    }
    return names.get(kind, kind)


def tracking_label(tracked: Tracked, units: CadUnits) -> str:
    """Object snap tracking's tooltip, as AutoCAD's: each path's snap, its
    distance from where it starts and its angle, ``Endpoint: 12.5000 <
    0°``; at a crossing of two paths, their angles alone. In the drawing's
    units with its precision (ADR 0053 D4): a relative polar angle is a
    size, the rest are directions."""
    degrees = units.angle_type == "decimal_degrees"
    parts = []
    for kind, distance, angle in tracked.labels:
        shown = "" if distance is None else units.length_text(distance) + " "
        written = units.angle_text(math.radians(angle), direction=kind != "RELPOLAR")
        parts.append(f"{snap_name(kind)}: {shown}< {written}{'°' if degrees else ''}")
    return ", ".join(parts)


#: The help popup's key of each button of the navigation bar (ADR 0067).
NAVIGATION_HELP = {
    "home": "navigation:home",
    "pan": "PAN",
    "zoom": "RTZOOM",
    "orbit": "3DORBIT",
}
#: Seconds within which a keyboard context-menu event follows the Shift+F10
#: that already asked for the menu.
MENU_KEY_ECHO = 0.5

#: Model space's background, the core's default (``CadView.background``).
MODEL_SPACE_BACKGROUND = (33, 40, 48)

#: The block editor's background, so it is never mistaken for the drawing:
#: a mid grey, as AutoCAD's and progeCAD's, the same in both themes; ACI 7
#: stays white on it (maintainer, 2026-10-25). The default of Options >
#: Display > Block editor.
BLOCK_EDITOR_BACKGROUND = (96, 96, 96)


class _SpaceSearch(NamedTuple):
    """Where the cursor's snap search was in a 3D view: the physical pixel,
    the aperture there in pixels, the modes."""

    x: float
    y: float
    reach: float
    modes: list[str]


class _PlanSearch(NamedTuple):
    """Where the cursor's snap search was in the plan: the world point, the
    aperture in world units, the modes, the last point."""

    world: Point
    aperture: float
    modes: list[str]
    base: Point | None


#: A search to make again for every snap, when Tab asks.
type _EverySnap = _SpaceSearch | _PlanSearch


class SpatialSnap(NamedTuple):
    """Exact XYZ capture and its projected marker position, exclusively for ID."""

    kind: str
    point: tuple[float, float, float]
    screen: Point


class Viewport(QWidget):
    """Shows one document; also the :class:`~arqstudiocad.commands.ViewControl`
    the ZOOM command acts on."""

    #: World coordinates under the cursor, for the status bar.
    cursor_moved = Signal(float, float)
    #: Entities to add to the selection (a click, a window, a crossing).
    select_requested = Signal(object)
    crossing_requested = Signal(object, object)
    #: Entities to remove from the selection (Shift+click or Shift+window).
    deselect_requested = Signal(object)
    #: Entities a crossing lasso selected, and its world corners, which
    #: STRETCH reads as a crossing polygon.
    polygon_requested = Signal(object, object)
    #: A lasso that crossed itself selects nothing; the user is told.
    lasso_refused = Signal()
    #: Esc: the running command should be cancelled and the selection
    #: emptied, as Esc does on the command line.
    escape_pressed = Signal()
    #: A snapped world point: XY normally, XYZ for ID's spatial prompt.
    point_picked = Signal(object)
    #: An object picked at an entity prompt: ``(entity_id, (x, y), shift)``,
    #: the world point clicked and whether Shift was held.
    entity_picked = Signal(object)
    #: A crossing rectangle at a multiple-entity prompt (TRIM, EXTEND):
    #: ``(first, opposite)`` world corners, whether Shift was held, and
    #: whether it is a crossing (always, from the mouse).
    entity_path_picked = Signal(object, bool, bool)
    #: A key typed in the viewport, for the command line (a ``QKeyEvent``).
    key_typed = Signal(object)
    #: Pointer input's answer, the text the command line is given as if
    #: typed there (ADR 0062 D4).
    #: The Down arrow, with options at the prompt beside the cursor: where
    #: their menu opens, in the screen's pixels.
    options_requested = Signal(QPoint)
    point_typed = Signal(str)
    #: A grip was clicked (a ``CadGrip``): it should be edited.
    grip_clicked = Signal(object)
    #: A table's grip was double-clicked (a ``CadGrip``): its column or its
    #: row should fit its texts (ADR 0069 D5).
    grip_double_clicked = Signal(object)
    #: A block dragged from the Blocks palette came over the drawing (its
    #: name): INSERT should start, so it follows the cursor (ADR 0025 D5).
    block_drag_entered = Signal(str)
    #: That drag ended: dropped (True), its point already picked, or left
    #: the drawing (False), so the INSERT it started should be cancelled.
    block_drag_ended = Signal(bool)
    #: That drag was dropped with no INSERT running yet (its clashes are
    #: asked about first): where, found as a click finds a point.
    block_dropped = Signal(object)
    #: The selection was dragged out from one of its objects (ADR 0058
    #: D14): its ids, to drag onto a custom palette.
    selection_dragged = Signal(object)
    #: An entity was double-clicked with the left button (its id), with no
    #: point asked for: it should be edited.
    entity_double_clicked = Signal(int)
    #: A double click on a layout's sheet asks to enter this viewport of it,
    #: or with ``None`` to leave the one entered (ADR 0072 D4).
    space_requested = Signal(object)
    #: Zooming or panning through a viewport entered changed what it shows:
    #: the changes, already made, to be announced.
    seen_through = Signal(object)
    #: A viewport of the sheet was maximized, or restored; and the way back
    #: drawn over one clicked.
    maximized_changed = Signal()
    restore_requested = Signal()
    #: The view changed (its name, ``"top"`` for the plan; ADR 0030).
    view_changed = Signal(str)
    #: Redrawn: a view or a visual style kept in the drawing may have
    #: modified it (as AutoCAD), for the window to show.
    redrawn = Signal()
    #: A click at a point prompt in a view that sees the XY plane edge on:
    #: the point must be typed (ADR 0030 D4).
    point_refused = Signal()
    #: A right-click, the Menu key or Shift+F10 (ADR 0029 D1): where the
    #: context menu would open, a ``QPoint`` on the screen, and whether the
    #: keyboard asked (True) or the right button (False).
    context_requested = Signal(object, bool)
    #: A right-click with Shift or Ctrl held: the object snap menu, as
    #: AutoCAD's (milestone 02.16), where it opens on the screen.
    snap_menu_requested = Signal(object)
    #: The GPU presented its first frame since it was attached (ADR 0034 D5).
    gpu_presented = Signal()
    #: The GPU stopped drawing, and why; the viewport draws on the CPU.
    gpu_stopped = Signal(str)
    #: A shaded style is shown (ADR 0064 D2): whether the CPU shades faster
    #: than the card may be asked.
    shaded_shown = Signal()
    #: The navigation bar's Pan was clicked: PAN starts, or ends if it runs.
    pan_requested = Signal()
    #: The navigation bar's Orbit was clicked: 3DORBIT starts, or ends if it
    #: runs.
    orbit_requested = Signal()
    #: The navigation bar's Zoom was clicked: RTZOOM starts, or ends if it
    #: runs.
    zoom_requested = Signal()
    #: A viewport control was clicked (ADR 0050 D2): which menu of
    #: ``view_cube.MENUS``, and where it opens, in global coordinates.
    menu_requested = Signal(str, QPoint)
    #: A click in a tiled viewport not current (ADR 0052 D4): it asks to
    #: become current, and the click does nothing else.
    activate_requested = Signal()

    def __init__(
        self,
        document: CadDocument,
        parent: QWidget | None = None,
        drafting: Drafting | None = None,
        viewport: int | None = None,
        layout: int | None = None,
        paper: GivenPaper | None = None,
        plot_styles: Callable[[CadDocument, int], CadPlotStyles | None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.document = document
        self.drafting = drafting
        #: The drawing's tiled viewport shown (ADR 0052), or ``None``: its
        #: current one, whichever it is.
        self.viewport_id = viewport
        #: The layout whose sheet it shows instead of model space (ADR
        #: 0072), on ``paper`` when the drawing gives it none.
        self.layout_id = layout
        #: Whether it is in front: a sheet behind another tab follows the
        #: drawing's changes when it comes back.
        self._in_front = True
        self._behind = False
        #: Whether it is the current viewport, and whether it is framed,
        #: one of several (ADR 0052 D4).
        self._current = True
        self._framed = False
        #: Finds the plot style table a sheet is seen with, None for the
        #: drawing's own colors (ADR 0074 D4), and the one found last.
        self._plot_styles = plot_styles
        self._table = self._find_table()
        self.view = CadView(document, 1, 1, viewport, layout, paper, self._table)
        #: Behind the model seen through a viewport maximized, its tab's
        #: color; and whether one is (ADR 0072 D4).
        self._model_background = self.view.background
        self._maximized = False
        #: The picture of the view being placed, kept while it is.
        self._placed: tuple[object, QImage] | None = None
        if layout is not None:
            self.view.background = PAPER_COLOR
        self.view.set_linetype_glyphs(linetype_shape_glyphs(document))
        # The grid under the drawing, as the drawing's settings say (02.18).
        self.view.grid_colors = grid_colors(self.view.background)
        #: This viewport's grid and snap, read again when they change.
        self._grid_snap = self._read_grid_snap()
        # LWDEFAULT in millimetres and the display scale, the user's
        # (Options, ADR 0047 D2), for when the drawing shows lineweights.
        self._lineweights = (LINEWEIGHT_DEFAULT_MM, 1.0)
        self._image: QImage | None = None
        self._pixels: bytes = b""  # keeps the image's memory alive
        self._dirty = True
        # The outlines of many entities as last painted, by whether they are
        # being dragged: what was asked, the image and its bytes.
        self._outlines_kept: dict[bool, tuple[object, QImage, bytes]] = {}
        # It draws again when the drawing shows them, so what a redraw
        # touches is there before.
        self.show_lineweights()
        # Show what the drawing keeps (ADR 0030 D2), or all of it, at
        # whatever size the widget ends up, until the user zooms or pans (a
        # new tab starts tiny, then grows).
        self._auto_fit = True
        # What was just announced of a zoom through a viewport: shown here
        # already.
        self._told: CadChangeSet | None = None
        self._drag: QPointF | None = None
        # Selection: what the session says is selected, what the cursor
        # rests on, and where a left-button press started.
        self._selected: tuple[int, ...] = ()
        self._hover: int | None = None
        self._press: QPointF | None = None
        self._band: QPointF | None = None  # the other corner while dragging a window
        # A press on a selected object: dragged on, the selection is,
        # while something can take it (a custom palette open).
        self._drag_from: QPointF | None = None
        self.can_drag_selection: Callable[[], bool] = lambda: False
        # A point prompt: whether one is open, its last point, and where a
        # click would put the point now (snapped or ORTHO) with its snap.
        self._spatial = False
        self._target3: tuple[float, float, float] | None = None
        self._snap3: SpatialSnap | None = None
        self._asking = False
        # Pointer input's fields at the point prompt (ADR 0062), made when
        # Dynamic Input is on, with the settings they were made with.
        self._pointer: PointerInput | None = None
        self._pointer_settings: DynamicInput | None = None
        # What the prompt takes from the point, and its angle's turn.
        self._measures: Measure = "point"
        self._angle_turn = 0.0
        # The cursor at the point prompt before the fields' locked values
        # held it: with ORTHO and tracking, and without them.
        self._free: Point | None = None
        self._free_cursor: Point | None = None
        self._picking_entity = False  # an entity prompt: a click picks one object
        self._multiple_entities = False
        # Objects are being selected for a command: the pick box alone.
        self._selecting = False
        # A command's Remove: what is selected is taken off instead.
        self._removing = False
        # The lasso (on unless Options turns it off): its corners while
        # the button is held, in logical pixels, and its kind; a rectangle
        # started by a click in empty space waits here for its other corner.
        self._lasso_on = True
        self._lasso: list[QPointF] = []
        self._lasso_kind = LASSO_KINDS[0]
        self._window_anchor: QPointF | None = None
        self._swallow_release = False
        self._pickbox = PICK_PIXELS
        # A multiple-entity prompt's crossing rectangle: its first corner
        # while the button is held, or kept after a click until the
        # opposite corner's click.
        self._entity_path: list[Point] = []
        self._fence_anchor: Point | None = None
        self._polygon_points: tuple[Point, ...] = ()
        self._polygon_outline = "crossing"
        self._path_shift = False
        #: When Shift+F10 last asked for the context menu (``time.monotonic``).
        self._menu_key_at = -MENU_KEY_ECHO
        # The right button held, and a menu it asked for while held: opened
        # when it is let go, as Windows' and AutoCAD's are, so the release
        # never lands on the menu's first item and runs it.
        self._right_down = False
        self._right_pending: tuple[QPoint, bool] | None = None
        self._base: Point | None = None
        self._target: Point | None = None
        self._snap: CadSnap | None = None
        #: The snap's point the cursor is taken to, while the snap is on
        #: and to the grid (F9, milestone 02.18), at a point prompt in plan:
        #: the crosshair is drawn there.
        self._snapped: Point | None = None
        # The snaps under the cursor, the first taken until Tab steps on:
        # those the cursor's search found first (``_quick``), all of them
        # once Tab asks, searched again as ``_every`` says, then spent.
        self._snaps: tuple[CadSnap, ...] | tuple[SpatialSnap, ...] = ()
        self._quick: tuple[CadSnap, ...] | tuple[SpatialSnap, ...] = ()
        self._every: _EverySnap | None = None
        self._snap_index = 0
        self._dragged: Drag | None = None  # what follows the cursor from the base
        # Object snap tracking (milestone 02.16): what is acquired, where
        # it takes the point now, and what the cursor rests on, acquired
        # once it has rested there ACQUIRE_MS.
        self._tracker = Tracker()
        self._tracked: Tracked | None = None
        self._pending: Acquired | None = None
        self._aimed_at: QPointF | None = None
        self._acquire_timer = QTimer(self)
        self._acquire_timer.setSingleShot(True)
        self._acquire_timer.setInterval(ACQUIRE_MS)
        self._acquire_timer.timeout.connect(self._acquire)
        # The command's last segment, from the base before to the base now,
        # which relative polar angles are measured from (milestone 02.17).
        self._previous_base: Point | None = None
        self._segment: tuple[Point, Point] | None = None
        # Grips of the selection, and the one being edited.
        self._grips: tuple[CadGrip, ...] = ()
        self._other_places: CadOtherPlaces | None = None
        self._hot: CadGrip | None = None
        # The view cube and the navigation bar (ADR 0050): whether each
        # shows, the control under the cursor, whether the left button pans
        # (PAN), and the controls as last drawn, for what they show.
        self._show_cube = True
        self._show_bar = True
        # The viewport controls top left and the world axes (ADR 0050 D1,
        # D2), the menu open from them, and the visual style chosen there.
        self._show_controls = True
        self._show_axes = True
        self._open_menu: str | None = None
        # As the drawing keeps it for this viewport, when one built.
        self._visual_style = self._kept_style()
        if layout is None:
            self.view.visual_style = self._visual_style
        self._control_hover: Target | None = None
        self._panning = False
        # 3DORBIT's orbit with the left button (ADR 0050 D7): whether it is
        # on, and where an orbit being dragged last was; a press on the
        # cube, which sets its view when let go, or orbits when dragged.
        self._orbiting = False
        self._orbit_at: QPointF | None = None
        # RTZOOM's zoom with the left button: whether it is on, and where
        # a zoom being dragged last was.
        self._zooming = False
        self._zoom_from: QPointF | None = None
        self._cube_press: tuple[QPointF, Hit] | None = None
        self._controls: tuple[State, Controls] | None = None
        # The animated change of view a click on the cube or Home starts
        # (ADR 0050 D3): where it turns from and to, when it began, and
        # the axis between opposite directions; off for scripted use.
        self.animate_turns = True
        self._turn: tuple[Vector, Vector, float, Vector] | None = None
        self._turn_timer = QTimer(self)
        self._turn_timer.setInterval(15)
        self._turn_timer.timeout.connect(self._turn_step)
        #: The cells of a table selected, and the one written (ADR 0069 D4).
        self.cells = TableCells(self, document, self.view)
        #: The hatch being made, shown before it is (ADR 0070 D4).
        self.hatching: HatchPreview | None = None
        #: The annotations pointed at, to be given a scale (ADR 0073 D4).
        self.pointed: Pointed | None = None
        #: Whether the pointer is being dragged over the cells of a table.
        self._cell_drag = False
        self.cells.pan = self._pan_pixels
        self.redrawn.connect(self.cells.moved)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        #: How the crosshair looks, and where it is (logical pixels; None
        #: while the cursor is away or the view is being panned).
        self._crosshair = Crosshair()
        #: The snap markers' color (Options > Display).
        self._marker = MARKER
        #: How snaps show (Options > Drafting).
        self._autosnap = AutoSnap()
        #: The tooltip's font measured, until the font changes.
        # How the tooltips look, by their size and transparency.
        self._looks: dict[tuple[int, int], TooltipLook] = {}
        # The command's prompt beside the cursor, and where it was drawn.
        self._prompt_tip: PromptTip | None = None
        self._prompt_box: tuple[float, float, float, float] | None = None
        #: One wheel notch's zoom factor, and whether forward zooms out
        #: (Options > User preferences > Zoom).
        self._wheel_step = WHEEL_STEP
        self._wheel_reversed = False
        self._cursor_at: QPointF | None = None
        self.setCursor(self._rest_cursor())
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMinimumSize(64, 64)
        # A block dragged from the palette over the drawing, by name.
        self._drop_name: str | None = None
        self.setAcceptDrops(True)
        # The GPU (ADR 0034): chosen by the main window (set_gpu), or forced
        # with GPU_VIEWPORT_ENV. The widget becomes a native window wgpu
        # presents to, and Qt never paints it.
        self._gpu_backend: str | None = None
        self._antialias = False
        self._gpu_adapter: tuple[int, str] | None = None
        self._gpu = False
        self._presented = False
        # Watches the native window the GPU presents to (_watch_surface).
        self._surface_watch: _SurfaceWatch | None = None
        # Let go when its native window went, to take the next one.
        self._reattach = False
        # Shown again, waiting for its window to be exposed (_await_expose).
        self._expose_wait = QTimer(self)
        self._expose_wait.setSingleShot(True)
        self._expose_wait.setInterval(EXPOSE_WAIT_MS)
        self._expose_wait.timeout.connect(self.update)
        self.set_gpu(_gpu_backend())

    # The view, for commands (ViewControl)

    def zoom_extents(self) -> bool:
        changed = self.view.zoom_extents()
        self._moved()
        return changed

    def home(self) -> None:
        """The home view (ADR 0050 D4): the SW isometric, all of it,
        turned to as the cube turns."""
        self.turn_to(PRESET_DIRECTIONS["swiso"])

    def turn_to(self, direction: tuple[float, float, float]) -> None:
        """Turns the view to ``direction`` (toward the viewer, any length),
        a preset's or any other, animated over about a third of a second
        unless :attr:`animate_turns` is off (ADR 0050 D3), then shows all
        of the model from there, kept in the drawing. A turn under way
        turns on from where it is."""
        if self.on_sheet:
            return
        end = unit(direction)
        start = self.view.view_direction
        self._turn_timer.stop()
        self._turn = None
        if not self.animate_turns or same(start, end):
            self._end_turn(end)
            return
        _, axes = self.view.world_axes
        screen_up = unit((-axes[0][1], -axes[1][1], -axes[2][1]))
        self._turn = (start, end, time.perf_counter(), screen_up)
        self._turn_timer.start()

    @property
    def turning(self) -> bool:
        """Whether an animated change of view is under way."""
        return self._turn is not None

    def _turn_step(self) -> None:
        if self._turn is None:
            self._turn_timer.stop()
            return
        start, end, began, about = self._turn
        s = (time.perf_counter() - began) / TURN_SECONDS
        if s >= 1:
            self._end_turn(end)
            return
        step = time.perf_counter()
        self.view.turn(turned(start, end, ease(s), about))
        if time.perf_counter() - step > SLOW_STEP:
            # Too large a drawing to animate: straight to the end.
            self._end_turn(end)
            return
        self._hover = self._target = self._snap = self._snapped = None
        self._redraw()

    def _end_turn(self, end: tuple[float, float, float]) -> None:
        self._turn_timer.stop()
        self._turn = None
        self.view.see_from(end)
        self._auto_fit = False
        self._hover = self._target = self._snap = self._snapped = None
        self.view_changed.emit(self.view.view)
        self._redraw()

    @property
    def panning(self) -> bool:
        """Whether the left button pans (PAN, ADR 0050 D4)."""
        return self._panning

    def set_panning(self, on: bool) -> None:
        """Pans with the left button, as AutoCAD's PAN, or stops."""
        if on == self._panning:
            return
        self._panning = on
        self._press = self._band = None
        self._drop_gesture()
        if self._drag is None:
            self.setCursor(self._rest_cursor())
        self.update()

    @property
    def zooming(self) -> bool:
        """Whether the left button zooms in real time (RTZOOM)."""
        return self._zooming

    def set_zooming(self, on: bool) -> None:
        """Zooms in real time with the left button, as AutoCAD's RTZOOM,
        or stops."""
        if on == self._zooming:
            return
        self._zooming = on
        self._press = self._band = None
        self._drop_gesture()
        self._zoom_from = None
        self._tell_moved()
        if self._drag is None:
            self.setCursor(self._rest_cursor())
        self.update()

    def _zoom_to(self, at: QPointF) -> None:
        """Zooms for the drag from where the zoom last was to ``at``, about
        the middle of the view, as AutoCAD's real-time zoom: up in, down
        out, half the view's height for twice or half the size."""
        if self._zoom_from is None:
            return
        rise = self._zoom_from.y() - at.y()
        self._zoom_from = at
        if rise:
            self.zoom(2.0 ** (rise / max(1.0, self.height() / 2)))

    @property
    def orbiting(self) -> bool:
        """Whether the left button orbits (3DORBIT, ADR 0050 D7)."""
        return self._orbiting

    def set_orbiting(self, on: bool) -> None:
        """Orbits with the left button, as AutoCAD's 3DORBIT, or stops,
        keeping where an orbit under way left the view."""
        if on == self._orbiting:
            return
        self._orbiting = on
        self._press = self._band = None
        self._drop_gesture()
        if self._orbit_at is not None:
            self._end_orbit()
        if self._drag is None:
            self.setCursor(self._rest_cursor())
        self.update()

    def _start_orbit(self, at: QPointF) -> None:
        """An orbit starts at ``at``: an animated turn stops where it is,
        the controls are not lit, the cursor is the Orbit sign alone."""
        self._turn_timer.stop()
        self._turn = None
        self._orbit_at = at
        self._control_hover = None
        self._hide_tips()
        self._set_hover(None)
        self._move_crosshair(None)
        self.setCursor(orbit_cursor(self.devicePixelRatioF()))
        self.update()

    def _orbit_to(self, at: QPointF) -> None:
        """Orbits for the drag from where the orbit last was to ``at``,
        about the screen's center, Z up (:func:`view_turn.orbited`)."""
        if self._orbit_at is None:
            return
        delta = at - self._orbit_at
        self._orbit_at = at
        if delta.isNull():
            return
        _, axes = self.view.world_axes
        screen_up = (-axes[0][1], -axes[1][1], -axes[2][1])
        self.view.turn(orbited(self.view.view_direction, screen_up, delta.x(), delta.y()))
        self._auto_fit = False
        self._hover = self._target = self._snap = self._snapped = None
        self._redraw()

    def _end_orbit(self) -> None:
        """An orbit ends: the view it left is kept in the drawing."""
        self._orbit_at = None
        self.view.keep_view()
        self.view_changed.emit(self.view.view)
        self.update()

    def show_navigation(
        self, cube: bool, bar: bool, controls: bool = True, axes: bool = True
    ) -> None:
        """Shows or hides the view cube, the navigation bar, the viewport
        controls and the world axes (ADR 0050 D1)."""
        if (cube, bar, controls, axes) == self.navigation_shown:
            return
        self._show_cube, self._show_bar = cube, bar
        self._show_controls, self._show_axes = controls, axes
        self._control_hover = None
        self.update()

    @property
    def navigation_shown(self) -> tuple[bool, bool, bool, bool]:
        """Whether the view cube, the navigation bar, the viewport controls
        and the world axes show."""
        return self._show_cube, self._show_bar, self._show_controls, self._show_axes

    @property
    def visual_style(self) -> str:
        """The visual style chosen in the viewport controls (ADR 0050 D2),
        one of ``viewport_menus.BUILT_STYLES``."""
        return self._visual_style

    def set_visual_style(self, style: str) -> None:
        """Shows ``style`` here and keeps it in the drawing, this
        viewport's, saved with it: not an edit, but the drawing is
        modified."""
        if style not in BUILT_STYLES:
            raise ValueError(f"visual style {style!r} is not built")
        if style != self._visual_style and not self.on_sheet:
            self._visual_style = style
            self.view.visual_style = style
            viewport = self._kept_viewport()
            if viewport is not None:
                self.document.set_visual_style_of(viewport, style)
            self._redraw()
            if self.shaded:
                self.shaded_shown.emit()

    @property
    def shaded(self) -> bool:
        """Whether a shaded style is shown (ADR 0057)."""
        return self._visual_style in SHADED_STYLES

    @property
    def shade_on_cpu(self) -> bool:
        """Whether the CPU paints the shaded styles while the GPU presents
        (ADR 0064 D1)."""
        return self.view.shade_on_cpu

    def set_shade_on_cpu(self, on: bool) -> None:
        """Lets the CPU paint the shaded styles while the GPU presents its
        image, or the GPU shade them itself."""
        if on != self.view.shade_on_cpu:
            self.view.set_shade_on_cpu(on)
            self._redraw()

    def _kept_viewport(self) -> int | None:
        """The drawing's tiled viewport this one shows; a sheet, none."""
        if self.on_sheet or self.viewport_id is not None:
            return self.viewport_id
        return self.document.current_viewport

    def _kept_style(self) -> str:
        """The visual style the drawing keeps for this viewport, when one
        built; else the default."""
        viewport = self._kept_viewport()
        kept = None if viewport is None else self.document.visual_style_of(viewport)
        return kept if kept in BUILT_STYLES else DEFAULT_STYLE

    def set_open_menu(self, menu: str | None) -> None:
        """Lights the bracket whose menu is open, or none."""
        if menu != self._open_menu:
            self._open_menu = menu
            self.update()

    def zoom(self, factor: float) -> None:
        """Zooms about the middle of the view, or of the viewport entered."""
        x, y = self.view.width / 2, self.view.height / 2
        edge = [point for path in self.view.entered_edge() for point in path]
        if edge:
            across, down = [p[0] for p in edge], [p[1] for p in edge]
            x, y = (min(across) + max(across)) / 2, (min(down) + max(down)) / 2
        self.view.zoom_at(x, y, factor)
        self._moved()

    def _moved(self) -> None:
        """After a zoom or a pan: the view stays where it was put. Through a
        viewport entered what changed is that one's view, an edit, announced
        when the button that drags it is let go."""
        self._auto_fit = False
        if self._drag is None and self._zoom_from is None:
            self._tell_moved()
        self._redraw()

    def _tell_moved(self) -> None:
        """Announces what zooming and panning through a viewport changed,
        already shown here."""
        changes = self.view.take_changes()
        if changes is not None:
            self._told = changes
            self.seen_through.emit(changes)
            self._told = None

    def follow_space(self) -> None:
        """Follows the drawing entering a viewport of the sheet, or leaving
        it (ADR 0072 D4): what was under the cursor is not any more."""
        self._tell_moved()
        was = self.view.entered
        self.view.follow_entered()
        if self.view.entered != was:
            self._leave_space()
        self._follow_maximized()

    def _leave_space(self) -> None:
        self._press = self._band = None
        self._drop_gesture()
        self._hover = self._target = self._snap = self._snapped = None
        self.cells.leave()
        self.update()

    @property
    def maximized(self) -> bool:
        """Whether a viewport of the sheet takes the whole view (VPMAX)."""
        return self._maximized

    def maximize(self) -> bool:
        """Has the viewport entered take the whole view, until it is left
        (ADR 0072 D4): nothing of the drawing changes."""
        self._tell_moved()
        if self.view.maximize():
            self._leave_space()
        self._follow_maximized()
        return self._maximized

    def _follow_maximized(self) -> None:
        """Draws the model as its tab does while a viewport is maximized, and
        on the paper otherwise."""
        on = self.view.maximized is not None
        if on != self._maximized:
            self._maximized = on
            self.set_background(self._model_background if on else PAPER_COLOR)
            self._redraw()
            self.maximized_changed.emit()

    def _asks_space(self, position: QPointF, picked: int | None) -> bool:
        """Whether a double click there enters a viewport of the sheet or
        leaves the one entered (ADR 0072 D4), and asks for it: inside the
        one entered, and on what is drawn on the paper, it does not."""
        if not self.on_sheet or self.layout_id is None:
            return False
        x, y = self._physical(position)
        found = self.view.window_at(x, y)
        if self.view.entered is not None:
            if self.view.shows_at(x, y):
                return False
        else:
            windows = {v.id for v in self.document.layout_viewports(self.layout_id)}
            windows.update(edge for _, edge in self.document.clipped_viewports())
            if found is None or (picked is not None and picked not in windows):
                return False
        self._press = self._band = None
        self._drop_gesture()
        self.space_requested.emit(found)
        return True

    @property
    def view_name(self) -> str:
        """Which way the model is seen: ``"top"`` (the plan), ``"swiso"``..."""
        return self.view.view

    @property
    def in_plan(self) -> bool:
        """Whether the model is seen in plan, where snaps, ORTHO and grips
        work."""
        return self.view.view == "top"

    def set_view(self, name: str) -> None:
        """Sees the model from view ``name`` (ADR 0030), all of it, at
        once: the commands' change of view."""
        self._turn_timer.stop()
        self._turn = None
        if name == self.view.view or self.on_sheet:
            return
        self.view.view = name
        self._auto_fit = False
        self._hover = self._target = self._snap = self._snapped = None
        self.view_changed.emit(name)
        self._redraw()

    def frame(self) -> tuple[tuple[float, float, float], tuple[float, float], float, float]:
        """What is shown, as a named view keeps it (ADR 0051): the
        direction, the middle on the view's plane, the height and width."""
        return self.view.frame()

    def show_frame(
        self, frame: tuple[tuple[float, float, float], tuple[float, float], float, float]
    ) -> None:
        """Shows again what :meth:`frame` said."""
        self._turn_timer.stop()
        self._turn = None
        self.view.show_frame(*frame)
        self._auto_fit = False
        self._hover = self._target = self._snap = self._snapped = None
        self.view_changed.emit(self.view.view)
        self._redraw()

    def seen_point(self, point: Point) -> Point:
        """Where a point of the XY plane is on the view's plane."""
        return self.view.to_world(*self.view.plane_to_screen(*point))

    def picture(self, corner: Point, opposite: Point) -> tuple[int, int, bytes] | None:
        """What is drawn in a rectangle of the XY plane, on paper: a view
        being placed on a sheet shows it (ADR 0072 D4). The view is left as
        it was."""
        (x0, y0), (x1, y1) = corner, opposite
        seen = [self.seen_point(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        left, right = min(u for u, _ in seen), max(u for u, _ in seen)
        low, high = min(v for _, v in seen), max(v for _, v in seen)
        if left >= right or low >= high or self.on_sheet:
            return None
        before, background, grid = self.view.frame(), self.view.background, self.view.grid_colors
        ratio = self.devicePixelRatioF()
        try:
            middle = ((left + right) / 2, (low + high) / 2)
            self.view.show_frame(before[0], middle, high - low, right - left)
            self.view.background, self.view.grid_colors = PAPER_COLOR, None
            pixels = self.view.render(ratio)
            a, b = self.view.to_screen(left, high), self.view.to_screen(right, low)
        finally:
            self.view.show_frame(*before)
            self.view.background, self.view.grid_colors = background, grid
        width, height = self.view.width, self.view.height
        image = QImage(
            pixels, width, height, 4 * width, QImage.Format.Format_RGBA8888_Premultiplied
        ).copy(QRect(round(a[0]), round(a[1]), round(b[0] - a[0]), round(b[1] - a[1])))
        if image.isNull():
            return None
        if max(image.width(), image.height()) > MOST_PICTURE:
            image = image.scaled(
                MOST_PICTURE,
                MOST_PICTURE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ).convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        return image.width(), image.height(), bytes(image.constBits())

    def placed_picture(self, picture: tuple[int, int, bytes]) -> QImage:
        """The picture of the view being placed, made once."""
        if self._placed is None or self._placed[0] is not picture:
            self._placed = (picture, as_picture(picture))
        return self._placed[1]

    def see_named(self, name: str) -> bool:
        """Shows the drawing's named view ``name`` at once (ADR 0051), all
        it kept in sight, and keeps it; whether there was one to show."""
        self._turn_timer.stop()
        self._turn = None
        if self.on_sheet or not self.view.see_named(name):
            return False
        self._auto_fit = False
        self._hover = self._target = self._snap = self._snapped = None
        self.view_changed.emit(self.view.view)
        self._redraw()
        return True

    @property
    def named_view(self) -> str | None:
        """The named view shown now, if any (ADR 0051)."""
        return self.view.named_view

    # A layout's sheet (ADR 0072)

    @property
    def on_sheet(self) -> bool:
        """Whether it shows a layout's sheet, seen from above and no other
        way."""
        return self.layout_id is not None

    def set_desk(self, background: tuple[int, int, int], paper: bool, margins: bool) -> None:
        """How the sheet is laid on the screen: the color around the paper,
        and whether the paper's edge and its printable area show."""
        self.view.set_desk(background, PAPER_COLOR, paper, margins)
        self._redraw()

    def _find_table(self) -> CadPlotStyles | None:
        if self.layout_id is None or self._plot_styles is None:
            return None
        return self._plot_styles(self.document, self.layout_id)

    def follow_plot_styles(self) -> None:
        """Follows a change of the user's plot style tables themselves; the
        drawing's, :meth:`apply` follows."""
        if not self.on_sheet or self._behind or self._find_table() == self._table:
            return
        self._behind = True
        self.set_in_front(self._in_front)

    def set_in_front(self, on: bool) -> None:
        """Whether its tab is in front. Behind, a sheet leaves the changes of
        the drawing for when it comes back: each one costs the scenes of all
        its viewports."""
        self._in_front = on
        if on and self._behind:
            self._behind = False
            self._table = self._find_table()
            self.view.rebuild(self._table)
            self.view.set_linetype_glyphs(linetype_shape_glyphs(self.document))
            self._hover = None
            self._redraw()

    def _sheet_words(self, out: Overlay, color: RGBA) -> None:
        """What a viewport of the sheet cannot show is said inside it."""
        ratio = self.devicePixelRatioF()
        for _, (left, top, right, bottom), why in self.view.sheet_windows():
            if why == "perspective" and right - left > 40 and bottom - top > 20:
                at = (left / ratio + 8.0, top / ratio + 18.0)
                out.labels.append(Label(at, tr("In perspective: not drawn yet"), color))

    def apply(self, changes: CadChangeSet) -> None:
        """Follows a change of the document."""
        if not self._in_front:
            self._behind = True
            return
        changed = False
        if changes is not self._told:
            self._table = self._find_table()
            changed = self.view.update(changes, self._table)
        self._follow_maximized()
        if (
            changes.document_changed
            or changes.layers_created
            or changes.layers_modified
            or changes.layers_deleted
        ):
            changed = self.view.set_linetype_glyphs(linetype_shape_glyphs(self.document)) or changed
        if changed:
            self._redraw()
        if self._hover is not None and self._hover in changes.deleted:
            self._hover = None
            self.update()
        self.cells.follow()

    # Selection

    @property
    def selected(self) -> tuple[int, ...]:
        """What the viewport shows as selected."""
        return self._selected

    @property
    def hovered(self) -> int | None:
        """The entity under the cursor, highlighted."""
        return self._hover

    @property
    def target(self) -> Point | None:
        """Where a click would put the point, at a point prompt."""
        return self._target

    @property
    def snap(self) -> CadSnap | SpatialSnap | None:
        """The object snap under the cursor, at a point prompt."""
        return self._snap3 if self._spatial else self._snap

    @property
    def snap_key(self) -> str | None:
        """The key of the object snap under the cursor on the XY plane
        (``"END"``), or None: what an associative dimension's point
        follows (ADR 0059 D4)."""
        return None if self._spatial or self._snap is None else self._snap.kind

    @property
    def preview(self) -> QTransform | None:
        """How the dragged entities are drawn now, in physical pixels: the
        transform the point under the cursor would apply to them."""
        if self._dragged is None or self._base is None or self._target is None:
            return None
        if self._dragged.kind in (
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
        ):
            return None  # drawn from candidate geometry, not a rigid transform
        (bx, by), (tx, ty) = self._base, self._target
        world = _world_transform(
            self._dragged.kind, (0.0, 0.0), (tx - bx, ty - by), self._dragged.reference
        )
        if world is None:
            return None
        # From the screen to the XY plane about the base point, the drag
        # there, and back: in plan only a scale, a flip and a shift; in a
        # view, its projection. About the base, survey coordinates stay
        # small.
        plane = self._plane_transform(self._base)
        to_plane, invertible = plane.inverted()
        return to_plane * world * plane if invertible else None

    def ask_point(
        self,
        base: Point | None,
        drag: Drag | None = None,
        *,
        polygon: tuple[Point, ...] = (),
        spatial: bool = False,
        outline: str = "crossing",
        measures: Measure = "point",
        angle_turn: float = 0.0,
    ) -> None:
        """A command asks for a point, from ``base`` if it has one; ``drag``
        follows the cursor from it. ``measures`` and ``angle_turn``: what it
        takes from the point (:class:`~arqstudiocad.events.CommandPrompt`)."""
        self.end_point()
        if base is not None and not spatial:
            if self._previous_base is not None and base != self._previous_base:
                self._segment = (self._previous_base, base)
            self._previous_base = base
        self._asking, self._base, self._dragged = True, base, drag
        self._spatial = spatial
        self._polygon_points = polygon
        self._polygon_outline = outline
        self._target = self._snap = self._snapped = None
        self._snaps = self._quick = ()
        self._snap_index, self._every = 0, None
        self._pointer = None
        self._measures, self._angle_turn = measures, angle_turn
        self._free = self._free_cursor = None
        self._set_hover(None)
        self.update()

    @property
    def pointer_input(self) -> PointerInput | None:
        """Dynamic Input's fields, while a point prompt takes them: on, a 2D
        prompt, the plan seen (3D views are left for later, ADR 0062);
        dimensional input's where there is a rubber band, else pointer
        input's, if that part is on. Made again, empty, when the settings
        changed and nothing is typed."""
        settings = self.drafting.dynamic_input if self.drafting is not None else None
        if not (self._asking and not self._spatial and self.in_plan) or settings is None:
            return None
        if not settings.on:
            self._pointer = None
            return None
        pointer = self._pointer
        if pointer is None or (settings != self._pointer_settings and not pointer.typing):
            pointer = PointerInput(
                settings,
                first=self._base is None,
                band=self._dragged is None or self._dragged.band,
                measures=self._measures,
                turn=self._angle_turn,
            )
            self._pointer = pointer if pointer.dimension or settings.pointer else None
            self._pointer_settings = settings
        return self._pointer

    def _pointer_live(self, pointer: PointerInput) -> tuple[str, ...]:
        """The cursor's values as the fields show them."""
        at, units = self._pointer_at(), self.document.units
        return live_values(pointer, at, self._base, units, self._free_cursor)

    def _pointer_at(self) -> Point:
        """The point the fields measure, before their locked values hold
        it; the last one, or the origin, with none under the cursor."""
        return self._free if self._free is not None else (self._base or (0.0, 0.0))

    def _pointer_changed(self) -> None:
        """A field typed or locked: the cursor held by it at once."""
        if self._aimed_at is not None and self._free is not None:
            self._aim(self._aimed_at)
        self.update()

    def _band_of(self, pointer: PointerInput, to: QPointF, color: RGBA) -> Band | None:
        """The rubber band dimensional input's fields go on."""
        if not pointer.dimension or self._base is None or self._target is None:
            return None
        base = self.screen_point(self._base)
        dx, dy = self._target[0] - self._base[0], self._target[1] - self._base[1]
        sweep = angle_sweep(pointer, math.atan2(dy, dx), self.document.units)
        return Band((base.x(), base.y()), (to.x(), to.y()), sweep, color)

    def show_prompt(self, tip: PromptTip | None) -> None:
        """The running command's prompt, shown beside the cursor while
        Dynamic Input shows prompts; None, no command asks here."""
        if tip != self._prompt_tip:
            self._prompt_tip = tip
            self.update()

    @property
    def prompt_tip(self) -> PromptTip | None:
        """The prompt beside the cursor, while Dynamic Input shows it."""
        if self.drafting is None or not self.drafting.dynamic_input.prompts:
            return None
        return self._prompt_tip

    def _options_point(self) -> QPoint:
        """Where the prompt's options open: under it, else at the cursor."""
        if self._prompt_box is not None:
            x, y, _, height = self._prompt_box
            return self.mapToGlobal(QPoint(round(x), round(y + height)))
        return self.menu_point()

    def _type_pointer(self, event: QKeyEvent) -> bool:
        """A key for pointer input's fields (ADR 0062 D2): typed into them,
        Enter or Space answering with them, Backspace editing them. False
        when they do not take it: the command line does, as before."""
        pointer = self.pointer_input
        if pointer is None:
            return False
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if not pointer.typing:
                return False
            # The prompt that follows, or this one asked again for a wrong
            # answer, starts the fields empty (ask_point).
            at, units = self._pointer_at(), self.document.units
            live = exact_values(pointer, at, self._base, units, self._free_cursor)
            self.point_typed.emit(pointer.answer(live))
            return True
        if key == Qt.Key.Key_Backspace:
            taken = pointer.backspace()
        elif event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
        ):
            return False
        else:
            taken = pointer.type(event.text())
        if taken:
            self._pointer_changed()
        return taken

    def end_point(self) -> None:
        """No point, nor object, is asked for any more."""
        had_fence = (
            bool(self._entity_path) or self._fence_anchor is not None or bool(self._polygon_points)
        )
        self._polygon_points = ()
        self._polygon_outline = "crossing"
        self._removing = False
        self._spatial, self._target3, self._snap3 = False, None, None
        self._picking_entity = False
        self._multiple_entities = False
        self._show_selecting(False)
        self._entity_path = []
        self._fence_anchor = None
        self._press = self._band = None
        self._drop_gesture()
        self._acquire_timer.stop()
        self._pending = self._tracked = None
        if self.drafting is not None:
            self.drafting.polar_toward = None
        self._snaps = self._quick = ()
        self._snap_index, self._every = 0, None
        self._pointer = None
        if self._asking:
            self._asking, self._base, self._target, self._snap = False, None, None, None
            self._snapped = None
            self.update()
        elif had_fence:
            self.update()

    def ask_entity(self, *, multiple: bool = False) -> None:
        """A command asks for one object: a click picks the one under the
        cursor. Multiple prompts also accept fences starting in empty space."""
        self.end_point()
        self._picking_entity = True
        self._multiple_entities = multiple
        self._show_selecting(True)

    def ask_selection(self, *, remove: bool = False) -> None:
        """A command asks to select objects: the cursor is the pick box
        alone, as AutoCAD's, until the prompt ends; with ``remove``, what
        is selected is removed from the selection."""
        self.end_point()
        self._removing = remove
        self._show_selecting(True)

    @property
    def selecting(self) -> bool:
        """Whether a command is selecting objects: the cursor is the pick
        box alone."""
        return self._selecting

    def _show_selecting(self, on: bool) -> None:
        if on != self._selecting:
            self._selecting = on
            if self._drag is None:
                self.setCursor(self._rest_cursor())
            self.update()

    @property
    def lasso(self) -> bool:
        """Whether pressing in empty space and dragging draws a lasso
        (Options > Selection), else a rectangle."""
        return self._lasso_on

    def set_lasso(self, on: bool) -> None:
        self._lasso_on = on

    @property
    def removing(self) -> bool:
        """Whether a command's Remove is on: selecting removes."""
        return self._removing

    def set_removing(self, on: bool) -> None:
        self._removing = on

    def _drop_gesture(self) -> None:
        """Forgets a lasso being drawn and a rectangle's first corner."""
        had = bool(self._lasso) or self._window_anchor is not None
        self._lasso = []
        self._window_anchor = None
        self._swallow_release = False
        if had:
            self.update()

    @property
    def pickbox(self) -> int:
        """Half the side of the pick box, in logical pixels (PICKBOX)."""
        return self._pickbox

    def set_pickbox(self, pixels: int) -> None:
        """The pick box's half side: how it is drawn and how far from the
        cursor a click picks."""
        if pixels != self._pickbox:
            self._pickbox = pixels
            self.update()

    @property
    def grips(self) -> tuple[CadGrip, ...]:
        """The grips shown."""
        return self._grips

    @property
    def hot(self) -> CadGrip | None:
        """The grip being edited, drawn red."""
        return self._hot

    def show_grips(self, grips: tuple[CadGrip, ...], hot: CadGrip | None = None) -> None:
        """Shows these grips, ``hot`` the one being edited."""
        if (grips, hot) != (self._grips, self._hot):
            self._grips, self._hot = grips, hot
            self.update()

    def show_other_places(self, places: CadOtherPlaces | None) -> None:
        """Shows, dashed, what the selection draws at its other scales (ADR
        0073 D6)."""
        if places is not self._other_places:
            self._other_places = places
            self.update()

    def grip_at(self, position: QPointF) -> CadGrip | None:
        """The grip under ``position`` (logical pixels), the closest."""
        ratio = self.devicePixelRatioF()
        best: tuple[float, CadGrip] | None = None
        for grip in self._shown_grips():
            x, y = self.view.to_screen(*grip.point)
            reach = float(GRIP_PIXELS)
            if _opens_scales(grip):
                y, reach = y + SCALES_DROP * ratio, SCALES_HALF
            d = max(abs(x / ratio - position.x()), abs(y / ratio - position.y()))
            if d <= reach and (best is None or d < best[0]):
                best = (d, grip)
        return None if best is None else best[1]

    def show_selection(self, entity_ids: tuple[int, ...]) -> None:
        """Shows these entities as selected (the session's selection)."""
        if entity_ids != self._selected:
            self._selected = entity_ids
            self.update()

    # Qt

    # Qt documents returning no engine for WA_PaintOnScreen; PySide6's stub
    # says the engine is never None.
    def paintEngine(self) -> QPaintEngine | None:  # type: ignore[override]  # noqa: N802
        # None, always: Qt must not paint over the GPU's window, and paints
        # the CPU's image through its backing store, never asking a widget
        # for an engine. QWidget's own only warns "Should no longer be
        # called", and on Windows, asked while WA_PaintOnScreen is being set
        # (_set_native, before the GPU attaches), drops that attribute.
        return None

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.PaletteChange):
            # The tooltips are measured and colored again.
            self._looks.clear()
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.LanguageChange,
            QEvent.Type.PaletteChange,
        ):
            # The cube's names and colors, drawn again.
            self._controls = None
            self.update()
        super().changeEvent(event)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._gpu_backend is not None and not self._gpu:
            self._attach_gpu()
        elif self._gpu and not event.spontaneous() and window_system() == "x11":
            self._await_expose()

    def _await_expose(self) -> None:
        """Shown again (its tab came back), the GPU's window is painted once.
        Qt paints it with the rest of the application's window, and X11,
        which keeps nothing of a hidden window, then exposes it and Qt
        paints it again: the same frame twice (measured 2026-12-22). The
        first is left out; if no expose comes, the timer paints."""
        self._expose_wait.start()

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.WinIdChange
            and self._reattach
            and self.isVisible()
            and self.internalWinId()
        ):
            # Its native window went (_surface_going) and a new one came
            # while shown: the widget moved to another window, and the GPU
            # presents into the new one. Not while closing or hidden, where
            # winId() would make a window for a widget going away; showEvent
            # attaches when it is shown again.
            self._attach_gpu()
        if isinstance(event, QKeyEvent) and self.cells.wants(event):
            # A selected cell's keys, before the shortcuts (Delete is
            # ERASE's) and the focus (Tab's) take them.
            if event.type() == QEvent.Type.ShortcutOverride:
                event.accept()
                return True
            if event.type() == QEvent.Type.KeyPress and self.cells.key(event):
                event.accept()
                return True
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
            and self.tab(-1 if event.key() == Qt.Key.Key_Backtab else 1)
        ):
            # Tab steps through pointer input's fields once something is
            # typed, else the snaps under the cursor; never the focus.
            event.accept()
            return True
        return super().event(event)

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:  # noqa: N802 (Qt API)
        # A letter made of several keys (an accent and its vowel) opens the
        # selected cell with it, as any other.
        if event.commitString():
            self.cells.open(event.commitString())
        event.accept()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        if self._gpu:
            if self._expose_wait.isActive():
                return  # the expose, about to come, paints it
            ratio = self.devicePixelRatioF()
            items, labels = to_core(self.overlay(), self.font(), ratio)
            try:
                # Not fresh: only the overlay changed, and a picture the CPU
                # painted (ADR 0064) is drawn again as it is.
                self.view.present(items, labels, ratio, self._dirty)
            except RuntimeError as error:
                self._gpu_failed(str(error))
                self.update()
                return
            self._dirty = False
            if not self._presented:
                self._presented = True
                self.gpu_presented.emit()
            return
        if self.testAttribute(Qt.WidgetAttribute.WA_PaintOnScreen):
            # The GPU's window, between letting go of it and taking the
            # next one (_surface_going): nothing to paint it with.
            return
        if self._dirty or self._image is None:
            self._render()
        painter = QPainter(self)
        if self._image is not None:
            painter.drawImage(0, 0, self._image)
        paint_overlay(painter, self.overlay())
        painter.end()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt API)
        ratio = self.devicePixelRatioF()
        self.view.resize(max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio)))
        # The window may have moved to a screen of another pixel ratio.
        self.show_lineweights()
        if self._auto_fit:
            self.view.zoom_kept()
        self._redraw()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt API)
        if not self._current:
            event.accept()
            return
        notches = event.angleDelta().y() / 120
        if notches:
            x, y = self._physical(event.position())
            if self._wheel_reversed:
                notches = -notches
            self.view.zoom_at(x, y, self._wheel_step**notches)
            self._moved()
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.RightButton:
            self._right_down = True
            self._right_pending = None
        if not self._current:
            # A click only makes it current, as AutoCAD's (ADR 0052 D4).
            if event.button() == Qt.MouseButton.LeftButton:
                self.activate_requested.emit()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._cell_drag = False  # its release may have gone elsewhere
            found = self.control_at(event.position())
            if found is not None:
                self._hide_tips()
                if found.target[0] in ("view", "look"):
                    # The cube: its view when let go here, an orbit if dragged.
                    self._cube_press = (event.position(), found)
                else:
                    self._activate(found)
                event.accept()
                return
            if self._orbiting:
                self._start_orbit(event.position())
                event.accept()
                return
            if self._zooming:
                self._zoom_from = event.position()
                self._control_hover = None
                self._hide_tips()
                self._set_hover(None)
                self._move_crosshair(None)
                event.accept()
                return
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._panning
        ):
            self._drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            # The hand alone while panning.
            self._move_crosshair(None)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            if self.pointed is not None:
                self.pointed.press(event.position())
                event.accept()
                return
            if self._asking:
                self._aim(event.position())
                if self._target is not None:
                    self.point_picked.emit(self._target3 if self._spatial else self._target)
                elif not self.in_plan:
                    self.point_refused.emit()
                event.accept()
                return
            if self._picking_entity:
                picked = self.pick_at(event.position())
                at = self.view.plane_point(*self._physical(event.position()))
                shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                if self._multiple_entities and self.in_plan and at is not None:
                    if self._fence_anchor is not None:
                        # The opposite corner: a crossing, as AutoCAD's.
                        anchor = self._fence_anchor
                        self._fence_anchor = None
                        self.update()
                        if at != anchor:
                            self.entity_path_picked.emit(
                                (anchor, at), self._path_shift or shift, True
                            )
                    elif picked is None:
                        self._press = event.position()
                        self._band = None
                        self._entity_path = [at]
                        self._path_shift = shift
                    else:
                        self.entity_picked.emit((picked, at, shift))
                elif picked is not None and at is not None:
                    self.entity_picked.emit((picked, at, shift))
                event.accept()
                return
            if self._window_anchor is not None:
                # The rectangle's other corner.
                first_corner = self._window_anchor
                self._window_anchor = None
                self._swallow_release = True
                self._finish_box(first_corner, event.position(), self._removes(event))
                self.update()
                event.accept()
                return
            grip = self.grip_at(event.position())
            if grip is not None:
                self.grip_clicked.emit(grip)
                event.accept()
                return
            self._press = event.position()
            self._band = None
            self._lasso = []
            picked = (
                self.pick_at(event.position())
                if self._selected and self.can_drag_selection()
                else None
            )
            self._drag_from = event.position() if picked in self._selected else None
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if not self._current:
            event.accept()
            return
        position = event.position()
        left = bool(event.buttons() & Qt.MouseButton.LeftButton)
        if self._orbit_at is not None:
            if left:
                self._orbit_to(position)
            return
        if self._zoom_from is not None:
            if left:
                self._zoom_to(position)
            return
        if self._cube_press is not None and left:
            start = self._cube_press[0]
            if _distance(position, start) > DRAG_PIXELS:
                self._cube_press = None
                self._start_orbit(start)
                self._orbit_to(position)
                return
        if (
            self._drag_from is not None
            and left
            and _distance(position, self._drag_from) > DRAG_PIXELS
        ):
            # Not a window: the selection itself is dragged.
            self._drag_from = self._press = self._band = None
            self._lasso = []
            self.update()
            self.selection_dragged.emit(self._selected)
            return
        if self._drag is None and self._over_control(position):
            return
        if self._drag is None:
            self._move_crosshair(position)
        if self._drag is not None and event.buttons() & self._pan_buttons():
            ratio = self.devicePixelRatioF()
            delta = position - self._drag
            self._drag = position
            self.view.pan(delta.x() * ratio, delta.y() * ratio)
            self._moved()
        elif self._cell_drag and left:
            self.cells.drag(position)
        elif self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if self._starts_cells(position, event):
                pass  # the cells of a table, not a window
            elif self._multiple_entities:
                if self._band is not None or _distance(position, self._press) > DRAG_PIXELS:
                    self._band = position
                    self.update()
            elif self._lasso:
                if _distance(position, self._lasso[-1]) >= LASSO_STEP:
                    self._lasso.append(position)
                    self.update()
            elif self._band is not None or _distance(position, self._press) > DRAG_PIXELS:
                if self._lasso_on and self.in_plan and self._band is None:
                    # A lasso, its kind by which way it set off.
                    self._lasso = [self._press, position]
                    left = position.x() < self._press.x()
                    self._lasso_kind = "crossing" if left else "window"
                else:
                    self._band = position
                self.update()
        elif self._asking:
            self._aim(position)
        else:
            self._set_hover(self.pick_at(position))
        self._follow_cursor(position)
        if self._fence_anchor is not None or self._window_anchor is not None:
            # The rectangle spans more than the crosshair's dirty region.
            self.update()

    def _starts_cells(self, position: QPointF, event: QMouseEvent) -> bool:
        """Whether the press, dragged to ``position``, selects cells of the
        table it was in (ADR 0069 D5)."""
        press = self._press
        if (
            press is None
            or self._band is not None
            or self._lasso
            or self._selecting
            or self._multiple_entities
            or event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            or _distance(position, press) <= DRAG_PIXELS
            or not self.cells.press(press, self.pick_at(press))
        ):
            return False
        self._press, self._cell_drag = None, True
        self.cells.drag(position)
        return True

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self._cell_drag:
            self._cell_drag = False
            self.cells.release()
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self._right_down = False
            pending, self._right_pending = self._right_pending, None
            if pending is not None:
                self._ask_menu(*pending)
            event.accept()
            return
        if not self._current:
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = None
        if event.button() == Qt.MouseButton.LeftButton and self._zoom_from is not None:
            self._zoom_from = None
            self._tell_moved()
            if not self._over_control(event.position()):
                self._move_crosshair(event.position())
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._orbit_at is not None:
            self._end_orbit()
            self.setCursor(self._rest_cursor())
            if not self._over_control(event.position()):
                self._move_crosshair(event.position())
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._cube_press is not None:
            found = self._cube_press[1]
            self._cube_press = None
            self._activate(found)
            event.accept()
            return
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._panning and self._drag is not None
        ):
            self._drag = None
            self._tell_moved()
            self.setCursor(self._rest_cursor())
            self._move_crosshair(event.position())
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._press is not None
            and self._multiple_entities
        ):
            first = self._entity_path[0] if self._entity_path else None
            dragged = self._band is not None
            self._press = self._band = None
            self._entity_path = []
            at = self.view.plane_point(*self._physical(event.position()))
            if first is not None and dragged and at is not None and at != first:
                shift = self._path_shift or bool(
                    event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                )
                self.entity_path_picked.emit((first, at), shift, True)
            elif first is not None and not dragged:
                # A click: the first corner, the opposite one clicked next.
                self._fence_anchor = first
            self.update()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._swallow_release:
            # The click that ended a rectangle.
            self._swallow_release = False
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._press is not None:
            remove = self._removes(event)
            press, band, lasso = self._press, self._band, self._lasso
            self._press = self._band = None
            self._lasso = []
            self.update()
            if len(lasso) >= 3:
                self._finish_lasso([*lasso, event.position()], remove)
            elif band is not None or lasso:
                self._finish_box(press, band or event.position(), remove)
            else:
                picked = self.pick_at(event.position())
                extend = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                if not self._selecting and self.cells.click(
                    event.position(), picked, self._pickbox, extend
                ):
                    pass  # for a table's cells
                elif picked is not None:
                    (self.deselect_requested if remove else self.select_requested).emit((picked,))
                else:
                    # A click in empty space: a rectangle's first corner.
                    self._window_anchor = press
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if not self._current:
            event.accept()
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            self.zoom_extents()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and (
            self._panning
            or self._orbiting
            or self._zooming
            or self.control_at(event.position()) is not None
        ):
            event.accept()  # a second click on a control, or panning, orbiting or zooming
            return
        if event.button() == Qt.MouseButton.LeftButton and self._hot is not None:
            # Its first click made it hot.
            grip = self.grip_at(event.position())
            if grip == self._hot and grip.kind == "TBL":
                self.grip_double_clicked.emit(grip)
                event.accept()
                return
        if event.button() == Qt.MouseButton.LeftButton and self.pointed is not None:
            # Two clicks, however quick.
            self.pointed.press(event.position())
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and not self._asking:
            picked = self.pick_at(event.position())
            if self._asks_space(event.position(), picked):
                pass  # into a viewport of the sheet, or out of it
            elif self.cells.double_click(event.position(), picked):
                pass  # open for writing
            elif picked is not None:
                self.entity_double_clicked.emit(picked)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 (Qt API)
        event.accept()
        if not self._current:
            return
        held = Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
        if event.reason() == QContextMenuEvent.Reason.Mouse:
            snaps = bool(event.modifiers() & held)
            if self._right_down:
                # X11 asks on the press: wait for the release.
                self._right_pending = (event.globalPos(), snaps)
            else:
                self._ask_menu(event.globalPos(), snaps)
        elif time.monotonic() - self._menu_key_at > MENU_KEY_ECHO:
            self.context_requested.emit(self.menu_point(), True)
        # Else Shift+F10, already asked for when it was pressed.

    def _ask_menu(self, at: QPoint, snaps: bool) -> None:
        """A right-click's menu: the object snaps' with Shift or Ctrl."""
        if snaps:
            self.snap_menu_requested.emit(at)
        else:
            self.context_requested.emit(at, False)

    def menu_point(self) -> QPoint:
        """Where a menu opened from the keyboard goes: at the cursor, or at
        the center when the cursor is outside (ADR 0029 D1)."""
        at = self.mapFromGlobal(QCursor.pos())
        if not self.rect().contains(at):
            at = self.rect().center()
        return self.mapToGlobal(at)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_F10 and event.modifiers() == Qt.KeyboardModifier.ShiftModifier:
            # Not every platform turns Shift+F10 into a context-menu event;
            # where one does, it is not asked for twice.
            self._menu_key_at = time.monotonic()
            self.context_requested.emit(self.menu_point(), True)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Space and self._lasso:
            # Space turns the lasso to its next kind, as AutoCAD's.
            at = LASSO_KINDS.index(self._lasso_kind)
            self._lasso_kind = LASSO_KINDS[(at + 1) % len(LASSO_KINDS)]
            self.update()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and self.pointed is not None:
            self.pointed.leave()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            self._pointer = None
            self._press = self._band = None
            self._drop_gesture()
            self.update()
            self.escape_pressed.emit()
            event.accept()
            return
        plain = event.modifiers() in (
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.KeypadModifier,  # macOS's arrows, always
        )
        tip = self.prompt_tip
        if event.key() == Qt.Key.Key_Down and plain and tip is not None and tip.options:
            self.options_requested.emit(self._options_point())
            event.accept()
            return
        if self._type_pointer(event):
            event.accept()
            return
        if event.text() or event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # A copy: Qt deletes the event when this handler returns.
            self.key_typed.emit(
                QKeyEvent(QEvent.Type.KeyPress, event.key(), event.modifiers(), event.text())
            )
            event.accept()
            return
        super().keyPressEvent(event)

    # Dropping a block from the palette (ADR 0025 D5)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (Qt API)
        found = dragged_block(event.mimeData())
        if found is None or found[0] != self.document.id:
            event.ignore()  # another drawing's block, or not a block
            return
        event.acceptProposedAction()
        self._drop_name = found[1]
        self.block_drag_entered.emit(found[1])
        self._follow_drop(event.position())

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # noqa: N802 (Qt API)
        if self._drop_name is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self._follow_drop(event.position())

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802 (Qt API)
        self._move_crosshair(None)
        if self._drop_name is not None:
            self._drop_name = None
            self.update()
            self.block_drag_ended.emit(False)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt API)
        if self._drop_name is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self._follow_drop(event.position())
        target = self._target if self._asking else None
        dropped = None
        if not self._asking:
            self._aim(event.position())
            dropped, self._target, self._snap = self._target, None, None
            self._snapped = None
        self._drop_name = None
        self.update()
        if target is not None:
            self.point_picked.emit(target)  # where INSERT puts the block
        elif dropped is not None:
            self.block_dropped.emit(dropped)
        self.block_drag_ended.emit(True)

    def _follow_drop(self, position: QPointF) -> None:
        """The dragged block follows the cursor, snapped, as at a click."""
        self._move_crosshair(position)
        if self._asking:
            self._aim(position)
        self._follow_cursor(position)
        self.update()

    def leaveEvent(self, event: object) -> None:  # noqa: N802 (Qt API)
        if self._control_hover is not None:
            self._control_hover = None
            self._hide_tips()
            self.update()
        self._acquire_timer.stop()
        self._pending = None
        self._set_hover(None)
        self._move_crosshair(None)
        if self.hatching is not None:
            self.hatching.aim(None)

    # The crosshair (ADR 0029 D6)

    @property
    def crosshair(self) -> Crosshair:
        """How the crosshair looks."""
        return self._crosshair

    def set_crosshair(self, style: Crosshair) -> None:
        if style != self._crosshair:
            self._crosshair = style
            if self._drag is None:
                self.setCursor(self._rest_cursor())
            self.update()

    @property
    def wheel(self) -> tuple[float, bool]:
        """One wheel notch's zoom factor, and whether it is reversed."""
        return self._wheel_step, self._wheel_reversed

    def set_wheel(self, percent: int, reverse: bool = False) -> None:
        """Each notch zooms by ``percent``; forward zooms in, or out when
        ``reversed`` (AutoCAD's ZOOMWHEEL 1)."""
        self._wheel_step = 1 + percent / 100
        self._wheel_reversed = reverse

    @property
    def marker_color(self) -> QColor:
        """The snap markers' color."""
        return self._marker

    def set_marker_color(self, color: str) -> None:
        """The snap markers in ``color`` (``#RRGGBB``), or AutoCAD's
        yellow when it is empty (maintainer, 2026-10-30)."""
        chosen = QColor(color) if color else QColor()
        marker = chosen if chosen.isValid() else MARKER
        if marker != self._marker:
            self._marker = marker
            self.update()

    @property
    def autosnap(self) -> AutoSnap:
        """How object snaps show."""
        return self._autosnap

    def set_autosnap(self, value: AutoSnap) -> None:
        """Object snaps shown as ``value`` says (Options > Drafting)."""
        if value != self._autosnap:
            self._autosnap = value
            self.update()

    def set_lineweights(self, default_mm: float, scale: float) -> None:
        """LWDEFAULT in millimetres and the display scale (1.0 is 100 %),
        the user's settings (ADR 0047 D2): used while the drawing shows its
        lineweights."""
        self._lineweights = (default_mm, scale)
        self.show_lineweights()

    def show_transparency(self, shown: bool) -> None:
        """Draws each entity at its transparency, or every one opaque
        (TRANSPARENCYDISPLAY, ADR 0048 D1); drawn again only when that
        changes."""
        if self.view.transparency != shown:
            self.view.transparency = shown
            self._redraw()

    def show_annotations(self) -> None:
        """Draws the model's annotations and linetypes for the drawing's
        current scale (ADR 0073 D5, D8); drawn again only when they are
        seen otherwise."""
        if self.document.is_open and self.view.show_annotations():
            self._redraw()

    def show_lineweights(self) -> None:
        """Draws lineweights as the drawing's LWDISPLAY says (ADR 0047 D1),
        at the user's settings and this screen's pixel ratio; drawn again
        only when that changes."""
        shown = None
        if self.document.is_open and self.document.lineweight_display:
            default_mm, scale = self._lineweights
            shown = (default_mm, scale, self.devicePixelRatioF())
        if self.view.lineweights != shown:
            self.view.lineweights = shown
            self._redraw()

    def set_background(self, rgb: tuple[int, int, int]) -> None:
        """The drawing's background, drawn again."""
        if tuple(self.view.background) != rgb:
            self.view.background = rgb
            self.view.grid_colors = grid_colors(rgb)
            self._redraw()

    def show_grid(self) -> None:
        """The drawing's grid and snap changed (02.18): the grid drawn
        again, the crosshair along the snap's axes."""
        if self.document.is_open:
            self._grid_snap = self._read_grid_snap()
        self._redraw()

    def _read_grid_snap(self) -> CadGridSnap:
        """This viewport's grid and snap (ADR 0052 D2); none on a sheet."""
        if self.on_sheet:
            return CadGridSnap()
        if self.viewport_id is None:
            return self.document.grid_snap
        return self.document.grid_snap_of(self.viewport_id)

    @property
    def current(self) -> bool:
        """Whether this is the drawing's current viewport (ADR 0052 D4)."""
        return self._current

    def set_tiled(self, current: bool, framed: bool) -> None:
        """Shows it as one of the drawing's tiled viewports: the current one
        with the controls, the cube and the bar, the others with their
        controls' words dimmed and nothing else; framed when there are
        several, the current one's frame lit (ADR 0052 D4)."""
        if (current, framed) == (self._current, self._framed):
            return
        self._current, self._framed = current, framed
        if not current:
            self.cells.leave()
            self._control_hover = None
            self._move_crosshair(None)
            self._set_hover(None)
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(self._rest_cursor())
        self._controls = None
        self.update()

    @property
    def crosshair_axes(self) -> tuple[float, float]:
        """The crosshair's two directions, in radians: the snap's turned
        axes or the isometric plane's, in plan; level and upright in other
        views (milestone 02.18)."""
        return snap_axes(self._grid_snap) if self.in_plan else PLAIN_AXES

    @property
    def cursor_at(self) -> QPointF | None:
        """Where the cursor is over the drawing, or None when it is away or
        the view is being panned."""
        return self._cursor_at

    @property
    def crosshair_at(self) -> QPointF | None:
        """Where the crosshair is drawn, or None when it is not: at the
        cursor, or locked on the snap under it by AutoSnap's magnet."""
        if self._cursor_at is None:
            return None
        if self._asking and self._autosnap.magnet:
            snapped = self._snap_screen()
            if snapped is not None:
                return snapped
        if self._asking and self._snapped is not None:
            return self.screen_point(self._snapped)
        return self._cursor_at

    def _snap_screen(self) -> QPointF | None:
        """Where the snap under the cursor is seen, if there is one."""
        if self._spatial:
            if self._snap3 is None:
                return None
            ratio = self.devicePixelRatioF()
            return QPointF(self._snap3.screen[0] / ratio, self._snap3.screen[1] / ratio)
        if self._snap is None or self._target is None:
            return None
        return self.screen_point(self._target)

    def _rest_cursor(self) -> Qt.CursorShape | QCursor:
        """The system cursor over the drawing: hidden under the crosshair,
        or the arrow when that is the type chosen and no objects are being
        selected; an open hand while PAN pans with the left button, the
        Orbit sign while 3DORBIT orbits with it (never the four arrows,
        which read as Pan)."""
        if self._orbiting:
            return orbit_cursor(self.devicePixelRatioF())
        if self._zooming:
            return zoom_cursor(self.devicePixelRatioF())
        if self._panning:
            return Qt.CursorShape.OpenHandCursor
        if self._crosshair.type == "arrow" and not self._selecting:
            return Qt.CursorShape.ArrowCursor
        return Qt.CursorShape.BlankCursor

    def _move_crosshair(self, position: QPointF | None) -> None:
        """Moves the crosshair, repainting where it was and where it goes,
        not the drawing."""
        if position == self._cursor_at:
            return
        # Where the crosshair was and goes: at the cursor, or where the
        # magnet holds it, then nothing to repaint.
        before = self.crosshair_at
        self._cursor_at = position
        after = self.crosshair_at
        if before == after:
            return
        area = QRectF(self.rect())
        region = QRegion()
        axes = self.crosshair_axes
        for at in (before, after):
            if at is not None:
                for rect in crosshair_rects(
                    self._crosshair, at, area, self._pickbox, self._selecting, axes
                ):
                    region += rect
        if not region.isEmpty():
            self.update(region)

    # Picking, in logical (widget) coordinates

    def pick_at(self, position: QPointF) -> int | None:
        """The entity under ``position``, within the pick box, in any
        view; none outside the viewport entered."""
        x, y = self._physical(position)
        if not self.in_plan or not self.view.shows_at(x, y):
            return self.view.pick(x, y, self._pickbox * self.devicePixelRatioF())
        aperture = self._pickbox * self.devicePixelRatioF() / self.view.scale
        return self.document.pick(self.view.to_world(x, y), aperture)

    def _removes(self, event: QMouseEvent) -> bool:
        """Whether this gesture removes: Shift held, or Remove on."""
        return self._removing or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

    def _finish_box(self, start: QPointF, end: QPointF, remove: bool) -> None:
        """A rectangle from ``start`` to ``end``: selects, or removes, a
        window's or a crossing's objects, as it runs."""
        found = self.select_in(start, end)
        if not found:
            return
        if remove:
            self.deselect_requested.emit(found)
        elif end.x() < start.x() and self.in_plan:
            area = CadBounds2(self._corner(start), self._corner(end))
            self.crossing_requested.emit(found, area)
        else:
            self.select_requested.emit(found)

    def _finish_lasso(self, corners: list[QPointF], remove: bool) -> None:
        """A lasso through ``corners`` (logical pixels): its window's,
        crossing's or fence's objects selected, or removed. One that
        crosses itself selects nothing and says so."""
        # A point where the last one was (the release, after the last move)
        # would make an edge of no length, which the core refuses.
        kept = [corners[0]]
        for at in corners[1:]:
            if _distance(at, kept[-1]) >= 1.0:
                kept.append(at)
        kind = self._lasso_kind
        if len(kept) < (2 if kind == "fence" else 3):
            return
        world = [self._corner(at) for at in kept]
        try:
            if kind == "fence":
                found = tuple(self.document.select_fence(world))
            elif kind == "window":
                found = tuple(self.document.select_window_polygon(world))
            else:
                found = tuple(self.document.select_crossing_polygon(world))
        except CadError:
            self.lasso_refused.emit()
            return
        if not found:
            return
        if remove:
            self.deselect_requested.emit(found)
        elif kind == "crossing":
            self.polygon_requested.emit(found, tuple(world))
        else:
            self.select_requested.emit(found)

    @property
    def lasso_kind(self) -> str | None:
        """The lasso being drawn: ``"window"``, ``"crossing"`` or
        ``"fence"``; None while there is none."""
        return self._lasso_kind if self._lasso else None

    def select_in(self, start: QPointF, end: QPointF) -> tuple[int, ...]:
        """What a window from ``start`` to ``end`` selects: left to right a
        window, right to left a crossing, in any view."""
        crossing = end.x() < start.x()
        if not self.in_plan:
            corners = (*self._physical(start), *self._physical(end))
            return tuple(self.view.select_window(*corners, crossing))
        area = CadBounds2(self._corner(start), self._corner(end))
        return tuple(self.document.select_window(area, crossing=crossing))

    def _corner(self, position: QPointF) -> Point:
        """A corner of a window of selection at ``position``, in plan: no
        farther than the edge of the viewport entered."""
        return self.view.to_world(*self.view.held(*self._physical(position)))

    def _aim(self, position: QPointF) -> None:
        """Where a click at ``position`` puts the point: the snap found
        there, else the cursor kept by ORTHO, else the cursor. In another
        view, the point of the XY plane under the cursor, without snaps or
        ORTHO for now; none where the plane is seen edge on."""
        pixels = self._autosnap.aperture
        if self.drafting is not None:
            # Set again below when polar tracking holds the cursor.
            self.drafting.polar_toward = None
        if self._spatial or not self.in_plan:
            # The snap works in plan only, as ORTHO and object snaps.
            self._snapped = None
        if self._spatial:
            modes = list(self.drafting.active_snaps()) if self.drafting is not None else []
            (x, y), reach = self._physical(position), pixels * self.devicePixelRatioF()
            quick3 = tuple(SpatialSnap(*s) for s in self.view.snap_points3(x, y, reach, modes))
            self._keep_cycle(quick3, _SpaceSearch(x, y, reach, modes))
            found3 = self._snaps[self._snap_index] if self._snaps else None
            assert found3 is None or isinstance(found3, SpatialSnap)
            plane = self.view.plane_point(*self._physical(position)) if found3 is None else None
            target3 = (
                found3[1] if found3 is not None else ((*plane, 0.0) if plane is not None else None)
            )
            target = target3[:2] if target3 is not None else None
            if (target3, found3) != (self._target3, self._snap3):
                self._target3, self._snap3, self._target, self._snap = (
                    target3,
                    found3,
                    target,
                    None,
                )
                self.update()
            return
        if not self.in_plan:
            point = self.view.plane_point(*self._physical(position))
            if (point, None) != (self._target, self._snap):
                self._target, self._snap = point, None
                self.update()
            return
        world = self.view.to_world(*self._physical(position))
        # The snap (F9, milestone 02.18): the cursor taken to the snap's
        # nearest point; or, PolarSnap, along a tracking path by steps.
        # Object snaps still find what is under the cursor itself.
        settings = self._grid_snap
        snap_type = self.drafting.snap_type if self.drafting is not None else "grid"
        # A point inside an area is any in it: nothing takes it elsewhere.
        free = self.hatching is not None and self.hatching.free
        snapping = settings.snap and self.drafting is not None and not free
        cursor = snap_point(world, settings) if snapping and snap_type == "grid" else world
        step = (
            polar_step(settings, self.drafting.polar_distance)
            if snapping and snap_type == "polar" and self.drafting is not None
            else None
        )
        # Nor is anything snapped to outside the viewport entered.
        free = free or not self.view.shows_at(*self._physical(position))
        snaps = self.drafting.active_snaps() if self.drafting is not None and not free else ()
        # Extension and Parallel are tracking's, not the core's.
        point_snaps = [k for k in snaps if k not in TRACKING_SNAPS]
        aperture = pixels * self.devicePixelRatioF() / self.view.scale
        quick: tuple[CadSnap, ...] = ()
        if point_snaps:
            quick = tuple(self.document.snaps(world, aperture, point_snaps, self._base))
        self._keep_cycle(quick, _PlanSearch(world, aperture, point_snaps, self._base))
        found = self._snaps[self._snap_index] if self._snaps else None
        assert found is None or isinstance(found, CadSnap)
        self._aimed_at = position
        switches = self.drafting.tracking(snaps) if self.drafting is not None else _NO_TRACKING
        self._watch(world, aperture, found, switches)
        polar = (
            self.drafting.polar_settings
            if self.drafting is not None and self.drafting.polar and not free
            else None
        )
        tracked = self._track(cursor, aperture, switches, polar, step) if found is None else None
        on_polar = tracked is not None and any(
            isinstance(p, LinePath) and p.kind in ("POLAR", "RELPOLAR") for p in tracked.paths
        )
        if self.drafting is not None and tracked is not None and on_polar:
            self.drafting.polar_toward = tracked.point
        if found is not None:
            target = found.point
        elif tracked is not None:
            target = tracked.point
        elif self.drafting is not None and self.drafting.ortho and self._base is not None:
            target = ortho(self._base, cursor, snap_axes(settings))
        else:
            target = cursor
        snapped = cursor if cursor is not world else None
        self._free, self._free_cursor = target, found.point if found is not None else cursor
        pointer = self.pointer_input
        if pointer is not None:
            units = self.document.units
            held = held_point(pointer, target, self._base, units, self._free_cursor)
            if held != target:
                # Held off the snap or the path: the point is neither's.
                target, found, tracked = held, None, None
        if (target, found, tracked, snapped) != (
            self._target,
            self._snap,
            self._tracked,
            self._snapped,
        ):
            self._target, self._snap, self._tracked = target, found, tracked
            self._snapped = snapped
            self.update()
        if self.hatching is not None:
            self.hatching.aim(target)

    def _keep_cycle(
        self,
        quick: tuple[CadSnap, ...] | tuple[SpatialSnap, ...],
        every: "_EverySnap",
    ) -> None:
        """The snaps the cursor's search found first, and how to find them
        all: the one Tab stepped to stays while the search finds the same,
        else the first is taken again."""
        if quick != self._quick:
            self._snaps = self._quick = quick
            self._snap_index = 0
            self._every = every
        elif self._every is not None:
            self._every = every

    def _every_snap(self, every: "_EverySnap") -> tuple[CadSnap, ...] | tuple[SpatialSnap, ...]:
        """Every snap where the cursor's search was, as ``every`` says."""
        if isinstance(every, _SpaceSearch):
            found = self.view.snap_points3(every.x, every.y, every.reach, every.modes, True)
            return tuple(SpatialSnap(*snap) for snap in found)
        if not every.modes:
            return ()
        return tuple(
            self.document.snaps(every.world, every.aperture, every.modes, every.base, True)
        )

    @property
    def snaps(self) -> tuple[CadSnap, ...] | tuple[SpatialSnap, ...]:
        """Every object snap under the cursor, at a point prompt."""
        return self._snaps

    def tab(self, step: int = 1) -> bool:
        """Tab (``step`` 1) or Shift+Tab (-1), as AutoCAD's (ADR 0062 D2):
        once something is typed in pointer input's fields, the field typed
        is locked and the next (or the one before) is current; else the
        next snap under the cursor, or with none to step to, the next
        field."""
        pointer = self.pointer_input
        if pointer is not None and pointer.tab(step):
            self._pointer_changed()
            return True
        if self.cycle_snap(step):
            return True
        if pointer is None:
            return False
        pointer.move(step)
        self.update()
        return True

    def cycle_snap(self, step: int = 1) -> bool:
        """Tab: the next snap under the cursor (the one before for
        ``step`` -1), as AutoCAD's AutoSnap; False when there are not two
        to step between."""
        if not self._asking:
            return False
        if self._every is not None:
            # Every snap only now: the cursor's search finds the first alone.
            current = self._snaps[self._snap_index] if self._snaps else None
            self._snaps, self._every = self._every_snap(self._every), None
            self._snap_index = self._snaps.index(current) if current in self._snaps else 0
        if len(self._snaps) < 2:
            return False
        self._snap_index = (self._snap_index + step) % len(self._snaps)
        chosen = self._snaps[self._snap_index]
        if isinstance(chosen, SpatialSnap):
            self._snap3, self._target3 = chosen, chosen.point
            self._target = chosen.point[:2]
        else:
            self._snap, self._target, self._tracked = chosen, chosen.point, None
        self.update()
        return True

    # Object snap tracking (milestone 02.16)

    def _track(
        self,
        world: Point,
        aperture: float,
        switches: tuple[bool, bool, bool],
        polar: PolarSettings | None = None,
        step: float | None = None,
    ) -> Tracked | None:
        """Where tracking takes the point; ``switches``: object snap
        tracking, Extension and Parallel, each on or off; ``polar``: polar
        tracking's increment, None while it is off (milestone 02.17);
        ``step``: PolarSnap's increment, None while it is off (02.18)."""
        otrack, ext, par = switches
        tracks_acquired = (otrack or ext or par) and bool(self._tracker.acquired)
        if not tracks_acquired and (polar is None or self._base is None):
            return None
        return self._tracker.track(
            world,
            aperture,
            otrack=otrack,
            ext=ext,
            par=par,
            base=self._base,
            polar=polar,
            segment=self._segment,
            step=step,
        )

    def _watch(
        self,
        world: Point,
        aperture: float,
        found: CadSnap | None,
        switches: tuple[bool, bool, bool],
    ) -> None:
        """What the cursor rests on, acquired if it stays there: the snap
        point under it; or, for Parallel, the line under it."""
        otrack, ext, par = switches
        candidate: Acquired | None = None
        if found is not None and found.kind != "NEA" and (otrack or ext):
            extension = self._extension(world, aperture, found) if ext else None
            if otrack or extension is not None:
                candidate = AcquiredPoint(found.kind, found.point, extension)
        elif par and self._base is not None and (found is None or found.kind == "NEA"):
            curve = self.document.track_curve(world, aperture)
            if curve is not None and curve[0] == "line":
                candidate = AcquiredParallel(curve[1], curve[2], world)
        if candidate != self._pending:
            self._pending = candidate
            if candidate is None:
                self._acquire_timer.stop()
            else:
                self._acquire_timer.start()

    def _extension(
        self, world: Point, aperture: float, found: CadSnap
    ) -> LineExtension | ArcExtension | None:
        """The extension past ``found``'s point, when it ends the line or
        arc under the cursor."""
        if found.kind != "END":
            return None
        curve = self.document.track_curve(world, aperture)
        if curve is None:
            return None
        tolerance = aperture * 1e-6

        def at(p: Point) -> bool:
            return math.dist(p, found.point) <= tolerance

        if curve[0] == "line":
            _, start, end = curve
            if at(end):
                return LineExtension(start, end)
            return LineExtension(end, start) if at(start) else None
        _, center, radius, start_angle, end_angle = curve
        for angle in (start_angle, end_angle):
            point = (center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle))
            if at(point):
                return ArcExtension(center, radius, start_angle, end_angle, found.point)
        return None

    def _acquire(self) -> None:
        """The cursor rested on what :meth:`_watch` saw: it is acquired, or
        let go if it was."""
        if self._pending is None or not self._asking:
            return
        self._tracker.toggle(self._pending)
        if self._aimed_at is not None:
            self._aim(self._aimed_at)
        self.update()

    @property
    def acquired(self) -> tuple[Acquired, ...]:
        """The points and lines object snap tracking has acquired."""
        return self._tracker.acquired

    @property
    def tracked(self) -> Tracked | None:
        """Where object snap tracking takes the point now, if it does."""
        return self._tracked

    def clear_tracking(self) -> None:
        """The command ended: nothing stays acquired, nor its last
        segment, as AutoCAD's."""
        self._tracker.clear()
        self._previous_base = self._segment = None
        self._acquire_timer.stop()
        self._pending = self._tracked = None
        self.update()

    # Helpers

    def _set_hover(self, entity_id: int | None) -> None:
        if entity_id != self._hover:
            self._hover = entity_id
            self.update()

    def overlay(self) -> Overlay:
        """What is drawn over the drawing now, in logical pixels and in the
        order it is painted (ADR 0034 D4): world axes, selection, highlight, the
        dragged outlines, the grips, the rubber band and the snap, the drop
        frame, the window, and the crosshair. Painted by ``QPainter`` over
        the CPU image, or drawn by the GPU."""
        origin, axes = self.view.world_axes
        ratio = self.devicePixelRatioF()
        # Through a viewport, only where it shows the model's origin.
        if self._show_axes and self.view.shows_at(*origin):
            out = world_axes_overlay(
                (origin[0] / ratio, origin[1] / ratio),
                axes,
                self.width(),
                self.height(),
                self.view.background,
            )
        else:
            out = Overlay()
        background = QColor(*self.view.background)
        text = rgba(ink_on(background, self.palette().text().color()))
        if self.on_sheet:
            # On the paper, not on the window's colors.
            text = rgba(crosshair_color(Crosshair(), background))
            self._sheet_words(out, text)
            for path in self.view.entered_edge():
                # The viewport entered, its border thick, as AutoCAD's.
                border = tuple((x / ratio, y / ratio) for x, y in path)
                out.items.append(Stroke(border, text, ENTERED_WIDTH))
            if self._maximized:
                maximized_items(self, out)
            else:
                entered = self.view.entered
                scale_tags(self, out, {*self._selected, *(() if entered is None else (entered,))})
        if self.hatching is not None:
            self.hatching.draw(self, out)
        if self._other_places is not None:
            logical = partial(_logical, ratio=self.devicePixelRatioF())
            other_places_items(out, self.view, self._other_places, rgba(SELECTED), logical)
        if self.pointed is not None:
            self.pointed.draw(out)
        if self._selected:
            self._outline_strokes(out, self._selected, rgba(SELECTED), 2.0)
        if self._hover is not None:
            hover = rgba(SELECTED) if self._hover in self._selected else text
            self._outline_strokes(out, (self._hover,), hover, 3.0)
        preview = self.preview
        if preview is not None and self._dragged is not None:
            self._outline_strokes(out, self._dragged.entity_ids, text, 1.0, preview)
        self._stretch_items(out, text)
        self._grip_items(out)
        self.cells.draw(out)
        if self._asking:
            self._rectangle_items(out, text)
            self._selection_box_items(out)
            self._ellipse_items(out, text)
            self._spline_items(out, text)
            self._dimension_items(out, text)
            self._table_items(out, text)
            self._array_rect_items(out, text)
            if self._dragged is not None and self._dragged.kind == "viewport":
                placing_items(self, out, self._dragged, self._target)
            self._point_items(out, text)
        if self._drop_name is not None:
            highlight = rgba(self.palette().highlight().color())
            frame = QRectF(self.rect()).adjusted(2, 2, -2, -2)
            corners = rectangle((frame.left(), frame.top()), (frame.right(), frame.bottom()))
            out.items.append(Stroke(corners, highlight, 2.0, dashed=True, closed=True))
            out.labels.append(
                Label((12.0, 22.0), tr("Drop to insert {name}", name=self._drop_name), text)
            )
        if self._press is not None and self._band is not None and not self._multiple_entities:
            crossing = self._band.x() < self._press.x()
            color = QColor(CROSSING if crossing else SELECTED)
            box = QRectF(self._press, self._band).normalized()
            a, b = (box.left(), box.top()), (box.right(), box.bottom())
            fill = QColor(color)
            fill.setAlpha(FILL_ALPHA)
            out.items.append(Fill(a, b, rgba(fill)))
            out.items.append(
                Stroke(rectangle(a, b), rgba(color), 1.0, dashed=crossing, closed=True)
            )
        if self._polygon_points:
            polygon_corners = list(self._polygon_points)
            if self._target is not None:
                polygon_corners.append(self._target)
            if len(polygon_corners) > 1:
                pixels = tuple((at.x(), at.y()) for at in map(self.screen_point, polygon_corners))
                window = self._polygon_outline == "window"
                out.items.append(
                    Stroke(
                        pixels,
                        rgba(QColor(SELECTED if window else CROSSING)),
                        1.0,
                        dashed=not window,
                        closed=self._polygon_outline != "fence",
                    )
                )
        # A rectangle started by a click, to the cursor; a lasso.
        if self._window_anchor is not None and self._cursor_at is not None:
            anchor, at = self._window_anchor, self._cursor_at
            self._crossing_box(out, (anchor.x(), anchor.y()), (at.x(), at.y()), at.x() < anchor.x())
        if len(self._lasso) > 1:
            fence = self._lasso_kind == "fence"
            window = self._lasso_kind == "window"
            edge = rgba(QColor(SELECTED if window else CROSSING))
            pixels = tuple((at.x(), at.y()) for at in self._lasso)
            out.items.append(Stroke(pixels, edge, 1.0, dashed=not window, closed=not fence))
        # TRIM's and EXTEND's crossing rectangle: from its first corner to
        # the cursor, green and dashed whichever way it runs.
        corner = self._entity_path[0] if self._entity_path else self._fence_anchor
        opposite = self._band if self._entity_path else self._cursor_at
        if self._multiple_entities and corner is not None and opposite is not None:
            first = self.screen_point(corner)
            self._crossing_box(out, (first.x(), first.y()), (opposite.x(), opposite.y()))
        crosshair = self.crosshair_at
        if crosshair is not None:
            out.items.extend(
                crosshair_strokes(
                    self._crosshair,
                    crosshair,
                    QRectF(self.rect()),
                    self._pickbox,
                    QColor(*self.view.background),
                    self._selecting,
                    self.crosshair_axes,
                )
            )
            self._aperture_items(out, crosshair)
        if self._show_cube or self._show_bar or self._show_controls:
            out.items.extend(self._navigation().items)
        # Over the corner's controls, as their text already is.
        self._dynamic_items(out, text)
        if self._framed:
            out.items.append(self._frame())
        return out

    def _frame(self) -> Stroke:
        """A tiled viewport's frame (ADR 0052 D4, mockup C): the current
        one's lit and wider."""
        width = 2.0 if self._current else 1.0
        if self._current:
            color = FRAME_LIGHT if palette_theme(self.palette()) == "light" else FRAME_DARK
        else:
            color = FRAME_IDLE
        inset = width / 2
        right, bottom = self.width() - inset, self.height() - inset
        corners = ((inset, inset), (right, inset), (right, bottom), (inset, bottom))
        return Stroke(corners, color, width, closed=True)

    # The view cube and the navigation bar (ADR 0050)

    def _navigation(self) -> Controls:
        """The cube and the bar as they show now, drawn again only when
        what they show changed."""
        _, axes = self.view.world_axes
        shows_view = (self._show_cube or self._show_controls) and not self.on_sheet
        named = self.view.named_view if shows_view else None
        state = State(
            width=self.width(),
            # Only a tiled viewport may be too short for the bar under the cube.
            height=self.height() if self._framed else 0,
            axes=tuple((x, y) for x, y in axes),
            view=self.view.view,
            named=named,
            theme=palette_theme(self.palette()),
            ratio=self.devicePixelRatioF(),
            background=self.view.background,
            hover=self._control_hover,
            panning=self._panning,
            orbiting=self._orbiting,
            zooming=self._zooming,
            cube=self._show_cube and self._current and not self.on_sheet,
            bar=self._show_bar and self._current,
            brackets=()
            if self.on_sheet
            # The current viewport's controls end in the layouts' bracket.
            else (
                (*bracket_words(self.view.view, self._visual_style, named), "")
                if self._show_controls and self._current
                else bracket_words(self.view.view, self._visual_style, named)
                if self._show_controls
                else ()
            ),
            menu=self._open_menu,
            dim=not self._current,
        )
        if self._controls is None or self._controls[0] != state:
            self._controls = (state, navigation_controls(state, self.font()))
        return self._controls[1]

    def control_at(self, position: QPointF) -> Hit | None:
        """The cube's or the bar's control under ``position``, if any: none
        but in the current viewport; and the way back from one maximized."""
        if self._maximized:
            found = restore_hit(self, position)
            if found is not None:
                return found
        if not self._current or not (self._show_cube or self._show_bar or self._show_controls):
            return None
        return control_hit(self._navigation().hits, (position.x(), position.y()))

    def _over_control(self, position: QPointF) -> bool:
        """Follows the cursor over the controls: the arrow, the hovered
        control lit and its tooltip, no crosshair. Whether it is over one."""
        found = self.control_at(position)
        target = None if found is None else found.target
        if target != self._control_hover:
            was = self._control_hover
            self._control_hover = target
            self.update()
            self._hide_tips()
            if target is None:
                if was is not None:
                    self.setCursor(self._rest_cursor())
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
                if found is not None:
                    self._show_tip(found, position)
        if found is None:
            return False
        self._move_crosshair(None)
        self._set_hover(None)
        return True

    def _show_tip(self, found: Hit, position: QPointF) -> None:
        """The hovered control's name: for a button of the navigation bar,
        its help popup, at the bar's left (ADR 0067 D2)."""
        key = NAVIGATION_HELP.get(str(found.target[0]))
        if key is None:
            if found.tip:
                QToolTip.showText(self.mapToGlobal(position.toPoint()), found.tip, self)
            return
        xs, ys = zip(*found.polygon, strict=True)
        # Clear of the bar's frame, round the buttons.
        corner = QPointF(min(xs) - BAR_PADDING, min(ys)).toPoint()
        size = QSize(round(max(xs) - min(xs) + 2 * BAR_PADDING), round(max(ys) - min(ys)))
        help_popups().offer(
            self,
            lambda: help_for(key, name=found.tip),
            lambda: (QRect(self.mapToGlobal(corner), size), Side.LEFT),
        )

    def _hide_tips(self) -> None:
        QToolTip.hideText()
        help_popups().withdraw(self)

    def _activate(self, found: Hit) -> None:
        """Does what a click on a control asks."""
        kind, name = found.target
        if kind == "menu" and name is not None:
            # Under its bracket, from its left edge.
            left = min(x for x, _ in found.polygon)
            bottom = max(y for _, y in found.polygon)
            self.menu_requested.emit(name, self.mapToGlobal(QPointF(left, bottom).toPoint()))
        elif kind == "view" and isinstance(name, str):
            self.turn_to(PRESET_DIRECTIONS[name])
        elif kind == "look" and isinstance(name, tuple):
            self.turn_to((float(name[0]), float(name[1]), float(name[2])))
        elif kind == "home":
            self.home()
        elif kind == "restore":
            self.restore_requested.emit()
        elif kind == "zoom":
            self.zoom_requested.emit()
        elif kind == "pan":
            self.pan_requested.emit()
        elif kind == "orbit":
            self.orbit_requested.emit()

    def _pan_buttons(self) -> Qt.MouseButton:
        """The buttons that pan when dragged: the middle one, and the left
        one while PAN runs."""
        if self._panning:
            return Qt.MouseButton.MiddleButton | Qt.MouseButton.LeftButton
        return Qt.MouseButton.MiddleButton

    def _crossing_box(
        self, out: Overlay, a: tuple[float, float], b: tuple[float, float], crossing: bool = True
    ) -> None:
        """A selection rectangle between two corners, in logical pixels:
        a crossing's green and dashed, a window's blue and solid, lightly
        filled."""
        color = QColor(CROSSING if crossing else SELECTED)
        box = QRectF(QPointF(*a), QPointF(*b)).normalized()
        a, b = (box.left(), box.top()), (box.right(), box.bottom())
        fill = QColor(color)
        fill.setAlpha(FILL_ALPHA)
        out.items.append(Fill(a, b, rgba(fill)))
        out.items.append(Stroke(rectangle(a, b), rgba(color), 1.0, dashed=crossing, closed=True))

    def _outline_strokes(
        self,
        out: Overlay,
        entity_ids: tuple[int, ...],
        color: RGBA,
        width: float,
        transform: QTransform | None = None,
    ) -> None:
        """The entities' outlines, which come in physical pixels, moved by
        ``transform`` when they are being dragged."""
        ratio = self.devicePixelRatioF()
        if len(entity_ids) > MANY_OUTLINES:
            moved = None
            if transform is not None:
                t = transform
                moved = (t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy())
            image = partial(self._outlines_image, entity_ids, color, width, moved)
            out.items.append(Outlines(entity_ids, color, width, moved, image))
            return
        for polyline in self.view.outlines(entity_ids):
            if transform is None:
                out.items.append(Stroke(_logical(polyline, ratio), color, width))
                continue
            points = [transform.map(QPointF(x, y)) for x, y in polyline]
            out.items.append(
                Stroke(tuple((p.x() / ratio, p.y() / ratio) for p in points), color, width)
            )

    def _outlines_image(
        self, entity_ids: tuple[int, ...], color: RGBA, width: float, moved: AffineMap | None
    ) -> QImage:
        """Those outlines over the whole view, on nothing: kept while the
        drawing's image is and the same ones are asked for, so moving the
        cursor over a large selection paints none of them again."""
        asked = (entity_ids, color, width, moved, self.view.entered)
        dragged = moved is not None
        kept = self._outlines_kept.get(dragged)
        if kept is None or kept[0] != asked:
            ratio = self.devicePixelRatioF()
            pixels = self.view.outline_image(entity_ids, color, width * ratio, moved)
            image = QImage(
                pixels,
                self.view.width,
                self.view.height,
                QImage.Format.Format_RGBA8888_Premultiplied,
            )
            image.setDevicePixelRatio(ratio)
            # The image reads the bytes where they are: they are kept with it.
            kept = self._outlines_kept[dragged] = (asked, image, pixels)
        return kept[1]

    def _array_rect_items(self, out: Overlay, color: RGBA) -> None:
        dragged = self._dragged
        if dragged is None or dragged.kind != "array_rect" or dragged.array is None:
            return
        angle = dragged.rotation
        if self._target is not None and self._base is not None:
            dx, dy = self._target[0] - self._base[0], self._target[1] - self._base[1]
            if dx != 0 or dy != 0:
                angle = math.atan2(dy, dx)
        rows, columns, row_spacing, column_spacing = dragged.array
        try:
            paths, shown, total = self.view.rectangular_array_outlines(
                dragged.entity_ids, rows, columns, row_spacing, column_spacing, angle
            )
        except CadError:
            return
        ratio = self.devicePixelRatioF()
        out.items.extend(Stroke(_logical(path, ratio), color, 1.0) for path in paths)
        if shown < total:
            out.labels.append(
                Label(
                    (12.0, 22.0),
                    tr(
                        "Partial preview: {shown} of {total} copied cells.",
                        shown=shown,
                        total=total,
                    ),
                    color,
                )
            )

    def _stretch_items(self, out: Overlay, color: RGBA) -> None:
        dragged, base, target = self._dragged, self._base, self._target
        if dragged is None or dragged.kind != "stretch" or base is None or target is None:
            return
        try:
            paths = self.view.stretch_outlines(
                dragged.entity_ids,
                (target[0] - base[0], target[1] - base[1]),
                dragged.crossing,
                dragged.polygons,
            )
        except CadError:
            # Invalid geometry has no valid preview and remains uncommitted.
            return
        ratio = self.devicePixelRatioF()
        out.items.extend(Stroke(_logical(path, ratio), color, 1.0) for path in paths)

    def _grip_items(self, out: Overlay) -> None:
        """Grips as filled squares, the hot one red, edged in the base color."""
        ratio = self.devicePixelRatioF()
        r = GRIP_PIXELS
        edge = rgba(self.palette().base().color())
        for grip in self._shown_grips():
            x, y = self.view.to_screen(*grip.point)
            if _opens_scales(grip):
                at = QPointF(x / ratio, y / ratio + SCALES_DROP)
                scales_mark(out, at, grip == self._hot, edge)
                continue
            a, b = (x / ratio - r, y / ratio - r), (x / ratio + r, y / ratio + r)
            out.items.append(Fill(a, b, rgba(HOT if grip == self._hot else SELECTED)))
            out.items.append(Stroke(rectangle(a, b), edge, 1.0, closed=True))

    def rectangle_preview(self) -> CadRectangle | None:
        """The rectangle RECTANG would draw from the base point to the point
        under the cursor; none while there is no such rectangle."""
        dragged, base, target = self._dragged, self._base, self._target
        if dragged is None or dragged.kind != "rectangle" or base is None or target is None:
            return None
        try:
            if dragged.size is not None:
                length, width = dragged.size
                return CadRectangle.sized(base, length, width, dragged.rotation, target)
            return CadRectangle(base, target, dragged.rotation)
        except InvalidGeometryError:
            return None  # the cursor on a side's line: no area yet

    def _selection_box_items(self, out: Overlay) -> None:
        """A window or crossing being given by its corners, typed or
        picked: from the first corner to the cursor."""
        dragged, base, target = self._dragged, self._base, self._target
        if dragged is None or dragged.kind not in ("window", "crossing"):
            return
        if base is None or target is None:
            return
        a, b = self.screen_point(base), self.screen_point(target)
        self._crossing_box(out, (a.x(), a.y()), (b.x(), b.y()), dragged.kind == "crossing")

    def _rectangle_items(self, out: Overlay, text: RGBA) -> None:
        """The rectangle being drawn, following the cursor, its corners
        filleted or chamfered as RECTANG will draw them: square when they
        do not fit."""
        rectangle = self.rectangle_preview()
        dragged = self._dragged
        if rectangle is None or dragged is None:
            return
        try:
            path = rectangle.path(dragged.fillet, dragged.chamfer)
        except InvalidGeometryError:
            path = rectangle.vertices
        ratio = self.devicePixelRatioF()
        points = self.view.path_outline(path, True)
        out.items.append(Stroke(tuple((x / ratio, y / ratio) for x, y in points), text, 1.0))

    def ellipse_preview(self) -> CadEllipse | None:
        """The ellipse ELLIPSE would draw with the point under the cursor
        (ADR 0040); none while there is no such ellipse."""
        dragged, target = self._dragged, self._target
        if dragged is None or dragged.kind != "ellipse" or dragged.ellipse is None:
            return None
        if target is None:
            return None
        center, first, other, start, parameters = dragged.ellipse
        return ellipses.candidate(center, first, other, start, parameters, target)

    def _ellipse_items(self, out: Overlay, text: RGBA) -> None:
        """The ellipse being drawn, following the cursor."""
        shape = self.ellipse_preview()
        if shape is None:
            return
        pixels = tuple((q.x(), q.y()) for q in map(self.screen_point, shape.points()))
        out.items.append(Stroke(pixels, text, 1.0))

    def spline_preview(self) -> CadSpline | None:
        """The spline SPLINE would draw with the point under the cursor
        (ADR 0042); none while there is no such spline."""
        dragged, target = self._dragged, self._target
        if dragged is None or dragged.kind != "spline" or dragged.spline is None:
            return None
        if target is None:
            return None
        return splines.candidate(dragged.spline, target)

    def _spline_items(self, out: Overlay, text: RGBA) -> None:
        """The spline being drawn, following the cursor."""
        shape = self.spline_preview()
        if shape is None:
            return
        pixels = tuple((q.x(), q.y()) for q in map(self.screen_point, shape.points()))
        out.items.append(Stroke(pixels, text, 1.0))

    def _dimension_items(self, out: Overlay, text: RGBA) -> None:
        """The dimension being placed, following the cursor (ADR 0059): as
        the core will make it, with the current dimension style."""
        dragged, target = self._dragged, self._target
        if dragged is None or target is None:
            return
        if dragged.kind in ("dimension_grip", "table_grip", "viewport_grip"):
            self._grip_preview_items(out, text)
            return
        try:
            if dragged.kind == "radial_dimension" and dragged.radial is not None:
                radial = dragged.radial
                paths = self.view.radial_dimension_outlines(
                    radial.center,
                    radial.radius,
                    target,
                    diameter=radial.diameter,
                    text=radial.text,
                    text_angle=radial.text_angle,
                )
            elif dragged.kind == "angular_dimension" and dragged.angular is not None:
                angular = dragged.angular
                paths = self.view.angular_dimension_outlines(
                    angular.points,
                    target,
                    lines=angular.lines,
                    quadrant=angular.quadrant,
                    text=angular.text,
                    text_angle=angular.text_angle,
                )
            elif dragged.kind == "chained_dimension" and dragged.chain is not None:
                chain = dragged.chain
                paths = self.view.chained_dimension_outlines(
                    chain.base, target, chain.continued, chain.from_point
                )
            elif dragged.kind == "dimension" and dragged.dimension is not None:
                shape = dragged.dimension
                paths = self.view.dimension_outlines(
                    shape.first,
                    shape.second,
                    target,
                    aligned=shape.aligned,
                    rotation=dimensions.rotation(shape, target),
                    text=shape.text,
                    text_angle=shape.text_angle,
                )
            else:
                return
        except CadError:
            return  # no dimension there: nothing to show
        ratio = self.devicePixelRatioF()
        out.items.extend(Stroke(_logical(path, ratio), text, 1.0) for path in paths)

    def _table_items(self, out: Overlay, text: RGBA) -> None:
        """The table being placed, following the cursor (ADR 0069 D3): its
        grid as the core will make it, in its table style."""
        dragged, target = self._dragged, self._target
        if dragged is None or dragged.kind != "table" or dragged.table is None or target is None:
            return
        table = dragged.table
        if table.lines:
            # Of one made from the blocks: its own lines, from the cursor.
            (x, y) = target
            origin, along, down = (
                self.screen_point(p) for p in (target, (x + 1.0, y), (x, y - 1.0))
            )
            right, below = along - origin, down - origin
            for x0, y0, x1, y1 in table.lines:
                a, b = (origin + right * u + below * v for u, v in ((x0, y0), (x1, y1)))
                out.items.append(Stroke(((a.x(), a.y()), (b.x(), b.y())), text, 1.0))
            return
        try:
            paths = self.view.table_outlines(
                target,
                table.columns,
                table.column_width,
                table.data_rows,
                table.row_lines,
                corner=table.corner,
                style=table.style,
                row_kinds=table.row_kinds,
                extras=table.extras,
            )
        except CadError:
            return  # no table there: nothing to show
        ratio = self.devicePixelRatioF()
        out.items.extend(Stroke(_logical(path, ratio), text, 1.0) for path in paths)

    def _grip_preview_items(self, out: Overlay, text: RGBA) -> None:
        """A dimension's grip being dragged (ADR 0059 D5), or a table's (ADR
        0069 D5): the dimension, or the table's lines, as the grip would
        leave them, moved as far as the cursor from the base point."""
        dragged, base, target = self._dragged, self._base, self._target
        if dragged is None or dragged.grip is None or base is None or target is None:
            return
        if not dragged.entity_ids:
            return
        index, (gx, gy) = dragged.grip
        point = (gx + target[0] - base[0], gy + target[1] - base[1])
        if dragged.kind == "viewport_grip":
            with contextlib.suppress(CadError):  # no size there: nothing to show
                stretching_items(self, out, self.document, dragged, point)
            return
        try:
            outlines = (
                self.view.table_grip_outlines
                if dragged.kind == "table_grip"
                else self.view.dimension_grip_outlines
            )
            paths = outlines(dragged.entity_ids[0], index, point)
        except CadError:
            return  # nothing would be there: nothing to show
        ratio = self.devicePixelRatioF()
        out.items.extend(Stroke(_logical(path, ratio), text, 1.0) for path in paths)

    def _point_items(self, out: Overlay, text: RGBA) -> None:
        """The rubber band from the last point, the snap's marker and its
        tooltip, as AutoSnap's settings say."""
        if self._spatial:
            at = self._snap_screen()
            if self._snap3 is not None and at is not None:
                self._snap_items(out, self._snap3.kind, at)
            return
        self._acquired_items(out)
        if self._target is None:
            return
        at = self.screen_point(self._target)
        to = (at.x(), at.y())
        if self._base is not None and (self._dragged is None or self._dragged.band):
            base = self.screen_point(self._base)
            out.items.append(Stroke(((base.x(), base.y()), to), text, 1.0, dashed=True))
        if self._snap is not None:
            self._snap_items(out, self._snap.kind, at)
        elif self._tracked is not None:
            self._tracked_items(out, self._tracked)

    def _dynamic_items(self, out: Overlay, text: RGBA) -> None:
        """Dynamic Input beside the cursor: the command's prompt, and the
        fields at a point prompt."""
        self._prompt_box = None
        at = self.screen_point(self._target) if self._target is not None else None
        pointer = self.pointer_input if at is not None else None
        tip = self.prompt_tip
        anchor = self.crosshair_at or at
        if anchor is None or (tip is None and pointer is None):
            return
        settings = self.drafting.dynamic_input if self.drafting is not None else DynamicInput()
        band = self._band_of(pointer, at, text) if pointer is not None and at is not None else None
        self._prompt_box = dynamic_input_items(
            out,
            self._look(settings.size, settings.transparency),
            (anchor.x(), anchor.y()),
            (float(self.width()), float(self.height())),
            tip,
            pointer,
            self._pointer_live(pointer) if pointer is not None else (),
            self.document.units.angle_type == "decimal_degrees",
            band,
        )

    def _look(self, size: int, transparency: int) -> TooltipLook:
        """The tooltips' look, kept until the font or the theme changes."""
        look = self._looks.get((size, transparency))
        if look is None:
            look = TooltipLook(self.font(), self.palette(), size, transparency)
            self._looks = {(size, transparency): look}
        return look

    def _snap_items(self, out: Overlay, kind: str, at: QPointF) -> None:
        """A snap's marker at ``at`` and its tooltip by the crosshair."""
        if self._autosnap.marker:
            size = self._autosnap.marker_size
            out.items.extend(marker(kind, (at.x(), at.y()), size, rgba(self._marker), 2.0))
        if self._autosnap.tooltip:
            self._tooltip_items(out, self.crosshair_at or at, snap_name(kind))

    def _tooltip_items(self, out: Overlay, anchor: QPointF, text: str) -> None:
        """AutoSnap's tooltip: ``text`` in a box below and to the right of
        ``anchor``, the other side where the view ends, in the theme's
        tooltip colors."""
        settings = self.drafting.dynamic_input if self.drafting is not None else DynamicInput()
        own = bool(settings.tooltips)  # DYNTOOLTIPS: these take the look too
        look = self._look(settings.size, settings.transparency) if own else self._look(0, 0)
        width = look.metrics.horizontalAdvance(text) + 2 * TOOLTIP_PADDING
        height = look.metrics.height() + 2 * TOOLTIP_PADDING
        dx, dy = TOOLTIP_OFFSET
        x, y = anchor.x() + dx, anchor.y() + dy
        if x + width > self.width():
            x = anchor.x() - dx - width
        if y + height > self.height():
            y = anchor.y() - dy - height
        tooltip_box(out, look, (x, y, width, height), text)

    def _aperture_items(self, out: Overlay, at: QPointF) -> None:
        """The aperture box round the crosshair at a point prompt with
        snaps on, when AutoSnap shows it (APBOX)."""
        snaps = self.drafting.active_snaps() if self.drafting is not None else ()
        if not (self._asking and self._autosnap.aperture_box and snaps):
            return
        r = self._autosnap.aperture
        color = rgba(crosshair_color(self._crosshair, QColor(*self.view.background)))
        box = rectangle((at.x() - r, at.y() - r), (at.x() + r, at.y() + r))
        out.items.append(Stroke(box, color, 1.0, closed=True, crisp=True))

    def _acquired_items(self, out: Overlay) -> None:
        """A small plus on each acquired point, and the Parallel glyph where
        a line was acquired, as AutoCAD's."""
        color = rgba(self._marker)
        r = ACQUIRED_PIXELS
        for item in self._tracker.acquired:
            if isinstance(item, AcquiredPoint):
                q = self.screen_point(item.point)
                x, y = q.x(), q.y()
                out.items.append(Stroke(((x - r, y), (x + r, y)), color, 1.0))
                out.items.append(Stroke(((x, y - r), (x, y + r)), color, 1.0))
            else:
                q = self.screen_point(item.at)
                size = self._autosnap.marker_size
                out.items.extend(marker("PAR", (q.x(), q.y()), size, color, 1.5))

    def _tracked_items(self, out: Overlay, tracked: Tracked) -> None:
        """The alignment paths, dotted, through the tracked point to the
        view's edge; a small cross on the point; the tooltip."""
        color = rgba(self._marker)
        at = self.screen_point(tracked.point)
        far = float(self.width() + self.height())
        for path in tracked.paths:
            if isinstance(path, LinePath):
                o = self.screen_point(path.origin)
                dx, dy = at.x() - o.x(), at.y() - o.y()
                length = math.hypot(dx, dy)
                if length == 0.0:
                    continue
                end = (at.x() + dx / length * far, at.y() + dy / length * far)
                out.items.append(Stroke(((o.x(), o.y()), end), color, 1.0, dashed=True))
            else:
                out.items.append(
                    Stroke(self._arc_path_pixels(path, tracked.point), color, 1.0, dashed=True)
                )
        r = ACQUIRED_PIXELS
        x, y = at.x(), at.y()
        out.items.append(Stroke(((x - r, y - r), (x + r, y + r)), color, 1.0))
        out.items.append(Stroke(((x - r, y + r), (x + r, y - r)), color, 1.0))
        self._tooltip_items(out, at, tracking_label(tracked, self.document.units))

    def _arc_path_pixels(self, path: ArcPath, point: Point) -> tuple[tuple[float, float], ...]:
        """An arc's extension from its end to ``point``, round its circle."""
        cx, cy = path.center
        start = math.atan2(path.end[1] - cy, path.end[0] - cx)
        stop = math.atan2(point[1] - cy, point[0] - cx)
        sweep = (stop - start + math.pi) % math.tau - math.pi
        steps = max(2, math.ceil(abs(sweep) / (math.pi / 36)))
        pixels = []
        for i in range(steps + 1):
            angle = start + sweep * i / steps
            q = self.screen_point(
                (cx + path.radius * math.cos(angle), cy + path.radius * math.sin(angle))
            )
            pixels.append((q.x(), q.y()))
        return tuple(pixels)

    def screen_point(self, point: Point) -> QPointF:
        """Where a point of the XY plane is seen, in logical pixels, in any
        view: the rubber band's and the snap marker's place."""
        ratio = self.devicePixelRatioF()
        x, y = self.view.plane_to_screen(*point)
        return QPointF(x / ratio, y / ratio)

    def _follow_cursor(self, position: QPointF) -> None:
        """The point of the XY plane under the cursor, for the status bar
        and typed distances; none where the view sees the plane edge on."""
        point = self.view.plane_point(*self._physical(position))
        if point is None:
            return
        if self.drafting is not None:
            self.drafting.cursor = point
        self.cursor_moved.emit(*point)

    def _plane_transform(self, origin: Point) -> QTransform:
        """The XY plane, from ``origin``, to physical pixels: affine in
        every view."""
        x, y = origin
        ox, oy = self.view.plane_to_screen(x, y)
        xx, xy = self.view.plane_to_screen(x + 1.0, y)
        yx, yy = self.view.plane_to_screen(x, y + 1.0)
        return QTransform(xx - ox, xy - oy, yx - ox, yy - oy, ox, oy)

    def _pan_pixels(self, dx: float, dy: float) -> None:
        """Moves the view, in logical pixels."""
        ratio = self.devicePixelRatioF()
        self.view.pan(dx * ratio, dy * ratio)
        self._moved()

    def _shown_grips(self) -> tuple[CadGrip, ...]:
        """The grips drawn and clicked: none outside the plan, for now. Of a
        table's, those with room beside the one before them."""
        if not self.in_plan:
            return ()
        if self.view.entered is not None:
            # What the viewport entered does not show has none.
            grips = tuple(
                grip
                for grip in self._grips
                if self.view.shows_at(*self.view.to_screen(*grip.point))
            )
        else:
            grips = self._grips
        if all(grip.kind != "TBL" for grip in grips):
            return grips
        apart = (2 * GRIP_PIXELS + 2) * self.devicePixelRatioF()
        shown: list[CadGrip] = []
        last = (math.inf, math.inf)
        for grip in grips:
            if grip.kind in ("TBL", "INS"):
                at = self.view.to_screen(*grip.point)
                if grip.kind == "TBL" and grip != self._hot and math.dist(at, last) < apart:
                    continue
                last = at
            shown.append(grip)
        return tuple(shown)

    def _physical(self, point: QPointF) -> tuple[float, float]:
        ratio = self.devicePixelRatioF()
        return point.x() * ratio, point.y() * ratio

    def _redraw(self) -> None:
        self._dirty = True
        self._outlines_kept.clear()
        self.update()
        self.redrawn.emit()

    # The GPU (ADR 0034)

    @property
    def gpu(self) -> tuple[str, str, str] | None:
        """``(backend, adapter, device_type)`` while the GPU presents."""
        return self.view.gpu if self._gpu else None

    def set_gpu(
        self,
        backend: str | None,
        antialias: bool = False,
        adapter: tuple[int, str] | None = None,
    ) -> None:
        """Draws with the GPU on ``backend``, with the graphics card
        ``adapter`` (its index in the backend's list and its name) or the
        one the backend prefers, 4x antialiased when asked, or on the CPU
        when ``backend`` is None; at once, shown or not."""
        if (backend, antialias, adapter) == (self._gpu_backend, self._antialias, self._gpu_adapter):
            return
        self._detach_gpu()
        self._gpu_backend, self._antialias, self._gpu_adapter = backend, antialias, adapter
        self._set_native(backend is not None)
        if backend is not None and self.isVisible():
            self._attach_gpu()
        self._redraw()

    def _attach_gpu(self) -> None:
        backend = self._gpu_backend
        if backend is None:
            return
        system = window_system()
        display = _x11_display() if system == "x11" else 0
        if system is None or display is None:
            self._gpu_failed("the GPU viewport needs Qt on X11, Windows or macOS")
            return
        try:
            adapter = self.view.attach_window(
                backend, display, int(self.winId()), self._antialias, system, self._gpu_adapter
            )
        except (RuntimeError, ValueError) as error:
            self._gpu_failed(str(error))
            return
        self._gpu = True
        self._reattach = False
        self._presented = False
        self._watch_surface()
        _log.info("viewport presented by the GPU: %s", adapter)
        self._redraw()

    def _watch_surface(self) -> None:
        """Lets go of the GPU just before Qt destroys the native window it
        presents to, however that comes: the widget or a window holding it
        deleted, the application quitting with or without its event loop,
        the widget moved to another window. A swapchain must not outlive its
        window: NVIDIA's driver crashes when it does (ADR 0034)."""
        self._unwatch_surface()
        window = self.windowHandle()
        if window is not None:
            self._surface_watch = _SurfaceWatch(window, self._surface_going, self._expose_wait.stop)

    def _unwatch_surface(self) -> None:
        if self._surface_watch is not None:
            self._surface_watch.stop()
            self._surface_watch = None

    def _surface_going(self) -> None:
        if self._gpu:
            self._detach_gpu()
            self._reattach = True

    def _detach_gpu(self) -> None:
        self._unwatch_surface()
        if self._gpu:
            self.view.detach_window()
            self._gpu = False
        # A widget deleted loses its children, this timer among them, before
        # its native window.
        with contextlib.suppress(RuntimeError):
            self._expose_wait.stop()

    def _gpu_failed(self, reason: str) -> None:
        """Back to the CPU rasterizer in this widget, for this session."""
        _log.warning("the GPU viewport stopped, drawing on the CPU: %s", reason)
        self._detach_gpu()
        self._gpu_backend = None
        self._set_native(False)
        self._redraw()
        self.gpu_stopped.emit(reason)

    def _set_native(self, on: bool) -> None:
        for attribute in (
            Qt.WidgetAttribute.WA_NativeWindow,
            Qt.WidgetAttribute.WA_PaintOnScreen,
            Qt.WidgetAttribute.WA_NoSystemBackground,
        ):
            if attribute != Qt.WidgetAttribute.WA_NativeWindow or on:
                self.setAttribute(attribute, on)

    def _render(self) -> None:
        self._pixels = self.view.render(self.devicePixelRatioF())
        image = QImage(
            self._pixels,
            self.view.width,
            self.view.height,
            QImage.Format.Format_RGBA8888_Premultiplied,
        )
        image.setDevicePixelRatio(self.devicePixelRatioF())
        self._image = image
        self._dirty = False


class _SurfaceWatch(QObject):
    """Calls ``going`` when ``window``'s native surface is about to be
    destroyed, the moment Qt says so (QPlatformSurfaceEvent), before the
    window goes; and ``exposed`` when it is exposed, before Qt paints it
    for that. A child of the window, which outlives that event: a
    widget deletes its children before its native window."""

    def __init__(
        self, window: QWindow, going: Callable[[], None], exposed: Callable[[], None]
    ) -> None:
        super().__init__(window)
        self._window = window
        self._going = going
        self._exposed = exposed
        window.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if (
            isinstance(event, QPlatformSurfaceEvent)
            and event.surfaceEventType()
            == QPlatformSurfaceEvent.SurfaceEventType.SurfaceAboutToBeDestroyed
        ):
            self._going()
        elif event.type() == QEvent.Type.Expose and self._window.isExposed():
            self._exposed()
        return False

    def stop(self) -> None:
        """Watches no more; safe from within ``going``."""
        with contextlib.suppress(RuntimeError):  # the window already deleted
            self._window.removeEventFilter(self)
        self.deleteLater()


def _world_transform(
    kind: str, base: Point, target: Point, reference: float | None = None
) -> QTransform | None:
    """The transform of the XY plane a drag from ``base`` to ``target``
    applies: moving, rotating, scaling or mirroring about the line between
    them. With a ``reference`` (ROTATE's and SCALE's Reference), a rotation
    turns from that angle and a scale divides by that length. None where
    they coincide and only a move has a meaning."""
    (bx, by), (tx, ty) = base, target
    if kind == "move":
        return QTransform.fromTranslate(tx - bx, ty - by)
    distance = math.dist(base, target)
    if distance == 0.0:
        return None  # no direction, no factor
    t = QTransform()
    t.translate(bx, by)
    direction = math.atan2(ty - by, tx - bx)
    if kind == "rotate":
        t.rotateRadians(direction - (reference or 0.0))
    elif kind == "scale":
        factor = distance / reference if reference else distance
        t.scale(factor, factor)
    else:  # mirror about the line from base to target
        t.rotateRadians(direction)
        t.scale(1.0, -1.0)
        t.rotateRadians(-direction)
    t.translate(-bx, -by)
    return t


def _opens_scales(grip: CadGrip) -> bool:
    """Whether it is a viewport's that opens its scales, not one to drag."""
    return grip.kind == "VP" and grip.vertex_index is None


def _distance(a: QPointF, b: QPointF) -> float:
    return float(((a.x() - b.x()) ** 2 + (a.y() - b.y()) ** 2) ** 0.5)


def _logical(path: list[tuple[float, float]], ratio: float) -> tuple[tuple[float, float], ...]:
    """A path in physical pixels, as the view gives it, in logical pixels.
    At a ratio of one the points are those already: no copy point by point."""
    if ratio == 1.0:
        return tuple(path)
    return tuple((x / ratio, y / ratio) for x, y in path)


#: The window systems the GPU presents to, by Qt's platform name (ADR 0034
#: D1). On Wayland Qt runs on XWayland when the GPU draws (application.py):
#: PySide6 does not give a window's ``wl_surface``.
WINDOW_SYSTEMS: dict[str, Literal["x11", "win32", "appkit"]] = {
    "xcb": "x11",
    "windows": "win32",
    "cocoa": "appkit",
}


def window_system() -> Literal["x11", "win32", "appkit"] | None:
    """The window system the GPU would present to, by the platform Qt runs
    on; None where it cannot present yet."""
    app = QGuiApplication.instance()
    if not isinstance(app, QGuiApplication):
        return None
    return WINDOW_SYSTEMS.get(app.platformName())


def _x11_display() -> int | None:
    """Qt's ``Display*`` when it runs on X11 (xcb), else None. PySide6 has
    the X11 interface only in its Linux build, so it is looked up, never
    named: on Windows and macOS there is nothing to find."""
    app = QGuiApplication.instance()
    if not isinstance(app, QGuiApplication) or app.platformName() != "xcb":
        return None
    x11 = getattr(QNativeInterface, "QX11Application", None)
    native = app.nativeInterface()
    if x11 is None or not isinstance(native, x11):
        return None
    display = int(native.display())
    return display or None


def _gpu_backend() -> str | None:
    """The backend opted into with ``GPU_VIEWPORT_ENV``, if any."""
    name = os.environ.get(GPU_VIEWPORT_ENV, "").strip()
    return name or None
