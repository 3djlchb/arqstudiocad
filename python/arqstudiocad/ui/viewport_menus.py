"""The viewport controls' menus (ADR 0050 D2): what ``[-]``, ``[view ·
projection]`` and ``[visual style]`` open over model space.

The brackets themselves are drawn by the viewport's overlay
(:mod:`arqstudiocad.ui.view_cube`); these are Qt popups, windows of their
own, so they open over the GPU's surface as the status bar's menus do.
What is not built yet shows disabled, marked "Coming later" (ADR 0050 D2):
Perspective and the visual styles other than wireframe.
"""

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from arqstudiocad.commands.views import view_titles
from arqstudiocad.i18n import tr
from arqstudiocad.session import NavigationDisplay

#: AutoCAD's visual styles, in its order, by the name kept here.
VISUAL_STYLES = ("2dwireframe", "wireframe", "hidden", "shaded", "shadededges", "xray")
#: The ones drawn now: both are what the viewport draws today.
BUILT_STYLES = ("2dwireframe", "wireframe")
#: The style a viewport starts in, AutoCAD's for 2D drafting.
DEFAULT_STYLE = "2dwireframe"
#: The view panel's views: orthographic in a 3 x 2 grid, isometric in 2 x 2.
ORTHOGRAPHIC = ("top", "bottom", "left", "right", "front", "back")
ISOMETRIC = ("swiso", "seiso", "neiso", "nwiso")
#: The side of a style's picture, in logical pixels.
STYLE_PICTURE = 22


def display_titles() -> dict[str, str]:
    """What shows over model space, by field of
    :class:`~arqstudiocad.session.NavigationDisplay`, as menus name it."""
    return {
        "view_cube": tr("View&Cube"),
        "navigation_bar": tr("&Navigation Bar"),
        "viewport_controls": tr("Viewport &Controls"),
        "world_axes": tr("&World Axes"),
    }


def style_titles() -> dict[str, str]:
    """Each visual style's name, AutoCAD's."""
    return {
        "2dwireframe": tr("2D Wireframe"),
        "wireframe": tr("Wireframe"),
        "hidden": tr("Hidden"),
        "shaded": tr("Shaded"),
        "shadededges": tr("Shaded with Edges"),
        "xray": tr("X-Ray"),
    }


def view_title(view: str) -> str:
    """A view's name, as menus show a preset's but without its
    accelerator; "Custom" for any other direction (ADR 0050 D2)."""
    if view == "custom":
        return tr("Custom")
    return view_titles()[view].replace("&", "")


def bracket_words(view: str, style: str) -> tuple[str, str, str]:
    """The three brackets' words, AutoCAD's ``[-][Top · Parallel][2D
    Wireframe]``: the view is one of the presets, the projection parallel
    until perspective is built."""
    projection = tr("{view} · Parallel", view=view_title(view))
    return ("[-]", f"[{projection}]", f"[{style_titles()[style]}]")


def controls_menu(
    parent: QWidget,
    shown: NavigationDisplay,
    show: Callable[[str, bool], None],
    reset: Callable[[], None],
    grid: bool | None = None,
    show_grid: Callable[[bool], None] | None = None,
) -> QMenu:
    """``[-]``'s menu: what shows over model space, checked, then Reset
    View. ``show`` gets a :class:`NavigationDisplay` field and whether it
    is to show. ``grid``: whether the drawing shows its grid (02.18),
    ``show_grid`` turning it on or off; no Grid item without them."""
    menu = QMenu(parent)
    titles = display_titles()
    for field in ("view_cube", "navigation_bar", "world_axes"):
        action = menu.addAction(titles[field])
        action.setCheckable(True)
        action.setChecked(getattr(shown, field))
        action.setData(field)
        action.toggled.connect(partial(show, field))
    if grid is not None and show_grid is not None:
        grid_action = menu.addAction(tr("&Grid"))
        grid_action.setCheckable(True)
        grid_action.setChecked(grid)
        grid_action.setData("grid")
        grid_action.toggled.connect(show_grid)
    menu.addSeparator()
    reset_action = menu.addAction(tr("&Reset View"))
    reset_action.setData("reset")
    reset_action.triggered.connect(reset)
    return menu


