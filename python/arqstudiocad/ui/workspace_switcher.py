"""Shows a discipline in a layout and switches between workspaces (ADR 0015).

Each discipline's toolbars and ribbon are built once, from its data, when it
is first shown. Switching saves the window's dock and toolbar state for the
workspace being left and restores the one of the workspace entered, so each
keeps its own arrangement. The current discipline and layout are remembered.
"Reset layout" puts panels and toolbars back where they start.
"""

import json
from collections.abc import Callable, Container, Mapping
from dataclasses import dataclass, field

from PySide6.QtCore import QByteArray, QSettings, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMainWindow, QMenu, QToolBar, QToolButton

from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_icons import SMALL_ICON
from arqstudiocad.ui.help_popup import explain_action
from arqstudiocad.ui.interface_font import section
from arqstudiocad.ui.ribbon import (
    CommandDragged,
    ControlFactory,
    PanelFactory,
    Ribbon,
    RibbonMemory,
)
from arqstudiocad.workspaces import (
    LAYOUTS,
    Arrangement,
    Discipline,
    Layout,
    Title,
    ToolbarItems,
    WorkspaceRegistry,
    default_toolbars,
    kept_items,
    layout_title,
)

DISCIPLINE_SETTING = "workspace/discipline"


def state_setting(discipline: str, layout: Layout) -> str:
    return f"workspace/{discipline}/{layout}/state"


def budget_moved_setting(discipline: str, layout: Layout) -> str:
    """Whether this workspace's saved arrangement has had its Budget panel
    moved to the palettes (maintainer, 2026-11-19), which happens once."""
    return f"workspace/{discipline}/{layout}/budget_in_palettes"


def as_layout(value: object) -> Layout | None:
    """A layout read back from the settings; None if it is not one."""
    return next((layout for layout in LAYOUTS if layout == value), None)


def layout_setting(discipline: str) -> str:
    """The layout last used for ``discipline``."""
    return f"workspace/{discipline}/layout"


def tab_order_setting(discipline: str) -> str:
    """The user's order of ``discipline``'s ribbon tabs, names separated by
    commas (RIBBONTABS, maintainer 2026-12-07); none: the default order."""
    return f"workspace/{discipline}/ribbon_tabs"


def tab_arrangement_setting(discipline: str, tab: str) -> str:
    """The user's placing of the buttons of ``discipline``'s ribbon tab
    ``tab`` (Interface Settings, ADR 0055 D3), as JSON: a list of each
    group's name and its buttons; none: the discipline's own."""
    return f"workspace/{discipline}/ribbon_tab/{tab}"


def ribbon_memory_setting(discipline: str) -> str:
    """What ``discipline``'s ribbon buttons that remember last showed (ADR
    0061 D1), as JSON: each list's key and its item; none: their own."""
    return f"workspace/{discipline}/ribbon_remembered"


def read_remembered(value: object) -> dict[str, str]:
    """What the buttons remember, read back from the settings; nothing if
    it is not a JSON object of texts."""
    if not isinstance(value, str):
        return {}
    try:
        data = json.loads(value)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


def toolbar_setting(discipline: str, toolbar: str) -> str:
    """The user's buttons of ``discipline``'s toolbar ``toolbar`` (the quick
    access toolbar's included; Interface Settings, ADR 0055 D5), as JSON: a
    list of command names, null a separator; none: the toolbar's own."""
    return f"workspace/{discipline}/toolbar/{toolbar}"


def read_toolbar(value: object, known: Container[str]) -> ToolbarItems | None:
    """A toolbar's buttons read back from the settings, each ``known``
    command once; None if it is not a list."""
    if not isinstance(value, str):
        return None
    try:
        data = json.loads(value)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return kept_items(data, known)


def read_arrangement(value: object) -> Arrangement | None:
    """An arrangement read back from the settings; None if it is not one."""
    if not isinstance(value, str):
        return None
    try:
        data = json.loads(value)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    groups = []
    for entry in data:
        if (
            not isinstance(entry, list)
            or len(entry) != 2
            or not isinstance(entry[0], str)
            or not isinstance(entry[1], list)
            or not all(isinstance(name, str) for name in entry[1])
        ):
            return None
        groups.append((entry[0], tuple(entry[1])))
    return tuple(groups)


@dataclass
class DisciplineWidgets:
    """What the window shows for one discipline."""

    toolbars: list[QToolBar] = field(default_factory=list)
    ribbon_bar: QToolBar | None = None
    ribbon: Ribbon | None = None


