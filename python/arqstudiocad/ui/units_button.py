"""The status bar's Units button (ADR 0073 D10): the unit the drawing is in,
in the Model tab and on a sheet, and the list that changes it. How a usual
scale is written in each is beside it, for it is what the unit says to the
scales. Changing it never changes the size of what is drawn."""

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

from arqstudiocad.core import CadDocument, sample_scale
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import SCALE_UNITS
from arqstudiocad.session import Session
from arqstudiocad.ui.blocks_panel import units_name
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.help_popup import Side, explain
from arqstudiocad.ui.popup import popup


def sample_text(unit: int) -> str:
    """A usual scale in a drawing in ``unit``: its units of paper and those
    of the drawing, as "1:100 is 1000 = 100"; empty without a unit."""
    sample = sample_scale(unit)
    if sample is None:
        return ""
    name, paper, drawn = sample
    return tr(
        "{scale} is {paper} = {drawing}", scale=name, paper=f"{paper:g}", drawing=f"{drawn:g}"
    )


class UnitsButton(QWidget):
    """The unit of the active drawing, by its name; its list, on a click.
    Hidden without a drawing, and in the block editor, where the units are
    the block's."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("units_button")
        self._session = session
        #: Runs a command, by its name.
        self.run: Callable[[str], None] = lambda name: None
        #: Whether no command runs, whose drawing it is.
        self.idle: Callable[[], bool] = lambda: True
        #: Asks what a unit of the model is (``UiServices.ask_scale_unit``).
        self.ask_unit: Callable[[CadDocument], object] = lambda document: None
        self.button = QToolButton()
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.button.setAutoRaise(True)
        self.button.clicked.connect(lambda _on=False: self.open_units())
        explain(self.button, "status:UNITS", Side.ABOVE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        #: The list opened last.
        self.menu: QMenu | None = None
        for signal in (
            events.active_document_changed,
            events.document_changed,
            events.document_closed,
        ):
            signal.connect(lambda _event: self.show_active())
        self.show_active()

    def retranslate(self) -> None:
        self.show_active()

    @property
    def document(self) -> CadDocument | None:
        """The drawing whose unit it shows."""
        document = self._session.active
        if document is None or not document.is_open:
            return None
        return None if self._session.block_editor_of(document) is not None else document

    def show_active(self) -> None:
        document = self.document
        if document is not None:
            self.button.setText(units_name(document.model_unit_code))
        self.setVisible(document is not None)

    # Its list

    def units_menu(self, parent: QWidget) -> QMenu:
        """The units, the drawing's checked, each with how a scale is
        written in it; what the unit is asked by, how large the model would
        be; and Drawing Units."""
        menu = QMenu(parent)
        menu.setTitle(tr("Units"))
        document = self.document
        if document is None:
            return menu
        now, declared = document.model_unit_code, document.units.insertion_units
        # One of the others is there while it is the drawing's.
        for unit in SCALE_UNITS if now in (0, *SCALE_UNITS) else (now, *SCALE_UNITS):
            action = menu.addAction(f"{units_name(unit)}\t{sample_text(unit)}")
            action.setObjectName(f"unit:{unit}")
            action.setCheckable(True)
            action.setChecked(unit == now)
            action.triggered.connect(partial(self._chosen, unit))
        if now != declared:
            menu.addSeparator()
            note = menu.addAction(tr("Blocks are inserted in: {unit}", unit=units_name(declared)))
            note.setObjectName("unit:declared")
            note.setEnabled(False)
        menu.addSeparator()
        action = menu.addAction(tr("Choose by the Size of the Model…"))
        action.setObjectName("unit:ask")
        action.triggered.connect(lambda _on=False: self.ask())
        action = menu.addAction(tr("Drawing Units…"))
        action.setObjectName("unit:dialog")
        action.triggered.connect(lambda _on=False: self._dialog())
        return menu

    def open_units(self) -> None:
        """The list, over the button."""
        self.menu = self.units_menu(self)
        corner = self.button.mapToGlobal(QPoint(0, 0))
        popup(self.menu, corner - QPoint(0, self.menu.sizeHint().height()))

    # What it does

    def _chosen(self, unit: int, _on: bool = False) -> None:
        self.choose(unit)

    def choose(self, unit: int) -> None:
        """Has the drawing in ``unit``, INSUNITS too, whatever had been said
        of it before: one undo step."""
        document = self.document
        if document is None or not self.idle():
            return
        if (document.scale_unit, document.units.insertion_units) == (None, unit):
            return
        document.begin_group("UNITS")
        try:
            self._session.report(document, document.set_scale_unit(None))
            self._session.set_units(document, document.units.replace(insertion_units=unit))
        finally:
            document.end_group()
        self._say(
            tr(
                "Drawing units: {unit}; {scale}. Nothing drawn changes size.",
                unit=units_name(unit),
                scale=sample_text(unit),
            )
        )

    def ask(self) -> None:
        """Asks what a unit is, by how large the model would be. The answer
        is for its scales, hatches and new layouts: INSUNITS stays."""
        document = self.document
        if document is None or not self.idle():
            return
        answer = self.ask_unit(document)
        if answer == "units":
            self.run("UNITS")
        elif isinstance(answer, int) and answer != document.scale_unit:
            self._session.report(document, document.set_scale_unit(answer))
            self._say(
                tr(
                    "One unit of the model: {unit}; {scale}. The drawing's units do not change.",
                    unit=units_name(answer),
                    scale=sample_text(answer),
                )
            )

    def _dialog(self) -> None:
        if self.idle():
            self.run("UNITS")

    def _say(self, text: str) -> None:
        self._session.bus.publish(CommandMessage(text))
