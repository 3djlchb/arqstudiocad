"""The document and view commands of milestone 02.4 (ADR 0013, D5.4).

NEW, OPEN, SAVE, SAVEAS, CLOSE, UNDO, REDO, ZOOM and LAYER; ID (ADR 0016) shows
a point's coordinates. The registry also holds the drawing commands of
:mod:`arqstudiocad.commands.draw` and the editing commands of
:mod:`arqstudiocad.commands.modify`. Without an interface
(scripts, tests), OPEN and SAVEAS ask for the file name on the command line,
as AutoCAD does with FILEDIA=0.
"""

import math
from collections.abc import Generator, Sequence
from pathlib import Path
from typing import Any, Literal

from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandRegistry,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.commands.annotation_scales import ANNOTATION_SCALE_COMMANDS
from arqstudiocad.commands.arraying import ARRAY_COMMAND, PATH_ARRAY_COMMAND, POLAR_ARRAY_COMMAND
from arqstudiocad.commands.blocks import BLOCK_COMMANDS, close_block_editor, save_block
from arqstudiocad.commands.boundary import BOUNDARY_COMMANDS
from arqstudiocad.commands.breaking import BREAK_COMMAND
from arqstudiocad.commands.budget import BUDGET_COMMANDS
from arqstudiocad.commands.corners import CORNER_COMMANDS
from arqstudiocad.commands.dimensioning import (
    DIMALIGNED_COMMAND,
    DIMANGULAR_COMMAND,
    DIMASSOC_COMMAND,
    DIMBASELINE_COMMAND,
    DIMCENTER_COMMAND,
    DIMCONTINUE_COMMAND,
    DIMDIAMETER_COMMAND,
    DIMLINEAR_COMMAND,
    DIMRADIUS_COMMAND,
)
from arqstudiocad.commands.draw import DRAW_COMMANDS
from arqstudiocad.commands.dynamic_input import DYNAMIC_INPUT_COMMANDS
from arqstudiocad.commands.ellipse import ELLIPSE_COMMAND
from arqstudiocad.commands.grid import GRID_COMMANDS
from arqstudiocad.commands.hatching import HATCH_COMMANDS
from arqstudiocad.commands.joining import JOIN_COMMAND
from arqstudiocad.commands.layers import LAYER_COMMANDS
from arqstudiocad.commands.layouts import LAYOUT_COMMANDS
from arqstudiocad.commands.matchprop import MATCHPROP_COMMAND
from arqstudiocad.commands.modify import MODIFY_COMMANDS
from arqstudiocad.commands.object_scales import OBJECT_SCALE_COMMANDS
from arqstudiocad.commands.plot_command import PLOT_COMMANDS
from arqstudiocad.commands.plot_styles import PLOT_STYLE_COMMANDS
from arqstudiocad.commands.points import POINT_COMMANDS, multiple_command
from arqstudiocad.commands.scale_places import SCALE_PLACE_COMMANDS
from arqstudiocad.commands.scales import SCALE_COMMANDS
from arqstudiocad.commands.solids import SOLID_COMMANDS
from arqstudiocad.commands.spline import SPLINE_COMMAND
from arqstudiocad.commands.stretch import STRETCH_COMMAND
from arqstudiocad.commands.tables import TABLE_COMMANDS
from arqstudiocad.commands.trimming import TRIM_COMMANDS
from arqstudiocad.commands.units import UNITS_COMMANDS
from arqstudiocad.commands.viewport_layers import VIEWPORT_LAYER_COMMANDS
from arqstudiocad.commands.viewports import VIEWPORT_COMMANDS
from arqstudiocad.commands.views import VIEW_COMMANDS
from arqstudiocad.core import (
    CadChangeSet,
    CadDocument,
    LossyConversionError,
    OverwritesDamagedError,
    SaveNotVerifiedError,
)
from arqstudiocad.i18n import tr

#: Saving defaults to DXF until the round-trip corpus makes DWG the default
#: (contract §10, milestone 03.6).
DEFAULT_SAVE_EXTENSION = ".dxf"

#: Zoom factor of ZOOM In and Out.
ZOOM_STEP = 2.0


def new(ctx: CommandContext) -> CommandScript:
    document = ctx.session.new_document()
    ctx.message(tr("New drawing: {name}", name=document.name))
    return
    yield  # a generator, though it asks nothing


