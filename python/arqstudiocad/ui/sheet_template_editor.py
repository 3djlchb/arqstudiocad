"""The window that writes a template of sheets (ADR 0074 D12): what it starts
as, its paper, its viewports and its page, beside the sheet it makes. Nothing
of the user's drawing changes; the template is kept when it is accepted."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, CadError, CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import page_text, paper_name
from arqstudiocad.page_setups import PageDraft, PageTools, SheetPage, plotted_text
from arqstudiocad.plan_kinds import kinds_for, next_sheet
from arqstudiocad.sheet_templates import SheetTemplate, TemplateDraft, opened
from arqstudiocad.ui.dialog_look import Choice, Fieldset, align, dialog_sheet
from arqstudiocad.ui.page_setup_editor import PageSetupEditor
from arqstudiocad.ui.page_view import PageView
from arqstudiocad.ui.plan_kinds_dialog import choose_kind, fill_kinds
from arqstudiocad.ui.plot_side import AROUND, PlotSide, line_across

#: The window as it opens, in pixels.
SIZE = (900, 540)
#: What the list of what it starts as says of the sheet in front, and of
#: nothing.
SHEET, NOTHING = "sheet", "nothing"


def window_names() -> list[str]:
    """How many viewports are offered, by their number."""
    return [tr("No viewport"), tr("One"), tr("Two"), tr("Three")]


class SheetTemplateEditor(QDialog):
    """``now`` changed or, without one, a new template called ``name`` that
    starts as ``start``: the sheet ``sheet`` of ``document``, nothing, or one
    of ``templates``. :attr:`made` is the one kept."""

    def __init__(
        self,
        document: CadDocument,
        sheet: CadLayout,
        tools: PageTools,
        templates: list[SheetTemplate],
        choose_tables: Callable[[], list[Path]],
        name: str,
        now: SheetTemplate | None = None,
        start: SheetTemplate | str = SHEET,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sheet_template_editor")
        self.setWindowTitle(
            tr("New Template") if now is None else tr("Modify Template: {name}", name=now.name)
        )
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document, self._sheet, self._tools = document, sheet, tools
        self._choose_tables, self._now = choose_tables, now
        self.made: SheetTemplate | None = None
        self._draft: TemplateDraft | None = None
        self._failed = ""
        self.side = PlotSide(tools.styles.look, {}, self)
        self.name = QLineEdit(name, self)
        self.name.setMaxLength(255)
        self.name.textEdited.connect(lambda _text: self._say())
        #: What it starts as.
        self.base = Choice("template.base", self)
        self.base.addItem(tr("This sheet: {name}", name=sheet.name), SHEET)
        self.base.addItem(tr("Nothing"), NOTHING)
        for each in templates:
            self.base.addItem(each.name, each)
        self.base.activated.connect(lambda _index: self._start(self.base.currentData()))
        self.paper = Choice("template.paper", self)
        self.paper.activated.connect(lambda _index: self._change_paper())
        self.upright, self.lying = (
            QRadioButton(tr("Portrait"), self),
            QRadioButton(tr("Landscape"), self),
        )
        self._ways = QButtonGroup(self)
        for way in (self.upright, self.lying):
            self._ways.addButton(way)
            way.clicked.connect(lambda _on: self._change_paper())
        self.windows = Choice("template.viewports", self)
        self.windows.activated.connect(self._change_windows)
        self.change_page = QPushButton(tr("Change…"), self)
        self.change_page.setAutoDefault(False)
        self.change_page.clicked.connect(self._change_page)
        #: The kind of plan its sheets are, and what the next is called.
        self.kinds = Choice("template.kind", self)
        fill_kinds(self.kinds, kinds_for(document, tools.templates.kinds.load()))
        self.kinds.activated.connect(self._change_kind)
        self.next = QLabel(self)
        #: What its page says.
        self.says = QLabel(self)
        self.says.setWordWrap(True)
        self._build()
        align(self)
        self._start(start if now is None else now)
        self.name.setFocus()
        self.name.selectAll()

    def _build(self) -> None:
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        column = QVBoxLayout()
        column.setContentsMargins(AROUND, 4, AROUND, 4)
        template = Fieldset(tr("Template"), self)
        template.field(tr("Name"), self.name)
        self.name.setMinimumWidth(200)
        if self._now is None:
            template.field(tr("Starts as"), self.base)
        self.base.setVisible(self._now is None)
        sheet = Fieldset(tr("Sheet"), self)
        sheet.field(tr("Paper"), self.paper)
        sheet.line(self.upright, self.lying)
        sheet.field(tr("Viewports"), self.windows)
        page = Fieldset(tr("Page setup"), self)
        page.add(self.says)
        page.line(self.change_page)
        plan = Fieldset(tr("Kind of plan"), self)
        plan.field(tr("Kind"), self.kinds)
        plan.add(self.next)
        for group in (template, sheet, plan, page):
            column.addWidget(group)
        column.addStretch(1)
        body.addLayout(column)
        body.addWidget(self.side, 1)
        rows.addLayout(body, 1)
        rows.addWidget(line_across(self))
        foot = QHBoxLayout()
        foot.setContentsMargins(12, 11, 12, 11)
        #: Why it cannot be kept.
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        foot.addWidget(self.said, 1)
        self.ok = QPushButton(tr("Save Template"), self)
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        self.cancel = QPushButton(tr("Cancel"), self)
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)
        foot.addWidget(self.ok)
        foot.addWidget(self.cancel)
        rows.addLayout(foot)
        self.resize(*SIZE)

    # What is being written

    @property
    def draft(self) -> TemplateDraft:
        assert self._draft is not None
        return self._draft

    def _start(self, start: SheetTemplate | str) -> None:
        """Starts again as ``start``."""
        app, usual = self._tools.templates.app, self._tools.usual
        name = self.name.text().strip() or tr("Template")
        try:
            if isinstance(start, SheetTemplate):
                with opened(app, start) as (source, sheet):
                    draft = TemplateDraft(app, name, usual, source, sheet.id)
            elif start == SHEET:
                draft = TemplateDraft(app, name, usual, self._document, self._sheet.id)
            else:
                draft = TemplateDraft(app, name, usual)
        except CadError as error:
            self._failed = str(error)
            if self._draft is None:
                draft = TemplateDraft(app, name, usual)
            else:
                self._say()
                return
        else:
            self._failed = ""
        if self._draft is not None:
            self._draft.close()
        self._draft, self._first = draft, draft.sheet.paper_size
        self.base.setCurrentIndex(max(0, self.base.findData(start)))
        self._own = _tools_for(self._tools, draft)
        self._view = PageView(self.side.view, draft.document, self._own)
        self._came = len(draft.document.layout_viewports(draft.sheet.id))
        self._fill_windows()
        self._refresh()

    def _fill_windows(self) -> None:
        self.windows.clear()
        if self.draft.windows is None:
            count = self._came
            self.windows.addItem(tr("As they are: {count}", count=count), None)
        for count, name in enumerate(window_names()):
            self.windows.addItem(name, count)
        self.windows.setCurrentIndex(self.windows.findData(self.draft.windows))

    def _refresh(self) -> None:
        """Shows what the template is now."""
        page = self.draft.page
        size = page.paper[0]
        self.paper.clear()
        called = paper_name(size)
        if called is None:
            self.paper.addItem(page_text(size), None)
        for name, _ in CadDocument.papers():
            self.paper.addItem(name, name)
        self.paper.setCurrentIndex(self.paper.findData(called))
        (self.lying if size[0] > size[1] else self.upright).setChecked(True)
        margins = ", ".join(f"{side:g}" for side in (round(each, 1) for each in page.paper[1]))
        self.says.setText(
            "\n".join(
                [
                    tr("Plot styles: {name}", name=page.how.plot_styles or tr("none")),
                    tr("Margins: {margins} mm", margins=margins),
                    tr("Plotted: {what}", what=plotted_text(page.how)),
                ]
            )
        )
        kind = self.draft.kind
        choose_kind(self.kinds, kind)
        self.next.setText(
            tr("Its sheets are not numbered.")
            if kind is None
            else tr("The next sheet will be {name}.", name=next_sheet(self._document, kind))
        )
        self._view.forget()
        self._view.show(self.draft.sheet.id, page)
        self._say()

    def _say(self) -> None:
        problem = self._tools.templates.library.name_problem(
            self.name.text(), "" if self._now is None else self._now.name
        )
        self.said.setText(self._failed or problem)
        self.ok.setEnabled(not problem)
        other = self.draft.drawn and self.draft.sheet.paper_size != self._first
        self.side.say(
            page_text(self.draft.page.paper[0]),
            tr("What is drawn on the sheet stays as it was on the other paper.") if other else "",
        )

    # What is changed

    def _change_paper(self) -> None:
        page = self.draft.page
        size = dict(CadDocument.papers()).get(self.paper.currentData(), page.paper[0])
        short, long = min(size), max(size)
        size = (long, short) if self.lying.isChecked() else (short, long)
        self._give(replace(page, paper=(size, page.paper[1])))

    def _change_windows(self, index: int) -> None:
        count = self.windows.itemData(index)
        if count is not None:
            self.draft.set_windows(count)
            self._fill_windows()
            self._refresh()

    def _change_kind(self, index: int) -> None:
        self.draft.set_kind(self.kinds.itemData(index))
        self._refresh()

    def _change_page(self) -> None:
        """Has its page setup written, as any other."""
        draft = PageDraft("", None, self.draft.page)
        editor = PageSetupEditor(
            self.draft.document, self.draft.sheet, draft, self._own, self._choose_tables, self
        )
        # There is no drawing to pick in.
        editor.fields.pick.hide()
        if editor.exec() == QDialog.DialogCode.Accepted:
            self._give(editor.draft.page)

    def _give(self, page: SheetPage) -> None:
        try:
            self.draft.set_page(page)
        except CadError as error:
            self._failed = str(error)
        else:
            self._failed = ""
        self._refresh()

    # Closing it

    def accept(self) -> None:
        """Keeps it; it stays open when it cannot be."""
        name = self.name.text().strip()
        now = "" if self._now is None else self._now.name
        try:
            self.draft.call(name)
            self.made = self._tools.templates.library.save(self.draft.document, name, now)
        except (CadError, OSError) as error:
            self._failed = tr("It could not be kept: {reason}", reason=error)
            self._say()
            return
        super().accept()

    def done(self, result: int) -> None:
        self.side.view.close_down()
        if self._draft is not None:
            self._draft.close()
        super().done(result)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.PaletteChange:
            self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        super().changeEvent(event)


def _tools_for(tools: PageTools, draft: TemplateDraft) -> PageTools:
    """The same for the drawing of ``draft``, which nobody else sees."""
    styles = replace(
        tools.styles, document=draft.document, layout=draft.sheet.id, use_everywhere=None
    )
    return replace(
        tools,
        styles=styles,
        report=lambda changes: changes,
        bring_to_front=lambda _layout: None,
        show_whole=lambda: None,
    )


__all__ = ["SheetTemplateEditor", "window_names"]
