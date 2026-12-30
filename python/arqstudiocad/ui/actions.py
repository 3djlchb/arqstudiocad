"""One QAction per command (ADR 0013, D5.1).

Menus, toolbars and the ribbon all show these same actions, so a command is
written once and appears in every workspace. Triggering one starts its
command, cancelling any command already running, as AutoCAD's menus do.
"""

from collections.abc import Callable

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenu, QWidget

from arqstudiocad.commands import CommandRunner
from arqstudiocad.commands.views import VIEWS, view_titles
from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_help import set_help_key
from arqstudiocad.ui.command_icons import command_icon, view_icon
from arqstudiocad.ui.theme import Theme
from arqstudiocad.workspaces import command_of

#: Commands with an action, and their standard shortcuts.
SHORTCUTS: dict[str, QKeySequence | QKeySequence.StandardKey | None] = {
    "NEW": QKeySequence.StandardKey.New,
    "OPEN": QKeySequence.StandardKey.Open,
    "SAVE": QKeySequence.StandardKey.Save,
    "SAVEAS": QKeySequence.StandardKey.SaveAs,
    "CLOSE": QKeySequence.StandardKey.Close,
    "PLOT": QKeySequence.StandardKey.Print,
    "PREVIEW": None,
    "PUBLISH": None,
    "UNDO": QKeySequence.StandardKey.Undo,
    "REDO": QKeySequence.StandardKey.Redo,
    "ZOOM": None,
    "PAN": None,
    "3DORBIT": None,
    "LAYER": None,
    "LAYOFF": None,
    "LAYISO": None,
    "LAYUNISO": None,
    "LAYFRZ": None,
    "LAYLCK": None,
    "LAYULK": None,
    "LAYMCUR": None,
    "LAYMCH": None,
    "LAYCUR": None,
    "LAYON": None,
    "LAYTHW": None,
    "BLOCKSPALETTE": QKeySequence("Ctrl+3"),
    "PROPERTIES": QKeySequence("Ctrl+1"),
    "BUDGET": None,
    "PALETTES": None,
    "OPTIONS": None,
    "DSETTINGS": None,
    "RIBBONTABS": None,
    "CUI": None,
    "ALIASEDIT": None,
    "TOOLBAR": None,
    "LINETYPE": None,
    "STYLE": None,
    "DIMSTYLE": None,
    "TABLESTYLE": None,
    "HATCHPATTERNS": None,
    "RENAME": None,
    "PURGE": None,
    "UNITS": None,
    "SCALELISTEDIT": None,
    "OBJECTSCALE": None,
    "AIOBJECTSCALEADD": None,
    "AIOBJECTSCALEREMOVE": None,
    "ANNORESET": None,
    "DISTANCE": None,
    "IDPOINT": None,
    "-VPORTS": None,
    "LAYOUTNEW": None,
    "PAGESETUP": None,
    "ASPLOTTED": None,
    "STYLESMANAGER": None,
    "MVIEW": None,
    "VPSCALE": None,
    "VPMAX": None,
    "VPMIN": None,
    "LINE": None,
    "PLINE": None,
    "RECTANG": None,
    "CIRCLE": None,
    "ARC": None,
    "ELLIPSE": None,
    "SPLINE": None,
    "POINT": None,
    "MULTIPLE": None,
    "PTYPE": None,
    "DIVIDE": None,
    "MEASURE": None,
    "HATCH": None,
    "GRADIENT": None,
    "BOUNDARY": None,
    "REGION": None,
    "TABLE": None,
    "TEXT": None,
    "MTEXT": None,
    "DIMLINEAR": None,
    "DIMALIGNED": None,
    "DIMRADIUS": None,
    "DIMDIAMETER": None,
    "DIMANGULAR": None,
    "DIMBASELINE": None,
    "DIMCONTINUE": None,
    "DIMCENTER": None,
    "INSERT": None,
    "BLOCK": None,
    "BEDIT": None,
    "BSAVE": None,
    "BCLOSE": None,
    "ERASE": QKeySequence.StandardKey.Delete,
    "MOVE": None,
    "STRETCH": None,
    "COPY": None,
    "ROTATE": None,
    "SCALE": None,
    "MIRROR": None,
    "OFFSET": None,
    "TRIM": None,
    "BREAK": None,
    "JOIN": None,
    "MATCHPROP": None,
    "ARRAYRECT": None,
    "ARRAYPOLAR": None,
    "ARRAYPATH": None,
    "EXTEND": None,
    "FILLET": None,
    "CHAMFER": None,
    "EXPLODE": None,
    "BOX": None,
    "WEDGE": None,
    "CYLINDER": None,
    "CONE": None,
    "SPHERE": None,
    "TORUS": None,
    "EXTRUDE": None,
    "REVOLVE": None,
    "UNION": None,
    "SUBTRACT": None,
    "INTERSECT": None,
    "MASSPROP": None,
    "-VIEW": None,
}


