"""What a palette's hatch tool makes (ADR 0070 D5, ADR 0058 D5): the tool of
a hatch, or of something to fill with, and how HATCH is set by a tool.
Nothing here is a window.

Read with the first hatch tool, not at start-up."""

import math
from collections.abc import Mapping
from dataclasses import replace

from arqstudiocad.commands.hatch import parse_color, typed_color
from arqstudiocad.core import CadColor, CadDocument, CadHatchLook
from arqstudiocad.hatch_patterns import HatchPattern, PatternLine, bundled_patterns
from arqstudiocad.hatch_settings import Filling, HatchSettings, starting_scale
from arqstudiocad.tool_palettes import HATCH, Tool, ToolHatch

#: The color of a tool's lines while nobody chose another: the layer's.
BY_LAYER = "ByLayer"


def tool_with(filling: Filling, label: str) -> Tool:
    """A tool that fills with ``filling``, in the colors of the layer the
    hatch goes to, the current one, at the scale that suits the pattern."""
    settings = HatchSettings(color=CadColor.by_layer())
    settings.fill_with(filling)
    return _tool(settings, label)


def tool_like(
    look: CadHatchLook, pattern: HatchPattern | None, document: CadDocument, label: str
) -> Tool:
    """A tool that makes hatches as ``look``, one of ``document`` with
    ``pattern``. A scale that is the one the pattern would start with there
    stays automatic, so that it suits other drawings too."""
    settings = HatchSettings()
    patterns = {}
    if pattern is not None:
        assert look.pattern is not None
        patterns[look.pattern[0].upper()] = pattern
    settings.match(look, patterns)
    if pattern is not None and settings.scale is not None:
        own = starting_scale(document, real=pattern.real is True)
        if math.isclose(own, settings.scale, rel_tol=1e-6):
            settings.scale = None
    return _tool(settings, label)


def _tool(settings: HatchSettings, label: str) -> Tool:
    pattern = settings.pattern if settings.kind == "pattern" else None
    own = pattern is not None and pattern not in bundled_patterns()
    hatch = ToolHatch(
        fill=settings.kind,
        automatic=settings.scale is None,
        about=pattern.description if own and pattern is not None else "",
        notes=pattern.comments if own and pattern is not None else (),
        lines=tuple(map(_numbers, pattern.lines)) if own and pattern is not None else (),
        spacing=settings.spacing,
        double=settings.double,
        gradient=settings.gradient,
        colors=(typed_color(settings.colors[0]), typed_color(settings.colors[1])),
        centered=settings.centered,
        background="" if settings.background is None else typed_color(settings.background),
        background_transparency=settings.background_transparency,
        transparency=settings.transparency,
        islands=settings.islands,
    )
    return Tool(
        HATCH,
        label=label,
        pattern="" if pattern is None else pattern.name,
        scale=1.0 if settings.scale is None else settings.scale,
        rotation=float(f"{math.degrees(settings.angle):.10g}"),
        layer=settings.layer or "",
        color="" if settings.color is None else typed_color(settings.color),
        hatch=hatch,
    )


def with_pattern(tool: Tool, pattern: HatchPattern) -> Tool:
    """``tool`` with ``pattern`` in place of the one it has, at the scale
    that suits it."""
    made = tool_with(pattern, "")
    assert made.hatch is not None and tool.hatch is not None
    hatch = replace(
        tool.hatch,
        fill="pattern",
        automatic=True,
        about=made.hatch.about,
        notes=made.hatch.notes,
        lines=made.hatch.lines,
    )
    return replace(tool, pattern=pattern.name, scale=1.0, hatch=hatch)


def pattern_in(tool: Tool, patterns: Mapping[str, HatchPattern]) -> HatchPattern | None:
    """The pattern of ``tool``: the one it keeps, which is not ours, or the
    one of ``patterns``, by their names in capitals."""
    hatch = tool.hatch
    if hatch is not None and hatch.lines:
        lines = tuple(
            PatternLine(angle, (x, y), along, across, tuple(dashes))
            for angle, x, y, along, across, *dashes in hatch.lines
        )
        return HatchPattern(tool.pattern, hatch.about, lines, comments=hatch.notes)
    return patterns.get(tool.pattern.upper())


def _numbers(line: PatternLine) -> tuple[float, ...]:
    return (line.angle, *line.base, line.along, line.across, *line.dashes)


def settings_of_tool(
    tool: Tool, patterns: Mapping[str, HatchPattern], last: HatchSettings
) -> HatchSettings | None:
    """How ``tool`` sets a hatch; how its areas are looked for is as in the
    ``last`` one. None when its pattern is not one of ``patterns``."""
    hatch = tool.hatch or ToolHatch()
    settings = replace(last)
    settings.kind = hatch.fill
    if hatch.fill == "pattern":
        settings.pattern = pattern_in(tool, patterns)
        if settings.pattern is None:
            return None
    settings.scale = None if hatch.automatic else tool.scale
    settings.angle = math.radians(tool.rotation)
    settings.spacing, settings.double = hatch.spacing, hatch.double
    settings.gradient, settings.centered = hatch.gradient, hatch.centered
    first, second = (parse_color(color) for color in hatch.colors)
    if first is not None and second is not None:
        settings.colors = (first, second)
    settings.color = parse_color(tool.color)
    settings.background = parse_color(hatch.background)
    settings.background_transparency = hatch.background_transparency
    settings.transparency = hatch.transparency
    settings.layer = tool.layer or None
    settings.islands = hatch.islands
    settings.origin = (0.0, 0.0)
    return settings


__all__ = [
    "BY_LAYER",
    "pattern_in",
    "settings_of_tool",
    "tool_like",
    "tool_with",
    "with_pattern",
]
