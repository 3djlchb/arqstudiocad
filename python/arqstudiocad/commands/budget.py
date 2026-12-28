"""Budget data (ADR 0027): CURRENCIES edits the drawing's register of
currencies, the ones blocks' costs may use, in the Currencies dialog.
BLOCKDATA edits a block's data (code, category, subcategory, type, model,
material, supplier and cost) in the Block Data dialog, and -BLOCKDATA at the command line (step
4a, maintainer 2026-10-27): the block is the one of the references
selected, one picked, or one named. BUDGET opens the Budget panel (ADR
0028 D1); BUDGETEXPORT writes the budget to Excel or CSV (D6)."""

from collections.abc import Generator, Sequence
from pathlib import Path
from typing import Any

from arqstudiocad.block_codes import code_problem, held_data
from arqstudiocad.budget import budget_of
from arqstudiocad.commands import (
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.core import CadBlockData, CadDocument, CadValueList, InvalidOperationError
from arqstudiocad.currencies import format_amount, parse_amount, register_of, shown_name
from arqstudiocad.i18n import tr
from arqstudiocad.value_lists import (
    FIELDS,
    field_name,
    lists_by_field,
    misplaced,
    offered,
    spelled,
    value_above,
    write_data,
)

#: What clears a field at the command line, as AutoCAD's prompts take it.
CLEAR = "."


def currencies(ctx: CommandContext) -> CommandScript:
    """CURRENCIES: the drawing's currencies, edited in the Currencies dialog
    and written in one undo step; without an interface, listed."""
    document = ctx.document()
    if ctx.ui is None:
        listed, principal = document.currencies
        for currency in listed:
            state = tr("principal") if currency.code == principal else ""
            if not currency.is_active:
                state = tr("inactive")
            text = f"{currency.code} — {shown_name(currency.name)}"
            ctx.message(f"{text} ({state})" if state else text)
        return
    if not edit_currencies(ctx, document):
        raise CommandCancelledError()
    yield from ()


def edit_currencies(ctx: CommandContext, document: CadDocument) -> bool:
    """The Currencies dialog, and what it proposes written in one undo step,
    or why the core refused it said; False if it was cancelled. BLOCK's
    Budget data section opens it too (ADR 0027 step 4b)."""
    assert ctx.ui is not None
    answer = ctx.ui.edit_currencies(document)
    if answer is None:
        return False
    try:
        changes = document.set_currencies(*answer)
    except InvalidOperationError as error:
        ctx.message(tr("The currencies were not changed: {reason}", reason=error))
        return True
    if changes.document_changed:
        ctx.session.report(document, changes)
        ctx.message(tr("Currencies changed."))
    return True


def block_data(ctx: CommandContext) -> CommandScript:
    """BLOCKDATA: a block's data, edited in the Block Data dialog and
    written in one undo step; without an interface, asked as -BLOCKDATA."""
    document = ctx.document()
    name = yield from _block(ctx, document)
    if ctx.ui is None:
        yield from _ask_data(ctx, document, name)
        return
    data = ctx.ui.edit_block_data(document, name)
    if data is None:
        raise CommandCancelledError()
    _write(ctx, document, name, data)


def block_data_prompts(ctx: CommandContext) -> CommandScript:
    """-BLOCKDATA: the block, then each field at the command line; Enter
    keeps a value, a point clears it."""
    document = ctx.document()
    name = yield from _block(ctx, document)
    yield from _ask_data(ctx, document, name)


def block_data_named(name: str, field: str = "") -> Command:
    """BLOCKDATA with block ``name`` already chosen, as the Blocks palette's
    context menu starts it; its dialog at ``field``, as a table's cell does
    (ADR 0069 D9)."""

    def run(ctx: CommandContext) -> CommandScript:
        document = ctx.document()
        found = _named(document, name)
        if found is None:
            raise CommandCancelledError(tr("There is no such block."))
        if ctx.ui is None:
            yield from _ask_data(ctx, document, found)
            return
        data = ctx.ui.edit_block_data(document, found, field)
        if data is None:
            raise CommandCancelledError()
        _write(ctx, document, found, data)

    return Command("BLOCKDATA", run, repeat=False)


def clear_data_named(name: str) -> Command:
    """Clears block ``name``'s budget data, once confirmed, in one undo
    step, as the Blocks palette's Clear block data starts it (maintainer,
    2026-10-28)."""

    def run(ctx: CommandContext) -> CommandScript:
        document = ctx.document()
        found = _named(document, name)
        if found is None:
            raise CommandCancelledError(tr("There is no such block."))
        if ctx.ui is not None and not ctx.ui.ask_clear_block_data(found):
            raise CommandCancelledError()
        # Its code stays: it is the block's own (ADR 0027 D9).
        code = held_data(document, found).code
        try:
            changes = document.set_block_data(found, CadBlockData(code=code))
        except InvalidOperationError as error:
            raise CommandCancelledError(
                tr("The block data was not changed: {reason}", reason=error)
            ) from None
        if not changes.blocks_modified:
            raise CommandCancelledError(tr("{name} has no block data.", name=found))
        ctx.session.report(document, changes)
        ctx.message(tr("Block data of {name} cleared.", name=found))
        yield from ()

    return Command("BLOCKDATA", run, repeat=False)


def _block(ctx: CommandContext, document: CadDocument) -> Generator[Prompt, Any, str]:
    """The block whose data to edit: that of the references selected, when
    they are all of one block; else one picked, or named with N."""
    if not document.block_names:
        raise CommandCancelledError(tr("The drawing has no blocks."))
    name = _selected_block(ctx, document)
    while name is None:
        answer = yield ctx.select(tr("Select a block reference"), [Option("N", tr("Name"))])
        if answer == "N":
            name = _named(document, (yield ctx.ask(tr("Block name"))).strip())
            if name is None:
                ctx.message(tr("There is no such block."))
            continue
        if not ctx.session.selection(document):
            raise CommandCancelledError()
        name = _selected_block(ctx, document)
        if name is None:
            ctx.message(tr("Select references of one block."))
            ctx.session.deselect(document, ctx.session.selection(document))
    return name


def _selected_block(ctx: CommandContext, document: CadDocument) -> str | None:
    """The block every selected entity is a reference of, if there is one."""
    chosen = ctx.session.selection(document)
    if not chosen:
        return None
    blocks = {dict(e.details).get("Block name") for e in document.get_entities(chosen)}
    if len(blocks) != 1:
        return None
    (block,) = blocks
    return _named(document, block) if isinstance(block, str) else None


def _named(document: CadDocument, name: str) -> str | None:
    """The block called ``name``, ignoring case, as the drawing spells it."""
    return next((n for n in document.block_names if n.casefold() == name.casefold()), None)


def _ask_data(ctx: CommandContext, document: CadDocument, name: str) -> CommandScript:
    """Each field of block ``name``'s data at the command line, then the
    data written."""
    try:
        data = document.block_data(name) or CadBlockData()
    except InvalidOperationError:
        ctx.message(tr("The block's data could not be read: saving replaces it."))
        data = CadBlockData()
    while True:
        code = yield from _text(ctx, tr("Code"), data.code)
        problem = code_problem(document, code, name)
        if not problem:
            break
        ctx.message(problem)
    texts: dict[str, str] = {}
    lists = lists_by_field(document)
    for field in FIELDS:
        above = value_above(lists, field, lambda each: texts.get(each, str(getattr(data, each))))
        had = getattr(data, field)
        texts[field] = yield from _listed(ctx, lists.get(field), field, had, above)
    register = register_of(document)
    active = [c.code for c in register.currencies if c.is_active]
    current = data.currency if data.currency in active else register.principal
    currency = yield ctx.choose(tr("Currency"), [Option(c, c) for c in active], default=current)
    thousands, decimal = register.format_of(currency)
    shown = format_amount(data.cost, thousands, decimal) if data.cost is not None else None
    while True:
        typed = (yield ctx.ask(tr("Cost (a point for none)"), default=shown, optional=True)).strip()
        if typed in ("", CLEAR):
            cost = None
            break
        try:
            cost = parse_amount(typed, thousands, decimal)
        except ValueError as error:
            ctx.message(str(error))
            continue
        break
    _write(
        ctx,
        document,
        name,
        CadBlockData(
            code=code,
            **texts,
            cost=cost,
            currency=currency if cost is not None else None,
        ),
    )


def _text(ctx: CommandContext, label: str, current: str) -> Generator[Prompt, Any, str]:
    """A text field: Enter keeps ``current``, a point clears it."""
    typed = (yield ctx.ask(label, default=current or None, optional=True)).strip()
    return "" if typed == CLEAR else typed


def _listed(
    ctx: CommandContext, values: CadValueList | None, field: str, had: str, above: str | None
) -> Generator[Prompt, Any, str]:
    """A field's text, asked again while its list does not take it, saying
    the list's values: those that go under the value ``above``, if given. The
    one it ``had`` stays, unless it goes under another."""
    current = "" if values is not None and misplaced(values, had, above) else had
    while True:
        typed: str = yield from _text(ctx, field_name(field), current)
        if values is None or typed == current == had or (typed and values.others):
            return typed
        if typed:
            if spelled(values, typed, above) is not None:
                return typed
            ctx.message(tr("{value} is not in the list {name}.", value=typed, name=values.name))
        elif not values.required:
            return typed
        else:
            ctx.message(tr("{field} cannot be empty.", field=field_name(field)))
        ctx.message(", ".join(value.text for value in offered(values, above)))


def _write(ctx: CommandContext, document: CadDocument, name: str, data: CadBlockData) -> None:
    """Writes block ``name``'s data in one undo step, saying so; nothing
    when it is unchanged."""
    try:
        changes = write_data(document, name, data, ctx.ui.ask_add_to_lists if ctx.ui else None)
    except InvalidOperationError as error:
        raise CommandCancelledError(
            tr("The block data was not changed: {reason}", reason=error)
        ) from None
    if changes is not None:
        ctx.session.report(document, changes)
        ctx.message(tr("Block data of {name} saved.", name=name))


def budget(ctx: CommandContext) -> CommandScript:
    """BUDGET: opens the Budget panel (ADR 0028 D1), with or without a
    drawing."""
    if ctx.ui is None or not ctx.ui.show_panel("budget"):
        raise CommandCancelledError(tr("The budget panel is not available here."))
    return
    yield


def budget_export(ctx: CommandContext) -> CommandScript:
    """BUDGETEXPORT: the budget of the objects selected, or of the whole
    drawing when none are, written to Excel or CSV (ADR 0028 D6)."""
    document = ctx.document()
    yield from export_from(ctx, ctx.session.selection(document) or None)


def export_command(selection_only: bool) -> Command:
    """BUDGETEXPORT as the Budget panel's Export… runs it: of the selection
    with Selection only, else of the whole drawing, as the panel shows."""

    def run(ctx: CommandContext) -> CommandScript:
        document = ctx.document()
        yield from export_from(ctx, ctx.session.selection(document) if selection_only else None)

    return Command("BUDGETEXPORT", run, repeat=False)


def export_from(ctx: CommandContext, ids: Sequence[int] | None) -> CommandScript:
    """Writes the budget of references ``ids``, or of the whole drawing, to
    a file chosen in the Save dialog, or typed without an interface."""
    from arqstudiocad.budget_export import SUFFIXES, ExcelUnavailableError, export_budget

    document = ctx.document()
    budget = budget_of(document, ids)
    if budget.empty:
        raise CommandCancelledError(tr("The budget is empty: there is nothing to export."))
    suggested = f"{Path(document.name).stem} - {tr('Budget')}.xlsx"
    if ctx.ui is not None:
        path = ctx.ui.choose_budget_export_path(suggested)
        if path is None:
            raise CommandCancelledError()
    else:
        path = Path((yield ctx.ask(tr("File to export to (.xlsx or .csv)"))))
    if path.suffix.lower() not in SUFFIXES:
        raise CommandCancelledError(
            tr("A budget is exported to .xlsx or .csv, not {suffix}.", suffix=path.suffix or "")
        )
    try:
        export_budget(budget, path)
    except ExcelUnavailableError as error:
        raise CommandCancelledError(str(error)) from error
    except OSError as error:
        raise CommandCancelledError(
            tr("{file} could not be written: {reason}", file=path.name, reason=error.strerror)
        ) from error
    ctx.message(tr("Budget exported to {file}.", file=str(path)))


#: Budget data commands.
BUDGET_COMMANDS = (
    Command("BUDGET", budget),
    Command("BUDGETEXPORT", budget_export),
    Command("CURRENCIES", currencies),
    Command("BLOCKDATA", block_data),
    Command("-BLOCKDATA", block_data_prompts),
)
