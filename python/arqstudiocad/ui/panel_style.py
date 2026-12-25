"""Shared compact styling for panel tables and action buttons.

The colors come from the active Qt palette so the panels follow both themes.
"""

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHeaderView,
    QListView,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QTreeView,
)

#: The selection focus of every panel: a translucent background between
#: accent lines, as a selected layer in the Layers panel.
SELECTION_BACKGROUND = "rgba(117, 143, 164, 48)"
SELECTION_LINE = "rgba(0, 140, 255, 230)"

#: The modes Qt draws an icon in when its row is selected or under focus:
#: by default tinted with the highlight, which changes a colour's tone.
_SHOWN_MODES = (QIcon.Mode.Normal, QIcon.Mode.Selected, QIcon.Mode.Active)


def steady_icon(*pixmaps: QPixmap) -> QIcon:
    """An icon drawn as ``pixmaps``, one for each size, whether its row is selected or not: a
    cell's own colour (a swatch, a linetype) never takes the selection's
    tint, which stays behind it (maintainer, 2026-11-29)."""
    icon = QIcon()
    for mode in _SHOWN_MODES:
        for pixmap in pixmaps:
            icon.addPixmap(pixmap, mode)
    return icon


def untinted(icon: QIcon, size: QSize) -> QIcon:
    """``icon`` at ``size``, drawn alike whether selected or not."""
    return steady_icon(icon.pixmap(size, QIcon.Mode.Normal))