def open_(ctx: CommandContext) -> CommandScript:
    if ctx.ui is not None:
        path = ctx.ui.choose_open_path()
        if path is None:
            raise CommandCancelledError()
    else:
        path = Path((yield ctx.ask(tr("File to open"))))
    yield from open_file(ctx, path)


def open_command(path: Path) -> Command:
    """OPEN for one file chosen beforehand (File > Open Recent): it asks
    nothing, and Enter on an empty command line does not repeat it."""
    return Command("OPEN", lambda ctx: open_file(ctx, path), repeat=False)


def open_file(ctx: CommandContext, path: Path) -> CommandScript:
    """Opens ``path`` in the background and reports what it holds."""
    app = ctx.session.app
    document = yield ctx.background(
        lambda: app.open_document(path), tr("Opening {name}…", name=path.name)
    )
    ctx.session.adopt(document)
    ctx.message(
        tr(
            "Opened {name}: {count} entities, {version}.",
            name=document.name,
            # Counted, not listed: listing builds every entity on the GUI
            # thread (80 ms for 100,000 lines on the reference machine).
            count=document.entity_count,
            version=document.version,
        )
    )
    undecoded = document.undecoded_objects
    if undecoded:
        # Kept verbatim: a save in the drawing's own version keeps them
        # (ADR 0017 D2); another format asks before losing them.
        ctx.message(
            tr(
                "{count} objects the program cannot read yet are kept as they are: {objects}",
                count=len(undecoded),
                objects=", ".join(undecoded),
            )
        )
    problems = document.recovery_problems
    if problems:
        # A damaged file is never taken for a valid drawing (ADR 0017 D5.1).
        ctx.message(
            tr(
                "{name} is damaged: it was recovered and part of it may be missing.",
                name=document.name,
            )
        )
        for problem in problems:
            ctx.message(f"  {problem}")
        if ctx.ui is not None:
            ctx.ui.report_recovered(document.name, problems)


