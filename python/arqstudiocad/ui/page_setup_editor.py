"""The window that writes a page setup, or a layout's own page (ADR 0074 D11):
its fields and, beside them, the sheet as it would be. Nothing changes in the
drawing until it is accepted, and by who asked for it."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, CadLayout, CadPlottedSheet
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import DEFAULT_PAPER, page_text
from arqstudiocad.page_setups import (
    PageDraft,
    PageTools,
    SheetPage,
    name_problem,
    page_of,
    users,
)
from arqstudiocad.plot_asking import notice, size_text
from arqstudiocad.plotting import PlotSettings
from arqstudiocad.ui.dialog_look import Check, Choice, Fieldset, dialog_sheet
from arqstudiocad.ui.page_fields import PageFields
from arqstudiocad.ui.page_view import PageView
from arqstudiocad.ui.plot_fields import MONOCHROME
from arqstudiocad.ui.plot_side import AROUND, PlotSide, line_across
from arqstudiocad.ui.plot_table_desk import TableDesk

#: The window as it opens, in pixels.
SIZE = (1240, 660)


class PageSetupEditor(QDialog):
    """``draft`` over the sheet of ``sheet``; :attr:`draft` is what it says
    once closed, and :attr:`picks` whether to pick in the drawing."""

    def __init__(
        self,
        document: CadDocument,
        sheet: CadLayout,
        draft: PageDraft,
        tools: PageTools,
        choose_tables: Callable[[], list[Path]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("page_setup_editor")
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document, self._sheet, self._tools = document, sheet, tools
        self._was = draft
        self._placed: CadPlottedSheet | None = None
        self.picks = False
        self.fields = PageFields(sheet, draft.page, tools.styles.tables, self)
        self.fields.columns[0].insertWidget(0, self._setup_group(draft))
        self.side = PlotSide(
            tools.styles.look,
            {
                "find": (tr("Find it…"), lambda: self.desk.bring()),
                "monochrome": (
                    tr("Use {name}", name=MONOCHROME),
                    lambda: self.fields.change(plot_styles=MONOCHROME),
                ),
                "fit": (
                    tr("Fit to the paper"),
                    lambda: self.fields.change(scale=None, offset=None),
                ),
                "center": (tr("Center"), lambda: self.fields.change(offset=None)),
            },
            self,
        )
        self._view = PageView(self.side.view, document, tools)
        self._build(draft)
        self.fields.fit_widths(self, self.name, self.base, self.fields.margin)
        self.desk = TableDesk(
            self,
            self.fields,
            self._body,
            self._settings,
            (self.use, self.ok, self.cancel),
            tools.styles,
            choose_tables,
            self._follow,
        )
        self.fields.changed.connect(self._follow)
        self.fields.pick_wanted.connect(self._pick)
        self.side.view.placed.connect(self._came_out)
        self._follow()
        self.name.setFocus()
        self.name.selectAll()

    def _setup_group(self, draft: PageDraft) -> Fieldset:
        group = Fieldset(tr("Page setup"), self)
        own = draft.typed is None
        said = tr("Own settings of {name}", name=self._sheet.name)
        self.name = QLineEdit(said if draft.typed is None else draft.typed, self)
        self.name.setEnabled(not own)
        self.name.setMaxLength(255)
        self.name.textEdited.connect(lambda _text: self._say())
        group.field(tr("Name"), self.name)
        #: What a new one starts as.
        self.base = Choice("page.base", self)
        self.base.addItem(tr("Settings of {name}", name=self._sheet.name), None)
        self.base.addItem(tr("A new page: {page}", page=page_text(_FIRST.paper[0])), "")
        for setup in self._document.page_setups:
            self.base.addItem(setup.name, setup.name)
        self.base.activated.connect(self._choose_base)
        if not own and not draft.name:
            group.field(tr("From"), self.base)
        self.base.setVisible(not own and not draft.name)
        return group

    def _build(self, draft: PageDraft) -> None:
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        body = self._body = QHBoxLayout()
        body.setSpacing(0)
        #: The settings; as wide as they need.
        settings = self._settings = QWidget(self)
        inside = QVBoxLayout(settings)
        inside.setContentsMargins(AROUND, 4, AROUND, 4)
        inside.addWidget(self.fields)
        body.addWidget(settings)
        body.addWidget(self.side, 1)
        rows.addLayout(body, 1)
        rows.addWidget(line_across(self))
        row = QHBoxLayout()
        row.setContentsMargins(AROUND, 11, AROUND, 11)
        row.setSpacing(8)
        #: What accepting it changes, or why it cannot be.
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        row.addWidget(self.said, 1)
        self.use = Check(tr("Use on {name}", name=self._sheet.name), self)
        self.use.setChecked(draft.use)
        self.use.setVisible(draft.typed is not None and not draft.name)
        row.addWidget(self.use)
        self.ok = QPushButton(tr("OK"), self)
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        self.cancel = QPushButton(tr("Cancel"), self)
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)
        row.addWidget(self.ok)
        row.addWidget(self.cancel)
        rows.addLayout(row)
        self.resize(*SIZE)

    # What is chosen

    @property
    def draft(self) -> PageDraft:
        """What it says now."""
        typed = None if self._was.typed is None else self.name.text().strip()
        return PageDraft(self._was.name, typed, self.fields.page_now, self.use.isChecked())

    @property
    def _reaches(self) -> str:
        """What accepting it changes (C3)."""
        if self._was.typed is None:
            return tr("Only {name} changes.", name=self._sheet.name)
        if not self._was.name:
            return ""
        count = len(users(self._document, self._was.name))
        if not count:
            return tr("No layout uses it.")
        if count == 1:
            return tr("1 layout uses it, and changes too.")
        return tr("{count} layouts use it, and change too.", count=count)

    def _choose_base(self, index: int) -> None:
        name = self.base.itemData(index)
        if name is None:
            self.fields.put(page_of(self._sheet, self._tools.usual))
        elif not name:
            self.fields.put(_FIRST)
        else:
            found = next(each for each in self._document.page_setups if each.name == name)
            self.fields.put(page_of(found, self._tools.usual))

    def _follow(self) -> None:
        """Has the view show what is chosen."""
        self.fields.say(self.fields.table_note())
        if self.fields.possible:
            page = self.fields.page_now
            self.fields.sheet_is(self._view.show(self._sheet.id, page, self.desk.edited))
        self._say()

    def _came_out(self, placed: CadPlottedSheet | None) -> None:
        self._placed = placed
        self.fields.show_placed(placed, self.side.view.extents)
        self._say()

    def _say(self) -> None:
        """How it comes out, what to know of it, and whether it can be."""
        draft, placed = self.draft, self._placed
        problem = ""
        if draft.typed is not None:
            problem = name_problem(self._document, draft.typed, draft.name)
        if not self.fields.possible:
            problem = tr("The margins leave nothing to print on.")
        title = self._sheet.name if draft.typed is None else draft.typed
        self.setWindowTitle(tr("Page Setup: {name}", name=title))
        self.said.setText(problem or self._reaches)
        self.ok.setEnabled(not problem and self.desk.editor is None)
        paper = page_text(self.fields.own)
        how, size = self.fields.settings, self.fields.plotted_size
        warned = notice(self._document, self._sheet, how, self._tools.styles.tables, placed, size)
        self.side.say(
            paper if placed is None else f"{paper} · {size_text(placed.scale)}",
            "" if warned is None else warned.text,
            () if warned is None else warned.remedies,
        )

    # What its buttons do

    def _pick(self) -> None:
        self.picks = True
        super().accept()

    def reject(self) -> None:
        """Out of the editor of the table first, when it is open."""
        if self.desk.editor is not None:
            self.desk.close_editor()
            return
        super().reject()

    def done(self, result: int) -> None:
        self.desk.close_down()
        self.side.view.close_down()
        super().done(result)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.PaletteChange:
            self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        super().changeEvent(event)


#: A page as a new drawing's.
_FIRST = SheetPage(DEFAULT_PAPER, PlotSettings())
