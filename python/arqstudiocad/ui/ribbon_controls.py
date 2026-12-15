"""The ribbon's controls (ADR 0049 D6): lists one row high that show and
change what new entities get (the current layer, color, linetype and
lineweight), as AutoCAD's Layer and Properties controls; and the current
viewport's visual style (ADR 0057 D7), as its Visual Styles list.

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

from arqstudiocad.commands import ViewControl
from arqstudiocad.commands.views import BUILT_STYLES, style_titles
from arqstudiocad.core import CadChangeSet, CadColor, CadDocument, CadError
from arqstudiocad.events import CommandMessage, DocumentChanged, Event, VisualStyleChanged
from arqstudiocad.i18n import tr
from arqstudiocad.session import Session
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.color_picker import ColorPickerDialog, color_name, remember_color
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.layers_panel import LINEWEIGHTS, lineweight_label, quick_color_choices, swatch
from arqstudiocad.ui.linetype_manager_dialog import current_text
from arqstudiocad.ui.ribbon import ControlFactory
from arqstudiocad.ui.viewport_menus import style_icon
from arqstudiocad.workspaces import (
    CURRENT_COLOR,
    CURRENT_LAYER,
    CURRENT_LINETYPE,
    CURRENT_LINEWEIGHT,
    VISUAL_STYLE,
)

#: The color swatch beside a layer's name, as the mockup's.
SWATCH = 10


class _CurrentControl(Dropdown):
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
        if operation is None:  # nothing chosen after all
            self.refresh()
            return
        try:
            self._session.edit(document, operation)
        except CadError as error:
            self._session.bus.publish(CommandMessage(tr("Error: {message}", message=str(error))))
        self.refresh()

    def _fill(self, document: CadDocument) -> None:
        raise NotImplementedError

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet] | None:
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


def index_of(combo: QComboBox, value: object) -> int:
    """The index of the entry holding ``value``, by equality; -1 if none."""
    return next((i for i in range(combo.count()) if combo.itemData(i) == value), -1)


#: The color list's last entry, which opens the color picker.
MORE_COLORS = "more"


def _by_text(value: str) -> str:
    """ByLayer and ByBlock in the user's language; anything else as it is."""
    return {"ByLayer": tr("ByLayer"), "ByBlock": tr("ByBlock")}.get(value, value)


class CurrentColorControl(_CurrentControl):
    """The color new entities get (CECOLOR): ByLayer, shown in the current
    layer's color, ByBlock, the standard and recent colors, the current one
    if it is none of them, and More colors…, which opens the color picker."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(session, events, parent)
        self.setObjectName("ribbon_current_color")
        self.setIconSize(QSize(SWATCH, SWATCH))
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current color"))
        self.setAccessibleName(tr("Current color"))
        super().retranslate()

    def _fill(self, document: CadDocument) -> None:
        current = document.current_color
        by_layer = CadColor.by_layer()
        self.addItem(swatch(document.current_layer.color), tr("ByLayer"), by_layer)
        by_block = CadColor.by_block()
        self.addItem(swatch(by_block), tr("ByBlock"), by_block)
        colors = list(quick_color_choices())
        if current.kind in ("index", "rgb") and current not in colors:
            colors.append(current)
        for color in colors:
            self.addItem(swatch(color), color_name(color), color)
        self.addItem(tr("More colors…"), MORE_COLORS)
        # By equality: Qt's findData compares Python objects by identity.
        self.setCurrentIndex(index_of(self, current))

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet] | None:
        chosen = self.itemData(index)
        if chosen == MORE_COLORS:
            document = self._session.active
            picker = ColorPickerDialog(
                None if document is None else document.current_color, parent=self
            )
            if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
                return None
            chosen = picker.selected_color()
        if not isinstance(chosen, CadColor):
            return None
        color = chosen
        remember_color(color)
        return lambda document: document.set_current_color(color)


class CurrentLineweightControl(_CurrentControl):
    """The lineweight new entities get (CELWEIGHT): ByLayer, ByBlock,
    Default or one of AutoCAD's standard lineweights."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(session, events, parent)
        self.setObjectName("ribbon_current_lineweight")
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current lineweight"))
        self.setAccessibleName(tr("Current lineweight"))
        super().retranslate()

    def _fill(self, document: CadDocument) -> None:
        for value in ("ByLayer", "ByBlock", *LINEWEIGHTS):
            self.addItem(_by_text(lineweight_label(value)), value)
        self.setCurrentIndex(self.findData(document.current_lineweight))

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet] | None:
        value = str(self.itemData(index))
        return lambda document: document.set_current_lineweight(value)


class VisualStyleControl(Dropdown):
    """The current viewport's visual style (ADR 0057 D7), each with its
    picture, as AutoCAD's Visual Styles list: those not built yet are
    disabled. Choosing one shows it there, kept in the drawing."""

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        viewport: Callable[[], ViewControl | None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._session = session
        self._viewport = viewport
        self._filling = False
        self.setObjectName("ribbon_visual_style")
        self.setIconSize(QSize(STYLE_ICON, STYLE_ICON))
        self.activated.connect(self._on_activated)
        events.active_document_changed.connect(self.refresh)
        events.viewports_changed.connect(self.refresh)
        events.visual_style_changed.connect(self.refresh)
        self.retranslate()

    def retranslate(self) -> None:
        self.setToolTip(tr("Visual style"))
        self.setAccessibleName(tr("Visual style"))
        self.refresh()

    def refresh(self, event: Event | None = None) -> None:
        """Fills the list, the current viewport's style chosen."""
        view = self._viewport()
        model = self.model()
        self._filling = True
        try:
            self.clear()
            for style, title in style_titles().items():
                self.addItem(style_icon(style), title, style)
                if style not in BUILT_STYLES and isinstance(model, QStandardItemModel):
                    item = model.item(self.count() - 1)
                    item.setEnabled(False)
                    item.setToolTip(tr("Coming later"))
            if view is not None:
                self.setCurrentIndex(index_of(self, view.visual_style))
        finally:
            self._filling = False
        self.setEnabled(view is not None)

    def _on_activated(self, index: int) -> None:
        view = self._viewport()
        document = self._session.active
        style = self.itemData(index)
        if self._filling or view is None or document is None or style not in BUILT_STYLES:
            return
        view.set_visual_style(str(style))
        self._session.bus.publish(VisualStyleChanged(document.id))


#: The side of a style's picture in the ribbon's list, in logical pixels.
STYLE_ICON = 16


def ribbon_controls(
    session: Session,
    events: QtEventBridge,
    viewport: Callable[[], ViewControl | None] = lambda: None,
) -> Mapping[str, ControlFactory]:
    """What builds each ribbon control, for the window's ribbons; the
    visual style's shows the viewport ``viewport`` gives."""
    return {
        VISUAL_STYLE: lambda: VisualStyleControl(session, events, viewport),
        CURRENT_LAYER: lambda: CurrentLayerControl(session, events),
        CURRENT_LINETYPE: lambda: CurrentLinetypeControl(session, events),
        CURRENT_COLOR: lambda: CurrentColorControl(session, events),
        CURRENT_LINEWEIGHT: lambda: CurrentLineweightControl(session, events),
    }