def save(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    if ctx.session.block_editor_of(document) is not None:
        # A block editor saves into its block, never to a file (ADR 0023 D3).
        yield from save_block(ctx, document)
    elif document.path is None:
        yield from _save_as(ctx, document)
    else:
        yield from _write(ctx, document, document.path)


def save_as(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    if ctx.session.block_editor_of(document) is not None:
        raise CommandCancelledError(
            tr("A block editor is saved into its drawing, not to a file: use Save Block.")
        )
    yield from _save_as(ctx, document)


def _save_as(ctx: CommandContext, document: CadDocument) -> CommandScript:
    suggested = _suggested_name(document)
    if ctx.ui is not None:
        path = ctx.ui.choose_save_path(suggested)
        if path is None:
            raise CommandCancelledError()
    else:
        path = Path((yield ctx.ask(tr("Save as"), default=suggested)))
    if not path.suffix:
        path = path.with_suffix(DEFAULT_SAVE_EXTENSION)
    yield from _write(ctx, document, path)


def _write(ctx: CommandContext, document: CadDocument, path: Path) -> CommandScript:
    try:
        saved = yield from _save_to(ctx, document, path)
    except SaveNotVerifiedError as error:
        # The core read the file back and it was not the drawing (ADR 0017
        # D5.2): nothing was replaced, and what was written is kept aside.
        ctx.message(
            tr(
                "{name} was not saved: the file written did not read back as the drawing. "
                "The original file is unchanged; what was written is kept beside it.",
                name=path.name,
            )
        )
        ctx.message(f"  {error}")
        raise CommandCancelledError() from None
    if saved:
        ctx.session.saved(document, path)
        ctx.message(tr("Saved {path}", path=str(path)))
        if path.suffix.lower() == ".dwg" and document.gradients_saved_solid:
            ctx.message(
                tr(
                    "Its gradients are kept, but other programs will show them as solid "
                    "fills: a DWG from before 2004 has no gradients."
                )
            )


def _save_to(
    ctx: CommandContext, document: CadDocument, path: Path
) -> Generator[Prompt | Background, Any, bool]:
    """Saves to ``path``; False if the user chose to save elsewhere instead
    (that save reported itself)."""
    # The preview's look is the window's, read here, not in the worker.
    look = ctx.session.preview_look(document)
    while True:
        # The core saves a snapshot taken when it starts: drawing may go on.
        try:
            yield ctx.background(
                lambda: ctx.session.write(document, path, look),
                tr("Saving {name}…", name=path.name),
            )
        except OverwritesDamagedError:
            # The drawing was recovered from this very file: replacing it is
            # the user's decision (ADR 0017 D5.1).
            answer = yield from _ask_overwrite_damaged(ctx, path)
            if answer == "cancel":
                raise CommandCancelledError() from None
            if answer == "save_as":
                yield from _save_as(ctx, document)
                return False
            document.allow_overwriting_damaged()
        except LossyConversionError as error:
            # The file would hold less than the drawing (ADR 0017 D5.3):
            # asked once per document, never silent.
            if set(error.loss_kinds) <= set(document.accepted_losses):
                raise  # refused although accepted: never ask in circles
            if not (yield from _accept_losses(ctx, path, error.losses)):
                raise CommandCancelledError() from None
            document.accept_losses(error.loss_kinds)
        else:
            return True


def _accept_losses(
    ctx: CommandContext, path: Path, losses: Sequence[str]
) -> Generator[Prompt | Background, Any, bool]:
    if ctx.ui is not None:
        return ctx.ui.ask_accept_losses(path.name, losses)
    ctx.message(tr("Saving as {name} would lose data the format cannot keep:", name=path.name))
    for loss in losses:
        ctx.message(f"  {loss}")
    key = yield ctx.choose(
        tr("Save anyway?"),
        [Option("Y", tr("Yes")), Option("N", tr("No"))],
        default="N",
    )
    return bool(key == "Y")


def _ask_overwrite_damaged(
    ctx: CommandContext, path: Path
) -> Generator[Prompt | Background, Any, Literal["overwrite", "save_as", "cancel"]]:
    if ctx.ui is not None:
        return ctx.ui.ask_overwrite_damaged(path.name)
    key = yield ctx.choose(
        tr(
            "{name} is the damaged file this drawing was recovered from. Replace it?",
            name=path.name,
        ),
        [Option("R", tr("Replace")), Option("S", tr("Save as")), Option("C", tr("Cancel"))],
        default="S",
    )
    if key == "R":
        return "overwrite"
    if key == "S":
        return "save_as"
    return "cancel"


def _suggested_name(document: CadDocument) -> str:
    if document.path is not None:
        return str(document.path)
    return document.name + DEFAULT_SAVE_EXTENSION


def close(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    if ctx.session.block_editor_of(document) is not None:
        yield from close_block_editor(ctx, document)
        return
    # Its block editors first, each asked about (ADR 0023 D3).
    for editor in ctx.session.block_editors(document):
        yield from close_block_editor(ctx, editor)
    ctx.session.activate(document)
    if document.is_modified:
        if ctx.ui is not None:
            answer = ctx.ui.ask_save_changes(document.name)
        else:
            key = yield ctx.choose(
                tr("Save changes to {name}?", name=document.name),
                [Option("Y", tr("Yes")), Option("N", tr("No"))],
                default="Y",
            )
            answer = "yes" if key == "Y" else "no"
        if answer == "cancel":
            raise CommandCancelledError()
        if answer == "yes":
            yield from save(ctx)
            if document.is_modified:  # the save was cancelled
                raise CommandCancelledError()
    name = document.name
    ctx.session.close(document)
    ctx.message(tr("Closed {name}", name=name))


def undo(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    name = document.undo_name
    if name is None:
        raise CommandCancelledError(tr("Nothing to undo."))
    ctx.session.report(document, document.undo())
    ctx.message(tr("Undone: {name}", name=name))
    return
    yield


def redo(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    name = document.redo_name
    if name is None:
        raise CommandCancelledError(tr("Nothing to redo."))
    ctx.session.report(document, document.redo())
    ctx.message(tr("Redone: {name}", name=name))
    return
    yield


def zoom(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    view = None if ctx.ui is None else ctx.ui.view(document)
    if view is None:
        raise CommandCancelledError(tr("There is no view to zoom."))
    choice = yield ctx.choose(
        tr("Zoom"),
        [Option("E", tr("Extents")), Option("I", tr("In")), Option("O", tr("Out"))],
        default="E",
    )
    if choice == "E":
        if not view.zoom_extents():
            ctx.message(tr("The drawing is empty."))
    else:
        view.zoom(ZOOM_STEP if choice == "I" else 1 / ZOOM_STEP)


def id_(ctx: CommandContext) -> CommandScript:
    """IDPOINT, AutoCAD's ID: the coordinates of a point, typed or picked."""
    ctx.document()
    point = yield ctx.point(tr("Specify point"), spatial=True)
    units = ctx.units()
    x, y, z = (units.length_text(value, full=True) for value in point)
    ctx.message(tr("X = {x}     Y = {y}     Z = {z}", x=x, y=y, z=z))


def dist(ctx: CommandContext) -> CommandScript:
    """DISTANCE, AutoCAD's DIST: the distance between two points, typed or picked,
    with a rubber band from the first; the angle in the XY plane, a
    direction, and the deltas, as AutoCAD reports them, in the drawing's
    units with ten significant digits (ADR 0053 D4)."""
    ctx.document()
    first = yield ctx.point(tr("Specify first point"))
    second = yield ctx.point(tr("Specify second point"), base=first)
    dx, dy = second[0] - first[0], second[1] - first[1]
    units = ctx.units()
    ctx.message(
        tr(
            "Distance = {distance},  Angle in XY plane = {angle}",
            distance=units.length_text(math.hypot(dx, dy), full=True),
            angle=units.angle_text(math.atan2(dy, dx), full=True),
        )
    )
    ctx.message(
        tr(
            "Delta X = {dx},  Delta Y = {dy}",
            dx=units.length_text(dx, full=True),
            dy=units.length_text(dy, full=True),
        )
    )


def layer(ctx: CommandContext) -> CommandScript:
    """Opens the layers panel, as AutoCAD's LAYER opens its palette."""
    ctx.document()
    if ctx.ui is None or not ctx.ui.show_panel("layers"):
        raise CommandCancelledError(tr("The layers panel is not available here."))
    return
    yield


def linetype(ctx: CommandContext) -> CommandScript:
    """Opens the linetype manager for the active drawing."""
    document = ctx.document()

    def report(changes: CadChangeSet) -> object:
        return ctx.session.report(document, changes)

    if ctx.ui is None or not ctx.ui.show_linetype_manager(document, report):
        raise CommandCancelledError(tr("The linetype manager is not available here."))
    return
    yield


def dimension_styles(ctx: CommandContext) -> CommandScript:
    """DIMSTYLE: the Dimension Style Manager for the active drawing (ADR
    0059 delivery 8), which the Dimensions group's gear and the style
    list's last entry open too; each change is an undo step."""
    document = ctx.document()

    def report(changes: CadChangeSet) -> object:
        return ctx.session.report(document, changes)

    if ctx.ui is None or not ctx.ui.show_dimension_styles(document, report):
        raise CommandCancelledError(tr("The Dimension Style Manager is not available here."))
    return
    yield


def table_styles(ctx: CommandContext) -> CommandScript:
    """TABLESTYLE: the Table Style Manager for the active drawing (ADR 0069
    D6), which the Tables group's gear and Insert Table's open too; each
    change is an undo step."""
    document = ctx.document()

    def report(changes: CadChangeSet) -> object:
        return ctx.session.report(document, changes)

    if ctx.ui is None or not ctx.ui.show_table_styles(document, report):
        raise CommandCancelledError(tr("The Table Style Manager is not available here."))
    return
    yield


def text_styles(ctx: CommandContext) -> CommandScript:
    """STYLE: the Text Styles dialog for the active drawing (ADR 0061 D4),
    which the Text group's gear opens too; each change is an undo step."""
    document = ctx.document()

    def report(changes: CadChangeSet) -> object:
        return ctx.session.report(document, changes)

    if ctx.ui is None or not ctx.ui.show_text_styles(document, report):
        raise CommandCancelledError(tr("The Text Styles dialog is not available here."))
    return
    yield


def options(ctx: CommandContext) -> CommandScript:
    """Opens the Options dialog (ADR 0029 D3), with or without a drawing."""
    if ctx.ui is None or not ctx.ui.show_options():
        raise CommandCancelledError(tr("The Options dialog is not available here."))
    return
    yield


def drafting_settings(ctx: CommandContext) -> CommandScript:
    """Opens the Drafting Settings window (milestone 02.16), with or without
    a drawing: the running object snaps, kept in the user's settings."""
    if ctx.ui is None or not ctx.ui.show_drafting_settings():
        raise CommandCancelledError(tr("The Drafting Settings window is not available here."))
    return
    yield


def ribbon_tabs(ctx: CommandContext) -> CommandScript:
    """Opens Interface Settings at its Ribbon Tabs page (ADR 0055 D1): the
    user orders the tabs and places their buttons, kept in their settings."""
    if ctx.ui is None or not ctx.ui.show_interface_settings("ribbon_tabs"):
        raise CommandCancelledError(tr("The ribbon's tab order is not available here."))
    return
    yield


def interface_settings(ctx: CommandContext) -> CommandScript:
    """Opens Interface Settings (ADR 0055): the Manage tab's Configuration
    and Tools > Interface Settings."""
    if ctx.ui is None or not ctx.ui.show_interface_settings():
        raise CommandCancelledError(tr("Interface Settings is not available here."))
    return
    yield


def alias_edit(ctx: CommandContext) -> CommandScript:
    """ALIASEDIT, as AutoCAD's: opens Interface Settings at its Command
    Aliases page (ADR 0055 D4)."""
    if ctx.ui is None or not ctx.ui.show_interface_settings("aliases"):
        raise CommandCancelledError(tr("Interface Settings is not available here."))
    return
    yield


def value_lists(ctx: CommandContext) -> CommandScript:
    """LISTS: opens Interface Settings at its Custom Lists page (ADR 0060
    D6), where the user makes the drawing's own lists of values."""
    if ctx.ui is None or not ctx.ui.show_interface_settings("custom_lists"):
        raise CommandCancelledError(tr("Interface Settings is not available here."))
    return
    yield


def toolbar(ctx: CommandContext) -> CommandScript:
    """TOOLBAR, as AutoCAD's: opens Interface Settings at its Toolbars page
    (ADR 0055 D5), where the toolbars and the quick access toolbar get
    their buttons."""
    if ctx.ui is None or not ctx.ui.show_interface_settings("toolbars"):
        raise CommandCancelledError(tr("Interface Settings is not available here."))
    return
    yield


def start_page(ctx: CommandContext) -> CommandScript:
    """STARTPAGE (ADR 0063 D1): opens the Start tab, or brings it forward."""
    if ctx.ui is None or not ctx.ui.show_start_page():
        raise CommandCancelledError(tr("The start page is not available here."))
    return
    yield


def palettes(ctx: CommandContext) -> CommandScript:
    """PALETTES (maintainer, 2026-12-14): Active Palettes, the View tab's
    Palettes button, every palette with a box that opens or closes it."""
    if ctx.ui is None or not ctx.ui.show_palettes():
        raise CommandCancelledError(tr("Palette Settings is not available here."))
    return
    yield


def customize(ctx: CommandContext) -> CommandScript:
    """CUSTOMIZE (ADR 0058 D1): Palette Settings at its Custom Palettes
    page, where the user makes palettes of their own, as AutoCAD's
    Customize dialog for tool palettes."""
    if ctx.ui is None or not ctx.ui.show_palettes("custom"):
        raise CommandCancelledError(tr("Palette Settings is not available here."))
    return
    yield


def menubar(ctx: CommandContext) -> CommandScript:
    """MENUBAR (ADR 0049 D5): shows (1) or hides (0) the menu bar in the
    Ribbon layout, as AutoCAD's system variable; the user's setting, as the
    quick access toolbar's Show/Hide Menu Bar. The Classic layout always
    shows it."""
    session = ctx.session
    while True:
        value = yield ctx.number(
            tr("Enter new value for MENUBAR"), default=1 if session.menu_bar else 0, zero=True
        )
        if value in (0, 1):
            break
        ctx.message(tr("MENUBAR is 0 (menu bar hidden) or 1 (shown)."))
    session.set_menu_bar(value == 1)


def properties(ctx: CommandContext) -> CommandScript:
    """Opens the Properties panel, as AutoCAD's PROPERTIES (Ctrl+1), with
    or without a drawing (ADR 0025 D2)."""
    if ctx.ui is None or not ctx.ui.show_panel("properties"):
        raise CommandCancelledError(tr("The properties panel is not available here."))
    return
    yield


def blocks_palette(ctx: CommandContext) -> CommandScript:
    """Opens the Blocks palette (ADR 0025), with or without a drawing."""
    if ctx.ui is None or not ctx.ui.show_panel("blocks"):
        raise CommandCancelledError(tr("The blocks palette is not available here."))
    return
    yield


#: Every command of this module, with AutoCAD's usual aliases.
BUILTIN_COMMANDS = (
    Command("NEW", new, ("QNEW",)),
    Command("OPEN", open_),
    Command("SAVE", save, ("QSAVE",)),
    Command("SAVEAS", save_as),
    Command("CLOSE", close),
    Command("UNDO", undo, ("U",)),
    Command("REDO", redo),
    Command("ZOOM", zoom, ("Z",)),
    Command("LAYER", layer, ("LA",)),
    Command("LINETYPE", linetype, ("LT",)),
    Command("STYLE", text_styles, ("ST", "DDSTYLE")),
    Command("DIMSTYLE", dimension_styles, ("D", "DST", "DDIM", "DIMSTY")),
    Command("TABLESTYLE", table_styles, ("TS",)),
    Command("BLOCKSPALETTE", blocks_palette),
    Command("PROPERTIES", properties, ("PR",)),
    Command("OPTIONS", options, ("OP",)),
    # AutoCAD's OSNAP opens the same window at its Object Snap tab.
    Command("DSETTINGS", drafting_settings, ("DS", "SE", "OS", "OSNAP")),
    Command("RIBBONTABS", ribbon_tabs),
    Command("CUI", interface_settings),
    Command("ALIASEDIT", alias_edit),
    Command("TOOLBAR", toolbar, ("TO",)),
    Command("LISTS", value_lists),
    Command("PALETTES", palettes, repeat=False),
    Command("CUSTOMIZE", customize, repeat=False),
    Command("MENUBAR", menubar),
    Command("STARTPAGE", start_page, repeat=False),
    Command("IDPOINT", id_, ("ID",)),
    Command("DISTANCE", dist, ("DI", "DIST")),
)


def builtin_registry() -> CommandRegistry:
    """A registry with every built-in command, MULTIPLE among them, which
    repeats any of them."""
    registry = CommandRegistry(
        (
            *BUILTIN_COMMANDS,
            *DRAW_COMMANDS,
            ELLIPSE_COMMAND,
            SPLINE_COMMAND,
            DIMLINEAR_COMMAND,
            DIMALIGNED_COMMAND,
            DIMRADIUS_COMMAND,
            DIMDIAMETER_COMMAND,
            DIMANGULAR_COMMAND,
            DIMBASELINE_COMMAND,
            DIMCONTINUE_COMMAND,
            DIMCENTER_COMMAND,
            DIMASSOC_COMMAND,
            *MODIFY_COMMANDS,
            STRETCH_COMMAND,
            BREAK_COMMAND,
            JOIN_COMMAND,
            MATCHPROP_COMMAND,
            *LAYER_COMMANDS,
            ARRAY_COMMAND,
            POLAR_ARRAY_COMMAND,
            PATH_ARRAY_COMMAND,
            *TRIM_COMMANDS,
            *CORNER_COMMANDS,
            *BLOCK_COMMANDS,
            *BUDGET_COMMANDS,
            *SOLID_COMMANDS,
            *VIEW_COMMANDS,
            *VIEWPORT_COMMANDS,
            *VIEWPORT_LAYER_COMMANDS,
            *LAYOUT_COMMANDS,
            *PLOT_STYLE_COMMANDS,
            *PLOT_COMMANDS,
            *DYNAMIC_INPUT_COMMANDS,
            *GRID_COMMANDS,
            *UNITS_COMMANDS,
            *SCALE_COMMANDS,
            *ANNOTATION_SCALE_COMMANDS,
            *OBJECT_SCALE_COMMANDS,
            *SCALE_PLACE_COMMANDS,
            *POINT_COMMANDS,
            *BOUNDARY_COMMANDS,
            *HATCH_COMMANDS,
            *TABLE_COMMANDS,
        )
    )
    registry.register(multiple_command(registry))
    return registry
