"""PAGESETUP's window (ADR 0074 D11, C1): the page setups with a name, the one
each layout uses, and what each says, beside the sheet as it would be with it.
What is done here is done in the drawing at once, each thing an undo step."""

from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.commands import Outcome
from arqstudiocad.core import CadBounds2, CadChangeSet, CadDocument, CadError, CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import device_text, page_text
from arqstudiocad.page_setups import (
    PageAsked,
    PageDraft,
    PageTools,
    find_setup,
    new_name,
    page_of,
    plotted_text,
    sheets_text,
    users,
)
from arqstudiocad.plan_kinds import kind_of, kinds_for, renumbered
from arqstudiocad.sheet_templates import SheetAsked, change_kinds, kinds_kept, of_its_kind
from arqstudiocad.title_placing import follow_papers, room_on, viewports_out
from arqstudiocad.ui.background import QtWorker
from arqstudiocad.ui.dialog_look import Check, Choice, Fieldset, dialog_sheet
from arqstudiocad.ui.page_import_dialog import PageImportDialog
from arqstudiocad.ui.page_setup_editor import PageSetupEditor
from arqstudiocad.ui.page_view import PageView
from arqstudiocad.ui.plan_kinds_dialog import PlanKindsDialog, choose_kind, fill_kinds
from arqstudiocad.ui.plot_side import WarningMark, line_across
from arqstudiocad.ui.plot_view import PlotView
from arqstudiocad.ui.sheet_templates_group import SheetTemplatesGroup

#: The window as it opens, and the view of the sheet, in pixels.
SIZE, SEEN = (960, 690), (320, 210)
#: The columns of the list.
NAME, PAPER, USED = range(3)
#: Before the one the layout uses, and before the others.
MARK, NO_MARK = "✓ ", "    "

type Change = Callable[[CadDocument], object]


