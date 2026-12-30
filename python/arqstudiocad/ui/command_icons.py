"""Theme-aware icons for commands that have artwork."""

from functools import cache
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QIconEngine, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QStyleOption

from arqstudiocad.paths import icons_dir
from arqstudiocad.product import APP_ID
from arqstudiocad.ui.theme import THEMES, Theme
from arqstudiocad.workspaces import BLOCK_DATA

_ACTION_ICONS = {
    "NEW": "new.svg",
    "OPEN": "open.svg",
    "SAVE": "save.svg",
    "SAVEAS": "save-as.svg",
    "UNDO": "undo.svg",
    "REDO": "redo.svg",
}
#: The Draw group's commands, each drawn in ``icons_draw`` (resources/icons/README.md).
_DRAW_ICONS = {
    "LINE": "line",
    "PLINE": "polyline",
    "RECTANG": "rectangle",
    "CIRCLE": "circle",
    "ARC": "arc",
    "ELLIPSE": "ellipse",
    "SPLINE": "spline",
    # The Circle and Arc drop-downs' ways (maintainer, 2026-12-14).
    "CIRCLE 2P": "circle-2p",
    "CIRCLE 3P": "circle-3p",
    "ARC C": "arc-center",
    # Points (ADR 0066, maintainer, 2026-12-22).
    "POINT": "point",
    "MULTIPLE POINT": "multiple-points",
    "PTYPE": "point-style",
    "DIVIDE": "divide",
    "MEASURE": "measure",
    "BOUNDARY": "boundary",
    "REGION": "region",
}
#: The sizes each command icon is drawn at, in both themes, Open CAD Studio's
#: (maintainer, 2026-12-07): 16 for menus, small buttons and toolbars, 32 for
#: large buttons.
_DRAW_SIZES = (16, 32)
#: The Modify group's commands, each drawn in ``icons_modify``
#: (resources/icons/README.md).
_MODIFY_ICONS = {
    "MOVE": "move",
    "COPY": "copy",
    "STRETCH": "stretch",
    "ROTATE": "rotate",
    "SCALE": "scale",
    "MIRROR": "mirror",
    "OFFSET": "offset",
    "TRIM": "trim",
    "EXTEND": "extend",
    "BREAK": "break",
    "JOIN": "join",
    "ARRAYRECT": "array-rectangular",
    "ARRAYPOLAR": "array-polar",
    "ARRAYPATH": "array-path",
    "FILLET": "fillet",
    "CHAMFER": "chamfer",
    "ERASE": "erase",
    "EXPLODE": "explode",
}
#: The sizes each modify command is drawn at, the draw commands' own.
_MODIFY_SIZES = _DRAW_SIZES
#: The Home tab's other commands with artwork, by command: the folder of
#: their ribbon group and the drawing's name (Text, Layers, Block and
#: Properties, maintainer 2026-12-07; resources/icons/README.md), and
#: the Annotate tab's Dimensions (ADR 0059; the other kinds drawn before
#: their commands, proposal A of the canvas, ADR 0061 D6).
_HOME_ICONS = {
    "MTEXT": ("icons_annotate", "text-multiline"),
    "TEXT": ("icons_annotate", "text"),
    "DIMLINEAR": ("icons_annotate", "dimlinear"),
    "DIMALIGNED": ("icons_annotate", "dimaligned"),
    "DIM": ("icons_annotate", "dim"),
    "DIMANGULAR": ("icons_annotate", "dimangular"),
    "DIMRADIUS": ("icons_annotate", "dimradius"),
    "DIMDIAMETER": ("icons_annotate", "dimdiameter"),
    "DIMJOGGED": ("icons_annotate", "dimjogged"),
    "DIMARC": ("icons_annotate", "dimarc"),
    "DIMORDINATE": ("icons_annotate", "dimordinate"),
    "DIMBASELINE": ("icons_annotate", "dimbaseline"),
    "DIMCONTINUE": ("icons_annotate", "dimcontinue"),
    # The Associative switch's (ADR 0067 D4, maintainer, 2026-12-23).
    "DIMASSOC": ("icons_annotate", "dimassoc"),
    # The Tables group's (ADR 0069 D3, on its approved mockup).
    "TABLE": ("icons_annotate", "table"),
    "LAYER": ("icons_layers", "layer-properties"),
    # The layer tools (ADR 0060 D3, maintainer, 2026-12-23).
    "LAYOFF": ("icons_layers", "layer-off"),
    "LAYISO": ("icons_layers", "layer-isolate"),
    "LAYUNISO": ("icons_layers", "layer-unisolate"),
    "LAYFRZ": ("icons_layers", "layer-freeze"),
    "LAYLCK": ("icons_layers", "layer-lock"),
    "LAYULK": ("icons_layers", "layer-unlock"),
    "LAYMCUR": ("icons_layers", "layer-make-current"),
    "LAYMCH": ("icons_layers", "layer-match"),
    "LAYCUR": ("icons_layers", "layer-to-current"),
    "LAYON": ("icons_layers", "layers-on"),
    "LAYTHW": ("icons_layers", "layers-thaw"),
    "INSERT": ("icons_block", "insert"),
    "BLOCK": ("icons_block", "create-block"),
    "BEDIT": ("icons_block", "edit-block"),
    "MATCHPROP": ("icons_properties", "match-properties"),
}
#: The other tabs' commands with artwork, the block editor's and the menus'
#: (maintainer, 2026-12-09, reviewed on the ribbon mockup's canvas), by
#: command: the folder of their ribbon group or menu and the drawing's name
#: (resources/icons/README.md).
_OTHER_ICONS = {
    # 3D: Modeling, Solid Editing and Analysis.
    "BOX": ("icons_modeling", "box"),
    "WEDGE": ("icons_modeling", "wedge"),
    "CYLINDER": ("icons_modeling", "cylinder"),
    "CONE": ("icons_modeling", "cone"),
    "SPHERE": ("icons_modeling", "sphere"),
    "TORUS": ("icons_modeling", "torus"),
    "EXTRUDE": ("icons_modeling", "extrude"),
    "REVOLVE": ("icons_modeling", "revolve"),
    "UNION": ("icons_modeling", "union"),
    "SUBTRACT": ("icons_modeling", "subtract"),
    "INTERSECT": ("icons_modeling", "intersect"),
    "MASSPROP": ("icons_modeling", "mass-properties"),
    # View: Navigate, Views and Palettes (Blocks also in Home's Insert list).
    "ZOOM": ("icons_view", "zoom"),
    "PAN": ("icons_view", "pan"),
    "RTZOOM": ("icons_view", "zoom"),
    "3DORBIT": ("icons_view", "orbit"),
    "-VIEW": ("icons_view", "views-3d"),
    # Model Viewports (ADR 0052 D5, maintainer 2026-12-11): the layouts'
    # panel and Join, -VPORTS answered with J.
    "-VPORTS": ("icons_view", "viewports"),
    "-VPORTS J": ("icons_view", "viewports-join"),
    # A layout's viewports (ADR 0072 D4, on its approved mockup).
    "LAYOUTNEW": ("icons_layouts", "layout-new"),
    "LAYOUT T": ("icons_layouts", "layout-template"),
    "PAGESETUP": ("icons_layouts", "layout-page"),
    "PLOT": ("icons_layouts", "layout-plot"),
    "PREVIEW": ("icons_layouts", "layout-preview"),
    "PUBLISH": ("icons_layouts", "layout-plot"),
    "ASPLOTTED": ("icons_layouts", "layout-plotted"),
    "STYLESMANAGER": ("icons_layouts", "layout-plot-styles"),
    "MVIEW": ("icons_layouts", "viewport-rectangular"),
    "MVIEW NE": ("icons_layouts", "viewport-new"),
    "MVIEW P": ("icons_layouts", "viewport-polygonal"),
    "MVIEW O": ("icons_layouts", "viewport-object"),
    "MVIEW F": ("icons_layouts", "viewport-one"),
    "MVIEW 2": ("icons_layouts", "viewport-two"),
    "MVIEW 3": ("icons_layouts", "viewport-three"),
    "MVIEW 4": ("icons_layouts", "viewport-four"),
    "VPMAX": ("icons_layouts", "viewport-maximize"),
    "VPMIN": ("icons_layouts", "viewport-restore"),
    "BLOCKSPALETTE": ("icons_view", "blocks-palette"),
    "PROPERTIES": ("icons_view", "properties-palette"),
    "BUDGET": ("icons_view", "budget-palette"),
    # Active Palettes (maintainer, 2026-12-14): the View tab's one
    # Palettes button, its dialog listing every palette.
    "PALETTES": ("icons_view", "active-palettes"),
    # Manage: Drawing and Interface.
    "UNITS": ("icons_manage", "units"),
    "SCALELISTEDIT": ("icons_manage", "scale-list"),
    # Annotate: Annotation Scaling (ADR 0073 D6).
    "AIOBJECTSCALEADD": ("icons_annotate", "object-scale-add"),
    "AIOBJECTSCALEREMOVE": ("icons_annotate", "object-scale-remove"),
    "OBJECTSCALE": ("icons_annotate", "object-scales"),
    "ANNORESET": ("icons_annotate", "object-scale-places"),
    "RIBBONTABS": ("icons_manage", "ribbon-tab-order"),
    # Interface Settings (ADR 0055) and its pages' commands, their own
    # drawings (maintainer, 2026-12-14, proposal A of each).
    "CUI": ("icons_manage", "interface-settings"),
    "ALIASEDIT": ("icons_manage", "edit-aliases"),
    "TOOLBAR": ("icons_manage", "toolbars"),
    # The block editor's contextual tab.
    "BSAVE": ("icons_block", "block-save"),
    "BCLOSE": ("icons_block", "block-close"),
    # Draw's, with the Hatch tab's drawings (ADR 0070 D4).
    "HATCH": ("icons_hatches", "pattern"),
    "GRADIENT": ("icons_hatches", "gradient"),
    # Menus: File and Tools.
    "CLOSE": ("icons_actions", "close"),
    "OPTIONS": ("icons_tools", "options"),
    "DSETTINGS": ("icons_tools", "drafting-settings"),
    "DISTANCE": ("icons_tools", "distance"),
    "IDPOINT": ("icons_tools", "id-point"),
    # The Boundary Creation dialog's Select Objects and New (ADR 0066 D5).
    "SELECT": ("icons_tools", "select-objects"),
    # Menus: Format and File > Drawing Utilities (maintainer, 2026-12-14).
    "LINETYPE": ("icons_properties", "linetype"),
    "RENAME": ("icons_manage", "rename"),
    "PURGE": ("icons_manage", "purge"),
}
#: The Table Editor tab's tools (ADR 0069 D5), drawn in ``icons_tables`` as
#: its approved mockup's (resources/icons/README.md).
_TABLE_ICONS = {
    "table:paste": "paste",
    "table:cut": "cut",
    "table:copy": "copy",
    "table:format_painter": "format-painter",
    "table:insert": "insert",
    "table:row_above": "row-above",
    "table:row_below": "row-below",
    "table:column_left": "column-left",
    "table:column_right": "column-right",
    "table:delete_rows": "remove",
    "table:delete_columns": "remove-column",
    "table:even_columns": "even-columns",
    "table:even_rows": "even-rows",
    "table:fit": "fit",
    "table:top": "align-top",
    "table:middle": "align-middle",
    "table:bottom": "align-bottom",
    "table:left": "align-left",
    "table:center": "align-center",
    "table:right": "align-right",
    "table:wrap": "wrap",
    "table:stack": "text-stacked",
    "table:flat": "text-level",
    "table:turn_up": "text-up",
    "table:turn_down": "text-down",
    "table:across_row": "center-across",
    "table:across_column": "center-down",
    "table:shrink": "shrink",
    "table:fit_rows": "fit-rows",
    "table:justify": "justify",
    "table:bullets": "bullets",
    "table:numbering": "numbering",
    "table:indent_less": "indent-less",
    "table:indent_more": "indent-more",
    "table:bullets_off": "clear-format",
    "table:numbers_off": "clear-format",
    "table:number_from_one": "number-from-one",
    "table:number_go_on": "number-go-on",
    "table:merge_all": "merge",
    "table:merge_rows": "merge-rows",
    "table:merge_columns": "merge-columns",
    "table:unmerge": "unmerge",
    "table:grow_text": "text-larger",
    "table:shrink_text": "text-smaller",
    "table:text_color": "text-color",
    "table:fill": "fill",
    "table:borders_all": "borders-all",
    "table:borders_outer": "borders-outer",
    "table:borders_inner": "borders-inner",
    "table:borders_top": "borders-top",
    "table:borders_bottom": "borders-bottom",
    "table:borders_none": "borders-none",
    "table:borders_style": "borders-style",
    "table:clear_format": "clear-format",
    "table:bold": "bold",
    "table:italic": "italic",
    "table:underline": "underline",
    "table:currency": "currency",
    "table:percent": "percent",
    "table:thousands": "thousands",
    "table:more_decimals": "more-decimals",
    "table:fewer_decimals": "fewer-decimals",
    "table:subtotals": "subtotals",
    "table:total_row": "total-row",
    "table:sort_up": "sort-up",
    "table:sort_down": "sort-down",
    "table:fill_down": "fill-down",
    "table:autosum": "sum",
    "table:sum": "sum",
    "table:average": "sum",
    "table:count": "sum",
    "table:max": "sum",
    "table:min": "sum",
    "table:number_rows": "number-rows",
    "table:more_functions": "function",
    "table:function": "function",
    "table:recent": "recent",
    "table:show_formulas": "formulas",
    "table:financial": "financial",
    "table:logical": "logical",
    "table:text": "texts",
    "table:date": "dates",
    "table:lookup": "lookup",
    "table:math": "math",
    "table:statistical": "statistical",
    "table:engineering": "engineering",
    "table:information": "information",
    "table:blocks": "block-in-cell",
    "table:block_in_cell": "block-in-cell",
    "table:block_data": "block-data",
    **{f"table:data_{name}": "block-data" for name in BLOCK_DATA},
    "table:configure": "configure",
    "table:designs": "designs",
    "table:design_color": "design-color",
    "table:save_design": "save-design",
    "table:remove_design": "remove-design",
    "table:group_order": "group-order",
    "table:close": "close",
}
#: The Hatch tab's tools, and what stands before its fields, which changes
#: with the kind of the hatch (ADR 0070 D4), drawn in ``icons_hatches`` as its
#: approved mockup's. Their fills are a recorded exception to the stroked
#: house style: what is filled is what they are about.
_HATCH_ICONS = {
    "hatch:points": "pick-points",
    "hatch:remove": "remove",
    "hatch:solid": "solid",
    "hatch:gradient": "gradient",
    "hatch:pattern": "pattern",
    "hatch:origin": "origin",
    "hatch:origin_tl": "origin-top-left",
    "hatch:origin_tr": "origin-top-right",
    "hatch:origin_bl": "origin-bottom-left",
    "hatch:origin_br": "origin-bottom-right",
    "hatch:origin_c": "origin-center",
    "hatch:origin_drawing": "origin-drawing",
    "hatch:centered": "centered",
    "hatch:normal": "islands-normal",
    "hatch:outer": "islands-outer",
    "hatch:ignore": "islands-ignore",
    "hatch:texts": "texts",
    "hatch:island": "island",
    "hatch:marks": "marks",
    "hatch:separate": "separate",
    "color:pattern": "pattern-color",
    "color:solid": "solid-color",
    "color:gradient": "first-color",
    "second_color:pattern": "background",
    "second_color:gradient": "second-color",
    "layer:pattern": "pattern-layer",
    "layer:solid": "solid-layer",
    "layer:gradient": "gradient-layer",
    "transparency:pattern": "pattern-transparency",
    "transparency:solid": "solid-transparency",
    "transparency:gradient": "gradient-transparency",
    "background_transparency": "background-transparency",
    "angle": "angle",
    "gap": "gap",
}
#: -VIEW's preset views (ADR 0030 D5), by view: the drawing's name in
#: ``icons_view``, a cube with the face seen filled; a face behind the cube
#: shows its hidden edges dashed, the isometric views a dot on the corner
#: seen from (maintainer, 2026-12-14). Fills and dashes are a recorded
#: exception to the stroked house style.
_VIEWS = {
    "top": "view-top",
    "bottom": "view-bottom",
    "front": "view-front",
    "back": "view-back",
    "left": "view-left",
    "right": "view-right",
    "swiso": "view-sw-iso",
    "seiso": "view-se-iso",
    "neiso": "view-ne-iso",
    "nwiso": "view-nw-iso",
}
#: File > Open Recent's drawing in ``icons_actions``: a sheet and a clock.
_RECENT_FILES = "recent-files"
#: Marks beside what the user made, not commands (ADR 0050 D6): by mark,
#: the drawing's name in ``icons_marks``. ``custom``, the user's own, is a
#: filled silhouette, a recorded exception to the stroked house style.
_MARKS = {"custom": "custom"}
#: The palettes without a command of their own, by their panel's name:
#: their drawings in ``icons_view``, for Active Palettes' list.
_PALETTES = {"history": "history-palette", "command_line": "command-line-palette"}
#: The navigation bar's buttons that run no command (ADR 0050 D4): by
#: button, the drawing's name in ``icons_view``. Its Pan button is PAN's.
#: ``extents``, Zoom Extents, is no longer on the bar (RTZOOM's Zoom took
#: its place, 2026-12-11); its drawing stays for a Zoom flyout.
_NAVIGATION = {"home": "home-view", "extents": "zoom-extents"}
#: The navigation bar's buttons that run a command, by button: its icon.
_NAVIGATION_COMMANDS = {"pan": "PAN", "zoom": "RTZOOM", "orbit": "3DORBIT"}
#: The drafting switches' icons, by switch, in both themes.
_DRAFTING_ICONS = {
    "GRID": "grid-18.svg",
    "SNAP": "snap-18.svg",
    "OSNAP": "snap-reference-18.svg",
    "OTRACK": "object-tracking-18.svg",
    "POLAR": "polar-tracking-18.svg",
    "ORTHO": "orthogonal-18.svg",
    "ISODRAFT": "isodraft-18.svg",
    "DYN": "dynamic-input-18.svg",
    "LWT": "lineweight-18.svg",
    "TRANSPARENCY": "transparency-18.svg",
    "ANNOALL": "annotations-18.svg",
    "ANNOAUTO": "annotations-automatic-18.svg",
}
#: The icons' sides: small buttons, menus and classic toolbars; large ribbon
#: buttons (Open CAD Studio's ``SMALL_ICON`` and ``LARGE_ICON``).
SMALL_ICON = 16
LARGE_ICON = 32
#: A cursor's side, in logical pixels.
CURSOR = 32


