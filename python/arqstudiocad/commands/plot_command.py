"""The commands that plot (ADR 0074), whose code is read the first time one is
used: starting the application does not wait for it."""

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


PLOT_COMMANDS = (
    Command("PLOT", plot_window, ("PRINT", "EXPORTPDF")),
    Command("PREVIEW", plot_preview, ("PRE",)),
    Command("-PLOT", plot_typed),
)

__all__ = ["PLOT_COMMANDS"]
