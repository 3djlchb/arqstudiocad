"""PAGESETUP (Spanish PREPPAGINA, ADR 0074 D11): the paper of the layouts and
how they are plotted, their own or in page setups with a name, in a window;
without one, the paper of the layout in front, typed."""

from dataclasses import replace

from arqstudiocad.commands import CommandCancelledError, CommandContext, CommandScript
from arqstudiocad.commands.layouts import drawing_of, sheet_with, typed_page
from arqstudiocad.commands.plot_tables import table_tools
from arqstudiocad.commands.plotting import pick_box
from arqstudiocad.core import CadDocument, CadLayout
from arqstudiocad.i18n import current_language, tr
from arqstudiocad.layout_making import page_text
from arqstudiocad.layout_viewports import front_layout
from arqstudiocad.page_setups import PageAsked, PageTools
from arqstudiocad.paths import sheet_template, title_blocks_template
from arqstudiocad.plot_styles import sheet_of
from arqstudiocad.sheet_templates import SheetAsked, SheetTemplates, TemplateTools


def page_setup(ctx: CommandContext) -> CommandScript:
    """What is done in the window is done as it is asked, each an undo step.
    It closes to pick in the drawing, and goes on as it was."""
    document = drawing_of(ctx)
    sheet = front_layout(document)
    if sheet is None:
        raise CommandCancelledError(tr("Only a layout has a page: choose its tab."))
    if document.entered_viewport is not None:
        ctx.session.enter_viewport(document, None)
    if ctx.ui is None:
        size = yield from typed_page(ctx, sheet)
        ctx.session.edit(document, lambda d: d.set_page(sheet.id, size, sheet.margins))
        ctx.message(tr("Page: {page}.", page=page_text(size)))
        return
    tools = _tools(ctx, document, sheet)
    going_on: PageAsked | None = None
    while True:
        asked = ctx.ui.page_setups(document, sheet, tools, going_on)
        if asked is None:
            return
        if isinstance(asked, SheetAsked):
            yield from sheet_with(ctx, document, asked.template)
            return
        picked = sheet_of(document, asked.layout) or sheet
        area = yield from pick_box(ctx, document, picked)
        # Large and in the middle, as one that is picked is wanted.
        draft = asked.draft
        how = replace(draft.page.how, area=area, scale=None, offset=None)
        going_on = replace(asked, draft=replace(draft, page=replace(draft.page, how=how)))


def _tools(ctx: CommandContext, document: CadDocument, sheet: CadLayout) -> PageTools:
    session = ctx.session
    control = None if ctx.ui is None else ctx.ui.view(document)
    return PageTools(
        # Every layout is given a page setup there, not a table.
        styles=replace(table_tools(ctx, document, sheet), use_everywhere=None),
        usual=ctx.layout_paper(),
        report=lambda changes: session.report(document, changes),
        bring_to_front=lambda layout: session.show_layout(document, layout),
        show_whole=lambda: None if control is None else control.zoom_extents(),
        read=session.app.open_document,
        let_go=lambda source: session.app.close_document(source.id),
        templates=TemplateTools(
            session.app,
            SheetTemplates(ctx.sheet_templates),
            sheet_template(current_language()),
            title_blocks_template(current_language()),
        ),
    )


__all__ = ["page_setup"]
