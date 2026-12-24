"""The ribbon's controls (ADR 0049 D6): lists one row high that show and
change what new entities get (the current layer, color, linetype and
lineweight), or what the selected ones have (ADR 0060 D1), as AutoCAD's
Layer and Properties controls; and the current
viewport's visual style (ADR 0057 D7), as its Visual Styles list; and the
Text group's style, height and justification (ADR 0061 D7).

Each list follows the active drawing: it is filled again when another
drawing comes to the front and when the drawing changes (an undo, a layer
made current, renamed or recolored, a linetype loaded). Choosing an entry
is one change through the session, one undo step; a refused one is
reported on the command line and the list shows the drawing as it is.
"""

import math
from collections.abc import Callable, Mapping, MutableMapping
from typing import Any

from PySide6.QtCore import (
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QHelpEvent,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPalette,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QLabel,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionComboBox,
    QStyleOptionViewItem,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.commands import ViewControl
from arqstudiocad.commands.draw import (
    JUSTIFICATIONS,
    MTEXT_JUSTIFY,
    TEXT_HEIGHT,
    justification_label,
    text_style_height,
)
from arqstudiocad.commands.modify import locked_message
from arqstudiocad.commands.views import BUILT_STYLES, style_titles
from arqstudiocad.core import CadChangeSet, CadColor, CadDocument, CadError, CadLayerInfo
from arqstudiocad.events import (
    CommandMessage,
    DocumentChanged,
    Event,
    OptionsChanged,
    SelectionChanged,
    VisualStyleChanged,
)
from arqstudiocad.i18n import tr
from arqstudiocad.session import Session
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.color_picker import ColorPickerDialog, color_name, remember_color
from arqstudiocad.ui.command_icons import SMALL_ICON, command_icon
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.interface_font import section
from arqstudiocad.ui.layers_panel import LINEWEIGHTS, lineweight_label, quick_color_choices, swatch
from arqstudiocad.ui.linetype_manager_dialog import current_text
from arqstudiocad.ui.linetype_preview import linetype_preview
from arqstudiocad.ui.list_samples import (
    LAYER_SAMPLE,
    LINE_SAMPLE,
    layer_sample,
    lineweight_sample,
    state_at,
)
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.panel_style import toggle_focus_style
from arqstudiocad.ui.ribbon import ControlFactory
from arqstudiocad.ui.viewport import LINEWEIGHT_DEFAULT_MM
from arqstudiocad.ui.viewport_menus import style_icon
from arqstudiocad.workspaces import (
    CURRENT_COLOR,
    CURRENT_LAYER,
    CURRENT_LINETYPE,
    CURRENT_LINEWEIGHT,
    DIMENSION_ASSOCIATIVE,
    DIMENSION_STYLE,
    TEXT_JUSTIFY,
    TEXT_STYLE,
    VISUAL_STYLE,
)
from arqstudiocad.workspaces import TEXT_HEIGHT as TEXT_HEIGHT_CONTROL

#: The color swatch beside a layer's name, as the mockup's.
SWATCH = 10


class _CurrentControl(Dropdown):
    """A list of the active drawing's choices, the current one shown."""

    #: What its settings are kept by (ADR 0060 D5).
    KEY = ""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(self.KEY, parent)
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
        self._edit(document, operation)

    def _edit(
        self, document: CadDocument, operation: Callable[[CadDocument], CadChangeSet]
    ) -> None:
        try:
            self._session.edit(document, operation)
        except CadError as error:
            self._session.bus.publish(CommandMessage(tr("Error: {message}", message=str(error))))
        self.refresh()

    def _fill(self, document: CadDocument) -> None:
        raise NotImplementedError

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet] | None:
        raise NotImplementedError


#: The entities whose properties are read at a time: a mixed selection is
#: known to differ long before its end.
READ_AT_A_TIME = 1000


class SelectedProperties(QObject):
    """What the active drawing's selected entities share (ADR 0060 D1),
    read once per change for every list that shows it: their layer, color,
    linetype and lineweight, None where they differ."""

    NAMES = ("layer", "color", "linetype", "lineweight")

    def __init__(self, session: Session, events: QtEventBridge) -> None:
        super().__init__()
        self._session = session
        self._shared: dict[str, Any] | None = None
        self._layer: CadLayerInfo | None = None
        #: What a change just erased, still in the selection while the
        #: change is told.
        self._erased: frozenset[int] = frozenset()
        # Connected before the lists, which are made later: they always
        # find this up to date.
        events.active_document_changed.connect(self._forget)
        events.document_changed.connect(self._forget)
        events.selection_changed.connect(self._forget)

    def _forget(self, event: Event | None = None) -> None:
        self._shared = self._layer = None
        erased = event.changes.deleted if isinstance(event, DocumentChanged) else ()
        self._erased = frozenset(erased)

    def ids(self, document: CadDocument) -> tuple[int, ...]:
        return tuple(i for i in self._session.selection(document) if i not in self._erased)

    def shared(self, document: CadDocument) -> dict[str, Any] | None:
        """What the selected entities of ``document``, the active drawing,
        have in common, by name; None with nothing selected."""
        ids = self.ids(document)
        if not ids:
            return None
        if self._shared is None:
            self._shared = self._read(document, ids)
        return self._shared

    def _read(self, document: CadDocument, ids: tuple[int, ...]) -> dict[str, Any]:
        shared: dict[str, Any] = {}
        same = list(self.NAMES)
        for start in range(0, len(ids), READ_AT_A_TIME):
            for entity in document.get_entities(ids[start : start + READ_AT_A_TIME]):
                for name in tuple(same):
                    value = getattr(entity, name)
                    if shared.setdefault(name, value) != value:
                        shared[name] = None
                        same.remove(name)
            if not same:
                break
        return shared

    def layer(self, document: CadDocument) -> CadLayerInfo:
        """The layer ByLayer stands for: the selected entities', or the
        current one with none selected or on several."""
        if self._layer is None:
            shared = self.shared(document)
            name = None if shared is None else shared["layer"]
            layers = () if name is None else document.get_layers(count_objects=False)
            theirs = next((layer for layer in layers if layer.name == name), None)
            self._layer = document.current_layer if theirs is None else theirs
        return self._layer

    def unlocked(self, document: CadDocument) -> tuple[int, ...]:
        """The selected entities that can be edited: those on locked layers
        are left out, and the command line says how many."""
        ids = self.ids(document)
        locked = {
            layer.name for layer in document.get_layers(count_objects=False) if layer.is_locked
        }
        if not locked:
            return ids
        free = tuple(e.id for e in document.get_entities(ids) if e.layer not in locked)
        if len(free) < len(ids):
            self._session.bus.publish(CommandMessage(locked_message(len(ids) - len(free))))
        return free


