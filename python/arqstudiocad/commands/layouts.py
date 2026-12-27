"""The layouts of a drawing (ADR 0072 D6). LAYOUT, AutoCAD's (Spanish
PRESENTACION), copies, deletes, makes, renames and brings to the front;
Template brings layouts of another drawing, with a picture of each, and
Saveas keeps one in a drawing of its own, to be a template. LAYOUTNEW, the +
beside the tabs, makes one at once. PAGESETUP (Spanish PREPPAGINA) gives one
another paper, seen as it is chosen.

Each is one undo step, whatever it makes."""

from collections.abc import Generator
from pathlib import Path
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
from arqstudiocad.commands.viewports import settle_unit
from arqstudiocad.core import CadDocument, CadError, CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import (
    GivenPaper,
    Picture,
    find_layout,
    free_name,
    layout_picture,
    left_out_text,
    next_name,
    page_text,
    paper_name,
    valid_page,
)
from arqstudiocad.layout_viewports import front_layout, printable, scale_text

#: The size of the pictures of a template's layouts, in pixels.
PICTURE = (220, 160)
#: Where the last template is remembered.
TEMPLATE = "LAYOUTTEMPLATE"

type Asking[T] = Generator[Prompt | Background, Any, T]


def layout(ctx: CommandContext) -> CommandScript:
    """LAYOUT, with AutoCAD's options."""
    document = _drawing(ctx)
    options = [
        Option("C", tr("Copy")),
        Option("D", tr("Delete")),
        Option("N", tr("New")),
        Option("R", tr("Rename")),
        Option("S", tr("Set")),
        Option("T", tr("Template")),
        Option("SA", tr("SAveas")),
        Option("?", "?"),
    ]
    answer = yield ctx.choose(tr("Enter layout option"), options, default="S")
    if answer == "N":
        name = yield from _new_name(
            ctx, document, tr("Enter name of new layout"), next_name(document)
        )
        yield from make_layout(ctx, document, name)
    elif answer == "T":
        yield from from_template(ctx)
    elif answer == "?":
        for each in document.layouts:
            size = each.paper_size
            page = tr("without a paper") if size is None else page_text(size)
            ctx.message(f"{each.name}: {page}")
    else:
        yield from _with_one(ctx, document, answer)


def _drawing(ctx: CommandContext) -> CadDocument:
    document = ctx.document()
    if ctx.session.block_editor_of(document) is not None:
        raise CommandCancelledError(tr("A block has no layouts."))
    return document


def _with_one(ctx: CommandContext, document: CadDocument, answer: str) -> CommandScript:
    """The options that ask which layout first."""
    asked = {
        "C": tr("Enter name of layout to copy"),
        "D": tr("Enter name of layout to delete"),
        "R": tr("Enter name of layout to rename"),
        "S": tr("Enter layout to make current"),
        "SA": tr("Enter layout to save as template"),
    }
    chosen = yield from _which(ctx, document, asked[answer])
    if answer == "C":
        message = tr("Enter name for new layout")
        name = yield from _new_name(ctx, document, message, free_name(document, chosen.name))
        yield from copy_layout(ctx, document, chosen.id, name)
    elif answer == "D":
        delete_layout(ctx, document, chosen.id)
    elif answer == "R":
        message = tr("Enter new layout name")
        name = yield from _new_name(ctx, document, message, chosen.name, chosen.id)
        rename_layout(ctx, document, chosen.id, name)
    elif answer == "S":
        ctx.session.show_layout(document, chosen.id)
    else:
        yield from save_layout(ctx, document, chosen)


def _which(ctx: CommandContext, document: CadDocument, message: str) -> Asking[CadLayout]:
    front = front_layout(document) or document.layouts[0]
    while True:
        typed = yield ctx.ask(message, default=front.name)
        found = find_layout(document, typed)
        if found is not None:
            return found
        ctx.message(tr("There is no layout {name}.", name=typed))