def labels() -> dict[str, str]:
    """Each action's text in the interface language. Written as literal
    tr() calls so the translation test sees every one."""
    return {
        "NEW": tr("&New"),
        "OPEN": tr("&Open…"),
        "SAVE": tr("&Save"),
        "SAVEAS": tr("Save &As…"),
        "CLOSE": tr("&Close"),
        "PLOT": tr("&Plot…"),
        "PREVIEW": tr("Plot Pre&view"),
        "PUBLISH": tr("Plot Several S&heets…"),
        "UNDO": tr("&Undo"),
        "REDO": tr("&Redo"),
        "ZOOM": tr("&Zoom"),
        "PAN": tr("&Pan"),
        "3DORBIT": tr("&Orbit"),
        "LAYER": tr("&Layers…"),
        "LAYOFF": tr("Layer &Off"),
        "LAYISO": tr("Layer &Isolate"),
        "LAYUNISO": tr("Layer &Unisolate"),
        "LAYFRZ": tr("Layer &Freeze"),
        "LAYLCK": tr("Layer &Lock"),
        "LAYULK": tr("Layer U&nlock"),
        "LAYMCUR": tr("Make Object's Layer &Current"),
        "LAYMCH": tr("Layer &Match"),
        "LAYCUR": tr("Change to Cu&rrent Layer"),
        "LAYON": tr("&Turn All Layers On"),
        "LAYTHW": tr("T&haw All Layers"),
        "BLOCKSPALETTE": tr("&Blocks"),
        "PROPERTIES": tr("&Properties"),
        "BUDGET": tr("B&udget"),
        "PALETTES": tr("Active Pa&lettes"),
        "OPTIONS": tr("&Options…"),
        "DSETTINGS": tr("&Drafting Settings…"),
        "RIBBONTABS": tr("Ribbon &Tab Order…"),
        "CUI": tr("&Interface Settings…"),
        "ALIASEDIT": tr("Edit &Aliases…"),
        "TOOLBAR": tr("&Toolbars…"),
        "LINETYPE": tr("Line&type…"),
        "STYLE": tr("Te&xt Styles…"),
        "DIMSTYLE": tr("&Dimension Style…"),
        "TABLESTYLE": tr("Ta&ble Style…"),
        "HATCHPATTERNS": tr("&Hatch Manager…"),
        "RENAME": tr("&Rename…"),
        "PURGE": tr("&Purge…"),
        "UNITS": tr("&Units…"),
        "SCALELISTEDIT": tr("Scal&e List…"),
        "OBJECTSCALE": tr("Object &Scales…"),
        "AIOBJECTSCALEADD": tr("&Add Current Scale"),
        "AIOBJECTSCALEREMOVE": tr("&Remove Current Scale"),
        "ANNORESET": tr("Synchronize &Positions"),
        "DISTANCE": tr("&Distance"),
        "IDPOINT": tr("&ID Point"),
        "-VPORTS": tr("&Viewports"),
        "LAYOUTNEW": tr("&New Layout"),
        "PAGESETUP": tr("&Page Setup…"),
        "ASPLOTTED": tr("&As Plotted"),
        "STYLESMANAGER": tr("Plot &Styles"),
        "MVIEW": tr("&Rectangular Viewport"),
        "VPSCALE": tr("&Scale of a Viewport…"),
        "VPMAX": tr("Ma&ximize Viewport"),
        "VPMIN": tr("Res&tore Viewport"),
        "LINE": tr("&Line"),
        "PLINE": tr("&Polyline"),
        "RECTANG": tr("&Rectangle"),
        "CIRCLE": tr("&Circle"),
        "ARC": tr("&Arc"),
        "ELLIPSE": tr("&Ellipse"),
        "SPLINE": tr("&Spline"),
        "POINT": tr("&Single Point"),
        "MULTIPLE": tr("&Multiple"),
        "PTYPE": tr("P&oint Style…"),
        "DIVIDE": tr("&Divide"),
        "MEASURE": tr("M&easure"),
        "HATCH": tr("&Hatch"),
        "GRADIENT": tr("&Gradient"),
        "BOUNDARY": tr("Boun&dary…"),
        "REGION": tr("Re&gion"),
        "TABLE": tr("Ta&ble…"),
        "TEXT": tr("&Single Line Text"),
        "MTEXT": tr("&Multiline Text"),
        "DIMLINEAR": tr("&Linear"),
        "DIMALIGNED": tr("&Aligned"),
        "DIMRADIUS": tr("&Radius"),
        "DIMDIAMETER": tr("&Diameter"),
        "DIMANGULAR": tr("A&ngular"),
        "DIMBASELINE": tr("&Baseline"),
        "DIMCONTINUE": tr("C&ontinue"),
        "DIMCENTER": tr("Center &Mark"),
        "INSERT": tr("&Insert Block…"),
        "BLOCK": tr("Create &Block…"),
        "BEDIT": tr("&Edit Block…"),
        "BSAVE": tr("&Save Block"),
        "BCLOSE": tr("C&lose Block Editor"),
        "ERASE": tr("&Erase"),
        "MOVE": tr("&Move"),
        "STRETCH": tr("Stretc&h"),
        "COPY": tr("C&opy"),
        "ROTATE": tr("&Rotate"),
        "SCALE": tr("&Scale"),
        "MIRROR": tr("M&irror"),
        "OFFSET": tr("&Offset"),
        "TRIM": tr("&Trim"),
        "BREAK": tr("&Break"),
        "JOIN": tr("&Join"),
        "MATCHPROP": tr("&Match Properties"),
        "ARRAYRECT": tr("Rectangular &array"),
        "ARRAYPOLAR": tr("&Polar array"),
        "ARRAYPATH": tr("Path &array"),
        "EXTEND": tr("E&xtend"),
        "FILLET": tr("&Fillet"),
        "CHAMFER": tr("C&hamfer"),
        "EXPLODE": tr("E&xplode"),
        "BOX": tr("&Box"),
        "WEDGE": tr("&Wedge"),
        "CYLINDER": tr("C&ylinder"),
        "CONE": tr("Co&ne"),
        "SPHERE": tr("Sp&here"),
        "TORUS": tr("&Torus"),
        "EXTRUDE": tr("E&xtrude"),
        "REVOLVE": tr("Re&volve"),
        "UNION": tr("&Union"),
        "SUBTRACT": tr("&Subtract"),
        "INTERSECT": tr("&Intersect"),
        "MASSPROP": tr("Mass &Properties"),
        "-VIEW": tr("3D &Views"),
    }


