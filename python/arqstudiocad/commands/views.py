"""The view commands of ADR 0030: -VIEW sees the model from one of
AutoCAD's preset views, and saves, shows again, lists and deletes named
views (ADR 0051); PLAN sees it from above again; LWDISPLAY, which shows or
hides the drawing's lineweights (ADR 0047); TRANSPARENCYDISPLAY, which
shows or hides transparency in every drawing (ADR 0048); PAN, which pans
with the left button; 3DORBIT, which orbits with it; NAVVCUBE, NAVBAR,
VPCONTROL and UCSICON, which show or hide the view cube, the navigation
bar, the viewport controls and the world axes (ADR 0050); -VPORTS, which
divides the current tiled viewport, joins two or keeps one (ADR 0052);
VSCURRENT and SHADEMODE, which set the viewport's visual style (ADR 0057);
MSPACE and PSPACE, which enter a viewport of a layout and leave it, and
MODEL, which brings the Model tab to the front (ADR 0072 D4).

The views are projected by the core, in wireframe or shaded. In every view a picked
point falls on the XY plane, except where the view sees it edge on (Front,
Back, Left, Right): there points are typed. Object snaps, ORTHO and grips
work in plan only, for now.
"""

from functools import partial

from arqstudiocad.commands import (
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    ViewControl,
)
from arqstudiocad.core import CadChangeSet, CadDocument, CadError
from arqstudiocad.events import VisualStyleChanged
from arqstudiocad.i18n import tr

#: The preset views, by the name the core takes, in AutoCAD's order.
VIEWS = ("top", "bottom", "front", "back", "left", "right", "swiso", "seiso", "neiso", "nwiso")
#: The views that see the XY plane edge on, where points are typed.
EDGE_ON = ("front", "back", "left", "right")


#: AutoCAD's visual styles, in its order, by the name kept here (ADR 0050
#: D2, ADR 0057).
VISUAL_STYLES = ("2dwireframe", "wireframe", "hidden", "shaded", "shadededges", "xray")
#: The ones drawn now: all of them, since ADR 0057 delivery 4. A style
#: added before it is drawn is left out here, refused and shown "Coming
#: later" (ADR 0050 D2).
BUILT_STYLES = VISUAL_STYLES
#: The styles that draw faces, hiding what lies behind them.
SHADED_STYLES = ("hidden", "shaded", "shadededges", "xray")
#: The style a viewport starts in, AutoCAD's for 2D drafting.
DEFAULT_STYLE = "2dwireframe"
#: VSCURRENT's option keys, AutoCAD's, for each style; CUrrent says which
#: is current.
STYLE_KEYS = {
    "2dwireframe": "2",
    "wireframe": "W",
    "hidden": "H",
    "shaded": "S",
    "shadededges": "E",
    "xray": "X",
}


def style_titles() -> dict[str, str]:
    """Each visual style's name, AutoCAD's."""
    return {
        "2dwireframe": tr("2D Wireframe"),
        "wireframe": tr("Wireframe"),
        "hidden": tr("Hidden"),
        "shaded": tr("Shaded"),
        "shadededges": tr("Shaded with Edges"),
        "xray": tr("X-Ray"),
    }


def style_options() -> list[Option]:
    """VSCURRENT's options, AutoCAD's, as its prompt writes them. Written
    as literal tr() calls so the translation test sees every one."""
    labels = (
        tr("2dwireframe"),
        tr("Wireframe"),
        tr("Hidden"),
        tr("Shaded"),
        tr("shaded with Edges"),
        tr("X-ray"),
    )
    styles = [
        Option(STYLE_KEYS[style], label) for style, label in zip(VISUAL_STYLES, labels, strict=True)
    ]
    return [*styles, Option("CU", tr("CUrrent"))]


#: -VIEW's options for named views (ADR 0051), AutoCAD's and its letters.
NAMED = ("?", "D", "R", "S")


def view_options() -> list[Option]:
    """-VIEW's options, AutoCAD's: its named views' (ADR 0051), then the
    preset views, typed by their English names. Written as literal tr()
    calls so the translation test sees every one."""
    named = [
        Option("?", "?"),
        Option("D", tr("Delete")),
        Option("R", tr("Restore")),
        Option("S", tr("Save")),
    ]
    labels = (
        tr("Top"),
        tr("Bottom"),
        tr("Front"),
        tr("Back"),
        tr("Left"),
        tr("Right"),
        tr("SWiso"),
        tr("SEiso"),
        tr("NEiso"),
        tr("NWiso"),
    )
    presets = [Option(name.upper(), label) for name, label in zip(VIEWS, labels, strict=True)]
    return named + presets


