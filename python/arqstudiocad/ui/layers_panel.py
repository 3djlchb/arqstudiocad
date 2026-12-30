"""The layers panel (ADR 0013, D5.6), opened by the LAYER command.

A table of the active drawing's layers: current, name, on, frozen, locked,
color, linetype, lineweight, transparency, object count, description and plotted. Every change goes
through the session, so it is one undo step, reaches the viewport and the
other panels by events, and a refused change (freezing the current layer…) is
reported on the command line.

While a viewport of a layout is entered or selected, a column more says which
layers are frozen in it, and freezes them there alone (ADR 0072 D8).
"""

from collections.abc import Callable
from functools import cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadChangeSet, CadColor, CadDocument, CadError, CadLayerInfo
from arqstudiocad.events import CommandMessage, DocumentChanged, Event
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import chosen_viewports
from arqstudiocad.paths import icons_dir
from arqstudiocad.session import Session
from arqstudiocad.ui.color_picker import (
    ColorPickerDialog,
    recent_colors,
    remember_color,
)
from arqstudiocad.ui.color_picker import color_name as color_name
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.fitted_columns import fit_columns_to_content
from arqstudiocad.ui.interface_font import dress
from arqstudiocad.ui.linetype_preview import linetype_preview
from arqstudiocad.ui.panel_style import (
    apply_data_view_style,
    apply_panel_action_style,
    steady_icon,
)
from arqstudiocad.ui.popup import popup

(
    CURRENT,
    NAME,
    ON,
    FROZEN,
    FROZEN_HERE,
    LOCKED,
    PLOT,
    COLOR,
    LINETYPE,
    LINEWEIGHT,
    TRANSPARENCY,
    OBJECTS,
    DESCRIPTION,
) = COLUMNS = range(13)
LAYER_ID = Qt.ItemDataRole.UserRole

#: A linetype's dashes, and its texts and shapes.
type _Pattern = tuple[
    tuple[float, ...],
    tuple[tuple[int, str, str, str, float, float, str, float, float], ...],
]
#: What a row shows: its layer, whether it is the current one, its linetype.
type _Row = tuple[CadLayerInfo, bool, _Pattern]
#: The columns as wide as what they say, and what of a layer that is.
_SAID = {
    NAME: "name",
    COLOR: "color",
    LINETYPE: "linetype",
    LINEWEIGHT: "lineweight",
    TRANSPARENCY: "transparency",
    OBJECTS: "object_count",
    DESCRIPTION: "description",
}

#: A layer's lineweights to choose from, as AutoCAD lists them.
LINEWEIGHTS = (
    "Default",
    "0.00 mm",
    "0.05 mm",
    "0.09 mm",
    "0.13 mm",
    "0.15 mm",
    "0.18 mm",
    "0.20 mm",
    "0.25 mm",
    "0.30 mm",
    "0.35 mm",
    "0.40 mm",
    "0.50 mm",
    "0.53 mm",
    "0.60 mm",
    "0.70 mm",
    "0.80 mm",
    "0.90 mm",
    "1.00 mm",
    "1.06 mm",
    "1.20 mm",
    "1.40 mm",
    "1.58 mm",
    "2.00 mm",
    "2.11 mm",
)


def layer_state_icon(name: str) -> QIcon:
    """A layer state's icon, drawn for the active theme (maintainer,
    2026-12-07): each theme's folder holds the same names in its colors."""
    dark = QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
    return _themed_icon("dark-themes" if dark else "clear-themes", name)


@cache
def _themed_icon(folder: str, name: str) -> QIcon:
    return QIcon(str(icons_dir() / "icons_layers" / folder / name))


def _lock_state_icon(locked: bool) -> QIcon:
    return layer_state_icon("lock-on.svg" if locked else "lock-off.svg")


def quick_color_choices() -> tuple[CadColor, ...]:
    """Standard colors followed by distinct colors used recently this session."""
    standard = tuple(CadColor.from_index(index) for index in range(1, 10))
    recent = tuple(color for color in recent_colors() if color not in standard)
    return (*standard, *recent)


def swatch(color: CadColor) -> QIcon:
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(*color.display_rgb()))
    return steady_icon(pixmap)


