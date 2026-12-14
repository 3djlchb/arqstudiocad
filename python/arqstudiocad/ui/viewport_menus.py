"""The viewport controls' menus (ADR 0050 D2): what ``[-]``, ``[view ·
projection]`` and ``[visual style]`` open over model space.

The brackets themselves are drawn by the viewport's overlay
(:mod:`arqstudiocad.ui.view_cube`); these are Qt popups, windows of their
own, so they open over the GPU's surface as the status bar's menus do.
What is not built yet shows disabled, marked "Coming later" (ADR 0050 D2):
Perspective and the visual styles other than wireframe. The view panel
lists the drawing's named views, its custom views, and saves the view
shown under a name (ADR 0051). The current viewport's fourth bracket opens
the twelve tiled viewport layouts (ADR 0052).
"""

from collections.abc import Callable, Sequence
from functools import partial

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from arqstudiocad.commands.views import view_titles
from arqstudiocad.core import CadDocument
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


def view_title(view: str, named: str | None = None) -> str:
    """A view's name, as menus show a preset's but without its
    accelerator; "Custom" for any other direction (ADR 0050 D2); the
    named view's own name while it is the one shown (ADR 0051)."""
    if named is not None:
        return named
    if view == "custom":
        return tr("Custom")
    return view_titles()[view].replace("&", "")


def bracket_words(view: str, style: str, named: str | None = None) -> tuple[str, str, str]:
    """The three brackets' words, AutoCAD's ``[-][Top · Parallel][2D
    Wireframe]``: the view is one of the presets, or the named view
    shown, the projection parallel until perspective is built."""
    projection = tr("{view} · Parallel", view=view_title(view, named))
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


def free_view_name(taken: Sequence[str]) -> str:
    """The first of View1, View2… that no view in ``taken`` has, as a new
    layer's name (names ignore case)."""
    names = {name.upper() for name in taken}
    number = 1
    while tr("View{number}", number=number).upper() in names:
        number += 1
    return tr("View{number}", number=number)


