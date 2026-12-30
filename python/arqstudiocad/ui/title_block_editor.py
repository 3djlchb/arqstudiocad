"""The window that writes a title block (ADR 0074 D13): its lines, its texts
and its data, on a paper of its size. What is chosen has its measures beside
it. The title block is kept when it is accepted."""

from collections.abc import Sequence

from PySide6.QtCore import QEvent
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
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

from arqstudiocad.core import CadDocument, CadEntityInfo, CadError, CadLine
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import page_text
from arqstudiocad.page_setups import PageTools, page_of, tools_apart
from arqstudiocad.sheet_templates import SheetTemplate
from arqstudiocad.title_blocks import DATA, FRAME, LINES, TEXTS, own_titles, said_of
from arqstudiocad.title_draft import Point, TitleDraft
from arqstudiocad.title_placing import read
from arqstudiocad.ui.dialog_look import Choice, Fieldset, NumberField, align, dialog_sheet, row_of
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.page_view import PageView
from arqstudiocad.ui.plot_side import AROUND, PlotSide, line_across
from arqstudiocad.ui.title_view import TitleView, Tool

#: The window as it opens, in pixels.
SIZE = (1000, 600)
#: How wide a number is.
NUMBER = 84


def tool_names() -> dict[Tool, str]:
    """What each does, by its name."""
    return {
        Tool.CHOOSE: tr("Select"),
        Tool.LINE: tr("Line"),
        Tool.RECTANGLE: tr("Rectangle"),
        Tool.TEXT: tr("Text"),
        Tool.DATUM: tr("Data"),
    }


def thickness_names() -> list[str]:
    """How thick a line may be."""
    return [tr("Thin"), tr("Thick")]


def text_kinds() -> list[str]:
    """What a text may be."""
    return [tr("Fixed text"), tr("Data written on each sheet")]


