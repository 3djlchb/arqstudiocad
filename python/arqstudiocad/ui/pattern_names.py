"""The name and the description of a hatch pattern of the user's, as every
dialog that makes or changes one asks for them (ADR 0070 D2)."""

from collections.abc import Iterable

from PySide6.QtCore import Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from arqstudiocad.hatch_patterns import LONGEST_NAME, usable_name
from arqstudiocad.i18n import tr
from arqstudiocad.ui.dialog_look import accent


def name_error(name: str, taken: Iterable[str]) -> str:
    """Why ``name`` cannot be a new pattern's, or nothing; it and those
    ``taken`` in capitals."""
    if not name:
        return tr("Type a name.")
    if not usable_name(name):
        return tr("Up to {count} letters without accents, numbers, - and _.", count=LONGEST_NAME)
    if name in taken:
        return tr("Another pattern has this name.")
    return ""


def error_label(parent: QWidget) -> QLabel:
    """A line that says what is wrong, in the accent's colour."""
    label = QLabel(parent)
    ink = QPalette(label.palette())
    ink.setColor(QPalette.ColorRole.WindowText, accent(parent.palette()))
    label.setPalette(ink)
    return label


class NameFields(QWidget):
    """Name and Description side by side, and under them what is wrong with
    the name."""

    changed = Signal()

    def __init__(
        self, name: str, description: str, taken: Iterable[str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._taken = {other.upper() for other in taken}
        self.name, self.description = QLineEdit(name, self), QLineEdit(description, self)
        self.error = error_label(self)
        row = QHBoxLayout()
        row.setSpacing(8)
        for text, field, stretch in (
            (tr("Name:"), self.name, 2),
            (tr("Description:"), self.description, 3),
        ):
            label = QLabel(text, self)
            label.setBuddy(field)
            row.addWidget(label)
            row.addWidget(field, stretch)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(row)
        column.addWidget(self.error)
        self.name.textChanged.connect(lambda _text: self._check())
        self._check()

    def _check(self) -> None:
        self.error.setText(name_error(self.values()[0], self._taken))
        self.changed.emit()

    def good(self) -> bool:
        """Whether the name can be given."""
        return not self.error.text()

    def values(self) -> tuple[str, str]:
        """The name, in capitals as every pattern's, and what it is."""
        return self.name.text().strip().upper(), self.description.text().strip()
