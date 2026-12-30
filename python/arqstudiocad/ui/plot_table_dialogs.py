"""The small windows about plot style tables (ADR 0074 D3): a new one, what
one is called, and the widths it offers."""

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadPlotStyles
from arqstudiocad.i18n import tr
from arqstudiocad.plot_style_editing import WIDEST
from arqstudiocad.plot_styles import SUFFIX, PlotStyleLibrary, stem_of
from arqstudiocad.ui.dialog_look import Check, Choice, dialog_sheet
from arqstudiocad.ui.number_format import parse_number
from arqstudiocad.ui.plot_table_list import width_text

#: Millimeters in an inch.
INCH = 25.4


class Asked(QDialog):
    """A window of this look with OK, as called, and Cancel, which
    :meth:`finish` puts under what it asks."""

    def __init__(self, title: str, accept: str, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self.body = QVBoxLayout(self)
        self.body.setSpacing(8)
        self.ok = QPushButton(accept, self)
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        self.cancel = QPushButton(tr("Cancel"), self)
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)

    def finish(self) -> None:
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.ok)
        row.addWidget(self.cancel)
        self.body.addLayout(row)


class _Named(Asked):
    """One that asks what a table is called; ``now`` is that already."""

    def __init__(
        self,
        title: str,
        accept: str,
        tables: PlotStyleLibrary,
        suggested: str,
        now: str = "",
        note: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(title, accept, parent)
        self._tables, self._now, self._note = tables, now, note
        row = QHBoxLayout()
        label = QLabel(tr("Name"), self)
        self.typed = QLineEdit(stem_of(suggested), self)
        self.typed.setMinimumWidth(260)
        self.typed.selectAll()
        label.setBuddy(self.typed)
        for widget in (label, self.typed, QLabel(SUFFIX, self)):
            row.addWidget(widget)
        self.body.addLayout(row)
        #: Why it cannot be called that, or what to know.
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        self.said.setMinimumHeight(self.said.fontMetrics().height() * (2 if note else 1))
        self.body.addWidget(self.said)
        self.typed.textChanged.connect(lambda _text: self._check())
        self._check()

    def _check(self) -> None:
        problem = self._tables.name_problem(self.typed.text(), self._now)
        self.said.setText(problem or self._note)
        self.ok.setEnabled(not problem)

    @property
    def name(self) -> str:
        """As the file is called."""
        return f"{stem_of(self.typed.text())}{SUFFIX}"


class NameDialog(_Named):
    """What a table is called."""

    def __init__(
        self,
        title: str,
        accept: str,
        tables: PlotStyleLibrary,
        suggested: str,
        now: str = "",
        note: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(title, accept, tables, suggested, now, note, parent)
        self.setObjectName("plot_table_name")
        self.finish()


class NewTableDialog(_Named):
    """A new table: its name and what it starts as; with ``copied``, as
    that one."""

    def __init__(
        self,
        tables: PlotStyleLibrary,
        copied: str = "",
        now: str = "",
        parent: QWidget | None = None,
    ) -> None:
        first = (
            tr("{name} copy", name=stem_of(copied))
            if copied
            else tr("My pens {year}", year=date.today().year)
        )
        super().__init__(
            tr("New Plot Style Table"), tr("Create"), tables, tables.free_name(first), parent=parent
        )
        self.setObjectName("new_plot_table")
        self.body.addWidget(QLabel(tr("Start with"), self))
        #: What it starts as.
        self.starts: dict[str, QRadioButton] = {}
        group = QButtonGroup(self)
        for key, name, what in (
            (
                "office",
                tr("Everything in black, the grays in their color"),
                tr("Colors 1 to 249 in black; 250 to 255 as they are."),
            ),
            (
                "scratch",
                tr("From scratch"),
                tr("Each color comes out as it is seen in the drawing."),
            ),
            (
                "copy",
                tr("Copy of another table"),
                tr("With its colors, widths and linetypes."),
            ),
        ):
            radio = QRadioButton(name, self)
            radio.toggled.connect(lambda _on: self._start())
            group.addButton(radio)
            self.starts[key] = radio
            self.body.addWidget(radio)
            note = QLabel(what, self)
            note.setIndent(20)
            note.setEnabled(False)
            self.body.addWidget(note)
        self.copied = Choice("plot.copied", self)
        self.copied.setAccessibleName(tr("Table to copy"))
        for name in tables.names():
            self.copied.addItem(name, name)
        at = self.copied.findData(tables.called(copied or now))
        self.copied.setCurrentIndex(max(0, at))
        self.body.addWidget(self.copied)
        self.edits = Check(tr("Open the editor once created"), self)
        self.edits.setChecked(True)
        self.body.addWidget(self.edits)
        self.starts["copy" if copied else "office"].setChecked(True)
        self._start()
        self.finish()

    def _start(self) -> None:
        self.copied.setEnabled(self.starts["copy"].isChecked())

    @property
    def table(self) -> CadPlotStyles:
        """The table it makes."""
        if self.starts["office"].isChecked():
            return CadPlotStyles.office()
        found = None
        if self.starts["copy"].isChecked():
            found = self._tables.find(self.copied.currentData())
        return found or CadPlotStyles.screened(100)


class _Width(QWidget):
    """A line as wide as it says."""

    def __init__(self, width: int, parent: QWidget) -> None:
        super().__init__(parent)
        self._pixels = max(1, round(width / 100 * 96 / 25.4))

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(120, self._pixels + 4)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        top = (self.height() - self._pixels) // 2
        painter.fillRect(0, top, self.width(), self._pixels, self.palette().text())
        painter.end()


class WidthsDialog(Asked):
    """The widths a table offers, in hundredths of a millimeter; those of
    ``used``, which some color has, stay."""

    def __init__(self, widths: list[int], used: set[int], parent: QWidget | None = None) -> None:
        super().__init__(tr("Edit Lineweights"), tr("OK"), parent)
        self.setObjectName("plot_table_widths")
        self.widths, self._used = sorted(widths), used
        row = QHBoxLayout()
        label = QLabel(tr("New width"), self)
        self.typed = QLineEdit(self)
        self.typed.setMaximumWidth(80)
        label.setBuddy(self.typed)
        self.unit = Choice("plot.width_unit", self)
        self.unit.setAccessibleName(tr("Unit"))
        self.unit.addItem(tr("mm"), 1.0)
        self.unit.addItem(tr("inches"), INCH)
        self.add = QPushButton(tr("Add"), self)
        self.add.setAutoDefault(False)
        self.add.clicked.connect(self._add)
        for widget in (label, self.typed, self.unit, self.add):
            row.addWidget(widget)
        row.addStretch(1)
        self.body.addLayout(row)
        self.said = QLabel(self)
        self.said.setMinimumHeight(self.said.fontMetrics().height())
        self.body.addWidget(self.said)
        self.list = QListWidget(self)
        self.list.setAccessibleName(tr("Widths of the table"))
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setMinimumSize(360, 250)
        #: The button that takes each away.
        self.removes: dict[int, QPushButton] = {}
        self.body.addWidget(self.list, 1)
        note = QLabel(tr("Those a color of the table has cannot be removed."), self)
        note.setWordWrap(True)
        self.body.addWidget(note)
        self.typed.textChanged.connect(lambda _text: self._check())
        self.unit.currentIndexChanged.connect(lambda _at: self._check())
        self._fill()
        self._check()
        self.finish()

    @property
    def _width(self) -> int | None:
        """What is typed; None when it is no width."""
        value = parse_number(self.typed.text())
        if value is None:
            return None
        width = round(value * float(self.unit.currentData()) * 100)
        return width if 0 < width <= WIDEST else None

    def _check(self) -> None:
        width = self._width
        text = ""
        if width in self.widths:
            text = tr("That width is there already.")
        elif width is None and self.typed.text().strip():
            text = tr("Up to {most}, by hundredths of a millimeter.", most=width_text(WIDEST))
        self.said.setText(text)
        self.add.setEnabled(width is not None and width not in self.widths)

    def _add(self) -> None:
        width = self._width
        if width is not None and width not in self.widths:
            self.widths = sorted([*self.widths, width])
            self.typed.clear()
            self._fill()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        """Enter adds what is typed; with nothing typed, it accepts."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.typed.text().strip():
            self._add()
        else:
            super().keyPressEvent(event)

    def _remove(self, width: int) -> None:
        self.widths.remove(width)
        self._fill()
        self._check()

    def _fill(self) -> None:
        at = self.list.verticalScrollBar().value()
        self.list.clear()
        self.removes.clear()
        for width in self.widths:
            row = QWidget(self.list)
            across = QHBoxLayout(row)
            across.setContentsMargins(8, 2, 8, 2)
            label = QLabel(width_text(width), row)
            label.setMinimumWidth(70)
            across.addWidget(label)
            across.addWidget(_Width(width, row), 1)
            button = QPushButton(tr("Remove"), row)
            button.setAutoDefault(False)
            button.setAccessibleName(tr("Remove {width}", width=width_text(width)))
            button.setStyleSheet("QPushButton { padding: 2px 8px; }")
            button.setEnabled(width not in self._used)
            button.clicked.connect(lambda _on=False, width=width: self._remove(width))
            across.addWidget(button)
            self.removes[width] = button
            item = QListWidgetItem(self.list)
            item.setSizeHint(QSize(0, max(30, row.sizeHint().height())))
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.list.setItemWidget(item, row)
        self.list.verticalScrollBar().setValue(at)


def run(dialog: QDialog, then: Callable[[], object]) -> None:
    """Shows ``dialog``, and does ``then`` when it is accepted."""
    if dialog.exec() == QDialog.DialogCode.Accepted:
        then()


__all__ = ["Asked", "NameDialog", "NewTableDialog", "WidthsDialog", "run"]
