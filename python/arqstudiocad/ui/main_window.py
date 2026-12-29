"""Main window: document tabs, menus, the command window, the layers,
properties and history panels, language switch and About."""

import logging
import math
import os
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import (
    QChildEvent,
    QEvent,
    QLocale,
    QPoint,
    QPointF,
    QRect,
    QSettings,
    QSize,
    Qt,
    QTimer,
    qVersion,
)
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QColor,
    QCursor,
    QIcon,
    QKeySequence,
    QPalette,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFrame,
    QLabel,
    QMainWindow,
    QMenu,
    QMenuBar,
    QMessageBox,
    QProgressBar,
    QStackedWidget,
    QTabBar,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from arqstudiocad import _core
from arqstudiocad.application import choose_language
from arqstudiocad.block_tables import DATA, tied_message
from arqstudiocad.commands import (
    Command,
    CommandContext,
    CommandRunner,
    CommandScript,
    Outcome,
    UiServices,
    ViewControl,
    Worker,
)
from arqstudiocad.commands.aliases import AliasSettings
from arqstudiocad.commands.blocks import edit_clicked
from arqstudiocad.commands.budget import block_data_named
from arqstudiocad.commands.builtin import DEFAULT_SAVE_EXTENSION, builtin_registry, open_command
from arqstudiocad.commands.grips import grip_edit, shown_grips
from arqstudiocad.commands.layouts import (
    delete_layout,
    duplicate_layout,
    move_layout,
    rename_layout,
)
from arqstudiocad.commands.tables import (
    block_in_cell,
    block_of_row,
    block_table_of,
    export_of,
)
from arqstudiocad.core import (
    CadChangeSet,
    CadDocument,
    CadError,
    CadGridSnap,
    CadGrip,
    CadUnits,
    CadValueList,
    LossyConversionError,
    OverwritesDamagedError,
)
from arqstudiocad.drafting import (
    additional_angles_from_text,
    additional_angles_text,
    polar_increment_from_text,
    polar_increment_text,
    snaps_from_text,
    snaps_text,
)
from arqstudiocad.dynamic_input import DynamicInput
from arqstudiocad.events import (
    ActiveDocumentChanged,
    AnnotationsChanged,
    AutoScaleChanged,
    CommandFinished,
    CommandMessage,
    CommandPrompt,
    DocumentChanged,
    DocumentClosed,
    DocumentOpened,
    DraftingChanged,
    Event,
    EventBus,
    GridSnapChanged,
    LanguageChanged,
    LineweightDisplayChanged,
    MenuBarChanged,
    NavigationDisplayChanged,
    OptionsChanged,
    PlotStylesChanged,
    SelectionChanged,
    TransparencyDisplayChanged,
    ViewportsChanged,
    ViewportsScaled,
    VisualStyleChanged,
    WorkStarted,
)
from arqstudiocad.gpu import ShadingBench, bench_shading
from arqstudiocad.i18n import available_languages, current_language, set_language, tr
from arqstudiocad.plot_styles import PlotStyleLibrary, sheet_of
from arqstudiocad.product import APP_NAME
from arqstudiocad.recent_files import same_file
from arqstudiocad.renderer import (
    AUTOMATIC,
    SHADED_ON_SETTING,
    CardState,
    Choice,
    Sentinel,
    forced_shading,
    keep_shading,
    kept_shading,
    plan,
    probe,
    renderer_settings,
    shading_key,
    survey,
)
from arqstudiocad.session import DEFAULT_PREVIEW_LOOK, PreviewLook, Session
from arqstudiocad.snapping import SNAP_TYPES
from arqstudiocad.ui.actions import CommandActions
from arqstudiocad.ui.annotation_scale_button import AnnotationScaleButton
from arqstudiocad.ui.auto_hide import AutoHide
from arqstudiocad.ui.background import GRAPHICS_WORKERS, QtWorker
from arqstudiocad.ui.blocks_panel import BlocksPanel
from arqstudiocad.ui.budget_panel import BudgetPanel
from arqstudiocad.ui.cell_formulas import functions_of
from arqstudiocad.ui.color_books import keep_own_in
from arqstudiocad.ui.command_help import set_help_key
from arqstudiocad.ui.command_icons import (
    command_icon,
    palette_icon,
    recent_files_icon,
    start_page_icon,
)
from arqstudiocad.ui.command_window import CommandWindow
from arqstudiocad.ui.context_menu import command_menu, inside, model_space_menu
from arqstudiocad.ui.custom_palettes import CustomPalettes
from arqstudiocad.ui.document_tabs import DocumentTabs, strip_style
from arqstudiocad.ui.drafting_bar import (
    DraftingBar,
    DynamicInputSwitch,
    GridSwitch,
    IsodraftSwitch,
    LineweightSwitch,
    SnapSwitch,
    SpaceSwitch,
    TransparencySwitch,
)
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.hatch_tools import HatchTools, hatch_controls
from arqstudiocad.ui.help_popup import describe_all, explain
from arqstudiocad.ui.history_panel import HistoryPanel
from arqstudiocad.ui.interface_font import GENERAL, InterfaceFont, dress, section
from arqstudiocad.ui.layers_panel import LayersPanel
from arqstudiocad.ui.layout_paper import given_paper
from arqstudiocad.ui.linetype_render import linetype_shape_glyphs
from arqstudiocad.ui.list_settings import (
    save_settings,
    saved_settings,
    settings_in_use,
    use_settings,
)
from arqstudiocad.ui.model_space import ModelSpace
from arqstudiocad.ui.options_dialog import (
    Options,
    OptionsDialog,
    RightClick,
    changed_keys,
    save_options,
    saved_options,
)
from arqstudiocad.ui.other_places import places_elsewhere
from arqstudiocad.ui.palette_layout import (
    BOTTOM,
    COMMAND_LINE_LOCATIONS,
    COMMAND_LINE_MODES,
    DOCKED,
    FLOAT,
    LEFT,
    LOCATIONS,
    LOCATIONS_SETTING,
    MODES_SETTING,
    ORDER_SETTING,
    PANEL_MODES,
    RIGHT,
    STACK,
    TAB,
    ArrangementWatcher,
    FixedSeparators,
    Palette,
    arrange,
    clear_of,
    docked_at,
    location_of,
    merged,
    set_thickness,
    share_length,
    tab_order,
    thickness,
)
from arqstudiocad.ui.pointer_fields import PromptTip
from arqstudiocad.ui.popup import popup
from arqstudiocad.ui.previews import Previews
from arqstudiocad.ui.properties_panel import PropertiesPanel
from arqstudiocad.ui.qt_services import QtUiServices
from arqstudiocad.ui.qt_translations import QtTranslations
from arqstudiocad.ui.quick_access import DropDownAction, QuickAccessToolbar
from arqstudiocad.ui.recent_files_panel import RecentFilesPopup
from arqstudiocad.ui.recent_menu import RecentFilesMenu
from arqstudiocad.ui.ribbon_controls import ribbon_controls
from arqstudiocad.ui.snap_menu import snap_menu
from arqstudiocad.ui.start_page import FullWindow, StartPage
from arqstudiocad.ui.start_page_files import VIEWS as START_PAGE_VIEWS
from arqstudiocad.ui.table_editor import hold_message
from arqstudiocad.ui.table_tools import (
    FormulaBar,
    FormulaHint,
    TableTools,
    refusal,
    table_controls,
    table_panels,
)
from arqstudiocad.ui.theme import THEME_SETTING, THEMES, Theme, apply_theme, as_theme, theme_title
from arqstudiocad.ui.units_button import UnitsButton
from arqstudiocad.ui.viewport import GPU_VIEWPORT_ENV, Viewport, window_system
from arqstudiocad.ui.viewport_menus import (
    LayoutsPanel,
    ViewPanel,
    controls_menu,
    display_titles,
    layout_of,
    style_menu,
    view_title,
)
from arqstudiocad.ui.viewport_tools import ViewportSwitch, ViewportTools, viewport_controls
from arqstudiocad.ui.workspace_switcher import WorkspaceSwitcher, budget_moved_setting
from arqstudiocad.workspaces import (
    BLOCK_EDITOR,
    HATCHING,
    LAYOUT_SHEET,
    QUICK_ACCESS_TOOLBAR,
    RECENT_FILES_BUTTON,
    TABLE_EDITOR,
    VIEWPORTS_PANEL,
    VIEWS_PANEL,
    Layout,
    WorkspaceRegistry,
    builtin_workspaces,
    default_toolbars,
    group_order,
    tab_arrangement,
)

_log = logging.getLogger(__name__)

LANGUAGE_SETTING = "language"

if TYPE_CHECKING:
    from arqstudiocad.commands.hatch_editing import Clicked, HatchEditing, HatchShown
    from arqstudiocad.fill_library import FillLibrary
    from arqstudiocad.hatch_patterns import HatchPattern
    from arqstudiocad.hatch_settings import Filling
    from arqstudiocad.pattern_drafts import PatternDraft
    from arqstudiocad.pattern_library import PatternLibrary
    from arqstudiocad.ui.hatch_preview import HatchPreview
    from arqstudiocad.ui.missing_scales_notice import MissingScalesOffer
    from arqstudiocad.ui.palettes_dialog import PaletteSettingsDialog
    from arqstudiocad.value_library import ValueLibrary

#: AutoCAD's STARTUP: 0 shows the start page at start-up, 1 starts on a new
#: drawing instead (ADR 0063 D1).
STARTUP_SETTING = "startup"
#: The start page's view of the recent drawings (ADR 0063 D3).
START_PAGE_VIEW_SETTING = "start_page_view"
#: The commands whose menu entries stay on the start page; the others need a
#: drawing in front, or show what the page hides (ADR 0063 D1).
WITHOUT_DRAWING = frozenset(
    {"NEW", "OPEN", "OPTIONS", "DSETTINGS", "RIBBONTABS", "CUI", "ALIASEDIT", "TOOLBAR"}
)
#: Whether transparency is shown (TRANSPARENCYDISPLAY, ADR 0048 D1): the
#: user's, kept with the application's settings, on at first.
TRANSPARENCY_SETTING = "transparency_display"
#: Whether the menu bar shows in the Ribbon layout (MENUBAR, ADR 0049 D5):
#: the user's, kept with the application's settings, shown at first.
MENU_BAR_SETTING = "menubar"
#: Whether a scale chosen is given to all the annotations (ANNOAUTOSCALE).
AUTO_SCALE_SETTING = "annotations/auto_scale"
#: The user's command aliases, as JSON (ADR 0055 D4).
ALIASES_SETTING = "aliases"
#: Whether the view cube and the navigation bar show over model space
#: (NAVVCUBE, NAVBAR, ADR 0050 D1): the user's, shown at first.
VIEW_CUBE_SETTING = "navvcube"
NAVIGATION_BAR_SETTING = "navbar"
#: Whether the viewport controls and the world axes show (VPCONTROL,
#: UCSICON, ADR 0050 D1): the user's, shown at first.
VIEWPORT_CONTROLS_SETTING = "vpcontrol"
WORLD_AXES_SETTING = "ucsicon"
#: Each of what shows over model space, by its field of NavigationDisplay,
#: and the setting it is kept as.
DISPLAY_SETTINGS = {
    "view_cube": VIEW_CUBE_SETTING,
    "navigation_bar": NAVIGATION_BAR_SETTING,
    "viewport_controls": VIEWPORT_CONTROLS_SETTING,
    "world_axes": WORLD_AXES_SETTING,
}
#: Whether the running object snaps are on (F3) and which (milestone
#: 02.16): the user's, as AutoCAD keeps OSMODE, not the drawing's.
OSNAP_SETTING = "osnap"
SNAPS_SETTING = "osnap_snaps"
#: Whether object snap tracking is on (F11): the user's, as AutoCAD keeps
#: AUTOSNAP.
OTRACK_SETTING = "otrack"
#: Whether polar tracking is on (F10) and its increment angle, in degrees
#: (milestone 02.17): the user's, as AutoCAD keeps AUTOSNAP and POLARANG.
POLAR_SETTING = "polar"
POLAR_INCREMENT_SETTING = "polar_increment"
#: The rest of the Polar Tracking tab, the user's too, as AutoCAD keeps
#: POLARADDANG and POLARMODE: the additional angles in degrees, whether
#: they are used, whether angles are measured from the last segment and
#: whether object snap tracking follows every polar angle.
POLAR_ADDITIONAL_SETTING = "polar_additional"
POLAR_USE_ADDITIONAL_SETTING = "polar_use_additional"
#: The additional angles turned off one by one, in degrees, as
#: POLAR_ADDITIONAL_SETTING (maintainer, 2026-12-10).
POLAR_ADDITIONAL_OFF_SETTING = "polar_additional_off"
POLAR_RELATIVE_SETTING = "polar_relative"
OTRACK_POLAR_SETTING = "otrack_polar"
#: The snap's type and PolarSnap's distance (milestone 02.18): the user's,
#: as AutoCAD keeps SNAPTYPE and POLARDIST, not the drawing's.
SNAP_TYPE_SETTING = "snap_type"
POLAR_DISTANCE_SETTING = "polar_distance"
#: Dynamic Input's settings, AutoCAD's names (ADR 0062 D1): the user's.
DYNMODE_SETTING = "dynmode"
DYNPICOORDS_SETTING = "dynpicoords"
DYNPIFORMAT_SETTING = "dynpiformat"
DYNPROMPT_SETTING = "dynprompt"
DYNTOOLTIPS_SETTING = "dyntooltips"
TOOLTIPSIZE_SETTING = "tooltipsize"
TOOLTIPTRANSPARENCY_SETTING = "tooltiptransparency"
#: :class:`DynamicInput`'s fields and the settings they are kept as.
DYNAMIC_INPUT_SETTINGS = {
    "mode": DYNMODE_SETTING,
    "coords": DYNPICOORDS_SETTING,
    "format": DYNPIFORMAT_SETTING,
    "prompt": DYNPROMPT_SETTING,
    "tooltips": DYNTOOLTIPS_SETTING,
    "size": TOOLTIPSIZE_SETTING,
    "transparency": TOOLTIPTRANSPARENCY_SETTING,
}
#: Initial height of the command window, in pixels.
COMMAND_WINDOW_HEIGHT = 140
#: The palettes as Palette Settings lists them at first: the panels, then
#: the command line.
PALETTE_ORDER = ("layers", "properties", "blocks", "budget", "history", "command_line")
#: How thick a side newly given palettes is: the left or the right, the top
#: or the bottom (ADR 0058 D3).
DEFAULT_SIDE_SIZE = 300
#: The palettes' modes at first (maintainer, 2026-12-14): tabs, but for
#: Layers and Budget, floating; the command line docked.
DEFAULT_PALETTE_MODES = {
    "layers": FLOAT,
    "properties": TAB,
    "blocks": TAB,
    "budget": FLOAT,
    "history": TAB,
    "command_line": DOCKED,
}
DEFAULT_BAND_SIZE = 180
#: Their sides at first: the panels on the right, the command line at the
#: bottom.
DEFAULT_PALETTE_LOCATIONS = {
    **{name: RIGHT for name in PALETTE_ORDER if name != "command_line"},
    "command_line": BOTTOM,
}