#: What a closed list keeps free at the ends of its name.
NAME_MARGINS = 4

#: The row that opens a dialog, the last of its list; no name equals it.
OPENS = object()


class _PropertyControl(_CurrentControl):
    """A list of one property (ADR 0060 D1): the current value, which a
    choice sets for new entities; with entities selected, the value they
    share, none shown where they differ, which a choice gives them all in
    one undo step."""

    #: The property's name in :class:`SelectedProperties`.
    PROPERTY = ""

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, parent)
        self._selected = selected
        #: What its rows were filled from; None: to be filled again.
        self._filled: object = None
        events.selection_changed.connect(self._on_selection_changed)
        events.options_changed.connect(self._on_options_changed)

    def retranslate(self) -> None:
        self._filled = None
        super().retranslate()

    def _on_options_changed(self, event: OptionsChanged) -> None:
        # Drawn in the theme's colors, and Default as wide as LWDEFAULT.
        if {"theme", "lineweight_default"} & set(event.keys):
            self._filled = None
            self.refresh()

    def refresh(self, event: Event | None = None) -> None:
        document = self._session.active
        if document is None or not document.is_open:
            self._filled = None
        else:
            source = self._source(document)
            if source is not None and source == self._filled:
                self._show_value(document)  # most changes leave its rows
                return
            self._filled = source
        super().refresh(event)

    def _source(self, document: CadDocument) -> object:
        """What its rows are filled from, to leave them while it is the
        same; None: filled on every change."""
        return None

    def initStyleOption(self, option: QStyleOptionComboBox) -> None:  # noqa: N802 (Qt API)
        """The closed list: a name too long beside its sample ends in …"""
        super().initStyleOption(option)
        room = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            option,
            QStyle.SubControl.SC_ComboBoxEditField,
            self,
        )
        width = room.width() - NAME_MARGINS
        if not option.currentIcon.isNull():
            width -= option.iconSize.width() + 4
        option.currentText = option.fontMetrics.elidedText(
            option.currentText, Qt.TextElideMode.ElideRight, max(width, 0)
        )

    def _on_selection_changed(self, event: SelectionChanged) -> None:
        document = self._session.active
        if document is not None and event.document_id == document.id and self.count():
            self._show_value(document)

    def _fill(self, document: CadDocument) -> None:
        self._fill_rows(document)
        self._show_value(document)

    def _show_value(self, document: CadDocument) -> None:
        shared = self._selected.shared(document)
        value = self._current(document) if shared is None else shared[self.PROPERTY]
        self.setCurrentIndex(-1 if value is None else self._index_of(value))

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet] | None:
        document = self._session.active
        value = self._chosen_value(index)
        if document is None or value is None:
            return None
        shared = self._selected.shared(document)
        if shared is None:
            return lambda document: self._make_current(document, value)
        if index == self._index_of(shared[self.PROPERTY]):
            return None  # they all have it already
        ids = self._selected.unlocked(document)
        if not ids:
            return None
        return lambda document: self._give(document, ids, value)

    def _chosen_value(self, index: int) -> Any:
        """What the entry at ``index`` stands for; None: nothing chosen."""
        return self.itemData(index)

    def _index_of(self, value: Any) -> int:
        return index_of(self, value)

    def _fill_rows(self, document: CadDocument) -> None:
        raise NotImplementedError

    def _current(self, document: CadDocument) -> Any:
        """The value new entities get."""
        raise NotImplementedError

    def _make_current(self, document: CadDocument, value: Any) -> CadChangeSet:
        raise NotImplementedError

    def _give(self, document: CadDocument, ids: tuple[int, ...], value: Any) -> CadChangeSet:
        raise NotImplementedError


class _StateDelegate(QStyledItemDelegate):
    """The layer list's rows; tells where a row's states are drawn."""

    def sample_rect(self, view: QAbstractItemView, index: QModelIndex) -> QRect:
        option = QStyleOptionViewItem()
        option.initFrom(view)
        option.rect = view.visualRect(index)
        option.decorationSize = view.iconSize()
        self.initStyleOption(option, index)
        return view.style().subElementRect(
            QStyle.SubElement.SE_ItemViewItemDecoration, option, view
        )


