"""The commands that plot, and the one of the pages (ADR 0074), whose code is
read the first time one is used: starting the application does not wait for
it."""

from arqstudiocad.commands import Command, CommandContext, CommandScript


def plot_typed(ctx: CommandContext) -> CommandScript:
    """-PLOT."""
    from arqstudiocad.commands import plotting

    yield from plotting.plot_typed(ctx)


def plot_window(ctx: CommandContext) -> CommandScript:
    """PLOT."""
    from arqstudiocad.commands import plotting

    yield from plotting.plot_window(ctx)


def plot_preview(ctx: CommandContext) -> CommandScript:
    """PREVIEW: PLOT, its view first."""
    from arqstudiocad.commands import plotting

    yield from plotting.plot_window(ctx, enlarged=True)


def publish(ctx: CommandContext) -> CommandScript:
    """PUBLISH: PLOT with every sheet to be plotted."""
    from arqstudiocad.commands import plotting

    yield from plotting.plot_window(ctx, every=True)


def page_setup(ctx: CommandContext) -> CommandScript:
    """PAGESETUP."""
    from arqstudiocad.commands import page_setup as pages

    yield from pages.page_setup(ctx)


PLOT_COMMANDS = (
    Command("PAGESETUP", page_setup),
    Command("PLOT", plot_window, ("PRINT", "EXPORTPDF")),
    Command("PREVIEW", plot_preview, ("PRE",)),
    Command("PUBLISH", publish),
    Command("-PLOT", plot_typed),
)

__all__ = ["PLOT_COMMANDS"]
