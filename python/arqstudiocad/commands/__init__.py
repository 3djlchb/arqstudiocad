"""User commands (contract §5, ADR 0006, ADR 0013 D5.4).

A command is a generator: it yields a :class:`Prompt`, receives what the
user typed, and goes on until it returns. It may also yield
:class:`Background` work (opening, saving): the runner hands it to a
:class:`Worker` thread and sends the result back, on the caller's thread,
when it is done; without a worker it runs at once. The :class:`CommandRunner` drives
it from the command window, publishes ``CommandStarted``, ``CommandPrompt``,
``CommandMessage``, ``CommandFinished`` and ``CommandCancelled``, and turns
Esc into cancellation. Commands reach the drawing only through the
:class:`~arqstudiocad.session.Session` and the interface only through the
:class:`UiServices` protocol; they never touch widgets.

Command names, aliases and option keys are English and always work, in
every language; ``_LINE`` forces the English name (ADR 0006). The active
language may add names of its own (``LINEA``), found after the English ones
(ADR 0016 D9).
"""

import logging
import math
from collections.abc import Callable, Generator, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

from arqstudiocad.commands.aliases import AliasRow, AliasSettings
from arqstudiocad.core import (
    CadBlockData,
    CadBlockTable,
    CadChangeSet,
    CadDocument,
    CadError,
    CadLayout,
    CadObjectScales,
    CadUnits,
)
from arqstudiocad.currencies import CurrencyRegister
from arqstudiocad.events import (
    CommandCancelled,
    CommandFinished,
    CommandMessage,
    CommandPrompt,
    CommandStarted,
    Drag,
    EventBus,
    WorkFinished,
    WorkStarted,
)
from arqstudiocad.i18n import (
    command_display_name,
    current_language,
    fold_name,
    localized_commands,
    tr,
)
from arqstudiocad.layout_making import DEFAULT_PAPER, ChosenLayouts, DrawLayout, GivenPaper
from arqstudiocad.object_scales import ObjectScalesEdit
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.points import (
    SPATIAL_SNAPS,
    PointSyntaxError,
    dropped_z,
    ortho,
    parse_point,
    parse_point3,
    point_helper_key,
    snap_key,
)
from arqstudiocad.scale_lists import ScaleListEdit
from arqstudiocad.session import Session
from arqstudiocad.snapping import PLAIN_AXES, snap_axes
from arqstudiocad.tables import TableDialogState

if TYPE_CHECKING:
    from arqstudiocad.commands.hatch_editing import HatchShown
    from arqstudiocad.hatch_patterns import HatchPattern
    from arqstudiocad.hatch_settings import Filling
    from arqstudiocad.page_setups import PageAsked, PageTools
    from arqstudiocad.pattern_drafts import PatternDraft
    from arqstudiocad.plot_asking import PlotAnswer, PlotDraft, PlotTools
    from arqstudiocad.plot_table_tools import TableTools
    from arqstudiocad.plotting import Glyphs
    from arqstudiocad.sheet_templates import SheetAsked

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class BlockClash:
    """A block of a template whose name the drawing uses for other contents
    (ADR 0025 D6): what the clash dialog shows of it."""

    #: Its name in the template.
    name: str
    #: Where it comes from, and where it would go: the dialog shows both.
    template: CadDocument
    drawing: CadDocument
    #: The drawing's block of that name, as the drawing spells it.
    drawing_name: str
    #: Either is dynamic: until the parametric engine only the drawing's
    #: can be used (maintainer, 2026-10-25).
    dynamic: bool
    #: A free name to copy it under, proposed for "Copy with another name".
    suggested: str


@dataclass(frozen=True, slots=True)
class ClashChoice:
    """What to do with a clashing block: ``"keep"`` the drawing's,
    ``"redefine"`` it from the template, or ``"rename"`` the copy to
    ``name``."""

    action: Literal["keep", "redefine", "rename"]
    name: str = ""


@dataclass(frozen=True, slots=True)
class Picked:
    """One object picked at an entity prompt: which, where it was picked,
    and whether Shift was held (TRIM's shift-select extends instead)."""

    entity_id: int
    point: tuple[float, float]
    shift: bool = False


@dataclass(frozen=True, slots=True)
class PickedPath:
    """A fence or crossing rectangle used by a multiple-entity prompt."""

    points: tuple[tuple[float, float], ...]
    shift: bool = False
    crossing: bool = False


@dataclass(frozen=True, slots=True)
class Option:
    """A prompt option: typed by its English ``key``, shown translated with
    the key visible, as ``Extents(E)``."""

    key: str
    label: str

    def shown(self) -> str:
        if self.label.upper() == self.key.upper():
            return self.label  # "3P", not "3P(3P)"
        return f"{self.label}({self.key})"


@dataclass(frozen=True, slots=True)
class Prompt:
    """What a command asks for.

    ``kind`` is ``"option"`` (one of ``options``, by key), ``"text"`` (any
    text, e.g. a file name), ``"point"`` (typed as AutoCAD reads points,
    or picked in the viewport; the command receives an ``(x, y)`` tuple, or
    an option's key), ``"distance"`` (a positive number, typed, or the
    distance from ``base`` to a point typed or picked; the command receives
    a float), ``"angle"`` (degrees, typed, or the direction from ``base``
    to a point; the command receives radians, ADR 0010), ``"number"`` (a
    number greater than zero, only typed: an area; zero too or any sign when
    the prompt says so; the command receives a float), ``"select"``
    (the viewport selects; Enter sends ``None``, an option its key) or
    ``"entity"`` (one object, picked in the viewport or under a typed
    point; the command receives a :class:`Picked`).
    ``base`` is the last point, for relative input, ORTHO and the rubber
    band; ``drag`` what follows the cursor. An empty answer takes
    ``default`` when there is one; else an ``optional`` point prompt
    receives ``None`` (Enter ends LINE), and any other prompt but a
    selection ends the command, as AutoCAD's (CIRCLE's center point).
    """

    message: str
    kind: Literal["option", "text", "point", "distance", "angle", "number", "select", "entity"] = (
        "text"
    )
    options: tuple[Option, ...] = ()
    default: str | None = None
    base: tuple[float, float] | None = None
    optional: bool = False
    drag: Drag | None = None
    #: A number prompt that takes zero too (a fillet radius: none), or any
    #: sign (an elevation).
    zero: bool = False
    signed: bool = False
    multiple: bool = False
    polygon: tuple[tuple[float, float], ...] = ()
    #: How ``polygon`` is drawn: a window polygon's blue and solid, a
    #: crossing polygon's green and dashed, a fence's green, dashed and open.
    outline: Literal["window", "crossing", "fence"] = "crossing"
    #: A select prompt's: whether selecting removes (the Remove option).
    remove: bool = False
    #: Read-only XYZ input for ID; ordinary point prompts remain XY.
    spatial: bool = False
    #: A point prompt that picks a tiled viewport (-VPORTS Join, ADR 0052
    #: D5): a click in another viewport makes it current and answers too.
    viewport: bool = False
    #: An angle prompt's: the direction, radians, a point's direction from
    #: the base is measured from (ELLIPSE's arc angles, from its first
    #: axis); a typed angle is already measured from it. None: from the
    #: drawing's ANGBASE for an ``amount``, from East for an orientation.
    angle_base: float | None = None
    #: An angle prompt's: whether it asks for a rotation amount, a relative
    #: angle (AutoLISP's getangle: ROTATE's angle, an angle to fill), rather
    #: than an orientation, an absolute direction (getorient: a text's
    #: rotation). Typed, both are read from ANGBASE in ANGDIR's sense; an
    #: amount is sent measured from ANGBASE, counterclockwise, an
    #: orientation from East (ADR 0053 D5).
    amount: bool = False
    #: A distance, angle or measured number prompt's default, as sent on
    #: Enter: exact, whatever its shown text rounds (``default``).
    value: float | None = None
    #: More answers, listed only in the menu of a right click: the scales
    #: a view may be placed at (ADR 0072 D4).
    menu: tuple[Option, ...] = ()
    #: A number prompt's: what its number measures, which it is shown and
    #: typed in: a plain number (a count, a scale, an area), a length (a
    #: fillet radius, a spacing), an angle's size (a chamfer angle) or a
    #: direction (a block's rotation), in the drawing's units (ADR 0053).
    measure: Literal["number", "length", "angle", "direction"] = "number"

    @property
    def picks(self) -> bool:
        """Whether a point picked in the viewport answers it."""
        return self.kind in ("point", "distance", "angle")

    def shown(self, units: CadUnits | None = None) -> str:
        """The prompt as the command window shows it; a distance or an
        angle default in ``units``, the drawing's, with its precision
        (ADR 0053 D4), AutoCAD's metric defaults without them."""
        text = self.message
        if self.options:
            text += " [" + "/".join(o.shown() for o in self.options) + "]"
        default = self._default_text(units or CadUnits())
        if default:
            text += f" <{default}>"
        return text + ":"

    def tip(self, units: CadUnits | None = None) -> str:
        """The prompt as it shows beside the cursor (ADR 0062 delivery 3):
        without its options, which the Down arrow opens as a menu."""
        default = self._default_text(units or CadUnits())
        return f"{self.message} <{default}>" if default else self.message

    def _default_text(self, units: CadUnits) -> str | None:
        """The default as shown: a distance or angle ``value`` written in
        ``units`` so that typing it back gives it (ADR 0053 D5), anything
        else as it is."""
        if self.value is None or not math.isfinite(self.value):
            return self.default
        if self.kind == "number":
            return self._measured_text(self.value, units)
        if self.kind == "distance":
            return units.length_text(self.value)
        if self.kind != "angle":
            return self.default
        if self.amount:
            # Typed, an amount is read from ANGBASE in ANGDIR's sense: its
            # size, signed as ANGDIR turns.
            return units.angle_text(-self.value if units.clockwise else self.value, direction=False)
        return units.angle_text(self.value)

    def _measured_text(self, value: float, units: CadUnits) -> str | None:
        """A number prompt's default as what it measures writes it."""
        if self.measure == "length":
            return units.length_text(value)
        if self.measure == "angle":
            return units.angle_text(value, direction=False)
        if self.measure == "direction":
            return units.angle_text(value)
        return self.default

    def read(self, typed: str, units: CadUnits) -> float | None:
        """A number prompt's ``typed`` answer, read as what it measures
        is: a length or an angle in the drawing's units, radians for an
        angle; None if it is not one."""
        if self.measure == "length":
            return units.parse_length(typed)
        if self.measure == "angle":
            return units.parse_angle(typed, direction=False)
        if self.measure == "direction":
            return units.parse_angle(typed)
        return _number(typed)


