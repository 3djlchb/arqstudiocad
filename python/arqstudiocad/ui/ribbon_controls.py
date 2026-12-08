"""The ribbon's controls (ADR 0049 D6): lists one row high that show and
change what new entities get, as AutoCAD's Layer and Properties controls.

Each list follows the active drawing: it is filled again when another
drawing comes to the front and when the drawing changes (an undo, a layer
made current, renamed or recolored, a linetype loaded). Choosing an entry
is one change through the session, one undo step; a refused one is
reported on the command line and the list shows the drawing as it is.
"""

from collections.abc import Callable, Mapping

from PySide6.QtCore import QSize
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import QComboBox, QWidget

from arqstudiocad.core import CadChangeSet, CadDocument, CadError
from arqstudiocad.events import CommandMessage, DocumentChanged, Event
from arqstudiocad.i18n import tr
from arqstudiocad.session import Session
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.layers_panel import swatch
from arqstudiocad.ui.linetype_manager_dialog import current_text
from arqstudiocad.ui.ribbon import ControlFactory
from arqstudiocad.workspaces import CURRENT_LAYER, CURRENT_LINETYPE

#: The color swatch beside a layer's name, as the mockup's.
SWATCH = 10


class _CurrentControl(QComboBox):
    """A list of the active drawing's choices, the current one shown."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._session = session
        self._filling = False
        self.activated.connect(self._on_activated)
        events.active_document_changed.connect(self.refresh)
        events.document_changed.connect(self._on_document_changed)

    def retranslate(self) -> None:
        self.refresh()

    def refresh(self, event: Event | None = None) -> None:
        """Fills the list from the active drawing."""
        document = self._session.active
        self._filling = True
        try:
            self.clear()
            if document is not None and document.is_open:
                self._fill(document)
        finally:
            self._filling = False
        self.setEnabled(self.count() > 0)

    def _on_document_changed(self, event: DocumentChanged) -> None:
        document = self._session.active
        if document is not None and event.document_id == document.id:
            self.refresh()

    def _on_activated(self, index: int) -> None:
        document = self._session.active
        if self._filling or document is None or index < 0:
            return
        operation = self._choose(index)
        try:
            self._session.edit(document, operation)
        except CadError as error:
            self._session.bus.publish(CommandMessage(tr("Error: {message}", message=str(error))))
        self.refresh()

    def _fill(self, document: CadDocument) -> None:
        raise NotImplementedError

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet]:
        raise NotImplementedError


class CurrentLayerControl(_CurrentControl):
    """The layer new entities go to, chosen among the drawing's layers,
    each with its color; a frozen layer cannot be made current."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(session, events, parent)
        self.setObjectName("ribbon_current_layer")
        self.setIconSize(QSize(SWATCH, SWATCH))
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current layer"))
        self.setAccessibleName(tr("Current layer"))
        super().retranslate()

    def _fill(self, document: CadDocument) -> None:
        current = document.current_layer.id
        model = self.model()
        for layer in document.get_layers():
            self.addItem(swatch(layer.color), layer.name, layer.id)
            if layer.is_frozen and isinstance(model, QStandardItemModel):
                item = model.item(self.count() - 1)
                item.setEnabled(False)
                item.setToolTip(tr("A frozen layer cannot be current."))
            if layer.id == current:
                self.setCurrentIndex(self.count() - 1)

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet]:
        layer_id = int(self.itemData(index))
        return lambda document: document.set_current_layer(layer_id)


class CurrentLinetypeControl(_CurrentControl):
    """The linetype new entities get (CELTYPE): ByLayer, ByBlock or one of
    the drawing's loaded linetypes."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(session, events, parent)
        self.setObjectName("ribbon_current_linetype")
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current linetype"))
        self.setAccessibleName(tr("Current linetype"))
        super().retranslate()

    def _fill(self, document: CadDocument) -> None:
        current = document.current_linetype.casefold()
        # The core lists only the loaded linetypes, never ByLayer or ByBlock.
        for name in ("ByLayer", "ByBlock", *document.get_linetypes()):
            self.addItem(current_text(name), name)
            if name.casefold() == current:
                self.setCurrentIndex(self.count() - 1)

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet]:
        name = str(self.itemData(index))
        return lambda document: document.set_current_linetype(name)


def ribbon_controls(session: Session, events: QtEventBridge) -> Mapping[str, ControlFactory]:
    """What builds each ribbon control, for the window's ribbons."""
    return {
        CURRENT_LAYER: lambda: CurrentLayerControl(session, events),
        CURRENT_LINETYPE: lambda: CurrentLinetypeControl(session, events),
    }
