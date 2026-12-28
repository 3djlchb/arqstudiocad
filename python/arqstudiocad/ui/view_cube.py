"""The view cube, the navigation bar and the viewport controls, over model
space (ADR 0050 D2, D3, D4).

Both are part of the viewport's overlay (ADR 0050 D5): filled polygons,
strokes and pictures in logical pixels, which either painter draws. The
cube is drawn from the view's own direction, taken from the core's
projected world axes, so it turns as the view turns. Clicks are tested here
too, against the same shapes: :func:`hit` says which control, if any, is
under a point.

What a control does is the viewport's: a :data:`Target` names it.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import Literal

from PySide6.QtCore import QSize
from PySide6.QtGui import QFont, QFontMetricsF, QImage

from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_icons import SMALL_ICON, mark_icon, navigation_icon
from arqstudiocad.ui.interface_font import scale
from arqstudiocad.ui.overlay import (
    RGBA,
    XY,
    Picture,
    Polygon,
    Stroke,
    circle,
    text_picture,
)
from arqstudiocad.ui.theme import Theme

type Vector = tuple[float, float, float]
#: The cube's directions other than the presets', an edge's or a bottom
#: corner's: from the model toward the viewer, of whole numbers.
type Look = tuple[int, int, int]
#: What a control does: a preset view, a direction (an edge or a bottom
#: corner of the cube), a menu, or one of the navigation bar's buttons.
type Target = (
    tuple[Literal["view", "menu"], str]
    | tuple[Literal["look"], Look]
    | tuple[Literal["home", "pan", "zoom", "orbit", "restore"], None]
)
#: The viewport controls' menus, in their order from the left (ADR 0050
#: D2), the tiled viewports' layouts last, in the current viewport only
#: (ADR 0052 D5).
MENUS = ("controls", "view", "style", "vports")

#: Half the cube's side, in logical pixels (a side of about 42, ADR 0050
#: D3: 30% smaller than at first, its compass too; maintainer, 2026-12-11).
CUBE_HALF = 21.0
#: The box the cube and its compass take, and its place from the
#: viewport's top right corner, in logical pixels (mockup C): close to the
#: right edge, not touching it.
CUBE_BOX = 120.0
CUBE_RIGHT = 6.0
CUBE_TOP = 8.0
#: The cube's center in its box.
CUBE_CENTER = (60.0, 55.0)
#: The compass ring's and its letters' radii, in half sides of the cube,
#: on the plane of the cube's bottom.
RING_RADIUS = 1.85
LETTER_RADIUS = 2.2
#: The ring's width and the compass letters' size, in logical pixels.
RING_WIDTH = 3.5
LETTER_TEXT = 10.0
#: The coordinate system selector under the cube, and the custom view
#: tag's row under it, kept even when it is hidden (ADR 0050 D3).
SELECTOR_TOP = CUBE_TOP + CUBE_BOX - 4.0
SELECTOR_HEIGHT = 18.0
TAG_TOP = SELECTOR_TOP + SELECTOR_HEIGHT + 2.0
TAG_HEIGHT = 24.0
#: The navigation bar, centred under the cube on the right, as mockup A's:
#: its top, under the custom view tag's row; its buttons' side and the
#: space round them.
BAR_TOP = TAG_TOP + TAG_HEIGHT + 12.0
BUTTON = 30.0
BAR_PADDING = 2.0
BAR_GAP = 2.0
#: A viewport too short for the bar under the cube (a tiled one, ADR 0052)
#: shows it beside the cube, on its left, at the cube's top, as mockup C's
#: fallback: this far from the cube's box, and kept this far from the
#: viewport's bottom.
BAR_BESIDE_GAP = 8.0
BAR_MARGIN = 8.0
#: The viewport controls: their top left corner, the room round each
#: bracket's words and between brackets, and their text's size, in logical
#: pixels (mockup C).
BRACKETS_AT = (8.0, 6.0)
BRACKET_PADDING = (4.0, 2.0)
BRACKET_GAP = 1.0
BRACKET_TEXT = 12.0
#: The brackets' words on a dark background, and when their menu is open or
#: the cursor is on them; then on a light one.
BRACKET_DARK = ((207, 214, 222, 255), (255, 255, 255, 255))
BRACKET_LIGHT = ((61, 67, 75, 255), (0, 0, 0, 255))
#: How opaque a tiled viewport's words are when it is not current (ADR
#: 0052 D4, mockup C's 0.7), 0 to 255.
DIM_ALPHA = 178
#: The side of the window drawn in the layouts' bracket, in logical pixels.
LAYOUTS_ICON = 13.0
#: The orange of what is current or the user's (ADR 0050 D1).
ORANGE = (255, 138, 31)
#: How opaque the current face's orange is (ADR 0050 D3), a hovered face's,
#: and a face otherwise, 0 to 255.
CURRENT_ALPHA = 166
HOVER_ALPHA = 115
FACE_ALPHA = 235
#: The radius of a top corner's dot, of the current one's, and how far a
#: click reaches round one, in logical pixels.
CORNER_DOT = 3.5
CURRENT_CORNER_DOT = 5.0
CORNER_REACH = 7.0
#: How far a click reaches round a compass letter, in logical pixels.
LETTER_REACH = 9.0
#: How wide a face's edge and corner zones are, in half sides: as AutoCAD's
#: ViewCube, each face is three by three zones, the middle its view, those
#: along a side the edge's and those at a corner the corner's.
EDGE_ZONE = 0.3
#: The custom view tag's text size, and the room round its words.
TAG_TEXT = 11.0
TAG_PADDING = 8.0


@dataclass(frozen=True)
class Face:
    """A face of the cube: the view it sets, its outward normal and the
    directions its name runs along and down, in world coordinates."""

    view: str
    normal: Vector
    across: Vector
    down: Vector


#: The faces, read as AutoCAD's ViewCube: the top from the front, the sides
#: upright from outside.
FACES = (
    Face("top", (0, 0, 1), (1, 0, 0), (0, -1, 0)),
    Face("bottom", (0, 0, -1), (1, 0, 0), (0, 1, 0)),
    Face("front", (0, -1, 0), (1, 0, 0), (0, 0, -1)),
    Face("back", (0, 1, 0), (-1, 0, 0), (0, 0, -1)),
    Face("left", (-1, 0, 0), (0, -1, 0), (0, 0, -1)),
    Face("right", (1, 0, 0), (0, 1, 0), (0, 0, -1)),
)
#: The top corners and the isometric view each sets.
CORNERS: dict[str, Vector] = {
    "swiso": (-1, -1, 1),
    "seiso": (1, -1, 1),
    "neiso": (1, 1, 1),
    "nwiso": (-1, 1, 1),
}
#: Each preset view's direction, from the model toward the viewer.
PRESET_DIRECTIONS: dict[str, Look] = {
    "top": (0, 0, 1),
    "bottom": (0, 0, -1),
    "front": (0, -1, 0),
    "back": (0, 1, 0),
    "left": (-1, 0, 0),
    "right": (1, 0, 0),
    "swiso": (-1, -1, 1),
    "seiso": (1, -1, 1),
    "neiso": (1, 1, 1),
    "nwiso": (-1, 1, 1),
}
#: The compass letters: where each points, in degrees from east, and the
#: view that looks from that side.
COMPASS = (("N", 90.0, "back"), ("E", 0.0, "right"), ("S", 270.0, "front"), ("W", 180.0, "left"))


@dataclass(frozen=True)
class Colors:
    """A theme's colors for the cube and the bar (mockup C)."""

    face: RGBA
    line: RGBA
    text: RGBA
    bar: RGBA
    border: RGBA
    hover: RGBA
    ring: RGBA


