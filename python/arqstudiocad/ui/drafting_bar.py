"""The status bar's drafting switches (ADR 0016 D5): running object snaps
(F3; a right click chooses which), object snap tracking (F11), polar
tracking (F10; a right click chooses its increment angle, milestone 02.17,
and turns each additional angle, marked custom, off and on)
and ORTHO (F8), shown and changed as the
session's :class:`~arqstudiocad.drafting.Drafting` says; the active
drawing's Show/Hide Lineweight (ADR 0047 D1); and Show/Hide Transparency,
the user's (ADR 0048 D1); and the active drawing's grid (F7, milestone
02.18). And PAPER or MODEL, the space worked in (ADR 0072 D4). Each shows its
icon where the theme has one, and while on, the panels' selection focus,
as the ribbon's toggles (maintainer, 2026-10-25)."""

import math
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

from arqstudiocad.core import CadDocument, CadGridSnap
from arqstudiocad.drafting import POLAR_INCREMENTS, Drafting
from arqstudiocad.events import DraftingChanged
from arqstudiocad.i18n import tr
from arqstudiocad.points import SNAP_KEYS
from arqstudiocad.snapping import ISOPLANES, SNAP_TYPES, next_isoplane
from arqstudiocad.tracking import PolarSettings
from arqstudiocad.ui.command_icons import drafting_icon
from arqstudiocad.ui.custom_mark import MarkedMenu
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.help_popup import Side, explain
from arqstudiocad.ui.number_format import number_locale
from arqstudiocad.ui.panel_style import toggle_focus_style
from arqstudiocad.ui.popup import popup
from arqstudiocad.ui.theme import Theme
from arqstudiocad.ui.viewport import snap_name

if TYPE_CHECKING:
    from arqstudiocad.session import Session


