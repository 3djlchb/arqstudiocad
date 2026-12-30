"""A sheet seen with a page it does not have yet (ADR 0074 D11)."""

from arqstudiocad.core import CadDocument, CadLayout, CadPlotStyles
from arqstudiocad.page_setups import PageTools, SheetPage, as_seen
from arqstudiocad.plotting import preview
from arqstudiocad.ui.plot_view import PlotView


class PageView:
    """Has ``view`` show the sheets of ``document``, measured."""

    def __init__(self, view: PlotView, document: CadDocument, tools: PageTools) -> None:
        self.view = view
        self._document, self._tools = document, tools
        self._made: tuple[int, str, bool, CadPlotStyles | None] | None = None

    def show(self, layout: int, page: SheetPage, edited: CadPlotStyles | None = None) -> CadLayout:
        """The sheet of ``layout`` with ``page``, which it is not given; how
        the layout would be. With the table ``edited``, when there is one, in
        the place of the page's. Raises ``CadError`` for a page that cannot
        be."""
        now = self._document.layout_with(layout, page.core())
        how, other = as_seen(now, page.how)
        table = edited
        if edited is None and how.styled:
            table = self._tools.styles.tables.find(how.plot_styles)
        source = layout, how.plot_styles.casefold(), how.styled, table
        if source != self._made:
            self._made = source
            document, look = self._document, self._tools.styles.look
            self.view.show_sheet(lambda: preview(document, layout, table, look))
        self.view.marked = now.margins
        self.view.show_settings(how, now.paper_size or page.paper[0], other)
        return now

    def forget(self) -> None:
        """What is drawn on the sheets, or the tables there are, changed."""
        self._made = None