COLORS: dict[Theme, Colors] = {
    "dark": Colors(
        face=(58, 63, 71, FACE_ALPHA),
        line=(107, 116, 128, 255),
        text=(224, 224, 224, 255),
        bar=(43, 43, 46, 224),
        border=(70, 70, 76, 255),
        hover=(58, 58, 62, 255),
        ring=(138, 150, 163, 204),
    ),
    "light": Colors(
        face=(242, 241, 240, FACE_ALPHA),
        line=(159, 158, 157, 255),
        text=(61, 67, 75, 255),
        bar=(242, 241, 240, 235),
        border=(184, 183, 182, 255),
        hover=(226, 225, 224, 255),
        ring=(138, 150, 163, 204),
    ),
}


def face_names() -> dict[str, str]:
    """Each face's name, in capitals, in the interface language. Written as
    literal tr() calls so the translation test sees every one."""
    return {
        "top": tr("TOP"),
        "bottom": tr("BOTTOM"),
        "front": tr("FRONT"),
        "back": tr("BACK"),
        "left": tr("LEFT"),
        "right": tr("RIGHT"),
    }


def compass_letters() -> dict[str, str]:
    """The compass's letters in the interface language."""
    return {
        "N": tr("N"),
        "E": tr("E"),
        "S": tr("S"),
        "W": tr("W"),
    }


