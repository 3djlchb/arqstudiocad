"""Hatches of the drawing made in another way (ADR 0070 D5): HATCHEDIT,
AutoCAD's (Spanish EDITSOMB), and what the ribbon's tab, as the Hatch Editor,
changes while hatches are selected: how they are filled, and what.

:class:`HatchEditing` has what the tab knows of
:class:`~arqstudiocad.commands.hatch_making.HatchMaking`, and gives each
change to the hatches as it is made, one undo step. Nothing here is a
window."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import fields, replace
from functools import partial
from typing import Literal, override

from arqstudiocad.commands import Command, CommandContext, CommandScript, Option
from arqstudiocad.commands.hatch import (
    CORNERS,
    SETTERS,
    Asking,
    all_patterns,
    clicked,
    current_hatch,
    fill_objects,
    message_of,
    origin_prompt,
    settings_of,
    tell_totals,
)
from arqstudiocad.commands.hatch_making import HatchMaking, Pick
from arqstudiocad.commands.modify import select_objects
from arqstudiocad.core import (
    CadChangeSet,
    CadDocument,
    CadError,
    CadHatchArea,
    CadHatchLook,
    Point,
)
from arqstudiocad.events import DocumentChanged
from arqstudiocad.hatch_patterns import HatchPattern, bundled_patterns, drawn_pattern, same_lines
from arqstudiocad.hatch_settings import Filling, HatchSettings, SolidFill
from arqstudiocad.i18n import tr

type HatchPart = Literal[
    "fill", "islands", "origin", "background", "color", "layer", "transparency", "associative"
]
#: What a click changes of the boundary of one hatch, until Enter.
type Bounding = Literal["points", "remove", "island"]
#: What the tab's buttons ask for: those clicks, closed objects, where the
#: pattern starts, a hatch to match, or something of the boundaries of all.
type Clicked = Literal[
    "points", "remove", "island", "objects", "origin", "match", "recreate", "separate"
]

#: The undo step of each change.
STEP = "HATCHEDIT"

#: The part of a hatch each setting is of. How areas are found is of none.
PARTS: dict[str, HatchPart] = {
    "kind": "fill",
    "pattern": "fill",
    "scale": "fill",
    "angle": "fill",
    "spacing": "fill",
    "double": "fill",
    "gradient": "fill",
    "colors": "fill",
    "centered": "fill",
    "color": "color",
    "layer": "layer",
    "transparency": "transparency",
    "background": "background",
    "background_transparency": "background",
    "origin": "origin",
    "islands": "islands",
    "associative": "associative",
}


def pattern_of(
    look: CadHatchLook, document: CadDocument, patterns: Mapping[str, HatchPattern]
) -> HatchPattern:
    """The one of ``patterns``, by their names in capitals, that ``look`` has
    in ``document``, or its own when it is drawn in another way."""
    assert look.pattern is not None
    drawn = drawn_pattern(look.pattern, document)
    known = patterns.get(drawn.name.upper())
    return known if known is not None and same_lines(drawn, known) else drawn


class HatchBounds(HatchMaking):
    """The areas a hatch of ``document`` fills, to be changed by the clicks
    that make one. Each is given to the hatch as it is made
    (:meth:`HatchEditing.fill`)."""

    #: Nothing is asked for until a button of the tab is pressed.
    asking = True

    def __init__(
        self, ctx: CommandContext, document: CadDocument, settings: HatchSettings, hatch: int
    ) -> None:
        super().__init__(ctx, settings, document)
        self.asking = True
        self._keep(document.areas_of_hatch(hatch))

    def _keep(self, areas: Sequence[CadHatchArea]) -> None:
        self.picks = (Pick(None, (), areas=tuple(areas)),) if areas else ()

    def settle(self) -> None:
        """They are those of the hatch now: other settings do not look for
        them again."""
        self._keep([area for pick in self.picks for area in self.found(pick)[0]])

    @override
    def pick(self, point: Point) -> Literal["", "nothing", "filled"]:
        if any(area.fills(point) for area in self.areas()):
            return "filled"
        return super().pick(point)

    @override
    def painted(self) -> Sequence[CadHatchArea]:
        return self.hovered()

    @override
    def trouble(self) -> None:
        return None


class HatchEditing:
    """Hatches of ``document``, shown as the first of them is. What is
    changed in :attr:`settings` is given to all, each keeping the rest of
    what it has."""

    editing: Literal[True] = True
    asking = False

    def __init__(
        self,
        ctx: CommandContext,
        document: CadDocument,
        ids: Sequence[int],
        ready: Callable[[], bool] = lambda: True,
    ) -> None:
        """``ready`` ends what is in the way of a change; False if it cannot
        be made now."""
        self._ctx, self._ready = ctx, ready
        self.document, self.ids = document, tuple(ids)
        #: Called after every change.
        self.heard: list[Callable[[], None]] = []
        #: What a click is for, while a button of the tab asks for one.
        self.mode: Clicked | None = None
        own = [] if ctx.ui is None else ctx.ui.own_hatch_patterns()
        self._patterns = {p.name.upper(): p for p in [*bundled_patterns(), *own]}
        # What it does not say, the pattern of a solid one, as the next hatch
        # would have it.
        self.settings = replace(settings_of(ctx, document))
        self._busy = False
        #: Whether a field is being typed in, and whether that made the drawing's last undo step.
        self._typing = self._stepped = False
        self._bounds: HatchBounds | None = None
        #: How many undo steps the drawing had after each click on them.
        self._clicks: list[int] = []
        self._read()

    # How they are

    def _read(self) -> None:
        look = self.document.hatch_look(self.ids[0])
        if look is not None:
            self._take(self.settings, look)
        #: As the hatches have it.
        self._had = replace(self.settings)

    def _take(self, settings: HatchSettings, look: CadHatchLook) -> None:
        """``settings`` as ``look`` is."""
        patterns = {}
        if look.pattern is not None:
            patterns[look.pattern[0].upper()] = self._pattern(look)
        settings.match(look, patterns)
        settings.origin = look.origin
        settings.associative = look.associative

    def _pattern(self, look: CadHatchLook) -> HatchPattern:
        """The one of ours or of the user's that ``look`` has, or its own
        when it is drawn in another way."""
        return pattern_of(look, self.document, self._patterns)

    def again(self) -> None:
        """The drawing changed in some other way: an undo, another command."""
        if self._busy:
            return
        self._stepped = False
        self._forget_bounds()
        if self.document.hatches_among(self.ids[:1]):
            self._read()
            self._tell()

    # Changes

    def changed(self) -> None:
        """Gives the hatches what :attr:`settings` have now that they had
        not, and tells those that show them."""
        names = {
            each.name
            for each in fields(HatchSettings)
            if getattr(self.settings, each.name) != getattr(self._had, each.name)
        }
        if names:
            self._give(names)
        self._tell()

    def like(self, look: CadHatchLook, patterns: Sequence[HatchPattern]) -> bool:
        """Makes them as ``look`` is, all but where the pattern starts; False
        when its pattern is not one of ``patterns``."""
        if not self.settings.match(look, {p.name.upper(): p for p in patterns}):
            return False
        self.changed()
        return True

    def each(self, change: Callable[[HatchSettings], None], names: Iterable[str]) -> None:
        """Makes ``change`` to how each of them is, by itself: a coordinate
        of the origin, one of two colors. ``names`` are the settings it
        changes; the first hatch may have them so already."""
        self._give(set(names), change)
        self._tell()

    def fill_with(self, filling: Filling) -> None:
        """Fills them all with ``filling``."""
        names = {
            "pattern": ("kind", "pattern", "scale"),
            "solid": ("kind", "color"),
            "gradient": ("kind", "gradient", "colors", "angle", "centered"),
        }
        kind = (
            "pattern"
            if isinstance(filling, HatchPattern)
            else "solid"
            if isinstance(filling, SolidFill)
            else "gradient"
        )
        self.each(lambda settings: settings.fill_with(filling), names[kind])

    def begin_typing(self) -> None:
        """A field is being typed in: what it changes until
        :meth:`end_typing` is one undo step."""
        self._typing, self._stepped = True, False

    def end_typing(self) -> None:
        self._typing = False

    def _tell(self) -> None:
        for tell in tuple(self.heard):
            tell()
        if self._bounds is not None:
            self._bounds.changed()

    def _give(self, names: set[str], change: Callable[[HatchSettings], None] | None = None) -> None:
        """Gives them what the settings have for ``names``, or what
        ``change`` does to each."""
        if not self._ready():
            self._read()
            return
        document, session = self.document, self._ctx.session
        origin = self.settings.origin
        corner = origin if isinstance(origin, str) else None
        if change is not None and "origin" in names:
            corner = None  # it no longer starts there
        self._busy = True
        try:
            if self._typing and self._stepped and document.undo_name == STEP:
                # What was typed before this gives way to it.
                session.edit(document, lambda d: d.undo())
            self._stepped = False
            parts = sorted({PARTS[name] for name in names if name in PARTS})
            if parts:
                looks = [(each, self._look(each, names, change)) for each in self.ids]
                done = session.edit(document, lambda d: d.change_hatches(looks, parts))
                self._stepped = not done.is_empty
            if "islands" in names:
                self._forget_bounds()  # others count
        except CadError as error:
            corner = None
            self._ctx.message(tr("Error: {message}", message=str(error)))
        finally:
            self._busy = False
        self._read()
        if corner is not None:
            # The button of the corner stays pressed.
            self.settings.origin = self._had.origin = corner

    def _look(
        self,
        hatch: int,
        names: set[str],
        change: Callable[[HatchSettings], None] | None = None,
    ) -> CadHatchLook:
        """How ``hatch`` is, with what ``names`` say of the settings, or
        after ``change``."""
        own, document = replace(self.settings), self.document
        look = document.hatch_look(hatch)
        if look is not None:
            self._take(own, look)
        if change is not None:
            change(own)
        else:
            for name in names:
                setattr(own, name, getattr(self.settings, name))
        bounds = document.get_entity(hatch).bounds if isinstance(own.origin, str) else None
        return own.look_over(document, [] if bounds is None else [(bounds.min, bounds.max)])

    # What it fills

    @property
    def one(self) -> bool:
        """Whether it is a single hatch, whose areas can be others."""
        return len(self.ids) == 1

    @property
    def bounds(self) -> HatchBounds:
        """Those of the hatch, the first one's."""
        if self._bounds is None:
            self._bounds = HatchBounds(self._ctx, self.document, self.settings, self.ids[0])
            self._aim_bounds()
        return self._bounds

    def _aim_bounds(self) -> None:
        """A click on them is for what is asked now, if anything."""
        if self._bounds is not None:
            mode = self.mode if self.mode in ("points", "remove", "island") else None
            self._bounds.asking = mode is None
            self._bounds.go(mode or "points")

    def go(self, mode: Clicked | None) -> None:
        """What is asked in the drawing is ``mode``, or nothing more."""
        self.mode = mode
        self._aim_bounds()
        self._tell()

    def _forget_bounds(self) -> None:
        self._bounds, self._clicks = None, []

    def fill(self) -> bool:
        """Gives the hatch the areas :attr:`bounds` have now. If it cannot
        have them, says why, and they are those they were."""
        bounds, document, done = self.bounds, self.document, False
        areas = bounds.areas()
        before = document.areas_of_hatch(self.ids[0])
        if not areas:
            self._ctx.message(tr("A hatch needs at least one area."))
        elif before and any(abs(area.height - before[0].height) > 1e-9 for area in areas):
            self._ctx.message(tr("That area is at another height than the hatch."))
        else:
            done = self._edit(lambda d: d.change_hatch_area(self.ids[0], areas)) is not None
        if done:
            bounds.settle()
            self._clicks.append(len(document.undo_history))
        else:
            bounds.undo()
        self._tell()
        return done

    @property
    def undoable(self) -> bool:
        """Whether the drawing's last step is a click on its areas."""
        return self._clicks[-1:] == [len(self.document.undo_history)]

    def undo(self) -> None:
        """The last click on its areas is not."""
        self._edit(lambda d: d.undo())
        self._clicks.pop()
        self.bounds.undo()
        self._tell()

    def separate(self) -> int:
        """A hatch for each area; how many there are now, 0 if it cannot be."""
        made: list[int] = []

        def split(document: CadDocument) -> CadChangeSet:
            new, changes = document.separate_hatches(self.ids)
            made.extend(new)
            return changes

        if self._edit(split) is None:
            return 0
        self.ids = (*self.ids, *made)
        self._forget_bounds()
        self._ctx.session.select(self.document, made)
        return len(self.ids)

    def recreate(self, *, regions: bool, associate: bool) -> int:
        """Their boundaries as objects, of the current layer, which they
        follow from now on if ``associate``; how many."""
        made: list[int] = []

        def draw(document: CadDocument) -> CadChangeSet:
            new, changes = document.make_hatch_boundaries(self.ids, regions, associate)
            made.extend(new)
            return changes

        self._edit(draw)
        return len(made)

    def _edit(self, change: Callable[[CadDocument], CadChangeSet]) -> CadChangeSet | None:
        """Makes ``change`` in the drawing; None, saying why, if it cannot."""
        self._busy = True
        try:
            return self._ctx.session.edit(self.document, change)
        except CadError as error:
            self._ctx.message(tr("Error: {message}", message=str(error)))
            return None
        finally:
            self._busy = False