class PageSetupsDialog(QDialog):
    """The page setups of ``document``, for the layout ``sheet`` first."""

    def __init__(
        self,
        document: CadDocument,
        sheet: int,
        tools: PageTools,
        choose_tables: Callable[[], list[Path]],
        choose_drawing: Callable[[], Path | None],
        choose_sheets: Callable[[], Path | None],
        for_new: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("page_setups")
        self.setWindowTitle(tr("Page Setup Manager"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document, self._tools = document, tools
        self._choose_tables, self._choose_drawing = choose_tables, choose_drawing
        self._choose_sheets = choose_sheets
        self._sheet = sheet
        #: What it closed for, when it goes on after picking in the drawing.
        self.asked: PageAsked | SheetAsked | None = None
        #: The layouts some viewport of is cut now, and what was printed of
        #: each before.
        self._cut: dict[int, CadBounds2] = {}
        self._reader = QtWorker(self, workers=1, name="arq-page-import")
        self._source: CadDocument | None = None
        self._build(for_new)
        self._seen = PageView(self.view, document, tools)
        self._fill(self._named(sheet))

    # The window

    def _build(self, for_new: bool) -> None:
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(12, 10, 12, 2)
        top.setSpacing(10)
        label = QLabel(tr("Layout"), self)
        self.layouts = Choice("page.layout", self)
        self.layouts.setMinimumWidth(230)
        self.layouts.activated.connect(self._choose_layout)
        label.setBuddy(self.layouts)
        top.addWidget(label)
        top.addWidget(self.layouts)
        top.addSpacing(16)
        kind = QLabel(tr("Kind of plan"), self)
        #: The kind of plan the layout is (D12, P3).
        self.kinds = Choice("page.kind", self)
        self.kinds.setMinimumWidth(180)
        self.kinds.activated.connect(self._choose_kind)
        kind.setBuddy(self.kinds)
        self.edit_kinds = self._button(tr("Kinds…"), self._edit_kinds)
        for widget in (kind, self.kinds, self.edit_kinds):
            top.addWidget(widget)
        top.addStretch(1)
        rows.addLayout(top)
        rows.addWidget(self._notice_bar())
        body = QHBoxLayout()
        body.setContentsMargins(12, 4, 12, 8)
        body.setSpacing(12)
        body.addWidget(self._list_group(), 1)
        body.addWidget(self._seen_group())
        rows.addLayout(body, 1)
        #: The templates of sheets (D12).
        self.templates = SheetTemplatesGroup(
            self,
            self._document,
            self._tools,
            self._choose_tables,
            self._choose_sheets,
            self,
        )
        under = QHBoxLayout()
        under.setContentsMargins(12, 0, 12, 8)
        under.addWidget(self.templates)
        rows.addLayout(under)
        rows.addWidget(line_across(self))
        foot = QHBoxLayout()
        foot.setContentsMargins(12, 11, 12, 11)
        self.for_new = Check(tr("Show it for each new layout"), self)
        self.for_new.setChecked(for_new)
        foot.addWidget(self.for_new)
        foot.addStretch(1)
        self.close_button = QPushButton(tr("Close"), self)
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        foot.addWidget(self.close_button)
        rows.addLayout(foot)
        self.resize(*SIZE)

    def _notice_bar(self) -> QWidget:
        #: What came of the last thing done, and what may be done about it.
        self.notice_bar = QWidget(self)
        row = QHBoxLayout(self.notice_bar)
        row.setContentsMargins(12, 6, 12, 2)
        self._mark = WarningMark(self.notice_bar)
        row.addWidget(self._mark)
        self.notice = QLabel(self.notice_bar)
        self.notice.setWordWrap(True)
        row.addWidget(self.notice, 1)
        self.fit = self._button(tr("Fit Them"), self._fit)
        self.leave = self._button(tr("Leave Them"), self._leave)
        row.addWidget(self.fit)
        row.addWidget(self.leave)
        self.notice_bar.hide()
        return self.notice_bar

    def _list_group(self) -> Fieldset:
        group = Fieldset(tr("Page setups"), self)
        self.list = QTableWidget(0, 3, self)
        self.list.setHorizontalHeaderLabels([tr("Name"), tr("Paper"), tr("Used by")])
        self.list.setAccessibleName(tr("Page setups"))
        self.list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setShowGrid(False)
        self.list.setTabKeyNavigation(False)
        self.list.verticalHeader().hide()
        self.list.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 10)
        header = self.list.horizontalHeader()
        header.setSectionsClickable(False)
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(NAME, QHeaderView.ResizeMode.Stretch)
        for column in (PAPER, USED):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.list.itemSelectionChanged.connect(self._show_chosen)
        self.list.itemDoubleClicked.connect(lambda _item: self._take())
        across = QHBoxLayout()
        across.setSpacing(10)
        across.addWidget(self.list, 1)
        buttons = QVBoxLayout()
        buttons.setSpacing(6)
        self.use = self._button(tr("Set Current"), self._use)
        self.everywhere = self._button(tr("In Every Layout"), self._use_everywhere)
        self.add = self._button(tr("New…"), self._add)
        self.modify = self._button(tr("Modify…"), self._modify)
        self.bring = self._button(tr("Import…"), self._import)
        self.remove = self._button(tr("Remove…"), self._remove)
        self.use.setDefault(True)
        for button in (
            self.use,
            self.everywhere,
            self.add,
            self.modify,
            self.bring,
            self.remove,
        ):
            buttons.addWidget(button)
        buttons.addStretch(1)
        across.addLayout(buttons)
        group.add(across)
        return group

    def _seen_group(self) -> Fieldset:
        self.details = group = Fieldset(" ", self)
        self.view = PlotView(self._tools.styles.look, self)
        self.view.setMinimumSize(*SEEN)
        group.add(self.view)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(5)
        names = (
            tr("Paper"),
            tr("Margins"),
            tr("Plotted"),
            tr("Plot styles"),
            tr("Printer"),
        )
        #: What the one chosen says.
        self.says = [QLabel(self) for _ in names]
        for row, (name, label) in enumerate(zip(names, self.says, strict=True)):
            grid.addWidget(QLabel(name, self), row, 0, Qt.AlignmentFlag.AlignTop)
            label.setWordWrap(True)
            grid.addWidget(label, row, 1)
        grid.setColumnStretch(1, 1)
        group.add(grid)
        return group

    def _button(self, text: str, does: Callable[[], object]) -> QPushButton:
        button = QPushButton(text, self)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: does())
        return button

    # What is chosen

    @property
    def sheet(self) -> CadLayout:
        """The layout it is for, as it is now."""
        return next(each for each in self._document.layouts if each.id == self._sheet)

    @property
    def chosen(self) -> str:
        """The page setup chosen; empty for the layout's own settings."""
        row = self.list.currentRow()
        item = self.list.item(row, NAME) if row >= 0 else None
        return "" if item is None else str(item.data(Qt.ItemDataRole.UserRole))

    def _named(self, layout: int) -> str:
        """The page setup ``layout`` uses, if the drawing has it."""
        now = next(each for each in self._document.layouts if each.id == layout)
        found = find_setup(self._document, now.page_setup) if now.page_setup else None
        return "" if found is None else found.name

    def _fill(self, chosen: str) -> None:
        """Shows the layouts, and the page setups with ``chosen`` chosen."""
        self.layouts.clear()
        for each in self._document.layouts:
            self.layouts.addItem(each.name, each.id)
        self.layouts.setCurrentIndex(self.layouts.findData(self._sheet))
        fill_kinds(self.kinds, kinds_for(self._document, self._tools.templates.kinds.load()))
        choose_kind(self.kinds, kind_of(self._document, self._sheet))
        sheet, now = self.sheet, self._named(self._sheet)
        self.list.blockSignals(True)
        setups = [("", sheet), *((each.name, each) for each in self._document.page_setups)]
        self.list.setRowCount(len(setups))
        for row, (name, each) in enumerate(setups):
            count = len(users(self._document, name))
            size = each.paper_size
            texts = (
                (MARK if name == now else NO_MARK) + (name or tr("None: own settings")),
                "" if size is None else page_text(size),
                sheets_text(count) if count else "",
            )
            first, *others = (QTableWidgetItem(text) for text in texts)
            for column, item in enumerate((first, *others)):
                self.list.setItem(row, column, item)
            first.setData(Qt.ItemDataRole.UserRole, name)
            if name == now:
                first.setToolTip(tr("In use on {name}", name=sheet.name))
            if name == chosen:
                self.list.setCurrentCell(row, NAME)
        self.list.blockSignals(False)
        self._show_chosen()

    def _show_chosen(self) -> None:
        name, sheet = self.chosen, self.sheet
        now = self._named(self._sheet)
        setup = find_setup(self._document, name) if name else None
        said = sheet if setup is None else setup
        page = page_of(said, self._tools.usual)
        self.details.setTitle(name or tr("Own settings of {name}", name=sheet.name))
        margins = ", ".join(f"{side:g}" for side in (round(each, 1) for each in page.paper[1]))
        table = page.how.plot_styles
        if table and self._tools.styles.tables.state(table) == "missing":
            table = tr("{name} (missing)", name=table)
        texts = (
            page_text(page.paper[0]),
            tr("{margins} mm: left, bottom, right, top", margins=margins),
            plotted_text(page.how),
            table or tr("None: the drawing's colors"),
            device_text(said.printer),
        )
        for label, text in zip(self.says, texts, strict=True):
            label.setText(text)
        # A page nobody could have made is not shown on the sheet.
        try:
            self._seen.show(self._sheet, page)
        except CadError as error:
            self.say(str(error))
        self.use.setEnabled(name != now)
        self.everywhere.setEnabled(
            bool(name) and len(users(self._document, name)) < len(self._document.layouts)
        )
        self.remove.setEnabled(bool(name))

    def _choose_layout(self, index: int) -> None:
        self._sheet = self.layouts.itemData(index)
        self._tools.bring_to_front(self._sheet)
        self.say("")
        self._fill(self._named(self._sheet))

    # The kinds of plan

    def _choose_kind(self, index: int) -> None:
        """The layout takes the next number of it."""
        kinds = [self.kinds.itemData(row) for row in range(1, self.kinds.count())]
        name, change = of_its_kind(self._document, self._sheet, self.kinds.itemData(index), kinds)
        self.do(self.chosen, tr("The sheet is now called {name}.", name=name), change)

    def _edit_kinds(self) -> None:
        """Those that change take with them the sheets of this drawing and the
        user's templates."""
        tools, document = self._tools.templates, self._document
        used = [each.name for each in kinds_kept(tools).values()]
        its = (kind_of(document, each.id) for each in document.layouts)
        used.extend(each.name for each in its if each is not None)
        dialog = PlanKindsDialog(kinds_for(document, tools.kinds.load()), used, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            tools.kinds.save(dialog.kinds)
            change_kinds(tools, dialog.become)
        except (CadError, OSError) as error:
            self.say(tr("It could not be kept: {reason}", reason=error))
            return
        become = renumbered(document, dialog.become, dialog.again.isChecked())
        self.do(self.chosen, tr("The kinds of plan are changed."), become.give)

    # What it does in the drawing

    def say(self, text: str, warned: bool = True) -> None:
        self.notice.setText(text)
        self.notice_bar.setHidden(not text)
        self._mark.setVisible(warned)
        for button in (self.fit, self.leave):
            button.setVisible(bool(self._cut))

    def _step(self, changes: Iterable[Change]) -> bool:
        """Does ``changes``, one undo step; whether it could, and says why not."""
        document = self._document
        document.begin_group("PAGESETUP")
        try:
            for change in changes:
                change(document)
        except CadError as error:
            if document.in_group:
                document.cancel_group()
            self.say(str(error))
            return False
        self._tools.report(document.end_group())
        return True

    def do(self, chosen: str, said: str, *changes: Change) -> None:
        """Does them, says what came of it and shows ``chosen``."""
        before = {each.id: room_on(self._document, each) for each in self._document.layouts}
        follow = partial(follow_papers, self._tools.templates)
        if self._step((*changes, follow)):
            self._came_of(before, said)
            self._fill(chosen)

    def _came_of(self, before: dict[int, CadBounds2 | None], said: str) -> None:
        """Looks for viewports that another paper cuts (C4), or that a title
        block is over."""
        document = self._document
        self._cut, count, titled = {}, 0, False
        for now in document.layouts:
            was, room = before.get(now.id), room_on(document, now)
            if was is None or room is None or _same(was, room):
                continue
            if now.id == document.front_layout:
                self._tools.show_whole()
            cut = len(viewports_out(document, now))
            if cut:
                self._cut[now.id] = was
                count += cut
                titled = titled or room != now.printable
        if self._cut and titled:
            said = tr("Viewports over the title block or out of its frame: {count}.", count=count)
        elif self._cut:
            said = (
                tr("1 viewport is partly out of what is printed.")
                if count == 1
                else tr("{count} viewports are partly out of what is printed.", count=count)
            )
        self.say(said, warned=bool(self._cut))

    def _fit(self) -> None:
        """Moves and trims them, at the scale they have."""
        cut, self._cut = self._cut, {}
        if self._step(partial(_fit_in, layout, was) for layout, was in cut.items()):
            self._seen.forget()
            self.say(tr("The viewports fit on the paper, at the scale they had."), warned=False)
            self._show_chosen()

    def _leave(self) -> None:
        self._cut = {}
        self.say("")

    def _use(self) -> None:
        name = self.chosen
        self._give([self._sheet], name)

    def _use_everywhere(self) -> None:
        self._give([each.id for each in self._document.layouts], self.chosen)

    def _give(self, layouts: Iterable[int], name: str) -> None:
        given = list(layouts)
        if len(given) > 1:
            said = tr("Every layout uses {name}.", name=name)
        elif name:
            said = tr("{layout} uses {name}.", layout=self.sheet.name, name=name)
        else:
            said = tr("{layout} has its own settings.", layout=self.sheet.name)
        self.do(name, said, lambda d: d.use_page_setup(given, name))

    def _take(self) -> None:
        """The one double-clicked: used; the layout's own settings are to be
        changed."""
        if self.chosen:
            self._use()
        else:
            self._modify()

    def _add(self) -> None:
        name = self.chosen
        setup = find_setup(self._document, name) if name else None
        page = page_of(self.sheet if setup is None else setup, self._tools.usual)
        self._edit(PageDraft("", new_name(self._document), page, use=True), name)

    def _modify(self) -> None:
        name = self.chosen
        setup = find_setup(self._document, name) if name else None
        page = page_of(self.sheet if setup is None else setup, self._tools.usual)
        self._edit(PageDraft(name, name or None, page))

    def _edit(self, draft: PageDraft, base: str | None = None) -> None:
        """Has ``draft`` written, and keeps it; ``base`` is the one a new one
        starts as."""
        editor = PageSetupEditor(
            self._document, self.sheet, draft, self._tools, self._choose_tables, self
        )
        if base:
            editor.base.setCurrentIndex(editor.base.findData(base))
        accepted = editor.exec() == QDialog.DialogCode.Accepted
        draft = editor.draft
        if accepted and editor.picks:
            self.asked = PageAsked(self._sheet, self.chosen, draft)
            self.accept()
        elif accepted:
            # A table brought in is among them for the others too.
            self._seen.forget()
            self._keep(draft)

    def _keep(self, draft: PageDraft) -> None:
        page, layout = draft.page.core(), self._sheet
        name = draft.typed
        if name is None:
            self.do("", "", lambda d: d.change_page([layout], page))
        elif draft.name:
            old, said = draft.name, tr("{name} changed.", name=name)
            self.do(name, said, lambda d: d.put_page_setup(name, page, old))
        elif draft.use:
            said = tr("{layout} uses {name}.", layout=self.sheet.name, name=name)
            self.do(
                name,
                said,
                lambda d: d.put_page_setup(name, page),
                lambda d: d.use_page_setup([layout], name),
            )
        else:
            said = tr("{name} made.", name=name)
            self.do(name, said, lambda d: d.put_page_setup(name, page))

    def _remove(self) -> None:
        name = self.chosen
        question = [tr("Remove the page setup {name}?", name=name)]
        count = len(users(self._document, name))
        if count:
            question.append(tr("The layouts that use it keep their paper and their settings."))
        answer = QMessageBox.question(self, tr("Remove Page Setup"), " ".join(question))
        if answer == QMessageBox.StandardButton.Yes:
            self.do("", tr("{name} removed.", name=name), lambda d: d.remove_page_setup(name))

    # Those of another drawing

    def _import(self) -> None:
        path = self._choose_drawing()
        if path is not None:
            self.read(path, self._bring)

    def read(self, path: Path, then: Callable[[str, CadDocument], None]) -> None:
        """Reads the drawing ``path`` and has ``then`` take what it wants of
        it, called as it is."""
        self.say(tr("Reading {name}…", name=path.name), warned=False)
        self.setEnabled(False)

        def read() -> None:
            self._source = self._tools.read(path)

        self._reader.run(read, lambda outcome: self._read(path, outcome, then))

    def _read(self, path: Path, outcome: Outcome, then: Callable[[str, CadDocument], None]) -> None:
        if not self.isVisible():
            return
        self.setEnabled(True)
        source, self._source = self._source, None
        if source is None:
            reason = str(outcome.error)
            self.say(tr("{name} cannot be read: {reason}", name=path.name, reason=reason))
            return
        try:
            self.say("")
            then(path.name, source)
        finally:
            self._tools.let_go(source)

    def _bring(self, name: str, source: CadDocument) -> None:
        self._cut = {}
        setups = source.page_setups
        if not setups:
            self.say(tr("{name} has no page setups.", name=name))
            return
        dialog = PageImportDialog(self._document, name, setups, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        brought, changes = self._document.bring_page_setups(source, dialog.chosen)
        self._tools.report(changes)
        self.say(tr("Page setups imported: {names}.", names=", ".join(brought)), warned=False)
        self._fill(brought[-1])

    # Opening and closing it

    def resume(self, asked: PageAsked) -> None:
        """Goes on with what was being written before picking in the drawing."""
        self._sheet = asked.layout
        self._fill(asked.chosen)
        QTimer.singleShot(0, self, lambda: self._edit(asked.draft))

    def leave_for(self, asked: SheetAsked) -> None:
        """Closes to make a sheet with a template."""
        self.asked = asked
        self.accept()

    def done(self, result: int) -> None:
        self.view.close_down()
        self.templates.close_down()
        self._reader.shutdown()
        source, self._source = self._source, None
        if source is not None:
            # It closed while it was being read.
            self._tools.let_go(source)
        super().done(result)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.PaletteChange:
            self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        super().changeEvent(event)


def _fit_in(layout: int, was: CadBounds2, document: CadDocument) -> CadChangeSet:
    sheet = next(each for each in document.layouts if each.id == layout)
    return document.fit_viewports(layout, was, room_on(document, sheet))


def _same(one: CadBounds2, other: CadBounds2 | None) -> bool:
    """Whether what is printed is as large, and in the same place."""
    if other is None:
        return False
    pairs = zip((*one.min, *one.max), (*other.min, *other.max), strict=True)
    return all(abs(a - b) < 1e-6 for a, b in pairs)


__all__ = ["PageSetupsDialog"]
