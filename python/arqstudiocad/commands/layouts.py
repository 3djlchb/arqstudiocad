"""The layouts of a drawing (ADR 0072 D6). LAYOUT, AutoCAD's (Spanish
PRESENTACION), copies, deletes, makes, renames and brings to the front;
Template brings layouts of ours, with their title block, or of another
drawing, with a picture of each, and Saveas keeps one in a drawing of its
own, to be a template. LAYOUTNEW, the + beside the tabs, makes one at once.
A paper typed is here too, for PAGESETUP and -PLOT.

Each is one undo step, whatever it makes."""

from collections.abc import Callable, Generator, Sequence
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
from arqstudiocad.i18n import current_language, tr
from arqstudiocad.layout_making import (
    PICTURE,
    ChosenLayouts,
    Picture,
    find_layout,
    free_name,
    is_included,
    layout_picture,
    left_out_text,
    next_name,
    page_text,
    paper_name,
    valid_page,
)
from arqstudiocad.layout_viewports import front_layout, printable, scale_text
from arqstudiocad.missing_scales import viewports_scaled
from arqstudiocad.page_setups import page_of
from arqstudiocad.paths import sheet_template
from arqstudiocad.plan_kinds import copy_name, kind_of, next_sheet
from arqstudiocad.sheet_templates import (
    SheetTemplate,
    SheetTemplates,
    opened,
    sheet_alone,
    wearing,
)

#: Where the last template is remembered.
TEMPLATE = "LAYOUTTEMPLATE"

type Asking[T] = Generator[Prompt | Background, Any, T]


def layout(ctx: CommandContext) -> CommandScript:
    """LAYOUT, with AutoCAD's options."""
    document = drawing_of(ctx)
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


def drawing_of(ctx: CommandContext) -> CadDocument:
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
    chosen = yield from which_layout(ctx, document, asked[answer])
    if answer == "C":
        message = tr("Enter name for new layout")
        offered = copy_name(document, chosen.id, free_name(document, chosen.name))
        name = yield from _new_name(ctx, document, message, offered)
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


def which_layout(ctx: CommandContext, document: CadDocument, message: str) -> Asking[CadLayout]:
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
    document = drawing_of(ctx)
    yield from make_layout(ctx, document, next_name(document))
    if ctx.ui is not None and ctx.ui.wants_page_setup():
        from arqstudiocad.commands.page_setup import page_setup

        yield from page_setup(ctx)


def make_layout(ctx: CommandContext, document: CadDocument, name: str) -> CommandScript:
    """A layout on the paper the settings give, in front, with a viewport as
    large as the printer reaches that shows all of the model at the largest
    scale in use, locked."""
    size, margins = ctx.layout_paper()
    before = document.front_layout
    missing = ""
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
            viewports, changes = document.add_viewports([box], locked=known)
            ctx.session.report(document, changes)
            missing = viewports_scaled(ctx.session, document, viewports)
    except BaseException:
        _undo(ctx, document, before)
        raise
    document.end_group()
    _tell(ctx, document, made)
    if missing:
        ctx.message(missing)


def _tell(ctx: CommandContext, document: CadDocument, made: int) -> None:
    """Says a layout was made: its paper, and the scale of its viewport."""
    layout = next(each for each in document.layouts if each.id == made)
    name, page = layout.name, page_text(layout.paper_size or ctx.layout_paper()[0])
    viewport = next(iter(document.layout_viewports(made)), None)
    if viewport is None or viewport.reduction is None:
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
    name = copy_name(document, chosen, free_name(document, name))
    yield from copy_layout(ctx, document, chosen, name)


def move_layout(ctx: CommandContext, document: CadDocument, chosen: int, place: int) -> None:
    ctx.session.edit(document, lambda d: d.move_layout(chosen, place))


def rename_layout(ctx: CommandContext, document: CadDocument, chosen: int, name: str) -> None:
    ctx.session.edit(document, lambda d: d.rename_layout(chosen, name))


# From a template


def from_template(ctx: CommandContext) -> CommandScript:
    """Layouts of ours, with their title block (D7), the user's own templates
    (ADR 0074 D12), or those of another drawing:
    their paper, their viewports and what is drawn on them. The last drawing
    used is offered first."""
    document = drawing_of(ctx)
    ours = sheet_template(current_language())
    path: Path = ctx.remembered.get(TEMPLATE, ours)
    if not path.is_file():
        path = ours
    ask = ctx.ui is None or not path.is_file()
    while True:
        if ask:
            path = yield from _template_path(ctx, ours)
        source = yield from _read(ctx, path)
        try:
            chosen = yield from _chosen(ctx, source)
            if isinstance(chosen, list):
                ctx.remembered[TEMPLATE] = path
                yield from _bring(ctx, document, source, chosen)
                return
        finally:
            ctx.session.app.close_document(source.id)
        ask = chosen == "another"
        if chosen == "included":
            path = ours


def _template_path(ctx: CommandContext, ours: Path) -> Asking[Path]:
    """The drawing to take layouts from; on the command line, Enter is for
    ours."""
    if ctx.ui is None:
        question = tr("Drawing with the layouts, or Enter for the included sheets")
        answer = str((yield ctx.ask(question, optional=True)))
        return Path(answer) if answer else ours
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


