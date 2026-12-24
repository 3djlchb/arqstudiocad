"""A ribbon tab as the ribbon will show it, for the windows that arrange one:
Interface Settings' Ribbon Tabs page (ADR 0055 D3) and the Table Editor's
Group Order (ADR 0069 D5)."""

from collections.abc import Mapping, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_icons import SMALL_ICON
from arqstudiocad.workspaces import (
    CONTROL_PREFIX,
    MENU_PREFIX,
    PANEL_PREFIX,
    RibbonGroup,
    RibbonTab,
)

#: The command whose icon a ribbon control shows here: the controls have
#: none of their own.
CONTROL_ICONS = {
    "control:current_layer": "LAYER",
    "control:current_linetype": "LINETYPE",
    "control:current_lineweight": "LWDISPLAY",
    "control:text_style": "STYLE",
    "control:dimension_style": "DIMSTYLE",
}


def control_title(name: str) -> str:
    """A ribbon control's name, as the list shows it."""
    titles = {
        "control:current_layer": tr("Current Layer"),
        "control:current_color": tr("Color"),
        "control:current_linetype": tr("Linetype"),
        "control:current_lineweight": tr("Lineweight"),
        "control:text_style": tr("Text style"),
        "control:text_height": tr("Text height"),
        "control:text_justify": tr("Justification"),
        "control:dimension_style": tr("Dimension style"),
        "control:dimension_associative": tr("Associative dimensions"),
    }
    return titles.get(name, name.removeprefix(CONTROL_PREFIX).replace("_", " "))


def plain(text: str) -> str:
    """A menu label without its mnemonic and ellipsis."""
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&").removesuffix("…")


def button_title(button: str, group: RibbonGroup, actions: Mapping[str, QAction]) -> str:
    """The name of a button of ``group``."""
    if button.startswith(MENU_PREFIX):
        dropdown = group.dropdown(button)
        if dropdown is not None and dropdown.title is not None:
            return dropdown.title()
    if button.startswith(PANEL_PREFIX):
        panel = group.panel(button)
        if panel is not None:
            return panel.title()
    if button.startswith(CONTROL_PREFIX):
        return control_title(button)
    action = actions.get(button)
    return plain(action.text()) if action is not None else button


def button_icon(button: str, group: RibbonGroup, actions: Mapping[str, QAction]) -> QIcon:
    """The icon of a button of ``group``, as the ribbon shows it; empty with
    none."""
    source: str | None = button
    if button.startswith(MENU_PREFIX):
        dropdown = group.dropdown(button)
        source = None
        if dropdown is not None and dropdown.items:
            source = dropdown.icon or dropdown.items[0].split(" ")[0]
    elif button.startswith(PANEL_PREFIX):
        panel = group.panel(button)
        source = panel.icon if panel is not None else None
    elif button.startswith(CONTROL_PREFIX):
        source = CONTROL_ICONS.get(button)
    action = actions.get(source) if source is not None else None
    return action.icon() if action is not None else QIcon()


class TabPreview(QWidget):
    """A tab's groups side by side, each with its buttons' icons, as many
    rows as the ribbon's, and its title underneath."""

    def __init__(self, actions: Mapping[str, QAction], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ribbon_tab_preview")
        self._actions = actions
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(4, 4, 4, 4)
        self._row.setSpacing(2)

    def show_tab(
        self,
        tab: RibbonTab,
        placed: Sequence[tuple[str, Sequence[str]]],
        group: str | None = None,
        button: str | None = None,
    ) -> None:
        """Shows ``tab`` with its groups and buttons as ``placed``; ``group``
        or ``button`` is the one chosen, lit as the list lights it."""
        while self._row.count():
            child = self._row.takeAt(0)
            widget = child.widget() if child is not None else None
            if widget is not None:
                # Off the preview at once, not only when deleted.
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        titles = {each.name: each.title() for each in tab.groups}
        owner = {name: each for each in tab.groups for name in each.commands}
        for group_name, names in placed:
            if not names:
                continue
            frame = QFrame()
            frame.setFrameShape(QFrame.Shape.StyledPanel)
            frame.setObjectName(f"preview_{group_name}")
            if group_name == group:
                frame.setStyleSheet(
                    f"QFrame#preview_{group_name} {{ border: 1px solid palette(highlight); }}"
                )
                frame.setProperty("chosen", True)
            column = QVBoxLayout(frame)
            column.setContentsMargins(4, 4, 4, 2)
            grid = QGridLayout()
            grid.setSpacing(2)
            for index, name in enumerate(names):
                icon = QLabel()
                icon.setToolTip(button_title(name, owner[name], self._actions))
                shown = button_icon(name, owner[name], self._actions)
                icon.setPixmap(shown.pixmap(SMALL_ICON, SMALL_ICON))
                icon.setObjectName(f"preview_button_{name}")
                if name == button:
                    icon.setStyleSheet("border: 1px solid palette(highlight);")
                    icon.setProperty("chosen", True)
                grid.addWidget(icon, index % 3, index // 3)
            # Side by side at the left, whatever the title needs.
            grid.setColumnStretch((len(names) - 1) // 3 + 1, 1)
            column.addLayout(grid)
            column.addStretch(1)
            title = QLabel(titles[group_name])
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(title)
            self._row.addWidget(frame)
        self._row.addStretch(1)

    # What it shows

    def _frames(self) -> list[QFrame]:
        items = [self._row.itemAt(index) for index in range(self._row.count())]
        widgets = [item.widget() for item in items if item is not None]
        return [widget for widget in widgets if isinstance(widget, QFrame)]

    def groups(self) -> list[str]:
        """Its groups, in order."""
        return [frame.objectName().removeprefix("preview_") for frame in self._frames()]

    def buttons(self) -> list[list[str]]:
        """Its buttons, group by group, in order."""
        prefix = "preview_button_"
        return [
            [
                label.objectName().removeprefix(prefix)
                for label in frame.findChildren(QLabel)
                if label.objectName().startswith(prefix)
            ]
            for frame in self._frames()
        ]

    def chosen_group(self) -> str | None:
        """The group lit, if any."""
        for frame in self._frames():
            if frame.property("chosen"):
                return frame.objectName().removeprefix("preview_")
        return None

    def chosen_button(self) -> str | None:
        """The button lit, if any."""
        for label in self.findChildren(QLabel):
            if label.property("chosen"):
                return label.objectName().removeprefix("preview_button_")
        return None
