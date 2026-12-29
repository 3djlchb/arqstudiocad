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
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, CadError, CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import page_text, paper_name
from arqstudiocad.page_setups import PageDraft, PageTools, SheetPage, plotted_text, tools_apart
from arqstudiocad.plan_kinds import kinds_for, next_sheet
from arqstudiocad.sheet_templates import Changes, SheetTemplate, opened
from arqstudiocad.template_draft import TemplateDraft
from arqstudiocad.title_blocks import Said, every_title, is_title, own_titles
from arqstudiocad.title_placing import (
    change_templates,
    having,
    put_everywhere,
    read,
    templates_having,
)
from arqstudiocad.ui.dialog_look import Choice, Fieldset, align, dialog_sheet, row_of
from arqstudiocad.ui.page_setup_editor import PageSetupEditor
from arqstudiocad.ui.page_view import PageView
from arqstudiocad.ui.plan_kinds_dialog import choose_kind, fill_kinds
from arqstudiocad.ui.plot_side import AROUND, PlotSide, line_across
from arqstudiocad.ui.plot_table_manager import move_to_bin
from arqstudiocad.ui.title_block_editor import TitleBlockEditor

#: The window as it opens, in pixels.
SIZE = (900, 660)
#: What the list of what it starts as says of the sheet in front, and of
#: nothing.
SHEET, NOTHING = "sheet", "nothing"


def window_names() -> list[str]:
    """How many viewports are offered, by their number."""
    return [tr("No viewport"), tr("One"), tr("Two"), tr("Three")]