def look_target(direction: Look) -> Target:
    """What a click toward ``direction`` does: its preset view when it is
    one, else that direction."""
    for view, preset in PRESET_DIRECTIONS.items():
        if preset == direction:
            return ("view", view)
    return ("look", direction)


def button_tips() -> dict[str, str]:
    """The navigation bar's tooltips."""
    return {
        "home": tr("Home"),
        "pan": tr("Pan"),
        "zoom": tr("Zoom Realtime"),
        "orbit": tr("Orbit"),
    }


@dataclass(frozen=True)
class Basis:
    """The view's directions in world coordinates: screen right, screen up
    and toward the viewer."""

    right: Vector
    up: Vector
    toward: Vector

    @classmethod
    def from_axes(cls, axes: Sequence[XY]) -> "Basis":
        """From the core's projected world axes (``CadView.world_axes``):
        each axis's screen direction, y down."""
        right = _unit((axes[0][0], axes[1][0], axes[2][0]))
        up = _unit((-axes[0][1], -axes[1][1], -axes[2][1]))
        return cls(right, up, _unit(_cross(right, up)))

    def project(self, center: XY, p: Vector, scale: float = CUBE_HALF) -> XY:
        """Where point ``p`` of the cube (half side 1) is seen."""
        return (center[0] + _dot(p, self.right) * scale, center[1] - _dot(p, self.up) * scale)

    def direction(self, v: Vector) -> XY:
        """A logical pixel along ``v`` on screen: a face's text map."""
        return (_dot(v, self.right), -_dot(v, self.up))


@dataclass(frozen=True)
class Hit:
    """A control's place, a convex polygon or a circle round ``center``,
    and what a click there does."""

    target: Target
    polygon: tuple[XY, ...] = ()
    center: XY | None = None
    radius: float = 0.0
    tip: str = ""

    def contains(self, at: XY) -> bool:
        if self.center is not None:
            return math.hypot(at[0] - self.center[0], at[1] - self.center[1]) <= self.radius
        return _inside(self.polygon, at)


@dataclass
class Controls:
    """The cube and the bar as drawn: the overlay's items, and the
    controls' places, front first, for :func:`hit`."""

    items: list[Stroke | Polygon | Picture]
    hits: list[Hit]


@dataclass(frozen=True)
class State:
    """What the controls show: everything their look depends on."""

    width: int
    axes: tuple[XY, ...]
    view: str
    theme: Theme
    ratio: float
    background: tuple[int, int, int]
    hover: Target | None = None
    #: The named view shown, if any (ADR 0051): its name under the cube.
    named: str | None = None
    panning: bool = False
    #: Whether 3DORBIT orbits with the left button, its button lit.
    orbiting: bool = False
    #: Whether RTZOOM zooms with the left button, its button lit.
    zooming: bool = False
    cube: bool = True
    bar: bool = True
    #: The viewport controls' words, one per menu of :data:`MENUS`, as
    #: ``[-]``; none while they are hidden.
    brackets: tuple[str, ...] = ()
    #: The menu open now, its bracket lit.
    menu: str | None = None
    #: A tiled viewport not current (ADR 0052 D4): its words dimmed and
    #: nothing to click.
    dim: bool = False
    #: A tiled viewport's height, logical pixels; 0 for model space shown
    #: whole: the bar goes under the cube.
    height: int = 0


def cube_center(width: float) -> XY:
    """The cube's center in a viewport ``width`` logical pixels wide."""
    return (width - CUBE_RIGHT - CUBE_BOX + CUBE_CENTER[0], CUBE_TOP + CUBE_CENTER[1])


#: The navigation bar's height: its four buttons, their gaps and padding.
BAR_HEIGHT = 4 * BUTTON + 3 * BAR_GAP + 2 * BAR_PADDING