class ViewPanel(QMenu):
    """``[view · projection]``'s panel: the six orthographic views, the
    four isometric ones, the projection, the current ones checked; then
    the drawing's custom views (ADR 0051): a list to show one again and
    Create custom view, which saves the view shown under a name. A right
    click on the list renames or deletes the view in it. The ribbon's 3D
    Views keeps one and shows it again for the current viewport
    (:meth:`show_state`)."""

    #: A view was chosen, by the core's name.
    view_chosen = Signal(str)
    #: A named view was chosen, by its name.
    named_chosen = Signal(str)
    #: The view shown is to be saved under this name.
    save_requested = Signal(str)
    #: A named view is to be renamed: its name, then the new one.
    rename_requested = Signal(str, str)
    #: A named view is to be deleted, by its name.
    delete_requested = Signal(str)

    def __init__(
        self,
        current: str,
        parent: QWidget | None = None,
        named_views: Sequence[str] = (),
        named: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.show_state(current, named_views, named)

    def show_state(
        self, current: str, named_views: Sequence[str] = (), named: str | None = None
    ) -> None:
        """Shows ``current`` and the named views anew, in the interface's
        language: built again, as when it was made."""
        self.clear()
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
        self._names = tuple(named_views)
        self._custom_views(layout, named)
        action = QWidgetAction(self)
        action.setDefaultWidget(body)
        self.addAction(action)

    def _custom_views(self, layout: QVBoxLayout, named: str | None) -> None:
        """Mockup C's custom views: the list, with Not saved first, and
        Create custom view on its right; under them, the name being given
        while saving or renaming, with Save and Cancel."""
        layout.addWidget(_heading(tr("Custom views")))
        row = QHBoxLayout()
        row.setSpacing(6)
        #: The named views, after "Not saved": the one shown chosen.
        self.views = QComboBox()
        self.views.setAccessibleName(tr("Custom views"))
        self.views.addItem(tr("Not saved"), None)
        for name in self._names:
            self.views.addItem(name, name)
        self.views.setCurrentIndex(0 if named is None else self.views.findData(named))
        self.views.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.views.activated.connect(self._pick)
        self.views.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.views.customContextMenuRequested.connect(self._views_menu)
        list_view = self.views.view()
        list_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        list_view.customContextMenuRequested.connect(self._list_menu)
        row.addWidget(self.views)
        self.create_button = QToolButton()
        self.create_button.setText(tr("Create custom view"))
        self.create_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.create_button.clicked.connect(self._start_saving)
        # The view shown is already one of them: nothing new to save.
        self.create_button.setEnabled(named is None)
        self.create_button.setToolTip(
            tr("Saves the view shown, as seen and as zoomed, under a name")
            if named is None
            else tr("Already saved")
        )
        row.addWidget(self.create_button)
        layout.addLayout(row)
        #: The row that names a view: the name, Save and Cancel; hidden
        #: until Create custom view or Rename.
        self.naming = QWidget()
        naming = QHBoxLayout(self.naming)
        naming.setContentsMargins(0, 0, 0, 0)
        naming.setSpacing(6)
        self.name = QLineEdit()
        self.name.setAccessibleName(tr("View name"))
        self.name.textChanged.connect(self._name_changed)
        self.name.returnPressed.connect(self._save)
        naming.addWidget(self.name)
        self.save_button = QToolButton()
        self.save_button.setText(tr("Save"))
        self.save_button.clicked.connect(self._save)
        naming.addWidget(self.save_button)
        cancel = QToolButton()
        cancel.setText(tr("Cancel"))
        cancel.clicked.connect(self._stop_naming)
        naming.addWidget(cancel)
        self.naming.hide()
        layout.addWidget(self.naming)
        #: The named view being renamed; None while saving a new one.
        self.renaming: str | None = None

    def _choose(self, view: str) -> None:
        self.view_chosen.emit(view)
        self.close()

    def _pick(self, index: int) -> None:
        name = self.views.itemData(index)
        if name is not None:
            self.named_chosen.emit(name)
            self.close()

    def _start_saving(self) -> None:
        self.renaming = None
        self._start_naming(free_view_name(self._names))

    def start_renaming(self, name: str) -> None:
        """Names the named view ``name`` anew in the naming row."""
        self.renaming = name
        self._start_naming(name)

    def _start_naming(self, text: str) -> None:
        self.naming.show()
        self.name.setText(text)
        self._name_changed(text)
        self.name.selectAll()
        self.name.setFocus()
        self.adjustSize()

    def _stop_naming(self) -> None:
        self.naming.hide()
        self.renaming = None
        self.adjustSize()

    def _name_changed(self, text: str) -> None:
        """Save says Replace when the name is another named view's, which
        saving redefines, as AutoCAD's -VIEW Save; nothing to save while
        there is no name."""
        name = text.strip().upper()
        same = self.renaming is not None and name == self.renaming.upper()
        clash = name in {n.upper() for n in self._names} and not same
        saving = self.renaming is None
        self.save_button.setText(tr("Replace") if clash and saving else tr("Save"))
        # A rename never takes another view's name.
        self.save_button.setEnabled(bool(name) and (saving or not clash))

    def _save(self) -> None:
        name = self.name.text().strip()
        if not self.save_button.isEnabled() or not name:
            return
        if self.renaming is None:
            self.save_requested.emit(name)
        elif name != self.renaming:
            self.rename_requested.emit(self.renaming, name)
        self.close()

    def _views_menu(self, at: QPoint) -> None:
        name = self.views.currentData()
        if name is not None:
            self.named_view_menu(name).popup(self.views.mapToGlobal(at))

    def _list_menu(self, at: QPoint) -> None:
        list_view = self.views.view()
        name = list_view.indexAt(at).data(Qt.ItemDataRole.UserRole)
        if name is not None:
            self.views.hidePopup()
            self.named_view_menu(name).popup(list_view.mapToGlobal(at))

    def named_view_menu(self, name: str) -> QMenu:
        """A named view's right-click menu: Rename and Delete."""
        menu = QMenu(self)
        rename = menu.addAction(tr("&Rename"))
        rename.setData("rename")
        rename.triggered.connect(lambda: self.start_renaming(name))
        delete = menu.addAction(tr("&Delete"))
        delete.setData("delete")
        delete.triggered.connect(lambda: self._delete(name))
        return menu

    def _delete(self, name: str) -> None:
        self.delete_requested.emit(name)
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


#: A layout's picture, in logical pixels (mockup C's 50 by 32), and the
#: blue of its largest viewport, the one that becomes current.
LAYOUT_PICTURE = (50, 32)
_LARGEST = QColor(10, 155, 224, 89)


def layout_titles() -> dict[str, str]:
    """AutoCAD's twelve viewport layouts' names, in its order (ADR 0052 D3)."""
    return {
        "single": tr("Single"),
        "two-vertical": tr("Two: Vertical"),
        "two-horizontal": tr("Two: Horizontal"),
        "three-right": tr("Three: Right"),
        "three-left": tr("Three: Left"),
        "three-above": tr("Three: Above"),
        "three-below": tr("Three: Below"),
        "three-vertical": tr("Three: Vertical"),
        "three-horizontal": tr("Three: Horizontal"),
        "four-equal": tr("Four: Equal"),
        "four-right": tr("Four: Right"),
        "four-left": tr("Four: Left"),
    }


Tile = tuple[float, float, float, float]


def layout_of(tiles: Sequence[Tile]) -> str | None:
    """The layout whose viewports are ``tiles``, in any order, if any."""

    def key(found: Sequence[Tile]) -> list[tuple[int, ...]]:
        return sorted(tuple(round(v * 1e6) for v in tile) for tile in found)

    shown = key(tiles)
    for name in CadDocument.viewport_layouts():
        if key(CadDocument.viewport_layout_tiles(name)) == shown:
            return name
    return None


def layout_icon(layout: str, color: QColor, ratio: float = 2.0) -> QIcon:
    """``layout``'s viewports drawn as rectangles, the largest filled."""
    width, height = LAYOUT_PICTURE
    pixmap = QPixmap(round(width * ratio), round(height * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    tiles = CadDocument.viewport_layout_tiles(layout)
    largest = max(range(len(tiles)), key=lambda i: _area(tiles[i]) - i * 1e-9)
    painter = QPainter(pixmap)
    pen = painter.pen()
    stroke = QColor(color)
    stroke.setAlphaF(0.7)
    pen.setColor(stroke)
    pen.setWidthF(1.0)
    painter.setPen(pen)
    inner_w, inner_h = width - 2, height - 2
    for index, (x0, y0, x1, y1) in enumerate(tiles):
        # Y up on the unit square, down on the picture.
        rect = QRectF(
            1 + x0 * inner_w, 1 + (1 - y1) * inner_h, (x1 - x0) * inner_w, (y1 - y0) * inner_h
        )
        painter.setBrush(_LARGEST if index == largest else Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
    painter.end()
    return QIcon(pixmap)


def _area(tile: Tile) -> float:
    return (tile[2] - tile[0]) * (tile[3] - tile[1])


class LayoutsPanel(QMenu):
    """The layouts' bracket's panel (ADR 0052 D5, mockup C): the twelve
    layouts in three columns, each its picture over its name, the one
    shown checked."""

    #: A layout was chosen, by the core's name.
    layout_chosen = Signal(str)

    def __init__(self, current: str | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addWidget(_heading(tr("Viewports")))
        grid = QGridLayout()
        grid.setSpacing(4)
        #: The layouts' buttons, by name.
        self.buttons: dict[str, QToolButton] = {}
        color = self.palette().color(self.foregroundRole())
        for index, (name, title) in enumerate(layout_titles().items()):
            button = _button(title, name == current)
            button.setIcon(layout_icon(name, color))
            button.setIconSize(QSize(*LAYOUT_PICTURE))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.clicked.connect(partial(self._choose, name))
            grid.addWidget(button, index // 3, index % 3)
            self.buttons[name] = button
        layout.addLayout(grid)
        action = QWidgetAction(self)
        action.setDefaultWidget(body)
        self.addAction(action)

    def show_current(self, current: str | None) -> None:
        """Checks the layout shown now, ``current``, and only it; the
        pictures drawn again in the theme's text color."""
        color = self.palette().color(self.foregroundRole())
        for name, button in self.buttons.items():
            button.setChecked(name == current)
            button.setIcon(layout_icon(name, color))

    def _choose(self, name: str) -> None:
        self.close()
        self.layout_chosen.emit(name)