class DraftingBar(QWidget):
    """OSNAP, OTRACK, POLAR and ORTHO buttons; their actions carry F3, F11,
    F10 and F8, so the window that adds them gets the shortcuts."""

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

        self.polar_action = QAction(self)
        self.polar_action.setCheckable(True)
        self.polar_action.setShortcut(QKeySequence(Qt.Key.Key_F10))
        self.polar_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.polar_action.toggled.connect(drafting.set_polar)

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
        # Polar tracking's increment: a menu on the POLAR button's right
        # click, AutoCAD's angles, one checked.
        self.polar_menu = MarkedMenu(self)
        self.polar_menu.setObjectName("polar_menu")
        self.increment_actions: dict[float, QAction] = {}
        for degrees in POLAR_INCREMENTS:
            action = self.polar_menu.addAction("")
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, d=degrees: self._choose_increment(d))
            self.increment_actions[degrees] = action
        # Then the additional angles, the user's own, each turned off and on
        # alone (maintainer, 2026-12-10), listed as the settings change.
        self._custom_separator = self.polar_menu.addSeparator()
        self._custom_separator.setVisible(False)
        self.custom_actions: dict[float, QAction] = {}
        self._custom_listed: tuple[float, ...] = ()
        # Its last item opens Drafting Settings at the Polar Tracking tab,
        # as AutoCAD's.
        self._settings_separator = self.polar_menu.addSeparator()
        self.polar_settings_action = self.polar_menu.addAction("")
        self.polar_settings_action.setObjectName("polar_tracking_settings")

        self.otrack_button = QToolButton()
        self.otrack_button.setDefaultAction(self.otrack_action)
        self.polar_button = QToolButton()
        self.polar_button.setDefaultAction(self.polar_action)
        self.polar_button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.polar_button.customContextMenuRequested.connect(
            lambda at: popup(self.polar_menu, self.polar_button.mapToGlobal(at))
        )
        self.ortho_button = QToolButton()
        self.ortho_button.setDefaultAction(self.ortho_action)
        buttons = (self.osnap_button, self.otrack_button, self.polar_button, self.ortho_button)
        for button in buttons:
            button.setIconSize(QSize(18, 18))
            # On: the selection focus, as a ribbon toggle's (ADR 0025 D2).
            button.setStyleSheet(toggle_focus_style())
        explain(self.osnap_button, "status:OSNAP", Side.ABOVE)
        explain(self.otrack_button, "status:OTRACK", Side.ABOVE)
        explain(self.polar_button, "status:POLAR", Side.ABOVE)
        explain(self.ortho_button, "status:ORTHO", Side.ABOVE)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.osnap_button)
        layout.addWidget(self.otrack_button)
        # AutoCAD's order, read from the right: ORTHO, POLAR, OTRACK, OSNAP.
        layout.addWidget(self.polar_button)
        layout.addWidget(self.ortho_button)

        self._show(
            DraftingChanged(
                drafting.osnap,
                drafting.snaps,
                drafting.ortho,
                drafting.otrack,
                drafting.polar,
                drafting.polar_settings,
            )
        )
        events.drafting_changed.connect(self._show)
        self.retranslate()

    def set_theme(self, theme: Theme) -> None:
        """Each switch shows its icon alone, as AutoCAD's status bar, where
        the theme has one (maintainer, 2026-10-25); its name otherwise. The
        name stays the tooltip's and the accessible one."""
        for switch, action, button in (
            ("OSNAP", self.osnap_action, self.osnap_button),
            ("OTRACK", self.otrack_action, self.otrack_button),
            ("POLAR", self.polar_action, self.polar_button),
            ("ORTHO", self.ortho_action, self.ortho_button),
        ):
            _show_icon(action, button, drafting_icon(switch, theme))

    def retranslate(self) -> None:
        self.osnap_action.setText(tr("OSNAP"))
        self.osnap_action.setToolTip(tr("Object snaps (F3). Right-click to choose them."))
        self.otrack_action.setText(tr("OTRACK"))
        self.otrack_action.setToolTip(
            tr("Object snap tracking (F11): pause over a snap point to track from it.")
        )
        self.polar_action.setText(tr("POLAR"))
        self.polar_action.setToolTip(
            tr("Polar tracking (F10). Right-click to choose its increment angle.")
        )
        for degrees, action in self.increment_actions.items():
            action.setText(number_locale().toString(degrees, "g", 10) + "°")
        for radians, action in self.custom_actions.items():
            action.setText(_custom_text(radians))
        self.polar_settings_action.setText(tr("&Tracking Settings…"))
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
            (self.polar_action, event.polar),
            (self.ortho_action, event.ortho),
        ]:
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        for key, action in self.snap_actions.items():
            action.blockSignals(True)
            action.setChecked(key in event.snaps)
            action.blockSignals(False)
        # The increment checked when it is one of the menu's; none otherwise.
        shown = math.degrees(event.polar_settings.increment)
        for degrees, action in self.increment_actions.items():
            action.setChecked(math.isclose(degrees, shown, rel_tol=1e-12))
        self._show_custom(event.polar_settings)

    def _show_custom(self, polar: PolarSettings) -> None:
        """The additional angles in the POLAR menu, each checked while it
        is tracked: the additional angles used and that one not off."""
        if polar.additional != self._custom_listed:
            for action in self.custom_actions.values():
                self.polar_menu.unmark(action)
                self.polar_menu.removeAction(action)
                action.deleteLater()
            self.custom_actions = {}
            for radians in polar.additional:
                action = QAction(_custom_text(radians), self.polar_menu)
                action.setCheckable(True)
                action.triggered.connect(lambda checked, r=radians: self._turn_custom(r, checked))
                self.polar_menu.insertAction(self._settings_separator, action)
                self.polar_menu.mark(action)
                self.custom_actions[radians] = action
            self._custom_listed = polar.additional
            self._custom_separator.setVisible(bool(polar.additional))
        for radians, action in self.custom_actions.items():
            action.blockSignals(True)
            action.setChecked(polar.use_additional and radians not in polar.off)
            action.blockSignals(False)

    def _turn_custom(self, radians: float, on: bool) -> None:
        """An additional angle of the POLAR menu turned on, which turns the
        additional angles on too, or off; the others stay as they are."""
        polar = self._drafting.polar_settings
        off = tuple(a for a in polar.off if a != radians)
        if on:
            self._drafting.set_polar_settings(replace(polar, use_additional=True, off=off))
        else:
            self._drafting.set_polar_settings(replace(polar, off=(*off, radians)))

    def _choose_increment(self, degrees: float) -> None:
        """An angle of the POLAR menu chosen: it stays checked, chosen
        again too, and the others are unchecked when it changes."""
        self._drafting.set_polar_increment(math.radians(degrees))
        self.increment_actions[degrees].setChecked(True)

    def _choose_snaps(self) -> None:
        self._drafting.set_snaps(
            frozenset(k for k, action in self.snap_actions.items() if action.isChecked())
        )