def under_cube(font: QFont | None = None) -> tuple[float, float, float, float]:
    """What is under the cube: the selector's height, the custom view tag's
    row's top and height, and the navigation bar's top. Today's, or larger
    with a larger interface font (ADR 0068 D3, D4)."""
    times = 1.0 if font is None else max(1.0, scale(font))
    selector, tag = SELECTOR_HEIGHT * times, TAG_HEIGHT * times
    top = SELECTOR_TOP + selector + (TAG_TOP - SELECTOR_TOP - SELECTOR_HEIGHT)
    return selector, top, tag, top + tag + (BAR_TOP - TAG_TOP - TAG_HEIGHT)


def bar_corner(width: float, height: float = 0, font: QFont | None = None) -> XY:
    """The navigation bar's top left corner in a viewport ``width`` by
    ``height`` logical pixels: under the cube, centred on it, where it fits
    (or the height is unknown, 0); else beside the cube on its left."""
    bar_top = under_cube(font)[3]
    if not height or height >= bar_top + BAR_HEIGHT + BAR_MARGIN:
        return (cube_center(width)[0] - BUTTON / 2 - BAR_PADDING, bar_top)
    right = width - CUBE_RIGHT - CUBE_BOX - BAR_BESIDE_GAP
    return (right - BUTTON - 2 * BAR_PADDING, CUBE_TOP)


def controls(state: State, font: QFont) -> Controls:
    """The cube, its compass and selector, and the navigation bar, as
    ``state`` says, in ``font``'s family."""
    out = Controls([], [])
    colors = COLORS[state.theme]
    if state.cube:
        _cube(out, state, colors, font)
    if state.bar:
        _bar(out, state, colors, font)
    if state.brackets:
        _brackets(out, state, font)
    # The cube's shapes were added back to front; a click takes the front.
    out.hits.reverse()
    return out


def _brackets(out: Controls, state: State, font: QFont) -> None:
    """The viewport controls top left, AutoCAD's ``[-][Top · Parallel]
    [2D Wireframe]``: words over the drawing, each opening its menu."""
    light = _lightness(state.background) > 127.5
    normal, lit = BRACKET_LIGHT if light else BRACKET_DARK
    if state.dim:
        normal = (*normal[:3], DIM_ALPHA)
    text_font = _label_font(font, BRACKET_TEXT, QFont.Weight.Normal)
    height = QFontMetricsF(text_font).height()
    (x, y), (px, py) = BRACKETS_AT, BRACKET_PADDING
    for menu, words in zip(MENUS, state.brackets, strict=False):
        if menu == "vports":
            on = state.menu == menu or state.hover == ("menu", menu)
            width = _layouts_bracket(out, (x + px, y + py), height, lit if on else normal, state)
            box = (
                (x, y),
                (x + width + 2 * px, y),
                (x + width + 2 * px, y + height + 2 * py),
                (x, y + height + 2 * py),
            )
            out.hits.append(Hit(("menu", menu), box, tip=tr("Viewports")))
            break
        width = QFontMetricsF(text_font).horizontalAdvance(words)
        on = state.menu == menu or state.hover == ("menu", menu)
        # A custom view's bracket starts with the custom mark (ADR 0050 D2).
        mark = 0.0
        if menu == "view" and (state.view not in PRESET_DIRECTIONS or state.named is not None):
            image = _mark_image("light" if light else "dark", state.ratio)
            if not image.isNull():
                top = y + py + (height - SMALL_ICON) / 2
                out.items.append(
                    Picture(image, (x + px, top), (SMALL_ICON, 0.0), (0.0, SMALL_ICON))
                )
                mark = SMALL_ICON + 3.0
        width += mark
        middle = (x + px + mark + (width - mark) / 2, y + py + height / 2)
        picture = text_picture(words, lit if on else normal, text_font, state.ratio, middle)
        if picture is not None:
            out.items.append(picture)
        box = (
            (x, y),
            (x + width + 2 * px, y),
            (x + width + 2 * px, y + height + 2 * py),
            (x, y + height + 2 * py),
        )
        if not state.dim:
            out.hits.append(Hit(("menu", menu), box))
        x += width + 2 * px + BRACKET_GAP


