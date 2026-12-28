"""The plot style tables in a window (ADR 0074 D3): what the windows about
them may do in the drawing, and the one of STYLESMANAGER."""

from functools import partial

from arqstudiocad.commands import CommandContext, UiServices
from arqstudiocad.commands.layouts import drawing_of
from arqstudiocad.commands.plot_styles import give_every_layout
from arqstudiocad.core import CadDocument, CadLayout
from arqstudiocad.events import PlotStylesChanged
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import front_layout
from arqstudiocad.plot_styles import table_text
from arqstudiocad.plot_table_tools import TableTools
from arqstudiocad.plotting import PlotLook


def look_of(ctx: CommandContext, document: CadDocument) -> PlotLook:
    return PlotLook(
        ctx.layout_paper(),
        ctx.lineweight_default(),
        ctx.linetype_glyphs(document),
        shown_of(ctx, document),
    )


def shown_of(
    ctx: CommandContext, document: CadDocument
) -> tuple[float, float, float, float] | None:
    """What the screen shows of the model: as it is now when it is in front,
    else as the drawing keeps it."""
    view = None
    if ctx.ui is not None and document.front_layout is None:
        view = ctx.ui.view(document)
    if view is None:
        return document.model_shown
    _, (x, y), height, width = view.frame()
    return x - width / 2, y - height / 2, x + width / 2, y + height / 2


def table_tools(ctx: CommandContext, document: CadDocument, sheet: CadLayout | None) -> TableTools:
    """What the windows about the tables may do, for ``sheet``."""

    def renamed(old: str, new: str) -> None:
        if document.names_plot_styles(old):
            ctx.session.edit(document, lambda d: d.rename_plot_styles(old, new))

    def use(name: str) -> str:
        if sheet is None:
            return ""
        ctx.session.edit(document, lambda d: d.set_plot_styles([sheet.id], name))
        return tr("Plot styles: {name}.", name=table_text(name))

    return TableTools(
        document,
        None if sheet is None else sheet.id,
        ctx.plot_styles,
        look_of(ctx, document),
        lambda: ctx.session.bus.publish(PlotStylesChanged()),
        renamed,
        use,
        partial(give_every_layout, ctx, document),
    )


def manage_tables(ctx: CommandContext, ui: UiServices) -> None:
    """The tables are made, edited, named and removed, brought in, and given
    to the layout in front or to every one."""
    document = drawing_of(ctx)
    said = ui.manage_plot_styles(table_tools(ctx, document, front_layout(document)))
    if said:
        ctx.message(said)


__all__ = ["look_of", "manage_tables", "shown_of", "table_tools"]
