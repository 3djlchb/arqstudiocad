"""The hatch patterns that go to a `.pat` file and come from one (ADR 0070
D2): which ones, under which names and, for one that comes, what is wrong
with those that cannot."""

from collections.abc import Container, Iterable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.hatch_patterns import (
    MM_PER_INCH,
    HatchPattern,
    PatternProblem,
    copied,
    free_name,
)
from arqstudiocad.i18n import tr
from arqstudiocad.pattern_library import file_of
from arqstudiocad.ui.dialog_look import dialog_sheet
from arqstudiocad.ui.interface_font import section_font
from arqstudiocad.ui.pattern_texts import described

_PATTERN = Qt.ItemDataRole.UserRole


def problem_text(problem: PatternProblem) -> str:
    """What is wrong in a file, and in which line."""
    kinds = {
        "name": tr("a pattern without a name, or with spaces in it"),
        "repeated": tr("another pattern of the file has this name"),
        "empty": tr("the pattern has no lines"),
        "loose": tr("numbers before any pattern"),
        "short": tr("it needs five numbers at least"),
        "number": tr("a value is not a number"),
        "spacing": tr("the distance between lines is 0"),
    }
    return tr("Line {line}: {what}.", line=problem.line, what=kinds[problem.kind])


class _FileDialog(QDialog):
    """A list of patterns to mark, and a button that says how many."""

    def __init__(self, title: str, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self.list = QListWidget(self)
        self.list.itemChanged.connect(lambda _item: self.marked_changed())
        buttons = QDialogButtonBox(self)
        self.go = QPushButton(self)
        buttons.addButton(self.go, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(tr("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        self.go.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.foot = buttons

    def offer(self, pattern: HatchPattern, says: str, marked: bool) -> None:
        """A row for ``pattern``, to be marked or not."""
        item = QListWidgetItem(says)
        item.setData(_PATTERN, pattern)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if marked else Qt.CheckState.Unchecked)
        self.list.addItem(item)

    def marked(self) -> list[HatchPattern]:
        """The patterns marked, in order."""
        items = [self.list.item(row) for row in range(self.list.count())]
        return [
            item.data(_PATTERN)
            for item in items
            if item.data(_PATTERN) is not None and item.checkState() == Qt.CheckState.Checked
        ]

    def marked_changed(self) -> None:
        """Another number of them is marked."""


class ImportPatternsDialog(_FileDialog):
    """The patterns of a file, to choose those that enter the user's. One
    whose name another has gets the next free one, and is told."""

    def __init__(
        self,
        file: str,
        patterns: Sequence[HatchPattern],
        problems: Sequence[PatternProblem],
        taken: Container[str],
        inches: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(tr("Import patterns: {file}", file=file), parent)
        self._names: dict[str, str] = {}
        used: set[str] = set()
        self.list.blockSignals(True)
        for pattern in patterns:
            name = free_name(pattern.name, _Either(taken, used))
            used.add(name.upper())
            self._names[pattern.name] = name
            says = f"{pattern.name}\n{pattern.description}".strip()
            if name != pattern.name:
                says = tr(
                    "{name}\nYou have one with this name: it enters as {new}.",
                    name=pattern.name,
                    new=name,
                )
            self.offer(pattern, says, marked=True)
        for problem in problems:
            item = QListWidgetItem(f"{problem.pattern}\n{problem_text(problem)}".strip())
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.millimetres = QRadioButton(tr("Millimeters"), self)
        self.inches = QRadioButton(tr("Inches"), self)
        (self.inches if inches else self.millimetres).setChecked(True)
        units = QHBoxLayout()
        units.setSpacing(16)
        for widget in (QLabel(tr("Sizes of the file, in:"), self), self.millimetres, self.inches):
            units.addWidget(widget)
        units.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Choose the patterns you want:"), self))
        layout.addWidget(self.list, 1)
        layout.addLayout(units)
        layout.addWidget(self.foot)
        self.resize(480, 420)
        self.marked_changed()

    def marked_changed(self) -> None:
        self.go.setText(tr("Import {count}", count=len(self.marked())))
        self.go.setEnabled(bool(self.marked()))

    def chosen(self) -> list[HatchPattern]:
        """The patterns to add, in millimetres and with names nobody has."""
        scale = MM_PER_INCH if self.inches.isChecked() else 1.0
        return [copied(p, self._names[p.name], p.description, scale=scale) for p in self.marked()]


class _Either:
    """What one of two has."""

    def __init__(self, one: Container[str], other: Container[str]) -> None:
        self._both = one, other

    def __contains__(self, name: object) -> bool:
        return any(name in each for each in self._both)


class ExportPatternsDialog(_FileDialog):
    """The user's patterns, and one more when it is not theirs, to choose
    those that go to a file; the file is seen as it will be."""

    def __init__(
        self,
        patterns: Iterable[HatchPattern],
        marked: Container[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(tr("Export patterns"), parent)
        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setFont(section_font("command_line"))
        self.text.setAccessibleName(tr("The file"))
        self.list.blockSignals(True)
        for pattern in patterns:
            says = f"{pattern.name}\n{described(pattern)}"
            kept = copied(pattern, pattern.name, pattern.description)
            self.offer(kept, says, pattern.name in marked)
        self.list.blockSignals(False)
        side = QVBoxLayout()
        side.addWidget(QLabel(tr("The .pat file, which AutoCAD and ProgeCAD open:"), self))
        side.addWidget(self.text, 1)
        body = QHBoxLayout()
        body.addWidget(self.list, 2)
        body.addLayout(side, 3)
        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addWidget(self.foot)
        self.resize(760, 420)
        self.marked_changed()

    def marked_changed(self) -> None:
        marked = self.marked()
        self.text.setPlainText(file_of(marked))
        self.go.setText(tr("Save {count} in a file…", count=len(marked)))
        self.go.setEnabled(bool(marked))

    def contents(self) -> str:
        """The file's text."""
        return file_of(self.marked())