class KeepColoursDelegate(QStyledItemDelegate):
    """Draws a selected or focused cell's icon as it is: the selection is
    its background and accent lines, never a tint over the cell's own
    colours (maintainer, 2026-11-29)."""

    def initStyleOption(  # noqa: N802 (Qt API)
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        super().initStyleOption(option, index)
        if option.state & QStyle.StateFlag.State_Selected and not option.icon.isNull():
            option.icon = untinted(option.icon, option.decorationSize)


#: The tint of the active palette's title: an orange, greyed by the band
#: it is mixed into, just perceptible (maintainer, 2026-12-01).
ACTIVE_TITLE_TINT = QColor(222, 128, 58)


def mix(base: QColor, other: QColor, amount: float) -> QColor:
    """``base`` moved ``amount`` (0 to 1) of the way toward ``other``."""
    return QColor(
        round(base.red() + (other.red() - base.red()) * amount),
        round(base.green() + (other.green() - base.green()) * amount),
        round(base.blue() + (other.blue() - base.blue()) * amount),
    )


def title_band_color(palette: QPalette, active: bool) -> QColor:
    """A palette title's background: a grey lighter than the palette's
    own; the active palette's, a subtle greyish orange (maintainer,
    2026-12-01). Worked out from ``palette``, so it follows the theme."""
    window = palette.window().color()
    band = mix(window, QColor(255, 255, 255), 0.12 if window.lightness() < 128 else 0.55)
    return mix(band, ACTIVE_TITLE_TINT, 0.28) if active else band


def toggle_focus_style() -> str:
    """A tool button's look while what it toggles is open: the panels'
    selection focus, framed in the accent color."""
    return (
        f"QToolButton:checked {{ background-color: {SELECTION_BACKGROUND}; "
        f"border: 1px solid {SELECTION_LINE}; border-radius: 2px; }}"
    )


def apply_data_view_style(view: QAbstractItemView, *, row_height: int = 26) -> None:
    """Give tables and property grids the shared compact panel appearance."""
    colors = QApplication.palette(view)
    base = colors.base().color().name()
    alternate = colors.alternateBase().color().name()
    text = colors.text().color().name()
    button = colors.button().color().name()
    button_text = colors.buttonText().color().name()
    mid = colors.mid().color().name()
    highlight = colors.highlight().color().name()

    view.setFrameShape(QFrame.Shape.NoFrame)
    view.setAlternatingRowColors(True)
    view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    if isinstance(view, QTreeView):
        view.setUniformRowHeights(True)
        header = view.header()
    elif isinstance(view, QTableView):
        view.setShowGrid(False)
        header = view.horizontalHeader()
        vertical = view.verticalHeader()
        vertical.setDefaultSectionSize(row_height)
        vertical.setMinimumSectionSize(row_height)
        vertical.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    elif isinstance(view, QListView):
        header = None
    else:
        return

    # Each cell's own colours kept when selected, unless the view draws its
    # cells itself.
    if type(view.itemDelegate()) is QStyledItemDelegate:
        view.setItemDelegate(KeepColoursDelegate(view))
    if header is not None:
        header.setMinimumHeight(row_height)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
    view.setStyleSheet(
        f"""
        QTreeView, QTableView, QListView {{
            background-color: {base};
            alternate-background-color: {alternate};
            color: {text};
            border: none;
            selection-background-color: {SELECTION_BACKGROUND};
            selection-color: {text};
            outline: none;
        }}
        QTreeView::item, QTableView::item, QListView::item {{
            padding: 3px 6px;
            border-bottom: 1px solid {mid};
        }}
        QTreeView::item:selected, QTableView::item:selected, QListView::item:selected {{
            background-color: {SELECTION_BACKGROUND};
            border-top: 1px solid {SELECTION_LINE};
            border-bottom: 1px solid {SELECTION_LINE};
        }}
        QHeaderView {{ border: none; background-color: {button}; }}
        QHeaderView::section {{
            background-color: {button};
            color: {button_text};
            border: none;
            border-bottom: 1px solid {mid};
            padding: 4px 6px;
        }}
        QComboBox {{
            background-color: {base};
            color: {text};
            border: 1px solid {mid};
            border-radius: 2px;
            padding: 2px 5px;
        }}
        QComboBox:hover {{ border-color: {highlight}; }}
        """
    )


def apply_property_grid_style(view: QTreeView) -> None:
    """Style the properties grid like the reference palette, for either theme."""
    colors = QApplication.palette(view)
    base = colors.base().color().name()
    text = colors.text().color().name()
    muted_text = colors.placeholderText().color().name()
    border = colors.mid().color().name()
    highlight = colors.highlight().color().name()
    highlighted_text = colors.highlightedText().color().name()
    button = colors.button().color().name()
    button_text = colors.buttonText().color().name()

    view.setFrameShape(QFrame.Shape.NoFrame)
    view.setAlternatingRowColors(False)
    view.setStyleSheet(
        f"""
        QTreeView {{
            background-color: {colors.window().color().name()};
            color: {text};
            selection-color: {text};
            border: none;
            outline: none;
        }}
        QTreeView::item {{ padding: 2px 5px; border: none; }}
        QTreeView::item:selected {{
            background-color: {SELECTION_BACKGROUND};
            border-top: 1px solid {SELECTION_LINE};
            border-bottom: 1px solid {SELECTION_LINE};
        }}
        QLineEdit {{
            background-color: {base};
            color: {text};
            border: 1px solid {border};
            border-radius: 1px;
            padding: 2px 5px;
            selection-background-color: {highlight};
            selection-color: {highlighted_text};
        }}
        QLineEdit:hover {{ border-color: {highlight}; }}
        QComboBox {{
            background-color: {base};
            color: {text};
            border: 1px solid {border};
            border-radius: 1px;
            padding: 2px 5px;
        }}
        QComboBox#propertyAccentEditor {{
            background-color: {highlight};
            color: {highlighted_text};
            border-color: {highlight};
        }}
        QComboBox QAbstractItemView {{
            background-color: {base};
            color: {text};
            selection-background-color: {SELECTION_BACKGROUND};
            selection-color: {text};
            border: 1px solid {border};
        }}
        QComboBox QAbstractItemView::item:selected {{
            background-color: {SELECTION_BACKGROUND};
            border-top: 1px solid {SELECTION_LINE};
            border-bottom: 1px solid {SELECTION_LINE};
        }}
        """
    )
    view.setProperty("propertyLabelColor", muted_text)
    view.setProperty("propertyBaseColor", base)
    view.setProperty("propertyTextColor", text)
    view.setProperty("propertySectionColor", button)
    view.setProperty("propertySectionTextColor", button_text)
    view.setProperty("propertyBorderColor", border)


def apply_panel_action_style(button: QPushButton) -> None:
    """Style a compact panel action using the current theme palette."""
    colors = QApplication.palette(button)
    background = colors.button().color().name()
    text = colors.buttonText().color().name()
    border = colors.mid().color().name()
    highlight = colors.highlight().color().name()
    highlighted_text = colors.highlightedText().color().name()
    button.setMinimumHeight(26)
    button.setStyleSheet(
        f"""
        QPushButton {{
            background-color: {background};
            color: {text};
            border: 1px solid {border};
            border-radius: 2px;
            padding: 3px 9px;
        }}
        QPushButton:hover {{ border-color: {highlight}; }}
        QPushButton:pressed {{
            background-color: {highlight};
            color: {highlighted_text};
        }}
        """
    )
