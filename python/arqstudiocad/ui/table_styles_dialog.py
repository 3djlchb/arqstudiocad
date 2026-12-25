"""The Table Style Manager (TABLESTYLE, ADR 0069 D6), as AutoCAD's: the
drawing's table styles, all or those in use, the current one marked; the
selected one's preview, drawn by the core as the drawing's tables are, and
how many tables are in it; Set Current, New…, Modify…, Rename… and Delete.
Each change goes to the drawing at once, one undo step.

It looks as its approved mockup, the canvas board "Estilos-tabla". Its gears
are in Annotate, Tables, and in Insert Table."""

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadChangeSet, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.table_styles import SAMPLE_COLUMNS, TableStyle, free_name, sample_rows
from arqstudiocad.ui.dialog_look import Choice, dialog_sheet
from arqstudiocad.ui.table_preview import StylePreview
from arqstudiocad.ui.table_style_editor import Report, TableStyleEditor, ask_name

ALL, USED = range(2)
#: The style every drawing has: never renamed or deleted.
STANDARD = "Standard"
#: The current style's mark in the list, and the others' room for it.
MARK, NO_MARK = "▸ ", "   "
PREVIEW = QSize(300, 330)


class TableStylesDialog(QDialog):
    """Manages ``document``'s table styles; each change goes to ``report`` at
    once, as one undo step."""

    def __init__(
        self, document: CadDocument, report: Report, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("table_styles_dialog")
        self._document = document
        self._report = report
        #: How many tables are in each style, as last read.
        self._uses: dict[str, int] = {}
        self.setWindowTitle(tr("Table Style Manager"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))

        self._current = QLabel(self)
        self.list = QListWidget(self)
        self.list.setObjectName("table_styles_list")
        self.list.setAccessibleName(tr("Styles:").rstrip(":"))
        self.filter = Choice("table_styles.filter", self)
        self.filter.addItem(tr("All styles"), ALL)
        self.filter.addItem(tr("Styles in use"), USED)
        show = QLabel(tr("List:"), self)
        show.setBuddy(self.filter)
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(QLabel(tr("Styles:"), self))
        left.addWidget(self.list, 1)
        left.addWidget(show)
        left.addWidget(self.filter)

        self.preview_title = QLabel(self)
        self.preview = StylePreview(PREVIEW, self)
        self.usage = QLabel(self)
        middle = QVBoxLayout()
        middle.setSpacing(6)
        middle.addWidget(self.preview_title)
        middle.addWidget(self.preview)
        middle.addWidget(self.usage)
        middle.addStretch(1)

        self.set_current_button = QPushButton(tr("Set Current"), self)
        self.new_button = QPushButton(tr("New…"), self)
        self.modify_button = QPushButton(tr("Modify…"), self)
        self.rename_button = QPushButton(tr("Rename…"), self)
        self.delete_button = QPushButton(tr("Delete"), self)
        self.close_button = QPushButton(tr("Close"), self)
        self.why = QLabel(self)
        self.why.setWordWrap(True)
        self.why.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.why.setAlignment(Qt.AlignmentFlag.AlignTop)
        right = QVBoxLayout()
        right.setSpacing(6)
        right.addSpacing(self.fontMetrics().height() + 6)
        runs: tuple[tuple[QPushButton, Callable[[], object]], ...] = (
            (self.set_current_button, self.make_current),
            (self.new_button, self.new_style),
            (self.modify_button, self.modify_selected),
            (self.rename_button, self.rename_selected),
            (self.delete_button, self.delete_selected),
        )
        for button, run in runs:
            button.setAutoDefault(False)
            button.clicked.connect(run)
            right.addWidget(button)
        right.addWidget(self.why)
        right.addStretch(1)
        right.addWidget(self.close_button)
        self.close_button.clicked.connect(self.accept)

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addLayout(left, 1)
        body.addLayout(middle)
        body.addLayout(right)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(12)
        layout.addWidget(self._current)
        layout.addLayout(body, 1)
        self.list.setMinimumWidth(180)
        # What says why Delete is off keeps its two lines when it is on.
        width = max(button.sizeHint().width() for button, _run in runs)
        self.why.setFixedWidth(max(width, 130))
        self.why.setMinimumHeight(3 * self.fontMetrics().lineSpacing())

        self.list.currentItemChanged.connect(self._picked)
        self.list.itemDoubleClicked.connect(lambda _item: self.modify_selected())
        self.filter.activated.connect(lambda _index: self.refresh(self.selected()))
        QShortcut(QKeySequence(Qt.Key.Key_F2), self.list, self.rename_selected)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self.list, self.delete_selected)
        self.refresh(document.current_table_style())

    # The list.

    def refresh(self, selected: str | None = None) -> None:
        """Lists the styles the filter shows, ``selected`` chosen (or the
        first)."""
        current = self._document.current_table_style()
        self._uses = dict(self._document.table_style_summaries())
        names = list(self._uses)
        if self.filter.currentData() == USED:
            names = [name for name in names if name == current or self._uses[name]]
        self.list.blockSignals(True)
        self.list.clear()
        for name in names:
            item = QListWidgetItem((MARK if name == current else NO_MARK) + name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.list.addItem(item)
        self.list.blockSignals(False)
        wanted = (selected or "").casefold()
        rows = [at for at, name in enumerate(names) if name.casefold() == wanted]
        self.list.setCurrentRow(rows[0] if rows else 0 if names else -1)
        self._current.setText(tr("Current table style: {name}", name=current))
        self._picked()

    def names(self) -> list[str]:
        """The styles listed, in order."""
        items = (self.list.item(at) for at in range(self.list.count()))
        return [str(item.data(Qt.ItemDataRole.UserRole)) for item in items]

    def selected(self) -> str | None:
        """The style selected in the list."""
        item = self.list.currentItem()
        return None if item is None else str(item.data(Qt.ItemDataRole.UserRole))

    def select(self, name: str) -> None:
        """Selects style ``name``, as a click on it."""
        self.list.setCurrentRow(self.names().index(name))

    def _picked(self, *_args: object) -> None:
        """Shows the selected style's preview and use, and what may be done
        with it."""
        name = self.selected()
        self.preview_title.setText(tr("Preview of: {name}", name=name or ""))
        for button in (
            self.set_current_button,
            self.modify_button,
            self.rename_button,
            self.delete_button,
        ):
            button.setEnabled(name is not None)
        if name is None:
            return
        try:
            settings = self._document.table_style_settings(name)
            sample = self._document.table_style_sample(name, SAMPLE_COLUMNS, sample_rows(settings))
            self.preview.show_style(sample)
        except CadError as error:
            self._warn(error)
        uses = self._uses[name]
        self.usage.setText(
            tr("No table is in it.")
            if not uses
            else tr("1 table of the drawing is in it.")
            if uses == 1
            else tr("{count} tables of the drawing are in it.", count=uses)
        )
        why = self.why_not(name)
        self.set_current_button.setEnabled(name != self._document.current_table_style())
        self.rename_button.setEnabled(name.casefold() != STANDARD.casefold())
        self.delete_button.setEnabled(not why)
        self.why.setText(why)

    def why_not(self, name: str) -> str:
        """Why style ``name`` cannot be deleted; empty when it can."""
        if name.casefold() == STANDARD.casefold():
            return tr("{name} is not deleted.", name=name)
        if self._uses[name]:
            return tr("It is in use: it cannot be deleted.")
        if name == self._document.current_table_style():
            return tr("It is the current one: it cannot be deleted.")
        return ""

    # Its actions.

    def _warn(self, error: Exception) -> None:
        QMessageBox.warning(self, tr("Table Style Manager"), str(error))

    def confirm(self, question: str) -> bool:
        """Asks ``question``; replaced in tests."""
        answer = QMessageBox.question(self, tr("Table Style Manager"), question)
        return answer == QMessageBox.StandardButton.Yes

    def ask(
        self,
        title: str,
        name: str,
        taken: list[str],
        likes: list[str] | None = None,
        like: str = "",
    ) -> tuple[str, str] | None:
        """:func:`ask_name`; replaced in tests."""
        return ask_name(title, name, taken, likes, like, self)

    def edit_style(
        self, title: str, name: str, settings: TableStyle, uses: int
    ) -> TableStyle | None:
        """The style as set in its window, from ``settings``, those of style
        ``name``, which ``uses`` tables are in; None if it was cancelled.
        Replaced in tests."""
        editor = TableStyleEditor(self._document, name, settings, title, self._report, uses, self)
        return editor.values() if editor.exec() == QDialog.DialogCode.Accepted else None

    def _do(self, change: Callable[[], CadChangeSet], then: str | None) -> bool:
        """Makes ``change`` and selects style ``then``; False if it was
        refused, which it says."""
        try:
            self._report(change())
        except CadError as error:
            self._warn(error)
            self.refresh(self.selected())
            return False
        self.refresh(then)
        return True

    def make_current(self) -> None:
        """Makes the selected style current: new tables take it."""
        name = self.selected()
        if name is not None:
            self._do(lambda: self._document.set_current_table_style(name), name)

    def new_style(self) -> None:
        """A new style, the one chosen to start with as changed in its
        window, named as typed: made on its OK; its Cancel leaves none."""
        names = list(self._uses)
        like = self.selected() or self._document.current_table_style()
        name = free_name(tr("Copy of {name}", name=like), names)
        chosen = self.ask(tr("Create New Table Style"), name, names, names, like)
        if chosen is None:
            return
        name, like = chosen
        settings = self._document.table_style_settings(like)
        made = self.edit_style(tr("New Table Style: {name}", name=name), like, settings, 0)
        if made is None:
            self.refresh(self.selected())
            return
        # It is in use by none yet.
        self.filter.setCurrentIndex(self.filter.findData(ALL))
        self._do(lambda: self._document.create_table_style(name, like, made), name)

    def modify_selected(self) -> None:
        """Changes the selected style in its window; on its OK it is set, and
        every table in it made again, in one undo step."""
        name = self.selected()
        if name is None:
            return
        settings = self._document.table_style_settings(name)
        title = tr("Modify Table Style: {name}", name=name)
        made = self.edit_style(title, name, settings, self._uses[name])
        if made is None or made == settings:
            self.refresh(name)
            return
        self._do(lambda: self._document.change_table_style(name, made), name)

    def rename_selected(self) -> None:
        """Renames the selected style, as typed; its tables follow."""
        name = self.selected()
        if name is None or not self.rename_button.isEnabled():
            return
        others = [each for each in self._uses if each != name]
        chosen = self.ask(tr("Rename Table Style"), name, others)
        if chosen is not None and chosen[0] != name:
            new = chosen[0]
            self._do(lambda: self._document.rename_table_style(name, new), new)

    def delete_selected(self) -> None:
        """Deletes the selected style, after asking."""
        name = self.selected()
        if name is None or not self.delete_button.isEnabled():
            return
        if self.confirm(tr("Delete style {name}?", name=name)):
            current = self._document.current_table_style()
            self._do(lambda: self._document.delete_table_style(name), current)


__all__ = ["TableStylesDialog"]