class CurrentLayerControl(_PropertyControl):
    """The layer new entities go to, chosen among the drawing's layers,
    each with its states and color; a frozen layer cannot be made current.
    With entities selected, theirs: a choice moves them there, and leaves
    the current layer as it was. A click on a state in the open list turns
    the layer on or off, freezes or thaws, locks or unlocks it, and the list
    stays open (ADR 0060 D3)."""

    PROPERTY = "layer"
    KEY = "ribbon.layer"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, selected, parent)
        self.setObjectName("ribbon_current_layer")
        self.setIconSize(LAYER_SAMPLE)
        self._layers: list[CadLayerInfo] = []
        #: The state pressed, until the button is released.
        self._pressed: tuple[int, str] | None = None
        self._states: _StateDelegate | None = None
        #: Whether its rows show each layer's color.
        self._colored = True
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current layer"))
        self.setAccessibleName(tr("Current layer"))
        super().retranslate()

    def refresh(self, event: Event | None = None) -> None:
        document = self._session.active
        if document is not None and document.is_open:
            # Counting each layer's objects goes through the whole drawing.
            layers = document.get_layers(count_objects=False)
            named = [(layer.id, layer.name) for layer in layers]
            if named != [(layer.id, layer.name) for layer in self._layers]:
                self._filled = None
            elif self._filled is not None:
                # In place: the list may be open.
                for row, (old, new) in enumerate(zip(self._layers, layers, strict=True)):
                    if _sampled(old) != _sampled(new):
                        self._show_states(row, new)
            self._layers = layers
        super().refresh(event)

    def _source(self, document: CadDocument) -> object:
        return document.id

    def _fill_rows(self, document: CadDocument) -> None:
        for row, layer in enumerate(self._layers):
            self.addItem(layer.name, layer.id)
            self._show_states(row, layer)

    def _show_states(self, row: int, layer: CadLayerInfo) -> None:
        self.setItemIcon(row, layer_sample(layer, self.devicePixelRatioF(), self._colored))
        states = [layer.name]
        if not layer.is_visible:
            states.append(tr("Off"))
        if layer.is_frozen:
            states.append(tr("Frozen"))
        if layer.is_locked:
            states.append(tr("Locked"))
        self.setItemData(row, ", ".join(states), Qt.ItemDataRole.AccessibleTextRole)

    def _show_value(self, document: CadDocument) -> None:
        super()._show_value(document)
        moves = bool(self._selected.ids(document))
        model = self.model()
        assert isinstance(model, QStandardItemModel)
        for row, layer in enumerate(self._layers):
            # A frozen one takes entities, but not as current.
            item, chosen = model.item(row), moves or not layer.is_frozen
            if item.isEnabled() != chosen:
                item.setEnabled(chosen)
                item.setToolTip("" if chosen else tr("A frozen layer cannot be current."))

    # The states, clicked in the open list

    def showPopup(self) -> None:  # noqa: N802 (Qt API)
        if self._states is None:
            # Not at start-up: asking for the list's view builds it.
            self._states = _StateDelegate(self)
            self.setItemDelegate(self._states)
            self.watch_view(self.view())
        super().showPopup()

    def watch_view(self, view: QAbstractItemView) -> None:
        # Asked before Qt's own filter, which closes the list on a release.
        view.viewport().installEventFilter(self)

    def show_samples(self, shown: bool) -> None:
        # The states stay: they are clicked.
        if shown != self._colored:
            self._colored = shown
            for row, layer in enumerate(self._layers):
                self._show_states(row, layer)

    def hidePopup(self) -> None:  # noqa: N802 (Qt API)
        super().hidePopup()
        self.show_samples(True)

    def _state_under(self, position: QPoint) -> tuple[int, str] | None:
        """The row and the state drawn at ``position`` of the open list."""
        index = self.view().indexAt(position)
        if self._states is None or not index.isValid():
            return None
        rect = self._states.sample_rect(self.view(), index)
        state = state_at(position.x() - rect.left()) if rect.left() <= position.x() else None
        return None if state is None else (index.row(), state)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        kind = event.type()
        if isinstance(event, QMouseEvent) and event.button() == Qt.MouseButton.LeftButton:
            under = self._state_under(event.position().toPoint())
            if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
                self._pressed = under
                return under is not None
            if kind == QEvent.Type.MouseButtonRelease and self._pressed is not None:
                pressed, self._pressed = self._pressed, None
                if under == pressed:
                    self._toggle(*pressed)
                return True
        elif isinstance(event, QHelpEvent):
            under = self._state_under(event.pos())
            if under is not None:
                viewport = self.view().viewport()
                QToolTip.showText(event.globalPos(), _state_help(under[1]), viewport)
                return True
        return super().eventFilter(watched, event)

    def _toggle(self, row: int, state: str) -> None:
        document = self._session.active
        if document is None:
            return
        layer = self._layers[row]
        if state == "visible":
            self._edit(document, lambda d: d.set_layer_visible(layer.id, not layer.is_visible))
        elif state == "frozen" and layer.id == document.current_layer.id:
            text = tr("The current layer cannot be frozen.")
            self._session.bus.publish(CommandMessage(text))
        elif state == "frozen":
            self._edit(document, lambda d: d.set_layer_frozen(layer.id, not layer.is_frozen))
        else:
            self._edit(document, lambda d: d.set_layer_locked(layer.id, not layer.is_locked))

    def _index_of(self, value: Any) -> int:
        """The row of a layer, by its name."""
        name = str(value).casefold()
        return next((i for i in range(self.count()) if self.itemText(i).casefold() == name), -1)

    def _current(self, document: CadDocument) -> str:
        return document.current_layer.name

    def _make_current(self, document: CadDocument, value: Any) -> CadChangeSet:
        return document.set_current_layer(int(value))

    def _give(self, document: CadDocument, ids: tuple[int, ...], value: Any) -> CadChangeSet:
        return document.set_entity_layer(ids, int(value))


