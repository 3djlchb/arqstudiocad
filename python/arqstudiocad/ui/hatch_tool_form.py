"""A palette's hatch tools in the interface (ADR 0070 D5, delivery 5c): their
pictures, what Palette Settings offers to make them of, and the properties of
one, as the mockup the maintainer approved on 2026-12-24.

Read with the first hatch tool or its page, not at start-up."""

import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QApplication, QFormLayout, QLineEdit

from arqstudiocad.commands.hatch import parse_color, typed_color
from arqstudiocad.core import CadColor, CadDocument, CadLayerInfo
from arqstudiocad.hatch_patterns import HatchPattern, bundled_patterns
from arqstudiocad.hatch_settings import GRADIENTS, Filling, GradientFill, HatchSettings, SolidFill
from arqstudiocad.i18n import tr
from arqstudiocad.tool_hatches import pattern_in, settings_of_tool, tool_with, with_pattern
from arqstudiocad.tool_palettes import ICON_SIZES, Tool, ToolHatch
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.color_picker import ColorPickerDialog, color_name, remember_color
from arqstudiocad.ui.hatch_fills import fill_icon
from arqstudiocad.ui.hatch_properties import (
    MANAGE,
    PICTURE,
    gradient_choices,
    larger_than_nothing,
    pattern_choices,
    percent_typed,
)
from arqstudiocad.ui.layers_panel import quick_color_choices, swatch
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.pattern_texts import BUNDLED, DRAWN, MINE, described, gradient_names

#: Asks for any other color.
MORE = "__more__"
#: The bundled patterns by their names, in capitals.
type Known = Mapping[str, HatchPattern]


def bundled() -> dict[str, HatchPattern]:
    return {pattern.name.upper(): pattern for pattern in bundled_patterns()}


def tool_icon(tool: Tool, sizes: QSize | tuple[QSize, ...], palette: QPalette) -> QIcon | None:
    """The picture of what ``tool`` fills with; None when its pattern is not
    here."""
    settings = settings_of_tool(tool, bundled(), HatchSettings())
    return None if settings is None else fill_icon(settings, sizes, palette)


#: The sizes a palette shows its tools in.
SIZES = tuple(QSize(side, side) for side in ICON_SIZES)


def says(tool: Tool) -> str:
    """What ``tool`` fills with, in words."""
    hatch = tool.hatch or ToolHatch()
    if hatch.fill == "pattern":
        pattern = pattern_in(tool, bundled())
        return tool.pattern if pattern is None else described(pattern)
    if hatch.fill == "gradient":
        return tr("Gradient: {name}", name=gradient_names()[hatch.gradient])
    if hatch.fill == "lines":
        return tr("Lines")
    color = parse_color(tool.color)
    return tr("Current color") if color is None else color_name(color)


def fillings(
    patterns: Sequence[tuple[str, HatchPattern]],
    solids: Sequence[SolidFill],
    gradients: Sequence[GradientFill],
) -> Iterator[tuple[str, str, str, Tool]]:
    """What a tool can be made of: its group, its name, another it is found
    by, and the tool. ``patterns`` have their groups; ``solids`` and
    ``gradients`` are the user's."""

    def one(group: str, name: str, filling: Filling, also: str = "") -> tuple[str, str, str, Tool]:
        return group, name, also, tool_with(filling, name)

    groups = {MINE: tr("Mine"), DRAWN: tr("In the drawing"), BUNDLED: tr("Bundled")}
    for group, pattern in patterns:
        name = described(pattern)
        yield one(groups.get(group, groups[BUNDLED]), name, pattern, pattern.name)
    names = gradient_names()
    for solid in solids:
        yield one(tr("Solids"), solid.name, solid)
    for index in range(1, 10):
        color = CadColor.from_index(index)
        name = color_name(color)
        yield one(tr("Solids"), name, SolidFill(name, color))
    for gradient in gradients:
        yield one(tr("Gradients"), gradient.name, gradient)
    usual = HatchSettings()
    for figure in GRADIENTS:
        name = names[figure]
        yield one(tr("Gradients"), name, GradientFill(name, figure, usual.colors))


@dataclass(frozen=True)
class FormHooks:
    """What the window gives the form."""

    #: The drawing in use, whose layers and colors are offered.
    document: Callable[[], CadDocument | None]
    patterns: Callable[[], list[tuple[str, HatchPattern]]]
    #: The hatch manager, with what is chosen in it.
    manage: Callable[[], Filling | None]
    #: Tells why something typed was not taken.
    told: Callable[[str], None]


