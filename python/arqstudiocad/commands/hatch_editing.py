"""Hatches of the drawing made in another way (ADR 0070 D5): HATCHEDIT,
AutoCAD's (Spanish EDITSOMB), and what the ribbon's tab, as the Hatch Editor,
changes while hatches are selected.

:class:`HatchEditing` has what the tab knows of
:class:`~arqstudiocad.commands.hatch_making.HatchMaking`, and gives each
change to the hatches as it is made, one undo step. Nothing here is a
window."""

from collections.abc import Callable, Sequence
from dataclasses import fields, replace
from typing import Literal

from arqstudiocad.commands import Command, CommandContext, CommandScript, Option
from arqstudiocad.commands.hatch import (
    CORNERS,
    SETTERS,
    Asking,
    all_patterns,
    current_hatch,
    origin_prompt,
    settings_of,
)
from arqstudiocad.commands.hatch_making import HatchMaking, Pick
from arqstudiocad.core import CadDocument, CadError, CadHatchLook
from arqstudiocad.hatch_patterns import HatchPattern, bundled_patterns, drawn_pattern, same_lines
from arqstudiocad.hatch_settings import HatchSettings
from arqstudiocad.i18n import tr

type HatchPart = Literal[
    "fill", "islands", "origin", "background", "color", "layer", "transparency"
]
#: A click the tab's buttons ask for: where the pattern starts, or a hatch to
#: match.
type Clicked = Literal["origin", "match"]

#: The undo step of each change.
STEP = "HATCHEDIT"

#: The part of a hatch each setting is of. How its areas were found is of
#: none: that is its boundary.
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
}


class HatchEditing:
    """Hatches of ``document``, shown as the first of them is. What is
    changed in :attr:`settings` is given to all, each keeping the rest of
    what it has."""

    editing: Literal[True] = True
    #: Nothing is picked: its areas are those it has.
    picks: tuple[Pick, ...] = ()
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

    def _pattern(self, look: CadHatchLook) -> HatchPattern:
        """The one of ours or of the user's that ``look`` has, or its own
        when it is drawn in another way."""
        assert look.pattern is not None
        drawn = drawn_pattern(look.pattern, self.document)
        known = self._patterns.get(drawn.name.upper())
        return known if known is not None and same_lines(drawn, known) else drawn

    def again(self) -> None:
        """The drawing changed in some other way: an undo, another command."""
        if self._busy:
            return
        self._stepped = False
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

    def begin_typing(self) -> None:
        """A field is being typed in: what it changes until
        :meth:`end_typing` is one undo step."""
        self._typing, self._stepped = True, False

    def end_typing(self) -> None:
        self._typing = False

    def _tell(self) -> None:
        for tell in tuple(self.heard):
            tell()

    def _give(self, names: set[str]) -> None:
        if not self._ready():
            self._read()
            return
        document, session = self.document, self._ctx.session
        origin = self.settings.origin
        corner = origin if isinstance(origin, str) else None
        self._busy = True
        try:
            if self._typing and self._stepped and document.undo_name == STEP:
                # What was typed before this gives way to it.
                session.edit(document, lambda d: d.undo())
            self._stepped = False
            parts = sorted({PARTS[name] for name in names if name in PARTS})
            if parts:
                looks = [(each, self._look(each, names)) for each in self.ids]
                done = session.edit(document, lambda d: d.change_hatches(looks, parts))
                self._stepped = not done.is_empty
        except CadError as error:
            corner = None
            self._ctx.message(tr("Error: {message}", message=str(error)))
        finally:
            self._busy = False
        self._read()
        if corner is not None:
            # The button of the corner stays pressed.
            self.settings.origin = self._had.origin = corner

    def _look(self, hatch: int, names: set[str]) -> CadHatchLook:
        """How ``hatch`` is, with what ``names`` say of the settings."""
        own, document = replace(self.settings), self.document
        look = document.hatch_look(hatch)
        if look is not None:
            self._take(own, look)
        for name in names:
            setattr(own, name, getattr(self.settings, name))
        bounds = document.get_entity(hatch).bounds if isinstance(own.origin, str) else None
        return own.look_over(document, [] if bounds is None else [(bounds.min, bounds.max)])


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
    """What a button of the tab asks for: one click in the drawing."""

    def run(ctx: CommandContext) -> CommandScript:
        editing.mode = mode
        editing.changed()
        try:
            yield from _CLICKS[mode](ctx, editing)
        finally:
            editing.mode = None
            editing.changed()

    return Command(STEP, run, repeat=False)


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
    """What to change, each at once, until Enter."""
    options = [
        Option("P", tr("Properties")),
        Option("I", tr("Islands")),
        Option("O", tr("Origin")),
        Option("CO", tr("Color")),
        Option("B", tr("Background")),
        Option("LA", tr("Layer")),
        Option("T", tr("Transparency")),
        Option("M", tr("Match")),
        Option("X", tr("Exit")),
    ]
    ctx.message(current_hatch(editing.settings, editing.document))
    while True:
        answer = yield ctx.choose(tr("Enter what to change of the hatch"), options, default="X")
        if answer == "X":
            return
        if answer == "O":
            yield from _origin(ctx, editing)
        elif answer == "M":
            yield from _match(ctx, editing)
        else:
            yield from SETTERS[answer](ctx, editing.settings)
            editing.changed()
        if answer in ("P", "M"):
            ctx.message(current_hatch(editing.settings, editing.document))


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


_CLICKS = {"origin": _origin, "match": _match}


__all__ = ["Clicked", "HatchEditing", "HatchShown", "click_for", "hatch_edit", "hatch_edit_prompts"]