def _sampled(layer: CadLayerInfo) -> tuple[object, ...]:
    """What a layer's row shows beside its name."""
    return layer.is_visible, layer.is_frozen, layer.is_locked, layer.color


def _state_help(state: str) -> str:
    return {
        "visible": tr("Turns the layer on or off."),
        "frozen": tr("Freezes or thaws the layer."),
        "locked": tr("Locks or unlocks the layer."),
    }[state]


class _LineControl(_PropertyControl):
    """A list whose rows show a line: ByLayer's as the layer's behind it,
    and a last row that opens a dialog."""

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        opens: Callable[[], object],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, selected, parent)
        self._opens = opens
        self.setIconSize(LINE_SAMPLE)
        #: What ByLayer's row shows now.
        self._by_layer: str | None = None

    def _fill(self, document: CadDocument) -> None:
        self._by_layer = None
        super()._fill(document)

    def _show_value(self, document: CadDocument) -> None:
        super()._show_value(document)
        value = self._layer_value(self._selected.layer(document))
        if value != self._by_layer:
            self._by_layer = value
            self.setItemIcon(0, self._sample(value))

    def _chosen_value(self, index: int) -> Any:
        if self.itemData(index) is OPENS:
            self._opens()
            return None
        return super()._chosen_value(index)

    def _layer_value(self, layer: CadLayerInfo) -> str:
        raise NotImplementedError

    def _sample(self, value: str) -> QIcon:
        raise NotImplementedError


class CurrentLinetypeControl(_LineControl):
    """The linetype new entities get (CELTYPE), or the selected ones have:
    ByLayer, ByBlock or one of the drawing's loaded linetypes, each with its
    line; and Other…, which opens the Linetype Manager."""

    PROPERTY = "linetype"
    KEY = "ribbon.linetype"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        opens: Callable[[], object],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, selected, opens, parent)
        self.setObjectName("ribbon_current_linetype")
        self._patterns: dict[str, tuple[Any, Any]] = {}
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current linetype"))
        self.setAccessibleName(tr("Current linetype"))
        super().retranslate()

    def _source(self, document: CadDocument) -> object:
        self._patterns = {
            name.casefold(): (tuple(pattern), tuple(items))
            for name, _description, pattern, items in document.get_linetype_definition_details()
        }
        return document.get_linetypes(), self._patterns

    def _fill_rows(self, document: CadDocument) -> None:
        # The core lists only the loaded linetypes, never ByLayer or ByBlock.
        for name in ("ByLayer", "ByBlock", *document.get_linetypes()):
            self.addItem(self._sample(name), current_text(name), name)
        self.addItem(tr("Other…"), OPENS)

    def _layer_value(self, layer: CadLayerInfo) -> str:
        return layer.linetype

    def _sample(self, value: str) -> QIcon:
        pattern, items = self._patterns.get(value.casefold(), ((), ()))
        return linetype_preview(pattern, items, LINE_SAMPLE.width())

    def _index_of(self, value: Any) -> int:
        name = str(value).casefold()
        rows = range(self.count())
        return next((i for i in rows if str(self.itemData(i)).casefold() == name), -1)

    def _current(self, document: CadDocument) -> str:
        return document.current_linetype

    def _make_current(self, document: CadDocument, value: Any) -> CadChangeSet:
        return document.set_current_linetype(str(value))

    def _give(self, document: CadDocument, ids: tuple[int, ...], value: Any) -> CadChangeSet:
        return document.set_entity_linetype(ids, str(value))


def index_of(combo: QComboBox, value: object) -> int:
    """The index of the entry holding ``value``, by equality; -1 if none."""
    return next((i for i in range(combo.count()) if combo.itemData(i) == value), -1)


#: The color list's last entry, which opens the color picker.
MORE_COLORS = "more"


def _by_text(value: str) -> str:
    """ByLayer and ByBlock in the user's language; anything else as it is."""
    return {"ByLayer": tr("ByLayer"), "ByBlock": tr("ByBlock")}.get(value, value)