def _new_name(
    ctx: CommandContext,
    document: CadDocument,
    message: str,
    default: str,
    renamed: int | None = None,
) -> Asking[str]:
    """A name no other layout has."""
    while True:
        typed = str((yield ctx.ask(message, default=default))).strip()
        taken = find_layout(document, typed)
        if taken is None or taken.id == renamed:
            return typed
        ctx.message(tr("There is a layout {name} already.", name=taken.name))


# New


def new_layout(ctx: CommandContext) -> CommandScript:
    """LAYOUTNEW: one more layout at once, named after the others."""
    document = _drawing(ctx)
    yield from make_layout(ctx, document, next_name(document))


def make_layout(ctx: CommandContext, document: CadDocument, name: str) -> CommandScript:
    """A layout on the paper the settings give, in front, with a viewport as
    large as the printer reaches that shows all of the model at the largest
    scale in use, locked."""
    size, margins = ctx.layout_paper()
    before = document.front_layout
    document.begin_group("LAYOUT")
    try:
        made, changes = document.add_layout(name, size, margins)
        ctx.session.report(document, changes)
        ctx.session.show_layout(document, made)
        sheet = front_layout(document)
        box = None if sheet is None else printable(sheet)
        if sheet is not None and box is not None:
            room = (box[1][0] - box[0][0], box[1][1] - box[0][1])
            yield from settle_unit(ctx, document, sheet, room)
            known = document.model_unit is not None
            ctx.session.report(document, document.add_viewports([box], locked=known)[1])
    except BaseException:
        _undo(ctx, document, before)
        raise
    document.end_group()
    viewport = document.layout_viewports(made)[0]
    page = page_text(size)
    if viewport.reduction is None:
        ctx.message(tr("Layout {name}: {page}.", name=name, page=page))
    else:
        scale = scale_text(document, viewport)
        ctx.message(
            tr("Layout {name}: {page}, a viewport at {scale}.", name=name, page=page, scale=scale)
        )


def _undo(ctx: CommandContext, document: CadDocument, front: int | None) -> None:
    """Leaves the drawing as it was before a group that did not end; a core
    error has undone it by itself."""
    if document.in_group:
        ctx.session.report(document, document.cancel_group())
    ctx.session.follow_layouts(document)
    ctx.session.show_layout(document, front)


# Copy, delete, rename and move


def copy_layout(
    ctx: CommandContext, document: CadDocument, source: int, name: str
) -> CommandScript:
    """A copy of ``source`` beside it, in front."""
    before = document.front_layout
    position = [each.id for each in document.layouts].index(source) + 1
    document.begin_group("LAYOUT")
    try:
        made, left_out, changes = document.copy_layout(source, name)
        ctx.session.report(document, changes)
        ctx.session.report(document, document.move_layout(made, position))
    except BaseException:
        _undo(ctx, document, before)
        raise
    document.end_group()
    ctx.session.show_layout(document, made)
    ctx.message(tr("Layout {name} made.", name=name))
    if left_out:
        ctx.message(tr("Not copied yet: {objects}.", objects=left_out_text(left_out)))
    return
    yield


def delete_layout(ctx: CommandContext, document: CadDocument, chosen: int) -> None:
    """Deletes one, undone as anything else; Model comes to the front if it
    was there."""
    if len(document.layouts) == 1:
        raise CommandCancelledError(tr("A drawing always has one layout."))
    name = next(each.name for each in document.layouts if each.id == chosen)
    ctx.session.edit(document, lambda d: d.delete_layout(chosen))
    ctx.message(tr("Layout {name} deleted. Undo brings it back.", name=name))


def duplicate_layout(ctx: CommandContext, document: CadDocument, chosen: int) -> CommandScript:
    """A copy of ``chosen`` beside it, its name numbered."""
    name = next(each.name for each in document.layouts if each.id == chosen)
    yield from copy_layout(ctx, document, chosen, free_name(document, name))


