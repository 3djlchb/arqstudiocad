"""The layer tools, as AutoCAD's (ADR 0060 D3, delivery 5): a layer changed
by picking what is on it, without looking for its name.

LAYOFF and LAYFRZ go on picking until Enter; LAYLCK, LAYULK and LAYMCUR
take one object; LAYISO, LAYMCH and LAYCUR a selection; LAYUNISO, LAYON and
LAYTHW ask nothing. Objects selected before the command are its answer.
Each command is one undo step, and what LAYOFF and LAYFRZ did before Esc
stays, as in AutoCAD.
"""

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from typing import Any

from arqstudiocad.commands import (
    Command,
    CommandContext,
    CommandScript,
    Option,
    Picked,
    Prompt,
)
from arqstudiocad.commands.modify import Ids, done_selecting, select_objects
from arqstudiocad.core import CadChangeSet, CadDocument, CadLayerInfo
from arqstudiocad.i18n import tr


def _isolated(document: CadDocument) -> str:
    """Where what LAYISO hid in ``document`` is remembered: the layers it
    turned off, and the layer that was current and the one it made so."""
    return f"LAYISO:{document.id}"


def _layers(document: CadDocument) -> list[CadLayerInfo]:
    return document.get_layers(count_objects=False)


def _layer_of(document: CadDocument, entity_id: int) -> CadLayerInfo:
    layer = document.get_layer_by_name(document.get_entity(entity_id).layer)
    # A drawing may name a layer it lacks; the core reads it as layer 0.
    return layer if layer is not None else document.get_layer_by_name("0") or _layers(document)[0]


def _layers_of(document: CadDocument, ids: Ids) -> list[CadLayerInfo]:
    """The layers of ``ids``, each once, in the order selected."""
    found = {layer.id: layer for layer in (_layer_of(document, i) for i in ids)}
    return list(found.values())


@contextmanager
def _one_step(document: CadDocument, name: str) -> Iterator[None]:
    """What is done inside is undone at once; kept if Esc ends it."""
    document.begin_group(name)
    try:
        yield
    finally:
        document.end_group()


def _changed(ctx: CommandContext, document: CadDocument, changes: CadChangeSet) -> None:
    ctx.session.report(document, changes)


type _Change = Callable[[CommandContext, CadDocument, CadLayerInfo], Generator[Prompt, Any, bool]]


def _pick_layers(ctx: CommandContext, name: str, message: str, change: _Change) -> CommandScript:
    """LAYOFF's and LAYFRZ's loop: ``change`` each layer picked, which says
    whether it did, until Enter; Undo takes back the last one."""
    document = ctx.document()
    chosen = ctx.session.selection(document)
    ctx.session.clear_selection(document)
    with _one_step(document, name):
        if chosen:
            for layer in _layers_of(document, chosen):
                yield from change(ctx, document, layer)
            return
        done: list[CadLayerInfo] = []
        while True:
            options = [Option("U", tr("Undo"))] if done else []
            picked = yield ctx.entity(message, options, optional=True)
            if picked is None:
                return
            if picked == "U":
                layer = done.pop()
                _changed(ctx, document, document.set_layer_visible(layer.id, layer.is_visible))
                _changed(ctx, document, document.set_layer_frozen(layer.id, layer.is_frozen))
                ctx.message(tr("Layer {name} is as it was.", name=layer.name))
                continue
            assert isinstance(picked, Picked)
            layer = _layer_of(document, picked.entity_id)
            if (yield from change(ctx, document, layer)):
                done.append(layer)


def _turn_off(
    ctx: CommandContext, document: CadDocument, layer: CadLayerInfo
) -> Generator[Prompt, Any, bool]:
    if layer.id == document.current_layer.id:
        # What is drawn next would not be seen: asked first, as AutoCAD.
        answer = yield ctx.choose(
            tr("Layer {name} is current. Turn it off anyway?", name=layer.name),
            [Option("Y", tr("Yes")), Option("N", tr("No"))],
            default="N",
        )
        if answer != "Y":
            return False
    _changed(ctx, document, document.set_layer_visible(layer.id, False))
    ctx.message(tr("Layer {name} has been turned off.", name=layer.name))
    return True


def _freeze(
    ctx: CommandContext, document: CadDocument, layer: CadLayerInfo
) -> Generator[Prompt, Any, bool]:
    if layer.id == document.current_layer.id:
        ctx.message(tr("The current layer cannot be frozen."))
        return False
    _changed(ctx, document, document.set_layer_frozen(layer.id, True))
    ctx.message(tr("Layer {name} has been frozen.", name=layer.name))
    return True
    yield


def layoff(ctx: CommandContext) -> CommandScript:
    yield from _pick_layers(
        ctx, "LAYOFF", tr("Select an object on the layer to be turned off"), _turn_off
    )


def layfrz(ctx: CommandContext) -> CommandScript:
    yield from _pick_layers(
        ctx, "LAYFRZ", tr("Select an object on the layer to be frozen"), _freeze
    )


def _one_layer(
    ctx: CommandContext, document: CadDocument, message: str
) -> Generator[Prompt, Any, CadLayerInfo | None]:
    """The layer of the objects selected, if they are on one; otherwise of
    the object picked now, ``None`` for Enter."""
    chosen = _layers_of(document, ctx.session.selection(document))
    ctx.session.clear_selection(document)
    if len(chosen) == 1:
        return chosen[0]
    picked = yield ctx.entity(message, optional=True)
    return None if picked is None else _layer_of(document, picked.entity_id)