class CurrentColorControl(_PropertyControl):
    """The color new entities get (CECOLOR), or the selected ones have:
    ByLayer, shown in the current layer's color or in theirs, ByBlock, the
    standard and recent colors, the one shown if it is none of them, and
    More colors…, which opens the color picker."""

    PROPERTY = "color"
    KEY = "ribbon.color"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, selected, parent)
        self.setObjectName("ribbon_current_color")
        self.setIconSize(QSize(SWATCH, SWATCH))
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current color"))
        self.setAccessibleName(tr("Current color"))
        super().retranslate()

    def _on_selection_changed(self, event: SelectionChanged) -> None:
        # Its rows depend on the color shown and on the layer behind
        # ByLayer: a dozen, filled again.
        document = self._session.active
        if document is not None and event.document_id == document.id:
            self.refresh()

    def _shown_color(self, document: CadDocument) -> CadColor | None:
        shared = self._selected.shared(document)
        color = document.current_color if shared is None else shared["color"]
        return color if isinstance(color, CadColor) else None

    def _fill_rows(self, document: CadDocument) -> None:
        self.addItem(
            swatch(self._selected.layer(document).color), tr("ByLayer"), CadColor.by_layer()
        )
        by_block = CadColor.by_block()
        self.addItem(swatch(by_block), tr("ByBlock"), by_block)
        colors = list(quick_color_choices())
        shown = self._shown_color(document)
        if shown is not None and shown.kind in ("index", "rgb") and shown not in colors:
            colors.append(shown)
        for color in colors:
            self.addItem(swatch(color), color_name(color), color)
        self.addItem(tr("More colors…"), MORE_COLORS)

    def _current(self, document: CadDocument) -> CadColor:
        return document.current_color

    def _chosen_value(self, index: int) -> CadColor | None:
        chosen = self.itemData(index)
        if chosen == MORE_COLORS:
            document = self._session.active
            picker = ColorPickerDialog(
                None if document is None else self._shown_color(document),
                document=document,
                parent=self,
            )
            if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
                return None
            chosen = picker.selected_color()
        if not isinstance(chosen, CadColor):
            return None
        remember_color(chosen)
        return chosen

    def _make_current(self, document: CadDocument, value: Any) -> CadChangeSet:
        return document.set_current_color(value)

    def _give(self, document: CadDocument, ids: tuple[int, ...], value: Any) -> CadChangeSet:
        return document.set_entity_color(ids, value)


class CurrentLineweightControl(_LineControl):
    """The lineweight new entities get (CELWEIGHT), or the selected ones
    have: ByLayer, ByBlock, Default or one of AutoCAD's standard
    lineweights, each a line of its width; and Lineweight Settings…, which
    opens them in Options."""

    PROPERTY = "lineweight"
    KEY = "ribbon.lineweight"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        opens: Callable[[], object],
        default_mm: Callable[[], float],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, selected, opens, parent)
        self.setObjectName("ribbon_current_lineweight")
        #: The width of Default (LWDEFAULT), in millimeters.
        self._default_mm = default_mm
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current lineweight"))
        self.setAccessibleName(tr("Current lineweight"))
        super().retranslate()

    def _source(self, document: CadDocument) -> object:
        return LINEWEIGHTS  # the same in every drawing

    def _fill_rows(self, document: CadDocument) -> None:
        for value in ("ByLayer", "ByBlock", *LINEWEIGHTS):
            self.addItem(self._sample(value), _by_text(lineweight_label(value)), value)
        self.addItem(tr("Lineweight Settings…"), OPENS)

    def _layer_value(self, layer: CadLayerInfo) -> str:
        return layer.lineweight

    def _sample(self, value: str) -> QIcon:
        return lineweight_sample(value, self._default_mm())

    def _current(self, document: CadDocument) -> str:
        return document.current_lineweight

    def _make_current(self, document: CadDocument, value: Any) -> CadChangeSet:
        return document.set_current_lineweight(str(value))

    def _give(self, document: CadDocument, ids: tuple[int, ...], value: Any) -> CadChangeSet:
        return document.set_entity_lineweight(ids, str(value))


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
        super().__init__("ribbon.visual_style", parent)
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


#: The heights a height list offers: those used last.
HEIGHTS_KEPT = 6


class TextDefaults(QObject):
    """What new texts take besides their style (ADR 0061 D7): the height
    and the multiline justification the text commands remember
    (``remembered``, the command context's), shared by every control that
    shows them. ``changed``: one of them changed, here or by a command."""

    changed = Signal()

    def __init__(self, remembered: MutableMapping[str, Any], events: QtEventBridge) -> None:
        super().__init__()
        self._remembered = remembered
        #: The heights used in this session, the last one first.
        self.used: list[float] = []
        self._known = self._now()
        events.command_finished.connect(self._after_command)
        # Esc ends TEXT once its lines are written: it remembers too.
        events.command_cancelled.connect(self._after_command)

    def _now(self) -> tuple[object, object]:
        return self._remembered.get(TEXT_HEIGHT), self._remembered.get(MTEXT_JUSTIFY)

    def _after_command(self, _event: object = None) -> None:
        if self._now() == self._known:
            return
        self._known = self._now()
        height = self._remembered.get(TEXT_HEIGHT)
        if height is not None:
            self.used = [height, *(h for h in self.used if h != height)][:HEIGHTS_KEPT]
        self.changed.emit()

    def height(self, document: CadDocument) -> float:
        """The height the next text of ``document`` takes, without a style
        that fixes it."""
        return float(self._remembered.get(TEXT_HEIGHT, document.text_size))

    def set_height(self, document: CadDocument, height: float) -> None:
        before = self.height(document)
        if not self.used:
            self.used = [before]
        self._remembered[TEXT_HEIGHT] = height
        self._after_command()

    @property
    def justification(self) -> str:
        return str(self._remembered.get(MTEXT_JUSTIFY, "TL"))

    @justification.setter
    def justification(self, key: str) -> None:
        self._remembered[MTEXT_JUSTIFY] = key
        self._after_command()


