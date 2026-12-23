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
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QKeyEvent, QPainter, QPalette, QStandardItemModel
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QLabel,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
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
from arqstudiocad.core import CadChangeSet, CadColor, CadDocument, CadError
from arqstudiocad.events import (
    CommandMessage,
    DocumentChanged,
    Event,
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
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.panel_style import toggle_focus_style
from arqstudiocad.ui.ribbon import ControlFactory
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
        #: What a change just erased, still in the selection while the
        #: change is told.
        self._erased: frozenset[int] = frozenset()
        # Connected before the lists, which are made later: they always
        # find this up to date.
        events.active_document_changed.connect(self._forget)
        events.document_changed.connect(self._forget)
        events.selection_changed.connect(self._forget)

    def _forget(self, event: Event | None = None) -> None:
        self._shared = None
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
        events.selection_changed.connect(self._on_selection_changed)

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


class CurrentLayerControl(_PropertyControl):
    """The layer new entities go to, chosen among the drawing's layers,
    each with its color; a frozen layer cannot be made current. With
    entities selected, theirs: a choice moves them there, and leaves the
    current layer as it was."""

    PROPERTY = "layer"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, selected, parent)
        self.setObjectName("ribbon_current_layer")
        self.setIconSize(QSize(SWATCH, SWATCH))
        self._frozen: list[int] = []
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current layer"))
        self.setAccessibleName(tr("Current layer"))
        super().retranslate()

    def _fill_rows(self, document: CadDocument) -> None:
        self._frozen = []
        # Counting each layer's objects goes through the whole drawing.
        for layer in document.get_layers(count_objects=False):
            if layer.is_frozen:
                self._frozen.append(self.count())
            self.addItem(swatch(layer.color), layer.name, layer.id)

    def _show_value(self, document: CadDocument) -> None:
        super()._show_value(document)
        moves = bool(self._selected.ids(document))
        model = self.model()
        assert isinstance(model, QStandardItemModel)
        for row in self._frozen:  # it takes entities, but not as current
            item = model.item(row)
            item.setEnabled(moves)
            item.setToolTip("" if moves else tr("A frozen layer cannot be current."))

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


class CurrentLinetypeControl(_PropertyControl):
    """The linetype new entities get (CELTYPE), or the selected ones have:
    ByLayer, ByBlock or one of the drawing's loaded linetypes."""

    PROPERTY = "linetype"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, selected, parent)
        self.setObjectName("ribbon_current_linetype")
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current linetype"))
        self.setAccessibleName(tr("Current linetype"))
        super().retranslate()

    def _fill_rows(self, document: CadDocument) -> None:
        # The core lists only the loaded linetypes, never ByLayer or ByBlock.
        for name in ("ByLayer", "ByBlock", *document.get_linetypes()):
            self.addItem(current_text(name), name)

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

    def _layer_color(self, document: CadDocument) -> CadColor:
        """The color ByLayer stands for: the selected entities' layer's,
        or the current one's."""
        shared = self._selected.shared(document)
        name = None if shared is None else shared["layer"]
        if name is not None:
            for layer in document.get_layers(count_objects=False):
                if layer.name == name:
                    return layer.color
        return document.current_layer.color

    def _fill_rows(self, document: CadDocument) -> None:
        self.addItem(swatch(self._layer_color(document)), tr("ByLayer"), CadColor.by_layer())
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
                None if document is None else self._shown_color(document), parent=self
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


class CurrentLineweightControl(_PropertyControl):
    """The lineweight new entities get (CELWEIGHT): ByLayer, ByBlock,
    Default or one of AutoCAD's standard lineweights. With entities
    selected it shows theirs, disabled: the core cannot set it yet
    (ADR 0060 D2, delivery 2)."""

    PROPERTY = "lineweight"

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        selected: SelectedProperties,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, selected, parent)
        self.setObjectName("ribbon_current_lineweight")
        self.refresh()

    def retranslate(self) -> None:
        self.setToolTip(tr("Current lineweight"))
        self.setAccessibleName(tr("Current lineweight"))
        super().retranslate()

    def refresh(self, event: Event | None = None) -> None:
        super().refresh(event)
        self._allow()

    def _on_selection_changed(self, event: SelectionChanged) -> None:
        super()._on_selection_changed(event)
        self._allow()

    def _allow(self) -> None:
        document = self._session.active
        selecting = document is not None and document.is_open and self._selected.ids(document)
        self.setEnabled(self.count() > 0 and not selecting)

    def _fill_rows(self, document: CadDocument) -> None:
        for value in ("ByLayer", "ByBlock", *LINEWEIGHTS):
            self.addItem(_by_text(lineweight_label(value)), value)

    def _current(self, document: CadDocument) -> str:
        return document.current_lineweight

    def _make_current(self, document: CadDocument, value: Any) -> CadChangeSet:
        return document.set_current_lineweight(str(value))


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
) -> Mapping[str, ControlFactory]:
    """What builds each ribbon control, for the window's ribbons; the
    visual style's shows the viewport ``viewport`` gives, the text's
    height and justification what the commands keep in ``remembered``;
    ``manage_text_styles`` opens Text Styles, ``manage_dimension_styles``
    the Dimension Style Manager."""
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
        CURRENT_LINETYPE: lambda: CurrentLinetypeControl(session, events, selected),
        CURRENT_COLOR: lambda: CurrentColorControl(session, events, selected),
        CURRENT_LINEWEIGHT: lambda: CurrentLineweightControl(session, events, selected),
    }
