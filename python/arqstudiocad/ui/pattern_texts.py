"""The hatch patterns' texts as the interface shows them (ADR 0070 D1): the
bundled ones have a name in English, which the drawing keeps, and here what
they are in the interface's language."""

from arqstudiocad.hatch_patterns import HatchPattern
from arqstudiocad.i18n import fold_name, tr

#: The groups that are no group of the file: every pattern, the user's and
#: those only the drawing has; and, of the colors and the gradients, those
#: that are not the user's.
ALL, MINE, DRAWN, BUNDLED = "all", "mine", "drawing", "bundled"


def group_names() -> dict[str, str]:
    """The groups of the bundled patterns, by the title they have in the
    file."""
    return {
        "Plain figures, sizes on paper": tr("Plain figures"),
        "Brickwork, blocks and stone, real sizes": tr("Brickwork, blocks and stone"),
        "Floors and paving, real sizes": tr("Floors and paving"),
        "Roofs and walls, real sizes": tr("Roofs and walls"),
        "Materials and ground, sizes on paper": tr("Materials and ground"),
        "John Hyslop": tr("By {name}", name="John Hyslop"),
    }


def described(pattern: HatchPattern) -> str:
    """What ``pattern`` is, as shown; its name when the file says nothing."""
    if pattern.group:
        return _bundled().get(pattern.name, pattern.description)
    return pattern.description or pattern.name


#: AutoCAD's patterns that some of ours stand in for, so that whoever looks
#: for one by the name they know finds it. Alike in what they show, not in
#: their numbers.
LOOKS_LIKE = {
    "LINES-45": ("ANSI31",),
    "LINES-HORIZONTAL": ("LINE",),
    "LINES-45-PAIRS": (
        "STEEL",
        "ANSI32",
    ),
    "GRID-SQUARE": ("NET",),
    "GRID-45": ("ANSI37",),
    "GRID-TRIANGLES": ("NET3",),
    "DOTS-STAGGERED": ("DOTS",),
    "DASHES": ("DASH",),
    "CROSSES": ("CROSS",),
    "SQUARES": ("SQUARE",),
    "ZIGZAG-LINES": ("ZIGZAG",),
    "BRICK-RUNNING": ("BRICK",),
    "BLOCK-RUNNING": ("AR-B816",),
    "STONE-ASHLAR": ("BRSTONE",),
    "TILE-HEXAGONS": (
        "HONEY",
        "HEX",
    ),
    "PARQUET-HERRINGBONE": ("AR-HBONE",),
    "PARQUET-BASKET": ("AR-PARQ1",),
    "PAVERS-HERRINGBONE": ("AR-HBONE",),
    "ROOF-SHINGLES": ("AR-RSHKE",),
    "CONCRETE": ("AR-CONC",),
    "SAND": ("AR-SAND",),
    "PEBBLES": ("GRAVEL",),
    "GROUND": ("EARTH",),
    "INSULATION-SOFT": ("INSUL",),
    "GLASS": ("AR-RROOF",),
    "GROUND-CLAY": ("CLAY",),
    "LAWN": ("GRASS",),
    "GROUND-WET": ("SWAMP",),
}


