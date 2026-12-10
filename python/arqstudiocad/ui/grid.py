"""The grid's look (milestone 02.18): its minor and major lines' colors,
from the drawing's background, so the grid stays faint under the drawing
on a dark background or a light one, as AutoCAD's."""

Rgba = tuple[int, int, int, int]

#: How far each kind of line goes from the background towards the
#: contrasting color: the minor lines barely, the major ones twice as far.
MINOR_MIX = 0.12
MAJOR_MIX = 0.25


def grid_colors(background: tuple[int, int, int]) -> tuple[Rgba, Rgba]:
    """``(minor, major)``, opaque, on ``background``: towards white on a
    dark one, towards black on a light one (relative luminance, as the
    crosshair's contrast)."""
    r, g, b = background
    light = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 > 0.5
    target = 0 if light else 255

    def mix(amount: float) -> Rgba:
        red, green, blue = (round(c + (target - c) * amount) for c in background)
        return (red, green, blue, 255)

    return mix(MINOR_MIX), mix(MAJOR_MIX)