#: A style row's note, at its right: Annotative, or its fixed height.
NOTE_ROLE = Qt.ItemDataRole.UserRole + 1
#: A style list's last entry, which opens its manager.
MANAGE_STYLES = "manage"


class _NoteDelegate(QStyledItemDelegate):
    """A row's name with its note at the right, fainter."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        super().paint(painter, option, index)
        note = index.data(NOTE_ROLE)
        if not note:
            return
        selected = option.state & QStyle.StateFlag.State_Selected
        role = (
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.PlaceholderText
        )
        painter.save()
        painter.setPen(option.palette.color(role))
        painter.drawText(
            option.rect.adjusted(0, 0, -6, 0),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            str(note),
        )
        painter.restore()

    def sizeHint(  # noqa: N802 (Qt API)
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        size = super().sizeHint(option, index)
        note = index.data(NOTE_ROLE)
        if note:
            metrics = option.fontMetrics
            size.setWidth(size.width() + 18 + metrics.horizontalAdvance(str(note)))
        return size


class StylePeek(QFrame):
    """The look of the style under the pointer, beside the open list: its
    sample, name, font and height."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.ToolTip)
        section(self, "ribbon")
        # Not at start-up: the dialog's module comes with the first preview.
        from arqstudiocad.ui.text_styles_dialog import Preview

        self.setFrameShape(QFrame.Shape.Box)
        self.preview = Preview(self)
        self.name = QLabel(self)
        font = self.name.font()
        font.setBold(True)
        self.name.setFont(font)
        self.font_name = QLabel(self)
        self.height_text = QLabel(self)
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(4)
        for widget in (self.preview, self.name, self.font_name, self.height_text):
            column.addWidget(widget)

    def show_beside(self, document: CadDocument, name: str, view: QWidget) -> None:
        """Shows style ``name`` at the right of ``view``, or at its left
        where the screen ends."""
        style = document.text_style(name)
        if style is None:
            self.hide()
            return
        self.preview.show_style(style.font_family, style.width_factor, style.oblique)
        self.name.setText(style.name)
        self.font_name.setText(style.font_family or style.font_file)
        self.height_text.setText(
            tr("Fixed height: {height}", height=format_number(style.height))
            if style.height
            else tr("Height: the one you choose")
        )
        self.adjustSize()
        at = view.mapToGlobal(QPoint(view.width() + 4, 0))
        if at.x() + self.width() > view.screen().availableGeometry().right():
            at = view.mapToGlobal(QPoint(-4 - self.width(), 0))
        self.move(at)
        self.show()


class TextStyleControl(_CurrentControl):
    """The style new texts take (TEXTSTYLE), chosen among the drawing's,
    the one under the pointer previewed beside the list; and Text Styles…,
    which opens the manager (STYLE)."""

    KEY = "ribbon.text_style"
    #: It ran a command: the panel that holds it closes.
    ran = Signal()

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        manage: Callable[[], object],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, parent)
        self.setObjectName("ribbon_text_style")
        self._manage = manage
        #: What the list was filled with: most changes leave it as it is.
        self._filled: tuple[object, ...] | None = None
        self.peek: StylePeek | None = None
        self.setItemDelegate(_NoteDelegate(self))
        self.highlighted.connect(self._peek_at)
        self.retranslate()

    def title(self) -> str:
        return tr("Style")

    def retranslate(self) -> None:
        self.setToolTip(tr("Current text style"))
        self.setAccessibleName(tr("Current text style"))
        self._filled = None
        super().retranslate()

    def refresh(self, event: Event | None = None) -> None:
        document = self._session.active
        now = (
            None
            if document is None or not document.is_open
            else (document.id, document.current_text_style(), *document.text_styles())
        )
        if now is not None and now == self._filled:
            index = self.findData(document.current_text_style() if document is not None else "")
            self.setCurrentIndex(index)
            return
        self._filled = now
        super().refresh(event)

    def _fill(self, document: CadDocument) -> None:
        for name in document.text_styles():
            self.addItem(name, name)
        self.insertSeparator(self.count())
        self.addItem(tr("Text Styles…"), MANAGE_STYLES)
        self.setCurrentIndex(self.findData(document.current_text_style()))

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet] | None:
        # The last entry by its place: a style may be named as its data.
        if index == self.count() - 1:
            self.ran.emit()
            self._manage()
            return None
        name = str(self.itemData(index))
        document = self._session.active
        if document is not None and name == document.current_text_style():
            return None
        return lambda document: document.set_current_text_style(name)

    def showPopup(self) -> None:  # noqa: N802 (Qt API)
        document = self._session.active
        if document is not None and document.is_open:
            # Asked as the list opens: a style's settings are not needed before.
            for index in range(self.count() - 2):
                style = document.text_style(str(self.itemData(index)))
                note = ""
                if style is not None and style.annotative:
                    note = tr("Annotative")
                elif style is not None and style.height:
                    note = format_number(style.height)
                self.setItemData(index, note, NOTE_ROLE)
        super().showPopup()
        self._peek_at(self.currentIndex())

    def hidePopup(self) -> None:  # noqa: N802 (Qt API)
        if self.peek is not None:
            self.peek.hide()
        super().hidePopup()

    def _peek_at(self, index: int) -> None:
        document = self._session.active
        view = self.view()
        if document is None or not document.is_open or not view.isVisible():
            return
        if not 0 <= index < self.count() - 2:
            if self.peek is not None:
                self.peek.hide()
            return
        if self.peek is None:
            self.peek = StylePeek(self)
        self.peek.show_beside(document, str(self.itemData(index)), view)


