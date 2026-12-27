"""The layers in each viewport of a layout (ADR 0072 D8): VPLAYER freezes
them in some viewports and not in others, says which ones are, and which
start frozen in the viewports to come."""

import fnmatch
from collections.abc import Generator
from typing import Any

from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.commands.modify import select_objects
from arqstudiocad.core import CadDocument, CadLayerInfo
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import chosen_viewports, front_layout


def viewports_picked(
    ctx: CommandContext, document: CadDocument
) -> Generator[Prompt | Background, Any, list[int]]:
    """Viewports of the sheet, selected before or now."""
    chosen = yield from select_objects(ctx, document)
    front = document.front_layout
    there = {v.id for v in document.layout_viewports(front)} if front is not None else set()
    ids = [entity for entity in chosen if entity in there]
    if not ids:
        ctx.message(tr("No viewport is selected. One is selected by its edge."))
    return ids


def layers_named(document: CadDocument, typed: str) -> list[CadLayerInfo]:
    """The layers ``typed`` names, commas between them, ``*`` and ``?`` for
    any letters."""
    patterns = [p.strip().casefold() for p in typed.split(",") if p.strip()]
    return [
        layer
        for layer in document.get_layers(count_objects=False)
        if any(fnmatch.fnmatchcase(layer.name.casefold(), p) for p in patterns)
    ]


def vplayer(ctx: CommandContext) -> CommandScript:
    """VPLAYER, AutoCAD's: Freeze, Thaw and Reset layers in the viewports
    chosen; Newfrz makes layers frozen in all of them; Vpvisdflt says which
    are in a new one; ? lists them. It goes on until Enter: one undo step."""
    document = ctx.document()
    if front_layout(document) is None:
        raise CommandCancelledError(
            tr("The layers of each viewport are a layout's: choose its tab.")
        )
    options = [
        Option("?", "?"),
        Option("F", tr("Freeze")),
        Option("T", tr("Thaw")),
        Option("R", tr("Reset")),
        Option("N", tr("Newfrz")),
        Option("V", tr("Vpvisdflt")),
        Option("E", tr("Exit")),
    ]
    document.begin_group("VPLAYER")
    try:
        while True:
            answer = yield ctx.choose(tr("Enter an option"), options, default="E")
            if answer == "E":
                return
            if answer == "?":
                yield from _list(ctx, document)
            elif answer == "N":
                yield from _new_frozen(ctx, document)
            elif answer == "V":
                yield from _in_new(ctx, document)
            else:
                yield from _in_some(ctx, document, answer)
    finally:
        document.end_group()


def _ask_layers(
    ctx: CommandContext, document: CadDocument, message: str
) -> Generator[Prompt, Any, list[CadLayerInfo]]:
    typed = yield ctx.ask(message, optional=True)
    found = layers_named(document, typed)
    if typed.strip() and not found:
        ctx.message(tr("No layer is called {name}.", name=typed.strip()))
    return found


def _in_some(ctx: CommandContext, document: CadDocument, answer: str) -> CommandScript:
    asked = {
        "F": tr("Enter names of layers to freeze, with commas; * for any"),
        "T": tr("Enter names of layers to thaw, with commas; * for any"),
        "R": tr("Enter names of layers to reset, with commas; * for any"),
    }
    layers = yield from _ask_layers(ctx, document, asked[answer])
    if not layers:
        return
    viewports = yield from _which(ctx, document)
    if not viewports:
        return
    # Reset leaves each as in a new viewport.
    frozen = {"F": True, "T": False}.get(answer)
    ids = [layer.id for layer in layers]
    ctx.session.edit(document, lambda d: d.freeze_layers_in(viewports, ids, frozen))
    said = {
        "F": tr("Frozen in the viewports chosen ({count}): {names}"),
        "T": tr("Thawed in the viewports chosen ({count}): {names}"),
        "R": tr("Reset in the viewports chosen ({count}): {names}"),
    }
    names = ", ".join(layer.name for layer in layers)
    ctx.message(said[answer].format(count=len(viewports), names=names))


def _which(
    ctx: CommandContext, document: CadDocument
) -> Generator[Prompt | Background, Any, list[int]]:
    """In which viewports: those entered or selected are the current ones."""
    front = document.front_layout
    everyone = [] if front is None else [v.id for v in document.layout_viewports(front)]
    current = [viewport.id for viewport in chosen_viewports(ctx.session, document)]
    options = [Option("A", tr("All")), Option("S", tr("Select"))]
    if current:
        options += [Option("C", tr("Current")), Option("X", tr("eXcept current"))]
    answer = yield ctx.choose(tr("In which viewports"), options, default="C" if current else "S")
    if answer == "A":
        return everyone
    if answer == "C":
        return current
    if answer == "X":
        return [viewport for viewport in everyone if viewport not in current]
    if document.entered_viewport is not None:
        # They are picked on the paper.
        ctx.session.enter_viewport(document, None)
    ctx.session.clear_selection(document)
    return (yield from viewports_picked(ctx, document))


def _new_frozen(ctx: CommandContext, document: CadDocument) -> CommandScript:
    typed = yield ctx.ask(
        tr("Enter names of new layers frozen in all viewports, with commas"), optional=True
    )
    names = list(dict.fromkeys(name.strip() for name in typed.split(",") if name.strip()))
    taken = [name for name in names if document.get_layer_by_name(name) is not None]
    if taken:
        ctx.message(tr("Layer {name} is there already.", name=taken[0]))
        return
    if names:
        ctx.session.edit(document, lambda d: d.create_frozen_layers(names)[1])
        ctx.message(tr("Layers made: {names}", names=", ".join(names)))


def _in_new(ctx: CommandContext, document: CadDocument) -> CommandScript:
    message = tr("Enter names of layers to change in new viewports, with commas; * for any")
    layers = yield from _ask_layers(ctx, document, message)
    if not layers:
        return
    options = [Option("F", tr("Frozen")), Option("T", tr("Thawed"))]
    answer = yield ctx.choose(tr("In new viewports they are"), options, default="T")
    ids = [layer.id for layer in layers]
    ctx.session.edit(document, lambda d: d.freeze_layers_in_new_viewports(ids, answer == "F"))
    names = ", ".join(layer.name for layer in layers)
    if answer == "F":
        ctx.message(tr("Layers frozen in new viewports: {names}", names=names))
    else:
        ctx.message(tr("Layers thawed in new viewports: {names}", names=names))


def _list(ctx: CommandContext, document: CadDocument) -> CommandScript:
    """The layers frozen in each viewport chosen, and in the new ones."""
    chosen = [viewport.id for viewport in chosen_viewports(ctx.session, document)]
    if not chosen:
        chosen = yield from viewports_picked(ctx, document)
    layers = document.get_layers(count_objects=False)
    names = {layer.id: layer.name for layer in layers}
    front = document.front_layout
    viewports = [] if front is None else document.layout_viewports(front)
    for number, viewport in enumerate(viewports, 1):
        if viewport.id in chosen:
            frozen = sorted(names[each] for each in viewport.frozen_layers if each in names)
            ctx.message(
                tr(
                    "Layers frozen in viewport {number}: {names}",
                    number=number,
                    names=", ".join(frozen) or tr("none of them"),
                )
            )
    new = ", ".join(layer.name for layer in layers if layer.is_frozen_in_new_viewports)
    ctx.message(tr("Layers frozen in new viewports: {names}", names=new or tr("none of them")))


VIEWPORT_LAYER_COMMANDS = (Command("VPLAYER", vplayer),)

__all__ = ["VIEWPORT_LAYER_COMMANDS", "layers_named", "viewports_picked"]
