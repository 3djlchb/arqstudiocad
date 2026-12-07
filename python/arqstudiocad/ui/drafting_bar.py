"""The status bar's drafting switches (ADR 0016 D5): running object snaps
(F3; a right click chooses which), object snap tracking (F11) and ORTHO
(F8), shown and changed as the
session's :class:`~arqstudiocad.drafting.Drafting` says; the active
drawing's Show/Hide Lineweight (ADR 0047 D1); and Show/Hide Transparency,
the user's (ADR 0048 D1). Each shows its
icon where the theme has one, and while on, the panels' selection focus,
as the ribbon's toggles (maintainer, 2026-10-25)."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

from arqstudiocad.drafting import Drafting
from arqstudiocad.events import DraftingChanged
from arqstudiocad.i18n import tr
from arqstudiocad.points import SNAP_KEYS
from arqstudiocad.ui.command_icons import drafting_icon
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.panel_style import toggle_focus_style
from arqstudiocad.ui.popup import popup
from arqstudiocad.ui.theme import Theme
from arqstudiocad.ui.viewport import snap_name

if TYPE_CHECKING:
    from arqstudiocad.session import Session


class DraftingBar(QWidget):
    """OSNAP, OTRACK and ORTHO buttons; their actions carry F3, F11 and F8,
    so the window that adds them gets the shortcuts."""

    def __init__(
        self, drafting: Drafting, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("drafting_bar")
        self._drafting = drafting

        self.osnap_action = QAction(self)
        self.osnap_action.setCheckable(True)
        self.osnap_action.setShortcut(QKeySequence(Qt.Key.Key_F3))
        self.osnap_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.osnap_action.toggled.connect(drafting.set_osnap)

        self.otrack_action = QAction(self)
        self.otrack_action.setCheckable(True)
        self.otrack_action.setShortcut(QKeySequence(Qt.Key.Key_F11))
        self.otrack_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.otrack_action.toggled.connect(drafting.set_otrack)

        self.ortho_action = QAction(self)
        self.ortho_action.setCheckable(True)
        self.ortho_action.setShortcut(QKeySequence(Qt.Key.Key_F8))
        self.ortho_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.ortho_action.toggled.connect(drafting.set_ortho)

        # Which running snaps: a menu on the OSNAP button's right click.
        self.snaps_menu = QMenu(self)
        self.snap_actions: dict[str, QAction] = {}
        for key in SNAP_KEYS:
            action = self.snaps_menu.addAction("")
            action.setCheckable(True)
            action.toggled.connect(self._choose_snaps)
            self.snap_actions[key] = action
        # Its last item opens Drafting Settings, as AutoCAD's.
        self.snaps_menu.addSeparator()
        self.settings_action = self.snaps_menu.addAction("")
        self.settings_action.setObjectName("object_snap_settings")

        self.osnap_button = QToolButton()
        self.osnap_button.setDefaultAction(self.osnap_action)
        self.osnap_button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.osnap_button.customContextMenuRequested.connect(
            lambda at: popup(self.snaps_menu, self.osnap_button.mapToGlobal(at))
        )
        self.otrack_button = QToolButton()
        self.otrack_button.setDefaultAction(self.otrack_action)
        self.ortho_button = QToolButton()
        self.ortho_button.setDefaultAction(self.ortho_action)
        for button in (self.osnap_button, self.otrack_button, self.ortho_button):
            button.setIconSize(QSize(18, 18))
            # On: the selection focus, as a ribbon toggle's (ADR 0025 D2).
            button.setStyleSheet(toggle_focus_style())

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.osnap_button)
        layout.addWidget(self.otrack_button)
        layout.addWidget(self.ortho_button)

        self._show(DraftingChanged(drafting.osnap, drafting.snaps, drafting.ortho, drafting.otrack))
        events.drafting_changed.connect(self._show)
        self.retranslate()

    def set_theme(self, theme: Theme) -> None:
        """Each switch shows its icon alone, as AutoCAD's status bar, where
        the theme has one (maintainer, 2026-10-25); its name otherwise. The
        name stays the tooltip's and the accessible one."""
        for switch, action, button in (
            ("OSNAP", self.osnap_action, self.osnap_button),
            ("OTRACK", self.otrack_action, self.otrack_button),
            ("ORTHO", self.ortho_action, self.ortho_button),
        ):
            icon = drafting_icon(switch, theme)
            action.setIcon(icon)
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextOnly
                if icon.isNull()
                else Qt.ToolButtonStyle.ToolButtonIconOnly
            )

    def retranslate(self) -> None:
        self.osnap_action.setText(tr("OSNAP"))
        self.osnap_action.setToolTip(tr("Object snaps (F3). Right-click to choose them."))
        self.otrack_action.setText(tr("OTRACK"))
        self.otrack_action.setToolTip(
            tr("Object snap tracking (F11): pause over a snap point to track from it.")
        )
        self.ortho_action.setText(tr("ORTHO"))
        self.ortho_action.setToolTip(tr("Orthogonal mode (F8)"))
        for key, action in self.snap_actions.items():
            action.setText(snap_name(key))
        self.settings_action.setText(tr("Object Snap &Settings…"))

    def _show(self, event: DraftingChanged) -> None:
        """Shows the drafting state without echoing it back."""
        for action, on in [
            (self.osnap_action, event.osnap),
            (self.otrack_action, event.otrack),
            (self.ortho_action, event.ortho),
        ]:
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        for key, action in self.snap_actions.items():
            action.blockSignals(True)
            action.setChecked(key in event.snaps)
            action.blockSignals(False)

    def _choose_snaps(self) -> None:
        self._drafting.set_snaps(
            frozenset(k for k, action in self.snap_actions.items() if action.isChecked())
        )