#: Commands started with an option, for the ribbon's drop-downs (AutoCAD's
#: Circle and Arc buttons) and Model Viewports' Join: each runs its command
#: and answers its first prompt with the option, as typed.
VARIANTS = (
    "CIRCLE 2P",
    "CIRCLE 3P",
    "ARC C",
    "-VPORTS J",
    "MULTIPLE POINT",
    "LAYOUT T",
    "MVIEW NE",
    "MVIEW P",
    "MVIEW O",
    "MVIEW F",
    "MVIEW 2",
    "MVIEW 3",
    "MVIEW 4",
)


def variant_labels() -> dict[str, str]:
    """Each variant's text in the interface language."""
    return {
        "CIRCLE 2P": tr("Circle, &2 Points"),
        "CIRCLE 3P": tr("Circle, &3 Points"),
        "ARC C": tr("Arc, &Center, Start, End"),
        "-VPORTS J": tr("&Join"),
        "MULTIPLE POINT": tr("&Multiple Points"),
        "LAYOUT T": tr("Layout from &Template…"),
        "MVIEW NE": tr("&New View"),
        "MVIEW P": tr("&Polygonal Viewport"),
        "MVIEW O": tr("Viewport from &Object"),
        "MVIEW F": tr("&One Viewport"),
        "MVIEW 2": tr("&2 Viewports"),
        "MVIEW 3": tr("&3 Viewports"),
        "MVIEW 4": tr("&4 Viewports"),
    }