def move_layout(ctx: CommandContext, document: CadDocument, chosen: int, place: int) -> None:
    ctx.session.edit(document, lambda d: d.move_layout(chosen, place))


def rename_layout(ctx: CommandContext, document: CadDocument, chosen: int, name: str) -> None:
    ctx.session.edit(document, lambda d: d.rename_layout(chosen, name))


# From a template


def from_template(ctx: CommandContext) -> CommandScript:
    """Layouts of another drawing: their paper, their viewports and what is
    drawn on them. The last drawing used is offered first."""
    document = _drawing(ctx)
    path: Path | None = ctx.remembered.get(TEMPLATE)
    if path is not None and not path.is_file():
        path = None
    ask = path is None or ctx.ui is None
    while True:
        if ask:
            path = yield from _template_path(ctx)
        assert path is not None
        source = yield from _read(ctx, path)
        try:
            chosen = yield from _chosen(ctx, source)
            if chosen is not None:
                ctx.remembered[TEMPLATE] = path
                _bring(ctx, document, source, chosen)
                return
        finally:
            ctx.session.app.close_document(source.id)
        ask = True


def _template_path(ctx: CommandContext) -> Asking[Path]:
    if ctx.ui is None:
        return Path(str((yield ctx.ask(tr("Drawing with the layouts")))))
    path = ctx.ui.choose_layout_template_path()
    if path is None:
        raise CommandCancelledError()
    return path


def _read(ctx: CommandContext, path: Path) -> Asking[CadDocument]:
    app = ctx.session.app
    try:
        source: CadDocument = yield ctx.background(
            lambda: app.open_document(path), tr("Reading {name}…", name=path.name)
        )
    except CadError as error:
        raise CommandCancelledError(
            tr("{name} cannot be read: {reason}", name=path.name, reason=error)
        ) from None
    return source


def _chosen(ctx: CommandContext, source: CadDocument) -> Asking[list[int] | None]:
    """The layouts wanted of ``source``; None for another drawing."""
    if ctx.ui is None:
        for each in source.layouts:
            ctx.message(each.name)
        return [(yield from _which(ctx, source, tr("Enter layout name"))).id]
    paper = ctx.layout_paper()

    def draw() -> dict[int, Picture]:
        return {each.id: layout_picture(source, each.id, paper, PICTURE) for each in source.layouts}

    pictures = yield ctx.background(draw, tr("Reading {name}…", name=source.name))
    chosen = ctx.ui.choose_layouts(source, pictures)
    if chosen is None:
        raise CommandCancelledError()
    return chosen or None


def _bring(
    ctx: CommandContext, document: CadDocument, source: CadDocument, chosen: list[int]
) -> None:
    before = document.front_layout
    names = {each.id: each.name for each in source.layouts}
    first, missing = None, dict[str, int]()
    document.begin_group("LAYOUT")
    try:
        for each in chosen:
            name = free_name(document, names[each])
            made, left_out, changes = document.bring_layout(source, each, name)
            ctx.session.report(document, changes)
            ctx.message(tr("Layout {name} made.", name=name))
            first = made if first is None else first
            for kind, count in left_out.items():
                missing[kind] = missing.get(kind, 0) + count
    except BaseException:
        _undo(ctx, document, before)
        raise
    document.end_group()
    ctx.session.show_layout(document, first)
    if missing:
        ctx.message(tr("Not copied yet: {objects}.", objects=left_out_text(missing)))


