"""OBJECTSCALE, AIOBJECTSCALEADD and AIOBJECTSCALEREMOVE (ADR 0073 D6): the
scales the selected annotations have, all of them in a dialog or only the
current one. Whatever they change is one undo step."""

from collections.abc import Generator
from typing import Any

from arqstudiocad.commands import (
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
)
from arqstudiocad.commands.modify import Ids, done_selecting, select_objects
from arqstudiocad.core import CadDocument, CadError, CadObjectScales, CadScalesChange
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import same_scale
from arqstudiocad.object_scales import (
    Has,
    ObjectScalesEdit,
    added_text,
    change_scales,
    changed_text,
    none_annotative,
    removed_text,
)


def annotations_selected(
    ctx: CommandContext, document: CadDocument
) -> Generator[Any, Any, CadObjectScales | None]:
    """What the objects selected, or those the user selects now, have; None
    when none is annotative, which is said. Those selected before stay so."""
    if ctx.session.block_editor_of(document) is not None:
        raise CommandCancelledError(tr("Scales are not given in the block editor."))
    before = bool(ctx.session.selection(document))
    ids: Ids = yield from select_objects(ctx, document)
    if not before:
        done_selecting(ctx, document, ids)
    if not ids:
        return None
    held = document.annotations.of_objects(ids)
    if not held.annotative:
        ctx.message(none_annotative())
        return None
    return held


def check_scale_there(document: CadDocument) -> None:
    """Refuses to go on where no scale is current: the paper of a sheet."""
    if document.annotations.of_objects([]).current is None:
        raise CommandCancelledError(
            tr("On the paper there is no current scale: enter a viewport, or go to the Model tab.")
        )


def _change(
    ctx: CommandContext,
    document: CadDocument,
    held: CadObjectScales,
    add: list[float],
    remove: list[float],
) -> CadScalesChange:
    try:
        return change_scales(ctx.session, document, held.annotative, add, remove)
    except CadError as error:
        raise CommandCancelledError(str(error)) from error


def _current(ctx: CommandContext, *, add: bool) -> CommandScript:
    document = ctx.document()
    check_scale_there(document)
    held = yield from annotations_selected(ctx, document)
    if held is None or held.current is None:
        return
    scale = held.current
    if add:
        change = _change(ctx, document, held, [scale.reduction], [])
        ctx.message(added_text(change, scale.name))
    else:
        change = _change(ctx, document, held, [], [scale.reduction])
        ctx.message(removed_text(change, scale.name))


def add_current_scale(ctx: CommandContext) -> CommandScript:
    """AIOBJECTSCALEADD: gives them the current scale."""
    yield from _current(ctx, add=True)


def remove_current_scale(ctx: CommandContext) -> CommandScript:
    """AIOBJECTSCALEREMOVE: takes the current scale from them, but for those
    that have no other."""
    yield from _current(ctx, add=False)


def object_scale(ctx: CommandContext) -> CommandScript:
    """OBJECTSCALE: the dialog; without an interface, the prompts."""
    if ctx.ui is None:
        yield from object_scale_prompts(ctx)
        return
    document = ctx.document()
    held = yield from annotations_selected(ctx, document)
    if held is None:
        return
    edited = ctx.ui.edit_object_scales(document, held)
    if edited is None:
        raise CommandCancelledError()
    _write(ctx, document, edited)


def object_scale_prompts(ctx: CommandContext) -> CommandScript:
    """-OBJECTSCALE: lists their scales, adds and removes them by their names
    until it is left. Cancelled, nothing changes."""
    document = ctx.document()
    held = yield from annotations_selected(ctx, document)
    if held is None:
        return
    edited = ObjectScalesEdit(held)
    options = [
        Option("?", "?"),
        Option("A", tr("Add")),
        Option("D", tr("Delete")),
        Option("E", tr("Exit")),
    ]
    default = "A"
    while True:
        answer = yield ctx.choose(tr("Enter object scale option"), options, default=default)
        if answer == "E":
            if edited.complete:
                break
            ctx.message(tr("At least one scale is needed."))
            continue
        default = "E"
        if answer == "?":
            for (name, _reduction, objects), has in zip(held.scales, edited.now, strict=True):
                if has is not Has.NONE:
                    ctx.message(f"  {name:<16}{_who(edited, has, objects)}")
            continue
        wanted = Has.ALL if answer == "A" else Has.NONE
        name = yield ctx.ask(
            tr("Enter name of the scale to add")
            if answer == "A"
            else tr("Enter name of the scale to delete")
        )
        at = _named(document, held, name)
        if at is None:
            ctx.message(tr("There is no scale {name}.", name=name))
        elif edited.now[at] is not wanted:
            edited.toggle(at)
            if edited.now[at] is not wanted:
                edited.toggle(at)  # From some to none it goes through all.
    _write(ctx, document, edited)


def _who(edited: ObjectScalesEdit, has: Has, objects: int) -> str:
    return tr("all") if has is Has.ALL else tr("with it: {count}", count=str(objects))


def _named(document: CadDocument, held: CadObjectScales, name: str) -> int | None:
    """Which scale of the list ``name`` is, by its name or by what it is."""
    wanted = name.strip().casefold()
    for at, (known, _reduction, _objects) in enumerate(held.scales):
        if known.casefold() == wanted:
            return at
    said = document.parse_scale(name)
    scales = enumerate(held.scales)
    return next((at for at, (_n, r, _o) in scales if same_scale(r, said)), None)


def _write(ctx: CommandContext, document: CadDocument, edited: ObjectScalesEdit) -> None:
    if edited.add or edited.remove:
        change = _change(ctx, document, edited.held, edited.add, edited.remove)
        ctx.message(changed_text(change, edited.count))


OBJECT_SCALE_COMMANDS = (
    Command("OBJECTSCALE", object_scale),
    Command("-OBJECTSCALE", object_scale_prompts),
    Command("AIOBJECTSCALEADD", add_current_scale),
    Command("AIOBJECTSCALEREMOVE", remove_current_scale),
)