class CommandActions:
    """The actions of every command in :data:`SHORTCUTS`."""

    def __init__(self, runner: CommandRunner, parent: QWidget) -> None:
        self._runner = runner
        self.by_command: dict[str, QAction] = {}
        self._closers: dict[str, Callable[[], None]] = {}
        self._open: dict[str, Callable[[], bool]] = {}
        for name, shortcut in SHORTCUTS.items():
            action = QAction(parent)
            action.setObjectName(f"action_{name.lower()}")
            if shortcut is not None:
                action.setShortcut(shortcut)
            action.setStatusTip(name)
            action.triggered.connect(lambda checked=False, n=name: self._triggered(n, checked))
            set_help_key(action, name)
            self.by_command[name] = action
        for key in VARIANTS:
            action = QAction(parent)
            action.setObjectName("action_" + key.lower().replace(" ", "_"))
            action.setStatusTip(key)
            action.triggered.connect(lambda checked=False, k=key: self.run_with_option(k))
            set_help_key(action, key)
            self.by_command[key] = action
        #: AutoCAD's preset views (ADR 0030 D5): -VIEW's drop-down in the
        #: ribbon, View > 3D Views in the menu bar.
        self.views_menu = QMenu(parent)
        self.view_actions: dict[str, QAction] = {}
        for name in VIEWS:
            action = self.views_menu.addAction("")
            action.setObjectName(f"action_view_{name}")
            action.triggered.connect(lambda checked=False, n=name: self.show_view(n))
            set_help_key(action, f"view:{name}")
            self.view_actions[name] = action
        self.by_command["-VIEW"].setMenu(self.views_menu)
        self.retranslate()

    def __getitem__(self, name: str) -> QAction:
        return self.by_command[name]

    def __contains__(self, name: object) -> bool:
        return name in self.by_command

    def run(self, name: str) -> None:
        command = self._runner.registry.find(name)
        if command is not None:
            self._runner.start(command)

    def run_with_option(self, key: str) -> None:
        """Runs a :data:`VARIANTS` key's command, answering its first prompt
        with the option, as typing ``CIRCLE`` and then ``2P``."""
        name, option = key.split(" ", 1)
        self.run(name)
        if self._runner.active == name:
            self._runner.execute(option)

    def show_view(self, name: str) -> None:
        """Sees the model from view ``name`` through -VIEW, as typing it."""
        self.run("-VIEW")
        if self._runner.active == "-VIEW":
            self._runner.execute(name.upper())

    def toggle(self, name: str, close: Callable[[], None], is_open: Callable[[], bool]) -> None:
        """Makes ``name``'s action a toggle, as a palette's (ADR 0025 D2):
        checking it runs the command, unchecking it calls ``close``. Whoever
        owns what it toggles keeps its checked state up to date; after the
        command runs it shows ``is_open``, in case the command refused."""
        self.by_command[name].setCheckable(True)
        self._closers[name] = close
        self._open[name] = is_open

    def _triggered(self, name: str, checked: bool) -> None:
        close = self._closers.get(name)
        if close is not None and not checked:
            close()
            return
        self.run(name)
        is_open = self._open.get(name)
        if is_open is not None:
            self.by_command[name].setChecked(is_open())

    def set_theme(self, theme: Theme) -> None:
        """Refresh command icons for the active theme: a variant's own, else
        its command's; and the preset views'."""
        for name, action in self.by_command.items():
            icon = command_icon(name, theme)
            action.setIcon(icon if not icon.isNull() else command_icon(command_of(name), theme))
        for name, action in self.view_actions.items():
            action.setIcon(view_icon(name, theme))

    def retranslate(self) -> None:
        for name, text in (labels() | variant_labels()).items():
            self.by_command[name].setText(text)
        self.views_menu.setTitle(labels()["-VIEW"])
        for name, title in view_titles().items():
            self.view_actions[name].setText(title)