class TextHeightControl(_CurrentControl):
    """The height new texts take (TEXTSIZE), typed or chosen among those
    used last; disabled, showing it, while the current style fixes one."""

    KEY = "ribbon.text_height"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        defaults: TextDefaults,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, parent)
        self.setObjectName("ribbon_text_height")
        self._defaults = defaults
        self.setEditable(True)
        #: Where a height is typed.
        self.field = QLineEdit(self)
        self.setLineEdit(self.field)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        # Qt takes None (no completer); the PySide6 stubs do not say so.
        self.setCompleter(None)  # type: ignore[arg-type]
        self.field.editingFinished.connect(self._typed)
        defaults.changed.connect(self.refresh)
        self.retranslate()

    def title(self) -> str:
        return tr("Height")

    def retranslate(self) -> None:
        self.setAccessibleName(tr("Text height"))
        super().retranslate()

    def refresh(self, event: Event | None = None) -> None:
        if event is not None and self.field.hasFocus() and self.field.isModified():
            return  # being typed: an unrelated change keeps it
        super().refresh(event)
        document = self._session.active
        fixed = 0.0
        if document is not None and document.is_open:
            fixed = text_style_height(document)
        self.setEnabled(self.count() > 0 and not fixed)
        self._fixed_by = document.current_text_style() if fixed and document is not None else ""
        self.setToolTip(self.help_note() or tr("Text height"))

    def help_note(self) -> str:
        """Why it is off, for its popup too: the style fixes the height."""
        if not self._fixed_by:
            return ""
        return tr("Text height, set by the style {name}", name=self._fixed_by)

    def _fill(self, document: CadDocument) -> None:
        shown = text_style_height(document) or self._defaults.height(document)
        for height in dict.fromkeys((shown, *self._defaults.used)):
            self.addItem(format_number(height), height)
        self.setCurrentIndex(0)

    def _on_activated(self, index: int) -> None:
        if not self._filling and index >= 0:
            self._set(float(self.itemData(index)))

    def _typed(self) -> None:
        if not self.field.isModified():
            return
        self.field.setModified(False)
        text = self.currentText().strip()
        height = parse_number(text)
        if height is None or not math.isfinite(height) or height <= 0:
            self._session.bus.publish(
                CommandMessage(tr("{text} is not a text height: a number above 0.", text=text))
            )
            self.refresh()
            return
        self._set(height)

    def _set(self, height: float) -> None:
        document = self._session.active
        if document is not None and height != self._defaults.height(document):
            self._defaults.set_height(document, height)
        self.refresh()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        # Enter was heard by the field; it must not reach the panel's menu,
        # which would close. Esc gives the height back, then closes it.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and self.field.isModified():
            self.field.setModified(False)
            self.refresh()
            event.accept()
            return
        super().keyPressEvent(event)


class TextJustifyControl(_CurrentControl):
    """The justification new multiline texts take."""

    KEY = "ribbon.text_justify"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        defaults: TextDefaults,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, parent)
        self.setObjectName("ribbon_text_justify")
        self._defaults = defaults
        defaults.changed.connect(self.refresh)
        self.retranslate()

    def title(self) -> str:
        return tr("Justification")

    def retranslate(self) -> None:
        self.setToolTip(tr("Multiline text justification"))
        self.setAccessibleName(tr("Multiline text justification"))
        self.clear()  # its rows are the language's
        super().retranslate()

    def refresh(self, event: Event | None = None) -> None:
        document = self._session.active
        is_open = document is not None and document.is_open
        if is_open and self.count():
            self.setCurrentIndex(self.findData(self._defaults.justification))
        else:
            super().refresh(event)

    def _fill(self, document: CadDocument) -> None:
        for key in JUSTIFICATIONS:
            self.addItem(justification_label(key), key)
        self.setCurrentIndex(self.findData(self._defaults.justification))

    def _on_activated(self, index: int) -> None:
        if not self._filling and index >= 0:
            self._defaults.justification = str(self.itemData(index))