class TitleBlockEditor(QDialog):
    """``now`` changed or, without one, a new title block called ``name`` that
    starts as ``start``, one of ``titles``, a block of ``document`` or nothing.
    ``used`` are the sheets and templates that have it. :attr:`made` is the one
    kept."""

    def __init__(
        self,
        document: CadDocument,
        tools: PageTools,
        titles: Sequence[SheetTemplate],
        name: str,
        now: SheetTemplate | None = None,
        start: SheetTemplate | None = None,
        used: Sequence[str] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("title_block_editor")
        self.setWindowTitle(
            tr("New Title Block")
            if now is None
            else tr("Modify Title Block: {name}", name=now.name)
        )
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document, self._tools, self._now = document, tools, now
        self._titles = own_titles(tools.templates)
        self.made: SheetTemplate | None = None
        self._draft: TitleDraft | None = None
        self._failed, self._over = "", False
        self.side = PlotSide(tools.styles.look, {}, self, TitleView)
        view = self.side.view
        assert isinstance(view, TitleView)
        self.view = view
        self.name = QLineEdit(name, self)
        self.name.setMaxLength(255)
        self.name.textEdited.connect(lambda _text: self._say())
        #: What it starts as.
        self.base = Choice("title.base", self)
        self.base.addItem(tr("Nothing"), None)
        for each in titles:
            self.base.addItem(each.name, each)
        for block in _blocks_of(document):
            self.base.addItem(tr("Block {name}", name=block), block)
        self.base.activated.connect(lambda index: self._start(self.base.itemData(index)))
        self.wide, self.high = self._number(self._change_size), self._number(self._change_size)
        self.corner, self.strip = (
            QRadioButton(tr("In the corner"), self),
            QRadioButton(tr("Along the foot, as wide as the frame"), self),
        )
        self._places = QButtonGroup(self)
        for place in (self.corner, self.strip):
            self._places.addButton(place)
            place.clicked.connect(lambda _on: self._change_place())
        #: Who has it.
        self.used = QLabel(self)
        self.used.setWordWrap(True)
        self.used.setText(
            tr("Used by: {names}.", names=", ".join(used)) if used else tr("Nothing uses it yet.")
        )
        # What is chosen.
        self.kind = Choice("title.text", self)
        self.kind.addItems(text_kinds())
        self.kind.activated.connect(self._change_kind)
        self.content = QLineEdit(self)
        self.content.editingFinished.connect(self._change_content)
        self.letters = self._number(self._change_letters)
        self.at_x, self.at_y = (
            self._number(self._change_place_of),
            self._number(self._change_place_of),
        )
        self.to_x, self.to_y = self._number(self._change_line), self._number(self._change_line)
        self.from_x = self._number(self._change_line)
        self.from_y = self._number(self._change_line)
        self.thick = Choice("title.line", self)
        self.thick.addItems(thickness_names())
        self.thick.activated.connect(self._change_thickness)
        self._build()
        align(self)
        for field in self._numbers:
            field.setFixedWidth(NUMBER)
        view.chose.connect(self._show_chosen)
        view.drew.connect(self._refresh)
        view.tooled.connect(self._show_tool)
        view.asked_text.connect(self._add_text)
        QShortcut(QKeySequence.StandardKey.Undo, self, self._undo)
        self._start(start if now is None else now)
        self.base.setCurrentIndex(row_of(self.base, start))
        self.name.setFocus()
        self.name.selectAll()

    def _number(self, write: object) -> NumberField:
        field = NumberField(parent=self)
        field.editingFinished.connect(write)
        field.lineEdit().textEdited.connect(lambda _text, field=field: self._stepped(field))
        self._numbers = [*getattr(self, "_numbers", ()), field]
        return field

    def _stepped(self, field: NumberField) -> None:
        """A step of its arrows is written at once; what is typed, when it is
        left."""
        if not field.lineEdit().isModified():
            field.editingFinished.emit()

    def _build(self) -> None:
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(AROUND, 8, AROUND, 4)
        bar.setSpacing(6)
        self.tools: dict[Tool, QPushButton] = {}
        group = QButtonGroup(self)
        for tool, name in tool_names().items():
            button = QPushButton(name, self)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _on=False, tool=tool: self._take(tool))
            group.addButton(button)
            self.tools[tool] = button
            bar.addWidget(button)
        bar.addSpacing(16)
        self.undo = QPushButton(tr("Undo"), self)
        self.undo.clicked.connect(self._undo)
        self.remove = QPushButton(tr("Delete"), self)
        self.remove.clicked.connect(self.view.remove)
        for button in (self.undo, self.remove):
            button.setAutoDefault(False)
            bar.addWidget(button)
        bar.addStretch(1)
        rows.addLayout(bar)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.side, 1)
        column = QVBoxLayout()
        column.setContentsMargins(AROUND, 4, AROUND, 4)
        whole = Fieldset(tr("Title block"), self)
        whole.field(tr("Name"), self.name)
        self.name.setMinimumWidth(200)
        if self._now is None:
            whole.field(tr("Starts as"), self.base)
        self.base.setVisible(self._now is None)
        whole.field(tr("Width"), self.wide, QLabel("mm", self))
        whole.field(tr("Height"), self.high, QLabel("mm", self))
        whole.add(self.corner)
        whole.add(self.strip)
        whole.add(self.used)
        self.text = Fieldset(tr("Text"), self)
        self.text.field(tr("Is"), self.kind)
        self.text.field(tr("Says"), self.content)
        self.content.setMinimumWidth(200)
        self.text.field(tr("Letters"), self.letters, QLabel("mm", self))
        self.text.field(tr("From the left"), self.at_x, QLabel("mm", self))
        self.text.field(tr("From the foot"), self.at_y, QLabel("mm", self))
        self.line = Fieldset(tr("Line"), self)
        self.line.field(tr("Start"), self.from_x, self.from_y)
        self.line.field(tr("End"), self.to_x, self.to_y)
        self.line.field(tr("It is"), self.thick)
        for each in (whole, self.text, self.line):
            column.addWidget(each)
        column.addStretch(1)
        body.addLayout(column)
        rows.addLayout(body, 1)
        rows.addWidget(line_across(self))
        foot = QHBoxLayout()
        foot.setContentsMargins(12, 11, 12, 11)
        #: What to do next, or why it cannot be kept.
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        foot.addWidget(self.said, 1)
        self.ok = QPushButton(tr("Save Title Block"), self)
        # Enter writes what is typed in a field; it does not close the window.
        self.ok.setAutoDefault(False)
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
    def draft(self) -> TitleDraft:
        assert self._draft is not None
        return self._draft

    def _start(self, start: SheetTemplate | str | None) -> None:
        """Starts again as ``start``."""
        app = self._tools.templates.app
        name = self.name.text().strip() or tr("Title block")
        try:
            if isinstance(start, SheetTemplate):
                with read(app, start) as title:
                    draft = TitleDraft(app, name, title)
            else:
                draft = TitleDraft(app, name, start, self._document)
            self._failed = ""
        except (CadError, ValueError) as error:
            self._failed = str(error)
            if self._draft is not None:
                self._say()
                return
            draft = TitleDraft(app, name)
        if self._draft is not None:
            self._draft.close()
        self._draft = draft
        draft.began(self.name.text().strip())
        self._own = tools_apart(self._tools, draft.document, draft.sheet)
        self._page = PageView(self.view, draft.document, self._own)
        self.view.show_draft(draft)
        self.view.set_tool(Tool.CHOOSE)
        self._refresh()

    def _refresh(self) -> None:
        """Shows it as it is now."""
        draft = self.draft
        self.view.follow()
        self._page.forget()
        self._page.show(draft.sheet.id, page_of(draft.sheet, self._tools.usual))
        self.view.marked = None
        for field, side in zip((self.wide, self.high), draft.size, strict=True):
            _write(field, side)
        (self.strip if draft.strip else self.corner).setChecked(True)
        self.undo.setEnabled(draft.can_undo)
        self._show_chosen()

    def _show_chosen(self) -> None:
        part = self._part
        self.remove.setEnabled(part is not None)
        text = None if part is None else part.text
        line = None if part is None or not isinstance(part.geometry, CadLine) else part.geometry
        self.text.setHidden(text is None)
        self.line.setHidden(line is None)
        if part is not None and text is not None:
            self.kind.setCurrentIndex(int(self.draft.is_datum(part)))
            self.content.setText(text.content)
            _write(self.letters, text.height)
            _write(self.at_x, text.anchor[0])
            _write(self.at_y, text.anchor[1])
        if part is not None and line is not None:
            ends = (*line.start, *line.end)
            for field, at in zip(self._ends, ends, strict=True):
                _write(field, at)
            self.thick.setCurrentIndex(int(part.layer == FRAME))
        self._say()

    @property
    def _ends(self) -> tuple[NumberField, ...]:
        return self.from_x, self.from_y, self.to_x, self.to_y

    @property
    def _part(self) -> CadEntityInfo | None:
        chosen = self.view.chosen
        return None if chosen is None else self.draft.part(chosen)

    def _show_tool(self) -> None:
        self.tools[self.view.tool].setChecked(True)
        self._say()

    def _say(self) -> None:
        if self._draft is None:
            return
        problem = self._titles.name_problem(
            self.name.text(), "" if self._now is None else self._now.name
        )
        self.said.setText(self._failed or problem or self._next())
        self.ok.setEnabled(not problem)
        self.side.say(page_text(self.draft.size), "")

    def _next(self) -> str:
        """What the mouse does now."""
        started = self.view.started
        match self.view.tool:
            case Tool.LINE:
                return tr("Next point; Esc ends the line.") if started else tr("First point.")
            case Tool.RECTANGLE:
                return tr("Opposite corner.") if started else tr("First corner.")
            case Tool.TEXT:
                return tr("Where the text starts.")
            case Tool.DATUM:
                return tr("Where the data starts: it is written on each sheet.")
            case _ if self._part is not None:
                return tr("Drag it, change it at the right, or press Delete.")
            case _:
                return tr("Choose a line, a text or a piece of data.")

    # What is changed

    def _take(self, tool: Tool) -> None:
        if tool is not Tool.CHOOSE:
            self.view.choose(None)
        self.view.set_tool(tool)
        self.view.setFocus()

    def _do(self, does: object) -> None:
        """Does it, and says why not when it cannot."""
        assert callable(does)
        try:
            does()
        except (CadError, ValueError) as error:
            self._failed = str(error)
        else:
            self._failed = ""
        self._refresh()

    def _undo(self) -> None:
        self._do(self.draft.undo)

    def _change_size(self) -> None:
        size = _read(self.wide), _read(self.high)
        if size[0] is None or size[1] is None:
            self._refresh()
        elif not _same(self.draft.size, (size[0], size[1])):
            asked = size[0], size[1]
            self._do(lambda: self.draft.set_size(asked))

    def _change_place(self) -> None:
        self._do(lambda: self.draft.set_strip(self.strip.isChecked()))

    def _add_text(self, at: Point) -> None:
        datum = self.view.tool is Tool.DATUM
        content = tr("Data") if datum else tr("Text")
        made = self.draft.add_text(content, at, datum)
        self.view.set_tool(Tool.CHOOSE)
        self._refresh()
        self.view.choose(made)
        self.content.setFocus()
        self.content.selectAll()

    def _change_kind(self, index: int) -> None:
        part = self._part
        if part is not None:
            self._do(lambda: self.draft.set_layer(part.id, DATA if index else TEXTS))

    def _change_content(self) -> None:
        part, content = self._part, self.content.text().strip()
        if part is None or part.text is None or content == part.text.content:
            return
        if not content:
            self._refresh()
            return
        self._do(lambda: self.draft.document.set_text([part.id], content=content))

    def _change_letters(self) -> None:
        part, high = self._part, _read(self.letters)
        if part is None or part.text is None or high is None or high == part.text.height:
            return
        self._do(lambda: self.draft.document.set_text([part.id], height=high))

    def _change_place_of(self) -> None:
        part, x, y = self._part, _read(self.at_x), _read(self.at_y)
        if part is None or part.text is None or x is None or y is None:
            return
        at = part.text.anchor
        if not _same(at, (x, y)):
            self._do(lambda: self.draft.move(part.id, (x - at[0], y - at[1])))

    def _change_line(self) -> None:
        part, ends = self._part, [_read(field) for field in self._ends]
        if part is None or not isinstance(part.geometry, CadLine):
            return
        now = (*part.geometry.start, *part.geometry.end)
        x0, y0, x1, y1 = (was if end is None else end for end, was in zip(ends, now, strict=True))
        if not _same(now, (x0, y0, x1, y1)):
            self._do(lambda: self.draft.set_line(part.id, (x0, y0), (x1, y1)))

    def _change_thickness(self, index: int) -> None:
        part = self._part
        if part is not None:
            self._do(lambda: self.draft.set_layer(part.id, FRAME if index else LINES))

    # Closing it

    def accept(self) -> None:
        """Keeps it; it stays open when it cannot be."""
        name = self.name.text().strip()
        now = "" if self._now is None else self._now.name
        try:
            self.made = self.draft.save(self._titles, name, now)
        except (CadError, OSError) as error:
            self._failed = tr("It could not be kept: {reason}", reason=error)
            self._say()
            return
        super().accept()

    def reject(self) -> None:
        """Asks first when something of it would be lost."""
        if self.draft.changed(self.name.text().strip()):
            question = tr("Close without saving the title block?")
            answer = QMessageBox.question(self, self.windowTitle(), question)
            if answer != QMessageBox.StandardButton.Yes:
                return
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt API)
        event.ignore()
        self.reject()

    def done(self, result: int) -> None:
        if not self._over:
            self._over = True
            for field in (*self._numbers, self.content):
                field.blockSignals(True)  # what is half typed is not written
            self.side.view.close_down()
            self.draft.close()
        super().done(result)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.PaletteChange:
            self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        super().changeEvent(event)


def _blocks_of(document: CadDocument) -> list[str]:
    """The blocks of ``document`` that may be a title block: none of those the
    sheets have already."""
    ours = set[str]()
    for each in document.layouts:
        said = said_of(document, each.id)
        if said is not None:
            ours.update((said.block, said.frame))
    return [each for each in document.block_names if each not in ours]


def _write(field: NumberField, value: float) -> None:
    field.lineEdit().setText(format_number(round(value, 3)))
    field.lineEdit().setModified(False)


def _read(field: NumberField) -> float | None:
    return parse_number(field.lineEdit().text())


def _same(one: Sequence[float], other: Sequence[float]) -> bool:
    return all(abs(a - b) < 1e-6 for a, b in zip(one, other, strict=True))


__all__ = ["TitleBlockEditor", "text_kinds", "thickness_names", "tool_names"]