def lineweight_label(value: str) -> str:
    if value == "Default":
        return tr("Default")
    if not value.endswith(" mm"):
        return value
    number, _unit = value.split(" ", maxsplit=1)
    return tr("{value} mm", value=number)


class LayersPanel(QDockWidget):
    """The active drawing's layers."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("layers_panel")
        self._session = session
        self._filling = False
        #: The viewports whose layers are seen, and those frozen in them all.
        self._viewports: list[int] = []
        self._frozen_here: frozenset[int] = frozenset()
        #: What each row shows, so that only those that change are filled.
        self._rows: list[_Row | None] = []
        self._linetype_patterns: dict[str, _Pattern] = {}

        self.new_button = QPushButton()
        self.delete_button = QPushButton()
        self.current_button = QPushButton()
        self.new_button.clicked.connect(self.new_layer)
        self.delete_button.clicked.connect(self.delete_selected)
        self.current_button.clicked.connect(self.set_selected_current)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(2, 2, 2, 3)
        buttons.setSpacing(4)
        for button in (self.new_button, self.delete_button, self.current_button):
            apply_panel_action_style(button)
            buttons.addWidget(button)
        buttons.addStretch(1)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        apply_data_view_style(self.table, row_height=25)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(self._on_double_click)
        self.table.cellClicked.connect(self._on_click)

        body = self._body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        layout.addLayout(buttons)
        layout.addWidget(self.table, 1)
        self.setWidget(body)

        events.active_document_changed.connect(self.refresh)
        events.document_changed.connect(self._on_document_changed)
        events.selection_changed.connect(self._show_viewports)
        events.viewports_changed.connect(self._show_viewports)
        self.retranslate()

    def restyle(self) -> None:
        """Rebuilds palette-based styles when the application theme changes."""
        self._rows.clear()
        apply_data_view_style(self.table, row_height=25)
        for button in (self.new_button, self.delete_button, self.current_button):
            apply_panel_action_style(button)
        self.refresh()

    # Reading the drawing

    def retranslate(self) -> None:
        self._rows.clear()
        self.setWindowTitle(tr("Layers"))
        self.new_button.setText(tr("New"))
        self.delete_button.setText(tr("Delete"))
        self.current_button.setText(tr("Set current"))
        self.table.setHorizontalHeaderLabels(
            [
                tr("Current"),
                tr("Name"),
                tr("On"),
                tr("Frozen"),
                tr("Frozen in Viewport"),
                tr("Locked"),
                tr("Plot"),
                tr("Color"),
                tr("Linetype"),
                tr("Lineweight"),
                tr("Transparency"),
                tr("Layer objects"),
                tr("Description"),
            ]
        )
        self.refresh()

    def refresh(self, event: Event | None = None) -> None:
        """Brings the table to the active drawing: the rows that changed, as
        filling one takes some 3 ms on the reference machine."""
        document = self._session.active
        layers = [] if document is None else document.get_layers()
        current = None if document is None else document.current_layer.id
        details = [] if document is None else document.get_linetype_definition_details()
        self._linetype_patterns = {
            name.casefold(): (tuple(pattern), tuple(complex))
            for name, _description, pattern, complex in details
        }
        if self._read_viewports():
            self._fill_frozen_here()
        shown = self._rows
        self._rows = [
            (layer, layer.id == current, self._pattern_of(layer.linetype)) for layer in layers
        ]
        shown.extend([None] * (len(layers) - len(shown)))
        changed = [row for row, now in enumerate(self._rows) if now != shown[row]]
        self._body.setEnabled(document is not None)
        if not changed and self.table.rowCount() == len(layers):
            return
        self._filling = True
        try:
            self.table.setRowCount(len(layers))
            for row in changed:
                self._fill_row(row, layers[row], layers[row].id == current)
        finally:
            self._filling = False
        dress(self.table)
        # Measuring one goes through all its rows.
        before = [shown[row] for row in changed]
        whole = None in before or len(shown) > len(layers)
        fit_columns_to_content(self.table, None if whole else self._widened(changed, before))

    def _widened(self, changed: list[int], before: list[_Row | None]) -> list[int]:
        """The columns whose words are others than ``before``."""
        pairs = [(self._rows[row], old) for row, old in zip(changed, before, strict=True)]
        return [
            column
            for column, what in _SAID.items()
            if any(
                now is None or old is None or getattr(now[0], what) != getattr(old[0], what)
                for now, old in pairs
            )
        ]

    def _pattern_of(self, linetype: str) -> "_Pattern":
        return self._linetype_patterns.get(linetype.casefold(), ((), ()))

    def _read_viewports(self) -> bool:
        """The viewports entered or selected, and what is frozen in them;
        whether that changed."""
        document = self._session.active
        open_one = document if document is not None and document.is_open else None
        viewports = [] if open_one is None else chosen_viewports(self._session, open_one)
        ids = [viewport.id for viewport in viewports]
        each = [frozenset(viewport.frozen_layers) for viewport in viewports]
        frozen = frozenset.intersection(*each) if each else frozenset[int]()
        self.table.setColumnHidden(FROZEN_HERE, not ids)
        if (ids, frozen) == (self._viewports, self._frozen_here):
            return False
        self._viewports, self._frozen_here = ids, frozen
        return True

    def _show_viewports(self, _event: Event) -> None:
        if self._read_viewports():
            self._fill_frozen_here()
            fit_columns_to_content(self.table)

    def _fill_frozen_here(self) -> None:
        self._filling = True
        try:
            for row in range(self.table.rowCount()):
                item = self.table.item(row, FROZEN_HERE)
                if item is not None:
                    item.setIcon(self._here_icon(int(item.data(LAYER_ID))))
        finally:
            self._filling = False

    def _here_icon(self, layer_id: int) -> QIcon:
        frozen = layer_id in self._frozen_here
        return layer_state_icon("viewport-sun-on.svg" if frozen else "viewport-sun-off.svg")

    def _fill_row(self, row: int, layer: CadLayerInfo, current: bool) -> None:
        def cell(text: str = "", editable: bool = False) -> QTableWidgetItem:
            item = QTableWidgetItem(text)
            item.setData(LAYER_ID, layer.id)
            flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
            if editable:
                flags |= Qt.ItemFlag.ItemIsEditable
            item.setFlags(flags)
            return item

        color = cell(color_name(layer.color))
        color.setIcon(swatch(layer.color))
        current_item = cell()
        current_item.setIcon(
            layer_state_icon("layer-state-on.svg" if current else "layer-state-off.svg")
        )
        self.table.setItem(row, CURRENT, current_item)
        self.table.setItem(row, NAME, cell(layer.name, editable=True))
        visibility_item = cell()
        visibility_item.setIcon(
            layer_state_icon("bulb-on.svg" if layer.is_visible else "bulb-off.svg")
        )
        self.table.setItem(row, ON, visibility_item)
        frozen_item = cell()
        frozen_item.setIcon(layer_state_icon("sun-on.svg" if layer.is_frozen else "sun-off.svg"))
        self.table.setItem(row, FROZEN, frozen_item)
        here_item = cell()
        here_item.setIcon(self._here_icon(layer.id))
        self.table.setItem(row, FROZEN_HERE, here_item)
        locked_item = cell()
        locked_item.setIcon(_lock_state_icon(layer.is_locked))
        self.table.setItem(row, LOCKED, locked_item)
        plot_item = cell()
        plot_item.setIcon(
            layer_state_icon("printer-on.svg" if layer.is_plottable else "printer-off.svg")
        )
        self.table.setItem(row, PLOT, plot_item)
        self.table.setItem(row, COLOR, color)
        linetype_item = cell(layer.linetype)
        pattern, complex = self._pattern_of(layer.linetype)
        self.table.setItem(row, LINETYPE, linetype_item)
        preview = QLabel()
        preview.setPixmap(linetype_preview(pattern, complex).pixmap(64, 16))
        preview.setFixedSize(64, 18)
        preview.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        linetype_cell = QWidget(self.table)
        linetype_layout = QHBoxLayout(linetype_cell)
        linetype_layout.setContentsMargins(4, 0, 5, 0)
        linetype_layout.setSpacing(4)
        linetype_layout.addWidget(QLabel(layer.linetype, linetype_cell))
        linetype_layout.addStretch(1)
        linetype_layout.addWidget(preview)
        linetype_cell.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.table.setCellWidget(row, LINETYPE, linetype_cell)
        self.table.setItem(row, LINEWEIGHT, cell(lineweight_label(layer.lineweight)))
        self.table.setItem(row, TRANSPARENCY, cell(layer.transparency))
        count = cell(str(layer.object_count))
        count.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.table.setItem(row, OBJECTS, count)
        description = cell(layer.description)
        description.setToolTip(layer.description)
        self.table.setItem(row, DESCRIPTION, description)

    def _on_document_changed(self, event: DocumentChanged) -> None:
        changes = event.changes
        tables = changes.layers_created or changes.layers_modified or changes.layers_deleted
        if (
            tables
            or changes.document_changed
            or changes.created
            or changes.modified
            or changes.deleted
            or changes.blocks_created
            or changes.blocks_modified
            or changes.blocks_deleted
        ):
            self.refresh()

    # Changing the drawing

    def layer_id_at(self, row: int) -> int | None:
        item = self.table.item(row, NAME)
        return None if item is None else int(item.data(LAYER_ID))

    def selected_layer_id(self) -> int | None:
        rows = self.table.selectionModel().selectedRows()
        return self.layer_id_at(rows[0].row()) if rows else None

    def new_layer(self) -> int | None:
        """Creates Layer1, Layer2… (the first free name) and starts editing
        its name."""
        document = self._session.active
        if document is None:
            return None
        taken = {layer.name.upper() for layer in document.get_layers()}
        number = 1
        while tr("Layer{number}", number=number).upper() in taken:
            number += 1
        name = tr("Layer{number}", number=number)
        created: list[int] = []

        def create(d: CadDocument) -> CadChangeSet:
            layer_id, changes = d.create_layer(name)
            created.append(layer_id)
            return changes

        if not self._edit(create) or not created:
            return None
        for row in range(self.table.rowCount()):
            if self.layer_id_at(row) == created[0]:
                self.table.selectRow(row)
                item = self.table.item(row, NAME)
                if item is not None:
                    self.table.editItem(item)
        return created[0]

    def delete_selected(self) -> None:
        layer_id = self.selected_layer_id()
        if layer_id is not None:
            self._edit(lambda d: d.delete_layer(layer_id))

    def set_selected_current(self) -> None:
        layer_id = self.selected_layer_id()
        if layer_id is not None:
            self._edit(lambda d: d.set_current_layer(layer_id))

    def set_color(self, layer_id: int, color: CadColor) -> None:
        if self._edit(lambda d: d.set_layer_color(layer_id, color)):
            remember_color(color)

    def set_linetype(self, layer_id: int, name: str) -> None:
        self._edit(lambda d: d.set_layer_linetype(layer_id, name))

    def set_lineweight(self, layer_id: int, value: str) -> None:
        self._edit(lambda d: d.set_layer_lineweight(layer_id, value))

    def set_transparency(self, layer_id: int, percent: int) -> None:
        self._edit(lambda d: d.set_layer_transparency(layer_id, percent))

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != NAME:
            return
        # What was typed is not what the layer is called until it is accepted.
        self._rows[item.row()] = None
        layer_id = int(item.data(LAYER_ID))
        name = item.text().strip()
        self._edit(lambda d: d.rename_layer(layer_id, name))

    def _on_double_click(self, row: int, column: int) -> None:
        if column == CURRENT:
            layer_id = self.layer_id_at(row)
            if layer_id is not None:
                self._edit(lambda d: d.set_current_layer(layer_id))

    def _on_click(self, row: int, column: int) -> None:
        layer_id = self.layer_id_at(row)
        if layer_id is None:
            return
        if column == CURRENT:
            self._edit(lambda d: d.set_current_layer(layer_id))
            return
        if column == ON:
            document = self._session.active
            if document is not None:
                visible = document.get_layer(layer_id).is_visible
                self._edit(lambda d: d.set_layer_visible(layer_id, not visible))
            return
        if column == FROZEN:
            document = self._session.active
            if document is not None:
                frozen = document.get_layer(layer_id).is_frozen
                self._edit(lambda d: d.set_layer_frozen(layer_id, not frozen))
            return
        if column == FROZEN_HERE:
            viewports, there = self._viewports, layer_id in self._frozen_here
            self._edit(lambda d: d.freeze_layers_in(viewports, [layer_id], not there))
            return
        if column == LOCKED:
            document = self._session.active
            if document is not None:
                locked = document.get_layer(layer_id).is_locked
                self._edit(lambda d: d.set_layer_locked(layer_id, not locked))
            return
        if column == PLOT:
            document = self._session.active
            if document is not None:
                plottable = document.get_layer(layer_id).is_plottable
                self._edit(lambda d: d.set_layer_plottable(layer_id, not plottable))
            return
        if column == TRANSPARENCY:
            document = self._session.active
            if document is None:
                return
            current = document.get_layer(layer_id).transparency
            current_value = int(current.removesuffix("%")) if current.endswith("%") else 0
            current_value = min(current_value, 90)
            percent, accepted = QInputDialog.getInt(
                self,
                tr("Layer transparency"),
                tr("Transparency (0-90%)"),
                current_value,
                0,
                90,
                1,
            )
            if accepted:
                self.set_transparency(layer_id, percent)
            return
        if column == DESCRIPTION:
            document = self._session.active
            if document is None:
                return
            current = document.get_layer(layer_id).description
            description, accepted = QInputDialog.getMultiLineText(
                self,
                tr("Layer description"),
                tr("Description (up to 256 characters)"),
                current,
            )
            if not accepted:
                return
            if len(description) > 256:
                QMessageBox.warning(
                    self,
                    tr("Layer description"),
                    tr("Layer description must not exceed 256 characters."),
                )
                return
            self._edit(lambda d: d.set_layer_description(layer_id, description))
            return
        if column == LINETYPE:
            document = self._session.active
            if document is None:
                return
            current = document.get_layer(layer_id).linetype
            drawing = document
            from arqstudiocad.ui.linetype_select_dialog import choose_linetype

            name = choose_linetype(
                drawing, current, lambda changes: self._session.report(drawing, changes), self
            )
            if name is not None:
                self.set_linetype(layer_id, name)
            return
        if column not in (COLOR, LINETYPE, LINEWEIGHT):
            return
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu::item:selected { background-color: rgba(117, 143, 164, 48); "
            "border-top: 1px solid rgba(0, 140, 255, 230); "
            "border-bottom: 1px solid rgba(0, 140, 255, 230); "
            "color: palette(text); }"
        )
        if column == COLOR:
            choices = quick_color_choices()
            for choice_index, choice in enumerate(choices):
                if choice_index == 9:
                    menu.addSeparator()
                action = menu.addAction(swatch(choice), color_name(choice))
                action.triggered.connect(
                    lambda _checked=False, c=choice: self.set_color(layer_id, c)
                )
            if len(choices) == 9:
                menu.addSeparator()
            other = menu.addAction(tr("More colors…"))
            other.triggered.connect(lambda: self._pick_color(layer_id))
        elif column == LINEWEIGHT:
            document = self._session.active
            if document is None:
                return
            current = document.get_layer(layer_id).lineweight
            for value in LINEWEIGHTS:
                action = menu.addAction(lineweight_label(value))
                action.setCheckable(True)
                action.setChecked(value == current)
                action.triggered.connect(
                    lambda _checked=False, selected=value: self.set_lineweight(layer_id, selected)
                )
        item = self.table.item(row, column)
        if item is not None:
            rect = self.table.visualItemRect(item)
            popup(menu, self.table.viewport().mapToGlobal(rect.bottomLeft()))

    def _pick_color(self, layer_id: int) -> None:
        document = self._session.active
        current = None if document is None else document.get_layer(layer_id).color
        picker = ColorPickerDialog(current, allow_special=False, document=document, parent=self)
        if picker.exec() == ColorPickerDialog.DialogCode.Accepted:
            self.set_color(layer_id, picker.selected_color())

    def _edit(self, operation: Callable[[CadDocument], CadChangeSet]) -> bool:
        """One change through the session; a refused one is reported on the
        command line and the table shows the drawing as it is."""
        document = self._session.active
        if document is None:
            return False
        try:
            self._session.edit(document, operation)
        except CadError as error:
            self._session.bus.publish(CommandMessage(tr("Error: {message}", message=str(error))))
            self.refresh()
            return False
        return True