class DimensionStyleControl(_CurrentControl):
    """The dimension style (DIMSTYLE, ADR 0059 delivery 8), as AutoCAD's
    list: with dimensions selected, theirs (blank when they differ), and a
    choice gives it to them; otherwise the current style, which a choice
    makes current. Its last entry opens the Dimension Style Manager."""

    KEY = "ribbon.dimension_style"
    #: It ran a command: the panel that holds it closes.
    ran = Signal()

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        manage: Callable[[], object],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, parent)
        self.setObjectName("ribbon_dimension_style")
        self._manage = manage
        events.selection_changed.connect(self.refresh)
        self.retranslate()

    def title(self) -> str:
        return tr("Style")

    def retranslate(self) -> None:
        self.setToolTip(tr("Dimension style"))
        self.setAccessibleName(tr("Dimension style"))
        super().retranslate()

    def selected_dimensions(self, document: CadDocument) -> list[int]:
        """The dimensions among the drawing's selected entities."""
        return [
            entity_id
            for entity_id in self._session.selection(document)
            if document.dimension(entity_id) is not None
        ]

    def _fill(self, document: CadDocument) -> None:
        for name in document.dimension_styles():
            self.addItem(name, name)
        self.insertSeparator(self.count())
        self.addItem(tr("Manage Dimension Styles…"), MANAGE_STYLES)
        dimensions = self.selected_dimensions(document)
        styles = {document.dimension(i).style for i in dimensions}  # type: ignore[union-attr]
        if not dimensions:
            self.setCurrentIndex(self.findData(document.current_dimension_style()))
        elif len(styles) == 1:
            self.setCurrentIndex(self.findData(styles.pop()))
        else:
            self.setCurrentIndex(-1)  # *Varies*: AutoCAD leaves it blank

    def _choose(self, index: int) -> Callable[[CadDocument], CadChangeSet] | None:
        # The last entry by its place: a style may be named as its data.
        if index == self.count() - 1:
            self.ran.emit()
            self._manage()
            return None
        name = str(self.itemData(index))
        document = self._session.active
        if document is None:
            return None
        dimensions = self.selected_dimensions(document)
        if dimensions:
            return lambda document: document.set_dimension_property(dimensions, "style", name)
        if name == document.current_dimension_style():
            return None
        return lambda document: document.set_current_dimension_style(name)


class DimensionAssociativeControl(QToolButton):
    """Whether new dimensions follow what they measure (DIMASSOC 2) or not
    (1), as AutoCAD's Annotate tab switches it; one undo step. An icon
    that stays pressed while they do (ADR 0067 D1)."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._session = session
        self.setObjectName("ribbon_dimension_associative")
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
        # Pressed as the ribbon's other switches show it.
        self.setStyleSheet(toggle_focus_style())
        self.clicked.connect(self._on_clicked)
        events.active_document_changed.connect(self.refresh)
        events.document_changed.connect(self.refresh)
        self._themed()
        self.retranslate()

    def _themed(self) -> None:
        dark = self.palette().window().color().lightness() < 128
        self.setIcon(command_icon("DIMASSOC", "dark" if dark else "light"))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt's name)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self._themed()
        super().changeEvent(event)

    def title(self) -> str:
        return tr("Associative")

    def retranslate(self) -> None:
        self.setText(tr("Associative"))
        self.setToolTip(tr("New dimensions follow what they measure (DIMASSOC 2)"))
        self.setAccessibleName(tr("Associative"))
        self.refresh()

    def refresh(self, event: Event | None = None) -> None:
        document = self._session.active
        is_open = document is not None and document.is_open
        self.setEnabled(is_open)
        self.blockSignals(True)
        self.setChecked(is_open and document.dimension_associativity == 2)  # type: ignore[union-attr]
        self.blockSignals(False)

    def _on_clicked(self, checked: bool) -> None:
        document = self._session.active
        if document is None or not document.is_open:
            return
        value = 2 if checked else 1
        try:
            self._session.edit(document, lambda doc: doc.set_dimension_associativity(value))
        except CadError as error:
            self._session.bus.publish(CommandMessage(tr("Error: {message}", message=str(error))))
        self.refresh()


#: The side of a style's picture in the ribbon's list, in logical pixels.
STYLE_ICON = 16


def ribbon_controls(
    session: Session,
    events: QtEventBridge,
    viewport: Callable[[], ViewControl | None] = lambda: None,
    remembered: MutableMapping[str, Any] | None = None,
    manage_text_styles: Callable[[], object] = lambda: None,
    manage_dimension_styles: Callable[[], object] = lambda: None,
    manage_linetypes: Callable[[], object] = lambda: None,
    lineweight_settings: Callable[[], object] = lambda: None,
    default_lineweight: Callable[[], float] = lambda: LINEWEIGHT_DEFAULT_MM,
) -> Mapping[str, ControlFactory]:
    """What builds each ribbon control, for the window's ribbons; the
    visual style's shows the viewport ``viewport`` gives, the text's
    height and justification what the commands keep in ``remembered``;
    ``manage_text_styles`` opens Text Styles, ``manage_dimension_styles``
    the Dimension Style Manager, ``manage_linetypes`` the Linetype Manager
    and ``lineweight_settings`` their settings; ``default_lineweight`` is
    LWDEFAULT, in millimeters."""
    defaults = TextDefaults(remembered if remembered is not None else {}, events)
    selected = SelectedProperties(session, events)
    return {
        TEXT_STYLE: lambda: TextStyleControl(session, events, manage_text_styles),
        TEXT_HEIGHT_CONTROL: lambda: TextHeightControl(session, events, defaults),
        TEXT_JUSTIFY: lambda: TextJustifyControl(session, events, defaults),
        DIMENSION_STYLE: lambda: DimensionStyleControl(session, events, manage_dimension_styles),
        DIMENSION_ASSOCIATIVE: lambda: DimensionAssociativeControl(session, events),
        VISUAL_STYLE: lambda: VisualStyleControl(session, events, viewport),
        CURRENT_LAYER: lambda: CurrentLayerControl(session, events, selected),
        CURRENT_LINETYPE: lambda: CurrentLinetypeControl(
            session, events, selected, manage_linetypes
        ),
        CURRENT_COLOR: lambda: CurrentColorControl(session, events, selected),
        CURRENT_LINEWEIGHT: lambda: CurrentLineweightControl(
            session, events, selected, lineweight_settings, default_lineweight
        ),
    }