@dataclass(frozen=True, slots=True)
class Background:
    """Work too long for the interface thread (reading or writing a file).
    Yield it to get what ``task`` returns, or have its exception raised at
    the ``yield``. It cannot be interrupted: Esc waits for it."""

    task: Callable[[], Any]
    message: str


@dataclass(frozen=True, slots=True)
class Outcome:
    """How background work ended: its value, or the exception it raised."""

    value: Any = None
    error: Exception | None = None


class Worker(Protocol):
    """Runs background work and calls ``done`` on the thread that asked."""

    def run(self, task: Callable[[], Any], done: Callable[[Outcome], None]) -> None: ...


type Answer = str
type CommandScript = Generator[Prompt | Background, Any, None]


class ViewControl(Protocol):
    """What commands may do with the view of a document."""

    @property
    def in_plan(self) -> bool:
        """Whether the viewport shows the model's XY plane from above."""
        ...

    def zoom_extents(self) -> bool: ...
    def zoom(self, factor: float) -> None: ...
    def set_panning(self, on: bool) -> None:
        """Pans with the left button until turned off (PAN, ADR 0050 D4)."""
        ...

    def set_zooming(self, on: bool) -> None:
        """Zooms in real time with the left button until turned off
        (RTZOOM)."""
        ...

    def set_orbiting(self, on: bool) -> None:
        """Orbits with the left button until turned off (3DORBIT, ADR 0050
        D7)."""
        ...

    def set_view(self, name: str) -> None:
        """Sees the model from a preset view (ADR 0030): ``"top"`` (the
        plan), ``"bottom"``, ``"front"``, ``"back"``, ``"left"``,
        ``"right"``, ``"swiso"``, ``"seiso"``, ``"neiso"`` or
        ``"nwiso"``."""
        ...

    def frame(self) -> tuple[tuple[float, float, float], tuple[float, float], float, float]:
        """What is shown, as a named view keeps it (ADR 0051): the
        direction it is seen from, the middle on the view's plane, and
        the height and width shown."""
        ...

    def show_frame(
        self, frame: tuple[tuple[float, float, float], tuple[float, float], float, float]
    ) -> None:
        """Shows again what :meth:`frame` said, seen from where it is."""
        ...

    def seen_point(self, point: tuple[float, float]) -> tuple[float, float]:
        """Where a point of the XY plane is on the view's plane, as its
        middle is said."""
        ...

    def picture(
        self, corner: tuple[float, float], opposite: tuple[float, float]
    ) -> tuple[int, int, bytes] | None:
        """What is drawn in a rectangle of the XY plane, as on paper: its
        width and height in pixels, and them, RGBA; None when it is out of
        sight."""
        ...

    @property
    def maximized(self) -> bool:
        """Whether a viewport of the layout takes the whole view (VPMAX, ADR
        0072 D4)."""
        ...

    def maximize(self) -> bool:
        """Has the viewport entered take the whole view, until it is left;
        whether one takes it."""
        ...

    def see_named(self, name: str) -> bool:
        """Shows the drawing's named view ``name`` (ADR 0051); whether
        there was one to show."""
        ...

    @property
    def visual_style(self) -> str:
        """The viewport's visual style (ADR 0057), by the name kept here:
        ``"2dwireframe"``, ``"wireframe"``, ``"shaded"``..."""
        ...

    def set_visual_style(self, style: str) -> None:
        """Shows the viewport in a visual style already built, keeping it
        in the drawing."""
        ...


#: What the Block Definition dialog does with the objects (ADR 0023 D2a).
type BlockObjectsChoice = Literal["retain", "convert", "delete"]
#: Why the Block Definition dialog closed: OK, to pick on screen, or to
#: edit the drawing's currencies (ADR 0027 step 4b).
type BlockDialogAction = Literal["ok", "pick_point", "select_objects", "currencies"]
#: Why the Boundary Creation dialog closed (ADR 0066 D5): OK, or to pick
#: the internal points, select the closed objects themselves (as HATCH's
#: Select objects) or select a new boundary set.
type BoundaryDialogAction = Literal["ok", "pick_points", "select_objects", "new_set"]
#: Why the Drawing Units dialog closed: OK, or to pick the base angle in
#: the drawing (Direction Control's Pick an Angle, ADR 0053 D6).
type UnitsDialogAction = Literal["ok", "pick_angle"]


@dataclass(frozen=True, slots=True)
class BlockDefinitionState:
    """What the Block Definition dialog holds (ADR 0023 D2a), kept while it
    closes to pick the base point, select objects or edit the currencies,
    and opens again. ``objects`` None is the choice the interface
    remembers. ``data`` is the Budget data section's (ADR 0027 step 4b):
    empty data leaves a redefined block's data as it is; ``data_shown``
    whether the section is unfolded."""

    name: str = ""
    description: str = ""
    base: tuple[float, float] = (0.0, 0.0)
    base_on_screen: bool = False
    ids: tuple[int, ...] = ()
    objects_on_screen: bool = False
    objects: BlockObjectsChoice | None = None
    scale_uniformly: bool = False
    explodable: bool = True
    units: int = 0
    open_editor: bool = False
    data: CadBlockData = field(default_factory=CadBlockData)
    data_shown: bool = False


