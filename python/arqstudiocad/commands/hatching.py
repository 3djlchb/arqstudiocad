"""The commands of the hatches (ADR 0070): the manager of their patterns,
HATCH and HATCHEDIT, whose modules, :mod:`arqstudiocad.commands.hatch` and
:mod:`arqstudiocad.commands.hatch_editing`, are read when they first run:
start-up does without them and the patterns."""

from collections.abc import Generator
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Prompt,
)
from arqstudiocad.commands.modify import select_objects
from arqstudiocad.core import CadDocument
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr

if TYPE_CHECKING:
    from arqstudiocad.hatch_settings import Filling
    from arqstudiocad.pattern_drafts import PatternDraft


def hatch(ctx: CommandContext) -> CommandScript:
    """HATCH."""
    from arqstudiocad.commands.hatch import hatch as run

    yield from run(ctx)


def hatch_prompts(ctx: CommandContext) -> CommandScript:
    """-HATCH."""
    from arqstudiocad.commands.hatch import hatch_prompts as run

    yield from run(ctx)


def gradient(ctx: CommandContext) -> CommandScript:
    """GRADIENT."""
    from arqstudiocad.commands.hatch import gradient as run

    yield from run(ctx)


def hatch_edit(ctx: CommandContext) -> CommandScript:
    """HATCHEDIT."""
    from arqstudiocad.commands.hatch_editing import hatch_edit as run

    yield from run(ctx)


def hatch_edit_prompts(ctx: CommandContext) -> CommandScript:
    """-HATCHEDIT."""
    from arqstudiocad.commands.hatch_editing import hatch_edit_prompts as run

    yield from run(ctx)


def patterns_going_on(draft: "PatternDraft") -> Command:
    """HATCHPATTERNS from where its manager was left to pick in the drawing,
    opened from the Hatch tab."""
    return Command("HATCHPATTERNS", lambda ctx: _manager(ctx, draft), repeat=False)


def hatch_patterns(ctx: CommandContext) -> CommandScript:
    """HATCHPATTERNS: the hatch manager (ADR 0070 D2), with or without a
    drawing: what the user keeps is for all of them. It closes to pick the
    objects or the tile of a pattern made from the drawing, and opens again
    with what it had; or to hatch with what is chosen."""
    yield from _manager(ctx, None)


def _manager(ctx: CommandContext, draft: "PatternDraft | None") -> CommandScript:
    from arqstudiocad.pattern_drafts import PatternDraft

    # What was left to be picked, or the manager.
    answer: PatternDraft | Filling | bool | None = draft
    while True:
        if answer is None:
            answer = False if ctx.ui is None else ctx.ui.show_hatch_patterns(draft)
        if answer is False:
            raise CommandCancelledError(tr("The Hatch Manager is not available here."))
        if answer is True:
            return
        if not isinstance(answer, PatternDraft):
            from arqstudiocad.commands.hatch import hatch_with

            yield from hatch_with(ctx, answer)
            return
        document = ctx.document()
        if answer.pick == "objects":
            draft = yield from _pick_objects(ctx, document, answer)
        else:
            draft = yield from _mark_tile(ctx, document, answer)
        answer = None


def _pick_objects(
    ctx: CommandContext, document: CadDocument, draft: "PatternDraft"
) -> Generator[Prompt | Background, Any, "PatternDraft"]:
    """The objects selected now, in place of those there; these stay when
    none is."""
    ctx.session.clear_selection(document)
    ids = yield from select_objects(ctx, document, edits=False)
    ctx.session.clear_selection(document)
    if not ids:
        return replace(draft, pick=None)
    usable = tuple(entity for entity, _chords in document.chords(ids, 3))
    if count := len(ids) - len(usable):
        ctx.message(tr("Objects a pattern cannot be made of, left out: {count}.", count=count))
    return replace(draft, ids=usable or ids, out=frozenset(), pick=None)


def _mark_tile(
    ctx: CommandContext, document: CadDocument, draft: "PatternDraft"
) -> Generator[Prompt | Background, Any, "PatternDraft"]:
    """The tile between two opposite corners."""
    unit = document.millimetres_per_unit()
    first = yield ctx.point(tr("Specify first corner of the tile"))
    while True:
        other = yield ctx.point(
            tr("Specify opposite corner"), base=first, drag=Drag("rectangle", band=False)
        )
        marked = draft.with_tile(first, other, unit)
        if marked is not draft:
            return replace(marked, pick=None)
        ctx.message(tr("The tile needs a width and a height."))


HATCH_COMMANDS = (
    Command("HATCH", hatch, ("H",)),
    Command("-HATCH", hatch_prompts, ("-H",)),
    Command("GRADIENT", gradient, ("GD",)),
    Command("HATCHEDIT", hatch_edit, ("HE",)),
    Command("-HATCHEDIT", hatch_edit_prompts),
    Command("HATCHPATTERNS", hatch_patterns, ("HPT",)),
)

__all__ = ["HATCH_COMMANDS"]