def view_titles() -> dict[str, str]:
    """Each view's name in menus, as AutoCAD's 3D Views menu."""
    return {
        "top": tr("&Top"),
        "bottom": tr("&Bottom"),
        "front": tr("&Front"),
        "back": tr("Bac&k"),
        "left": tr("&Left"),
        "right": tr("&Right"),
        "swiso": tr("&SW Isometric"),
        "seiso": tr("S&E Isometric"),
        "neiso": tr("&NE Isometric"),
        "nwiso": tr("N&W Isometric"),
    }


def view(ctx: CommandContext) -> CommandScript:
    """-VIEW, AutoCAD's: a preset view, or its named views (ADR 0051): ?
    lists them, Delete deletes some, Restore shows one again and Save
    saves the view shown, as seen and as zoomed. Saving and deleting are
    edits, each one undo step."""
    document = ctx.document()
    control = _control(ctx, document)
    choice = yield ctx.choose(tr("Enter an option"), view_options())
    if choice == "?":
        names = document.named_views()
        ctx.message(tr("Saved model views: {names}", names=", ".join(names) or tr("none")))
    elif choice == "D":
        typed = yield ctx.ask(tr("Enter view name(s) to delete"))
        for name in _names(typed):
            ctx.session.edit(document, partial(_delete_named, name=name))
    elif choice == "R":
        name = (yield ctx.ask(tr("Enter view name to restore"))).strip()
        if not control.see_named(name):
            raise CommandCancelledError(tr('Cannot find view "{name}".', name=name))
    elif choice == "S":
        name = (yield ctx.ask(tr("Enter view name to save"))).strip()
        taken = {n.upper(): n for n in document.named_views()}
        if name.upper() in taken:
            options = [Option("Y", tr("Yes")), Option("N", tr("No"))]
            replace = yield ctx.choose(
                tr('View "{name}" already exists. Replace it?', name=taken[name.upper()]),
                options,
                default="N",
            )
            if replace != "Y":
                return
        frame = control.frame()
        ctx.session.edit(document, lambda d: d.save_named_view(name, *frame))
    else:
        _show(ctx, control, choice.lower())


def _delete_named(document: CadDocument, name: str) -> CadChangeSet:
    return document.delete_named_view(name)


def _names(typed: str) -> list[str]:
    """The names in a list typed as AutoCAD's -VIEW takes it: separated
    by commas."""
    return [name.strip() for name in typed.split(",") if name.strip()]


def plan(ctx: CommandContext) -> CommandScript:
    """PLAN, AutoCAD's: the plan again, all of it. With no user coordinate
    systems yet it asks nothing."""
    _show(ctx, _control(ctx, ctx.document()), "top")
    return
    yield


def _control(ctx: CommandContext, document: CadDocument) -> ViewControl:
    control = None if ctx.ui is None else ctx.ui.view(document)
    if control is None:
        raise CommandCancelledError(tr("There is no view to change."))
    return control


def _show(ctx: CommandContext, control: ViewControl, name: str) -> None:
    control.set_view(name)
    if name in EDGE_ON:
        ctx.message(tr("Type points in this view: it sees the XY plane edge on."))
    if name != "top":
        ctx.message(tr("Object snaps, ORTHO and grips work in plan only, for now."))


def vscurrent(ctx: CommandContext) -> CommandScript:
    """VSCURRENT, AutoCAD's (ADR 0057 D7): sets the current viewport's
    visual style, kept in the drawing; CUrrent says which it is. A style
    not built yet is refused. Not an edit. SHADEMODE runs it."""
    control = _control(ctx, ctx.document())
    current = control.visual_style
    choice = yield ctx.choose(
        tr("Enter an option"), style_options(), default=STYLE_KEYS.get(current, "2")
    )
    titles = style_titles()
    if choice == "CU":
        ctx.message(tr("Current visual style: {style}", style=titles.get(current, current)))
        return
    style = next(s for s, key in STYLE_KEYS.items() if key == choice)
    if style not in BUILT_STYLES:
        raise CommandCancelledError(
            tr("The {style} visual style is not built yet.", style=titles[style])
        )
    control.set_visual_style(style)
    ctx.session.bus.publish(VisualStyleChanged(ctx.document().id))


def pan(ctx: CommandContext) -> CommandScript:
    """PAN, AutoCAD's (ADR 0050 D4): the left button pans the view until
    Esc or Enter. Not an edit; the middle button pans as always."""
    control = _control(ctx, ctx.document())
    control.set_panning(True)
    try:
        yield ctx.ask(tr("Press Esc or Enter to exit"), optional=True)
    finally:
        control.set_panning(False)


