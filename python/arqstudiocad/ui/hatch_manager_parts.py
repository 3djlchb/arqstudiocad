"""What the pages of the hatch manager have in common (ADR 0070 D2): the
list of groups with how many each has, and the line that says what was done,
with its way back."""

from collections.abc import Callable, Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.dialog_look import accent
from arqstudiocad.ui.pattern_texts import ALL


class GroupList(QTreeWidget):
    """The groups, each with how many there are; the first one chosen."""

    def __init__(self, titles: Iterable[tuple[str, str]], parent: QWidget) -> None:
        super().__init__(parent)
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setAccessibleName(tr("Groups"))
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        #: The row of each group.
        self.rows: dict[str, QTreeWidgetItem] = {}
        for key, text in titles:
            item = QTreeWidgetItem([text, ""])
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.addTopLevelItem(item)
            self.rows[key] = item
        self.setCurrentItem(next(iter(self.rows.values())))
        widest = self.sizeHintForColumn(0) + self.fontMetrics().horizontalAdvance("0000")
        self.setFixedWidth(max(190, widest + 20))

    def group(self) -> str:
        """The group chosen."""
        item = self.currentItem()
        return ALL if item is None else str(item.data(0, Qt.ItemDataRole.UserRole))

    def choose(self, group: str) -> None:
        self.setCurrentItem(self.rows[group])

    def count(self, groups: Iterable[str]) -> None:
        """Shows how many there are, each being of one of ``groups``."""
        found = list(groups)
        for key, item in self.rows.items():
            item.setText(1, str(len(found) if key == ALL else found.count(key)))


class NoteRow(QHBoxLayout):
    """What was done last, and a link that takes it back."""

    def __init__(self, undo: Callable[[], None], parent: QWidget) -> None:
        super().__init__()
        self.note = QLabel(parent)
        ink = QPalette(self.note.palette())
        ink.setColor(QPalette.ColorRole.WindowText, accent(parent.palette()))
        self.note.setPalette(ink)
        self.link = QLabel(f'<a href="undo">{tr("Undo")}</a>', parent)
        self.link.linkActivated.connect(lambda _to: undo())
        self.link.hide()
        self.setSpacing(12)
        self.addWidget(self.note)
        self.addWidget(self.link)
        self.addStretch(1)


class ButtonRow(QHBoxLayout):
    """A page's buttons, none of them Enter's."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__()
        self._parent = parent
        self.setSpacing(6)

    def add(self, text: str, act: Callable[[], object] | None = None) -> QPushButton:
        """A button that does ``act``."""
        made = QPushButton(text, self._parent)
        made.setAutoDefault(False)
        if act is not None:
            made.clicked.connect(lambda _on=False: act())
        self.addWidget(made)
        return made


def use_text(making: bool) -> str:
    """The button that takes what is chosen: for the hatch being made, or to
    begin one."""
    return tr("Use in the hatch") if making else tr("Hatch with this one")