class ViewPanel(QMenu):
    """``[view · projection]``'s panel: the six orthographic views, the
    four isometric ones and the projection, the current ones checked."""

    #: A view was chosen, by the core's name.
    view_chosen = Signal(str)

    def __init__(self, current: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        #: The views' buttons, by name; then Parallel and Perspective.
        self.buttons: dict[str, QToolButton] = {}
        for heading, views, columns in (
            (tr("Orthographic"), ORTHOGRAPHIC, 3),
            (tr("Isometric"), ISOMETRIC, 2),
        ):
            layout.addWidget(_heading(heading))
            grid = QGridLayout()
            grid.setSpacing(4)
            for index, view in enumerate(views):
                button = _button(view_title(view), view == current)
                button.clicked.connect(partial(self._choose, view))
                grid.addWidget(button, index // columns, index % columns)
                self.buttons[view] = button
            layout.addLayout(grid)
        layout.addWidget(_heading(tr("Projection")))
        switch = QGridLayout()
        switch.setSpacing(0)
        self.parallel = _button(tr("&Parallel"), True)
        # Nothing else to choose until perspective is built.
        self.parallel.clicked.connect(self.close)
        self.perspective = _button(tr("&Perspective"), False)
        self.perspective.setEnabled(False)
        self.perspective.setToolTip(tr("Coming later"))
        switch.addWidget(self.parallel, 0, 0)
        switch.addWidget(self.perspective, 0, 1)
        layout.addLayout(switch)
        action = QWidgetAction(self)
        action.setDefaultWidget(body)
        self.addAction(action)

    def _choose(self, view: str) -> None:
        self.view_chosen.emit(view)
        self.close()


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setEnabled(False)  # the palette's muted text
    return label


def _button(text: str, checked: bool) -> QToolButton:
    button = QToolButton()
    button.setText(text)
    button.setCheckable(True)
    button.setChecked(checked)
    button.setAutoRaise(True)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return button


def style_menu(parent: QWidget, current: str, choose: Callable[[str], None]) -> QMenu:
    """``[visual style]``'s menu: each style with a small cube drawn in it,
    the current one checked, those not built yet disabled and marked
    "Coming later"."""
    menu = QMenu(parent)
    group = QActionGroup(menu)
    for style, title in style_titles().items():
        built = style in BUILT_STYLES
        text = title if built else f"{title}\t{tr('Coming later')}"
        action = QAction(style_icon(style), text, menu)
        action.setCheckable(True)
        action.setChecked(style == current)
        if style == current:
            # Its icon takes the check's place: bold says which it is.
            font = action.font()
            font.setBold(True)
            action.setFont(font)
        action.setEnabled(built)
        action.setData(style)
        action.triggered.connect(partial(_chosen, choose, style))
        group.addAction(action)
        menu.addAction(action)
    return menu


def _chosen(choose: Callable[[str], None], style: str, _checked: bool = False) -> None:
    choose(style)


#: A style's picture: the fills of the cube's top, left and right faces
#: (None: unfilled) and its edges' color (None: no edges), mockup C's.
_STYLE_LOOKS: dict[str, tuple[tuple[QColor | None, ...], QColor | None]] = {
    "2dwireframe": ((None, None, None), QColor(230, 230, 230)),
    "wireframe": ((None, None, None), QColor(230, 230, 230)),
    "hidden": ((QColor(33, 40, 48),) * 3, QColor(230, 230, 230)),
    "shaded": ((QColor(224, 211, 184), QColor(191, 174, 143), QColor(156, 141, 115)), None),
    "shadededges": (
        (QColor(224, 211, 184), QColor(191, 174, 143), QColor(156, 141, 115)),
        QColor(28, 31, 36),
    ),
    "xray": (
        (QColor(224, 211, 184, 102), QColor(191, 174, 143, 102), QColor(156, 141, 115, 102)),
        QColor(230, 230, 230),
    ),
}
#: The cube's faces in a 16-unit box: top, left, right (mockup C).
_FACES = (
    ((8, 1.5), (14.5, 5), (8, 8.5), (1.5, 5)),
    ((1.5, 5), (8, 8.5), (8, 15), (1.5, 11.5)),
    ((8, 8.5), (14.5, 5), (14.5, 11.5), (8, 15)),
)


def style_icon(style: str, ratio: float = 2.0) -> QIcon:
    """A small cube drawn in ``style`` on model space's background."""
    side = round(STYLE_PICTURE * ratio)
    pixmap = QPixmap(side, side)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(QColor(33, 40, 48))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(STYLE_PICTURE / 16, STYLE_PICTURE / 16)
    fills, edge = _STYLE_LOOKS[style]
    order = (1, 2, 0)  # the sides, then the top over them
    for index in order:
        polygon = QPolygonF([QPointF(x, y) for x, y in _FACES[index]])
        fill = fills[index]
        painter.setBrush(fill if fill is not None else Qt.BrushStyle.NoBrush)
        if edge is None:
            painter.setPen(Qt.PenStyle.NoPen)
        else:
            pen = painter.pen()
            pen.setColor(edge)
            pen.setWidthF(0.8)
            painter.setPen(pen)
        painter.drawPolygon(polygon)
    painter.end()
    return QIcon(pixmap)
