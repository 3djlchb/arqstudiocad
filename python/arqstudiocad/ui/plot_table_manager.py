"""The window that keeps the plot style tables (ADR 0074 D3, vote T4): those
there are and those a drawing names and are missing; making, changing, naming
and removing them, and giving one to the sheet or to every layout."""

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QFile, Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.plot_table_tools import TableTools, layouts_text, missing_tables, users_of
from arqstudiocad.ui.dialog_look import accent, dialog_sheet
from arqstudiocad.ui.plot_fields import bring_tables
from arqstudiocad.ui.plot_table_dialogs import NameDialog, NewTableDialog, run

#: The window as it opens, in pixels.
SIZE = (660, 430)
#: Its columns: the one in use, the name, whose it is and who names it.
MARK, NAME, WHOSE, USERS = range(4)


def move_to_bin(path: Path) -> bool:
    """Takes ``path`` away, where it can be brought back from."""
    moved, _where = QFile.moveToTrash(str(path))
    return moved


class TableManager(QDialog):
    """``now`` is the table of the sheet. Once closed, :attr:`edits` is the
    table to edit and :attr:`uses` the one for the sheet, if any."""

    def __init__(
        self,
        tools: TableTools,
        now: str,
        choose_files: Callable[[], list[Path]],
        shown: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("plot_table_manager")
        self.setWindowTitle(tr("Plot Style Tables"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._tools, self._tables = tools, tools.tables
        self._choose_files = choose_files
        self.now = now
        self.edits: str | None = None
        self.uses: str | None = None
        rows = QVBoxLayout(self)
        rows.setSpacing(8)
        body = QHBoxLayout()
        self.list = QTreeWidget(self)
        self.list.setAccessibleName(tr("Plot style tables"))
        self.list.setRootIsDecorated(False)
        self.list.setHeaderLabels(["", tr("Table"), tr("From"), tr("Layouts")])
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(20)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(NAME, QHeaderView.ResizeMode.Stretch)
        body.addWidget(self.list, 1)
        side = QVBoxLayout()
        side.setSpacing(6)
        self.new = self._button(tr("New table…"), self._new)
        self.edit = self._button(tr("Edit…"), self._edit)
        self.copy = self._button(tr("Duplicate…"), lambda: self._new(self.chosen))
        self.rename = self._button(tr("Rename…"), self._rename)
        self.remove = self._button(tr("Delete…"), self._remove)
        self.bring = self._button(tr("Bring in…"), self._bring)
        for button in (self.new, self.edit, self.copy, self.rename, self.remove, self.bring):
            side.addWidget(button)
        side.addStretch(1)
        body.addLayout(side)
        rows.addLayout(body, 1)
        #: What the one chosen is, or what was done.
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        self.said.setMinimumHeight(2 * self.said.fontMetrics().height())
        rows.addWidget(self.said)
        last = QHBoxLayout()
        last.addStretch(1)
        self.use = self._button(tr("Use on this layout"), self._use)
        self.everywhere = self._button(tr("Use in every layout"), self._use_everywhere)
        self.everywhere.setVisible(tools.use_everywhere is not None)
        self.close_button = self._button(tr("Close"), self.reject)
        self.close_button.setDefault(True)
        for button in (self.use, self.everywhere, self.close_button):
            last.addWidget(button)
        rows.addLayout(last)
        self.list.currentItemChanged.connect(lambda _now, _before: self._follow())
        self.list.itemDoubleClicked.connect(lambda _item, _column: self._edit())
        self.fill(shown or now)
        self.resize(*SIZE)
        self.list.setFocus()

    def _button(self, text: str, does: Callable[[], object]) -> QPushButton:
        button = QPushButton(text, self)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: does())
        return button

    # What there is

    @property
    def chosen(self) -> str:
        """The table chosen, empty when none is."""
        item = self.list.currentItem()
        return "" if item is None else item.text(NAME)

    def fill(self, chosen: str) -> None:
        """Lists the tables, ``chosen`` in front of the others."""
        self.list.blockSignals(True)
        self.list.clear()
        document = self._tools.document
        names = [*self._tables.names(), *missing_tables(document, self._tables)]
        for name in names:
            whose = {
                "ours": tr("The application's"),
                "own": tr("Yours"),
                "nobodys": tr("Missing"),
            }[self._tables.whose(name)]
            count = len(users_of(document, name))
            mark = "✓" if name.casefold() == self.now.casefold() else ""
            item = QTreeWidgetItem([mark, name, whose, layouts_text(count) if count else ""])
            item.setTextAlignment(
                USERS, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            item.setForeground(MARK, accent(self.palette()))
            if self._tables.whose(name) == "nobodys":
                item.setForeground(WHOSE, accent(self.palette()))
            self.list.addTopLevelItem(item)
            if name.casefold() == chosen.casefold() or self.list.currentItem() is None:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self._follow()

    def _follow(self) -> None:
        """What may be done with the one chosen, and what it is."""
        name = self.chosen
        whose, found = self._tables.whose(name), self._tables.find(name)
        for button in (self.edit, self.copy, self.everywhere):
            button.setEnabled(found is not None)
        own = whose == "own"
        self.rename.setEnabled(own)
        self.remove.setEnabled(own)
        same = name.casefold() == self.now.casefold()
        self.use.setEnabled(found is not None and not same and self._tools.layout is not None)
        users = users_of(self._tools.document, name)
        if found is None and own:
            text = tr("Its file cannot be read: it is damaged, or is not a table.")
        elif found is None:
            text = tr("The drawing names it, but its file is not here. Bring it in.")
        elif whose == "ours":
            text = tr("It comes with the application and is never changed: edited, it is yours.")
        else:
            text = found.description or (
                tr("Used by {names}.", names=", ".join(users))
                if users
                else tr("No layout of this drawing uses it.")
            )
        self.said.setText(text)

    # What its buttons do

    def _new(self, copied: str = "") -> None:
        asked = NewTableDialog(self._tables, copied, self.now, self)

        def make() -> None:
            if not self._try(asked.name, lambda: self._tables.save(asked.name, asked.table)):
                return
            self._tools.tables_changed()
            if asked.edits.isChecked():
                self.edits = asked.name
                self.accept()
            else:
                self.fill(asked.name)

        run(asked, make)

    def _edit(self) -> None:
        if self._tables.find(self.chosen) is not None:
            self.edits = self.chosen
            self.accept()

    def _rename(self) -> None:
        name = self.chosen
        asked = NameDialog(
            tr("Rename Plot Style Table"),
            tr("OK"),
            self._tables,
            name,
            name,
            tr(
                "The layouts of this drawing go on using it. Other drawings will look for the "
                "name it had."
            ),
            self,
        )

        def change() -> None:
            new = asked.name
            if new == name or not self._try(name, lambda: self._tables.rename(name, new)):
                return
            if self.now.casefold() == name.casefold():
                self.now = new
            self._tools.renamed(name, new)
            self._tools.tables_changed()
            self.fill(new)

        run(asked, change)

    def _remove(self) -> None:
        name = self.chosen
        users = users_of(self._tools.document, name)
        text = tr("Move {name} to the recycle bin?", name=name)
        if users:
            text += " " + tr(
                "These layouts use it, and will come out in the drawing's own colors: {names}.",
                names=", ".join(users),
            )
        answer = QMessageBox.question(self, tr("Delete Plot Style Table"), text)
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self._try(name, lambda: self._tables.remove(name, move_to_bin)):
            self._tools.tables_changed()
            self.fill(self.now)

    def _bring(self) -> None:
        files: Sequence[Path] = self._choose_files()
        if not files:
            return
        first, said = bring_tables(files, self._tables, self)
        self._tools.tables_changed()
        self.fill(first or self.chosen)
        if said:
            self.said.setText(said)

    def _use(self) -> None:
        self.uses = self.chosen
        self.accept()

    def _use_everywhere(self) -> None:
        if self._tools.use_everywhere is None:
            return
        name = self.chosen
        said = self._tools.use_everywhere(name)
        self.now = name
        self.fill(name)
        self.said.setText(said)

    def _try(self, name: str, does: Callable[[], None]) -> bool:
        """Does it to the file of ``name``, and tells why it could not."""
        try:
            does()
        except OSError as error:
            QMessageBox.warning(
                self,
                tr("Plot Style Table"),
                tr("{name} could not be changed. {reason}", name=name, reason=str(error)),
            )
            self.fill(name)
            return False
        return True


__all__ = ["TableManager", "move_to_bin"]
