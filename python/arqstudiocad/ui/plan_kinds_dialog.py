"""The window of the kinds of plan (ADR 0074 D12, P3): how each is called,
what its numbers start with and how many figures they have, with what they
look like beside. Nothing changes until it is accepted."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.plan_kinds import FIGURES, PlanKind, kinds_problem
from arqstudiocad.ui.dialog_look import Check, Choice, dialog_sheet
from arqstudiocad.ui.plot_side import line_across

#: The window as it opens, in pixels.
SIZE = (620, 380)
NAME, PREFIX, DIGITS, SEEN, REMOVE = range(5)


@dataclass(slots=True)
class _Row:
    """A kind in the window."""

    #: What it was called when it opened; nothing for one just added.
    was: str
    name: QLineEdit
    prefix: QLineEdit
    digits: Choice
    seen: QLabel
    remove: QPushButton

    @property
    def kind(self) -> PlanKind:
        name, prefix = self.name.text().strip(), self.prefix.text().strip()
        return PlanKind(name, prefix, self.digits.currentData())

    def widgets(self) -> tuple[QWidget, ...]:
        return self.name, self.prefix, self.digits, self.seen, self.remove


class PlanKindsDialog(QDialog):
    """The kinds ``kinds``, those called as one of ``used`` with somebody
    that has them: they may change and cannot be taken away."""

    def __init__(
        self,
        kinds: Sequence[PlanKind],
        used: Collection[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("plan_kinds")
        self.setWindowTitle(tr("Kinds of Plan"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._used = {each.casefold() for each in used}
        self._rows: list[_Row] = []
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        inside = QWidget(self)
        column = QVBoxLayout(inside)
        column.setContentsMargins(12, 10, 12, 4)
        self._grid = QGridLayout()
        column.addLayout(self._grid)
        column.addStretch(1)
        self._grid.setHorizontalSpacing(8)
        self._grid.setVerticalSpacing(6)
        heads = {NAME: tr("Name"), PREFIX: tr("Starts with"), DIGITS: tr("Figures")}
        for at, text in {**heads, SEEN: tr("They look like")}.items():
            self._grid.addWidget(QLabel(text, inside), 0, at)
        self._grid.setColumnStretch(NAME, 3)
        self._grid.setColumnStretch(SEEN, 2)
        area = QScrollArea(self)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setWidget(inside)
        self._inside, self._area = inside, area
        body.addWidget(area, 1)
        under = QVBoxLayout()
        under.setContentsMargins(12, 4, 12, 8)
        under.setSpacing(8)
        self.add = QPushButton(tr("Add a Kind"), self)
        self.add.setAutoDefault(False)
        self.add.clicked.connect(self._add)
        line = QHBoxLayout()
        line.addWidget(self.add)
        line.addStretch(1)
        under.addLayout(line)
        #: Whether the sheets are numbered again.
        self.again = Check(tr("Number the sheets again, in the order of their tabs"), self)
        under.addWidget(self.again)
        note = QLabel(tr("Those a sheet or a template has cannot be taken away."), self)
        note.setWordWrap(True)
        under.addWidget(note)
        body.addLayout(under)
        body.addWidget(line_across(self))
        foot = QHBoxLayout()
        foot.setContentsMargins(12, 11, 12, 11)
        #: Why they cannot be accepted.
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        foot.addWidget(self.said, 1)
        self.ok = QPushButton(tr("OK"), self)
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        self.cancel = QPushButton(tr("Cancel"), self)
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)
        foot.addWidget(self.ok)
        foot.addWidget(self.cancel)
        body.addLayout(foot)
        for each in kinds:
            self._put(each, each.name)
        self.resize(*SIZE)
        self._say()

    def _put(self, kind: PlanKind, was: str) -> _Row:
        inside = self._inside
        name, prefix = QLineEdit(kind.name, inside), QLineEdit(kind.prefix, inside)
        name.setAccessibleName(tr("Name"))
        prefix.setAccessibleName(tr("Starts with"))
        prefix.setFixedWidth(80)
        digits = Choice("plan.figures", inside)
        digits.setAccessibleName(tr("Figures"))
        for count in FIGURES:
            digits.addItem(str(count), count)
        if digits.findData(kind.digits) < 0:
            digits.addItem(str(kind.digits), kind.digits)
        digits.setCurrentIndex(digits.findData(kind.digits))
        remove = QPushButton(tr("Remove"), inside)
        remove.setAutoDefault(False)
        remove.setEnabled(was.casefold() not in self._used or not was)
        row = _Row(was, name, prefix, digits, QLabel(inside), remove)
        name.textEdited.connect(lambda _text: self._say())
        prefix.textEdited.connect(lambda _text: self._say())
        digits.activated.connect(lambda _index: self._say())
        remove.clicked.connect(lambda: self._take_away(row))
        at = self._grid.rowCount()
        for column, widget in enumerate(row.widgets()):
            self._grid.addWidget(widget, at, column)
        self._rows.append(row)
        return row

    def _add(self) -> None:
        row = self._put(PlanKind("", "", 2), "")
        self._say()
        row.name.setFocus()
        # Once it has its place.
        self._inside.adjustSize()
        self._area.ensureWidgetVisible(row.name)

    def _take_away(self, row: _Row) -> None:
        self._rows.remove(row)
        for widget in row.widgets():
            self._grid.removeWidget(widget)
            widget.deleteLater()
        self._say()

    def _say(self) -> None:
        for row in self._rows:
            kind = row.kind
            row.seen.setText(f"{kind.number(1)}, {kind.number(2)}…")
        problem = kinds_problem(self.kinds)
        self.said.setText(problem)
        self.ok.setEnabled(not problem)

    @property
    def kinds(self) -> list[PlanKind]:
        """Those there are now."""
        return [row.kind for row in self._rows]

    @property
    def become(self) -> dict[str, PlanKind]:
        """What each of those there were is now, by its name in lower case."""
        return {row.was.casefold(): row.kind for row in self._rows if row.was}

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.PaletteChange:
            self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        super().changeEvent(event)


def fill_kinds(choice: Choice, kinds: Sequence[PlanKind]) -> None:
    """Has ``choice`` offer ``kinds``, after none."""
    choice.clear()
    choice.addItem(tr("No kind"), None)
    for each in kinds:
        choice.addItem(each.name, each)


def choose_kind(choice: Choice, kind: PlanKind | None) -> None:
    """Has ``choice`` show ``kind``, called as one of those it offers."""
    row = 0
    if kind is not None:
        rows = range(1, choice.count())
        row = next((each for each in rows if kind.same(choice.itemData(each))), 0)
        if not row:
            choice.addItem(kind.name, kind)
            row = choice.count() - 1
    choice.setCurrentIndex(row)


__all__ = ["PlanKindsDialog", "choose_kind", "fill_kinds"]