def _chosen(ctx: CommandContext, source: CadDocument) -> Asking[ChosenLayouts]:
    """The layouts wanted of ``source``, or whose are."""
    if ctx.ui is None:
        for each in source.layouts:
            ctx.message(each.name)
        return [(yield from which_layout(ctx, source, tr("Enter layout name"))).id]
    paper = ctx.layout_paper()

    def draw(layout: int | Path, show: Callable[[Picture | None], None]) -> None:
        def picture() -> Picture:
            if isinstance(layout, int):
                return layout_picture(source, layout, paper, PICTURE)
            with opened(ctx.session.app, SheetTemplate(layout.stem, layout)) as (own, sheet):
                return layout_picture(own, sheet.id, paper, PICTURE)

        if ctx.worker is None:
            show(picture())
        else:
            ctx.worker.run(picture, lambda outcome: show(outcome.value))

    # The window does not wait for them: those of a large drawing with many
    # sheets take 2 s on the reference machine.
    own = SheetTemplates(ctx.sheet_templates).own() if is_included(source) else []
    chosen = ctx.ui.choose_layouts(source, [each.path for each in own], draw)
    if chosen is None:
        raise CommandCancelledError()
    return chosen


def sheet_with(
    ctx: CommandContext, document: CadDocument, template: SheetTemplate
) -> CommandScript:
    """One more sheet, made with ``template``: what is drawn on it, its
    viewports, that show all of the model, and its page."""
    if template.own:
        yield from _bring(ctx, document, None, [template.path])
        return
    source = yield from _read(ctx, template.path)
    try:
        yield from _bring(ctx, document, source, [template.sheet(source).id])
    finally:
        ctx.session.app.close_document(source.id)


def _bring(
    ctx: CommandContext,
    document: CadDocument,
    source: CadDocument | None,
    chosen: Sequence[int | Path],
) -> CommandScript:
    """Brings them, in one undo step: layouts of ``source``, and the user's
    templates by their file."""
    before = document.front_layout
    first, missing = None, dict[str, int]()
    document.begin_group("LAYOUT")
    try:
        for each in chosen:
            if isinstance(each, Path):
                template = SheetTemplate(each.stem, each)
                own = yield from _read(ctx, each)
                try:
                    sheet = template.sheet(own).id
                    made, left_out = yield from _bring_one(ctx, document, own, sheet, template)
                finally:
                    ctx.session.app.close_document(own.id)
            else:
                assert source is not None
                made, left_out = yield from _bring_one(ctx, document, source, each)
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


def _bring_one(
    ctx: CommandContext,
    document: CadDocument,
    source: CadDocument,
    layout: int,
    template: SheetTemplate | None = None,
) -> Asking[tuple[int, dict[str, int]]]:
    """Brings one; the layout made, and what of it could not be. Ours and the
    user's ``template``, which are for any model, show the drawing's as a new
    layout does; those of a drawing, what they showed."""
    kind = None if template is None else kind_of(source, layout)
    if kind is not None:
        name = next_sheet(document, kind)
    else:
        called = next(each.name for each in source.layouts if each.id == layout)
        name = free_name(document, called)
    made, left_out, changes = document.bring_layout(source, layout, name)
    ctx.session.report(document, changes)
    if template is not None:
        sheet = next(each for each in document.layouts if each.id == made)
        page = page_of(sheet, ctx.layout_paper())
        _, wears = wearing(document, [made], template, page, ctx.layout_paper())
        for change in wears:
            ctx.session.report(document, change(document))
    if is_included(source) or template is not None:
        yield from _show_model(ctx, document, made)
        _tell(ctx, document, made)
    else:
        ctx.message(tr("Layout {name} made.", name=name))
    return made, left_out


def _show_model(ctx: CommandContext, document: CadDocument, made: int) -> CommandScript:
    """Has its viewports show all of the model at the largest scale in
    use."""
    layout = next(each for each in document.layouts if each.id == made)
    viewports = document.layout_viewports(made)
    if not viewports:
        return
    yield from settle_unit(ctx, document, layout, (viewports[0].width, viewports[0].height))
    known = document.model_unit is not None
    ids = [each.id for each in viewports]
    ctx.session.report(document, document.change_viewports(ids, whole=True, locked=known))
    missing = viewports_scaled(ctx.session, document, ids)
    if missing:
        ctx.message(missing)


def save_layout(ctx: CommandContext, document: CadDocument, chosen: CadLayout) -> CommandScript:
    """Keeps a layout alone in a drawing of its own, the model empty."""
    if ctx.ui is not None:
        path = ctx.ui.choose_save_path(chosen.name)
        if path is None:
            raise CommandCancelledError()
    else:
        path = Path(str((yield ctx.ask(tr("File to save the layout in")))))
    app = ctx.session.app
    alone, left_out = sheet_alone(app, document, chosen.id, chosen.name)
    try:
        alone.save(path)
    finally:
        app.close_document(alone.id)
    ctx.message(tr("Layout {name} saved in {file}.", name=chosen.name, file=path.name))
    if left_out:
        ctx.message(tr("Not copied yet: {objects}.", objects=left_out_text(left_out)))


# Its page


def typed_page(ctx: CommandContext, sheet: CadLayout) -> Asking[tuple[float, float]]:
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
)

__all__ = [
    "LAYOUT_COMMANDS",
    "copy_layout",
    "delete_layout",
    "drawing_of",
    "duplicate_layout",
    "from_template",
    "move_layout",
    "rename_layout",
    "sheet_with",
    "typed_page",
    "which_layout",
]