def _bundled() -> dict[str, str]:
    return {
        "LINES-45": tr("Slanted lines, any section"),
        "LINES-135": tr("Slanted lines, the other way"),
        "LINES-HORIZONTAL": tr("Horizontal lines"),
        "LINES-VERTICAL": tr("Vertical lines"),
        "LINES-45-PAIRS": tr("Slanted lines in pairs"),
        "LINES-45-DASHED": tr("Slanted dashes, each row between those of the next"),
        "LINES-45-MIXED": tr("Slanted lines, whole and dashed in turn"),
        "LINES-45-DASH-DOT": tr("Slanted lines of dashes and dots"),
        "GRID-SQUARE": tr("Square grid"),
        "GRID-45": tr("Square grid on its corner"),
        "GRID-TRIANGLES": tr("Triangles"),
        "DOTS-SQUARE": tr("Dots in rows"),
        "DOTS-STAGGERED": tr("Dots, each row between those of the next"),
        "DASHES": tr("Dashes, each row between those of the next"),
        "CROSSES": tr("Small crosses"),
        "SQUARES": tr("Separate squares"),
        "ZIGZAG-LINES": tr("Zigzag"),
        "CHEVRONS": tr("Pointed bands"),
        "WAVES": tr("Waves"),
        "CIRCLES-ROWS": tr("Circles"),
        "DIAMONDS": tr("Diamonds, taller than wide"),
        "BRICK-RUNNING": tr("Brick, half bond, 240x60"),
        "BRICK-RUNNING-JOINTS": tr("Brick, half bond, with its joints"),
        "BRICK-THIRD": tr("Brick, third bond"),
        "BRICK-STACK": tr("Brick, stack bond"),
        "BRICK-ENGLISH": tr("Brick, English bond"),
        "BRICK-FLEMISH": tr("Brick, Flemish bond"),
        "BRICK-HOLLOW": tr("Hollow brick in section"),
        "BLOCK-RUNNING": tr("Block, half bond, 400x200"),
        "BLOCK-RUNNING-JOINTS": tr("Block, half bond, with its joints"),
        "BLOCK-STACK": tr("Block, stack bond"),
        "STONE-ASHLAR": tr("Cut stone of several sizes"),
        "STONE-RUBBLE": tr("Rough stone"),
        "STONE-RUBBLE-JOINTS": tr("Rough stone with its joints"),
        "TILE-300": tr("Square tile, 300x300"),
        "TILE-600": tr("Square tile, 600x600"),
        "TILE-300-DIAGONAL": tr("Square tile on its corner, 300x300"),
        "TILE-300-RUNNING": tr("Square tile, half bond, 300x300"),
        "TILE-600X300": tr("Tile, 600x300"),
        "TILE-600X300-RUNNING": tr("Tile, third bond, 600x300"),
        "TILE-HEXAGONS": tr("Six-sided tile, 200 wide"),
        "TILE-OCTAGONS": tr("Eight-sided tile with small squares"),
        "MOSAIC": tr("Small square tile, 25x25"),
        "PARQUET-HERRINGBONE": tr("Parquet, herringbone, 350x70"),
        "PARQUET-BASKET": tr("Parquet in squares, 350x70"),
        "PARQUET-CHEVRON": tr("Parquet, chevron"),
        "PLANKS": tr("Floorboards, 1200x150"),
        "PLANKS-GRAIN": tr("Floorboards with their grain, 1200x150"),
        "DECKING": tr("Open boards, 140 with gaps of 10"),
        "PAVERS-HERRINGBONE": tr("Paving brick, herringbone, 200x100"),
        "PAVERS-BASKET": tr("Paving brick in squares, 200x100"),
        "COBBLES": tr("Cobblestones"),
        "PAVERS-GRASS": tr("Open pavers with grass"),
        "TACTILE-DOTS": tr("Tactile paving that warns"),
        "TACTILE-BARS": tr("Tactile paving that guides"),
        "TERRAZZO": tr("Terrazzo"),
        "ROOF-BARREL": tr("Curved roof tile"),
        "ROOF-PLAIN": tr("Flat roof tile, half bond, 180x120"),
        "ROOF-SCALES": tr("Roof tile with a round end"),
        "ROOF-SHINGLES": tr("Shingles"),
        "ROOF-CORRUGATED": tr("Corrugated sheet"),
        "ROOF-SEAM": tr("Metal roof with standing seams"),
        "SIDING": tr("Overlapped boards on a wall"),
        "WOOD-KNOTS": tr("Wood with its grain and knots"),
        "FENCE-MESH": tr("Wire fence"),
        "FENCE-CHAIN": tr("Chain-link fence, 50 mesh"),
        "FENCE-CHAIN-LIGHT": tr("Chain-link fence, 50 mesh, each wire a line"),
        "ROOF-THATCH": tr("Thatch"),
        "BAMBOO": tr("Bamboo canes side by side"),
        "BREEZE-BLOCK": tr("Openwork block with a round hole"),
        "CONCRETE": tr("Concrete"),
        "CONCRETE-REINFORCED": tr("Reinforced concrete"),
        "SAND": tr("Sand"),
        "MORTAR": tr("Mortar and plaster"),
        "PEBBLES": tr("Gravel"),
        "GROUND": tr("Natural ground"),
        "GROUND-FILL": tr("Filled ground"),
        "GROUND-ROCK": tr("Rock"),
        "WOOD-GRAIN": tr("Wood, along the grain"),
        "WOOD-END": tr("Wood, across the grain"),
        "PLYWOOD": tr("Plywood"),
        "INSULATION-SOFT": tr("Soft insulation"),
        "INSULATION-RIGID": tr("Rigid insulation"),
        "GLASS": tr("Glass seen from the front"),
        "MARBLE": tr("Marble"),
        "ASPHALT": tr("Asphalt"),
        "GROUND-CLAY": tr("Clay"),
        "STEEL-CHECKERED": tr("Checkered steel plate"),
        "LAWN": tr("Grass"),
        "GROUND-WET": tr("Wet ground"),
        "WATER": tr("Water"),
        "CARPET": tr("Carpet"),
        "WEAVE": tr("Woven fibre"),
        "BARBWIRE": tr("Barbed wire"),
        "BLOCKS-01": tr("Blocks of several sizes"),
        "BLOCKS-02": tr("Blocks of several sizes, in courses"),
        "BOX-OVERLAP": tr("Squares over crossed bands"),
        "BOXJOIN-01": tr("Squares joined by bars"),
        "BOXJOIN-02": tr("Squares joined by bars, one outline"),
        "CELTIC-01": tr("Celtic knot, slanted"),
        "CELTIC-02": tr("Celtic knot, square"),
        "CELTIC-03": tr("Squares linked by bands"),
        "CELTIC-04": tr("Diamonds linked by bands"),
        "HATCH-DOTS": tr("Hatch with round holes"),
        "HATCH-SQRS": tr("Hatch with square holes"),
        "HEXAGONS": tr("Hexagons, large and small"),
        "HEXJOIN-01": tr("Octagons joined by bars"),
        "HEXJOIN-02": tr("Octagons joined by bars, one outline"),
        "LATTICE-01": tr("Octagons and diamonds"),
        "LATTICE-02": tr("Lattice, bands one over the other"),
        "LATTICE-03": tr("Lattice, squares"),
        "LATTICE-04": tr("Lattice, woven at a slant"),
        "LATTICE-05": tr("Lattice of corners"),
        "LATTICE-06": tr("Lattice of corners and squares"),
        "LATTICE-07": tr("Lattice, woven"),
        "MAZE-01": tr("Maze"),
        "MAZE-02": tr("Maze, close"),
        "SCAFFOLD": tr("Scaffold"),
        "TRI-OVERLAP": tr("Triangles, one over the other"),
        "WEATHERBOARD": tr("Boards on a wall, 152 with an edge of 13"),
        "WIRE-FENCE": tr("Wire fence, hooked"),
    }


