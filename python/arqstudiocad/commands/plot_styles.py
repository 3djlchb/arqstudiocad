"""The plot style tables of the layouts (ADR 0074 D2, D4). ASPLOTTED shows the
layout in front as its table plots it; STYLESMANAGER chooses that table, gives
it to every layout and brings in those of other programs."""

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
from arqstudiocad.commands.layouts import drawing_of
from arqstudiocad.core import CadDocument, CadLayout
from arqstudiocad.events import PlotStylesChanged
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import front_layout
from arqstudiocad.plot_styles import SUFFIX, Outcome, table_text, tables_in

type Asking[T] = Generator[Prompt | Background, Any, T]


def as_plotted(ctx: CommandContext) -> CommandScript:
    """ASPLOTTED: shows the layout in front with its plot styles, as it will
    be plotted, or with the drawing's own colors again (ADR 0074 D4)."""
    document = drawing_of(ctx)
    sheet = _sheet_in_front(document)
    shown = not sheet.plot_styles_shown
    ctx.session.edit(document, lambda d: d.show_plot_styles(sheet.id, shown))
    if shown:
        _say_table(ctx, sheet.plot_styles)
    else:
        ctx.message(tr("The layout is seen with the drawing's own colors."))
    return
    yield


def _sheet_in_front(document: CadDocument) -> CadLayout:
    sheet = front_layout(document)
    if sheet is None:
        raise CommandCancelledError(tr("Only a layout has plot styles: choose its tab."))
    return sheet


def _say_table(ctx: CommandContext, name: str) -> None:
    """What a sheet seen as plotted is seen with, or why it is not."""
    match ctx.plot_styles.state(name):
        case "found":
            text = tr("The layout is seen as plotted with {name}.", name=name)
        case "none":
            text = tr("The layout names no plot styles: it is plotted in the drawing's own colors.")
        case "missing":
            text = tr(
                "{name} is not among your plot styles, so the drawing's own colors are seen. "
                "Bring it in or choose another with STYLESMANAGER.",
                name=name,
            )
        case "by_name":
            text = tr(
                "{name} is a table of named plot styles, which are not used yet: the drawing's "
                "own colors are seen.",
                name=name,
            )
    ctx.message(text)


def styles_manager(ctx: CommandContext) -> CommandScript:
    """STYLESMANAGER: the tables there are, in a window; without one, as
    -STYLESMANAGER."""
    if ctx.ui is None:
        yield from plot_styles_typed(ctx)
        return
    # Not at start-up, as what plots.
    from arqstudiocad.commands.plot_tables import manage_tables

    manage_tables(ctx, ctx.ui)


def plot_styles_typed(ctx: CommandContext) -> CommandScript:
    """-STYLESMANAGER: the plot style table of the layout in front, the same
    for every layout, and those of other programs brought in (ADR 0074
    D2)."""
    document = drawing_of(ctx)
    sheet = front_layout(document)
    options = [Option("B", tr("Bring in"))]
    if sheet is not None:
        options = [Option("C", tr("Choose")), Option("A", tr("All layouts")), *options]
    way = yield ctx.choose(tr("Enter plot styles option"), options, default=options[0].key)
    if way == "B":
        yield from _bring_tables(ctx)
        return
    sheet = _sheet_in_front(document)
    if way == "A":
        ctx.message(give_every_layout(ctx, document, sheet.plot_styles))
        return
    name = yield from typed_table(ctx, sheet.plot_styles)
    ctx.session.edit(document, lambda d: d.set_plot_styles([sheet.id], name))
    ctx.message(tr("Plot styles: {name}.", name=table_text(name)))
    if sheet.plot_styles_shown:
        _say_table(ctx, name)


def give_every_layout(ctx: CommandContext, document: CadDocument, name: str) -> str:
    """Gives every layout the table ``name``, and says so."""
    every = [each.id for each in document.layouts]
    ctx.session.edit(document, lambda d: d.set_plot_styles(every, name))
    return tr("Plot styles of every layout: {name}.", name=table_text(name))


def typed_table(ctx: CommandContext, now: str) -> Asking[str]:
    """A table there is, by its name with or without ``.ctb``."""
    names = ctx.plot_styles.names()
    none = tr("None")
    ctx.message(tr("Plot styles there are: {names}.", names=", ".join([none, *names])))
    known = {name.casefold(): name for name in names}
    default = now or none
    while True:
        typed = str((yield ctx.ask(tr("Enter plot styles"), default=default))).strip()
        if typed == default:
            return now
        if typed.casefold() in ("none", none.casefold()):
            return ""
        found = known.get(typed.casefold()) or known.get(f"{typed.casefold()}{SUFFIX}")
        if found is not None:
            return found
        ctx.message(tr("{text} is not among your plot styles.", text=typed))


def _bring_tables(ctx: CommandContext) -> Asking[None]:
    if ctx.ui is None:
        typed = str((yield ctx.ask(tr("Enter the file or folder to bring in")))).strip().strip('"')
        try:
            files = tables_in(Path(typed))
        except OSError as error:
            raise CommandCancelledError(tr("Cannot read {name}.", name=typed)) from error
    else:
        files = ctx.ui.choose_plot_style_files()
    if not files:
        raise CommandCancelledError()
    library = ctx.plot_styles
    outcomes = [(file, library.bring_in(file)) for file in files]
    taken = [file for file, outcome in outcomes if outcome == "taken"]
    if taken:
        answer = yield ctx.choose(
            tr(
                "You have others by these names: {names}. Replace them",
                names=", ".join(file.name for file in taken),
            ),
            [Option("Y", tr("Yes")), Option("N", tr("No"))],
            default="N",
        )
        if answer == "Y":
            again = {file: library.bring_in(file, replace=True) for file in taken}
            outcomes = [(file, again.get(file, outcome)) for file, outcome in outcomes]
    brought = [file.name for file, outcome in outcomes if outcome == "brought"]
    if brought:
        ctx.message(tr("Plot styles brought in: {names}.", names=", ".join(brought)))
        ctx.session.bus.publish(PlotStylesChanged())
    for file, outcome in outcomes:
        if outcome != "brought":
            ctx.message(outcome_text(file.name, outcome))


def outcome_text(name: str, outcome: Outcome) -> str:
    """Why the table ``name`` was not brought in."""
    match outcome:
        case "same":
            return tr("{name} was among your plot styles already.", name=name)
        case "taken":
            return tr("{name} was not brought in: yours by that name stays.", name=name)
        case "by_name":
            return tr("{name} is a table of named plot styles, which are not used yet.", name=name)
        case "damaged":
            return tr("{name} is damaged.", name=name)
        case "unreadable":
            return tr("{name} could not be read or copied.", name=name)
        case _:
            return tr("{name} is not a plot style table.", name=name)


PLOT_STYLE_COMMANDS = (
    Command("ASPLOTTED", as_plotted),
    Command("STYLESMANAGER", styles_manager),
    Command("-STYLESMANAGER", plot_styles_typed),
)

__all__ = ["PLOT_STYLE_COMMANDS", "give_every_layout", "outcome_text", "typed_table"]