class LineweightSwitch(QWidget):
    """Show/Hide Lineweight (LWDISPLAY, ADR 0047 D1), the status bar's
    switch for the active drawing: it shows that drawing's setting and
    changes it, saved with the drawing but no edit of it. Disabled while no
    drawing is open."""

    def __init__(
        self, session: "Session", events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("lineweight_switch")
        self._session = session
        self.action = QAction(self)
        self.action.setCheckable(True)
        self.action.toggled.connect(self._toggled)
        self.button = QToolButton()
        self.button.setDefaultAction(self.action)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        # On: the selection focus, as the other switches.
        self.button.setStyleSheet(toggle_focus_style())
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        for signal in (
            events.active_document_changed,
            events.lineweight_display_changed,
            events.document_closed,
        ):
            signal.connect(lambda _event: self.show_active())
        self.retranslate()
        self.show_active()

    def retranslate(self) -> None:
        self.action.setText(tr("LWT"))
        self.action.setToolTip(tr("Show/Hide Lineweight (LWDISPLAY)"))

    def show_active(self) -> None:
        """Shows the active drawing's setting without echoing it back."""
        document = self._session.active
        shown = document is not None and document.is_open and document.lineweight_display
        self.action.setEnabled(document is not None)
        self.action.blockSignals(True)
        self.action.setChecked(shown)
        self.action.blockSignals(False)

    def _toggled(self, on: bool) -> None:
        document = self._session.active
        if document is not None:
            self._session.set_lineweight_display(document, on)


class TransparencySwitch(QWidget):
    """Show/Hide Transparency (TRANSPARENCYDISPLAY, ADR 0048 D1), the status
    bar's switch: the user's setting, the same for every drawing and kept
    with the application's settings, no edit of any drawing."""

    def __init__(
        self, session: "Session", events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("transparency_switch")
        self._session = session
        self.action = QAction(self)
        self.action.setCheckable(True)
        self.action.toggled.connect(session.set_transparency_display)
        self.button = QToolButton()
        self.button.setDefaultAction(self.action)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        # On: the selection focus, as the other switches.
        self.button.setStyleSheet(toggle_focus_style())
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        events.transparency_display_changed.connect(lambda _event: self.show_setting())
        self.retranslate()
        self.show_setting()

    def retranslate(self) -> None:
        self.action.setText(tr("TPY"))
        self.action.setToolTip(tr("Show/Hide Transparency (TRANSPARENCYDISPLAY)"))

    def show_setting(self) -> None:
        """Shows the setting without echoing it back."""
        self.action.blockSignals(True)
        self.action.setChecked(self._session.transparency_display)
        self.action.blockSignals(False)