def alike(pattern: HatchPattern, typed: str) -> str:
    """The name in AutoCAD of one like ``pattern`` that begins as ``typed``,
    as its badge says it."""
    if not pattern.group:
        return ""
    names = LOOKS_LIKE.get(pattern.name, ())
    return next((f"≈ {name}" for name in names if fold_name(name).startswith(fold_name(typed))), "")


def gradient_names() -> dict[str, str]:
    """What each gradient is called, by its name in the files."""
    return {
        "LINEAR": tr("Linear"),
        "CYLINDER": tr("Cylindrical"),
        "INVCYLINDER": tr("Inverted cylindrical"),
        "SPHERICAL": tr("Spherical"),
        "INVSPHERICAL": tr("Inverted spherical"),
        "HEMISPHERICAL": tr("Hemispherical"),
        "INVHEMISPHERICAL": tr("Inverted hemispherical"),
        "CURVED": tr("Curved"),
        "INVCURVED": tr("Inverted curved"),
    }


def search_texts() -> dict[str, tuple[str, str, str, str]]:
    """What is said where each kind is searched: the hint and the name of
    the field, that nothing is found, and the group of all."""
    return {
        "pattern": (
            tr("Search: brick, wood, EARTH…"),
            tr("Search a pattern"),
            tr("No pattern with that name in this group."),
            tr("All patterns"),
        ),
        "gradient": (
            tr("Search by its name"),
            tr("Search a gradient"),
            tr("No gradient with that name in this group."),
            tr("All the gradients"),
        ),
        "solid": (
            tr("Search by its name"),
            tr("Search a color"),
            tr("No color with that name in this group."),
            tr("All the colors"),
        ),
    }