@dataclass(frozen=True, slots=True)
class BoundaryState:
    """What the Boundary Creation dialog holds (BOUNDARY, ADR 0066 D5):
    island detection, regions or polylines, and whether the boundary set
    is the existing one (``has_set``: there is one to choose) or the
    current viewport."""

    islands: bool = True
    regions: bool = False
    existing: bool = False
    has_set: bool = False


class UiServices(Protocol):
    """Dialogs and views the interface provides; commands never build them."""

    def choose_open_path(self) -> Path | None: ...
    def choose_template_path(self) -> Path | None:
        """A template or drawing whose blocks the Blocks palette shows
        (ADR 0025 D7); None if it was cancelled."""
        ...

    def choose_save_path(self, suggested: str) -> Path | None: ...
    def choose_budget_export_path(self, suggested: str) -> Path | None:
        """Where to export the budget, an Excel or CSV file, starting from
        ``suggested`` (ADR 0028 D6); None if it was cancelled."""
        ...

    def choose_table_export_path(self, suggested: str) -> Path | None:
        """Where to export a table, an Excel or CSV file, starting from
        ``suggested`` (ADR 0069 D8); None if it was cancelled."""
        ...

    def choose_plot_style_files(self) -> list[Path]:
        """The ``.ctb`` files to bring to the user's plot style tables, one
        or several of a folder (ADR 0074 D2); none if it was cancelled."""
        ...

    def choose_mass_report_path(self, suggested: str) -> Path | None:
        """Where to write MASSPROP's analysis, a ``.mpr`` file as
        AutoCAD's, starting from ``suggested``; None if it was cancelled."""
        ...

    def ask_save_changes(self, name: str) -> Literal["yes", "no", "cancel"]: ...
    def report_recovered(self, name: str, problems: Sequence[str]) -> None:
        """Warns that ``name`` was damaged and opened by recovery."""
        ...

    def ask_overwrite_damaged(self, name: str) -> Literal["overwrite", "save_as", "cancel"]:
        """Whether to replace ``name``, the damaged file a drawing was
        recovered from, save elsewhere, or cancel."""
        ...

    def ask_accept_losses(self, name: str, losses: Sequence[str]) -> bool:
        """Whether to save ``name`` although it would lose ``losses``."""
        ...

    def report_block_name_taken(self, name: str) -> None:
        """Says the drawing already has a block called ``name``: BLOCK asks
        for another name (maintainer, 2026-10-25)."""
        ...

    def ask_block_name_in_template(self, name: str, template: str) -> bool:
        """Whether to go on making block ``name``, which the loaded template
        ``template`` also has (True), or type another name (False)."""
        ...

    def choose_block_to_edit(self, document: CadDocument, chosen: str | None) -> str | None:
        """A block of ``document`` to open in the block editor, chosen in the
        Edit Block Definition dialog with ``chosen`` selected first (BEDIT,
        a double click on a block); None if it was cancelled."""
        ...

    def define_block(
        self, document: CadDocument, state: BlockDefinitionState
    ) -> tuple[BlockDialogAction, BlockDefinitionState] | None:
        """The Block Definition dialog over ``document``, filled from
        ``state`` (BLOCK, ADR 0023 D2a): why it closed and what it holds
        then; None if it was cancelled."""
        ...

    def ask_redefine_block(self, name: str, references: int) -> bool:
        """Whether to redefine block ``name`` of the drawing, whose
        ``references`` will change (BLOCK's dialog, ADR 0023 D2a)."""
        ...

    def rename_block(self, document: CadDocument, chosen: str | None) -> tuple[str, str] | None:
        """A block of ``document`` and its new name, chosen in the Rename
        dialog with ``chosen`` selected first (RENAME, ADR 0025 step 8c);
        None if it was cancelled."""
        ...

    def purge_blocks(self, document: CadDocument) -> tuple[list[str], bool] | None:
        """The unused blocks of ``document`` to purge, and whether to purge
        nested items, chosen in the Purge dialog (PURGE, ADR 0025 step 8e);
        None if it was closed."""
        ...

    def ask_purge_block(self, name: str) -> bool:
        """Whether to purge block ``name`` from the drawing (the Blocks
        palette's Purge)."""
        ...

    def edit_units(
        self, units: CadUnits, direction: bool
    ) -> tuple[UnitsDialogAction, CadUnits] | None:
        """The Drawing Units dialog filled from ``units`` (UNITS, ADR 0053
        D6), its Direction Control open first when ``direction``: why it
        closed and the units it holds then; None if it was cancelled."""
        ...

    def create_boundary(
        self, state: BoundaryState
    ) -> tuple[BoundaryDialogAction, BoundaryState] | None:
        """The Boundary Creation dialog filled from ``state`` (BOUNDARY,
        ADR 0066 D5): why it closed and what it holds then; None if it was
        cancelled."""
        ...

    def insert_table(
        self,
        document: CadDocument,
        state: TableDialogState,
        report: Callable[[CadChangeSet], object],
    ) -> TableDialogState | None:
        """The Insert Table dialog over ``document``, filled from ``state``
        (TABLE, ADR 0069 D3): what it holds on OK; None if it was
        cancelled. Its gear opens the Table Style Manager, whose changes go
        to ``report`` as they are made."""
        ...

    def configure_block_table(
        self, document: CadDocument, table: int, config: CadBlockTable
    ) -> CadBlockTable | None:
        """The Configure Block Table window over ``table``, made as
        ``config`` (BLOCKTABLE, ADR 0069 D9): how it is made on OK; None if
        it was cancelled."""
        ...

    def choose_row_block(
        self,
        document: CadDocument,
        was: str | None,
        taken: Sequence[str],
        pick: Callable[[str], str],
        cell: bool = False,
    ) -> bool:
        """The choice of another block for the row of ``was`` in a table
        made from the blocks, those ``taken`` having theirs. ``pick`` puts
        each one tried in the table and gives what stops it, or nothing.
        Whether the last one stays. With ``cell``, it is the block of a cell
        and not of a row: ``was`` is the one it draws, if any."""
        ...

    def write_table_cell(self, document: CadDocument, table: int, row: int, column: int) -> None:
        """Opens a cell of a table of ``document`` for writing, in the
        drawing, once the running command ends (TABLE, TABLEDIT, ADR 0069
        D4)."""
        ...

    def edit_point_style(self, mode: int, size: float) -> tuple[int, float] | None:
        """The Point Style dialog filled from PDMODE ``mode`` and PDSIZE
        ``size`` (PTYPE, ADR 0066 D1): the style chosen, or None if it was
        cancelled."""
        ...

    def edit_currencies(self, document: CadDocument) -> CurrencyRegister | None:
        """``document``'s currency register as edited in the Currencies
        dialog, with its principal currency and number format (CURRENCIES,
        ADR 0027 D3); None if it was cancelled."""
        ...

    def edit_block_data(
        self, document: CadDocument, name: str, field: str = ""
    ) -> CadBlockData | None:
        """Block ``name``'s data for budgets as edited in the Block Data
        dialog (BLOCKDATA, ADR 0027 step 4a), opened at ``field``, by its
        name in ``CadBlockData``; None if it was cancelled."""
        ...

    def ask_add_to_lists(self, values: Sequence[tuple[str, str]]) -> bool:
        """Whether to add ``values``, each with its list's name, to the
        drawing's lists that lack them (ADR 0060 D6)."""
        ...

    def ask_clear_block_data(self, name: str) -> bool:
        """Whether to clear block ``name``'s budget data (the Blocks
        palette's Clear block data)."""
        ...

    def choose_layout_template_path(self) -> Path | None:
        """A drawing whose layouts may be brought to another (ADR 0072
        D6); None if it was cancelled."""
        ...

    def choose_layouts(
        self, source: CadDocument, own: Sequence[Path], draw: DrawLayout
    ) -> ChosenLayouts | None:
        """The layouts to bring from ``source``, by the picture ``draw``
        gives of each, or whose are wanted instead; None if it was
        cancelled."""
        ...

    def page_setups(
        self,
        document: CadDocument,
        sheet: CadLayout,
        tools: "PageTools",
        asked: "PageAsked | None",
    ) -> "PageAsked | SheetAsked | None":
        """The Page Setup Manager, for ``sheet`` first (PAGESETUP, ADR 0074
        D11), or going on with what it ``asked`` for: what it closed for, to be
        picked in the drawing, or None when it is done. ``tools`` is what it
        does in the drawing."""
        ...

    def wants_page_setup(self) -> bool:
        """Whether the Page Setup Manager is wanted for each new layout."""
        ...

    def plot(
        self, document: CadDocument, sheet: CadLayout, draft: "PlotDraft", tools: "PlotTools"
    ) -> "PlotAnswer | None":
        """The Plot window over ``sheet``, filled from ``draft`` (PLOT, ADR 0074
        D1): what it closed for; None if it was cancelled. ``tools`` is what
        it may do in the drawing meanwhile."""
        ...

    def manage_plot_styles(self, tools: "TableTools") -> str:
        """The window that keeps the plot style tables (STYLESMANAGER, ADR
        0074 D3): what to say of what was done, empty for nothing."""
        ...

    def open_file(self, path: Path) -> bool:
        """Opens ``path`` with the computer's program for it; whether there
        is one."""
        ...

    def ask_scale_unit(self, document: CadDocument) -> int | Literal["units"] | None:
        """What a unit of the model is, for its scales, hatches and new
        layouts (ADR 0073 D10), as INSUNITS numbers it; ``"units"`` to correct the
        drawing's units instead; None without an answer."""
        ...

    def edit_scale_list(self, document: CadDocument) -> ScaleListEdit | None:
        """The drawing's list of scales, edited in its dialog and not yet
        written (SCALELISTEDIT, ADR 0073 D2); None if it was cancelled."""
        ...

    def edit_object_scales(
        self, document: CadDocument, held: CadObjectScales
    ) -> ObjectScalesEdit | None:
        """The scales of the annotations that have ``held``, edited in their
        dialog and not yet written (OBJECTSCALE, ADR 0073 D6); None if it was
        cancelled."""
        ...

    def choose_block(self, names: Sequence[str], title: str) -> str | None:
        """One of the drawing's blocks, chosen in a window called ``title``
        (INSERT, BEDIT, ADR 0023); None if it was cancelled."""
        ...

    def resolve_block_clashes(self, clashes: Sequence[BlockClash]) -> dict[str, ClashChoice] | None:
        """A choice for each clashing block, by its name, made in the clash
        dialog (ADR 0025 D6); None if it was cancelled."""
        ...

    def edit_text(self, title: str, text: str = "") -> str | None:
        """Several lines of plain text typed in a window (MTEXT, ADR 0022
        D6); None if it was cancelled."""
        ...

    def choose_match_settings(self, chosen: frozenset[str]) -> frozenset[str] | None:
        """The properties MATCHPROP gives, checked in its Property Settings
        window, ``chosen`` checked at first; None if it was cancelled."""
        ...

    def view(self, document: CadDocument) -> ViewControl | None: ...
    def show_panel(self, name: str) -> bool:
        """Shows and raises a panel (``"layers"``…); False if there is none."""
        ...

    def show_linetype_manager(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        """Opens the current drawing's linetype manager; each change it
        makes goes to ``report`` as it is made."""
        ...

    def show_text_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        """Opens the current drawing's Text Styles dialog (STYLE, ADR 0061
        D4) until it closes; each change it makes goes to ``report`` as it
        is made."""
        ...

    def show_dimension_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        """Opens the current drawing's Dimension Style Manager (DIMSTYLE, ADR
        0059 delivery 8) until it closes; each change it makes goes to
        ``report`` as it is made."""
        ...

    def show_table_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        """Opens the current drawing's Table Style Manager (TABLESTYLE, ADR
        0069 D6) until it closes; each change it makes goes to ``report`` as
        it is made."""
        ...

    def show_hatch_patterns(
        self, draft: "PatternDraft | None" = None
    ) -> "PatternDraft | Filling | bool":
        """Opens the hatch manager (HATCHPATTERNS, ADR 0070 D2) until it
        closes, with or without a drawing; False if there is none. A draft
        when it closed to pick something in the drawing for the pattern being
        made: given back, the manager goes on with it. A pattern, a color or
        a gradient when it closed to hatch with it."""
        ...

    def show_hatching(self, making: "HatchShown | None") -> bool:
        """Shows the hatch HATCH is making, on the ribbon's Hatch tab and in
        the drawing (ADR 0070 D4), until it is given None; or those HATCHEDIT
        changes, while they are selected (D5). False when only the command
        line shows it."""
        ...

    def own_hatch_patterns(self) -> "list[HatchPattern]":
        """The hatch patterns the user keeps, in millimetres."""
        ...

    def show_options(self) -> bool:
        """Opens the Options dialog (OPTIONS, ADR 0029 D3) until it closes;
        False if there is none."""
        ...

    def show_drafting_settings(self) -> bool:
        """Opens the Drafting Settings window (DSETTINGS, milestone 02.16)
        until it closes; False if there is none."""
        ...

    def show_interface_settings(self, page: str = "") -> bool:
        """Opens Interface Settings (CUI, ADR 0055) until it closes, at
        ``page`` (``"ribbon_tabs"`` for RIBBONTABS), at its first page for
        ``""``; False if there is none (no ribbon, or no window)."""
        ...

    def show_palettes(self, page: str = "") -> bool:
        """Opens Palette Settings (PALETTES), not modal: every palette with
        a box that opens or closes it; at its Custom Palettes page for
        ``"custom"`` (CUSTOMIZE, ADR 0058 D1); False if there is none."""
        ...

    def show_start_page(self) -> bool:
        """Opens the Start tab, or brings it forward (STARTPAGE, ADR 0063
        D1); False if there is none."""
        ...


#: The commands that change how model space's tab shows the model, which a
#: layout's sheet does not do, on the paper or in a viewport (ADR 0072): its
#: tiled viewports, its views and visual styles, its grid and its snap.
MODEL_TAB_COMMANDS = frozenset(
    {
        *("-VPORTS", "-VIEW", "PLAN", "3DORBIT", "VSCURRENT", "SHADEMODE"),
        *("GRID", "SNAP", "ISODRAFT"),
    }
)


class CommandCancelledError(Exception):
    """Raised inside a command to stop it as cancelled, with a reason."""


@dataclass
class CommandContext:
    """What a running command may use (contract §5: a controlled context)."""

    session: Session
    ui: UiServices | None = None
    worker: Worker | None = None
    #: Values commands remember from one run to the next, as AutoCAD's
    #: system variables (``CIRCLERAD``: the last circle radius).
    remembered: dict[str, Any] = field(default_factory=dict)
    #: The object snap the last point answer was picked on (a snap key
    #: such as ``"END"``), or None for a typed or free point: what an
    #: associative dimension follows (ADR 0059 D4).
    snapped: str | None = None
    #: False while no drawing is in front though one is active: the start
    #: page (ADR 0063 D1). Commands that need a drawing stop then.
    drawing_shown: Callable[[], bool] = lambda: True
    #: Whether a layout's sheet is in front (ADR 0072).
    on_sheet: Callable[[], bool] = lambda: False
    #: The paper of a new layout, and of those without one: the user's
    #: (ADR 0072 D6).
    layout_paper: Callable[[], GivenPaper] = lambda: DEFAULT_PAPER
    #: The plot style tables there are: ours and the user's (ADR 0074 D2).
    plot_styles: PlotStyleLibrary = field(default_factory=PlotStyleLibrary)
    #: The folder of the user's templates of sheets (ADR 0074 D12); None
    #: keeps none.
    sheet_templates: Path | None = None
    #: How wide the default lineweight is, in millimeters: the user's.
    lineweight_default: Callable[[], float] = lambda: 0.25
    #: What the complex linetypes of a drawing draw, to plot it.
    linetype_glyphs: "Callable[[CadDocument], Glyphs]" = lambda document: []

    def message(self, text: str) -> None:
        """A line for the command window's history."""
        self.session.bus.publish(CommandMessage(text))

    def document(self) -> CadDocument:
        """The active document, or stop: there is none."""
        document = self.session.active
        if document is None:
            raise CommandCancelledError(tr("No drawing is open."))
        if not self.drawing_shown():
            raise CommandCancelledError(tr("No drawing is in front."))
        return document

    def units(self) -> CadUnits:
        """The active drawing's units, which lengths and angles are shown
        in (ADR 0053); AutoCAD's metric defaults without a drawing."""
        document = self.session.active
        return document.units if document is not None else CadUnits()

    def choose(self, message: str, options: Sequence[Option], default: str | None = None) -> Prompt:
        """A prompt for one of ``options``; yield it to get the chosen key."""
        return Prompt(message, "option", tuple(options), default)

    def ask(self, message: str, default: str | None = None, optional: bool = False) -> Prompt:
        """A prompt for any text; yield it to get the text (``""`` for Enter
        if it is ``optional``)."""
        return Prompt(message, "text", (), default, optional=optional)

    def point(
        self,
        message: str,
        base: tuple[float, float] | None = None,
        options: Sequence[Option] = (),
        default: str | None = None,
        optional: bool = False,
        drag: Drag | None = None,
        polygon: tuple[tuple[float, float], ...] = (),
        *,
        spatial: bool = False,
        outline: Literal["window", "crossing", "fence"] = "crossing",
        viewport: bool = False,
        menu: Sequence[Option] = (),
    ) -> Prompt:
        """A prompt for a point (ADR 0016 D6); yield it to get ``(x, y)``,
        or the key of one of ``options``, or ``None`` for Enter if it is
        ``optional``. ``base`` is the last point; ``drag`` follows the
        cursor from it. ``spatial`` requests read-only XYZ input for ID,
        without enabling 3D editing in other commands. ``viewport`` picks
        a tiled viewport: the command reads the current one after it.
        ``menu`` are more answers, listed only in a right click's menu."""
        return Prompt(
            message,
            "point",
            tuple(options),
            default,
            base,
            optional,
            drag,
            polygon=polygon,
            spatial=spatial,
            outline=outline,
            viewport=viewport,
            menu=tuple(menu),
        )

    def distance(
        self,
        message: str,
        base: tuple[float, float] | None,
        options: Sequence[Option] = (),
        default: float | None = None,
        drag: Drag | None = None,
        optional: bool = False,
    ) -> Prompt:
        """A prompt for a distance from ``base`` (a radius, a scale factor);
        yield it to get a positive float, the key of one of ``options``, or
        ``None`` for Enter if it is ``optional``. Without a ``base`` a point
        picked or typed is sent as it is, ``(x, y)``: the first of two that
        show a distance (SCALE's reference length)."""
        shown = None if default is None else f"{default:.10g}"
        return Prompt(
            message, "distance", tuple(options), shown, base, optional, drag, value=default
        )

    def angle(
        self,
        message: str,
        base: tuple[float, float] | None,
        default: float | None = None,
        drag: Drag | None = None,
        options: Sequence[Option] = (),
        optional: bool = False,
        angle_base: float | None = None,
        *,
        amount: bool = False,
    ) -> Prompt:
        """A prompt for an angle, typed in the drawing's angle units or
        shown by a point from ``base``; yield it to get radians, the key of
        one of ``options``, or ``None`` for Enter if it is ``optional``.
        ``default`` is in radians. An orientation is sent from East,
        counterclockwise; an ``amount`` (a rotation) from the drawing's
        ANGBASE, or from ``angle_base`` when given, as a point's direction
        is (ADR 0053 D5). Without a ``base`` a point picked or typed is sent
        as it is, ``(x, y)``: the first of two that show an angle (ROTATE's
        reference angle)."""
        shown = None if default is None else f"{math.degrees(default):.10g}"
        return Prompt(
            message,
            "angle",
            tuple(options),
            shown,
            base,
            optional,
            drag,
            angle_base=angle_base,
            amount=amount,
            value=default,
        )

    def number(
        self,
        message: str,
        default: float | str | None = None,
        zero: bool = False,
        signed: bool = False,
        options: Sequence[Option] = (),
        measure: Literal["number", "length", "angle", "direction"] = "number",
    ) -> Prompt:
        """A prompt for a number greater than zero, only typed; or zero
        too, when ``zero`` (a fillet radius, where zero means none); or any
        number, when ``signed`` (an elevation). Yield it to get a float, or
        the key of one of ``options``; ``default`` may be one of their keys
        (OFFSET's ``<Through>``). A ``measure`` other than a plain number
        is shown and typed in the drawing's units: a length, or an angle's
        size or a direction, in radians (ADR 0053)."""
        exact = None if isinstance(default, str) or default is None else float(default)
        shown = default if isinstance(default, str) or default is None else f"{exact:.10g}"
        return Prompt(
            message,
            "number",
            tuple(options),
            shown,
            zero=zero,
            signed=signed,
            value=exact,
            measure=measure,
        )

    def entity(
        self,
        message: str,
        options: Sequence[Option] = (),
        default: str | None = None,
        optional: bool = False,
        multiple: bool = False,
    ) -> Prompt:
        """A prompt for one object, as AutoCAD's "Select object to offset":
        yield it to get a :class:`Picked`, the key of one of ``options``, or
        ``None`` for Enter if it is ``optional``."""
        return Prompt(
            message, "entity", tuple(options), default, optional=optional, multiple=multiple
        )

    def select(
        self, message: str, options: Sequence[Option] = (), *, remove: bool = False
    ) -> Prompt:
        """A prompt while the user selects in the viewport (ADR 0016 D3);
        yield it to get ``None`` when Enter ends the selection, or the key
        of one of ``options``. With ``remove``, what the user selects is
        removed from the selection."""
        return Prompt(message, "select", tuple(options), remove=remove)

    def background(self, task: Callable[[], Any], message: str) -> Background:
        """Work for a worker thread; yield it to get its result."""
        return Background(task, message)


type CommandFunction = Callable[[CommandContext], CommandScript]


@dataclass(frozen=True, slots=True)
class Command:
    """A command: unique English ``name``, its ``aliases`` and its script.
    Enter on an empty command line repeats the last command that ``repeat``s
    (not a grip edit, which a click starts)."""

    name: str
    run: CommandFunction
    aliases: tuple[str, ...] = ()
    repeat: bool = True


class CommandRegistry:
    """Commands by name and alias, ignoring case."""

    def __init__(self, commands: Iterable[Command] = ()) -> None:
        self._commands: dict[str, Command] = {}
        self._lookup: dict[str, Command] = {}
        #: The user's aliases and the built-in ones turned off (ADR 0055 D4).
        self._aliases = AliasSettings()
        for command in commands:
            self.register(command)

    def register(self, command: Command) -> None:
        """Adds a command; a name or alias already taken is an error."""
        keys = [command.name, *command.aliases]
        for key in keys:
            if key.upper() in self._lookup:
                raise ValueError(f"{key!r} is already a command name or alias")
            # A leading hyphen marks a command-line version, as AutoCAD's -BLOCK.
            bare = key.removeprefix("-")
            if not bare.isascii() or not bare.replace("_", "").isalnum() or bare.startswith("_"):
                raise ValueError(f"{key!r} is not a valid command name")
        self._commands[command.name.upper()] = command
        for key in keys:
            self._lookup[key.upper()] = command

    def find(self, typed: str) -> Command | None:
        """The command typed, by English name or alias, then by a name the
        active language adds, ignoring case and accents; ``_NAME`` forces
        the English name (ADR 0006)."""
        key = fold_name(typed)
        if key.startswith("_"):
            return self._lookup.get(key[1:])
        mine = self._aliases.user.get(key)
        if mine is not None and mine in self._commands:
            return self._commands[mine]
        if key in self._aliases.disabled and key not in self._commands:
            return None
        found = self._lookup.get(key)
        if found is None:
            english = localized_commands().get(key)
            found = None if english is None else self._commands.get(english)
        return found

    # The user's aliases (ADR 0055 D4)

    @property
    def alias_settings(self) -> AliasSettings:
        """The user's aliases and the built-in ones turned off."""
        return self._aliases

    def set_alias_settings(self, settings: AliasSettings) -> None:
        """Uses ``settings`` from now on. A user alias of a command that is
        not registered is ignored; so is turning off a command's name,
        which is not an alias."""
        user = {
            alias: command
            for alias, command in settings.user.items()
            if command in self._commands and alias not in self._commands
        }
        disabled = frozenset(a for a in settings.disabled if a not in self._commands)
        self._aliases = AliasSettings(user, disabled)

    def command_names(self) -> list[str]:
        """Every command's English name, sorted."""
        return sorted(command.name for command in self._commands.values())

    def alias_rows(self, settings: AliasSettings | None = None) -> list[AliasRow]:
        """Every alias, the built-in ones (each command's English aliases,
        then the active language's names) and the user's, as the Command
        Aliases page lists them, with ``settings`` (else those in use). A
        built-in alias the user's replaces, or that is turned off, is
        listed as not working."""
        chosen = self._aliases if settings is None else settings
        mine = {a: c for a, c in chosen.user.items() if c in self._commands}
        rows = []
        for command in self._commands.values():
            for alias in command.aliases:
                key = fold_name(alias)
                works = key not in chosen.disabled and key not in mine
                rows.append(AliasRow(key, command.name, "en", False, works))
        language = current_language()
        for name, english in localized_commands().items():
            key = fold_name(name)
            if english not in self._commands or key in self._lookup:
                continue
            works = key not in chosen.disabled and key not in mine
            rows.append(AliasRow(key, english, language, False, works))
        rows += [AliasRow(alias, command, "", True) for alias, command in mine.items()]
        return rows

    def alias_problem(
        self,
        alias: str,
        command: str,
        replacing: str | None = None,
        settings: AliasSettings | None = None,
    ) -> str | None:
        """Why ``alias`` cannot be a user alias of ``command`` (an English
        name), or None if it can, with ``settings`` (else those in use).
        ``replacing``: the user alias being edited, which may keep its
        name."""
        chosen = self._aliases if settings is None else settings
        key = fold_name(alias)
        bare = key.removeprefix("-")
        if not key or not bare.isascii() or not bare.replace("_", "").isalnum():
            return tr("An alias is letters, digits and underscores, as a command's name.")
        if bare.startswith("_"):
            return tr("An alias cannot start with an underscore.")
        if fold_name(command) not in self._commands:
            return tr("There is no command {command}.").format(command=command)
        if key in self._commands:
            return tr("{alias} is the name of a command.").format(alias=key)
        other = chosen.user.get(key)
        if other is not None and key != (fold_name(replacing) if replacing else None):
            return tr("{alias} is already a user alias of {command}.").format(
                alias=key, command=other
            )
        return None

    def names(self) -> list[str]:
        """Every command name and alias, the active language's too, sorted,
        for completion."""
        localized = {
            name
            for name, english in localized_commands().items()
            if english in self._commands and name not in self._lookup
        }
        shown = (self._lookup.keys() | localized) - (self._aliases.disabled - self._commands.keys())
        mine = {a for a, c in self._aliases.user.items() if c in self._commands}
        return sorted(shown | mine)


@dataclass(slots=True)
class _PointHelper:
    """A point given in several (AutoCAD's From and Mid Between 2 Points):
    the prompt it answers, which helper, and the points given so far."""

    answers: Prompt
    kind: Literal["FROM", "M2P"]
    points: list[tuple[float, float]] = field(default_factory=list)


class CommandRunner:
    """Runs one command at a time from typed lines."""

    def __init__(self, registry: CommandRegistry, context: CommandContext) -> None:
        self.registry = registry
        self.context = context
        self._script: CommandScript | None = None
        self._command: Command | None = None
        self._prompt: Prompt | None = None
        self._last: Command | None = None
        self._busy: Background | None = None
        self._helper: _PointHelper | None = None
        #: Whether the running command's script is executing a step now. A
        #: generator cannot be closed or resumed while it runs, so what
        #: its own step brings about (closing the last drawing shows Start,
        #: which cancels the command) waits in ``_after_step`` until the
        #: step ends.
        self._stepping = False
        self._after_step: Callable[[], None] | None = None

    @property
    def bus(self) -> EventBus:
        return self.context.session.bus

    @property
    def active(self) -> str | None:
        """Name of the running command, if any."""
        return None if self._command is None else self._command.name

    @property
    def prompt(self) -> Prompt | None:
        """What the running command is asking for."""
        return self._prompt

    @property
    def takes_points(self) -> bool:
        """Whether the running command asks for a point now, which object
        snaps, From and Mid Between 2 Points can give (the Shift +
        right-click menu)."""
        return self._prompt is not None and self._prompt.picks

    @property
    def spatial(self) -> bool:
        """Whether that point is read in space (ID in a 3D view)."""
        return self._prompt is not None and self._prompt.spatial

    @property
    def last(self) -> Command | None:
        """The last command that repeats, which an empty Enter starts again
        (ADR 0029 D1); the session's, whichever drawing is active."""
        return self._last

    @property
    def busy(self) -> str | None:
        """What background work the running command waits for, if any."""
        return None if self._busy is None else self._busy.message

    def execute(self, line: str) -> None:
        """A line typed in the command window: a command to start, or the
        answer to the running command's prompt. An empty line with no
        command running repeats the last one, as Enter does in AutoCAD."""
        text = line.strip()
        if self._stepping:
            # Typed while the command's step still runs (a dialog's own
            # event loop): it asks nothing yet.
            log.warning("%r came while %s was working: ignored", text, self.active)
            return
        if self._refuse_while_busy():
            return
        if self._command is None:
            if not text:
                if self._last is not None:
                    self.start(self._last)
                return
            command = self.registry.find(text)
            if command is None:
                self.context.message(tr('Unknown command "{name}".', name=text.upper()))
                return
            self.start(command)
            return
        self._answer(text)

    def start(self, command: Command) -> None:
        """Starts ``command``, cancelling any running one; asked during a
        step of the running one, once that step ends."""
        if self._stepping:
            self._after_step = lambda: self.start(command)
            return
        if self._refuse_while_busy():
            return
        if self._command is not None:
            self.cancel()
        if command.name in MODEL_TAB_COMMANDS and self.context.on_sheet():
            name = command_display_name(command.name)
            self.context.message(tr("{command} works in the Model tab only.", command=name))
            return
        self._command = command
        if command.repeat:
            self._last = command
        self.bus.publish(CommandStarted(command.name))
        try:
            self._script = command.run(self.context)
        except Exception as error:  # a command failing to start
            self._fail(error)
            return
        self._advance(next)

    def cancel(self, reason: str = "") -> None:
        """Esc: stops the running command (not while it works in the
        background: that cannot be interrupted)."""
        if self._command is None or self._refuse_while_busy():
            return
        if self._stepping:
            # Asked by what the command's own step does: once the step
            # ends, if the command has not ended with it.
            self._after_step = lambda: self.cancel(reason)
            return
        script, name = self._script, self._command.name
        self._clear()
        if script is not None:
            script.close()
        self.context.message(tr("*Cancel*"))
        self.bus.publish(CommandCancelled(name, reason or "cancelled by the user"))

    def answer_point(
        self,
        point: tuple[float, float] | tuple[float, float, float],
        snap: str | None = None,
    ) -> None:
        """A point picked in the viewport, already snapped (ADR 0016 D5):
        the answer to a point or distance prompt; ignored at any other.
        ``snap`` is the key of the object snap it was picked on."""
        prompt = self._prompt
        if prompt is None or not prompt.picks or self._refuse_while_busy():
            return
        self.context.session.drafting.override = None
        # A point made by From or Mid Between 2 Points is on no snap.
        self.context.snapped = snap if self._helper is None else None
        self._send_point(prompt, point)

    def answer_entity(
        self, entity_id: int, point: tuple[float, float], shift: bool = False
    ) -> None:
        """An object picked in the viewport, where, and whether with Shift:
        the answer to an entity prompt; ignored at any other."""
        prompt = self._prompt
        if prompt is None or prompt.kind != "entity" or self._refuse_while_busy():
            return
        picked = Picked(entity_id, point, shift)
        self._advance(lambda script: script.send(picked))

    def answer_path(
        self, points: tuple[tuple[float, float], ...], shift: bool = False, crossing: bool = False
    ) -> None:
        """A fence, or a crossing rectangle by two corners, picked by the
        viewport; other entity prompts ignore it."""
        prompt = self._prompt
        if (
            prompt is None
            or prompt.kind != "entity"
            or not prompt.multiple
            or self._refuse_while_busy()
        ):
            return
        self._advance(lambda script: script.send(PickedPath(points, shift, crossing)))

    def _answer_entity(self, prompt: Prompt, text: str) -> None:
        """A typed answer to an entity prompt: an option, Enter (the default,
        or ``None`` if optional), or a point on the object."""
        typed = text or prompt.default or ""
        if not typed:
            if prompt.optional:
                self._advance(lambda script: script.send(None))
            else:
                self._show(prompt)
            return
        key = _option_key(prompt.options, typed)
        if key is not None:
            self._advance(lambda script: script.send(key))
            return
        try:
            point = parse_point(typed, units=self._units())
        except PointSyntaxError as error:
            self.context.message(str(error))
            self._show(prompt)
            return
        document = self.context.session.active
        # On the object, rounding aside: a typed point has no pick box.
        found = None if document is None else document.pick(point, 1e-9)
        if found is None:
            self.context.message(tr("No object there."))
            self._show(prompt)
            return
        picked = Picked(found, point)
        self._advance(lambda script: script.send(picked))

    def _answer(self, text: str) -> None:
        prompt = self._prompt
        assert prompt is not None
        if not text.strip() and self._enter_ends(prompt):
            self._end_by_enter()
            return
        if prompt.kind == "entity":
            self._answer_entity(prompt, text)
            return
        if prompt.picks:
            self._answer_point(prompt, text)
            return
        if prompt.kind == "select":
            self._answer_select(prompt, text)
            return
        if prompt.kind == "number":
            self._answer_number(prompt, text)
            return
        answer: str | None = text or prompt.default
        if answer is None and prompt.optional:
            answer = ""  # Enter on an optional text prompt
        if prompt.kind == "option" and answer is not None:
            answer = _option_key(prompt.options, answer)
            if answer is None:
                self.context.message(tr("Invalid option."))
        if answer is None:
            self._show(prompt)  # ask again
            return
        self._advance(lambda script: script.send(answer))

    def _enter_ends(self, prompt: Prompt) -> bool:
        """Whether an empty Enter ends the command, as AutoCAD's: at a
        prompt with nothing to take for it, no default and not optional,
        which would otherwise ask again (CIRCLE's center point). A
        selection takes Enter as its end; From's and Mid Between 2 Points'
        prompts go back to the point they help with."""
        return (
            prompt.kind != "select"
            and prompt.default is None
            and prompt.value is None
            and not prompt.optional
            and self._helper is None
        )

    def _end_by_enter(self) -> None:
        """Ends the running command at an empty Enter, quietly, as AutoCAD's:
        what it already did stays, as when Esc cancels it."""
        assert self._command is not None
        script, name = self._script, self._command.name
        self._clear()
        if script is not None:
            script.close()
        self.bus.publish(CommandCancelled(name, "ended by Enter"))

    def _answer_point(self, prompt: Prompt, text: str) -> None:
        """A typed answer to a point or distance prompt: an option, a snap
        that applies to the next point only, a number (a distance prompt's
        distance) or a point in AutoCAD's syntax."""
        drafting = self.context.session.drafting
        typed = text or prompt.default or ""
        if not typed and prompt.optional:
            drafting.override = None
            self._advance(lambda script: script.send(None))
            return
        key = _option_key((*prompt.options, *prompt.menu), typed) if typed else None
        if key is not None:
            drafting.override = None
            self._advance(lambda script: script.send(key))
            return
        helper = point_helper_key(typed)
        if helper is not None:
            self._start_helper(prompt, helper)
            return
        snap = snap_key(typed)
        if snap is not None:
            if prompt.spatial and snap not in SPATIAL_SNAPS:
                self.context.message(
                    tr("ID supports END, MID, CEN, GCE, NOD, QUA and INS object snaps.")
                )
                self._show(prompt)
                return
            drafting.override = snap
            self._show(prompt)
            return
        if prompt.kind in ("distance", "angle"):
            units = self._units()
            if not text and prompt.value is not None:
                # Enter: the default as it is, not as its text rounds it.
                number: float | None = prompt.value
            elif prompt.kind == "distance":
                number = units.parse_length(typed)
            else:
                number = self._typed_angle(prompt, typed, units)
            if number is not None:
                drafting.override = None
                if prompt.kind == "distance":
                    self._send_distance(prompt, number)
                else:
                    self._send_angle(prompt, number)
                return
        try:
            # A distance alone goes where the cursor points, kept
            # horizontal or vertical under ORTHO (along the snap's axes or
            # the isometric plane's, 02.18), or along the polar path the
            # cursor is on, as AutoCAD's.
            toward = drafting.polar_toward or drafting.cursor
            if drafting.ortho and prompt.base is not None and toward is not None:
                active = self.context.session.active
                axes = snap_axes(active.grid_snap) if active is not None else PLAIN_AXES
                toward = ortho(prompt.base, toward, axes)
            point = (
                parse_point3(typed, self._units())
                if prompt.spatial
                else parse_point(typed, last=prompt.base, toward=toward, units=self._units())
            )
        except PointSyntaxError as error:
            self.context.message(str(error))
            self._show(prompt)
            return
        drafting.override = None
        self.context.snapped = None
        if not prompt.spatial and dropped_z(typed, self._units()) is not None:
            self.context.message(tr("Z is ignored: this point is on the XY plane."))
        self._send_point(prompt, point)

    def _start_helper(self, prompt: Prompt, kind: str) -> None:
        """From or Mid Between 2 Points at ``prompt``: its own prompts come
        first, then the point they make answers ``prompt``."""
        if prompt.spatial or self._helper is not None:
            self.context.message(
                tr("FROM and M2P are not available here.")
                if prompt.spatial
                else tr("Finish the point being given first.")
            )
            self._show(prompt)
            return
        assert kind in ("FROM", "M2P")
        self._helper = _PointHelper(prompt, "FROM" if kind == "FROM" else "M2P")
        self.context.session.drafting.override = None
        first = tr("Base point") if kind == "FROM" else tr("First point of mid")
        self._prompt = Prompt(first, "point")
        self._show(self._prompt)

    def _helper_point(self, point: tuple[float, float]) -> None:
        """A point given to From or Mid Between 2 Points: the next prompt,
        or the point they make sent where it was asked for."""
        helper = self._helper
        assert helper is not None
        helper.points.append(point)
        if len(helper.points) == 1:
            second = tr("<Offset>") if helper.kind == "FROM" else tr("Second point of mid")
            # From the first point: an offset typed relative to it, and
            # the rubber band.
            self._prompt = Prompt(second, "point", base=point)
            self._show(self._prompt)
            return
        (ax, ay), (bx, by) = helper.points
        made = (bx, by) if helper.kind == "FROM" else ((ax + bx) / 2, (ay + by) / 2)
        self._helper = None
        self._prompt = helper.answers
        self.context.snapped = None
        self._send_point(helper.answers, made)

    def _send_point(
        self, prompt: Prompt, point: tuple[float, float] | tuple[float, float, float]
    ) -> None:
        """A point answers a point prompt, gives a distance prompt the
        distance from its base and an angle prompt the direction from it."""
        if self._helper is not None:
            self._helper_point((point[0], point[1]))
            return
        if prompt.spatial:
            spatial = (point[0], point[1], point[2] if len(point) == 3 else 0.0)
            if not all(math.isfinite(value) for value in spatial):
                self.context.message(tr("That point is out of range."))
                self._show(prompt)
                return
            self._advance(lambda script: script.send(spatial))
            return
        point2 = (point[0], point[1])
        if prompt.kind != "point" and prompt.base is not None:
            dx, dy = point[0] - prompt.base[0], point[1] - prompt.base[1]
            if prompt.kind == "distance":
                self._send_distance(prompt, math.hypot(dx, dy))
            elif dx == dy == 0.0:
                self.context.message(tr("A point on the base point shows no direction."))
                self._show(prompt)
            else:
                self._send_angle(prompt, math.atan2(dy, dx) - self._angle_base(prompt))
        else:
            self._advance(lambda script: script.send(point2))

    def _units(self) -> CadUnits:
        """The active drawing's units, which typed lengths and angles are
        read in and defaults shown in."""
        return self.context.units()

    def _angle_base(self, prompt: Prompt) -> float:
        """Where ``prompt``'s angle is measured from: its own base, else the
        drawing's ANGBASE for an amount (getangle), East for an
        orientation (getorient)."""
        if prompt.angle_base is not None:
            return prompt.angle_base
        return self._units().angle_base if prompt.amount else 0.0

    def _angle_turn(self, prompt: Prompt) -> float:
        """How far a typed angle's direction is from where a point must be
        to give the same angle at ``prompt``, radians: ELLIPSE's arc angles
        count from its axis (Dynamic Input shows the angle as typed)."""
        if prompt.kind != "angle":
            return 0.0
        return self._angle_base(prompt) - (self._units().angle_base if prompt.amount else 0.0)

    def _typed_angle(self, prompt: Prompt, typed: str, units: CadUnits) -> float | None:
        """The angle ``typed`` at ``prompt`` in the drawing's units, read
        from ANGBASE in ANGDIR's sense: an orientation from East, an amount
        as far from ANGBASE as it turns (ADR 0053 D5); None if it is not
        one."""
        direction = units.parse_angle(typed)
        if direction is None:
            return None
        return direction - units.angle_base if prompt.amount else direction

    def _send_angle(self, prompt: Prompt, angle: float) -> None:
        if not math.isfinite(angle):
            self.context.message(tr("The angle must be a finite number."))
            self._show(prompt)
            return
        self._advance(lambda script: script.send(angle))

    def _answer_number(self, prompt: Prompt, text: str) -> None:
        """A typed number greater than zero (or zero too, or any finite
        number, as the prompt takes), or the default for Enter."""
        typed = text or prompt.default or ""
        key = _option_key(prompt.options, typed) if typed else None
        if key is not None:
            self._advance(lambda script: script.send(key))
            return
        if not text and prompt.value is not None:
            # Enter: the default as it is, not as its text rounds it.
            number: float | None = prompt.value
        else:
            number = prompt.read(typed, self._units()) if typed else None
        if number is None or not math.isfinite(number):
            least_ok = False
        elif prompt.signed:
            least_ok = True
        else:
            least_ok = number >= 0.0 if prompt.zero else number > 0.0
        if not least_ok:
            if prompt.signed:
                why = tr("Type a number.")
            elif prompt.zero:
                why = tr("Type a number zero or greater.")
            else:
                why = tr("Type a number greater than zero.")
            self.context.message(why)
            self._show(prompt)
            return
        self._advance(lambda script: script.send(number))

    def _answer_select(self, prompt: Prompt, text: str) -> None:
        """Enter ends a selection; an option is sent by its key."""
        if not text:
            self._advance(lambda script: script.send(None))
            return
        key = _option_key(prompt.options, text)
        if key is None:
            self.context.message(tr("Select objects in the drawing, or type an option."))
            self._show(prompt)
            return
        self._advance(lambda script: script.send(key))

    def _send_distance(self, prompt: Prompt, distance: float) -> None:
        if not (math.isfinite(distance) and distance > 0.0):
            self.context.message(tr("The distance must be greater than zero."))
            self._show(prompt)
            return
        self._advance(lambda script: script.send(distance))

    def _advance(self, resume: Callable[[CommandScript], Prompt | Background]) -> None:
        """Runs the command to its next prompt, background work or end."""
        script = self._script
        assert script is not None
        if self._stepping:
            # An answer arriving while the step still runs (a dialog's own
            # event loop): the script cannot take it now.
            log.warning("an answer to %s came while it was working: ignored", self.active)
            return
        self._stepping = True
        try:
            step = resume(script)
        except StopIteration:
            self._stepping = False
            name = self.active or ""
            self._clear()
            self.bus.publish(CommandFinished(name))
            self._run_after_step()
            return
        except Exception as error:
            self._stepping = False
            self._fail(error)
            self._run_after_step()
            return
        self._stepping = False
        if self._after_step is not None:
            # Cancelled, or another command started, during the step.
            self._run_after_step()
            return
        if isinstance(step, Background):
            self._run_background(step)
            return
        self._prompt = step
        self._show(step)

    def _run_after_step(self) -> None:
        """What was asked of the runner during the step just ended."""
        after, self._after_step = self._after_step, None
        if after is not None:
            after()

    def _run_background(self, work: Background) -> None:
        self._busy = work
        self.bus.publish(WorkStarted(work.message))
        worker = self.context.worker
        if worker is None:
            try:
                outcome = Outcome(value=work.task())
            except Exception as error:
                outcome = Outcome(error=error)
            self._background_done(outcome)
        else:
            worker.run(work.task, self._background_done)

    def _background_done(self, outcome: Outcome) -> None:
        self._busy = None
        self.bus.publish(WorkFinished())
        if self._script is None:
            return
        error = outcome.error
        if error is not None:
            self._advance(lambda script: script.throw(error))
        else:
            self._advance(lambda script: script.send(outcome.value))

    def _refuse_while_busy(self) -> bool:
        if self._busy is None:
            return False
        self.context.message(tr("Please wait: {work}", work=self._busy.message))
        return True

    def _show(self, prompt: Prompt) -> None:
        self.bus.publish(
            CommandPrompt(
                self.active or "",
                prompt.shown(self._units()),
                prompt.picks,
                prompt.base,
                prompt.drag,
                entity=prompt.kind == "entity",
                multiple=prompt.multiple,
                polygon=prompt.polygon,
                spatial=prompt.spatial,
                select=prompt.kind == "select",
                outline=prompt.outline,
                remove=prompt.remove,
                measures=prompt.kind if prompt.kind in ("distance", "angle") else "point",
                angle_turn=self._angle_turn(prompt),
                tip=prompt.tip(self._units()),
                options=tuple((option.key, option.shown()) for option in prompt.options),
                default=prompt.default or "",
            )
        )

    def _fail(self, error: Exception) -> None:
        name = self.active or ""
        self._clear()
        if isinstance(error, CommandCancelledError):
            reason = str(error)
            if reason:
                self.context.message(reason)
        elif isinstance(error, CadError):
            reason = f"{error.code}: {error}"
            self.context.message(tr("Error: {message}", message=str(error)))
        else:
            log.exception("command %s failed", name)
            reason = f"internal error: {error!r}"
            self.context.message(tr("The command stopped because of an internal error."))
        self.bus.publish(CommandCancelled(name, reason))

    def _clear(self) -> None:
        self._script = None
        self._command = None
        self._prompt = None
        self._helper = None
        self.context.session.drafting.override = None


def _number(typed: str) -> float | None:
    """A typed number, or None if it is not one."""
    try:
        return float(typed)
    except ValueError:
        return None


def _option_key(options: Sequence[Option], typed: str) -> str | None:
    """The key of the option typed: its English key, or its shown label."""
    wanted = typed.strip().upper()
    for option in options:
        if wanted in (option.key.upper(), option.label.upper()):
            return option.key
    return None


__all__ = [
    "Answer",
    "Background",
    "Command",
    "CommandCancelledError",
    "CommandContext",
    "CommandFunction",
    "CommandRegistry",
    "CommandRunner",
    "CommandScript",
    "Option",
    "Outcome",
    "Picked",
    "PickedPath",
    "Prompt",
    "UiServices",
    "ViewControl",
    "Worker",
]