def _show_icon(action: QAction, button: QToolButton, icon: QIcon) -> None:
    """A status bar switch shows ``icon`` alone, at 18 pixels, as AutoCAD's
    (maintainer, 2026-10-25); its name where there is no icon. The name
    stays the tooltip's and the accessible one."""
    action.setIcon(icon)
    button.setIconSize(QSize(18, 18))
    button.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextOnly
        if icon.isNull()
        else Qt.ToolButtonStyle.ToolButtonIconOnly
    )


def _custom_text(radians: float) -> str:
    """An additional angle as the POLAR menu lists it, in degrees; the
    custom mark on its right says it is the user's own (ADR 0050 D6)."""
    return number_locale().toString(math.degrees(radians), "g", 10) + "°"


class DrawingSwitch(QWidget):
    """A status bar switch for one of the active drawing's grid and snap
    settings (milestone 02.18): it shows the setting ``FIELD`` of
    :class:`~arqstudiocad.core.CadGridSnap` and turns it on and off, saved
    with the drawing but no edit of it. Disabled while no drawing is open.
    Its action carries ``KEY``, so the window that adds it gets the
    shortcut."""

    #: The setting shown, a ``CadGridSnap`` field.
    FIELD = ""
    #: The function key, if it has one.
    KEY = Qt.Key.Key_unknown
    #: The switch's name, its icon's too.
    NAME = ""

    def __init__(
        self, session: "Session", events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName(f"{self.FIELD}_switch")
        self._session = session
        self.action = QAction(self)
        self.action.setCheckable(True)
        if Qt.Key.Key_unknown != self.KEY:
            self.action.setShortcut(QKeySequence(self.KEY))
            self.action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.action.toggled.connect(self._toggled)
        self.button = QToolButton()
        self.button.setDefaultAction(self.action)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.button.setIconSize(QSize(18, 18))
        # On: the selection focus, as the other switches.
        self.button.setStyleSheet(toggle_focus_style())
        explain(self.button, f"status:{self.NAME}", Side.ABOVE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        for signal in (
            events.active_document_changed,
            events.grid_snap_changed,
            events.document_closed,
        ):
            signal.connect(lambda _event: self.show_active())

    def set_theme(self, theme: Theme) -> None:
        """Its icon alone where the theme has one; its name otherwise."""
        _show_icon(self.action, self.button, drafting_icon(self.NAME, theme))

    def _settings(self) -> "tuple[CadDocument, CadGridSnap] | None":
        """The active drawing and its settings, while one is open."""
        document = self._session.active
        if document is None or not document.is_open:
            return None
        return document, document.grid_snap

    def show_active(self) -> None:
        """Shows the active drawing's setting without echoing it back."""
        active = self._settings()
        self.action.setEnabled(self._session.active is not None)
        self.action.blockSignals(True)
        self.action.setChecked(active is not None and bool(getattr(active[1], self.FIELD)))
        self.action.blockSignals(False)

    def _set(self, **changes: Any) -> None:
        """Changes the active drawing's settings, if one is open."""
        active = self._settings()
        if active is not None:
            document, settings = active
            self._session.set_grid_snap(document, settings.replace(**changes))

    def _toggled(self, on: bool) -> None:
        self._set(**{self.FIELD: on})


class GridSwitch(DrawingSwitch):
    """Grid display (GRIDMODE, F7)."""

    FIELD = "grid"
    KEY = Qt.Key.Key_F7
    NAME = "GRID"

    def __init__(
        self, session: "Session", events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(session, events, parent)
        # A right click: the Snap and Grid tab, as AutoCAD's Grid Settings.
        self.menu = QMenu(self)
        self.menu.setObjectName("grid_menu")
        self.settings_action = self.menu.addAction("")
        self.settings_action.setObjectName("grid_settings")
        self.button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.button.customContextMenuRequested.connect(
            lambda at: popup(self.menu, self.button.mapToGlobal(at))
        )
        self.retranslate()
        self.show_active()

    def retranslate(self) -> None:
        self.action.setText(tr("GRID"))
        self.action.setToolTip(tr("Display drawing grid (F7). Right-click for its settings."))
        self.settings_action.setText(tr("&Grid Settings…"))


class SnapSwitch(DrawingSwitch):
    """Snap mode (SNAPMODE, F9): the cursor taken to the snap's points, or
    along tracking paths by steps (PolarSnap). A right click chooses which,
    the user's SNAPTYPE, as AutoCAD's menu."""

    FIELD = "snap"
    KEY = Qt.Key.Key_F9
    NAME = "SNAP"

    def __init__(
        self,
        session: "Session",
        events: QtEventBridge,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, parent)
        self.menu = QMenu(self)
        self.menu.setObjectName("snap_menu")
        self.type_actions: dict[str, QAction] = {}
        for snap_type in SNAP_TYPES:
            action = self.menu.addAction("")
            action.setCheckable(True)
            action.setData(snap_type)
            action.triggered.connect(lambda _checked=False, t=snap_type: self._choose_type(t))
            self.type_actions[snap_type] = action
        # Its last item opens the Snap and Grid tab, as AutoCAD's.
        self.menu.addSeparator()
        self.settings_action = self.menu.addAction("")
        self.settings_action.setObjectName("snap_settings")
        self.button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.button.customContextMenuRequested.connect(
            lambda at: popup(self.menu, self.button.mapToGlobal(at))
        )
        events.drafting_changed.connect(lambda _event: self._show_type())
        self.retranslate()
        self.show_active()
        self._show_type()

    def retranslate(self) -> None:
        self.action.setText(tr("SNAP"))
        self.action.setToolTip(tr("Snap mode (F9). Right-click to choose Polar Snap or Grid Snap."))
        self.type_actions["polar"].setText(tr("&Polar Snap"))
        self.type_actions["grid"].setText(tr("&Grid Snap"))
        self.settings_action.setText(tr("&Snap Settings…"))

    def _show_type(self) -> None:
        chosen = self._session.drafting.snap_type
        for snap_type, action in self.type_actions.items():
            action.setChecked(snap_type == chosen)

    def _choose_type(self, snap_type: str) -> None:
        """A type chosen turns the snap on, as AutoCAD's menu does."""
        self._session.drafting.set_snap_type(snap_type)
        self._show_type()
        self._set(snap=True)


class IsodraftSwitch(DrawingSwitch):
    """Isometric drafting (ISODRAFT): the snap, the grid, the crosshair
    and ORTHO along an isometric plane's axes. A right click chooses the
    plane; F5 steps to the next one (SNAPISOPAIR), as AutoCAD's."""

    FIELD = "isometric"
    NAME = "ISODRAFT"

    def __init__(
        self,
        session: "Session",
        events: QtEventBridge,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, events, parent)
        #: F5: the next isometric plane.
        self.isoplane_action = QAction(self)
        self.isoplane_action.setObjectName("next_isoplane")
        self.isoplane_action.setShortcut(QKeySequence(Qt.Key.Key_F5))
        self.isoplane_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.isoplane_action.triggered.connect(self.next_isoplane)
        self.menu = QMenu(self)
        self.menu.setObjectName("isoplane_menu")
        self.plane_actions: dict[str, QAction] = {}
        for plane in ISOPLANES:
            action = self.menu.addAction("")
            action.setCheckable(True)
            action.setData(plane)
            action.triggered.connect(
                lambda _checked=False, p=plane: self._set(isometric=True, isoplane=p)
            )
            self.plane_actions[plane] = action
        self.button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.button.customContextMenuRequested.connect(
            lambda at: popup(self.menu, self.button.mapToGlobal(at))
        )
        self.retranslate()
        self.show_active()

    def retranslate(self) -> None:
        self.action.setText(tr("ISODRAFT"))
        self.action.setToolTip(
            tr("Isometric drafting. Right-click to choose the plane; F5 steps to the next.")
        )
        self.isoplane_action.setText(tr("Next Isometric Plane"))
        titles = {
            "left": tr("Isoplane &Left"),
            "top": tr("Isoplane &Top"),
            "right": tr("Isoplane &Right"),
        }
        for plane, action in self.plane_actions.items():
            action.setText(titles[plane])

    def show_active(self) -> None:
        super().show_active()
        self.isoplane_action.setEnabled(self._session.active is not None)
        active = self._settings()
        for plane, action in self.plane_actions.items():
            action.setChecked(
                active is not None and active[1].isometric and active[1].isoplane == plane
            )

    def next_isoplane(self) -> None:
        """F5: the next isometric plane, Left, Top, Right."""
        active = self._settings()
        if active is not None:
            self._set(isoplane=next_isoplane(active[1].isoplane))


class LineweightSwitch(QWidget):
    """Show/Hide Lineweight (LWDISPLAY, ADR 0047 D1), the status bar's
    switch for the active drawing: it shows that drawing's setting and
    changes it, saved with the drawing but no edit of it. Disabled while no
    drawing is open."""

    NAME = "LWT"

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
        explain(self.button, f"status:{self.NAME}", Side.ABOVE)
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

    def set_theme(self, theme: Theme) -> None:
        """Its icon alone where the theme has one; its name otherwise."""
        _show_icon(self.action, self.button, drafting_icon(self.NAME, theme))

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


class SpaceSwitch(QWidget):
    """PAPER or MODEL (ADR 0072 D4), the status bar's word for the space
    worked in: the paper of the layout in front, or the model, in its tab or
    through a viewport entered. A click changes it. Disabled for a drawing
    without layouts, as a block's in the block editor."""

    clicked = Signal()

    def __init__(
        self, session: "Session", events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("space_switch")
        self._session = session
        self.button = QToolButton()
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.button.setAutoRaise(True)
        self.button.clicked.connect(self.clicked)
        explain(self.button, "status:SPACE", Side.ABOVE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        for signal in (
            events.active_document_changed,
            events.viewports_changed,
            events.document_changed,
            events.document_closed,
        ):
            signal.connect(lambda _event: self.show_active())
        self.show_active()

    def retranslate(self) -> None:
        self.show_active()

    @property
    def on_paper(self) -> bool:
        """Whether the active drawing is worked on the paper of a layout."""
        document = self._session.active
        return document is not None and document.is_open and document.current_layout is not None

    def show_active(self) -> None:
        document = self._session.active
        self.button.setText(tr("PAPER") if self.on_paper else tr("MODEL"))
        self.button.setEnabled(
            document is not None
            and document.is_open
            and self._session.block_editor_of(document) is None
        )


class TransparencySwitch(QWidget):
    """Show/Hide Transparency (TRANSPARENCYDISPLAY, ADR 0048 D1), the status
    bar's switch: the user's setting, the same for every drawing and kept
    with the application's settings, no edit of any drawing."""

    NAME = "TRANSPARENCY"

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
        explain(self.button, f"status:{self.NAME}", Side.ABOVE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        events.transparency_display_changed.connect(lambda _event: self.show_setting())
        self.retranslate()
        self.show_setting()

    def retranslate(self) -> None:
        self.action.setText(tr("TPY"))
        self.action.setToolTip(tr("Show/Hide Transparency (TRANSPARENCYDISPLAY)"))

    def set_theme(self, theme: Theme) -> None:
        """Its icon alone where the theme has one; its name otherwise."""
        _show_icon(self.action, self.button, drafting_icon(self.NAME, theme))

    def show_setting(self) -> None:
        """Shows the setting without echoing it back."""
        self.action.blockSignals(True)
        self.action.setChecked(self._session.transparency_display)
        self.action.blockSignals(False)


class DynamicInputSwitch(QWidget):
    """Dynamic Input (DYNMODE, F12, ADR 0062 D1), the status bar's DYN: the
    user's setting, the same for every drawing; turned off, it remembers
    which parts were on. A right click opens its tab of Drafting Settings,
    as AutoCAD's."""

    NAME = "DYN"

    def __init__(
        self, drafting: Drafting, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("dynamic_input_switch")
        self._drafting = drafting
        self.action = QAction(self)
        self.action.setCheckable(True)
        self.action.setShortcut(QKeySequence(Qt.Key.Key_F12))
        self.action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.action.toggled.connect(
            lambda on: drafting.set_dynamic_input(drafting.dynamic_input.switched(on))
        )
        self.button = QToolButton()
        self.button.setDefaultAction(self.action)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.button.setIconSize(QSize(18, 18))
        # On: the selection focus, as the other switches.
        self.button.setStyleSheet(toggle_focus_style())
        explain(self.button, f"status:{self.NAME}", Side.ABOVE)
        self.menu = QMenu(self)
        self.menu.setObjectName("dynamic_input_menu")
        self.settings_action = self.menu.addAction("")
        self.settings_action.setObjectName("dynamic_input_settings")
        self.button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.button.customContextMenuRequested.connect(
            lambda at: popup(self.menu, self.button.mapToGlobal(at))
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        events.drafting_changed.connect(lambda _event: self.show_setting())
        self.retranslate()
        self.show_setting()

    def retranslate(self) -> None:
        self.action.setText(tr("DYN"))
        self.action.setToolTip(tr("Dynamic Input (F12). Right-click for its settings."))
        self.settings_action.setText(tr("&Dynamic Input Settings…"))

    def set_theme(self, theme: Theme) -> None:
        """Its icon alone where the theme has one; its name otherwise."""
        _show_icon(self.action, self.button, drafting_icon(self.NAME, theme))

    def show_setting(self) -> None:
        """Shows the setting without echoing it back."""
        self.action.blockSignals(True)
        self.action.setChecked(self._drafting.dynamic_input.on)
        self.action.blockSignals(False)