#: A hatch the ribbon's tab shows: made now, or the drawing's changed.
type HatchShown = HatchMaking | HatchEditing


def hatch_edit(ctx: CommandContext) -> CommandScript:
    """HATCHEDIT: the hatches selected, or one clicked, in the Hatch Editor
    tab; by the command line when there is no ribbon."""
    editing = yield from _chosen(ctx)
    session = ctx.session
    if session.selection(editing.document) != editing.ids:
        session.clear_selection(editing.document)
        session.select(editing.document, editing.ids)
    if ctx.ui is None or not ctx.ui.show_hatching(editing):
        yield from _asked(ctx, editing)


def hatch_edit_prompts(ctx: CommandContext) -> CommandScript:
    """-HATCHEDIT: by the command line alone."""
    yield from _asked(ctx, (yield from _chosen(ctx)))


def click_for(editing: HatchEditing, mode: Clicked) -> Command:
    """What a button of the tab asks for in the drawing."""

    def run(ctx: CommandContext) -> CommandScript:
        yield from _clicks(mode, ctx, editing)

    return Command(STEP, run, repeat=False)


def _clicks(mode: Clicked, ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    editing.go(mode)
    try:
        yield from _CLICKS[mode](ctx, editing)
    finally:
        editing.go(None)


def _chosen(ctx: CommandContext) -> Asking[HatchEditing]:
    document = ctx.document()
    ids = document.hatches_among(ctx.session.selection(document))
    while not ids:
        point = yield ctx.point(tr("Click the hatch to change"))
        there = document.hatch_at(point)
        ids = [] if there is None else document.hatches_among([there])
        if not ids:
            ctx.message(tr("There is no hatch there."))
    return HatchEditing(ctx, document, ids)


def _asked(ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    """What to change, each at once, until Enter; knowing what changes the
    drawing meanwhile, as an undo by a button of the window."""

    def changed(event: DocumentChanged) -> None:
        if event.document_id == editing.document.id:
            editing.again()

    subscription = ctx.session.bus.subscribe(DocumentChanged, changed)
    try:
        yield from _options_asked(ctx, editing)
    finally:
        subscription.cancel()


def _options_asked(ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    ctx.message(current_hatch(editing.settings, editing.document))
    while True:
        answer = yield ctx.choose(
            tr("Enter what to change of the hatch"), _options(editing), default="X"
        )
        if answer == "X":
            return
        if answer in _ASKED:
            yield from _clicks(_ASKED[answer], ctx, editing)
        else:
            yield from SETTERS[answer](ctx, editing.settings)
            editing.changed()
        if answer in ("P", "M"):
            ctx.message(current_hatch(editing.settings, editing.document))


def _options(editing: HatchEditing) -> list[Option]:
    clicks = [
        Option("K", tr("Pick points")),
        Option("S", tr("Select objects")),
        Option("R", tr("Remove")),
        Option("IS", tr("One island")),
        Option("G", tr("Gap tolerance")),
    ]
    return [
        *(clicks if editing.one else ()),
        Option("P", tr("Properties")),
        Option("I", tr("Islands")),
        Option("O", tr("Origin")),
        Option("CO", tr("Color")),
        Option("B", tr("Background")),
        Option("LA", tr("Layer")),
        Option("T", tr("Transparency")),
        Option("SE", tr("Separate hatches")),
        # One that follows nothing cannot be told what to follow.
        *([Option("A", tr("Associative hatch"))] if editing.settings.associative else ()),
        Option("RB", tr("Recreate boundary")),
        Option("M", tr("Match")),
        Option("X", tr("Exit")),
    ]


def _areas(mode: Bounding, ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    """Clicks that change what it fills, each at once, until Enter."""
    if not _is_bounded(ctx, editing):
        return
    while True:
        options = [Option("U", tr("Undo"))] if editing.undoable else []
        answer = yield ctx.point(message_of(mode), options=options, optional=True)
        if answer is None:
            return
        if answer != "U":
            told = clicked(ctx, editing.bounds, answer) and editing.fill()
        elif told := editing.undoable:
            editing.undo()
        else:  # undone in some other way since it was asked
            ctx.message(tr("Nothing to undo."))
        if told:
            tell_totals(ctx, editing.bounds)


def _objects(ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    """The closed objects selected, filled too."""
    if not _is_bounded(ctx, editing):
        return
    session, document = ctx.session, editing.document
    session.clear_selection(document)
    try:
        ids = yield from select_objects(ctx, document, edits=False)
    finally:
        session.clear_selection(document)
        session.select(document, editing.ids)
    if fill_objects(ctx, editing.bounds, ids or ()) and editing.fill():
        tell_totals(ctx, editing.bounds)


def _is_bounded(ctx: CommandContext, editing: HatchEditing) -> bool:
    """Whether what it fills can be changed; says so when not."""
    if editing.bounds.areas():
        return True
    ctx.message(tr("What this hatch fills cannot be changed."))
    return False


def _recreate(ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    """Their boundaries as objects, for when they were erased."""
    kind = yield ctx.choose(
        tr("Enter type of boundary object"),
        [Option("R", tr("Region")), Option("P", tr("Polyline"))],
        default="P",
    )
    follow = yield ctx.choose(
        tr("Associate the hatch with the new boundary?"),
        [Option("Y", tr("Yes")), Option("N", tr("No"))],
        default="Y",
    )
    if count := editing.recreate(regions=kind == "R", associate=follow == "Y"):
        ctx.message(tr("Objects made: {count}.", count=count))


def _separate(ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    """A hatch for each area."""
    before = len(editing.ids)
    count = editing.separate()
    if count > before:
        ctx.message(tr("Hatches now: {count}.", count=count))
    elif count:
        ctx.message(tr("There is only one area in each hatch."))
    return
    yield


def _origin(ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    answer = yield origin_prompt(ctx)
    if isinstance(answer, tuple):
        editing.settings.origin = answer
    else:
        editing.settings.origin = CORNERS.get(answer, (0.0, 0.0))
    editing.changed()


def _match(ctx: CommandContext, editing: HatchEditing) -> Asking[None]:
    document = editing.document
    while True:
        point = yield ctx.point(tr("Click the hatch to make this one like"))
        there = document.hatch_at(point)
        look = None if there is None else document.hatch_look(there)
        if look is None:
            ctx.message(tr("There is no hatch there."))
        elif editing.like(look, all_patterns(ctx, document)):
            return
        else:
            ctx.message(tr("The pattern of that hatch cannot be used here."))


_CLICKS: dict[Clicked, Callable[[CommandContext, HatchEditing], Asking[None]]] = {
    "points": partial(_areas, "points"),
    "remove": partial(_areas, "remove"),
    "island": partial(_areas, "island"),
    "objects": _objects,
    "origin": _origin,
    "match": _match,
    "recreate": _recreate,
    "separate": _separate,
}
#: The options that ask for one of them.
_ASKED: dict[str, Clicked] = {
    "K": "points",
    "R": "remove",
    "IS": "island",
    "S": "objects",
    "O": "origin",
    "M": "match",
    "RB": "recreate",
    "SE": "separate",
}


__all__ = [
    "Clicked",
    "HatchBounds",
    "HatchEditing",
    "HatchShown",
    "click_for",
    "hatch_edit",
    "hatch_edit_prompts",
    "pattern_of",
]