def _lock(ctx: CommandContext, message: str, locked: bool) -> CommandScript:
    document = ctx.document()
    layer = yield from _one_layer(ctx, document, message)
    if layer is None:
        return
    if layer.is_locked == locked:
        ctx.message(
            tr("Layer {name} is already locked.", name=layer.name)
            if locked
            else tr("Layer {name} is not locked.", name=layer.name)
        )
        return
    with _one_step(document, "LAYLCK" if locked else "LAYULK"):
        _changed(ctx, document, document.set_layer_locked(layer.id, locked))
    ctx.message(
        tr("Layer {name} has been locked.", name=layer.name)
        if locked
        else tr("Layer {name} has been unlocked.", name=layer.name)
    )


def laylck(ctx: CommandContext) -> CommandScript:
    yield from _lock(ctx, tr("Select an object on the layer to be locked"), True)


def layulk(ctx: CommandContext) -> CommandScript:
    yield from _lock(ctx, tr("Select an object on the layer to be unlocked"), False)


def laymcur(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    layer = yield from _one_layer(
        ctx, document, tr("Select object whose layer will become current")
    )
    if layer is None:
        return
    if layer.id != document.current_layer.id:
        with _one_step(document, "LAYMCUR"):
            _changed(ctx, document, document.set_current_layer(layer.id))
    ctx.message(tr("{name} is now the current layer.", name=layer.name))


def layiso(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    chosen = yield from select_objects(ctx, document, edits=False)
    if not chosen:
        return
    kept = _layers_of(document, chosen)
    done_selecting(ctx, document, chosen)
    keep = {layer.id for layer in kept}
    hidden = [layer for layer in _layers(document) if layer.is_visible and layer.id not in keep]
    current = document.current_layer
    now = current if current.id in keep else kept[0]
    with _one_step(document, "LAYISO"):
        for layer in hidden:
            _changed(ctx, document, document.set_layer_visible(layer.id, False))
        if now.id != current.id:
            # What is drawn next is seen.
            _changed(ctx, document, document.set_current_layer(now.id))
    if hidden:
        ctx.remembered[_isolated(document)] = (
            tuple(layer.id for layer in hidden),
            current.id,
            now.id,
        )
    if len(kept) == 1:
        ctx.message(tr("Layer {name} has been isolated.", name=kept[0].name))
    else:
        ctx.message(tr("{count} layers have been isolated.", count=len(kept)))
    if now.id != current.id:
        ctx.message(tr("{name} is now the current layer.", name=now.name))


def layuniso(ctx: CommandContext) -> CommandScript:
    """What LAYISO turned off, turned on, and the layer that was current
    current again; what was changed since by hand stays."""
    document = ctx.document()
    hidden, before, made = ctx.remembered.pop(_isolated(document), ((), 0, 0))
    layers = {layer.id: layer for layer in _layers(document)}
    back = [i for i in hidden if i in layers and not layers[i].is_visible]
    if not back:
        ctx.message(tr("No layers are hidden by LAYISO."))
        return
    with _one_step(document, "LAYUNISO"):
        for layer_id in back:
            _changed(ctx, document, document.set_layer_visible(layer_id, True))
        was = layers.get(before)
        if document.current_layer.id == made != before and was is not None and not was.is_frozen:
            _changed(ctx, document, document.set_current_layer(before))
    ctx.message(tr("Layers isolated by LAYISO have been restored."))
    return
    yield


def _move(
    ctx: CommandContext, document: CadDocument, name: str, ids: Ids, layer: CadLayerInfo
) -> None:
    """Moves ``ids`` to ``layer``, those that are not on it already."""
    others = tuple(e.id for e in document.get_entities(ids) if e.layer != layer.name)
    if others:
        with _one_step(document, name):
            _changed(ctx, document, document.set_entity_layer(others, layer.id))
    if len(others) == 1:
        ctx.message(tr("1 object changed to layer {name}.", name=layer.name))
    else:
        ctx.message(
            tr("{count} objects changed to layer {name}.", count=len(others), name=layer.name)
        )


def laymch(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    chosen = yield from select_objects(ctx, document)
    if not chosen:
        return
    done_selecting(ctx, document, chosen)
    while True:
        answer = yield ctx.entity(
            tr("Select object on destination layer"), [Option("N", tr("Name"))]
        )
        if answer != "N":
            layer = _layer_of(document, answer.entity_id)
            break
        name = (yield ctx.ask(tr("Enter layer name"))).strip()
        found = document.get_layer_by_name(name)
        if found is not None:
            layer = found
            break
        ctx.message(tr("There is no layer named {name}.", name=name))
    _move(ctx, document, "LAYMCH", chosen, layer)


def laycur(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    chosen = yield from select_objects(ctx, document)
    if not chosen:
        return
    done_selecting(ctx, document, chosen)
    _move(ctx, document, "LAYCUR", chosen, document.current_layer)


def layon(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    with _one_step(document, "LAYON"):
        for layer in _layers(document):
            if not layer.is_visible:
                _changed(ctx, document, document.set_layer_visible(layer.id, True))
    ctx.message(tr("All layers have been turned on."))
    return
    yield


def laythw(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    with _one_step(document, "LAYTHW"):
        for layer in _layers(document):
            if layer.is_frozen:
                _changed(ctx, document, document.set_layer_frozen(layer.id, False))
    ctx.message(tr("All layers have been thawed."))
    return
    yield


#: The layer tools, by AutoCAD's names; it gives them no aliases.
LAYER_COMMANDS = (
    Command("LAYOFF", layoff),
    Command("LAYISO", layiso),
    Command("LAYUNISO", layuniso),
    Command("LAYFRZ", layfrz),
    Command("LAYLCK", laylck),
    Command("LAYULK", layulk),
    Command("LAYMCUR", laymcur),
    Command("LAYMCH", laymch),
    Command("LAYCUR", laycur),
    Command("LAYON", layon),
    Command("LAYTHW", laythw),
)
