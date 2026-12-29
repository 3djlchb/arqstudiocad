"""A template of sheets being written (ADR 0074 D12)."""

from arqstudiocad.core import CadBounds2, CadDocument, CadLayout
from arqstudiocad.layout_making import GivenPaper
from arqstudiocad.page_setups import SheetPage, page_of
from arqstudiocad.plan_kinds import PlanKind, kind_of
from arqstudiocad.sheet_templates import (
    GAP,
    SheetTemplate,
    TemplateTools,
    blank_sheet,
    sheet_alone,
    windows_in,
)
from arqstudiocad.title_blocks import Said, said_of
from arqstudiocad.title_placing import follow_papers, put, read, room_on, take_off


class TemplateDraft:
    """A template being written: a drawing of its own with its sheet, made
    from the layout ``layout`` of ``source``, or from nothing on ``usual``.
    ``windows`` is how many viewports were asked for; None for those the
    sheet came with."""

    def __init__(
        self,
        tools: TemplateTools,
        name: str,
        usual: GivenPaper,
        source: CadDocument | None = None,
        layout: int = 0,
    ) -> None:
        app = tools.app
        self._tools, self._usual = tools, usual
        self.windows: int | None = None
        if source is None:
            self.document = blank_sheet(app, usual, name)
            self.set_windows(1)
        else:
            self.document, _ = sheet_alone(app, source, layout, name)

    @property
    def sheet(self) -> CadLayout:
        return self.document.layouts[0]

    @property
    def page(self) -> SheetPage:
        return page_of(self.sheet, self._usual)

    def set_page(self, page: SheetPage) -> None:
        """Gives the sheet ``page``; its viewports fill it when they were
        asked for, and else are moved and trimmed when another paper cuts
        them. Its title block goes where it does on that paper. Raises ``CadError``."""
        before = self._room
        self.document.change_page([self.sheet.id], page.core())
        follow_papers(self._tools, self.document)
        self._fill(before)

    @property
    def _room(self) -> CadBounds2 | None:
        """What its viewports may fill."""
        return room_on(self.document, self.sheet)

    def _fill(self, before: CadBounds2 | None) -> None:
        """Has its viewports fill the room there is, as they did ``before``."""
        now = self._room
        if self.windows is not None:
            self.set_windows(self.windows)
        elif before is not None and now is not None and _differ(before, now):
            self.document.fit_viewports(self.sheet.id, before, now)

    def set_windows(self, count: int) -> None:
        """Has ``count`` viewports instead of those there are."""
        self.windows = count
        there = [each.id for each in self.document.layout_viewports(self.sheet.id)]
        if there:
            self.document.delete_entities(there)
        room = self._room
        if room is not None and count:
            box = room.min, room.max
            self.document.add_viewports(windows_in(box, count, GAP / self.sheet.unit))

    @property
    def title(self) -> Said | None:
        """The title block it has."""
        return said_of(self.document, self.sheet.id)

    def set_title(self, title: SheetTemplate | None) -> None:
        """Gives it ``title``, or none; its viewports make room for it.
        Raises ``CadError``."""
        before = self._room
        if title is not None:
            with read(self._tools.app, title) as found:
                put(self._tools.app, self.document, self.sheet.id, found)
        elif self.title is not None:
            take_off(self.document, self.sheet.id)
        self._fill(before)

    def call(self, name: str) -> None:
        """Calls its sheet ``name``."""
        if self.sheet.name != name:
            self.document.rename_layout(self.sheet.id, name)

    @property
    def kind(self) -> PlanKind | None:
        """The kind of plan its sheets are."""
        return kind_of(self.document, self.sheet.id)

    def set_kind(self, kind: PlanKind | None) -> None:
        self.document.set_sheet_kind(self.sheet.id, None if kind is None else kind.core())

    @property
    def drawn(self) -> bool:
        """Whether something is drawn on its sheet, beside its viewports and
        its title block."""
        views, title = len(self.document.layout_viewports(self.sheet.id)), self.title
        ours = 0 if title is None else 2 + len(title.data)
        return len(self.document.get_entities()) > views + ours

    def close(self) -> None:
        self._tools.app.close_document(self.document.id)


def _differ(one: CadBounds2, other: CadBounds2) -> bool:
    pairs = zip((*one.min, *one.max), (*other.min, *other.max), strict=True)
    return any(abs(a - b) > 1e-6 for a, b in pairs)


__all__ = ["TemplateDraft"]