def command_icon(command: str, theme: Theme) -> QIcon:
    """Load a command icon, with variants for the active theme and size."""
    root = icons_dir()
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"

    action_icon = _ACTION_ICONS.get(command)
    if action_icon is not None:
        return QIcon(str(root / "icons_actions" / theme_directory / action_icon))

    files = (
        draw_icon_files(command, theme)
        or modify_icon_files(command, theme)
        or home_icon_files(command, theme)
        or other_icon_files(command, theme)
    )
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


class SizedSvgEngine(QIconEngine):
    """Draws each size from its own SVG file.

    Qt's SVG icon engine keeps one file per mode and state, the last one
    added, and scales it to every size; this one picks, by the logical size
    asked, the largest drawing at most a third bigger than it (else the
    smallest): with 16 and 32 px drawings, 32 from 24 px up, as Open CAD
    Studio's ``LARGE_ART_MIN``. It renders it at the screen's pixel ratio."""

    def __init__(self, files: dict[int, Path]) -> None:
        super().__init__()
        self._files = dict(sorted(files.items()))
        self._renderers: dict[int, QSvgRenderer] = {}
        #: Drawn pixmaps, so repainting a button (hover) renders nothing.
        self._pixmaps: dict[tuple[int, int, int, float], QPixmap] = {}

    def _renderer(self, side: int) -> QSvgRenderer:
        fitting = [s for s in self._files if 3 * s <= 4 * side]
        size = max(fitting) if fitting else min(self._files)
        renderer = self._renderers.get(size)
        if renderer is None:
            renderer = self._renderers[size] = QSvgRenderer(str(self._files[size]))
        return renderer

    def _draw(self, painter: QPainter, side: int, whole: QRect) -> None:
        """The drawing for an icon ``side`` high, over the pixels ``whole``."""
        self._renderer(side).render(painter, QRectF(whole))

    def scaledPixmap(  # noqa: N802 (Qt's name)
        self, size: QSize, mode: QIcon.Mode, state: QIcon.State, scale: float
    ) -> QPixmap:
        key = (size.width(), size.height(), mode.value, scale)
        cached = self._pixmaps.get(key)
        if cached is not None:
            return cached
        pixmap = QPixmap(size * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self._draw(painter, min(size.width(), size.height()), pixmap.rect())
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        if mode == QIcon.Mode.Disabled and isinstance(app := QApplication.instance(), QApplication):
            pixmap = app.style().generatedIconPixmap(mode, pixmap, QStyleOption())
        self._pixmaps[key] = pixmap
        return pixmap

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        return self.scaledPixmap(size, mode, state, 1.0)

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        scale = painter.device().devicePixelRatioF() if painter.device() else 1.0
        painter.drawPixmap(rect, self.scaledPixmap(rect.size(), mode, state, scale))

    def availableSizes(  # noqa: N802 (Qt's name)
        self, mode: QIcon.Mode = QIcon.Mode.Normal, state: QIcon.State = QIcon.State.Off
    ) -> list[QSize]:
        return [QSize(s, s) for s in self._files]

    def clone(self) -> QIconEngine:
        return SizedSvgEngine(self._files)


def draw_icon_files(command: str, theme: Theme) -> dict[int, Path]:
    """A draw command's drawings for ``theme``, by size in pixels; none for
    a command without artwork."""
    draw_icon = _DRAW_ICONS.get(command)
    if draw_icon is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_draw" / theme_directory
    return {size: folder / f"{draw_icon}-{size}.svg" for size in _DRAW_SIZES}


def modify_icon_files(command: str, theme: Theme) -> dict[int, Path]:
    """A modify command's drawings for ``theme``, by size in pixels; none
    for a command without artwork."""
    modify_icon = _MODIFY_ICONS.get(command)
    if modify_icon is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_modify" / theme_directory
    return {size: folder / f"{modify_icon}-{size}.svg" for size in _MODIFY_SIZES}


def home_icon_files(command: str, theme: Theme) -> dict[int, Path]:
    """The drawings of a Text, Layers, Block or Properties command for
    ``theme``, by size in pixels; none for a command without artwork."""
    home_icon = _HOME_ICONS.get(command)
    if home_icon is None:
        return {}
    folder_name, name = home_icon
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / folder_name / theme_directory
    return {size: folder / f"{name}-{size}.svg" for size in _DRAW_SIZES}


def other_icon_files(command: str, theme: Theme) -> dict[int, Path]:
    """The drawings of a 3D, View or Manage command, the block editor's or a
    menu's for ``theme``, by size in pixels; none for a command without
    artwork."""
    other_icon = _OTHER_ICONS.get(command)
    if other_icon is None:
        return {}
    folder_name, name = other_icon
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / folder_name / theme_directory
    return {size: folder / f"{name}-{size}.svg" for size in _DRAW_SIZES}


#: The tools of the viewports chosen (ADR 0072 D4): their drawings in
#: ``icons_layouts``; what a button does next changes its own.
_VIEWPORT_ICONS = {
    "viewport:content": "viewport-content",
    "viewport:lock": "viewport-lock",
    "viewport:maximize": "viewport-maximize",
    "viewport:restore": "viewport-restore",
    "viewport:unlock": "viewport-unlock",
}


def viewport_icon_files(tool: str, theme: Theme) -> dict[int, Path]:
    """The drawings of a tool of the viewports chosen for ``theme``, by size
    in pixels; none for another."""
    name = _VIEWPORT_ICONS.get(tool)
    if name is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_layouts" / theme_directory
    return {size: folder / f"{name}-{size}.svg" for size in _DRAW_SIZES}


def viewport_icon(tool: str, theme: Theme) -> QIcon:
    """Their icon; empty without artwork."""
    files = viewport_icon_files(tool, theme)
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


def table_icon_files(tool: str, theme: Theme) -> dict[int, Path]:
    """The drawings of a tool of the Table Editor tab for ``theme``, by size
    in pixels; none for one without artwork."""
    name = _TABLE_ICONS.get(tool)
    if name is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_tables" / theme_directory
    return {size: folder / f"{name}-{size}.svg" for size in _DRAW_SIZES}


def table_icon(tool: str, theme: Theme) -> QIcon:
    """The icon of a tool of the Table Editor tab; empty without artwork."""
    files = table_icon_files(tool, theme)
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


class _MarkEngine(SizedSvgEngine):
    """The mark of a list, written when it is first shown: loading a font
    has no place in the start-up."""

    def __init__(self, mark: str, ink: QColor) -> None:
        super().__init__({})
        self._mark, self._ink = mark, ink

    def _draw(self, painter: QPainter, side: int, whole: QRect) -> None:
        font = QFont()
        font.setPixelSize(round(whole.height() * 0.8))
        painter.setFont(font)
        painter.setPen(self._ink)
        painter.drawText(whole, Qt.AlignmentFlag.AlignCenter, self._mark)

    def availableSizes(  # noqa: N802 (Qt's name)
        self, mode: QIcon.Mode = QIcon.Mode.Normal, state: QIcon.State = QIcon.State.Off
    ) -> list[QSize]:
        return [QSize(side, side) for side in _DRAW_SIZES]

    def clone(self) -> QIconEngine:
        return _MarkEngine(self._mark, self._ink)


def list_mark_icon(mark: str, theme: Theme) -> QIcon:
    """The mark of a list, as an icon: it says itself."""
    return QIcon(_MarkEngine(mark, QColor("#D4D7DC" if theme == "dark" else "#3D434B")))


def hatch_icon_files(name: str, theme: Theme) -> dict[int, Path]:
    """The drawings of a tool of the Hatch tab, or of what stands before one
    of its fields, for ``theme``, by size in pixels; none for another."""
    drawing = _HATCH_ICONS.get(name)
    if drawing is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_hatches" / theme_directory
    return {size: folder / f"{drawing}-{size}.svg" for size in _DRAW_SIZES}


def hatch_icon(name: str, theme: Theme) -> QIcon:
    """Their icon; a tool that does what a command or another tab's does has
    its."""
    borrowed = {
        "hatch:objects": "SELECT",
        "hatch:recreate": "BOUNDARY",
        "hatch:associative": "DIMASSOC",
        "hatch:match": "MATCHPROP",
        "scale": "SCALE",
    }
    if name in borrowed:
        return command_icon(borrowed[name], theme)
    if name == "hatch:close":
        return table_icon("table:close", theme)
    files = hatch_icon_files(name, theme)
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


class _BarEngine(SizedSvgEngine):
    """A drawing over a bar of a color, that of what it changes."""

    def __init__(self, files: dict[int, Path], color: QColor | None, edge: QColor) -> None:
        super().__init__(files)
        self._color, self._edge = color, edge
        self._barred: dict[int, QPixmap] = {}

    def scaledPixmap(  # noqa: N802 (Qt's name)
        self, size: QSize, mode: QIcon.Mode, state: QIcon.State, scale: float
    ) -> QPixmap:
        plain = super().scaledPixmap(size, mode, state, scale)
        found = self._barred.get(plain.cacheKey())
        if found is None:
            found = QPixmap(plain)
            painter = QPainter(found)
            high = max(3, round(size.height() / 4))
            bar = QRect(0, size.height() - high, size.width() - 1, high - 1)
            painter.setPen(self._edge)
            painter.setBrush(Qt.BrushStyle.NoBrush if self._color is None else self._color)
            painter.drawRect(bar)
            painter.end()
            self._barred[plain.cacheKey()] = found
        return found

    def clone(self) -> QIconEngine:
        return _BarEngine(self._files, self._color, self._edge)


def barred_table_icon(tool: str, theme: Theme, color: QColor | None) -> QIcon:
    """The icon of a tool of the Table Editor tab that gives a color, with a
    bar of the one its cells have; an empty bar for none."""
    edge = QColor("#8A9099") if theme == "dark" else QColor("#7A818B")
    return QIcon(_BarEngine(table_icon_files(tool, theme), color, edge))


def group_settings_icon_file(theme: Theme) -> Path:
    """The drawing of the gear at the right of a ribbon group's name that
    opens its settings (ADR 0061 D4), for ``theme``: one, 16 px."""
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    return icons_dir() / "icons_manage" / theme_directory / "group-settings-16.svg"


def group_settings_icon(theme: Theme) -> QIcon:
    """The gear in ``theme``'s colors, shown at :data:`GEAR_ICON`."""
    return QIcon(SizedSvgEngine({16: group_settings_icon_file(theme)}))


#: The Text group's controls (ADR 0061 D7), by control: the drawing's name
#: in ``icons_annotate``, 16 px, beside each in Annotate.
_CONTROL_ICONS = {
    "control:text_style": "text-style",
    "control:text_height": "text-height",
    "control:text_justify": "text-justify",
}


def control_icon_files(control: str, theme: Theme) -> dict[int, Path]:
    """The drawing of ribbon control ``control`` for ``theme``, by size in
    pixels; none for a control without artwork."""
    name = _CONTROL_ICONS.get(control)
    if name is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    return {16: icons_dir() / "icons_annotate" / theme_directory / f"{name}-16.svg"}


def control_icon(control: str, theme: Theme) -> QIcon:
    """Ribbon control ``control``'s icon; empty without artwork."""
    files = control_icon_files(control, theme)
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


#: The gear's side: 10 px, so the group's name strip keeps its height.
GEAR_ICON = 10


def view_icon_files(view: str, theme: Theme) -> dict[int, Path]:
    """A preset view's drawings for ``theme`` (``top``, ``swiso``), by size
    in pixels; none for a view without artwork."""
    name = _VIEWS.get(view)
    if name is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_view" / theme_directory
    return {size: folder / f"{name}-{size}.svg" for size in _DRAW_SIZES}


def view_icon(view: str, theme: Theme) -> QIcon:
    """A preset view's icon in ``theme``'s colors, each size from its own
    drawing; null for a view without artwork."""
    files = view_icon_files(view, theme)
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


def palette_icon_files(palette: str, theme: Theme) -> dict[int, Path]:
    """The drawings of a palette without a command of its own (``history``,
    ``command_line``) for ``theme``, by size in pixels; none for another."""
    name = _PALETTES.get(palette)
    if name is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_view" / theme_directory
    return {size: folder / f"{name}-{size}.svg" for size in _DRAW_SIZES}


def palette_icon(palette: str, theme: Theme) -> QIcon:
    """A palette's icon without a command of its own, in ``theme``'s
    colors; null for another."""
    files = palette_icon_files(palette, theme)
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


def recent_files_icon_files(theme: Theme) -> dict[int, Path]:
    """File > Open Recent's drawings for ``theme``, by size in pixels."""
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_actions" / theme_directory
    return {size: folder / f"{_RECENT_FILES}-{size}.svg" for size in _DRAW_SIZES}


def recent_files_icon(theme: Theme) -> QIcon:
    """File > Open Recent's icon in ``theme``'s colors."""
    return QIcon(SizedSvgEngine(recent_files_icon_files(theme)))


def start_icon_file(name: str, theme: Theme) -> Path:
    """A drawing of the start page's (``icons_start``) for ``theme``."""
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    return icons_dir() / "icons_start" / theme_directory / f"{name}.svg"


def start_icon(name: str, theme: Theme) -> QIcon:
    """A start page's icon in ``theme``'s colors."""
    return QIcon(str(start_icon_file(name, theme)))


def start_page_icon_files(theme: Theme) -> dict[int, Path]:
    """Start Page's drawings for ``theme``, by size in pixels."""
    return {size: start_icon_file(f"start-page-{size}", theme) for size in _DRAW_SIZES}


def start_page_icon(theme: Theme) -> QIcon:
    """Start Page's icon, a house, in ``theme``'s colors."""
    return QIcon(SizedSvgEngine(start_page_icon_files(theme)))


def mark_icon_files(mark: str, theme: Theme) -> dict[int, Path]:
    """A mark's drawings for ``theme``, by size in pixels; none for a mark
    without artwork."""
    name = _MARKS.get(mark)
    if name is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_marks" / theme_directory
    return {size: folder / f"{name}-{size}.svg" for size in _DRAW_SIZES}


def mark_icon(mark: str, theme: Theme) -> QIcon:
    """A mark (``custom``) in ``theme``'s colors, each size from its own
    drawing; null for a mark without artwork."""
    files = mark_icon_files(mark, theme)
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


def navigation_icon_files(button: str, theme: Theme) -> dict[int, Path]:
    """A navigation bar button's drawings for ``theme`` (``home``,
    ``extents``; ``pan`` is PAN's, ``zoom`` RTZOOM's, ``orbit`` 3DORBIT's),
    by size in pixels;
    none for a button without artwork."""
    if button in _NAVIGATION_COMMANDS:
        return other_icon_files(_NAVIGATION_COMMANDS[button], theme)
    name = _NAVIGATION.get(button)
    if name is None:
        return {}
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    folder = icons_dir() / "icons_view" / theme_directory
    return {size: folder / f"{name}-{size}.svg" for size in _DRAW_SIZES}


def navigation_icon(button: str, theme: Theme) -> QIcon:
    """A navigation bar button's icon in ``theme``'s colors, each size from
    its own drawing; null for a button without artwork."""
    files = navigation_icon_files(button, theme)
    return QIcon(SizedSvgEngine(files)) if files else QIcon()


@cache
def orbit_cursor(ratio: float) -> QCursor:
    """The Orbit sign as a cursor (ADR 0050 D7), drawn for a screen of
    device pixel ratio ``ratio``, its hot spot in its middle: light with a
    dark rim, seen on any background."""
    pixmap = QIcon(str(icons_dir() / "cursors" / "orbit.svg")).pixmap(QSize(CURSOR, CURSOR), ratio)
    return QCursor(pixmap, CURSOR // 2, CURSOR // 2)


@cache
def zoom_cursor(ratio: float) -> QCursor:
    """RTZOOM's magnifier, with its plus and minus, as a cursor, drawn for
    a screen of device pixel ratio ``ratio``, its hot spot in the lens's
    middle: light with a dark rim, seen on any background."""
    pixmap = QIcon(str(icons_dir() / "cursors" / "zoom.svg")).pixmap(QSize(CURSOR, CURSOR), ratio)
    # The lens's middle, (10, 10) of the drawing's 24.
    return QCursor(pixmap, CURSOR * 10 // 24, CURSOR * 10 // 24)


def drafting_icon(switch: str, theme: Theme) -> QIcon:
    """A drafting switch's icon (ORTHO, OSNAP) in ``theme``'s colors; null
    for a switch without artwork, which shows its name instead."""
    name = _DRAFTING_ICONS.get(switch)
    if name is None:
        return QIcon()
    theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
    return QIcon(str(icons_dir() / "icons_snaps" / theme_directory / name))


def missing_icons() -> list[Path]:
    """The drawings the interface asks for that are not where they should: a
    package must carry them all (``--check``)."""
    files = [
        path
        for find, names in (
            (draw_icon_files, _DRAW_ICONS),
            (modify_icon_files, _MODIFY_ICONS),
            (home_icon_files, _HOME_ICONS),
            (other_icon_files, _OTHER_ICONS),
            (viewport_icon_files, _VIEWPORT_ICONS),
            (table_icon_files, _TABLE_ICONS),
            (hatch_icon_files, _HATCH_ICONS),
            (control_icon_files, _CONTROL_ICONS),
            (view_icon_files, _VIEWS),
        )
        for name in names
        for theme in THEMES
        for path in find(name, theme).values()
    ]
    files += [icons_dir() / "cursors" / name for name in ("orbit.svg", "zoom.svg")]
    files.append(icons_dir() / f"{APP_ID}.svg")
    return [path for path in files if not path.is_file()]