def save_layout(ctx: CommandContext, document: CadDocument, chosen: CadLayout) -> CommandScript:
    """Keeps a layout alone in a drawing of its own, the model empty."""
    if ctx.ui is not None:
        path = ctx.ui.choose_save_path(chosen.name)
        if path is None:
            raise CommandCancelledError()
    else:
        path = Path(str((yield ctx.ask(tr("File to save the layout in")))))
    app = ctx.session.app
    alone = app.create_document(chosen.name)
    try:
        alone.set_units(document.units)
        others = [each.id for each in alone.layouts]
        for each in others:
            alone.rename_layout(each, f"{chosen.name} -{each}")
        made, left_out, _ = alone.bring_layout(document, chosen.id, chosen.name)
        for each in others:
            alone.delete_layout(each)
        alone.bring_to_front(made)
        alone.save(path)
    finally:
        app.close_document(alone.id)
    ctx.message(tr("Layout {name} saved in {file}.", name=chosen.name, file=path.name))
    if left_out:
        ctx.message(tr("Not copied yet: {objects}.", objects=left_out_text(left_out)))


# Its page


def pagesetup(ctx: CommandContext) -> CommandScript:
    """PAGESETUP: the paper of the layout in front, which changes behind the
    window as it is chosen; Cancel leaves it as it was."""
    document = _drawing(ctx)
    sheet = front_layout(document)
    if sheet is None:
        raise CommandCancelledError(tr("Only a layout has a page: choose its tab."))
    if document.entered_viewport is not None:
        ctx.session.enter_viewport(document, None)
    if ctx.ui is None:
        size = yield from _typed_page(ctx, sheet)
        ctx.session.edit(document, lambda d: d.set_page(sheet.id, size, sheet.margins))
    else:
        control = ctx.ui.view(document)
        before = None if control is None else control.frame()

        def show(paper: GivenPaper) -> None:
            ctx.session.edit(document, lambda d: d.set_page(sheet.id, *paper))
            if control is not None:
                control.zoom_extents()

        document.begin_group("PAGESETUP")
        accepted = False
        try:
            accepted = ctx.ui.set_page(document, sheet, ctx.layout_paper(), show)
        finally:
            if accepted:
                document.end_group()
            else:
                ctx.session.report(document, document.cancel_group())
                if control is not None and before is not None:
                    control.show_frame(before)
        if not accepted:
            raise CommandCancelledError()
    now = next(each for each in document.layouts if each.id == sheet.id)
    if now.paper_size is not None:
        ctx.message(tr("Page: {page}.", page=page_text(now.paper_size)))


def _typed_page(ctx: CommandContext, sheet: CadLayout) -> Asking[tuple[float, float]]:
    """A paper by its name or its size, and which way it lies."""
    now = sheet.paper_size or ctx.layout_paper()[0]
    default = paper_name(now) or f"{now[0]:g}x{now[1]:g}"
    while True:
        typed = yield ctx.ask(tr("Enter paper (A3, ANSI B, or 500x300 in mm)"), default=default)
        size = now if typed == default else _paper(typed)
        if size is not None and valid_page(size, sheet.margins):
            break
        ctx.message(tr("{text} is not a paper.", text=typed))
    ways = [Option("P", tr("Portrait")), Option("L", tr("Landscape"))]
    lying = "L" if now[0] > now[1] else "P"
    way = yield ctx.choose(tr("Enter drawing orientation"), ways, default=lying)
    short, long = min(size), max(size)
    return (long, short) if way == "L" else (short, long)


def _paper(typed: str) -> tuple[float, float] | None:
    named = {name.casefold(): size for name, size in CadDocument.papers()}
    found = named.get(" ".join(typed.split()).casefold())
    if found is not None:
        return found
    width, _, height = typed.casefold().replace(",", ".").partition("x")
    try:
        return float(width), float(height)
    except ValueError:
        return None


LAYOUT_COMMANDS = (
    Command("LAYOUT", layout, ("LO", "-LAYOUT")),
    Command("LAYOUTNEW", new_layout),
    Command("PAGESETUP", pagesetup),
)

__all__ = [
    "LAYOUT_COMMANDS",
    "copy_layout",
    "delete_layout",
    "duplicate_layout",
    "from_template",
    "move_layout",
    "rename_layout",
]