def _layouts_bracket(out: Controls, at: XY, height: float, color: RGBA, state: State) -> float:
    """The layouts' bracket, ``[▦▾]`` (mockup C): a window in four, an
    arrow, between brackets drawn as lines; returns its width."""
    x, y = at
    middle = y + height / 2
    half = LAYOUTS_ICON / 2
    top, bottom = middle - half, middle + half

    def bracket(left: float, inward: float) -> None:
        out.items.append(
            Stroke(
                ((left + inward, top), (left, top), (left, bottom), (left + inward, bottom)),
                color,
                1.2,
            )
        )

    bracket(x + 1.0, 3.0)
    left = x + 6.0
    window = (
        (left, top + 2),
        (left + LAYOUTS_ICON, top + 2),
        (left + LAYOUTS_ICON, bottom - 2),
        (left, bottom - 2),
    )
    out.items.append(Stroke(window, color, 1.5, closed=True))
    across = left + LAYOUTS_ICON / 2
    out.items.append(Stroke(((across, top + 2), (across, bottom - 2)), color, 1.5))
    out.items.append(Stroke(((left, middle), (left + LAYOUTS_ICON, middle)), color, 1.5))
    arrow = left + LAYOUTS_ICON + 3.0
    out.items.append(
        Polygon(
            ((arrow, middle - 1.5), (arrow + 6.0, middle - 1.5), (arrow + 3.0, middle + 2.0)), color
        )
    )
    end = arrow + 9.0
    bracket(end, -3.0)
    return end + 1.0 - x


def hit(hits: Sequence[Hit], at: XY) -> Hit | None:
    """The control under ``at``, if any."""
    for found in hits:
        if found.contains(at):
            return found
    return None


def _cube(out: Controls, state: State, colors: Colors, font: QFont) -> None:
    basis = Basis.from_axes(state.axes)
    center = cube_center(state.width)
    light = _lightness(state.background) > 127.5
    letter_color = (30, 30, 30, 255) if light else (230, 237, 243, 255)
    # The compass, under the cube.
    ring = tuple(
        basis.project(
            center,
            (
                math.cos(2 * math.pi * i / 48) * RING_RADIUS,
                math.sin(2 * math.pi * i / 48) * RING_RADIUS,
                -1.0,
            ),
        )
        for i in range(48)
    )
    out.items.append(Stroke(ring, colors.ring, RING_WIDTH, closed=True))
    letters = compass_letters()
    small = _font(font, LETTER_TEXT, QFont.Weight.DemiBold)
    for key, degrees, view in COMPASS:
        angle = math.radians(degrees)
        side = (math.cos(angle), math.sin(angle), 0.0)
        if _dot(side, basis.toward) < -0.9:
            continue  # right behind the cube, seen from its side
        at = basis.project(center, (side[0] * LETTER_RADIUS, side[1] * LETTER_RADIUS, -1.0))
        hovered = state.hover == ("view", view)
        color = (*ORANGE, 255) if hovered else letter_color
        picture = text_picture(letters[key], color, small, state.ratio, at)
        if picture is not None:
            out.items.append(picture)
        out.hits.append(Hit(("view", view), center=at, radius=LETTER_REACH))
    # The faces seen, back to front.
    names = face_names()
    faces = [f for f in FACES if _dot(f.normal, basis.toward) > 0.01]
    faces.sort(key=lambda f: _dot(f.normal, basis.toward))
    for face in faces:
        corners = tuple(
            basis.project(
                center,
                _add(face.normal, _scaled(face.across, a), _scaled(face.down, b)),
            )
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        )
        current = state.view == face.view
        hovered = state.hover == ("view", face.view)
        if current:
            fill: RGBA = (*ORANGE, CURRENT_ALPHA)
        elif hovered:
            fill = (*ORANGE, HOVER_ALPHA)
        else:
            fill = colors.face
        out.items.append(Polygon(corners, fill))
        zones = _zones(face, basis, center)
        for zone, target in zones:
            if state.hover == target and target != ("view", face.view):
                out.items.append(Polygon(zone, (*ORANGE, HOVER_ALPHA)))
        edge = (*ORANGE, 255) if current else colors.line
        out.items.append(Stroke(corners, edge, 1.0, closed=True))
        name = names[face.view]
        facing = _dot(face.normal, basis.toward)
        if facing > 0.05:
            size = min(0.34, 1.7 / (len(name) * 0.62)) * CUBE_HALF
            alpha = round(255 * min(1.0, facing * 2.2))
            picture = text_picture(
                name,
                (255, 255, 255, 255) if current else (*colors.text[:3], alpha),
                _font(font, size, QFont.Weight.Bold),
                state.ratio,
                basis.project(center, face.normal),
                basis.direction(face.across),
                basis.direction(face.down),
                outline=(0, 0, 0, 255) if current else None,
            )
            if picture is not None:
                out.items.append(picture)
        out.hits.extend(Hit(target, zone) for zone, target in zones)
    # The top corners: an isometric view each.
    for view, corner in CORNERS.items():
        if _dot(_unit(corner), basis.toward) < 0.3:
            continue
        at = basis.project(center, corner)
        current = state.view == view
        if current:
            out.items.append(Polygon(circle(at, CURRENT_CORNER_DOT), (*ORANGE, 255)))
        elif state.hover == ("view", view):
            out.items.append(Polygon(circle(at, CORNER_DOT), (*ORANGE, 255)))
        else:
            out.items.append(Polygon(circle(at, CORNER_DOT), (*colors.line[:3], 90)))
        out.hits.append(Hit(("view", view), center=at, radius=CORNER_REACH))
    if state.view not in PRESET_DIRECTIONS or state.named is not None:
        _custom_tag(out, state, center, font)
    # The coordinate system selector: the World system alone, for now.
    label = tr("WCS")
    selector_height = under_cube(font)[0]
    selector_font = _label_font(font, 11.0, QFont.Weight.Normal)
    width = QFontMetricsF(selector_font).horizontalAdvance(label) + 20.0
    left, top = center[0] - width / 2, SELECTOR_TOP
    pill = _rounded((left, top), (left + width, top + selector_height), selector_height / 2)
    out.items.append(Polygon(pill, colors.bar))
    out.items.append(Stroke(pill, colors.border, 1.0, closed=True))
    picture = text_picture(
        label, colors.text, selector_font, state.ratio, (center[0], top + selector_height / 2)
    )
    if picture is not None:
        out.items.append(picture)


