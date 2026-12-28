"""A sheet seen with a page it does not have yet (ADR 0074 D11)."""

from arqstudiocad.core import CadDocument, CadLayout
from arqstudiocad.page_setups import PageTools, SheetPage, as_seen
from arqstudiocad.plotting import preview
from arqstudiocad.ui.plot_view import PlotView


class PageView:
    """Has ``view`` show the sheets of ``document``, measured."""

    def __init__(self, view: PlotView, document: CadDocument, tools: PageTools) -> None:
        self.view = view
        self._document, self._tools = document, tools
        self._made: tuple[int, str, bool] | None = None

    def show(self, layout: int, page: SheetPage) -> CadLayout:
        """The sheet of ``layout`` with ``page``, which it is not given; how
        the layout would be. Raises ``CadError`` for a page that cannot be."""
        now = self._document.layout_with(layout, page.core())
        how, other = as_seen(now, page.how)
        source = layout, how.plot_styles.casefold(), how.styled
        if source != self._made:
            self._made = source
            document, look = self._document, self._tools.look
            table = self._tools.tables.find(how.plot_styles) if how.styled else None
            self.view.show_sheet(lambda: preview(document, layout, table, look))
        self.view.marked = now.margins
        self.view.show_settings(how, now.paper_size or page.paper[0], other)
        return now

    def forget(self) -> None:
        """What is drawn on the sheets, or the tables there are, changed."""
        self._made = None