def rtzoom(ctx: CommandContext) -> CommandScript:
    """RTZOOM, AutoCAD's real-time zoom: dragging up with the left button
    zooms in, down zooms out, about the middle of the view, until Esc or
    Enter; the cursor is a magnifier. Not an edit."""
    control = _control(ctx, ctx.document())
    control.set_zooming(True)
    try:
        yield ctx.ask(tr("Press Esc or Enter to exit"), optional=True)
    finally:
        control.set_zooming(False)


def orbit(ctx: CommandContext) -> CommandScript:
    """3DORBIT, AutoCAD's (ADR 0050 D7): the left button orbits the view
    about the screen's center, Z kept up, until Esc or Enter. Not an edit;
    where the orbit leaves the view is kept in the drawing, as a view set
    from the cube."""
    control = _control(ctx, ctx.document())
    control.set_orbiting(True)
    try:
        yield ctx.ask(tr("Press Esc or Enter to exit"), optional=True)
    finally:
        control.set_orbiting(False)


#: -VPORTS 2's and 3's configurations, by key: the core's layout.
TWO = {"H": "two-horizontal", "V": "two-vertical"}
THREE = {
    "H": "three-horizontal",
    "V": "three-vertical",
    "A": "three-above",
    "B": "three-below",
    "L": "three-left",
    "R": "three-right",
}


def vports(ctx: CommandContext) -> CommandScript:
    """-VPORTS, AutoCAD's (ADR 0052 D5): 2, 3 and 4 divide the current
    viewport, SIngle keeps it alone, Join merges two that share a whole
    side, each picked by a click in it (Enter: the current one). Kept in
    the drawing, no edit; the named configurations wait."""
    document = ctx.document()
    session = ctx.session
    options = [
        Option("J", tr("Join")),
        Option("SI", tr("SIngle")),
        Option("2", "2"),
        Option("3", "3"),
        Option("4", "4"),
    ]
    choice = yield ctx.choose(tr("Enter an option"), options, default="3")
    current = document.current_viewport
    if choice == "SI":
        session.apply_viewport_layout(document, "single")
    elif choice == "J":
        # Enter keeps the current one, AutoCAD's default.
        yield ctx.point(
            tr("Select dominant viewport <current viewport>"), optional=True, viewport=True
        )
        dominant = document.current_viewport
        yield ctx.point(tr("Select viewport to join"), viewport=True)
        other = document.current_viewport
        if dominant is None or other is None or other == dominant:
            raise CommandCancelledError(tr("Select another viewport to join."))
        try:
            session.join_viewports(document, dominant, other)
        except CadError as error:
            raise CommandCancelledError(
                tr("The viewports do not share a whole side: they cannot be joined.")
            ) from error
    elif choice == "2":
        key = yield ctx.choose(
            tr("Enter a configuration option"),
            [Option("H", tr("Horizontal")), Option("V", tr("Vertical"))],
            default="V",
        )
        session.apply_viewport_layout(document, TWO[key], current)
    elif choice == "3":
        key = yield ctx.choose(
            tr("Enter a configuration option"),
            [
                Option("H", tr("Horizontal")),
                Option("V", tr("Vertical")),
                Option("A", tr("Above")),
                Option("B", tr("Below")),
                Option("L", tr("Left")),
                Option("R", tr("Right")),
            ],
            default="R",
        )
        session.apply_viewport_layout(document, THREE[key], current)
    else:
        session.apply_viewport_layout(document, "four-equal", current)


def _on_off(shown: bool) -> tuple[str, list[Option], str]:
    """AutoCAD's ON/OFF prompt, the current state its default."""
    options = [Option("ON", tr("ON")), Option("OFF", tr("OFF"))]
    return tr("Enter an option"), options, "ON" if shown else "OFF"


def navvcube(ctx: CommandContext) -> CommandScript:
    """NAVVCUBE, AutoCAD's: shows or hides the view cube in every viewport
    (ADR 0050 D1), the user's setting."""
    session = ctx.session
    choice = yield ctx.choose(*_on_off(session.navigation_display.view_cube))
    session.set_navigation_display(view_cube=choice == "ON")


def navbar(ctx: CommandContext) -> CommandScript:
    """NAVBAR, AutoCAD's: shows or hides the navigation bar in every
    viewport (ADR 0050 D1), the user's setting."""
    session = ctx.session
    choice = yield ctx.choose(*_on_off(session.navigation_display.navigation_bar))
    session.set_navigation_display(navigation_bar=choice == "ON")


def vpcontrol(ctx: CommandContext) -> CommandScript:
    """VPCONTROL, AutoCAD's system variable (ADR 0050 D1): shows (1) or
    hides (0) the viewport controls top left in every viewport, the
    user's setting."""
    session = ctx.session
    while True:
        value = yield ctx.number(
            tr("Enter new value for VPCONTROL"),
            default=1 if session.navigation_display.viewport_controls else 0,
            zero=True,
        )
        if value in (0, 1):
            break
        ctx.message(tr("VPCONTROL is 0 (viewport controls hidden) or 1 (shown)."))
    session.set_navigation_display(viewport_controls=value == 1)