def _zones(face: Face, basis: "Basis", center: XY) -> list[tuple[tuple[XY, ...], Target]]:
    """A face's three by three zones on screen, each with what a click
    there does: the middle sets the face's view, a side its edge's, a
    corner its corner's."""
    inner = 1.0 - EDGE_ZONE
    cuts = ((-1.0, -inner), (-inner, inner), (inner, 1.0))
    zones = []
    for i, (a0, a1) in enumerate(cuts):
        for j, (b0, b1) in enumerate(cuts):
            polygon = tuple(
                basis.project(
                    center,
                    _add(face.normal, _scaled(face.across, a), _scaled(face.down, b)),
                )
                for a, b in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))
            )
            # Toward the face, and its neighbour on each side reached.
            look = _add(face.normal, _scaled(face.across, i - 1), _scaled(face.down, j - 1))
            zones.append((polygon, look_target((round(look[0]), round(look[1]), round(look[2])))))
    return zones


def _custom_tag(out: Controls, state: State, center: XY, font: QFont) -> None:
    """Under the cube, an outlined pill with the custom mark: the view is
    none of the presets (ADR 0050 D3), or a named view, whose name it
    shows (ADR 0051)."""
    dark = _lightness(state.background) <= 127.5
    words = tr("Custom view") if state.named is None else state.named
    text_font = _label_font(font, TAG_TEXT, QFont.Weight.Normal)
    text_width = QFontMetricsF(text_font).horizontalAdvance(words)
    width = TAG_PADDING + SMALL_ICON + 5.0 + text_width + TAG_PADDING
    # Under the cube, but never past the viewport's right edge: the cube
    # is close to it, a view's name may be long.
    left = min(center[0] - width / 2, state.width - CUBE_RIGHT - width)
    _, row_top, row, _ = under_cube(font)
    top = row_top + 2.0
    height = row - 4.0
    pill = _rounded((left, top), (left + width, top + height), height / 2)
    out.items.append(Stroke(pill, (*ORANGE, 255), 1.0, closed=True))
    image = _mark_image("dark" if dark else "light", state.ratio)
    if not image.isNull():
        corner = (left + TAG_PADDING, top + (height - SMALL_ICON) / 2)
        out.items.append(Picture(image, corner, (SMALL_ICON, 0.0), (0.0, SMALL_ICON)))
    ink = (230, 237, 243, 255) if dark else (30, 30, 30, 255)
    middle = (left + TAG_PADDING + SMALL_ICON + 5.0 + text_width / 2, top + height / 2)
    picture = text_picture(words, ink, text_font, state.ratio, middle)
    if picture is not None:
        out.items.append(picture)