class TopRows(QWidget):
    """The window's top rows, under the system's title bar (ADR 0049 D3, the
    ribbon brief §2): the quick access toolbar, then the menu bar, each
    closed by a line as the approved mockup draws them.

    Made, a child of the window, before the window's actions: a child is
    destroyed in the order it was made, so the rows go before the actions
    they show. The other way round, each action dying took itself out of a
    toolbar being torn down with the window, and crashed (CI, Linux and
    macOS, 2026-12-21)."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setObjectName("top_rows")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self.lines: list[QFrame] = []
        #: The menu bar, made here so that it comes before the actions too.
        self.menu_bar = QMenuBar(self)
        self.menu_bar.setObjectName("menu_bar")

    def add_rows(self, quick_access: QToolBar) -> None:
        """The quick access toolbar, a child of these rows, then the menu
        bar, each with its line."""
        self.quick_access = quick_access
        layout = self._layout
        for row in (quick_access, self.menu_bar):
            line = QFrame(self)
            line.setFrameShape(QFrame.Shape.HLine)
            line.setFrameShadow(QFrame.Shadow.Plain)
            line.setForegroundRole(QPalette.ColorRole.Mid)
            line.setFixedHeight(1)
            line.setVisible(not row.isHidden())
            layout.addWidget(row)
            layout.addWidget(line)
            self.lines.append(line)

    def show_rows(self, quick_access: bool, menu_bar: bool) -> None:
        """Shows or hides each row with its line, and takes the new height
        at once, not at Qt's next layout pass: the window's rows under them
        move in the same step."""
        for row, line, shown in zip(
            (self.quick_access, self.menu_bar), self.lines, (quick_access, menu_bar), strict=True
        ):
            row.setVisible(shown)
            line.setVisible(shown)
        layout = self.layout()
        if layout is not None:
            layout.activate()


def saved_dynamic_input(settings: QSettings) -> DynamicInput:
    """Dynamic Input's settings as kept (ADR 0062 D1), each one that is
    missing or not one of its values as at first."""
    kept = DynamicInput()
    for field, key in DYNAMIC_INPUT_SETTINGS.items():
        try:
            # An INI file keeps it as text.
            value = int(settings.value(key, getattr(kept, field)))  # type: ignore[call-overload]
            kept = replace(kept, **{field: value})
        except (TypeError, ValueError):
            continue
    return kept


def _hatch_editor_name() -> str:
    """What the Hatch tab is called while it changes a hatch."""
    return tr("Hatch Editor")


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings: QSettings | None = None,
        bus: EventBus | None = None,
        ui: UiServices | None = None,
        worker: Worker | None = None,
        workspaces: WorkspaceRegistry | None = None,
        graphics_worker: Worker | None = None,
        safe_mode: bool = False,
        sentinel: Sentinel | None = None,
        palettes_file: Path | None = None,
        library_file: Path | None = None,
        patterns_file: Path | None = None,
        fills_file: Path | None = None,
        plot_styles_folder: Path | None = None,
        sheet_templates_folder: Path | None = None,
        interface_font: InterfaceFont | None = None,
    ) -> None:
        """``palettes_file``: where the user's custom palettes are kept;
        None keeps them for this session only (ADR 0058 D8).
        ``library_file``: the same for their library of lists of values
        (ADR 0060 D6), read when it is first shown. ``patterns_file``: the
        same for their hatch patterns, and ``fills_file`` for their colors
        and gradients (ADR 0070 D2). ``plot_styles_folder``: the folder of
        their plot style tables (ADR 0074 D2); without one, only ours.
        ``sheet_templates_folder``: that of their templates of sheets (D12).
        ``interface_font``: what sets the interface's font (ADR 0068); None
        leaves the system's."""
        super().__init__()
        self._interface_font = interface_font
        self._settings = settings
        #: What draws the viewports (ADR 0034 D5), the CPU until chosen.
        self._renderer = Choice()
        #: Every graphics card on every API and whether it draws, for
        #: Options; None until surveyed (ADR 0034, "After 02.7").
        self._survey: list[CardState] | None = None
        self._surveying: list[Callable[[Sequence[CardState]], None]] = []
        self._survey_running = False
        #: What chose the renderer this session (``CHOSEN_BY``).
        self._chosen_by = "automatic"
        self._safe_mode = safe_mode
        self._sentinel = sentinel
        #: Counts the choices asked, so an older probe's answer is dropped.
        self._choosing = 0
        #: Whether the CPU paints the shaded styles while the GPU presents
        #: (ADR 0064): None until it is known for this card.
        self._shade_on_cpu: bool | None = None
        #: The cards whose shading is being, or could not be, timed.
        self._benched: set[str] = set()
        #: The Options dialog's settings but language and theme (ADR 0029 D5).
        self._options = saved_options(settings)
        #: How each dropdown opens (ADR 0060 D5).
        use_settings(saved_settings(settings))
        self.bus = bus if bus is not None else EventBus()
        self.events = QtEventBridge(self.bus, self)
        self.events.language_changed.connect(self._on_language_changed)
        self.session = Session(self.bus)
        self.session.preview_look = self._preview_look
        if settings is not None:
            shown = settings.value(TRANSPARENCY_SETTING, True)
            # An INI file keeps it as text; anything else, on.
            self.session.set_transparency_display(shown not in (False, "false"))
            menu_bar = settings.value(MENU_BAR_SETTING, True)
            self.session.set_menu_bar(menu_bar not in (False, "false"))
            auto_scale = settings.value(AUTO_SCALE_SETTING, False)
            self.session.auto_scale.set_on(auto_scale in (True, "true"))
            self.session.set_navigation_display(
                **{
                    field: settings.value(key, True) not in (False, "false")
                    for field, key in DISPLAY_SETTINGS.items()
                }
            )
            self._restore_drafting(settings)
        #: Each open drawing's current viewport, the one commands use.
        self.viewports: dict[int, Viewport] = {}
        #: Each open drawing's tab: its tiled viewports (ADR 0052).
        self.model_spaces: dict[int, ModelSpace] = {}
        #: The point, object or selection a command asks for now, given to
        #: the current viewport, and to the next if another becomes current.
        self._prompt: CommandPrompt | None = None
        #: The table cell the running command leaves open for writing, once
        #: it ends: the drawing's id, the table, its row and column.
        self._cell_to_write: tuple[int, int, int, int] | None = None
        self.ui = (
            ui
            if ui is not None
            else QtUiServices(
                self,
                self.viewport_for,
                self.show_panel,
                settings,
                self.show_options,
                self.show_drafting_settings,
                self.show_interface_settings,
                self.show_palettes,
                self._show_start_page_command,
                self.write_table_cell,
                self.show_hatch_patterns,
                self.own_hatch_patterns,
                self.show_hatching,
            )
        )
        self.worker = worker if worker is not None else QtWorker(self)
        #: The graphics checks' own thread: the renderer's probe and the
        #: cards' survey never hold one of opening and saving's (2026-11-11).
        #: A worker given for the window serves both, as tests give one.
        if graphics_worker is not None:
            self.graphics_worker: Worker = graphics_worker
        elif worker is not None:
            self.graphics_worker = worker
        else:
            self.graphics_worker = QtWorker(self, GRAPHICS_WORKERS, "arq-graphics")
        self.runner = CommandRunner(
            builtin_registry(), CommandContext(self.session, self.ui, self.worker)
        )
        # The user's command aliases, one set for every workspace (ADR 0055 D4).
        if settings is not None:
            self.runner.registry.set_alias_settings(
                AliasSettings.from_json(settings.value(ALIASES_SETTING))
            )
        self.top_rows = TopRows(self)
        self.command_actions = CommandActions(self.runner, self)
        self.command_window = CommandWindow(self.runner, self.events, self)
        self.command_window.snap_cycle = self._cycle_snap
        self.command_window.set_text_color(self._options.command_line_color)
        #: The model-space context menu shown last (ADR 0029 D1).
        self.context_menu: QMenu | None = None
        self.prompt_menu: QMenu | None = None
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.command_window)
        # A few lines, as in AutoCAD; the user can drag it taller.
        self.resizeDocks([self.command_window], [COMMAND_WINDOW_HEIGHT], Qt.Orientation.Vertical)
        # The panels, on the right: layers and properties as tabs, history below.
        self.layers_panel = LayersPanel(self.session, self.events, self)
        self.properties_panel = PropertiesPanel(self.session, self.events, self)
        self.history_panel = HistoryPanel(self.session, self.events, self)
        self.blocks_panel = BlocksPanel(self.session, self.events, self.runner, self, settings)
        self.budget_panel = BudgetPanel(self.session, self.events, self.runner, self)
        self.panels: dict[str, QDockWidget] = {
            "layers": self.layers_panel,
            "properties": self.properties_panel,
            "blocks": self.blocks_panel,
            "history": self.history_panel,
            "budget": self.budget_panel,
        }
        for dock in self.panels.values():
            section(dock, "palettes")
        right = Qt.DockWidgetArea.RightDockWidgetArea
        # Panels move, float and dock on any side, side by side or as tabs,
        # and a tab group drags as one, as AutoCAD's palettes (ADR 0015).
        # Side panels take the full height, the command window between them.
        self.setDockOptions(
            QMainWindow.DockOption.AnimatedDocks
            | QMainWindow.DockOption.AllowNestedDocks
            | QMainWindow.DockOption.AllowTabbedDocks
            | QMainWindow.DockOption.GroupedDragging
        )
        for corner, side in (
            (Qt.Corner.TopLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea),
            (Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea),
            (Qt.Corner.TopRightCorner, Qt.DockWidgetArea.RightDockWidgetArea),
            (Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea),
        ):
            self.setCorner(corner, side)
        # Split before tabifying: splitting a tabified dock adds a tab.
        self.addDockWidget(right, self.layers_panel)
        self.splitDockWidget(self.layers_panel, self.history_panel, Qt.Orientation.Vertical)
        self.tabifyDockWidget(self.layers_panel, self.properties_panel)
        self.tabifyDockWidget(self.layers_panel, self.blocks_panel)
        # The Budget panel, a palette among the others, closed at first
        # (maintainer, 2026-11-19; across the bottom until then, ADR 0028).
        self.tabifyDockWidget(self.layers_panel, self.budget_panel)
        # The Blocks palette starts closed, as AutoCAD's (ADR 0025 D2).
        self.blocks_panel.hide()
        self.budget_panel.hide()
        self.layers_panel.raise_()
        #: The pins: a panel stays open, or collapses to a tab on its side.
        # Unpinned, each slides out at least wide enough for what it holds:
        # its columns and buttons uncut (maintainer, 2026-11-20).
        useful = {
            self.layers_panel: 300,
            self.properties_panel: 260,
            self.blocks_panel: 320,
            self.history_panel: 200,
            self.budget_panel: 480,
        }
        self.auto_hide = AutoHide(self, self.panels.values(), settings, useful)
        #: The user's own palettes (ADR 0058 D5 to D8): each a palette
        #: among the panels, its dock made once the theme is known.
        self.custom_palettes = CustomPalettes(self, palettes_file)
        self._library_file = library_file
        self._library: ValueLibrary | None = None
        self._patterns_file = patterns_file
        #: The user's hatch patterns, for a window without their file.
        self._own_patterns: PatternLibrary | None = None
        #: The same for their colors and gradients.
        self._fills_file = fills_file
        self._own_fills: FillLibrary | None = None
        if fills_file is not None:
            keep_own_in(fills_file)
        # A palette's button toggles it and is pressed while it is open
        # (ADR 0025 D2), agreeing with its item in the View menu.
        self._palette_button("BLOCKSPALETTE", self.blocks_panel)
        self._palette_button("LAYER", self.layers_panel)
        self._palette_button("PROPERTIES", self.properties_panel)
        self._palette_button("BUDGET", self.budget_panel)
        #: Active Palettes (PALETTES, maintainer 2026-12-14), made the
        #: first time it opens; its button pressed while any palette is.
        self.palettes_dialog: PaletteSettingsDialog | None = None
        #: The modes and order chosen there last (Palette Settings).
        modes, order, locations = self._default_palette_layout()
        self._palette_modes: dict[str, str] = modes
        self._palette_order: list[str] = order
        #: The sides chosen last (ADR 0058 D2): a floating palette docks
        #: there again.
        self._palette_locations: dict[str, str] = locations
        #: Whether the palettes' modes, order and sides were kept from
        #: before (Palette Settings).
        self.palette_layout_kept = settings is not None and settings.contains(MODES_SETTING)
        if settings is not None:
            known = set(order)
            saved = settings.value(MODES_SETTING)
            for item in saved.split(",") if isinstance(saved, str) and saved else []:
                name, _, mode = item.partition(":")
                if name in known and mode in (*PANEL_MODES, DOCKED):
                    self._palette_modes[name] = mode
            saved = settings.value(LOCATIONS_SETTING)
            for item in saved.split(",") if isinstance(saved, str) and saved else []:
                name, _, place = item.partition(":")
                places = COMMAND_LINE_LOCATIONS if name == "command_line" else LOCATIONS
                if name in known and place in places:
                    self._palette_locations[name] = place
            saved = settings.value(ORDER_SETTING)
            names = saved.split(",") if isinstance(saved, str) and saved else []
            names = list(dict.fromkeys(n for n in names if n in known))
            if set(PALETTE_ORDER) <= set(names):
                self._palette_order = merged(order, names)
        #: Whether the palettes are placed: by the workspace's arrangement
        #: kept, or in their first places once the window shows.
        self._palettes_placed = False
        #: Whether a workspace's arrangement kept was put back.
        self.arrangement_restored = False
        #: The palettes' sizes, places and modes kept soon after each
        #: change, in the workspace's arrangement (ADR 0058 D8).
        self.arrangement_watcher = ArrangementWatcher(self, self._keep_arrangement)
        for watched in self.palette_docks().values():
            self.arrangement_watcher.watch(watched)
        # Docked palettes change only their side's thickness (ADR 0058 D3).
        self.fixed_separators = FixedSeparators(self)
        self.command_actions.toggle("PALETTES", self._palettes_unpressed, self.any_palette_open)
        # Pressed while the sheet in front is seen as plotted (ADR 0074 D4).
        self.command_actions.toggle(
            "ASPLOTTED", lambda: self.command_actions.run("ASPLOTTED"), self.seen_as_plotted
        )
        for signal in (
            self.events.active_document_changed,
            self.events.viewports_changed,
            self.events.document_changed,
            self.events.document_closed,
        ):
            signal.connect(lambda _event: self._show_as_plotted())
        self.events.plot_styles_changed.connect(self._on_plot_styles_changed)
        for dock in (*self.panels.values(), self.command_window):
            dock.toggleViewAction().toggled.connect(lambda _on: self._show_palettes_state())
        #: :meth:`share_sides` is to run once the event loop turns.
        self._share_waits = False
        # A palette opened or closed on a side: the places there share
        # its length again (ADR 0058 D3).
        for dock in self.palette_docks().values():
            dock.visibilityChanged.connect(self._share_later)
        # A stacked palette's title gets its arrow, wherever it is put.
        for dock in self.panels.values():
            for signal in (dock.topLevelChanged, dock.dockLocationChanged):
                signal.connect(lambda *_args: QTimer.singleShot(0, self.update_folds))
        self._show_palettes_state()
        self.update_folds()
        for signal in (
            self.events.active_document_changed,
            self.events.document_saved,
            self.events.document_changed,
        ):
            signal.connect(self._update_title)
        self._qt_translations = QtTranslations()
        self._qt_translations.apply(current_language())

        self._welcome = QLabel()
        self._welcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tabs = DocumentTabs()
        self.tabs.changing.connect(self._before_tab_shown)
        self.tabs.currentChanged.connect(self._on_tab_chosen)
        self.tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        # Between a drawing's own tabs (ADR 0072 D2), AutoCAD's keys.
        for keys, step in (("Ctrl+PgUp", -1), ("Ctrl+PgDown", 1)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(partial(self._step_layout, step))
        self._stack = QStackedWidget()
        self._stack.addWidget(self._welcome)
        self._stack.addWidget(self.tabs)
        # The drawings' tabs across the whole window, above the panels, as
        # AutoCAD's file tabs: a strip of their own, under the ribbon or the
        # toolbars, which the workspaces insert above it.
        self.tabs_strip = QToolBar(self)
        self.tabs_strip.setObjectName("document_tabs")
        self.tabs_strip.setMovable(False)
        self.tabs_strip.setFloatable(False)
        self.tabs_strip.toggleViewAction().setVisible(False)
        # Start Page's house, left of the drawings' tabs, where the Start tab
        # was: it shows only while that tab is closed (maintainer, 2026-12-21).
        self.start_page_button = QToolButton()
        self.start_page_button.setObjectName("start_page_button")
        self.start_page_button.setAutoRaise(True)
        self.start_page_button.setFixedSize(26, 23)
        self.start_page_button.setIconSize(QSize(16, 16))
        self.start_page_button.clicked.connect(lambda: self.command_actions.run("STARTPAGE"))
        explain(self.start_page_button, "STARTPAGE")
        self._start_page_place = self.tabs_strip.addWidget(self.start_page_button)
        self.tabs_strip.addWidget(self.tabs.bar)
        #: What is done to the cells selected in a table (ADR 0069 D5), and
        #: their name and contents, beside the drawings' tabs.
        self.table_tools = TableTools(self, self._settings)
        self.properties_panel.follow_cells(self.table_tools)
        self.table_tools.configure.connect(lambda table: self.runner.start(block_table_of(table)))
        self.table_tools.export.connect(lambda table: self.runner.start(export_of(table)))
        self.table_tools.choose_block.connect(self._choose_cell_block)
        self.table_tools.order_groups.connect(self.show_group_order)
        self.formula_bar = FormulaBar(self.table_tools)
        #: What the ribbon does to the hatch being made (ADR 0070 D4), and
        #: that hatch seen in the drawing.
        self.hatch_tools = HatchTools(self)
        self.hatch_preview: HatchPreview | None = None
        #: The notice of the annotations a viewport leaves out, once needed.
        self.missing_scales: MissingScalesOffer | None = None
        self.hatch_tools.answer = lambda text: self.runner.execute(text)
        self.hatch_tools.leave = self._focus_drawing
        self.hatch_tools.ask = self._ask_hatch_click
        self.hatch_tools.finish = self._leave_hatches
        self.hatch_tools.manage = self.choose_filling
        self.hatch_tools.patterns = self.offered_patterns
        self.hatch_tools.library = self.fill_library
        self.properties_panel.hatches = self._hatches_changed_by
        self.properties_panel.patterns = self.offered_patterns
        self.properties_panel.manage = self.choose_filling
        self.hatch_tools.refreshed.connect(self._show_filled)
        self.hatch_tools.refreshed.connect(self._show_hatch_totals)
        #: What is done to the viewports chosen on a layout (ADR 0072 D4).
        self.viewport_tools = ViewportTools(self.session, self.events, self)
        self.viewport_tools.run = lambda name: self.command_actions.run(name)
        self.viewport_tools.idle = lambda: self.runner.active is None and self.runner.busy is None
        self.viewport_tools.maximized = self._is_maximized
        self.viewport_tools.ask_unit = self._ask_scale_unit
        self.properties_panel.scale_to = self.viewport_tools.scale_to
        self.properties_panel.open_scales = lambda: self.command_actions.run("OBJECTSCALE")
        self.properties_panel.open_units = lambda: self.command_actions.run("UNITS")
        self.properties_panel.ask_unit = self._ask_scale_unit
        section(self.formula_bar, "ribbon")
        self._formula_bar_place = self.tabs_strip.addWidget(self.formula_bar)
        self._formula_bar_place.setVisible(False)
        #: The window has opened on its first tab: from then on the strip
        #: stays, with the house at least.
        self._started = False
        # The quick access toolbar (ADR 0049 D3): the first row at the top,
        # under the system's title bar, in the Ribbon layout only; the menu
        # bar under it (the ribbon brief §2). Qt puts a window's menu bar
        # above all its toolbars, so both rows are the window's menu widget,
        # out of the toolbars' arrangement: no saved arrangement moves them.
        # The one list of recent drawings: File > Open Recent, the start page
        # and the quick access toolbar's Recent Files (ADR 0065).
        self.recent_menu = RecentFilesMenu(settings, self)
        #: The recent drawings' previews (ADR 0063 D5), read on a thread of
        #: their own: a slow drive never holds an opening or a save.
        self.preview_worker: Worker = (
            worker if worker is not None else QtWorker(self, 1, "arq-previews")
        )
        self.previews = Previews(self.preview_worker, self)
        self.recent_popup = RecentFilesPopup(self.recent_menu, settings, self, self.previews)
        recent_panel = self.recent_popup.panel
        recent_panel.open_requested.connect(self._open_recent)
        recent_panel.open_dialog_requested.connect(lambda: self.runner.execute("OPEN"))
        recent_panel.browse_requested.connect(self._browse_for)
        self.recent_button = DropDownAction(self.recent_popup, self)
        self.recent_button.setObjectName("action_recent_files_button")
        set_help_key(self.recent_button, RECENT_FILES_BUTTON)
        #: What a toolbar the user edits can hold: the commands, and the
        #: quick access toolbar's Recent Files.
        self.toolbar_actions: dict[str, QAction] = {
            **self.command_actions.by_command,
            RECENT_FILES_BUTTON: self.recent_button,
        }
        self.quick_access = QuickAccessToolbar(
            self.toolbar_actions,
            self._toggle_menu_bar,
            self.top_rows,
            lambda: self.runner.execute("TOOLBAR"),
        )
        self.quick_access.hide()
        self.top_rows.add_rows(self.quick_access)
        self._menu_bar = self.top_rows.menu_bar
        self.setMenuWidget(self.top_rows)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.tabs_strip)
        self.tabs_strip.hide()
        self.setCentralWidget(self._stack)
        #: The start page (ADR 0063), made when first shown; and the rest of
        #: the window hidden while it is in front (D1).
        self.start_page: StartPage | None = None
        self.full_window = FullWindow(
            self,
            (self.tabs_strip,),
            self.auto_hide.collapse,
            self.auto_hide.keep_hidden,
            self._start_in_front,
        )
        #: The commands' actions disabled while the start page is in front.
        self._held_actions: list[QAction] = []
        self.runner.context.drawing_shown = lambda: not self.full_window.active
        self.runner.context.on_sheet = self._on_sheet
        self.runner.context.layout_paper = lambda: given_paper(self._options.layout_paper)
        self.runner.context.lineweight_default = lambda: self._options.lineweight_default
        self.runner.context.linetype_glyphs = linetype_shape_glyphs
        self.runner.context.plot_styles = PlotStyleLibrary(plot_styles_folder)
        self.runner.context.sheet_templates = sheet_templates_folder
        self.properties_panel.plot_styles = self.runner.context.plot_styles
        self._coordinates = QLabel()
        #: What waits for the plan, in another view (ADR 0030 D4).
        self._view_notice = QLabel()
        #: What the cells selected in a table add up to (ADR 0069 D5).
        self.cell_sums = QLabel()
        self.cell_sums.hide()
        #: What helps with the formula being written in one (ADR 0069 D7).
        self.formula_hint = FormulaHint()
        self.statusBar().addWidget(self.formula_hint, 1)
        self._busy = QProgressBar()
        self._busy.setRange(0, 0)  # busy, without a percentage
        self._busy.setMaximumWidth(120)
        self._busy.hide()
        self.statusBar().addPermanentWidget(self._busy)
        self.statusBar().addPermanentWidget(self.cell_sums)
        self.statusBar().addPermanentWidget(self._view_notice)
        self.statusBar().addPermanentWidget(self._coordinates)
        # PAPER or MODEL (ADR 0072 D4), before the switches, as AutoCAD's.
        self.space_switch = SpaceSwitch(self.session, self.events)
        self.space_switch.clicked.connect(self._switch_space)
        self.statusBar().addPermanentWidget(self.space_switch)
        # The drawing's unit (ADR 0073 D10), beside what the scales go by.
        self.units_button = UnitsButton(self.session, self.events)
        self.units_button.run = lambda name: self.command_actions.run(name)
        self.units_button.idle = self.viewport_tools.idle
        self.units_button.ask_unit = self._ask_scale_unit
        self.statusBar().addPermanentWidget(self.units_button)
        # The model's annotation scale (ADR 0073 D7); on a sheet, in its
        # place, the lock and the scale of the viewports chosen.
        self.annotation_scale_button = AnnotationScaleButton(self.session, self.events)
        self.annotation_scale_button.run = lambda name: self.command_actions.run(name)
        self.annotation_scale_button.idle = self.viewport_tools.idle
        self.annotation_scale_button.ask_unit = self._ask_scale_unit
        self.statusBar().addPermanentWidget(self.annotation_scale_button)
        self.events.annotations_changed.connect(self._on_annotations_changed)
        self.events.auto_scale_changed.connect(self._on_auto_scale_changed)
        self.viewport_switch = ViewportSwitch(self.viewport_tools)
        self.statusBar().addPermanentWidget(self.viewport_switch)
        # The active drawing's grid (F7, 02.18), first, as AutoCAD's.
        self.grid_switch = GridSwitch(self.session, self.events)
        self.statusBar().addPermanentWidget(self.grid_switch)
        self.addAction(self.grid_switch.action)
        # Then the drawing's snap (F9).
        self.snap_switch = SnapSwitch(self.session, self.events)
        self.statusBar().addPermanentWidget(self.snap_switch)
        self.addAction(self.snap_switch.action)
        # Their menus' last item: the Snap and Grid tab, as AutoCAD's.
        for settings_action in (
            self.grid_switch.settings_action,
            self.snap_switch.settings_action,
        ):
            settings_action.triggered.connect(lambda: self.show_drafting_settings("snap_grid"))
        self.events.grid_snap_changed.connect(self._on_grid_snap_changed)
        self.events.viewports_changed.connect(self._on_viewports_changed)
        # Changing the viewports modifies the drawing (as AutoCAD).
        self.events.viewports_changed.connect(self._update_tab_titles)
        self.events.viewports_changed.connect(self._update_title)
        self.events.viewports_changed.connect(lambda _event: self._look_for_missing_scales())
        self.events.viewports_scaled.connect(self._on_viewports_scaled)
        # Running snaps (F3) and ORTHO (F8): the window gets their shortcuts.
        self.drafting_bar = DraftingBar(self.session.drafting, self.events)
        self.statusBar().addPermanentWidget(self.drafting_bar)
        self.addAction(self.drafting_bar.osnap_action)
        self.addAction(self.drafting_bar.otrack_action)
        self.addAction(self.drafting_bar.polar_action)
        self.addAction(self.drafting_bar.ortho_action)
        self.drafting_bar.settings_action.triggered.connect(lambda: self.show_drafting_settings())
        self.drafting_bar.polar_settings_action.triggered.connect(
            lambda: self.show_drafting_settings("polar")
        )
        # Isometric drafting (F5), after the tracking switches, as AutoCAD's.
        self.isodraft_switch = IsodraftSwitch(self.session, self.events)
        self.statusBar().addPermanentWidget(self.isodraft_switch)
        self.addAction(self.isodraft_switch.isoplane_action)
        # Dynamic Input (F12), the user's DYNMODE (ADR 0062 D1), before
        # Show/Hide Lineweight, as AutoCAD's.
        self.dynamic_input_switch = DynamicInputSwitch(self.session.drafting, self.events)
        self.statusBar().addPermanentWidget(self.dynamic_input_switch)
        self.addAction(self.dynamic_input_switch.action)
        self.dynamic_input_switch.settings_action.triggered.connect(
            lambda: self.show_drafting_settings("dynamic_input")
        )
        # Show/Hide Lineweight: the active drawing's LWDISPLAY (ADR 0047 D1).
        self.lineweight_switch = LineweightSwitch(self.session, self.events)
        self.statusBar().addPermanentWidget(self.lineweight_switch)
        self.events.lineweight_display_changed.connect(self._on_lineweight_display_changed)
        # Show/Hide Transparency: the user's TRANSPARENCYDISPLAY (ADR 0048 D1).
        self.transparency_switch = TransparencySwitch(self.session, self.events)
        self.statusBar().addPermanentWidget(self.transparency_switch)
        self.events.transparency_display_changed.connect(self._on_transparency_display_changed)
        self.events.menu_bar_changed.connect(self._on_menu_bar_changed)
        self.events.navigation_display_changed.connect(self._on_navigation_display_changed)
        self.events.drafting_changed.connect(self._on_drafting_changed)
        self.events.command_prompt.connect(self._on_command_prompt)
        self.events.command_finished.connect(self._end_point_prompts)
        self.events.command_cancelled.connect(self._end_point_prompts)
        # Grips show while no command runs, or while one of them is edited.
        self._hot_grip: CadGrip | None = None
        self.events.command_started.connect(self._refresh_grips)
        self.events.command_finished.connect(self._show_hatch_editor)
        self.events.command_cancelled.connect(self._show_hatch_editor)
        self.events.command_finished.connect(self._end_grip_edit)
        self.events.command_cancelled.connect(self._end_grip_edit)
        # A table's cell being written (ADR 0069 D4).
        self.events.command_started.connect(self._finish_cells)
        self.events.command_finished.connect(self._write_cell_asked)
        self.events.command_cancelled.connect(self._write_cell_asked)
        self.events.work_started.connect(self._on_work_started)
        self.events.work_finished.connect(self._on_work_finished)
        for signal in (
            self.events.document_changed,
            self.events.document_saved,
            self.events.block_saved,
        ):
            signal.connect(self._update_tab_titles)
        self.events.document_opened.connect(self._on_document_opened)
        self.events.active_document_changed.connect(self._on_active_document_changed)
        self.events.document_closed.connect(self._on_document_closed)
        self.events.document_changed.connect(self._on_document_changed)
        self.events.selection_changed.connect(self._on_selection_changed)

        menu_bar = self.menuBar()
        section(menu_bar, "menus")
        self._file_menu = menu_bar.addMenu("")
        # File > Open Recent, after Open: the last drawings opened or saved.
        self.recent_menu.open_requested.connect(self._open_recent)
        self.events.document_opened.connect(self._remember_opened)
        self.events.document_saved.connect(lambda event: self.recent_menu.add(event.path))
        for name in ("NEW", "OPEN", "SAVE", "SAVEAS", "CLOSE"):
            self._file_menu.addAction(self.command_actions[name])
            if name == "OPEN":
                self._file_menu.addMenu(self.recent_menu)
        self._file_menu.addSeparator()
        for name in ("PLOT", "PREVIEW", "PUBLISH"):
            self._file_menu.addAction(self.command_actions[name])
        self._file_menu.addSeparator()
        self._start_page_action = self._file_menu.addAction("")
        self._start_page_action.triggered.connect(lambda: self.command_actions.run("STARTPAGE"))
        self._file_menu.addSeparator()
        # The application menu's Drawing Utilities (ADR 0053 D6, maintainer
        # 2026-12-12), until that menu has a delivery of its own (ADR 0049).
        self._utilities_menu = self._file_menu.addMenu("")
        for name in ("UNITS", "PURGE"):
            self._utilities_menu.addAction(self.command_actions[name])
        self._file_menu.addSeparator()
        self._exit_action = self._file_menu.addAction("")
        self._exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self._exit_action.triggered.connect(self.close)

        self._edit_menu = menu_bar.addMenu("")
        for name in ("UNDO", "REDO"):
            self._edit_menu.addAction(self.command_actions[name])

        self._view_menu = menu_bar.addMenu("")
        self._view_menu.addAction(self.command_actions["ZOOM"])
        self._view_menu.addAction(self.command_actions["PAN"])
        self._view_menu.addAction(self.command_actions["3DORBIT"])
        # AutoCAD's View > 3D Views (ADR 0030 D5).
        self._view_menu.addMenu(self.command_actions.views_menu)
        # A layout's viewports (ADR 0072 D4), for the Classic layout too.
        self._layouts_menu = self._view_menu.addMenu("")
        self._layouts_menu.setObjectName("menu_view_layouts")
        for name in ("LAYOUTNEW", "LAYOUT T", "PAGESETUP", "ASPLOTTED", "STYLESMANAGER"):
            self._layouts_menu.addAction(self.command_actions[name])
        self._viewports_menu = self._view_menu.addMenu("")
        self._viewports_menu.setObjectName("menu_view_viewports")
        for name in (
            "MVIEW NE",
            "MVIEW",
            "MVIEW P",
            "MVIEW O",
            "MVIEW F",
            "MVIEW 2",
            "MVIEW 3",
            "MVIEW 4",
        ):
            self._viewports_menu.addAction(self.command_actions[name])
        self._viewports_menu.addSeparator()
        for name in ("VPSCALE", "VPMAX", "VPMIN"):
            self._viewports_menu.addAction(self.command_actions[name])
        # AutoCAD's View > Display: the view cube, the navigation bar, the
        # viewport controls and the world axes (ADR 0050 D1).
        self.display_actions: dict[str, QAction] = {}
        for field in DISPLAY_SETTINGS:
            action = self._view_menu.addAction("")
            action.setCheckable(True)
            action.toggled.connect(
                lambda on, field=field: self.session.set_navigation_display(**{field: on})
            )
            self.display_actions[field] = action
        self._show_navigation_state()
        self._view_menu.addSeparator()
        self._view_menu.addAction(self.command_actions["PALETTES"])
        for panel in (*self.panels.values(), self.command_window):
            self._view_menu.addAction(panel.toggleViewAction())

        self._tools_menu = menu_bar.addMenu("")
        self._language_menu = self._tools_menu.addMenu("")
        self._language_group = QActionGroup(self)
        self._language_actions: dict[str, QAction] = {}
        for pack in available_languages():
            # A language is listed by its own name, so the menu stays readable
            # whichever language is active.
            action = self._language_menu.addAction(pack.name)
            action.setCheckable(True)
            action.triggered.connect(partial(self.change_language, pack.code))
            self._language_group.addAction(action)
            self._language_actions[pack.code] = action
        #: The theme in use: the application applies it on start (ADR 0015).
        self.theme: Theme = THEMES[0]
        if settings is not None:
            self.theme = as_theme(settings.value(THEME_SETTING)) or THEMES[0]
        self._style_tabs()
        self.command_actions.set_theme(self.theme)
        self.table_tools.set_theme(self.theme)
        self.hatch_tools.set_theme(self.theme)
        self.viewport_tools.set_theme(self.theme)
        self.drafting_bar.set_theme(self.theme)
        self.grid_switch.set_theme(self.theme)
        self.snap_switch.set_theme(self.theme)
        self.isodraft_switch.set_theme(self.theme)
        self.dynamic_input_switch.set_theme(self.theme)
        self.lineweight_switch.set_theme(self.theme)
        self.annotation_scale_button.set_theme(self.theme)
        self.transparency_switch.set_theme(self.theme)
        self.quick_access.set_theme(self.theme)
        self.recent_menu.set_theme(self.theme)
        self.recent_button.setIcon(recent_files_icon(self.theme))
        self.recent_popup.panel.set_theme(self.theme)
        self.custom_palettes.sync()
        for key in self.custom_palettes.names():
            custom_dock = self.custom_palettes.dock_of(key)
            assert custom_dock is not None
            self._adopt_custom(key, custom_dock)
            # Closed, unless the workspace's arrangement kept opens it.
            custom_dock.hide()
        self.layers_panel.raise_()
        self._theme_menu = self._tools_menu.addMenu("")
        self._theme_group = QActionGroup(self)
        self.theme_actions: dict[Theme, QAction] = {}
        for theme in THEMES:
            action = self._theme_menu.addAction("")
            action.setCheckable(True)
            action.triggered.connect(partial(self.change_theme, theme))
            self._theme_group.addAction(action)
            self.theme_actions[theme] = action
        self.theme_actions[self.theme].setChecked(True)
        self._tools_menu.addSeparator()
        # Measuring, as AutoCAD's Tools > Inquiry.
        self._inquiry_menu = self._tools_menu.addMenu("")
        # AutoCAD's order: Distance, then Mass Properties, then ID Point.
        for name in ("DISTANCE", "MASSPROP", "IDPOINT"):
            self._inquiry_menu.addAction(self.command_actions[name])
        self._tools_menu.addSeparator()
        self._tools_menu.addAction(self.command_actions["DSETTINGS"])
        self._tools_menu.addAction(self.command_actions["CUI"])
        self._tools_menu.addAction(self.command_actions["OPTIONS"])

        self.workspaces = WorkspaceSwitcher(
            self,
            self.toolbar_actions,
            workspaces if workspaces is not None else builtin_workspaces(),
            settings,
            above=self.tabs_strip,
            tools={
                **self.table_tools.actions,
                **self.hatch_tools.actions,
                **self.viewport_tools.actions,
            },
            controls={
                **table_controls(self.table_tools),
                **hatch_controls(self.hatch_tools),
                **viewport_controls(self.viewport_tools),
                **ribbon_controls(
                    self.session,
                    self.events,
                    self._current_view,
                    self.runner.context.remembered,
                    self.command_actions["STYLE"].trigger,
                    self.command_actions["DIMSTYLE"].trigger,
                    self.command_actions["LINETYPE"].trigger,
                    self.show_lineweight_settings,
                    lambda: self._options.lineweight_default,
                ),
            },
            panels={
                VIEWS_PANEL: self._ribbon_view_panel,
                VIEWPORTS_PANEL: self._ribbon_layouts_panel,
                **table_panels(self.table_tools),
            },
            dragged=lambda button, command: self.custom_palettes.drag_command(button, command),
        )
        self._view_menu.addSeparator()
        self._view_menu.addMenu(self.workspaces.menu)
        self.statusBar().addPermanentWidget(self.workspaces.button)
        # The interface's font by section (ADR 0068 D3): what is in none
        # takes the general one.
        section(self.statusBar(), "status_bar")
        section(self, GENERAL)

        self._insert_menu = menu_bar.addMenu("")
        self._insert_menu.addAction(self.command_actions["INSERT"])
        self._insert_menu.addSeparator()
        for name in ("BEDIT", "BSAVE", "BCLOSE"):
            self._insert_menu.addAction(self.command_actions[name])
        # AutoCAD's classic Format menu, after Insert (ADR 0053 D6).
        self._format_menu = menu_bar.addMenu("")
        for name in (
            "LAYER",
            "LINETYPE",
            "STYLE",
            "DIMSTYLE",
            "TABLESTYLE",
            "HATCHPATTERNS",
            "RENAME",
        ):
            self._format_menu.addAction(self.command_actions[name])
            if name == "LAYER":
                self._layer_tools_menu = self._format_menu.addMenu("")
        self._format_menu.addSeparator()
        self._format_menu.addAction(self.command_actions["PTYPE"])
        self._format_menu.addAction(self.command_actions["UNITS"])
        self._format_menu.addAction(self.command_actions["SCALELISTEDIT"])
        # AutoCAD's Format > Layer Tools (ADR 0060 D3).
        self._layer_tools_menu.setObjectName("menu_format_layer_tools")
        for tools in (
            ("LAYOFF", "LAYISO", "LAYUNISO", "LAYFRZ", "LAYLCK", "LAYULK"),
            ("LAYMCUR", "LAYMCH", "LAYCUR"),
            ("LAYON", "LAYTHW"),
        ):
            if not self._layer_tools_menu.isEmpty():
                self._layer_tools_menu.addSeparator()
            for name in tools:
                self._layer_tools_menu.addAction(self.command_actions[name])
        self._draw_menu = menu_bar.addMenu("")
        for name in (
            "LINE",
            "PLINE",
            "RECTANG",
            "CIRCLE",
            "ARC",
            "ELLIPSE",
            "SPLINE",
            "MTEXT",
            "TEXT",
            "BLOCK",
        ):
            self._draw_menu.addAction(self.command_actions[name])
        # Dimensions, as AutoCAD's classic Dimension menu (ADR 0059).
        self._dimension_menu = menu_bar.addMenu("")
        for name in ("DIMLINEAR", "DIMALIGNED", "DIMRADIUS", "DIMDIAMETER", "DIMANGULAR"):
            self._dimension_menu.addAction(self.command_actions[name])
        self._dimension_menu.addSeparator()
        for name in ("DIMBASELINE", "DIMCONTINUE"):
            self._dimension_menu.addAction(self.command_actions[name])
        self._dimension_menu.addSeparator()
        self._dimension_menu.addAction(self.command_actions["DIMCENTER"])
        self._dimension_menu.addSeparator()
        self._dimension_menu.addAction(self.command_actions["DIMSTYLE"])
        # Solids, as AutoCAD's Draw > Modeling.
        self._modeling_menu = self._draw_menu.addMenu("")
        for name in (
            "BOX",
            "WEDGE",
            "CYLINDER",
            "CONE",
            "SPHERE",
            "TORUS",
            "EXTRUDE",
            "REVOLVE",
        ):
            self._modeling_menu.addAction(self.command_actions[name])
        # AutoCAD's Draw > Point (ADR 0066 D1).
        self._point_menu = self._draw_menu.addMenu("")
        self._point_menu.setObjectName("menu_draw_point")
        for name in ("POINT", "MULTIPLE POINT"):
            self._point_menu.addAction(self.command_actions[name])
        self._point_menu.addSeparator()
        for name in ("DIVIDE", "MEASURE"):
            self._point_menu.addAction(self.command_actions[name])
        # AutoCAD's Draw > Hatch, Boundary and Region, after the points (ADR
        # 0070 D4, ADR 0066 D4, D5).
        self._draw_menu.addAction(self.command_actions["HATCH"])
        self._draw_menu.addAction(self.command_actions["BOUNDARY"])
        self._draw_menu.addAction(self.command_actions["REGION"])
        # AutoCAD's Draw > Table (ADR 0069 D3).
        self._draw_menu.addAction(self.command_actions["TABLE"])
        self._modify_menu = menu_bar.addMenu("")
        for name in (
            "MATCHPROP",
            "ERASE",
            "MOVE",
            "COPY",
            "ROTATE",
            "SCALE",
            "MIRROR",
            "OFFSET",
            "TRIM",
            "EXTEND",
            "BREAK",
            "JOIN",
            "ARRAYRECT",
            "ARRAYPOLAR",
            "ARRAYPATH",
            "FILLET",
            "CHAMFER",
            "EXPLODE",
        ):
            self._modify_menu.addAction(self.command_actions[name])
        # Combining solids, as AutoCAD's Modify > Solid Editing (ADR 0032 D5).
        self._solid_editing_menu = self._modify_menu.addMenu("")
        for name in ("UNION", "SUBTRACT", "INTERSECT"):
            self._solid_editing_menu.addAction(self.command_actions[name])
        # AutoCAD's Modify > Annotative Object Scale (ADR 0073 D6).
        self._object_scale_menu = self._modify_menu.addMenu("")
        self._object_scale_menu.setObjectName("menu_modify_object_scale")
        for name in ("AIOBJECTSCALEADD", "AIOBJECTSCALEREMOVE", "OBJECTSCALE", "ANNORESET"):
            self._object_scale_menu.addAction(self.command_actions[name])

        self._help_menu = menu_bar.addMenu("")
        self._about_action = self._help_menu.addAction("")
        self._about_action.triggered.connect(self.show_about)

        # The commands' shortcuts work with the menu bar hidden (ADR 0049
        # D5): an action's shortcut needs a shown widget holding it.
        self.addActions(list(self.command_actions.by_command.values()))
        self.addAction(self._exit_action)

        self.resize(1024, 700)
        self.retranslate()
        self.workspaces.after_restore.append(self._arrangement_restored)
        self.workspaces.after_restore.append(self._budget_in_palettes)
        self.workspaces.after_restore.append(self.auto_hide.keep_hidden)
        self.workspaces.after_restore.append(self._keep_tabs_strip_last)
        self.workspaces.before_reset.append(self.full_window.leave)
        self.workspaces.before_reset.append(self.auto_hide.pin_all)
        self.workspaces.before_show.append(self.full_window.leave)
        self.workspaces.layout_shown.append(lambda _layout: self._fill_window_if_start())
        self.workspaces.layout_shown.append(self._show_layout_rows)
        # The quick access toolbar shows the discipline's (ADR 0055 D5).
        self.workspaces.layout_shown.append(lambda _layout: self._show_quick_access_items())
        self.workspaces.toolbars_changed.append(self._show_quick_access_items)
        self._show_quick_access_items()
        self.workspaces.show_remembered()
        self.auto_hide.restore()
        self.choose_renderer()
        if window_system() is not None and not self._safe_mode:
            # Where the graphics card may draw: for Options to show them.
            self.survey_cards()

    def retranslate(self) -> None:
        """Set every user-visible text from the active language."""
        self._update_title()
        self._file_menu.setTitle(tr("&File"))
        self.recent_menu.retranslate()
        self.recent_button.setText(tr("Recent Files"))
        self.recent_popup.panel.retranslate()
        self._start_page_action.setText(tr("Start &Page"))
        self.start_page_button.setToolTip(tr("Open the start page (STARTPAGE)"))
        self.start_page_button.setAccessibleName(tr("Start Page"))
        if self.start_page is not None:
            self.start_page.retranslate()
            self.tabs.setTabText(self.tabs.indexOf(self.start_page), tr("Start"))
        self._utilities_menu.setTitle(tr("Drawing &Utilities"))
        self._exit_action.setText(tr("E&xit"))
        self._edit_menu.setTitle(tr("&Edit"))
        self._view_menu.setTitle(tr("&View"))
        for field, text in display_titles().items():
            self.display_actions[field].setText(text)
        self.command_actions.retranslate()
        self.table_tools.retranslate()
        self.hatch_tools.retranslate()
        self.viewport_tools.retranslate()
        self._layouts_menu.setTitle(tr("La&youts"))
        self._viewports_menu.setTitle(tr("&Layout Viewports"))
        self.formula_bar.retranslate()
        self._show_palettes_state()
        if self.palettes_dialog is not None:
            self.palettes_dialog.retranslate()
        self.quick_access.retranslate()
        self.command_window.retranslate()
        self.drafting_bar.retranslate()
        self.lineweight_switch.retranslate()
        self.annotation_scale_button.retranslate()
        self.space_switch.retranslate()
        self.units_button.retranslate()
        self.grid_switch.retranslate()
        self.snap_switch.retranslate()
        self.isodraft_switch.retranslate()
        self.dynamic_input_switch.retranslate()
        self.transparency_switch.retranslate()
        self.layers_panel.retranslate()
        self.properties_panel.retranslate()
        self.history_panel.retranslate()
        self.blocks_panel.retranslate()
        self.budget_panel.retranslate()
        self.workspaces.retranslate()
        self.auto_hide.retranslate()
        self._tools_menu.setTitle(tr("&Tools"))
        self._language_menu.setTitle(tr("&Language"))
        self._theme_menu.setTitle(tr("T&heme"))
        self._inquiry_menu.setTitle(tr("&Inquiry"))
        self._modeling_menu.setTitle(tr("&Modeling"))
        self._point_menu.setTitle(tr("P&oint"))
        for theme, theme_action in self.theme_actions.items():
            theme_action.setText(theme_title(theme))
        self._insert_menu.setTitle(tr("&Insert"))
        self._format_menu.setTitle(tr("F&ormat"))
        self._layer_tools_menu.setTitle(tr("Layer &Tools"))
        self._draw_menu.setTitle(tr("&Draw"))
        self._dimension_menu.setTitle(tr("Dime&nsion"))
        self._modify_menu.setTitle(tr("&Modify"))
        self._solid_editing_menu.setTitle(tr("&Solid Editing"))
        self._object_scale_menu.setTitle(tr("Annotative Ob&ject Scale"))
        self._help_menu.setTitle(tr("&Help"))
        self._about_action.setText(tr("&About {app}"))
        self._welcome.setText(
            tr(
                "{app} {version} — CAD core {core}",
                version=_core.__version__,
                core=_core.__version__,
            )
            + "\n"
            + tr("Create or open a drawing: File menu, or type NEW or OPEN below.")
        )
        action = self._language_actions.get(current_language())
        if action is not None:
            action.setChecked(True)

    def change_theme(self, theme: Theme) -> None:
        """Switch between the dark and the light theme, remember it, and
        tell everyone."""
        self._set_theme(theme)
        self.bus.publish(OptionsChanged(("theme",)))

    def _set_theme(self, theme: Theme) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, theme)
        if self._interface_font is not None:
            self._interface_font.set_classes()
        # Colors drawn by hand follow the theme: the pins and the grid's sections.
        self.auto_hide.restyle()
        self.properties_panel.grid.restyle()
        self.layers_panel.restyle()
        self.history_panel.restyle()
        self.blocks_panel.restyle()
        self.budget_panel.restyle()
        self.theme = theme
        self.custom_palettes.sync()
        if self.palettes_dialog is not None:
            self.palettes_dialog.refresh()
        self.command_actions.set_theme(theme)
        self.table_tools.set_theme(theme)
        self.hatch_tools.set_theme(theme)
        self.viewport_tools.set_theme(theme)
        self.drafting_bar.set_theme(theme)
        self.grid_switch.set_theme(theme)
        self.snap_switch.set_theme(theme)
        self.isodraft_switch.set_theme(theme)
        self.dynamic_input_switch.set_theme(theme)
        self.lineweight_switch.set_theme(theme)
        self.annotation_scale_button.set_theme(theme)
        self.transparency_switch.set_theme(theme)
        self.quick_access.set_theme(theme)
        self.recent_menu.set_theme(theme)
        self.recent_button.setIcon(recent_files_icon(theme))
        self.recent_popup.panel.set_theme(theme)
        if self.start_page is not None:
            self.start_page.set_theme(theme)
        self._style_tabs()
        self.theme_actions[theme].setChecked(True)
        if self._settings is not None:
            self._settings.setValue(THEME_SETTING, theme)

    def change_language(self, code: str) -> None:
        """Switch the interface language, remember it, and tell everyone."""
        if self._set_language(code):
            self.bus.publish(OptionsChanged(("language",)))

    def _set_language(self, code: str) -> bool:
        if not set_language(code):
            return False
        if self._settings is not None:
            self._settings.setValue(LANGUAGE_SETTING, code)
        self.bus.publish(LanguageChanged(code))
        return True

    def _on_language_changed(self, event: LanguageChanged) -> None:
        self._qt_translations.apply(event.code)
        self.retranslate()
        describe_all(self)

    def show_panel(self, name: str) -> bool:
        """Shows and raises the panel called ``name``, for commands such as
        LAYER; False if there is no such panel."""
        panel = self.panels.get(name)
        if panel is None:
            return False
        if not self.auto_hide.is_pinned(panel):
            return self.auto_hide.expand(panel)
        panel.show()
        panel.raise_()
        return True

    def palettes(self) -> list[Palette]:
        """Every palette of the window, as Active Palettes lists them: the
        panels, then the command line."""
        icons = {
            "layers": "LAYER",
            "properties": "PROPERTIES",
            "blocks": "BLOCKSPALETTE",
            "budget": "BUDGET",
        }
        docks = self.palette_docks()

        custom = set(self.custom_palettes.names())

        def icon(name: str) -> QIcon:
            if name in custom:
                # The custom mark, where the others have their icons (D6).
                return self.custom_palettes.mark()
            command = icons.get(name)
            if command is not None:
                return command_icon(command, self.theme)
            return palette_icon(name, self.theme)

        return [
            Palette(
                name,
                docks[name],
                partial(icon, name),
                COMMAND_LINE_MODES if name == "command_line" else PANEL_MODES,
                COMMAND_LINE_LOCATIONS if name == "command_line" else LOCATIONS,
            )
            for name in docks
        ]

    def palette_docks(self) -> dict[str, QDockWidget]:
        """Every palette's dock by name: the panels, the custom palettes,
        then the command line."""
        return {**self.panels, "command_line": self.command_window}

    def _default_palette_layout(self) -> tuple[dict[str, str], list[str], dict[str, str]]:
        """The palettes' first modes, order and sides: a custom palette a
        tab on the right, after the panels (ADR 0058 D6)."""
        custom = self.custom_palettes.names()
        modes = {**DEFAULT_PALETTE_MODES, **dict.fromkeys(custom, TAB)}
        order = [*PALETTE_ORDER[:-1], *custom, PALETTE_ORDER[-1]]
        sides = {**DEFAULT_PALETTE_LOCATIONS, **dict.fromkeys(custom, RIGHT)}
        return modes, order, sides

    def palette_mode(self, dock: QDockWidget) -> str:
        """``dock``'s mode as the window shows it: floating, among tabs,
        stacked along its side, or, for the command line, docked. A palette
        alone in its place keeps the mode chosen for it."""
        if dock.isFloating():
            return FLOAT
        if dock is self.command_window:
            return DOCKED
        if self.tabifiedDockWidgets(dock):
            return TAB
        name = next(n for n, d in self.panels.items() if d is dock)
        chosen = self._palette_modes.get(name)
        return chosen if chosen in (TAB, STACK) else STACK

    def palette_order(self) -> list[str]:
        """The palettes' order, by name: the user's, with the tabs and the
        stacked palettes as the window shows them now."""
        docks = self.palette_docks()
        names = {dock: name for name, dock in docks.items()}
        order = list(self._palette_order)
        tabs = [names[d] for d in tab_order(self, self.panels.values())]
        order = merged(order, [n for n in tabs if n in order])
        stacked = sorted(
            (d for d in self.panels.values() if not d.isHidden() and self.palette_mode(d) == STACK),
            key=lambda d: d.geometry().y(),
        )
        return merged(order, [names[d] for d in stacked])

    def _palette_name(self, dock: QDockWidget) -> str:
        return next(n for n, d in self.palette_docks().items() if d is dock)

    def palette_location(self, dock: QDockWidget) -> str:
        """The side ``dock`` is docked on, as the window shows it; a
        floating or closed one's, the side it docks on again."""
        name = self._palette_name(dock)
        if not dock.isFloating():
            side = location_of(self.dockWidgetArea(dock))
            sides = COMMAND_LINE_LOCATIONS if dock is self.command_window else LOCATIONS
            if side is not None and side in sides:
                return side
        return self._palette_locations.get(name, BOTTOM if name == "command_line" else RIGHT)

    def set_palette_location(self, dock: QDockWidget, side: str) -> None:
        """Puts ``dock`` on ``side``, the others where they are; a floating
        one stays floating, to dock there again."""
        if dock is not self.command_window and not self.auto_hide.is_pinned(dock):
            self.auto_hide.pin(dock)
        sides = self._palette_sides()
        sides[self._palette_name(dock)] = side
        modes = {name: self.palette_mode(d) for name, d in self.palette_docks().items()}
        self._arrange_palettes(modes, self.palette_order(), sides)

    def _palette_sides(self) -> dict[str, str]:
        return {name: self.palette_location(d) for name, d in self.palette_docks().items()}

    def side_size(self, side: str) -> int | None:
        """How thick ``side`` is in pixels, None when no palette is docked
        there (ADR 0058 D3)."""
        return thickness(self, side)

    def set_side_size(self, side: str, size: int) -> None:
        """Makes ``side`` ``size`` pixels thick."""
        set_thickness(self, side, size)
        self.arrangement_watcher.poke()

    def set_palette_mode(self, dock: QDockWidget, mode: str) -> None:
        """Puts ``dock`` in ``mode``, the others where they are."""
        if dock is not self.command_window and not self.auto_hide.is_pinned(dock):
            self.auto_hide.pin(dock)
        modes = {name: self.palette_mode(d) for name, d in self.palette_docks().items()}
        name = next(n for n, d in self.palette_docks().items() if d is dock)
        modes[name] = mode
        self._arrange_palettes(modes, self.palette_order(), self._palette_sides())

    def set_palette_order(self, order: list[str]) -> None:
        """Places the palettes in ``order``, each in its mode."""
        modes = {name: self.palette_mode(d) for name, d in self.palette_docks().items()}
        self._arrange_palettes(modes, order, self._palette_sides())

    def _arrange_palettes(
        self, modes: dict[str, str], order: list[str], sides: dict[str, str]
    ) -> None:
        """The palettes as ``modes``, ``order`` and ``sides`` say,
        remembered; those collapsed to a side tab stay there. Each side
        keeps its thickness; one newly filled takes a default."""
        self._palette_modes = dict(modes)
        self._palette_order = list(order)
        self._palette_locations = dict(sides)
        self._keep_palette_layout()
        before = {side: thickness(self, side) for side in LOCATIONS}
        # The palette in front of each group of tabs stays in front.
        fronts = [dock for side in LOCATIONS for dock in docked_at(self, side)]
        docks = self.palette_docks()
        pinned = [
            name
            for name in order
            if docks[name] is self.command_window or self.auto_hide.is_pinned(docks[name])
        ]
        arrange(self, [(docks[n], modes[n], sides[n]) for n in pinned])
        for side in LOCATIONS:
            size = before[side]
            if size is None:
                size = DEFAULT_SIDE_SIZE if side in (RIGHT, LEFT) else DEFAULT_BAND_SIZE
            set_thickness(self, side, size)
            share_length(self, side)
        for dock in fronts:
            if self.tabifiedDockWidgets(dock):
                dock.raise_()
        self.update_folds()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if not self._palettes_placed:
            self._palettes_placed = True
            # No arrangement kept for the workspace: the palettes as
            # Palette Settings left them, or in their first places, now
            # that the window has its size, for a floating palette to go
            # over the viewport. It is also what the workspace's reset
            # puts back.
            if self.palette_layout_kept:
                self._arrange_palettes(
                    dict(self._palette_modes),
                    list(self._palette_order),
                    dict(self._palette_locations),
                )
            else:
                self.reset_palettes()
            self.workspaces.remember_default()
        self.auto_hide.watch()

    def _arrangement_restored(self) -> None:
        self._palettes_placed = True
        self.arrangement_restored = True

    def _keep_arrangement(self) -> None:
        """The window's arrangement kept for the workspace, once the
        palettes are placed and shown: never one not laid out yet."""
        if (
            isValid(self)
            and self._palettes_placed
            and self.isVisible()
            and not self.full_window.active
        ):
            self.workspaces.save_state()

    def _keep_palette_layout(self) -> None:
        """The palettes' modes, order and sides into the settings, and the
        window's arrangement soon after."""
        self.arrangement_watcher.poke()
        if self._settings is None:
            return
        self._settings.setValue(
            MODES_SETTING, ",".join(f"{n}:{m}" for n, m in self._palette_modes.items())
        )
        self._settings.setValue(ORDER_SETTING, ",".join(self._palette_order))
        self._settings.setValue(
            LOCATIONS_SETTING,
            ",".join(f"{n}:{s}" for n, s in self._palette_locations.items()),
        )

    # Custom palettes (ADR 0058 D5 to D8)

    def _adopt_custom(self, key: str, dock: QDockWidget) -> None:
        """A custom palette's dock made a palette as the panels are: its
        title bar, its place among them, followed by the dialog."""
        self.panels[key] = dock
        section(dock, "palettes")
        self.auto_hide.add_panel(dock, 200)
        self.arrangement_watcher.watch(dock)
        if self.dockWidgetArea(dock) == Qt.DockWidgetArea.NoDockWidgetArea:
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        # Bound methods: disconnected when the window goes.
        dock.toggleViewAction().toggled.connect(self._custom_toggled)
        dock.visibilityChanged.connect(self._share_later)
        for signal in (dock.topLevelChanged, dock.dockLocationChanged):
            signal.connect(self._fold_later)

    def _fold_later(self, *_args: object) -> None:
        QTimer.singleShot(0, self, self.update_folds)

    def _custom_toggled(self, _shown: bool = False) -> None:
        """A custom palette opened or closed: Active Palettes' count."""
        if isValid(self):  # not while the window goes, its palettes hiding
            self._show_palettes_state()

    def custom_palettes_changed(self, made: int | None = None) -> None:
        """The custom palettes changed in Palette Settings: their docks
        follow, kept in their file; a new one ``made`` opens as a tab on
        the right, in front (ADR 0058 D6); a deleted one's dock goes."""
        custom = self.custom_palettes
        new, gone = custom.sync()
        for dock in gone:
            key = next(k for k, d in self.panels.items() if d is dock)
            self.auto_hide.remove_panel(dock)
            del self.panels[key]
            for kept in (self._palette_modes, self._palette_locations):
                kept.pop(key, None)
            self._palette_order = [n for n in self._palette_order if n != key]
        if gone and self.palettes_dialog is not None:
            # The dialog lets them go before they hide.
            self.palettes_dialog.set_palettes(self.palettes())
        for dock in gone:
            self.removeDockWidget(dock)
            dock.deleteLater()
        keys = custom.names()
        if new:
            modes = {name: self.palette_mode(d) for name, d in self.palette_docks().items()}
            sides = self._palette_sides()
            order = self.palette_order()
            for dock in new:
                key = f"p{dock.palette_id}"
                self._adopt_custom(key, dock)
                modes[key] = TAB
                sides[key] = RIGHT
                order.insert(order.index("command_line"), key)
            self._arrange_palettes(modes, order, sides)
            for dock in new:
                dock.show()
            if made is not None:
                made_dock = custom.docks.get(made)
                if made_dock is not None:
                    self.open_palette(made_dock, front=False)
                    made_dock.raise_()
        else:
            # The custom palettes follow the page's order, in the places
            # they take among the others.
            order = self.palette_order()
            places = [i for i, n in enumerate(order) if n in keys]
            for index, key in zip(places, [k for k in keys if k in order], strict=True):
                order[index] = key
            if order != self.palette_order():
                self.set_palette_order(order)
        self._keep_palette_layout()
        custom.save()
        self._custom_toggled()
        if self.palettes_dialog is not None:
            self.palettes_dialog.set_palettes(self.palettes())

    def show_palette_group(self, group_id: int) -> None:
        """Shows a palette group: its palettes open, the other custom ones
        closed; the built-in palettes as they are (ADR 0058 D7)."""
        custom = self.custom_palettes
        custom.model.shown = group_id
        members = set(custom.model.in_group(group_id))
        for palette_id, dock in custom.docks.items():
            if palette_id in members and not self.panel_open(dock):
                self.open_palette(dock, front=False)
            elif palette_id not in members and self.panel_open(dock):
                self.close_panel(dock)
        custom.save()

    def _share_later(self, _shown: bool) -> None:
        # A bound method: disconnected when the window goes, as its docks
        # hide. Once for all the palettes shown or hidden in one step, as
        # the start page does to every one (ADR 0063 D1).
        if not self._share_waits:
            self._share_waits = True
            QTimer.singleShot(0, self, self.share_sides)

    def share_sides(self) -> None:
        """The places along each side, of one length each."""
        self._share_waits = False
        for side in LOCATIONS:
            share_length(self, side)

    def reset_palettes(self) -> None:
        """Palette Settings' Reset: every palette back in its first mode,
        side and order, each side its first thickness; open or closed as
        it is."""
        for dock in self.panels.values():
            if not self.auto_hide.is_pinned(dock):
                self.auto_hide.pin(dock)
        self._arrange_palettes(*self._default_palette_layout())
        for side in (RIGHT, LEFT):
            set_thickness(self, side, DEFAULT_SIDE_SIZE)

    def update_folds(self) -> None:
        """The arrow on each stacked palette's title, none on the others."""
        for dock in self.panels.values():
            # Folded along the left and the right only: across the top and
            # the bottom, a palette is as tall as the others there.
            stacked = (
                self.auto_hide.is_pinned(dock)
                and not dock.isFloating()
                and self.palette_mode(dock) == STACK
                and self.palette_location(dock) in (RIGHT, LEFT)
            )
            self.auto_hide.set_foldable(dock, stacked)

    def palette_open(self, dock: QDockWidget) -> bool:
        """Whether ``dock``, a panel or the command line, is open."""
        if dock is self.command_window:
            return not dock.isHidden()
        return self.panel_open(dock)

    def open_palette(self, dock: QDockWidget, front: bool) -> None:
        """Opens ``dock``; when ``front``, raised among its tabs with the
        cursor in it."""
        from arqstudiocad.ui.palettes_dialog import focus_into

        if dock is not self.command_window and not self.auto_hide.is_pinned(dock):
            self.auto_hide.expand(dock)
        else:
            dock.show()
        if front:
            dock.raise_()
            focus_into(dock)
            if dock is not self.command_window:
                # Its title turns orange now, the dialog holding the focus.
                self.auto_hide.mark_active(dock)

    def close_palette(self, dock: QDockWidget) -> None:
        """Closes ``dock``, a panel or the command line."""
        if dock is self.command_window:
            dock.close()
        else:
            self.close_panel(dock)

    def any_palette_open(self) -> bool:
        """Whether some palette is open: Active Palettes' button pressed."""
        return any(self.palette_open(p.dock) for p in self.palettes())

    def _show_palettes_state(self) -> None:
        """Active Palettes' button pressed while some palette is open, its
        name with how many are."""
        action = self.command_actions["PALETTES"]
        count = sum(self.palette_open(p.dock) for p in self.palettes())
        action.setChecked(count > 0)
        action.setText(tr("Active Palettes ({count})").format(count=count))

    def _palettes_unpressed(self) -> None:
        """The pressed button clicked: the dialog all the same, the button
        as the palettes are."""
        self.command_actions.run("PALETTES")
        self._show_palettes_state()

    def show_palettes(self, page: str = "") -> bool:
        """PALETTES: Palette Settings, not modal, one for the window, at
        its first page; CUSTOMIZE at Custom Palettes (``"custom"``, ADR
        0058 D1)."""
        from arqstudiocad.ui.palettes_dialog import PaletteHooks, PaletteSettingsDialog

        if self.palettes_dialog is None:
            hooks = PaletteHooks(
                self.palette_open,
                self.open_palette,
                self.close_palette,
                self.palette_mode,
                self.set_palette_mode,
                self.palette_order,
                self.set_palette_order,
                self.palette_location,
                self.set_palette_location,
                self.side_size,
                self.set_side_size,
                self.reset_palettes,
                self,
            )
            page_widget = self.custom_palettes.page(
                self.custom_palettes_changed, self.show_palette_group
            )
            self.palettes_dialog = PaletteSettingsDialog(self.palettes(), hooks, self, page_widget)
            self.auto_hide.active_changed.connect(self.palettes_dialog.follow_active)
        self.palettes_dialog.show_page(1 if page == "custom" else 0)
        self.palettes_dialog.refresh()
        self.palettes_dialog.show()
        self.palettes_dialog.raise_()
        self.palettes_dialog.activateWindow()
        return True

    def _palette_button(self, command: str, palette: QDockWidget) -> None:
        """Makes ``command``'s action toggle ``palette``, checked while it
        is open."""
        action = self.command_actions[command]

        def follow(shown: bool) -> None:
            # The View item toggles before the panel shows: trust its state.
            action.setChecked(shown or not self.auto_hide.is_pinned(palette))

        self.command_actions.toggle(
            command, partial(self.close_panel, palette), partial(self.panel_open, palette)
        )
        palette.toggleViewAction().toggled.connect(follow)
        action.setChecked(self.panel_open(palette))

    def panel_open(self, panel: QDockWidget) -> bool:
        """Whether ``panel`` is open: shown, or unpinned to its side tab."""
        return not panel.isHidden() or not self.auto_hide.is_pinned(panel)

    def close_panel(self, panel: QDockWidget) -> None:
        """Closes ``panel``, pinned or not; the View menu opens it again."""
        if self.auto_hide.is_pinned(panel):
            panel.close()
        else:
            self.auto_hide.close(panel)

    # Viewports: one per open document; the active one is shown.

    def _current_view(self) -> ViewControl | None:
        """The current viewport of the active drawing, if any."""
        document = self.session.active
        return None if document is None else self.viewport_for(document)

    def viewport_for(self, document: CadDocument) -> ViewControl | None:
        """The current view of ``document``, for commands such as ZOOM."""
        return self.viewports.get(document.id)

    def _preview_look(self, document: CadDocument) -> PreviewLook:
        """A saved drawing's preview as its current viewport shows it: its
        background, its view, its visual style (ADR 0063 D5)."""
        space = self.model_spaces.get(document.id)
        if space is None:
            return DEFAULT_PREVIEW_LOOK
        viewport = space.model_current
        return (viewport.view.background, viewport.view.view, viewport.visual_style)

    def _panes(self, document_id: int | None = None) -> list[Viewport]:
        """Every view of every drawing, or of the drawing ``document_id``."""
        return [
            pane
            for key, space in self.model_spaces.items()
            if document_id is None or key == document_id
            for pane in space.pane_list()
        ]

    def seen_as_plotted(self) -> bool:
        """Whether the sheet in front is seen with its plot styles."""
        document = self.session.active
        if document is None or not document.is_open or document.front_layout is None:
            return False
        sheet = sheet_of(document, document.front_layout)
        return sheet is not None and sheet.plot_styles_shown

    def _show_as_plotted(self) -> None:
        self.command_actions["ASPLOTTED"].setChecked(self.seen_as_plotted())

    def _on_plot_styles_changed(self, _event: PlotStylesChanged) -> None:
        for pane in self._panes():
            pane.follow_plot_styles()
        self.properties_panel.refresh()

    def _on_viewports_changed(self, event: ViewportsChanged) -> None:
        """A drawing's viewports changed (ADR 0052): shown again as it
        keeps them, a command's prompt given to the current one, the
        selection and grips to the new ones."""
        space = self.model_spaces.get(event.document_id)
        if space is None:
            return
        was = self.viewports.get(event.document_id)
        selected = was.selected if was is not None else ()
        for pane in space.arrange():
            pane.show_selection(selected)
        preview = self.hatch_preview
        if preview is not None and preview.making.document.id == event.document_id:
            preview.show_in(space.pane_list())
        current = space.current
        self.viewports[event.document_id] = current
        if current is not was and self._prompt is not None:
            self._on_command_prompt(self._prompt)
        self._refresh_grips()
        self._show_view(current)
        self._show_ribbon_context()

    def _missing_scales(self) -> "MissingScalesOffer":
        """The notice of what a viewport leaves out (ADR 0073 D4), made when
        some annotation first is."""
        if self.missing_scales is None:
            from arqstudiocad.ui.missing_scales_notice import MissingScalesOffer

            self.missing_scales = MissingScalesOffer(
                self.session, self.events, self._current_pane, self.viewport_tools.idle, self
            )
        return self.missing_scales

    def _on_viewports_scaled(self, event: ViewportsScaled) -> None:
        """Offered once what gave them the scale has ended."""

        def offer() -> None:
            document = self._document(event.document_id)
            if document is not None:
                self._missing_scales().offer(document, event.viewports)

        QTimer.singleShot(0, self, offer)

    def _look_for_missing_scales(self) -> None:
        """A viewport entered may leave out annotations it left out before.
        The notice looks by itself from its first time on."""
        document = self.session.active
        if (
            self.missing_scales is None
            and document is not None
            and document.entered_viewport is not None
            and document.annotations.exist
        ):
            self._missing_scales().follow()

    def _on_auto_scale_changed(self, event: AutoScaleChanged) -> None:
        """ANNOAUTOSCALE changed: kept for the next session."""
        if self._settings is not None:
            self._settings.setValue(AUTO_SCALE_SETTING, event.on)

    def _is_maximized(self) -> bool:
        """Whether a viewport of the layout in front takes the whole view."""
        pane = self._current_pane()
        return pane is not None and pane.maximized

    def _ask_scale_unit(self, document: CadDocument) -> int | Literal["units"] | None:
        ui = self.runner.context.ui
        return None if ui is None else ui.ask_scale_unit(document)

    def _open_scales(self) -> None:
        """The scales of the viewports chosen, at the mouse."""
        menu = self.viewport_tools.scale_menu(self)
        self.context_menu = menu
        popup(menu, QCursor.pos())

    def _document(self, document_id: int) -> CadDocument | None:
        return next((d for d in self.session.documents if d.id == document_id), None)

    def _remember_opened(self, event: DocumentOpened) -> None:
        if event.path is not None:  # a new drawing has no file yet
            self.recent_menu.add(event.path)

    def _open_recent(self, path: Path) -> None:
        """A recent drawing chosen: shown if open, else opened; one that no
        longer exists leaves the list with a message."""
        for document in self.session.documents:
            if document.path is not None and same_file(document.path, path):
                self.session.activate(document)
                self.recent_menu.add(document.path)  # used again: first in the list
                return
        if not path.is_file():
            self.session.bus.publish(
                CommandMessage(
                    tr(
                        "{name} was not found; it leaves the recent files.",
                        name=path.name,
                    )
                )
            )
            self.recent_menu.remove(path)
            return
        self.runner.start(open_command(path))

    def _browse_for(self, path: Path) -> None:
        """Browse… for a recent drawing not found (ADR 0065 D3): the Open
        dialog, in its folder or the nearest one that is still there."""
        folder = path.parent
        while not folder.is_dir() and folder != folder.parent:
            folder = folder.parent
        if folder.is_dir() and isinstance(self.ui, QtUiServices):
            self.ui.last_folder = str(folder)
        self.runner.execute("OPEN")

    def _on_document_opened(self, event: DocumentOpened) -> None:
        document = self._document(event.document_id)
        if document is None or event.document_id in self.viewports:
            return
        # A block's own drawing, in the block editor, has no layouts.
        own = self.session.block_editor_of(document) is None
        space = ModelSpace(
            document,
            partial(self._make_pane, document),
            make_sheet=partial(self._make_pane, document, None) if own else None,
        )
        if space.layout_tabs is not None:
            tabs = space.layout_tabs
            tabs.chosen.connect(partial(self._show_layout, document))
            tabs.new_wanted.connect(lambda: self.runner.execute("LAYOUTNEW"))
            tabs.renamed.connect(partial(self._rename_layout, document))
            tabs.moved.connect(partial(self._move_layout, document))
            tabs.menu_wanted.connect(partial(self._on_layout_menu, document))
            tabs.more = [self.command_actions["LAYOUTNEW"], self.command_actions["LAYOUT T"]]
        self.model_spaces[event.document_id] = space
        self.viewports[event.document_id] = space.current
        self.tabs.addTab(space, document.name)
        self._show_tabs_strip()
        self._update_tab_titles()

    def _on_sheet(self) -> bool:
        """Whether a layout's sheet is in front in the active drawing."""
        pane = self._current_pane()
        return pane is not None and pane.on_sheet

    def _show_layout(self, document: CadDocument, layout: int | None) -> None:
        """A tab chosen at the foot of the drawing (ADR 0072 D2): a command
        running ends first, as when another drawing comes to the front."""
        space = self.model_spaces.get(document.id)
        if space is None or not document.is_open:
            return
        if self.runner.active is not None and self.runner.busy is None:
            self.runner.cancel()
        if self.runner.busy is not None:
            space.arrange()  # the tab in front stays
            return
        self.session.show_layout(document, layout)

    def _with_layout(
        self, document: CadDocument, run: Callable[[CommandContext], CommandScript | None]
    ) -> None:
        """Runs what a tab was asked as LAYOUT would, saying what fails; a
        command running ends first."""
        space = self.model_spaces.get(document.id)
        if space is None or not document.is_open:
            return
        if self.runner.active is not None and self.runner.busy is None:
            self.runner.cancel()
        if self.runner.busy is None:

            def script(ctx: CommandContext) -> CommandScript:
                done = run(ctx)
                if done is not None:
                    yield from done

            self.runner.start(Command("LAYOUT", script, repeat=False))
        space.arrange()  # a name refused, a tab dropped and not moved

    def _rename_layout(self, document: CadDocument, layout: int, name: str) -> None:
        self._with_layout(document, lambda ctx: rename_layout(ctx, document, layout, name))

    def _move_layout(self, document: CadDocument, layout: int, place: int) -> None:
        self._with_layout(document, lambda ctx: move_layout(ctx, document, layout, place))

    def _on_layout_menu(self, document: CadDocument, layout: int | None, at: QPoint) -> None:
        """The menu of a tab, or of the strip beside them (ADR 0072 D6)."""
        space = self.model_spaces.get(document.id)
        if space is None or space.layout_tabs is None:
            return
        tabs = space.layout_tabs
        menu = QMenu(tabs)

        def add(name: str, text: str, run: Callable[[], object]) -> QAction:
            action = menu.addAction(text)
            action.setObjectName(f"layout:{name}")
            action.triggered.connect(lambda _on=False: run())
            return action

        menu.addAction(self.command_actions["LAYOUTNEW"])
        menu.addAction(self.command_actions["LAYOUT T"])
        menu.addSeparator()
        if layout is not None:
            chosen = layout
            add("rename", tr("Rename"), lambda: tabs.name(chosen))
            add(
                "duplicate",
                tr("Duplicate"),
                lambda: self._with_layout(
                    document, lambda ctx: duplicate_layout(ctx, document, chosen)
                ),
            )
            delete = add(
                "delete",
                tr("Delete"),
                lambda: self._with_layout(
                    document, lambda ctx: delete_layout(ctx, document, chosen)
                ),
            )
            delete.setEnabled(len(document.layouts) > 1)
            menu.addSeparator()
            add("page", tr("Page Setup…"), lambda: self._run_on(document, chosen, "PAGESETUP"))
        add("plot", tr("Plot…"), lambda: self._run_on(document, layout, "PLOT"))
        menu.addSeparator()
        previous = add(
            "previous", tr("Previous Tab"), lambda: self._show_layout(document, space.previous)
        )
        previous.setEnabled(space.previous != space.front and space.previous in tabs.ids)
        if space.front is not None:
            add("model", tr("Go to Model"), lambda: self._show_layout(document, None))
        self.context_menu = menu
        size = menu.sizeHint()
        popup(menu, QPoint(at.x(), at.y() - size.height()))

    def _run_on(self, document: CadDocument, layout: int | None, command: str) -> None:
        """``command`` for ``layout``, or for the model, brought to the front
        first."""
        self._show_layout(document, layout)
        if document.front_layout == layout:
            self.runner.execute(command)

    def _enter_viewport(self, document: CadDocument, viewport: int | None) -> None:
        """A double click on a sheet enters ``viewport``, or leaves the one
        entered (ADR 0072 D4); not while a command runs, whose click it
        is."""
        if self.runner.active is None and self.runner.busy is None and document.is_open:
            self.session.enter_viewport(document, viewport)

    def _restore_viewport(self) -> None:
        """A click on the way back drawn over a viewport maximized."""
        if self.runner.active is None and self.runner.busy is None:
            self.runner.execute("VPMIN")

    def _switch_space(self) -> None:
        """A click on the status bar's PAPER or MODEL (ADR 0072 D4): into a
        viewport of the sheet in front and out of it; in the Model tab, to
        the layout that was last in front, or the first."""
        space = self.tabs.currentWidget()
        if not isinstance(space, ModelSpace):
            return
        document = space.document
        if space.front is not None:
            self.runner.execute("MSPACE" if document.entered_viewport is None else "PSPACE")
            return
        layouts = [layout.id for layout in document.layouts]
        if layouts:
            last = space.last_layout
            self._show_layout(document, last if last in layouts else layouts[0])

    def _step_layout(self, step: int) -> None:
        """Ctrl+PgUp and Ctrl+PgDn: the tab before or after, as AutoCAD's."""
        space = self.tabs.currentWidget()
        if isinstance(space, ModelSpace) and space.layout_tabs is not None:
            layout = space.layout_tabs.beside(step)
            if layout != space.front:
                self._show_layout(space.document, layout)

    def _make_pane(
        self, document: CadDocument, viewport_id: int | None, layout: int | None = None
    ) -> Viewport:
        """A view of ``document``'s tiled viewport ``viewport_id`` (ADR
        0052), or of the sheet of ``layout`` (ADR 0072), styled and connected
        as every viewport is."""
        viewport = Viewport(
            document,
            drafting=self.session.drafting,
            viewport=viewport_id,
            layout=layout,
            paper=None if layout is None else given_paper(self._options.layout_paper),
            plot_styles=self.runner.context.plot_styles.shown_with,
        )
        section(viewport, "model_space")
        self._style_viewport(viewport)
        viewport.gpu_presented.connect(self._gpu_presented)
        viewport.gpu_stopped.connect(self._gpu_stopped)
        viewport.shaded_shown.connect(self._shading_asked)
        self._give_renderer(viewport)
        viewport.entity_double_clicked.connect(
            lambda entity_id: self._edit_double_clicked(document, entity_id)
        )
        viewport.cells.write = partial(self._write_cells, document)
        viewport.cells.say = self.runner.context.message
        viewport.cells.tied = partial(self._open_tied_cell, document)
        viewport.cells.available = lambda: self.runner.active is None and self.runner.busy is None
        viewport.cells.entered = lambda: self.session.clear_selection(document)
        viewport.cells.changed = lambda: self._show_cells(viewport, document)
        viewport.cells.hinted = self._show_formula_hint
        viewport.cursor_moved.connect(self._show_coordinates)
        viewport.view_changed.connect(lambda _: self._show_view(viewport))
        viewport.space_requested.connect(partial(self._enter_viewport, document))
        viewport.maximized_changed.connect(self.viewport_tools.refresh)
        viewport.restore_requested.connect(self._restore_viewport)
        viewport.seen_through.connect(lambda changes: self.session.report(document, changes))
        viewport.redrawn.connect(lambda: self._show_modified(document))
        viewport.point_refused.connect(
            lambda: self.runner.context.message(
                tr("This view sees the XY plane edge on: type the point.")
            )
        )
        viewport.point_picked.connect(
            lambda point: self.runner.answer_point(point, viewport.snap_key)
        )
        viewport.entity_picked.connect(lambda found: self.runner.answer_entity(*found))
        viewport.entity_path_picked.connect(
            lambda points, shift, crossing: self.runner.answer_path(points, shift, crossing)
        )
        viewport.key_typed.connect(self.command_window.type_key)
        viewport.point_typed.connect(self.command_window.submit)
        viewport.options_requested.connect(self._open_prompt_options)
        viewport.grip_clicked.connect(self._edit_grip)
        viewport.grip_double_clicked.connect(self._fit_grip)
        # The viewport asks; the session decides and publishes the selection.
        viewport.select_requested.connect(lambda ids: self.session.select(document, ids))
        viewport.crossing_requested.connect(
            lambda ids, area: self.session.select(document, ids, crossing=area)
        )
        viewport.polygon_requested.connect(
            lambda ids, points: self.session.select(document, ids, polygon=points)
        )
        viewport.lasso_refused.connect(
            lambda: self.runner.context.message(tr("The lasso crosses itself: draw it again."))
        )
        viewport.deselect_requested.connect(lambda ids: self.session.deselect(document, ids))
        viewport.escape_pressed.connect(self.command_window.escape)
        viewport.context_requested.connect(
            lambda at, keyboard: self._on_context_requested(viewport, document, at, keyboard)
        )
        viewport.snap_menu_requested.connect(
            lambda at: self._on_snap_menu_requested(viewport, document, at)
        )
        # A block dragged from the Blocks palette is placed by INSERT (ADR 0025 D5).
        viewport.block_drag_entered.connect(self.blocks_panel.start_drop_insert)
        viewport.block_drag_ended.connect(self.blocks_panel.end_drop_insert)
        viewport.block_dropped.connect(self.blocks_panel.drop_insert_at)
        # The selection dragged onto a custom palette (ADR 0058 D14).
        viewport.can_drag_selection = self.custom_palettes.any_open
        viewport.selection_dragged.connect(
            lambda ids: self.custom_palettes.drag_objects(viewport, document.id, ids)
        )
        viewport.pan_requested.connect(lambda: self._navigate("PAN"))
        viewport.orbit_requested.connect(lambda: self._navigate("3DORBIT"))
        viewport.zoom_requested.connect(lambda: self._navigate("RTZOOM"))
        viewport.menu_requested.connect(
            lambda name, at: self._open_viewport_menu(viewport, name, at)
        )
        if viewport_id is not None:
            viewport.activate_requested.connect(lambda: self._activate_pane(document, viewport_id))
        return viewport

    def _on_context_requested(
        self, viewport: Viewport, document: CadDocument, at: QPoint, keyboard: bool = False
    ) -> None:
        """A right-click, the Menu key or Shift+F10 on the drawing (ADR 0029
        D1, D2): during a command, its menu or Enter (:meth:`_on_command_context`);
        with nothing selected, the context
        menu at ``at``, kept inside the drawing, or for a right-click the
        last command repeated when the user prefers it (D4); with a
        selection, nothing yet (the object menu is later work)."""
        if self.runner.active is not None:
            self._on_command_context(viewport, at, keyboard)
            return
        if self._on_viewport_context(viewport, document, at, keyboard):
            return
        if self.session.selection(document):
            return
        if self._on_cells_context(viewport, at, keyboard):
            return
        # The keys ask for a menu: they open it whatever the right button does
        # (maintainer, 2026-10-29).
        if not keyboard and self.right_click == "repeat":
            self._repeat_last()
            return
        menu = model_space_menu(self.runner.last, viewport, self._repeat_last, self._open_options)
        if viewport.on_sheet:
            self._add_sheet_items(menu, viewport, document)
        self.context_menu = menu
        area = QRect(viewport.mapToGlobal(QPoint(0, 0)), viewport.size())
        popup(menu, inside(menu, at, area))

    def _on_viewport_context(
        self, viewport: Viewport, document: CadDocument, at: QPoint, keyboard: bool
    ) -> bool:
        """The menu of the viewports selected on a layout, or of the one whose
        edge is there, selected first (ADR 0072 D4); whether it was asked of
        them."""
        front = document.front_layout
        if not viewport.on_sheet or front is None or document.entered_viewport is not None:
            return False
        there = {each.id for each in document.layout_viewports(front)}
        there.update(edge for _, edge in document.clipped_viewports())
        chosen = self.session.selection(document)
        if not chosen and not keyboard:
            picked = viewport.pick_at(QPointF(viewport.mapFromGlobal(at)))
            if picked in there:
                self.session.select(document, (picked,))
                chosen = self.session.selection(document)
        if not chosen or not there.issuperset(chosen):
            return False
        menu = QMenu(viewport)
        self._add_viewport_items(menu, document)
        menu.addSeparator()
        menu.addAction(self.command_actions["ERASE"])
        self.context_menu = menu
        area = QRect(viewport.mapToGlobal(QPoint(0, 0)), viewport.size())
        popup(menu, inside(menu, at, area))
        return True

    def _add_viewport_items(self, menu: QMenu, document: CadDocument) -> None:
        """What is done to the viewports chosen: Maximize, to enter it or go
        back to the paper, the scales, the lock and what it shows."""
        tools = self.viewport_tools
        menu.addAction(tools.actions["viewport:maximize"])
        inside_one = document.entered_viewport is not None
        action = menu.addAction(tr("Go to the Paper") if inside_one else tr("Enter the Model"))
        action.setObjectName("enter")
        action.setEnabled(len(tools.chosen) == 1)
        action.triggered.connect(
            lambda _on=False: self.runner.execute("PSPACE" if inside_one else "MSPACE")
        )
        menu.addSeparator()
        scales = tools.scale_menu(menu)
        scales.setTitle(tr("Scale: {scale}", scale=tools.scale))
        menu.addMenu(scales)
        tools.add_missing_scales(menu)
        menu.addAction(tools.actions["viewport:lock"])
        menu.addAction(tools.actions["viewport:content"])

    def _add_sheet_items(self, menu: QMenu, viewport: Viewport, document: CadDocument) -> None:
        """Before what any menu of the drawing has: those of the viewport
        entered, or what a sheet can be given."""
        first = menu.actions()[0]
        own = QMenu(menu)
        if document.entered_viewport is not None:
            self._add_viewport_items(own, document)
        else:
            own.addAction(self.command_actions["MVIEW NE"])
            own.addAction(self.command_actions["MVIEW"])
            own.addSeparator()
            own.addAction(self.command_actions["PAGESETUP"])
            own.addAction(self.command_actions["PLOT"])
            action = own.addAction(tr("Zoom to the Sheet"))
            action.setObjectName("zoom_sheet")
            action.triggered.connect(lambda _on=False: viewport.zoom_extents())
        own.addSeparator()
        menu.insertActions(first, own.actions())

    def _on_cells_context(self, viewport: Viewport, at: QPoint, keyboard: bool) -> bool:
        """The menu of the cells selected in a table (ADR 0069 D5); whether
        it was asked there."""
        cells = viewport.cells
        there = cells.table is not None and (
            keyboard or cells.menu_at(QPointF(viewport.mapFromGlobal(at)))
        )
        if not there or self.table_tools.cells is not cells:
            return False
        menu = self.table_tools.menu()
        self.context_menu = menu
        area = QRect(viewport.mapToGlobal(QPoint(0, 0)), viewport.size())
        popup(menu, inside(menu, at, area))
        return True

    def _on_command_context(self, viewport: Viewport, at: QPoint, keyboard: bool) -> None:
        """During a command, as AutoCAD's Command Mode (ADR 0029 D2, amended
        2026-12-14): the command's menu, by the user's preference always or
        when what it asks for has options, Enter otherwise; the keys always
        open the menu, as they ask for one."""
        prompt = self.runner.prompt
        mode = self._options.right_click_command
        # "Select objects" counts as having none: AutoCAD lists none there,
        # and a right-click ends the selection, the commonest Enter of all.
        options = prompt is not None and bool(prompt.options) and prompt.kind != "select"
        wanted = keyboard or mode == "menu" or (mode == "options" and options)
        if prompt is None or not wanted:
            self.command_window.enter()
            return
        snaps = None
        if self.runner.takes_points:
            snaps = snap_menu(
                viewport,
                self.command_window.submit,
                spatial=self.runner.spatial,
                settings=self.show_drafting_settings,
            )
        menu = command_menu(
            prompt,
            viewport,
            self.command_window.enter,
            self.command_window.escape,
            self.command_window.submit,
            snaps,
        )
        self.context_menu = menu
        area = QRect(viewport.mapToGlobal(QPoint(0, 0)), viewport.size())
        popup(menu, inside(menu, at, area))

    def _on_snap_menu_requested(
        self, viewport: Viewport, document: CadDocument, at: QPoint
    ) -> None:
        """Shift or Ctrl + right-click: at a point prompt, the object snap
        menu at ``at``, kept inside the drawing (milestone 02.16); anywhere
        else, a right-click."""
        if not self.runner.takes_points:
            self._on_context_requested(viewport, document, at)
            return
        menu = snap_menu(
            viewport,
            self.command_window.submit,
            spatial=self.runner.spatial,
            settings=self.show_drafting_settings,
        )
        self.context_menu = menu
        area = QRect(viewport.mapToGlobal(QPoint(0, 0)), viewport.size())
        popup(menu, inside(menu, at, area))

    def _repeat_last(self) -> None:
        """The context menu's Repeat: exactly an empty Enter."""
        self.command_window.input.clear()
        self.command_window.enter()

    def _open_options(self) -> None:
        self.command_actions["OPTIONS"].trigger()

    # The Options dialog (ADR 0029 D3)

    def options_values(self) -> Options:
        """The settings the Options dialog shows: the language saved, or
        the system's when none is, and the theme."""
        saved = self._settings.value(LANGUAGE_SETTING) if self._settings is not None else None
        installed = {pack.code for pack in available_languages()}
        language = saved if isinstance(saved, str) and saved in installed else ""
        return replace(self._options, language=language, theme=self.theme)

    @property
    def right_click(self) -> RightClick:
        """What a right-click with nothing selected does (ADR 0029 D4)."""
        return self._options.right_click

    def _on_grid_snap_changed(self, event: GridSnapChanged) -> None:
        """A drawing's grid changed: its viewports draw it again."""
        for viewport in self._panes(event.document_id):
            viewport.show_grid()

    def _on_annotations_changed(self, event: AnnotationsChanged) -> None:
        """A drawing's annotations are seen otherwise: its viewports draw
        them again; it is modified, as with another view."""
        for viewport in self._panes(event.document_id):
            viewport.show_annotations()
        self._refresh_grips()
        self._update_tab_titles(event)
        self._update_title(event)

    def _on_lineweight_display_changed(self, event: LineweightDisplayChanged) -> None:
        """A drawing shows or hides its lineweights: its viewports draw again."""
        for viewport in self._panes(event.document_id):
            viewport.show_lineweights()

    def _restore_drafting(self, settings: QSettings) -> None:
        """The running snaps the user left on and chosen, if kept."""
        on = settings.value(OSNAP_SETTING)
        if on is not None:
            # An INI file keeps it as text.
            self.session.drafting.set_osnap(on not in (False, "false"))
        snaps = snaps_from_text(settings.value(SNAPS_SETTING))
        if snaps is not None:
            self.session.drafting.set_snaps(snaps)
        otrack = settings.value(OTRACK_SETTING)
        if otrack is not None:
            self.session.drafting.set_otrack(otrack not in (False, "false"))
        polar = settings.value(POLAR_SETTING)
        if polar is not None:
            self.session.drafting.set_polar(polar not in (False, "false"))
        polar_settings = self.session.drafting.polar_settings
        increment = polar_increment_from_text(settings.value(POLAR_INCREMENT_SETTING))
        if increment is not None:
            polar_settings = replace(polar_settings, increment=increment)
        additional = additional_angles_from_text(settings.value(POLAR_ADDITIONAL_SETTING))
        if additional is not None:
            polar_settings = replace(polar_settings, additional=additional)
        off = additional_angles_from_text(settings.value(POLAR_ADDITIONAL_OFF_SETTING))
        if off is not None:
            polar_settings = replace(polar_settings, off=off)

        def switch(key: str, kept: bool) -> bool:
            value = settings.value(key)
            # An INI file keeps it as text.
            return kept if value is None else value not in (False, "false")

        polar_settings = replace(
            polar_settings,
            use_additional=switch(POLAR_USE_ADDITIONAL_SETTING, polar_settings.use_additional),
            relative=switch(POLAR_RELATIVE_SETTING, polar_settings.relative),
            track_all=switch(OTRACK_POLAR_SETTING, polar_settings.track_all),
        )
        self.session.drafting.set_polar_settings(polar_settings)
        snap_type = settings.value(SNAP_TYPE_SETTING)
        if snap_type in SNAP_TYPES:
            self.session.drafting.set_snap_type(str(snap_type))
        try:
            distance = float(settings.value(POLAR_DISTANCE_SETTING, 0.0))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            distance = -1.0
        if math.isfinite(distance) and distance >= 0.0:
            self.session.drafting.set_polar_distance(distance)
        self.session.drafting.set_dynamic_input(saved_dynamic_input(settings))

    def _on_drafting_changed(self, event: DraftingChanged) -> None:
        """The running snaps changed, however: kept for the next session."""
        if self._settings is not None:
            self._settings.setValue(OSNAP_SETTING, event.osnap)
            self._settings.setValue(SNAPS_SETTING, snaps_text(event.snaps))
            self._settings.setValue(OTRACK_SETTING, event.otrack)
            self._settings.setValue(POLAR_SETTING, event.polar)
            polar = event.polar_settings
            self._settings.setValue(POLAR_INCREMENT_SETTING, polar_increment_text(polar.increment))
            self._settings.setValue(
                POLAR_ADDITIONAL_SETTING, additional_angles_text(polar.additional)
            )
            self._settings.setValue(POLAR_ADDITIONAL_OFF_SETTING, additional_angles_text(polar.off))
            self._settings.setValue(POLAR_USE_ADDITIONAL_SETTING, polar.use_additional)
            self._settings.setValue(POLAR_RELATIVE_SETTING, polar.relative)
            self._settings.setValue(OTRACK_POLAR_SETTING, polar.track_all)
            self._settings.setValue(SNAP_TYPE_SETTING, event.snap_type)
            self._settings.setValue(POLAR_DISTANCE_SETTING, repr(event.polar_distance))
            for field, key in DYNAMIC_INPUT_SETTINGS.items():
                self._settings.setValue(key, getattr(event.dynamic_input, field))

    def show_interface_settings(self, page: str = "") -> bool:
        """CUI, the Manage tab's Configuration, RIBBONTABS at its Ribbon
        Tabs page, ALIASEDIT at its Command Aliases page, or TOOLBAR and the
        quick access toolbar's More Commands… at its Toolbars page (ADR 0055),
        or LISTS at its Custom Lists page (ADR 0060 D6): Interface Settings
        for the shown discipline, modal. What is left as it comes is kept as
        no setting at all. The drawing's lists change in one undo step."""
        discipline = self.workspaces.discipline
        if discipline is None:
            return False
        name = discipline.name
        arrangements = {
            tab.name: arranged
            for tab in discipline.ribbon
            if (arranged := self.workspaces.tab_arrangement(name, tab.name)) is not None
        }
        # The dialog's module is read when it is first opened, not at
        # start-up.
        from arqstudiocad.ui.interface_settings_dialog import (
            RIBBON_TABS_PAGE,
            ask_interface_settings,
            default_order,
        )

        document = self.session.active
        choices = ask_interface_settings(
            # Over the dialog whose button opens it.
            QApplication.activeModalWidget() or self,
            discipline,
            self.workspaces.tab_order(name),
            arrangements,
            self.toolbar_actions,
            page or RIBBON_TABS_PAGE,
            self.runner.registry,
            {
                bar: self.workspaces.shown_items(discipline, bar)
                for bar in default_toolbars(discipline)
            },
            settings_in_use(),
            document,
            self._value_library().lists,
        )
        if choices is None:
            return True
        if choices.library is not None:
            self._keep_library(choices.library)
        if choices.value_lists is not None and document is not None:
            lists, changes = choices.value_lists
            try:
                self.session.edit(document, lambda doc: doc.set_value_lists(lists, changes))
            except CadError as error:
                self.session.bus.publish(
                    CommandMessage(tr("The lists were not changed: {reason}", reason=error))
                )
        if choices.lists is not None:
            use_settings(choices.lists)
            if self._settings is not None:
                save_settings(self._settings, choices.lists)
        if choices.aliases is not None:
            self.runner.registry.set_alias_settings(choices.aliases)
            if self._settings is not None:
                aliases = self.runner.registry.alias_settings
                if aliases.empty:
                    self._settings.remove(ALIASES_SETTING)
                else:
                    self._settings.setValue(ALIASES_SETTING, aliases.to_json())
        order = () if choices.order == default_order(discipline) else choices.order
        self.workspaces.set_tab_order(name, order)
        for tab in discipline.ribbon:
            if tab.context is not None:
                continue
            placed = choices.arrangements.get(tab.name)
            kept = None if placed is None or placed == tab_arrangement(tab) else placed
            if kept != self.workspaces.tab_arrangement(name, tab.name):
                self.workspaces.set_tab_arrangement(name, tab.name, kept)
        defaults = default_toolbars(discipline)
        for bar, items in (choices.toolbars or {}).items():
            if bar not in defaults:
                continue
            mine = None if items == defaults[bar] else items
            if mine != self.workspaces.toolbar_items(name, bar):
                self.workspaces.set_toolbar_items(name, bar, mine)
        return True

    def show_group_order(self) -> None:
        """The Table Editor's Group Order (ADR 0069 D5): the order of the
        tab's groups, kept where Interface Settings keeps the other tabs'."""
        discipline, cells = self.workspaces.discipline, self.table_tools.cells
        if discipline is None or cells is None:
            return
        tab = next((each for each in discipline.ribbon if each.context == TABLE_EDITOR), None)
        if tab is None:
            return
        # Its module is read when it is first opened, not at start-up.
        from arqstudiocad.ui.group_order_dialog import ask_group_order

        kept = self.workspaces.tab_arrangement(discipline.name, tab.name) or ()
        actions = {**self.toolbar_actions, **self.table_tools.actions}
        order = ask_group_order(tab, kept, actions, self)
        if order is not None:
            # The order alone: the buttons stay where the tab has them.
            own = order == group_order(tab, ())
            self.workspaces.set_tab_arrangement(
                discipline.name, tab.name, None if own else tuple((name, ()) for name in order)
            )
        cells.focus()

    def _value_library(self) -> "ValueLibrary":
        """The user's library of lists, as its file has it now: another
        window of the application may have saved it. Kept for the session
        without a file."""
        from arqstudiocad.value_library import ValueLibrary, load

        if self._library is None or self._library_file is not None:
            self._library = (
                ValueLibrary() if self._library_file is None else load(self._library_file)
            )
        return self._library

    def _keep_library(self, lists: Sequence[CadValueList]) -> None:
        """Saves the library with ``lists``; says so when it cannot."""
        from arqstudiocad.value_library import save

        library = self._library
        assert library is not None  # the dialog showed it
        library.lists = list(lists)
        if self._library_file is None:
            return
        try:
            save(library, self._library_file)
        except OSError as error:
            self.session.bus.publish(
                CommandMessage(tr("Your library of lists was not saved: {reason}", reason=error))
            )

    def _pattern_library(self) -> "PatternLibrary":
        """The user's patterns as their file has them now: another window of
        the application may have changed them."""
        # Not at start-up: it comes with its first use.
        from arqstudiocad import pattern_library

        if self._patterns_file is not None:
            self._own_patterns = pattern_library.load(self._patterns_file)
        self._own_patterns = self._own_patterns or pattern_library.PatternLibrary()
        return self._own_patterns

    def fill_library(self) -> "FillLibrary":
        """The same for the user's colors and gradients."""
        from arqstudiocad import fill_library

        if self._fills_file is not None:
            self._own_fills = fill_library.load(self._fills_file)
        self._own_fills = self._own_fills or fill_library.FillLibrary()
        return self._own_fills

    def own_hatch_patterns(self) -> "list[HatchPattern]":
        """The hatch patterns the user keeps."""
        return list(self._pattern_library().patterns)

    def show_hatch_patterns(
        self, draft: "PatternDraft | None" = None
    ) -> "PatternDraft | Filling | bool":
        """HATCHPATTERNS: the hatch manager, modal, over whatever dialog
        opens it, going on with ``draft``; one is returned to pick in the
        drawing, or what to hatch with."""
        # Not at start-up: the manager's modules come with its first use.
        from arqstudiocad import fill_library, pattern_library
        from arqstudiocad.hatch_patterns import HatchPattern, bundled_patterns, drawing_patterns
        from arqstudiocad.hatch_settings import GradientFill, SolidFill
        from arqstudiocad.ui.hatch_manager import HatchManager

        file, fills_file = self._patterns_file, self._fills_file
        own = self.fill_library()
        library = self._pattern_library()

        def keep(patterns: list[HatchPattern]) -> None:
            changed = replace(library, patterns=patterns)
            if file is not None:
                pattern_library.save(changed, file)
            library.patterns, library.readable = changed.patterns, changed.readable

        def keep_own(solids: list[SolidFill], gradients: list[GradientFill]) -> None:
            changed = replace(own, solids=solids, gradients=gradients)
            if fills_file is not None:
                fill_library.save(changed, fills_file)
            own.readable = changed.readable
            # Another one, so that what shows it sees it is not the same.
            self._own_fills = changed

        document, making = self.session.active, self.hatch_tools.making
        dialog = HatchManager(
            bundled_patterns(),
            library.patterns,
            [] if document is None else drawing_patterns(document),
            keep,
            own,
            keep_own,
            document,
            None if making is None else making.settings,
            draft,
            QApplication.activeModalWidget() or self,
        )
        dialog.exec()
        return dialog.picking or dialog.filling or True

    def show_drafting_settings(self, tab: str = "object_snap") -> bool:
        """DSETTINGS, or a snap menu's settings item: the window, modal, at
        ``tab`` (one of the dialog's ``*_TAB``). From a menu it opens without
        ending the command running, as AutoCAD's transparent 'DSETTINGS."""
        # The dialog's module is read when it is first opened, not at
        # start-up.
        from arqstudiocad.ui.drafting_settings_dialog import ask_drafting_settings

        document = self.session.active
        open_now = document is not None and document.is_open
        chosen = ask_drafting_settings(
            self,
            self.session.drafting,
            tab,
            document.grid_snap if document is not None and open_now else None,
        )
        if isinstance(chosen, CadGridSnap) and document is not None and open_now:
            self.session.set_grid_snap(document, chosen)
        return True

    def _on_transparency_display_changed(self, event: TransparencyDisplayChanged) -> None:
        """Transparency shown or hidden: kept, and every viewport follows."""
        if self._settings is not None:
            self._settings.setValue(TRANSPARENCY_SETTING, event.shown)
        for viewport in self._panes():
            viewport.show_transparency(event.shown)

    def _on_navigation_display_changed(self, event: NavigationDisplayChanged) -> None:
        """The view cube, the navigation bar, the viewport controls or the
        world axes shown or hidden: kept, and every viewport and the View
        menu follow."""
        shown = self.session.navigation_display
        if self._settings is not None:
            for field, key in DISPLAY_SETTINGS.items():
                self._settings.setValue(key, getattr(shown, field))
        for viewport in self._panes():
            viewport.show_navigation(*shown)
        self._show_navigation_state()

    def _show_navigation_state(self) -> None:
        """The View menu's items checked as what they show."""
        shown = self.session.navigation_display._asdict()
        for field, action in self.display_actions.items():
            if action.isChecked() != shown[field]:
                action.blockSignals(True)
                action.setChecked(shown[field])
                action.blockSignals(False)

    def _open_viewport_menu(self, viewport: Viewport, name: str, at: QPoint) -> None:
        """Opens a viewport control's menu at ``at`` (ADR 0050 D2), its
        bracket lit while it is open."""
        menu: QMenu
        if name == "controls":
            menu = controls_menu(
                self,
                self.session.navigation_display,
                lambda field, on: self.session.set_navigation_display(**{field: on}),
                viewport.home,
                viewport.document.grid_snap.grid,
                lambda on: self.session.set_grid_snap(
                    viewport.document, viewport.document.grid_snap.replace(grid=on)
                ),
            )
        elif name == "view":
            document = viewport.document
            panel = ViewPanel(viewport.view_name, self, document.named_views(), viewport.named_view)
            self._connect_view_panel(panel, lambda: viewport)
            menu = panel
        elif name == "vports":
            document = viewport.document
            tiles = [(*low, *high) for _, low, high in document.viewports]
            layouts = LayoutsPanel(layout_of(tiles), self)
            layouts.layout_chosen.connect(
                lambda layout: self.session.apply_viewport_layout(document, layout)
            )
            menu = layouts
        else:
            menu = style_menu(self, viewport.visual_style, partial(self._set_style, viewport))
        viewport.set_open_menu(name)
        menu.aboutToHide.connect(lambda: viewport.set_open_menu(None))
        menu.aboutToHide.connect(menu.deleteLater)
        #: The viewport control's menu open now, if any.
        self.viewport_menu = menu
        menu.popup(at)

    def _set_style(self, viewport: Viewport, style: str) -> None:
        """Shows ``viewport`` in ``style``, as its bracket's menu chose."""
        viewport.set_visual_style(style)
        self.session.bus.publish(VisualStyleChanged(viewport.document.id))

    def _connect_view_panel(self, panel: ViewPanel, pane: Callable[[], Viewport | None]) -> None:
        """What a view panel's choices do, to the viewport ``pane`` gives
        when chosen: its bracket's, or the current one for the ribbon's."""

        def on(act: Callable[[Viewport], object]) -> None:
            viewport = pane()
            if viewport is not None:
                act(viewport)

        panel.view_chosen.connect(lambda view: on(lambda v: v.set_view(view)))
        panel.named_chosen.connect(lambda name: on(lambda v: v.see_named(name)))
        panel.save_requested.connect(
            lambda name: on(
                lambda v: self._edit_named_views(
                    v.document, lambda d: d.save_named_view(name, *v.frame())
                )
            )
        )
        panel.rename_requested.connect(
            lambda old, new: on(
                lambda v: self._edit_named_views(
                    v.document, lambda d: d.rename_named_view(old, new)
                )
            )
        )
        panel.delete_requested.connect(
            lambda name: on(
                lambda v: self._edit_named_views(v.document, lambda d: d.delete_named_view(name))
            )
        )

    def _current_pane(self) -> Viewport | None:
        """The active drawing's current viewport, if a drawing is open."""
        active = self.session.active
        return self.viewports.get(active.id) if active is not None else None

    def _ribbon_view_panel(self, parent: QWidget) -> QMenu:
        """The View tab's 3D Views: the current viewport's view panel, its
        bracket's, shown again for it each time it opens (maintainer,
        2026-12-11)."""
        panel = ViewPanel("", parent)

        def show_current() -> None:
            viewport = self._current_pane()
            if viewport is None:
                panel.show_state("")
            else:
                panel.show_state(
                    viewport.view_name, viewport.document.named_views(), viewport.named_view
                )
            panel.setEnabled(viewport is not None and not viewport.on_sheet)

        panel.aboutToShow.connect(show_current)
        self._connect_view_panel(panel, self._current_pane)
        return panel

    def _ribbon_layouts_panel(self, parent: QWidget) -> QMenu:
        """The View tab's Viewports: the twelve layouts, the fourth
        bracket's, the active drawing's checked; one chosen replaces every
        viewport (ADR 0052 D3)."""
        panel = LayoutsPanel(None, parent)

        def show_current() -> None:
            active = self.session.active
            tiles = [(*low, *high) for _, low, high in active.viewports] if active else []
            panel.show_current(layout_of(tiles))
            panel.setEnabled(active is not None and not self._on_sheet())

        def lay_out(layout: str) -> None:
            active = self.session.active
            if active is not None:
                self.session.apply_viewport_layout(active, layout)

        panel.aboutToShow.connect(show_current)
        panel.layout_chosen.connect(lay_out)
        return panel

    def _activate_pane(self, document: CadDocument, viewport_id: int) -> None:
        """A click on a viewport that is not current makes it current (ADR
        0052 D4); while a command picks a viewport (-VPORTS Join) the click
        answers it too, as AutoCAD's."""
        self.session.set_current_viewport(document, viewport_id)
        prompt = self.runner.prompt
        if prompt is not None and prompt.viewport:
            # The command reads the viewport made current, not the point.
            self.runner.answer_point((0.0, 0.0))

    def _edit_named_views(
        self, document: CadDocument, operation: Callable[[CadDocument], CadChangeSet]
    ) -> None:
        """Saves, renames or deletes a named view from the view panel
        (ADR 0051): one undo step; a refused one is reported on the command
        line."""
        try:
            self.session.edit(document, operation)
        except CadError as error:
            self.session.bus.publish(CommandMessage(tr("Error: {message}", message=str(error))))

    def _navigate(self, command: str) -> None:
        """The navigation bar's Pan, Zoom or Orbit: its command (PAN,
        RTZOOM, 3DORBIT) starts, or ends when it runs."""
        if self.runner.active == command:
            self.runner.execute("")
        else:
            self.command_actions.run(command)

    def _style_viewport(self, viewport: Viewport) -> None:
        """The settings that shape ``viewport``: its crosshair, its snap
        markers and how AutoSnap shows them, its wheel's zoom, lineweights
        and transparency as shown, and a block editor's background."""
        values = self._options
        viewport.set_crosshair(values.crosshair)
        viewport.set_marker_color(values.marker_color)
        viewport.set_autosnap(values.autosnap)
        viewport.set_pickbox(values.pickbox)
        viewport.set_lasso(values.lasso)
        viewport.set_wheel(values.zoom_factor, values.zoom_wheel_reversed)
        viewport.set_lineweights(values.lineweight_default, values.lineweight_scale / 100)
        viewport.show_transparency(self.session.transparency_display)
        viewport.show_navigation(*self.session.navigation_display)
        if viewport.on_sheet:
            around = QColor(values.layout_background)
            viewport.set_desk(
                (around.red(), around.green(), around.blue()),
                values.layout_paper_shown,
                values.layout_margins_shown,
            )
        elif self.session.block_editor_of(viewport.document) is not None:
            color = QColor(values.block_editor_background)
            viewport.set_background((color.red(), color.green(), color.blue()))

    def apply_options(self, values: Options) -> None:
        """Applies what the Options dialog changed, as the Tools menu does,
        and announces it in one :class:`OptionsChanged`."""
        keys = changed_keys(self.options_values(), values)
        if "language" in keys:
            if values.language:
                self._set_language(values.language)
            else:
                # The system's language: nothing saved, as on first start.
                if self._settings is not None:
                    self._settings.remove(LANGUAGE_SETTING)
                code = choose_language(None, None, QLocale.system().name())
                if set_language(code):
                    self.bus.publish(LanguageChanged(code))
        if "theme" in keys:
            self._set_theme(values.theme)
        self._options = values
        if self._settings is not None:
            save_options(self._settings, values, keys)
        if self._interface_font is not None:
            self._interface_font.choose(values.font_family, values.font_size, values.font_sections)
        if "renderer" in keys or "graphics_card" in keys:
            # Choosing a renderer is trying the graphics card again.
            if self._sentinel is not None:
                self._sentinel.disarm()
            self.choose_renderer()
        elif "antialias" in keys:
            # Antialiased, the card shades at another cost (ADR 0064 D2).
            self._shade_on_cpu = self._known_shading()
            for viewport in self._panes():
                self._give_renderer(viewport)
        if "layout_paper" in keys:
            for document_id, space in self.model_spaces.items():
                space.renew_sheets()
                self.viewports[document_id] = space.current
        for viewport in self._panes():
            self._style_viewport(viewport)
        self.command_window.set_text_color(values.command_line_color)
        if keys:
            self.bus.publish(OptionsChanged(keys))

    # The renderer (ADR 0034 D5)

    @property
    def renderer(self) -> Choice:
        """What draws the viewports now."""
        return self._renderer

    def choose_renderer(self) -> None:
        """Chooses what draws the viewports: at once when the CPU is the
        answer, otherwise after probing the graphics card in the background,
        the viewports drawing on the CPU meanwhile."""
        self._choosing += 1
        forced = os.environ.get(GPU_VIEWPORT_ENV, "").strip()
        if forced:
            self._chosen_by = "override"
            self._use_renderer(Choice(backend=forced))
            return
        card = self._options.graphics_card
        if self._safe_mode:
            self._chosen_by = "safe_mode"
        elif card != AUTOMATIC or self._options.renderer != AUTOMATIC:
            self._chosen_by = "options"
        else:
            self._chosen_by = "automatic"
        planned = plan(
            self._options.renderer,
            safe_mode=self._safe_mode,
            crashed=self._sentinel is not None and self._sentinel.armed,
            window_system=window_system(),
            card=card,
        )
        if isinstance(planned, Choice):
            self._use_renderer(planned)
            return
        asked = self._choosing

        def done(outcome: Outcome) -> None:
            if asked != self._choosing:
                return  # a newer choice was asked meanwhile
            if isinstance(outcome.value, Choice):
                self._use_renderer(outcome.value)
            else:
                reason = tr(
                    "Drawing on the CPU: the graphics card could not be checked ({error}).",
                    error=outcome.error,
                )
                self._use_renderer(Choice(reason=reason))

        chosen = None if card == AUTOMATIC else card
        self.graphics_worker.run(lambda: probe(planned, card=chosen), done)

    def survey_cards(self, then: Callable[[Sequence[CardState]], None] | None = None) -> None:
        """Checks every graphics card on every API in the background, for
        Options > Graphics; ``then`` called with the answer. One survey at
        a time: asked again meanwhile, it answers both."""
        if then is not None:
            self._surveying.append(then)
        if len(self._surveying) > 1 or self._survey_running:
            return
        self._survey_running = True

        def done(outcome: Outcome) -> None:
            self._survey_running = False
            states = outcome.value if isinstance(outcome.value, list) else []
            self._survey = states
            waiting, self._surveying = self._surveying, []
            for callback in waiting:
                callback(states)

        backends = renderer_settings()[2:]
        self.graphics_worker.run(lambda: survey(backends), done)

    def _use_renderer(self, choice: Choice) -> None:
        self._renderer = choice
        if not choice.quiet:
            self.runner.context.message(choice.message())
        self._shade_on_cpu = self._known_shading()
        for viewport in self._panes():
            self._give_renderer(viewport)

    def _known_shading(self) -> bool | None:
        """Whether the CPU shades for this card (ADR 0064): as the variable
        forces, as measured before, or None when it is still to measure."""
        if not self._renderer.gpu:
            return False
        forced = forced_shading(os.environ)
        if forced is not None:
            return forced
        stored = self._settings.value(SHADED_ON_SETTING) if self._settings else None
        return kept_shading(stored, shading_key(self._renderer, self._options.antialias))

    def _shading_asked(self) -> None:
        """A shaded style is shown: times the card against the CPU in the
        background, once per card and driver (ADR 0064 D2). The GPU shades
        meanwhile, and if it cannot be timed."""
        chosen = self._renderer
        if not chosen.gpu or self._shade_on_cpu is not None or chosen.backend is None:
            return
        antialias = self._options.antialias
        key = shading_key(chosen, antialias)
        if key in self._benched:
            return
        self._benched.add(key)
        backend, card = chosen.backend, chosen.card

        def done(outcome: Outcome) -> None:
            bench = outcome.value
            if not isinstance(bench, ShadingBench) or bench.error is not None:
                error = bench.error if isinstance(bench, ShadingBench) else outcome.error
                _log.warning("the shaded styles could not be timed: %s", error)
                return
            if self._settings is not None:
                stored = self._settings.value(SHADED_ON_SETTING)
                self._settings.setValue(
                    SHADED_ON_SETTING, keep_shading(stored, key, bench.cpu_faster)
                )
            _log.info(
                "shaded styles timed: the card %.1f ms, the CPU %.1f ms", bench.gpu_ms, bench.cpu_ms
            )
            if self._renderer != chosen or self._options.antialias != antialias:
                return  # the renderer changed meanwhile: its own answer counts
            self._shade_on_cpu = bench.cpu_faster
            for viewport in self._panes():
                viewport.set_shade_on_cpu(bench.cpu_faster)

        self.graphics_worker.run(lambda: bench_shading(backend, card, antialias), done)

    def _give_renderer(self, viewport: Viewport) -> None:
        backend = self._renderer.backend
        if backend is not None and self._sentinel is not None:
            # Until its first frame: a crash meanwhile is the driver's.
            self._sentinel.arm()
        chosen = self._renderer
        card = None if chosen.card is None else (chosen.card, chosen.adapter)
        viewport.set_gpu(backend, self._options.antialias, card)
        viewport.set_shade_on_cpu(backend is not None and bool(self._shade_on_cpu))
        if viewport.shaded:
            self._shading_asked()

    def _gpu_presented(self) -> None:
        if self._sentinel is not None:
            self._sentinel.disarm()

    def _gpu_stopped(self, reason: str) -> None:
        """A viewport's graphics card failed: every viewport draws on the CPU
        until the next start, and the command window says so."""
        if self._sentinel is not None:
            self._sentinel.disarm()
        if not self._renderer.gpu:
            return
        self._use_renderer(
            Choice(
                reason=tr(
                    "The graphics card stopped drawing ({error}); drawing on the CPU until "
                    "{app} starts again.",
                    error=reason,
                )
            )
        )

    def options_dialog(self) -> OptionsDialog:
        return OptionsDialog(
            self.options_values(),
            self.apply_options,
            self._settings,
            self,
            renderer_status=self._renderer.message(),
            survey=self._survey,
            check_again=self.survey_cards,
            session=self._renderer,
            chosen_by=self._chosen_by,
            interface_font=self._interface_font,
        )

    def show_options(self) -> bool:
        """OPTIONS: the dialog, modal, until it closes."""
        self.options_dialog().exec()
        return True

    def show_lineweight_settings(self) -> None:
        """The dialog at its lineweights (ADR 0060 D3)."""
        dialog = self.options_dialog()
        dialog.show_lineweights()
        dialog.exec()

    def _edit_double_clicked(self, document: CadDocument, entity_id: int) -> None:
        """A double click on a block reference opens the Edit Block
        Definition dialog with its block chosen, through BEDIT, as AutoCAD
        (maintainer, 2026-10-25); on a hatch, HATCHEDIT (ADR 0070 D5). Never
        in the middle of a command."""
        if self.runner.active is not None or self.runner.busy is not None:
            return
        if document.hatches_among([entity_id]):
            self.session.clear_selection(document)
            self.session.select(document, [entity_id])
            self.runner.execute("HATCHEDIT")
            return
        entity = document.get_entity(entity_id)
        if entity.kind == "ACAD_TABLE":
            hold = document.table_grid(entity_id).hold
            if hold is not None:
                self.runner.context.message(hold_message(hold))
            return
        # Only a block reference names a block.
        name = dict(entity.details).get("Block name")
        if name:
            self.runner.start(edit_clicked(name))

    # Writing in a table's cells (ADR 0069 D4)

    def write_table_cell(self, document: CadDocument, table: int, row: int, column: int) -> None:
        """Opens a cell for writing in ``document``'s current view, once the
        command that asks for it ends."""
        self._cell_to_write = (document.id, table, row, column)

    def _write_cell_asked(self, event: Event) -> None:
        asked, self._cell_to_write = self._cell_to_write, None
        if asked is None or not isinstance(event, CommandFinished):
            return
        document_id, *cell = asked
        viewport = self.viewports.get(document_id)
        if viewport is not None:
            viewport.cells.open_at(*cell)

    def _write_cells(
        self,
        document: CadDocument,
        table: int,
        texts: Sequence[tuple[int, int, str]],
        add_row: bool,
    ) -> bool:
        """What the cells of a table ask to write: one undo step. Whether it
        was done; why not is said."""
        try:
            self.session.edit(document, lambda d: d.set_table_cells(table, texts, add_row))
        except CadError as error:
            self.runner.context.message(tr("Error: {message}", message=str(error)))
            return False
        self.table_tools.remember([name for *_, text in texts for name in functions_of(text)])
        return True

    def _show_cells(self, viewport: Viewport, document: CadDocument) -> None:
        """The cells selected in a viewport changed: the Table Editor tab,
        its tools and the formula bar are there while one is (ADR 0069 D5)."""
        tools, cells = self.table_tools, viewport.cells
        if cells.table is None and tools.cells is not cells:
            return
        tools.show(cells, partial(self._edit_table, document))
        self._formula_bar_place.setVisible(tools.cells is not None)
        said = tools.sums(document)
        self.cell_sums.setText(said)
        self.cell_sums.setVisible(bool(said))
        self._show_ribbon_context()

    def _show_formula_hint(self, text: str) -> None:
        if text:
            # In its place: the last message is over by now.
            self.statusBar().clearMessage()
        self.formula_hint.say(text)

    def _edit_table(
        self, document: CadDocument, change: Callable[[CadDocument], CadChangeSet]
    ) -> str | None:
        """What the Table Editor's tools ask for: one undo step. Why it was
        not made, or None."""
        try:
            self.session.edit(document, change)
        except CadError as error:
            return str(error)
        return None

    def _show_ribbon_context(self) -> None:
        """The ribbon's contextual tab: the hatch's while one is made, the
        Table Editor's while a cell of a table is selected, or the block
        editor's (ADR 0023 D3)."""
        active = self.session.active
        editing = active is not None and self.session.block_editor_of(active) is not None
        context = BLOCK_EDITOR if editing else None
        if active is not None and active.is_open and active.front_layout is not None:
            context = LAYOUT_SHEET
        if self.table_tools.cells is not None:
            context = TABLE_EDITOR
        making, named = self.hatch_tools.making, None
        if making is not None and active is not None and making.document.id == active.id:
            context = HATCHING
            named = _hatch_editor_name if making.editing else None
        if (context, named) != (self.workspaces.context, self.workspaces.context_name):
            self.workspaces.set_context(context, named)

    # The hatch being made (ADR 0070 D4)

    def show_hatching(self, making: "HatchShown | None") -> bool:
        """HATCH begins, or ends with None: what it makes is seen in the
        drawing, and its tab in the ribbon. HATCHEDIT shows there those it
        selected. False when there is no ribbon to change it from."""
        if making is not None and making.editing and self.workspaces.layout != "ribbon":
            return False
        self.hatch_tools.follow(making)
        self._show_ribbon_context()
        return making is not None and self.workspaces.layout == "ribbon"

    def _show_filled(self) -> None:
        """What the hatch being made is to fill, seen in the drawing; or
        what the one selected fills, while that is changed."""
        filled, now = self.hatch_tools.filled(), self.hatch_preview
        if filled is (None if now is None else now.making):
            return
        if now is not None:
            now.end()
            self.hatch_preview = None
        if filled is not None:
            # Not at start-up: it comes with the first hatch.
            from arqstudiocad.ui.hatch_preview import HatchPreview

            self.hatch_preview = HatchPreview(
                filled, self._panes(filled.document.id), lambda: self.hatch_tools.marks
            )

    # The Hatch Editor (ADR 0070 D5)

    def _show_hatch_editor(self, event: Event | None = None) -> None:
        """The Hatch tab changes the hatches selected while nothing else is.
        What a command selects does not open it; one that runs while it is
        open leaves it there as long as they are still selected."""
        tools, active = self.hatch_tools, self.session.active
        now = tools.making
        if now is not None and (not now.editing or self.runner.active == "HATCHEDIT"):
            return
        ids: tuple[int, ...] = ()
        if active is not None and self.workspaces.layout == "ribbon":
            ids = self.session.selection(active)
        if ids and now is not None and (now.document, now.ids) == (active, ids):
            return
        if active is None or not ids or self.runner.active is not None:
            hatches = False
        else:
            hatches = len(active.hatches_among(ids)) == len(ids)
        if hatches and active is not None:
            # Not at start-up: it comes with the first hatch selected.
            from arqstudiocad.commands.hatch_editing import HatchEditing

            context = self.runner.context
            tools.follow(HatchEditing(context, active, ids, self._ready_for_hatches))
        elif now is not None:
            tools.follow(None)
        self._show_ribbon_context()

    def _hatches_changed_by(self, document: CadDocument, ids: tuple[int, ...]) -> "HatchEditing":
        """The hatches ``ids`` for the Properties palette to change: those of
        the Hatch Editor when it has them, which goes on showing them."""
        from arqstudiocad.commands.hatch_editing import HatchEditing

        now = self.hatch_tools.making
        if now is not None and now.editing and (now.document, now.ids) == (document, ids):
            return now
        return HatchEditing(self.runner.context, document, ids, self._ready_for_hatches)

    def _ready_for_hatches(self) -> bool:
        """Ends the command that runs, for the Hatch Editor to change the
        drawing; but not its own."""
        if self.runner.active not in (None, "HATCHEDIT"):
            self.runner.cancel()
        return self.runner.active in (None, "HATCHEDIT")

    def _ask_hatch_click(self, mode: "Clicked") -> None:
        """A button of the Hatch Editor asks for a click; pressed again, no
        longer."""
        from arqstudiocad.commands.hatch_editing import click_for

        editing = self.hatch_tools.making
        if editing is None or not editing.editing:
            return
        if editing.mode == mode:
            self.runner.cancel()
        else:
            self.runner.start(click_for(editing, mode))

    def _leave_hatches(self) -> None:
        """Close: nothing is selected."""
        if self.runner.active is not None:
            self.runner.cancel()
        if self.session.active is not None:
            self.session.clear_selection(self.session.active)
        self._focus_drawing()

    def _show_hatch_totals(self) -> None:
        said = self.hatch_tools.totals()
        if said or self.table_tools.cells is None:
            self.cell_sums.setText(said)
            self.cell_sums.setVisible(bool(said))

    def _focus_drawing(self) -> None:
        active = self.session.active
        viewport = None if active is None else self.viewports.get(active.id)
        if isinstance(viewport, Viewport):
            viewport.setFocus()

    def offered_patterns(self) -> "list[tuple[str, HatchPattern]]":
        """Every pattern a hatch can have, with its group: ours, the user's
        and those only the drawing has."""
        from arqstudiocad.hatch_patterns import bundled_patterns, drawing_patterns
        from arqstudiocad.ui.pattern_texts import DRAWN, MINE

        active = self.session.active
        found = [(p.group, p) for p in bundled_patterns()]
        found += [(MINE, p) for p in self.own_hatch_patterns()]
        names = {p.name.upper() for _group, p in found}
        drawn = [] if active is None else drawing_patterns(active)
        return found + [(DRAWN, p) for p, _uses in drawn if p.lines and p.name.upper() not in names]

    def choose_filling(self) -> "Filling | None":
        """The manager, over the hatch being made: what is chosen in it for
        this one. A pattern to be made from the drawing's objects is picked
        there, so it ends the hatch."""
        from arqstudiocad.commands.hatching import patterns_going_on
        from arqstudiocad.pattern_drafts import PatternDraft

        chosen = self.show_hatch_patterns()
        if isinstance(chosen, PatternDraft):
            self.runner.start(patterns_going_on(chosen))
            return None
        return None if isinstance(chosen, bool) else chosen

    def _open_tied_cell(self, document: CadDocument, table: int, row: int, column: int) -> None:
        """A cell made from the drawing's blocks is opened (ADR 0069 D9):
        the datum it shows, in the block's data; the choice of another
        block, on a picture; or where it comes from."""
        tied = document.tied_cell(table, row, column)
        if tied is None:
            return
        block, field = tied
        if block is not None and field in DATA:
            self.runner.start(block_data_named(block, DATA[field]))
        elif block is not None and field == "picture":
            self.runner.start(block_of_row(table, block))
        else:
            self.runner.context.message(tied_message(block, field))

    def _choose_cell_block(self, table: int, row: int, column: int) -> None:
        """The block a cell draws is asked for: in a table made from the
        drawing's blocks, its row's, on a picture; its other cells say where
        they come from (ADR 0069 D10)."""
        document = self.session.active
        if document is None:
            return
        tied = document.tied_cell(table, row, column)
        if tied is None:
            self.runner.start(block_in_cell(table, row, column))
        elif tied[0] is not None and tied[1] == "picture":
            self.runner.start(block_of_row(table, tied[0]))
        else:
            self.runner.context.message(
                tr("The table fills that cell: choose a free one, or a row's picture.")
            )

    def _finish_cells(self, event: Event | None = None) -> None:
        """A command starts, or the window closes: a text being written in
        a cell is written first."""
        for viewport in self._panes():
            viewport.cells.finish()

    def _on_active_document_changed(self, event: ActiveDocumentChanged) -> None:
        cells = self.table_tools.cells
        if cells is not None:
            cells.leave()  # another drawing's
        self._show_hatch_editor()
        self._show_ribbon_context()
        space = None if event.document_id is None else self.model_spaces.get(event.document_id)
        if space is None and self.start_page is not None:
            self._stack.setCurrentWidget(self.tabs)
            self.tabs.setCurrentWidget(self.start_page)
            self._coordinates.clear()
            return
        if space is None:
            self._stack.setCurrentWidget(self._welcome)
            self._coordinates.clear()
            return
        self._stack.setCurrentWidget(self.tabs)
        # The window first, then the drawing: it shows once, at its size.
        self.full_window.leave()
        self.tabs.setCurrentWidget(space)

    def _on_document_closed(self, event: DocumentClosed) -> None:
        for viewport in self._panes(event.document_id):
            viewport.cells.leave()
        self.viewports.pop(event.document_id, None)
        space = self.model_spaces.pop(event.document_id, None)
        if space is not None:
            self.tabs.removeTab(self.tabs.indexOf(space))
            self._show_tabs_strip()
            space.deleteLater()

    def _budget_in_palettes(self) -> None:
        """An arrangement saved before the Budget panel became a palette
        (maintainer, 2026-11-19) has it across the bottom, by the command
        window: it becomes a tab beside Layers, Properties and Blocks, open
        or closed as it was. Once for each workspace: put back at the bottom
        afterwards, it stays there."""
        workspace = self.workspaces
        if workspace.discipline is None or workspace.layout is None:
            return
        key = budget_moved_setting(workspace.discipline.name, workspace.layout)
        if self._settings is not None and self._settings.value(key, False, type=bool):
            return
        panel = self.budget_panel
        bottom = self.dockWidgetArea(panel) == Qt.DockWidgetArea.BottomDockWidgetArea
        if bottom and not panel.isFloating():
            hidden = panel.isHidden()
            self.tabifyDockWidget(self.layers_panel, panel)
            panel.setHidden(hidden)
        if self._settings is not None:
            self._settings.setValue(key, True)

    def _toggle_menu_bar(self) -> None:
        """The quick access toolbar's Hide/Show Menu Bar (ADR 0049 D5)."""
        self.session.set_menu_bar(not self.session.menu_bar)

    def _on_menu_bar_changed(self, event: MenuBarChanged) -> None:
        """MENUBAR changed: kept, and the window follows."""
        if self._settings is not None:
            self._settings.setValue(MENU_BAR_SETTING, event.shown)
        if self.workspaces.layout is not None:
            self._show_layout_rows(self.workspaces.layout)

    def _show_quick_access_items(self) -> None:
        """The quick access toolbar's buttons: the shown discipline's, as
        the user chose them or as they come."""
        discipline = self.workspaces.discipline
        if discipline is not None:
            items = self.workspaces.shown_items(discipline, QUICK_ACCESS_TOOLBAR)
            if items != self.quick_access.items:
                self.quick_access.set_items(items)

    def _show_layout_rows(self, layout: Layout) -> None:
        """The rows one layout shows (ADR 0049 D3, D5): in Ribbon, the quick
        access toolbar first, and the menu bar unless the user hid it; in
        Classic, the menu bar always, no quick access toolbar."""
        ribbon = layout == "ribbon"
        self.quick_access.show_menu_bar_state(self.session.menu_bar)
        self.top_rows.show_rows(ribbon, not ribbon or self.session.menu_bar)
        # The rows under them move in the same step, on a window shown: one
        # still being built is laid out when shown, at its own size, so its
        # restored palettes are not fitted to a size it does not keep.
        window = self.layout()
        if window is not None and self.isVisible():
            window.activate()

    def childEvent(self, event: QChildEvent) -> None:  # noqa: N802 - Qt's name
        super().childEvent(event)
        if event.type() == QEvent.Type.ChildPolished and type(event.child()) is QTabBar:
            # The tabs of palettes in one place, which Qt makes by itself.
            bar = event.child()
            assert isinstance(bar, QTabBar)
            section(bar, "palettes")

    def menuBar(self) -> QMenuBar:  # noqa: N802 - Qt's name
        """The menu bar, under the quick access toolbar: Qt's own would
        replace the window's top rows with a new one."""
        return self._menu_bar

    def _keep_tabs_strip_last(self) -> None:
        """A restored arrangement may put the tab strip beside the ribbon
        (one saved before the strip existed): it goes back to a row of its
        own, the last at the top, above the panels."""
        self.removeToolBar(self.tabs_strip)
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.tabs_strip)
        self._show_tabs_strip()

    def _show_tabs_strip(self) -> None:
        """The tab strip shows while a drawing or the start page is open,
        and, once the window has started, with none too: its house opens the
        start page again."""
        self._start_page_place.setVisible(self.start_page is None)
        shows = self._started or self.tabs.count() > 0
        appears = shows and self.tabs_strip.isHidden()
        self.tabs_strip.setVisible(shows)
        if appears:
            # The drawings' tabs push the viewport down: a floating palette
            # placed over it moves down with it, not left over the tabs.
            layout = self.layout()
            if layout is not None:
                layout.activate()
            clear_of(self, self.tabs_strip, self.palette_docks().values())

    def _style_tabs(self) -> None:
        """The document tabs and their strip in the theme's colors."""
        self.tabs.set_theme(self.theme)
        for space in self.model_spaces.values():
            if space.layout_tabs is not None:
                space.layout_tabs.set_theme(self.theme)
        self.tabs_strip.setStyleSheet(strip_style(self.theme))
        dress(self.tabs_strip)
        icon = start_page_icon(self.theme)
        self.start_page_button.setIcon(icon)
        self._start_page_action.setIcon(icon)

    # The start page (ADR 0063)

    @property
    def shows_start_page_at_startup(self) -> bool:
        """STARTUP 0, the default: the start page at start-up."""
        value = None if self._settings is None else self._settings.value(STARTUP_SETTING, 0)
        return str(value) != "1"

    def start_up(self) -> None:
        """What the window opens on, once shown: the start page, or a new
        drawing with STARTUP 1 (ADR 0063 D1)."""
        self._started = True
        if self.shows_start_page_at_startup:
            self.show_start_page()
        else:
            self.command_actions.run("NEW")

    def show_start_page(self) -> None:
        """Opens the Start tab, first of the tabs, or brings it forward."""
        if self.start_page is None:
            saved = (
                None if self._settings is None else self._settings.value(START_PAGE_VIEW_SETTING)
            )
            view = next((v for v in START_PAGE_VIEWS if v == saved), START_PAGE_VIEWS[0])
            page = StartPage(
                self.recent_menu,
                self.theme,
                self.shows_start_page_at_startup,
                previews=self.previews,
                view=view,
            )
            page.open_files_requested.connect(lambda: self.command_actions.run("OPEN"))
            page.new_requested.connect(lambda: self.command_actions.run("NEW"))
            page.recent_requested.connect(self._open_recent)
            page.browse_requested.connect(self._browse_for)
            page.view_changed.connect(self._keep_start_page_view)
            page.show_at_startup_changed.connect(self._set_startup)
            self.start_page = page
            self.tabs.insertTab(0, page, tr("Start"))
        self._stack.setCurrentWidget(self.tabs)
        self._show_tabs_strip()
        if self.tabs.currentWidget() is self.start_page:
            self._on_tab_chosen(self.tabs.indexOf(self.start_page))
        else:
            self.tabs.setCurrentWidget(self.start_page)
        self.start_page.list.setFocus()

    def _show_start_page_command(self) -> bool:
        self.show_start_page()
        return True

    def close_start_page(self) -> None:
        """Closes the Start tab; File > Start Page opens it again."""
        page = self.start_page
        if page is None:
            return
        self.start_page = None
        self.full_window.leave()
        self.tabs.removeTab(self.tabs.indexOf(page))
        page.deleteLater()
        self._show_tabs_strip()
        if self.tabs.count() == 0:
            self._stack.setCurrentWidget(self._welcome)

    def _keep_start_page_view(self, view: str) -> None:
        if self._settings is not None:
            self._settings.setValue(START_PAGE_VIEW_SETTING, view)

    def _start_in_front(self, active: bool) -> None:
        """The menus and the quick access toolbar show the commands that
        need a drawing disabled while the start page is in front (D1), and
        as they were when it leaves."""
        if active:
            commands = self.command_actions
            needing = [a for n, a in commands.by_command.items() if n not in WITHOUT_DRAWING]
            self._held_actions = [
                a for a in (*needing, *commands.view_actions.values()) if a.isEnabled()
            ]
        for action in self._held_actions:
            action.setEnabled(not active)
        if not active:
            self._held_actions = []
        # Hiding what had the focus leaves it anywhere: the next key typed
        # must reach the drawing's command line, or the page's list.
        QTimer.singleShot(0, self, self._focus_shown)

    def _focus_shown(self) -> None:
        """The focus on the start page's list or the drawing, whichever tab
        is in front; left on the tab bar, where the arrows change tabs."""
        if self.tabs.bar.hasFocus():
            return
        if self.full_window.active:
            if self.start_page is not None and not self.start_page.isAncestorOf(
                QApplication.focusWidget() or self
            ):
                self.start_page.list.setFocus()
            return
        viewport = self._shown_viewport()
        if viewport is not None and not self.command_window.input.hasFocus():
            viewport.setFocus()

    def _set_startup(self, show: bool) -> None:
        if self._settings is not None:
            self._settings.setValue(STARTUP_SETTING, 0 if show else 1)

    def _before_tab_shown(self, index: int) -> None:
        """A drawing's tab chosen on the bar: the window comes back before
        its view shows."""
        if self.tabs.widget(index) is not self.start_page:
            self.full_window.leave()

    def _fill_window_if_start(self) -> None:
        """Another workspace shown while Start is in front: its arrangement
        hides again."""
        if self.start_page is not None and self.tabs.currentWidget() is self.start_page:
            self.full_window.enter()

    def _on_tab_chosen(self, index: int) -> None:
        space = self.tabs.widget(index)
        if space is not None and space is self.start_page:
            # The active drawing stays so (coming back refills no panel),
            # but the commands that need one stop while Start is in front
            # (D1): ``CommandContext.drawing_shown``. One running stops.
            # Not STARTPAGE, which is what brings Start here.
            if self.runner.active not in (None, "STARTPAGE") and self.runner.busy is None:
                self.runner.cancel()
            self.full_window.enter()
            self._update_title()
            return
        self.full_window.leave()
        self._update_title()
        if isinstance(space, ModelSpace) and space.document.is_open:
            self.session.activate(space.document)
            self._show_view(space.current)

    def _on_tab_close_requested(self, index: int) -> None:
        space = self.tabs.widget(index)
        if space is not None and space is self.start_page:
            self.close_start_page()
            return
        if isinstance(space, ModelSpace):
            self.session.activate(space.document)
            self.command_actions.run("CLOSE")

    def _show_modified(self, document: CadDocument) -> None:
        """Stars the drawing's tab and the title when a view or a visual
        style kept in it modified it (as AutoCAD); cheap when they show it
        already."""
        space = self.model_spaces.get(document.id)
        if space is None or not document.is_open:
            return
        if self.tabs.tabText(self.tabs.indexOf(space)).endswith("*") != document.is_modified:
            self._update_tab_titles()
            self._update_title()

    def _update_tab_titles(self, event: Event | None = None) -> None:
        for space in self.model_spaces.values():
            document = space.document
            if not document.is_open:
                continue
            index = self.tabs.indexOf(space)
            self.tabs.setTabText(index, document.name + ("*" if document.is_modified else ""))
            path = document.path
            self.tabs.setTabToolTip(index, str(path) if path is not None else document.name)

    def _on_work_started(self, event: WorkStarted) -> None:
        self.statusBar().showMessage(event.message)
        self._busy.show()
        for viewport in self._panes():
            viewport.show_prompt(None)  # answered: nothing is asked for now
        # The drawing may be locked by the background work (a save): the
        # panels wait until it is done instead of blocking the interface.
        for panel in self.panels.values():
            panel.setEnabled(False)
        self.auto_hide.set_enabled(False)

    def _on_work_finished(self, event: Event) -> None:
        self.statusBar().clearMessage()
        self._busy.hide()
        for panel in self.panels.values():
            panel.setEnabled(True)
        self.auto_hide.set_enabled(True)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt API)
        """Quitting: wait for background work, and ask about every drawing
        with unsaved changes (Save / Discard / Cancel)."""
        if self.runner.busy is not None:
            self.command_window.history.appendPlainText(
                tr("Please wait: {work}", work=self.runner.busy)
            )
            event.ignore()
            return
        self._finish_cells()
        for document in self.session.documents:
            if not document.is_modified:
                continue
            self.session.activate(document)
            answer = self.ui.ask_save_changes(document.name)
            if answer == "cancel":
                event.ignore()
                return
            if answer == "yes" and not self._save_on_quit(document):
                event.ignore()
                return
        # What a command shows goes before the drawing it is shown in.
        if self.runner.active is not None:
            self.runner.cancel()
        # Never the start page's state as the workspace's arrangement (D1).
        self.full_window.leave()
        self.workspaces.save_state()
        for worker in {self.worker, self.graphics_worker, self.preview_worker}:
            if isinstance(worker, QtWorker):
                worker.shutdown()
        # Quitting is no crash, whatever the graphics card had drawn.
        if self._sentinel is not None:
            self._sentinel.disarm()
        event.accept()

    def _save_on_quit(self, document: CadDocument) -> bool:
        """Saves ``document`` while quitting; False if the user cancelled.
        Replacing the damaged file it was recovered from is asked first."""
        path = document.path or self.ui.choose_save_path(document.name + DEFAULT_SAVE_EXTENSION)
        while path is not None:
            try:
                self.session.save(document, path)
            except OverwritesDamagedError:
                answer = self.ui.ask_overwrite_damaged(path.name)
                if answer == "overwrite":
                    document.allow_overwriting_damaged()
                elif answer == "save_as":
                    path = self.ui.choose_save_path(path.name)
                else:
                    return False
            except LossyConversionError as error:
                if set(error.loss_kinds) <= set(document.accepted_losses):
                    # Refused although accepted: report it, never ask in circles.
                    self.command_window.history.appendPlainText(
                        tr("Error: {message}", message=str(error))
                    )
                    return False
                if not self.ui.ask_accept_losses(path.name, error.losses):
                    return False
                document.accept_losses(error.loss_kinds)
            except CadError as error:
                # Not saved (a failed check, a full disk…): stay open.
                self.command_window.history.appendPlainText(
                    tr("Error: {message}", message=str(error))
                )
                return False
            else:
                return True
        return False

    def _on_document_changed(self, event: DocumentChanged) -> None:
        for viewport in self._panes(event.document_id):
            viewport.apply(event.changes)
        self._refresh_grips()
        editing = self.hatch_tools.making
        if editing is not None and editing.editing and editing.document.id == event.document_id:
            editing.again()

    def _on_command_prompt(self, event: CommandPrompt) -> None:
        """A point prompt lets the active drawing's current viewport pick
        the point; another made current takes the prompt over (ADR 0052 D4)."""
        self._prompt = event
        for viewport in self._panes():
            viewport.cells.leave()
        active = self.session.active
        current = self.viewports.get(active.id) if active is not None else None
        for viewport in self._panes():
            here = viewport is current
            viewport.show_prompt(PromptTip(event.tip, bool(event.options)) if here else None)
            if event.point and here:
                viewport.ask_point(
                    event.base,
                    event.drag,
                    polygon=event.polygon,
                    spatial=event.spatial,
                    outline=event.outline,
                    measures=event.measures,
                    angle_turn=event.angle_turn,
                )
            elif event.entity and here:
                viewport.ask_entity(multiple=event.multiple)
            elif event.select and here:
                viewport.ask_selection(remove=event.remove)
            else:
                viewport.end_point()

    def _open_prompt_options(self, at: QPoint) -> None:
        """The Down arrow at the prompt beside the cursor: its options as a
        menu, the default's (or the first) current; one chosen answers as
        if its key had been typed (ADR 0062 delivery 3)."""
        prompt = self._prompt
        if prompt is None or not prompt.options:
            return
        menu = QMenu(self)
        menu.setObjectName("prompt_options")

        def answer(key: str) -> None:
            if self._prompt is prompt:  # still asked
                self.command_window.submit(key)

        for key, shown in prompt.options:
            action = menu.addAction(shown.replace("&", "&&"))
            action.setData(key)
            action.triggered.connect(partial(answer, key))
            if menu.activeAction() is None or key.upper() == prompt.default.upper():
                menu.setActiveAction(action)
        menu.aboutToHide.connect(menu.deleteLater)
        #: The prompt's options open now, if any.
        self.prompt_menu = menu
        menu.popup(at)

    def _cycle_snap(self, step: int) -> bool:
        """Tab on the command line: the next snap under the cursor in the
        active drawing, as Tab over the drawing steps to it."""
        active = self.session.active
        viewport = self.viewports.get(active.id) if active is not None else None
        return viewport is not None and viewport.cycle_snap(step)

    def _end_point_prompts(self, event: Event) -> None:
        """The command ended: no point is asked for, and what object snap
        tracking acquired is let go."""
        self._prompt = None
        for viewport in self._panes():
            viewport.show_prompt(None)
            viewport.end_point()
            viewport.clear_tracking()

    def _on_selection_changed(self, event: SelectionChanged) -> None:
        for viewport in self._panes(event.document_id):
            if event.entity_ids:
                viewport.cells.leave()
            viewport.show_selection(event.entity_ids)
        self._refresh_grips()
        self._show_hatch_editor()

    def _edit_grip(self, grip: CadGrip) -> None:
        """A click on a grip: it turns hot and its edit starts (ADR 0016 D7)."""
        if self.runner.active is not None:
            return
        if grip.kind == "VP" and grip.vertex_index is None:
            self._open_scales()  # the triangle under a viewport's middle
            return
        self._hot_grip = grip
        self.runner.start(grip_edit(grip))

    def _fit_grip(self, grip: CadGrip) -> None:
        """A double click on a table's grip: its column as wide as its texts,
        or its row as high; the corner's, all of them (ADR 0069 D5)."""
        document = self.session.active
        if document is None or grip.vertex_index is None:
            return
        self.runner.cancel()
        layout = document.table_grid(grip.entity_id)
        rows, columns = len(layout.rows) - 1, len(layout.columns) - 1
        index = grip.vertex_index
        across, up = index < columns, columns <= index < columns + rows
        box = (
            (0, index, rows - 1, index)
            if across
            else (index - columns, 0, index - columns, columns - 1)
            if up
            else (0, 0, rows - 1, columns - 1)
        )
        reason = self._edit_table(
            document,
            lambda d: d.fit_table(grip.entity_id, box, columns=not up, rows=not across),
        )
        if reason is not None:
            self.runner.context.message(refusal(reason))

    def _end_grip_edit(self, event: Event | None = None) -> None:
        self._hot_grip = None
        self._refresh_grips()

    def _refresh_grips(self, event: Event | None = None) -> None:
        """Every viewport shows its selection's grips while no command runs
        but a grip edit."""
        idle = self.runner.active in (None, "GRIP")
        for document in self.session.documents:
            if document.id not in self.model_spaces or not document.is_open:
                continue
            grips = tuple(shown_grips(self.session, document)) if idle else ()
            elsewhere = places_elsewhere(self.session, document) if idle else None
            for viewport in self._panes(document.id):
                viewport.show_grips(grips, self._hot_grip if idle else None)
                viewport.show_other_places(elsewhere)

    def _show_coordinates(self, x: float, y: float) -> None:
        """The cursor's coordinates, in the drawing's units with its
        precision, as AutoCAD's status bar shows them (ADR 0053 D4)."""
        document = self.session.active
        units = document.units if document is not None else CadUnits()
        self._coordinates.setText(f"{units.length_text(x)}, {units.length_text(y)}")

    def _show_view(self, viewport: Viewport) -> None:
        """Outside the plan the status bar says what waits for it, beside
        the cursor's coordinates (ADR 0030 D4)."""
        if viewport is not self._shown_viewport():
            return
        self._coordinates.clear()
        if viewport.in_plan:
            self._view_notice.clear()
        else:
            title = view_title(viewport.view_name)
            self._view_notice.setText(tr("{view}: snaps, ORTHO and grips in plan only", view=title))

    def _shown_viewport(self) -> Viewport | None:
        """The current viewport of the drawing whose tab is shown."""
        space = self.tabs.currentWidget()
        return space.current if isinstance(space, ModelSpace) else None

    def _update_title(self, event: Event | None = None) -> None:
        """``name* — App``: the active drawing, starred while modified."""
        document = self.session.active
        if self.full_window.active:
            self.setWindowTitle(f"{tr('Start')} — {APP_NAME}")
            return
        if document is None or not document.is_open:
            self.setWindowTitle(APP_NAME)
            return
        star = "*" if document.is_modified else ""
        self.setWindowTitle(f"{document.name}{star} — {APP_NAME}")

    def about_text(self) -> str:
        """Rich text for Help > About, credits taken from AUTHORS."""
        # Read here, not at start-up: only this box needs it.
        from platform import python_version

        from arqstudiocad.credits import load_credits

        parts = [
            f"<h3>{APP_NAME} {escape(_core.__version__)}</h3>",
            f"<p>{escape(tr('Open-source CAD for architecture and engineering.'))}</p>",
            "<p>"
            + escape(
                tr(
                    "CAD core {core} · Qt {qt} · Python {python}",
                    core=_core.__version__,
                    qt=qVersion(),
                    python=python_version(),
                )
            )
            + "</p>",
            f"<p>{escape(tr('License: GPL-3.0-or-later'))}</p>",
        ]
        credits = load_credits()
        if credits is None:
            parts.append(f"<p>{escape(tr('Credits file not found.'))}</p>")
        else:
            for heading, people in (
                (tr("Maintainers"), credits.maintainers),
                (tr("Contributors"), credits.contributors),
            ):
                if people:
                    items = "".join(f"<li>{escape(person)}</li>" for person in people)
                    parts.append(f"<h4>{escape(heading)}</h4><ul>{items}</ul>")
        return "".join(parts)

    def show_about(self) -> None:
        QMessageBox.about(self, tr("About {app}"), self.about_text())
