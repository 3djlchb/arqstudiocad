"""The object snap menu, as AutoCAD's Shift + right-click one (milestone
02.16): at a point prompt, From and Mid Between 2 Points, then each object
snap for the next point only, then None. Choosing an item types its key on
the command line, so the command window shows it as typed."""

from collections.abc import Callable

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QMenu, QWidget

from arqstudiocad.i18n import tr
from arqstudiocad.points import NO_SNAP, SPATIAL_SNAPS
from arqstudiocad.ui.overlay import marker
from arqstudiocad.ui.viewport import snap_name

#: The icons' side, in logical pixels.
ICON = 16

#: The menu's groups, in AutoCAD's order: the point helpers, then the
#: snaps this application has; a separator between groups.
GROUPS: tuple[tuple[str, ...], ...] = (
    ("FROM", "M2P"),
    ("END", "MID"),
    ("INT", "APP", "EXT"),
    ("CEN", "GCE", "QUA", "TAN"),
    ("PER", "PAR", "NOD", "INS", "NEA"),
    (NO_SNAP,),
)


def marker_icon(kind: str, color: QColor, ratio: float = 1.0) -> QIcon:
    """AutoSnap's glyph for ``kind``, as the marker on the drawing."""
    pixmap = QPixmap(round(ICON * ratio), round(ICON * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(color, 1.2))
    rgba = (color.red(), color.green(), color.blue(), color.alpha())
    for stroke in marker(kind, (ICON / 2, ICON / 2), ICON / 2 - 2, rgba, 1.2):
        polygon = QPolygonF([QPointF(x, y) for x, y in stroke.points])
        if stroke.closed:
            painter.drawPolygon(polygon)
        else:
            painter.drawPolyline(polygon)
    painter.end()
    return QIcon(pixmap)


def item_name(key: str) -> str:
    """An item's text in the interface language."""
    names = {
        "FROM": tr("From"),
        "M2P": tr("Mid Between 2 Points"),
        NO_SNAP: tr("&None"),
    }
    return names.get(key) or snap_name(key)


def snap_menu(
    parent: QWidget,
    send: Callable[[str], None],
    spatial: bool = False,
    settings: Callable[[], object] | None = None,
) -> QMenu:
    """The menu; an item sends its key. ``spatial``: the point is read in
    space (ID in a 3D view), where only the snaps found there are offered.
    ``settings``, if given, opens Drafting Settings: the last item, Osnap
    Settings, as AutoCAD's."""
    menu = QMenu(parent)
    color = parent.palette().text().color()
    ratio = parent.devicePixelRatioF()
    for i, group in enumerate(GROUPS):
        if i:
            menu.addSeparator()
        for key in group:
            item = menu.addAction(item_name(key))
            item.setObjectName(key)
            if key not in ("FROM", "M2P", NO_SNAP):
                item.setIcon(marker_icon(key, color, ratio))
            item.setEnabled(not spatial or key in SPATIAL_SNAPS)
            item.triggered.connect(lambda _checked=False, k=key: send(k))
    if settings is not None:
        menu.addSeparator()
        item = menu.addAction(tr("&Osnap Settings…"))
        item.setObjectName("DSETTINGS")
        item.triggered.connect(lambda _checked=False: settings())
    return menu