@cache
def _mark_image(theme: Theme, ratio: float) -> QImage:
    """The custom mark for drawing on model space: light on a dark
    background (``"dark"``), dark on a light one."""
    return mark_icon("custom", theme).pixmap(QSize(SMALL_ICON, SMALL_ICON), ratio).toImage()


def _bar(out: Controls, state: State, colors: Colors, font: QFont) -> None:
    buttons: tuple[Literal["home", "pan", "zoom", "orbit"], ...] = (
        "home",
        "pan",
        "zoom",
        "orbit",
    )
    tips = button_tips()
    width = BUTTON + 2 * BAR_PADDING
    height = len(buttons) * BUTTON + (len(buttons) - 1) * BAR_GAP + 2 * BAR_PADDING
    left, bar_top = bar_corner(state.width, state.height, font)
    frame = _rounded((left, bar_top), (left + width, bar_top + height), 5.0)
    out.items.append(Polygon(frame, colors.bar))
    out.items.append(Stroke(frame, colors.border, 1.0, closed=True))
    top = bar_top + BAR_PADDING
    for button in buttons:
        a, b = (left + BAR_PADDING, top), (left + BAR_PADDING + BUTTON, top + BUTTON)
        square = _rounded(a, b, 4.0)
        if (
            (button == "pan" and state.panning)
            or (button == "zoom" and state.zooming)
            or (button == "orbit" and state.orbiting)
        ):
            out.items.append(Polygon(square, (*ORANGE, 56)))
        elif state.hover == (button, None):
            out.items.append(Polygon(square, colors.hover))
        image = _icon_image(button, state.theme, state.ratio)
        if not image.isNull():
            corner = (a[0] + (BUTTON - SMALL_ICON) / 2, a[1] + (BUTTON - SMALL_ICON) / 2)
            out.items.append(Picture(image, corner, (SMALL_ICON, 0.0), (0.0, SMALL_ICON)))
        out.hits.append(Hit((button, None), square, tip=tips[button]))
        top += BUTTON + BAR_GAP


@cache
def _icon_image(button: str, theme: Theme, ratio: float) -> QImage:
    icon = navigation_icon(button, theme)
    return icon.pixmap(QSize(SMALL_ICON, SMALL_ICON), ratio).toImage()


def _font(base: QFont, pixels: float, weight: QFont.Weight) -> QFont:
    font = QFont(base)
    font.setPixelSize(max(1, round(pixels)))
    font.setWeight(weight)
    return font


def _label_font(base: QFont, pixels: float, weight: QFont.Weight) -> QFont:
    """A label's font: ``pixels`` with the system's font, in proportion with
    the interface's (ADR 0068 D3). The cube's own letters keep their size:
    they are part of its picture."""
    return _font(base, pixels * scale(base), weight)


def _rounded(a: XY, b: XY, r: float) -> tuple[XY, ...]:
    """A rectangle between ``a`` and ``b`` with corners of radius ``r``, as
    a convex polygon."""
    (x0, y0), (x1, y1) = a, b
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    points: list[XY] = []
    arcs = ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180))
    for cx, cy, start in arcs:
        for i in range(5):
            angle = math.radians(start + 90 * i / 4)
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return tuple(points)


def _inside(points: tuple[XY, ...], at: XY) -> bool:
    """Whether ``at`` is inside convex polygon ``points`` or on its edge."""
    if len(points) < 3:
        return False
    sign = 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1], strict=True):
        cross = (x1 - x0) * (at[1] - y0) - (y1 - y0) * (at[0] - x0)
        if cross == 0:
            continue
        if sign == 0:
            sign = cross
        elif (cross > 0) != (sign > 0):
            return False
    return True


def _lightness(rgb: tuple[int, int, int]) -> float:
    return sum(c * w for c, w in zip(rgb, (0.299, 0.587, 0.114), strict=True))


def _dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vector, b: Vector) -> Vector:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(v: Vector) -> Vector:
    length = math.sqrt(_dot(v, v))
    return v if length == 0 else (v[0] / length, v[1] / length, v[2] / length)


def _scaled(v: Vector, k: float) -> Vector:
    return (v[0] * k, v[1] * k, v[2] * k)


def _add(*vs: Vector) -> Vector:
    return (sum(v[0] for v in vs), sum(v[1] for v in vs), sum(v[2] for v in vs))
