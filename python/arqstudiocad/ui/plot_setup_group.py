"""The page setups with a name, where a sheet is plotted (ADR 0074 D6): one is
chosen for how the sheet is plotted now, or what is chosen is kept as one."""

from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.plot_sheets import setup_problem
from arqstudiocad.ui.dialog_look import Choice, Fieldset, small
from arqstudiocad.ui.plot_fields import BUTTON
from arqstudiocad.ui.plot_table_dialogs import Asked


class SetupGroup(Fieldset):
    """Those of ``document``."""

    #: One is chosen, by its name; empty: none.
    chosen = Signal(str)
    #: What is chosen in the window is to be kept as one.
    add_wanted = Signal()

    def __init__(self, document: CadDocument, parent: QWidget | None = None) -> None:
        super().__init__(tr("Page setup"), parent)
        self._document = document
        self.names = Choice("plot.setup", self)
        self.names.activated.connect(lambda at: self.chosen.emit(self.names.itemData(at)))
        self.make = QPushButton(tr("Add…"), self)
        self.make.setAutoDefault(False)
        small(self.make, self.make.fontMetrics().horizontalAdvance(self.make.text()) + 24, BUTTON)
        self.make.clicked.connect(lambda: self.add_wanted.emit())
        self.field(tr("Name"), self.names, self.make)

    def follow(self, name: str, of_model: bool = False) -> None:
        """Shows ``name``, the one the sheet, or the model, is plotted with;
        empty: none. Those for the model come first for it."""
        self.names.clear()
        self.names.addItem(tr("<None>"), "")
        own = self._document.model_page_setups if of_model else []
        for setup in [*own, *self._document.page_setups]:
            self.names.addItem(setup.name, setup.name)
        self.names.setCurrentIndex(max(0, self.names.findData(name)))


class SetupNameDialog(Asked):
    """What to call the page setup that is kept."""

    def __init__(
        self,
        document: CadDocument,
        suggested: str,
        parent: QWidget | None,
        of_model: bool = False,
    ) -> None:
        super().__init__(tr("Add a Page Setup"), tr("Save"), parent)
        self.setObjectName("plot_setup_name")
        self._problem: Callable[[], str] = lambda: setup_problem(document, self.name, of_model)
        setups = document.model_page_setups if of_model else document.page_setups
        self._there, self._of_model = {each.name.casefold() for each in setups}, of_model
        row = QHBoxLayout()
        label = QLabel(tr("Name"), self)
        self.typed = QLineEdit(suggested, self)
        self.typed.setMinimumWidth(300)
        self.typed.selectAll()
        label.setBuddy(self.typed)
        row.addWidget(label)
        row.addWidget(self.typed)
        self.body.addLayout(row)
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        self.said.setMinimumHeight(2 * self.said.fontMetrics().height())
        self.body.addWidget(self.said)
        self.typed.textChanged.connect(lambda _text: self._check())
        self.finish()
        self._check()

    @property
    def name(self) -> str:
        return self.typed.text().strip()

    def _check(self) -> None:
        problem = self._problem()
        text = problem
        if not problem and self.name.casefold() in self._there:
            text = (
                tr("There is one by that name: it is replaced.")
                if self._of_model
                else tr("There is one by that name, which no layout uses: it is replaced.")
            )
        elif not problem:
            text = tr("It keeps the paper, the area, the scale, the offset and the table.")
        self.said.setText(text)
        self.ok.setEnabled(not problem)


__all__ = ["SetupGroup", "SetupNameDialog"]