def ucsicon(ctx: CommandContext) -> CommandScript:
    """UCSICON, AutoCAD's, ON and OFF only (ADR 0050 D1): shows or hides
    the world axes at the origin in every viewport, the user's setting.
    Its other options wait for user coordinate systems (ADR 0024 D5)."""
    session = ctx.session
    choice = yield ctx.choose(*_on_off(session.navigation_display.world_axes))
    session.set_navigation_display(world_axes=choice == "ON")


#: The view commands, with AutoCAD's alias.
def lwdisplay(ctx: CommandContext) -> CommandScript:
    """LWDISPLAY (ADR 0047 D1): shows (1) or hides (0) the drawing's
    lineweights, as AutoCAD's system variable; saved with the drawing, but
    no edit of it, as the status bar's Show/Hide Lineweight."""
    document = ctx.document()
    while True:
        value = yield ctx.number(
            tr("Enter new value for LWDISPLAY"),
            default=1 if document.lineweight_display else 0,
            zero=True,
        )
        if value in (0, 1):
            break
        ctx.message(tr("LWDISPLAY is 0 (lineweights hidden) or 1 (shown)."))
    ctx.session.set_lineweight_display(document, value == 1)


def transparencydisplay(ctx: CommandContext) -> CommandScript:
    """TRANSPARENCYDISPLAY (ADR 0048 D1): shows (1) or hides (0) transparency
    in every drawing, as AutoCAD's system variable; the user's setting, not
    the drawing's, as the status bar's Show/Hide Transparency."""
    session = ctx.session
    while True:
        value = yield ctx.number(
            tr("Enter new value for TRANSPARENCYDISPLAY"),
            default=1 if session.transparency_display else 0,
            zero=True,
        )
        if value in (0, 1):
            break
        ctx.message(tr("TRANSPARENCYDISPLAY is 0 (transparency hidden) or 1 (shown)."))
    session.set_transparency_display(value == 1)


def mspace(ctx: CommandContext) -> CommandScript:
    """MSPACE (ADR 0072 D4): enters a viewport of the layout in front, to
    work on the model through it: the one selected, the last one entered or
    the first."""
    document = ctx.document()
    if document.front_layout is None:
        raise CommandCancelledError(tr("This is model space already: choose a layout's tab."))
    if document.entered_viewport is not None:
        raise CommandCancelledError(tr("A viewport is entered already."))
    viewport = ctx.session.viewport_to_enter(document)
    if viewport is None:
        raise CommandCancelledError(tr("This layout has no viewport that shows the model."))
    ctx.session.enter_viewport(document, viewport)
    return
    yield


def pspace(ctx: CommandContext) -> CommandScript:
    """PSPACE (ADR 0072 D4): leaves the viewport entered, to work on the
    paper."""
    document = ctx.document()
    if document.front_layout is None:
        raise CommandCancelledError(tr("There is no paper in the Model tab: choose a layout's."))
    if document.entered_viewport is None:
        raise CommandCancelledError(tr("This is the paper already."))
    ctx.session.enter_viewport(document, None)
    return
    yield


def model(ctx: CommandContext) -> CommandScript:
    """MODEL: brings the Model tab to the front, as AutoCAD's."""
    ctx.session.show_layout(ctx.document(), None)
    return
    yield


VIEW_COMMANDS = (
    Command("-VIEW", view, ("-V",)),
    Command("PLAN", plan),
    Command("VSCURRENT", vscurrent, ("VS",)),
    Command("SHADEMODE", vscurrent),
    Command("LWDISPLAY", lwdisplay),
    Command("TRANSPARENCYDISPLAY", transparencydisplay),
    Command("PAN", pan, ("P",)),
    Command("RTZOOM", rtzoom),
    Command("3DORBIT", orbit, ("3DO", "ORBIT")),
    Command("NAVVCUBE", navvcube),
    Command("NAVBAR", navbar),
    Command("VPCONTROL", vpcontrol),
    Command("UCSICON", ucsicon),
    Command("-VPORTS", vports),
    Command("MSPACE", mspace, ("MS",)),
    Command("PSPACE", pspace, ("PS",)),
    Command("MODEL", model),
)

__all__ = [
    "BUILT_STYLES",
    "DEFAULT_STYLE",
    "EDGE_ON",
    "SHADED_STYLES",
    "VIEWS",
    "VIEW_COMMANDS",
    "VISUAL_STYLES",
    "style_titles",
    "view_titles",
]