class SheetTemplateEditor(QDialog):
    """``now`` changed or, without one, a new template called ``name`` that
    starts as ``start``: the sheet ``sheet`` of ``document``, nothing, or one
    of ``templates``. ``do`` changes the drawing, and says what came of it.
    :attr:`made` is the one kept."""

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
        do: Callable[[str, Changes], object] = lambda _said, _change: None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sheet_template_editor")
        self.setWindowTitle(
            tr("New Template") if now is None else tr("Modify Template: {name}", name=now.name)
        )
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document, self._sheet, self._tools = document, sheet, tools
        self._choose_tables, self._now, self._do = choose_tables, now, do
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
        #: The title block of its sheets.
        self.titles = Choice("template.title", self)
        self.titles.activated.connect(self._change_title)
        self.new_title = self._button(tr("New…"), self._new_title)
        self.edit_title = self._button(tr("Modify…"), self._edit_title)
        self.remove_title = self._button(tr("Remove…"), self._remove_title)
        #: What its page says.
        self.says = QLabel(self)
        self.says.setWordWrap(True)
        self._build()
        align(self)
        self._start(start if now is None else now)
        self.name.setFocus()
        self.name.selectAll()

    def _button(self, text: str, does: Callable[[], object]) -> QPushButton:
        button = QPushButton(text, self)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: does())
        return button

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
        title = Fieldset(tr("Title block"), self)
        title.field(tr("Title block"), self.titles)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        for button in (self.new_title, self.edit_title, self.remove_title):
            buttons.addWidget(button)
        buttons.addStretch(1)
        title.add(buttons)
        for group in (template, sheet, title, plan, page):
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
        tools, usual = self._tools.templates, self._tools.usual
        name = self.name.text().strip() or tr("Template")
        try:
            if isinstance(start, SheetTemplate):
                with opened(tools.app, start) as (source, sheet):
                    draft = TemplateDraft(tools, name, usual, source, sheet.id)
            elif start == SHEET:
                draft = TemplateDraft(tools, name, usual, self._document, self._sheet.id)
            else:
                draft = TemplateDraft(tools, name, usual)
        except CadError as error:
            self._failed = str(error)
            if self._draft is None:
                draft = TemplateDraft(tools, name, usual)
            else:
                self._say()
                return
        else:
            self._failed = ""
        if self._draft is not None:
            self._draft.close()
        self._draft, self._first = draft, draft.sheet.paper_size
        self.base.setCurrentIndex(row_of(self.base, start))
        self._own = tools_apart(self._tools, draft.document, draft.sheet)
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
        self._fill_titles()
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
        note = ""
        if self.draft.drawn and self.draft.sheet.paper_size != self._first:
            note = tr("What is drawn on the sheet stays as it was on the other paper.")
        self.side.say(page_text(self.draft.page.paper[0]), note)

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

    # Its title block

    def _fill_titles(self) -> None:
        """Those there are, after none, and the one it has."""
        said = self.draft.title
        titles = every_title(self._tools.templates)
        self.titles.clear()
        self.titles.addItem(tr("None"), None)
        for each in titles:
            self.titles.addItem(each.name, each)
        found = next((row for row, each in enumerate(titles, 1) if is_title(said, each)), 0)
        if said is not None and not found:
            # One that somebody else drew, or that is in the bin.
            self.titles.addItem(said.name, said)
            found = self.titles.count() - 1
        self.titles.setCurrentIndex(found)
        now = self.titles.currentData()
        self.edit_title.setEnabled(isinstance(now, SheetTemplate))
        self.remove_title.setEnabled(isinstance(now, SheetTemplate) and now.own)

    def _change_title(self, index: int) -> None:
        title = self.titles.itemData(index)
        if not isinstance(title, Said):
            self._put(title)

    def _put(self, title: SheetTemplate | None) -> None:
        try:
            self.draft.set_title(title)
        except CadError as error:
            self._failed = str(error)
        else:
            self._failed = ""
        self._refresh()

    def _new_title(self) -> None:
        name = own_titles(self._tools.templates).free_name(tr("My title block"))
        now = self.titles.currentData()
        self._write_title(name, start=now if isinstance(now, SheetTemplate) else None)

    def _edit_title(self) -> None:
        """One of ours is left as it is: a copy of the user's is made."""
        title = self.titles.currentData()
        if not isinstance(title, SheetTemplate):
            return
        if title.own:
            self._write_title(title.name, now=title)
        else:
            free = own_titles(self._tools.templates).free_name(title.name)
            self._write_title(free, start=title)

    def _write_title(
        self, name: str, now: SheetTemplate | None = None, start: SheetTemplate | None = None
    ) -> None:
        tools, document = self._tools.templates, self._document
        used: list[str] = []
        if now is not None:
            ids = having(document, now)
            used = [each.name for each in document.layouts if each.id in ids]
            used += templates_having(tools, now)
        editor = TitleBlockEditor(
            document, self._tools, every_title(tools), name, now, start, used, self
        )
        if editor.exec() != QDialog.DialogCode.Accepted or editor.made is None:
            return
        made = editor.made
        problem = "" if now is None else self._follow_title(now, made)
        self._put(made)
        if problem:
            self._failed = problem
            self._say()

    def _follow_title(self, was: SheetTemplate, made: SheetTemplate) -> str:
        """The templates and the sheets of the drawing that have it change
        with it (K3); why a template did not, if one did not."""
        tools, problem = self._tools.templates, ""
        try:
            change_templates(tools, was, made)
        except (CadError, OSError) as error:
            problem = tr("It could not be kept: {reason}", reason=error)
        sheets = having(self._document, was)
        if not sheets:
            return problem

        def change(document: CadDocument) -> None:
            with read(tools.app, made) as title:
                put_everywhere(tools.app, document, sheets, title)

        self._do(tr("Title block {name} saved.", name=made.name), change)
        return problem

    def _remove_title(self) -> None:
        title = self.titles.currentData()
        if not isinstance(title, SheetTemplate) or not title.own:
            return
        question = tr(
            "Remove the title block {name}? The sheets and templates that have it stay as "
            "they are.",
            name=title.name,
        )
        answer = QMessageBox.question(self, tr("Remove Title Block"), question)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            own_titles(self._tools.templates).remove(title.name, move_to_bin)
        except OSError as error:
            self._failed = str(error)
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


__all__ = ["SheetTemplateEditor", "window_names"]