class HatchToolForm:
    """The rows of a hatch ``tool`` in ``form``; each change makes another
    tool, given to ``changed``."""

    def __init__(
        self, form: QFormLayout, tool: Tool, hooks: FormHooks, changed: Callable[[Tool], None]
    ) -> None:
        self._form, self._hooks, self._changed = form, hooks, changed
        assert tool.hatch is not None
        self.tool, self.hatch = tool, tool.hatch
        fill = self.hatch.fill
        if fill == "pattern":
            self._pattern()
        if fill == "gradient":
            self._gradient()
        if fill != "solid":
            degrees = f"{format_number(tool.rotation)}°"
            self._typed("rotation", tr("Angle"), degrees, self._angle)
        if fill == "pattern":
            scale = "" if self.hatch.automatic else format_number(tool.scale)
            box = self._typed("scale", tr("Scale"), scale, self._scale)
            box.setPlaceholderText(tr("Automatic"))
        if fill == "lines":
            self._typed("spacing", tr("Spacing"), format_number(self.hatch.spacing), self._spacing)
        if fill != "gradient":
            by_layer = [(tr("ByLayer"), "ByLayer")]
            self._color("color", tr("Color"), tool.color, by_layer, self._set_color)
        if fill in ("pattern", "lines"):
            none = [(tr("None"), "")]
            self._color(
                "background",
                tr("Background color"),
                self.hatch.background,
                none,
                lambda color: self._give(background=color),
            )
        percent = self.hatch.transparency
        shown = tr("ByLayer") if percent is None else f"{percent} %"
        self._typed("transparency", tr("Transparency"), shown, self._transparency)
        self._layer()

    # Changes

    def _give(self, **values: Any) -> None:
        """Another tool, with ``values`` in its hatch."""
        self._changed(replace(self.tool, hatch=replace(self.hatch, **values)))

    def _set_color(self, color: str) -> None:
        self._changed(replace(self.tool, color=color))

    def _angle(self, typed: str) -> None:
        self._changed(replace(self.tool, rotation=self._number(typed.strip().removesuffix("°"))))

    def _scale(self, typed: str) -> None:
        if not typed.strip():
            self._changed(replace(self.tool, scale=1.0, hatch=replace(self.hatch, automatic=True)))
            return
        scale = self._size(typed)
        self._changed(replace(self.tool, scale=scale, hatch=replace(self.hatch, automatic=False)))

    def _spacing(self, typed: str) -> None:
        self._give(spacing=self._size(typed))

    def _transparency(self, typed: str) -> None:
        refused, percent = percent_typed(typed)
        if refused is not None:
            raise _RefusedError(refused)
        self._give(transparency=percent)

    @staticmethod
    def _number(typed: str) -> float:
        value = parse_number(typed)
        if value is None or not math.isfinite(value):
            raise ValueError(typed)
        return value

    def _size(self, typed: str) -> float:
        size = self._number(typed)
        if size <= 0:
            raise _RefusedError(larger_than_nothing())
        return size

    # Rows

    def _typed(self, name: str, label: str, value: str, take: Callable[[str], None]) -> QLineEdit:
        box = QLineEdit(value)
        box.setObjectName(name)

        def done() -> None:
            typed = box.text()
            if typed == value:
                return
            try:
                take(typed)
            except ValueError as error:
                box.setText(value)
                self._hooks.told(
                    str(error)
                    if isinstance(error, _RefusedError)
                    else tr("{text} is not a number.", text=typed)
                )

        box.editingFinished.connect(done)
        self._form.addRow(label, box)
        return box

    def _listed(self, name: str, label: str, box: Dropdown, chosen: Callable[[Any], None]) -> None:
        box.setObjectName(name)
        box.setMinimumContentsLength(12)
        box.setSizeAdjustPolicy(Dropdown.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.activated.connect(lambda row: chosen(box.itemData(row)))
        self._form.addRow(label, box)

    def _pattern(self) -> None:
        now = pattern_in(self.tool, bundled())
        box = Dropdown("palettes.hatch_pattern")
        box.setIconSize(PICTURE)
        for choice in pattern_choices(now, self._hooks.patterns):
            box.addItem(choice.icon or QIcon(), choice.label, choice.value)
        if now is None:
            box.insertItem(0, self.tool.pattern, None)
        box.setCurrentIndex(next((n for n in range(box.count()) if box.itemData(n) == now), 0))

        def chosen(value: object) -> None:
            if value == MANAGE:
                self._managed()
            elif isinstance(value, HatchPattern) and value != now:
                self._renamed(with_pattern(self.tool, value), now, value)

        self._listed("pattern", tr("Pattern"), box, chosen)

    def _renamed(self, tool: Tool, old: HatchPattern | None, new: HatchPattern) -> None:
        """A tool still called as its pattern is goes on being so."""
        if old is not None and tool.label == described(old):
            tool = replace(tool, label=described(new))
        self._changed(tool)

    def _managed(self) -> None:
        filling = self._hooks.manage()
        if filling is None:
            self._changed(self.tool)  # its list shows it again
            return
        if isinstance(filling, HatchPattern):
            self._renamed(
                with_pattern(self.tool, filling), pattern_in(self.tool, bundled()), filling
            )
            return
        made = tool_with(filling, self.tool.label)
        assert made.hatch is not None
        self._changed(
            replace(
                made,
                layer=self.tool.layer,
                hatch=replace(
                    made.hatch,
                    transparency=self.hatch.transparency,
                    islands=self.hatch.islands,
                ),
            )
        )

    def _gradient(self) -> None:
        first, second = (parse_color(color) for color in self.hatch.colors)
        usual = HatchSettings().colors
        pair = (first or usual[0], second or usual[1])
        box = Dropdown("palettes.hatch_gradient")
        box.setIconSize(PICTURE)
        for choice in gradient_choices(pair):
            box.addItem(choice.icon or QIcon(), choice.label, choice.value)
        box.setCurrentIndex(GRADIENTS.index(self.hatch.gradient))

        def chosen(value: object) -> None:
            if value == MANAGE:
                self._managed()
            else:
                self._give(gradient=value)

        self._listed("gradient", tr("Figure"), box, chosen)
        for n, label in enumerate((tr("First color"), tr("Second color"))):

            def give(color: str, n: int = n) -> None:
                one, other = self.hatch.colors
                self._give(colors=(one, color) if n else (color, other))

            self._color(f"color_{n + 1}", label, self.hatch.colors[n], [], give)

    def _color(
        self,
        name: str,
        label: str,
        now: str,
        first: Sequence[tuple[str, str]],
        chosen: Callable[[str], None],
    ) -> None:
        """A list of colors, each as it is typed; ``first`` are those before
        them, by their names."""
        box = Dropdown("palettes.hatch_color")
        box.setIconSize(QSize(14, 14))
        rows = list(first)
        if now and parse_color(now) is None:
            now = rows[0][1] if rows else ""
        if name == "color" and not now:
            rows.append((tr("Current color"), ""))
        rows += [(color_name(each), typed_color(each)) for each in quick_color_choices()]
        color = parse_color(now)
        if color is not None and all(typed != now for _label, typed in rows):
            rows.append((color_name(color), now))
        for says_it, typed in rows:
            each = parse_color(typed)
            plain = each is None or each.kind in ("bylayer", "byblock")
            box.addItem(QIcon() if each is None or plain else swatch(each), says_it, typed)
        box.addItem(tr("More colors…"), MORE)
        box.setCurrentIndex(next((n for n, row in enumerate(rows) if row[1] == now), 0))

        def picked(value: str) -> None:
            if value != MORE:
                chosen(value)
                return
            other = self._any_color(color)
            if other is None:
                self._changed(self.tool)
            else:
                chosen(typed_color(other))

        self._listed(name, label, box, picked)

    def _any_color(self, now: CadColor | None) -> CadColor | None:
        """The color chosen among all of them; None, given up."""
        parent = QApplication.activeModalWidget() or self._form.parentWidget()
        picker = ColorPickerDialog(now, document=self._hooks.document(), parent=parent)
        if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
            return None
        color = picker.selected_color()
        if isinstance(color, CadColor):
            remember_color(color)
            return color
        return None

    def _layer(self) -> None:
        document, now = self._hooks.document(), self.tool.layer
        layers: list[CadLayerInfo] = (
            [] if document is None else list(document.get_layers(count_objects=False))
        )
        box = Dropdown("palettes.hatch_layer")
        box.setIconSize(QSize(14, 14))
        box.addItem(tr("Current"), "")
        for layer in layers:
            box.addItem(swatch(layer.color), layer.name, layer.name)
        names = ["", *(layer.name for layer in layers)]
        if now not in names:  # of another drawing
            box.addItem(now, now)
            names.append(now)
        box.setCurrentIndex(names.index(now))
        self._listed(
            "layer",
            tr("Layer"),
            box,
            lambda name: self._changed(replace(self.tool, layer=name)),
        )


class _RefusedError(ValueError):
    """A number that cannot be the one of its row, and why."""


__all__ = ["SIZES", "FormHooks", "HatchToolForm", "fillings", "says", "tool_icon"]