class WorkspaceSwitcher:
    """The workspace of ``window``, and the menu to choose it."""

    def __init__(
        self,
        window: QMainWindow,
        actions: Mapping[str, QAction],
        registry: WorkspaceRegistry,
        settings: QSettings | None = None,
        above: QToolBar | None = None,
        controls: Mapping[str, ControlFactory] | None = None,
        panels: Mapping[str, PanelFactory] | None = None,
        dragged: CommandDragged | None = None,
        tools: Mapping[str, QAction] | None = None,
    ) -> None:
        """``above``: a top toolbar the workspace's toolbars and ribbon stay
        above (the drawings' tab strip), each new one on the row before it.
        ``controls``: what builds the ribbons' controls (ADR 0049 D6);
        ``panels``: their panels (ADR 0052 D5); ``dragged``: a ribbon's
        command button dragged out (ADR 0058 D14).
        ``tools``: what the ribbons show that is no command and no toolbar
        takes: the tools of the Table Editor tab."""
        if len(registry) == 0:
            raise ValueError("no discipline to show")
        self._window = window
        self._actions = actions
        self._tools = dict(tools or {})
        self._registry = registry
        self._settings = settings
        self._above = above
        self._controls = controls
        self._panels = panels
        self._dragged = dragged
        self._built: dict[str, DisciplineWidgets] = {}
        #: The panels as the window placed them, before any workspace.
        self._default_state = window.saveState()
        #: Called after an arrangement is restored, and before a reset.
        self.after_restore: list[Callable[[], None]] = []
        self.before_reset: list[Callable[[], None]] = []
        #: Called before another workspace or layout is shown, before the
        #: current arrangement is saved (the start page gives it back).
        self.before_show: list[Callable[[], None]] = []
        #: Called with the layout once a workspace is shown or reset: what
        #: the window shows only in one layout follows it (the quick access
        #: toolbar, the hidden menu bar; ADR 0049 D3, D5).
        self.layout_shown: list[Callable[[Layout], None]] = []
        #: Called when the user gives a toolbar other buttons.
        self.toolbars_changed: list[Callable[[], None]] = []
        self.discipline: Discipline | None = None
        self.layout: Layout | None = None
        #: The context of the ribbons' contextual tabs (see ``set_context``).
        self.context: str | None = None
        self.context_name: Title | None = None

        self.menu = QMenu(window)
        self._discipline_group = QActionGroup(window)
        self.discipline_actions: dict[str, QAction] = {}
        for discipline in registry:
            action = self.menu.addAction("")
            action.setCheckable(True)
            action.triggered.connect(
                lambda _checked=False, name=discipline.name: self.show(name, None)
            )
            self._discipline_group.addAction(action)
            self.discipline_actions[discipline.name] = action
        self.menu.addSeparator()
        self._layout_group = QActionGroup(window)
        self.layout_actions: dict[Layout, QAction] = {}
        for layout in LAYOUTS:
            action = self.menu.addAction("")
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, chosen=layout: self.show(None, chosen))
            self._layout_group.addAction(action)
            self.layout_actions[layout] = action
        self.menu.addSeparator()
        self.reset_action = self.menu.addAction("")
        self.reset_action.triggered.connect(self.reset)

        #: The status-bar button that opens the same menu (AutoCAD's gear).
        self.button = QToolButton()
        self.button.setObjectName("workspace_button")
        self.button.setMenu(self.menu)
        self.button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.button.setAutoRaise(True)

    def set_context(self, context: str | None, named: Title | None = None) -> None:
        """Every ribbon shows the contextual tabs of ``context`` (e.g.
        ``"block_editor"``), none for ``None``; ``named`` so when they have
        another name now."""
        self.context, self.context_name = context, named
        for built in self._built.values():
            if built.ribbon is not None:
                built.ribbon.set_context(context, named)

    def show_remembered(self) -> None:
        """The workspace used last time, each discipline in the layout it
        last had; the first discipline in a ribbon otherwise."""
        discipline = self._setting(DISCIPLINE_SETTING)
        self.show(discipline if isinstance(discipline, str) else None, None)

    def show(self, discipline: str | None, layout: Layout | None) -> None:
        """Shows ``discipline`` in ``layout``. None, or a name that is not
        registered, keeps the current discipline (or the first). Without a
        layout, or with one the discipline lacks, it gets the layout it last
        had, else the current one, else its default."""
        chosen = self._registry.get(discipline) if discipline is not None else None
        chosen = chosen or self.discipline or next(iter(self._registry))
        remembered = as_layout(self._setting(layout_setting(chosen.name)))
        new_layout = next(
            (c for c in (layout, remembered, self.layout) if c in chosen.layouts),
            chosen.layouts[0],
        )
        if chosen == self.discipline and new_layout == self.layout:
            return
        for hook in self.before_show:
            hook()
        self.save_state()
        widgets = self._widgets(chosen)
        for name, built in self._built.items():
            here = name == chosen.name
            for toolbar in built.toolbars:
                toolbar.setVisible(here and new_layout == "classic")
            if built.ribbon_bar is not None:
                built.ribbon_bar.setVisible(here and new_layout == "ribbon")
        self.discipline, self.layout = chosen, new_layout
        saved = self._setting(state_setting(chosen.name, new_layout))
        if isinstance(saved, QByteArray):
            self._window.restoreState(saved)
            for hook in self.after_restore:
                hook()
        if widgets.ribbon_bar is not None:
            # The ribbon is the layout itself: it cannot be closed.
            widgets.ribbon_bar.setVisible(new_layout == "ribbon")
        if self._settings is not None:
            self._settings.setValue(DISCIPLINE_SETTING, chosen.name)
            self._settings.setValue(layout_setting(chosen.name), new_layout)
        self.discipline_actions[chosen.name].setChecked(True)
        for each, action in self.layout_actions.items():
            action.setEnabled(each in chosen.layouts)
        self.layout_actions[new_layout].setChecked(True)
        self._update_button()
        for follow in self.layout_shown:
            follow(new_layout)

    def reset(self) -> None:
        """Puts the panels back where the window first placed them and the
        current workspace's toolbars back at the top, docked."""
        for hook in self.before_reset:
            hook()
        self._window.restoreState(self._default_state)
        for hook in self.after_restore:
            hook()
        if self.discipline is not None:
            built = self._widgets(self.discipline)
            for toolbar in built.toolbars:
                self._place(toolbar)
                toolbar.setVisible(self.layout == "classic")
            if built.ribbon_bar is not None:
                built.ribbon_bar.setVisible(self.layout == "ribbon")
        if self.layout is not None:
            for follow in self.layout_shown:
                follow(self.layout)
        self.save_state()

    def remember_default(self) -> None:
        """The window's arrangement now is the one ``reset`` puts back."""
        self._default_state = self._window.saveState()

    def save_state(self) -> None:
        """Remembers the window's arrangement for the current workspace."""
        if self._settings is not None and self.discipline is not None and self.layout:
            key = state_setting(self.discipline.name, self.layout)
            self._settings.setValue(key, self._window.saveState())

    def tab_order(self, discipline: str) -> tuple[str, ...]:
        """The user's order of ``discipline``'s ribbon tabs; empty for the
        default one."""
        value = self._setting(tab_order_setting(discipline))
        if not isinstance(value, str):
            return ()
        return tuple(name for name in value.split(",") if name)

    def set_tab_order(self, discipline: str, names: tuple[str, ...]) -> None:
        """Orders ``discipline``'s ribbon tabs as ``names`` and remembers
        it; empty: back to the default order."""
        if self._settings is not None:
            if names:
                self._settings.setValue(tab_order_setting(discipline), ",".join(names))
            else:
                self._settings.remove(tab_order_setting(discipline))
        built = self._built.get(discipline)
        if built is not None and built.ribbon is not None:
            built.ribbon.set_order(names)

    def tab_arrangement(self, discipline: str, tab: str) -> Arrangement | None:
        """The user's placing of the buttons of ``discipline``'s ribbon tab
        ``tab``; None for the discipline's own."""
        return read_arrangement(self._setting(tab_arrangement_setting(discipline, tab)))

    def set_tab_arrangement(
        self, discipline: str, tab: str, arrangement: Arrangement | None
    ) -> None:
        """Places the buttons of ``discipline``'s ribbon tab ``tab`` as
        ``arrangement`` and remembers it; None: back to the discipline's."""
        if self._settings is not None:
            key = tab_arrangement_setting(discipline, tab)
            if arrangement is None:
                self._settings.remove(key)
            else:
                self._settings.setValue(key, json.dumps([[g, list(n)] for g, n in arrangement]))
        built = self._built.get(discipline)
        if built is not None and built.ribbon is not None:
            built.ribbon.set_arrangement(tab, arrangement)

    def toolbar_items(self, discipline: str, toolbar: str) -> ToolbarItems | None:
        """The user's buttons of ``discipline``'s toolbar ``toolbar``; None
        for the toolbar's own."""
        return read_toolbar(self._setting(toolbar_setting(discipline, toolbar)), self._actions)

    def shown_items(self, discipline: Discipline, toolbar: str) -> ToolbarItems:
        """The buttons ``discipline``'s toolbar ``toolbar`` shows: the
        user's, else its own."""
        mine = self.toolbar_items(discipline.name, toolbar)
        return mine if mine is not None else default_toolbars(discipline).get(toolbar, ())

    def set_toolbar_items(self, discipline: str, toolbar: str, items: ToolbarItems | None) -> None:
        """Gives ``discipline``'s toolbar ``toolbar`` the buttons ``items``
        and remembers them; None: back to its own. A Classic toolbar is
        rebuilt at once; the quick access toolbar is the window's, which
        follows ``toolbars_changed``."""
        if self._settings is not None:
            key = toolbar_setting(discipline, toolbar)
            if items is None:
                self._settings.remove(key)
            else:
                self._settings.setValue(key, json.dumps(list(items)))
        shown = self._registry.get(discipline)
        built = self._built.get(discipline)
        if shown is not None and built is not None:
            for widget, data in zip(built.toolbars, shown.toolbars, strict=True):
                if data.name == toolbar:
                    self._fill(widget, self.shown_items(shown, toolbar))
        for follow in self.toolbars_changed:
            follow()

    def _fill(self, toolbar: QToolBar, items: ToolbarItems) -> None:
        toolbar.clear()
        for name in items:
            if name is None:
                toolbar.addSeparator()
            elif name in self._actions:
                action = self._actions[name]
                toolbar.addAction(action)
                explain_action(toolbar.widgetForAction(action), action)

    def widgets(self, discipline: str) -> DisciplineWidgets | None:
        """What was built for ``discipline``, if it has been shown."""
        return self._built.get(discipline)

    def retranslate(self) -> None:
        self.menu.setTitle(tr("&Workspace"))
        self.reset_action.setText(tr("&Reset layout"))
        for discipline in self._registry:
            self.discipline_actions[discipline.name].setText(discipline.title())
        for layout, action in self.layout_actions.items():
            action.setText(layout_title(layout))
        for name, built in self._built.items():
            shown = self._registry.get(name)
            if shown is None:
                continue
            for toolbar, data in zip(built.toolbars, shown.toolbars, strict=True):
                toolbar.setWindowTitle(data.title())
            if built.ribbon is not None and built.ribbon_bar is not None:
                built.ribbon.retranslate()
                built.ribbon_bar.setWindowTitle(tr("Ribbon"))
        self._update_button()

    def _widgets(self, discipline: Discipline) -> DisciplineWidgets:
        built = self._built.get(discipline.name)
        if built is not None:
            return built
        built = DisciplineWidgets()
        for data in discipline.toolbars:
            toolbar = QToolBar(self._window)
            toolbar.setObjectName(f"toolbar_{discipline.name}_{data.name}")
            section(toolbar, "ribbon")
            # AutoCAD's classic toolbars: small icons (maintainer, 2026-12-07).
            toolbar.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
            self._fill(toolbar, self.shown_items(discipline, data.name))
            toolbar.hide()
            self._place(toolbar)
            built.toolbars.append(toolbar)
        if discipline.ribbon:
            built.ribbon = Ribbon(
                discipline,
                {**self._actions, **self._tools},
                order=self.tab_order(discipline.name),
                controls=self._controls,
                panels=self._panels,
                dragged=self._dragged,
                memory=self._ribbon_memory(discipline.name),
                arrangements={
                    tab.name: arranged
                    for tab in discipline.ribbon
                    if (arranged := self.tab_arrangement(discipline.name, tab.name)) is not None
                },
            )
            built.ribbon.set_context(self.context, self.context_name)
            bar = QToolBar(self._window)
            bar.setObjectName(f"ribbon_bar_{discipline.name}")
            bar.setMovable(False)
            bar.setFloatable(False)
            bar.toggleViewAction().setVisible(False)
            bar.addWidget(built.ribbon)
            bar.hide()
            self._place(bar)
            built.ribbon_bar = bar
        self._built[discipline.name] = built
        self.retranslate()
        return built

    def ribbon_bar(self) -> QToolBar | None:
        """The current discipline's ribbon row, if it has one built."""
        built = self._built.get(self.discipline.name) if self.discipline is not None else None
        return built.ribbon_bar if built is not None else None

    def _place(self, toolbar: QToolBar) -> None:
        """Docks ``toolbar`` at the top, on the row just above ``above``."""
        if self._above is None:
            self._window.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)
            return
        self._window.removeToolBarBreak(self._above)
        self._window.insertToolBar(self._above, toolbar)
        self._window.insertToolBarBreak(self._above)

    def _update_button(self) -> None:
        if self.discipline is not None and self.layout is not None:
            self.button.setText(f"{self.discipline.title()} · {layout_title(self.layout)}")
            self.button.setToolTip(tr("Workspace"))

    def _ribbon_memory(self, discipline: str) -> RibbonMemory:
        """What ``discipline``'s split buttons remember, kept in the
        settings between sessions (ADR 0061 D1)."""
        key = ribbon_memory_setting(discipline)
        settings = self._settings

        def store(remembered: dict[str, str]) -> None:
            if settings is not None:
                settings.setValue(key, json.dumps(remembered, sort_keys=True))

        return RibbonMemory(read_remembered(self._setting(key)), store)

    def _setting(self, key: str) -> object:
        return None if self._settings is None else self._settings.value(key)
