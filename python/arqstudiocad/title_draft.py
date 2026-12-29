"""A title block being written (ADR 0074 D13): a drawing of its own, apart from
the user's, on a paper of its size in millimeters. Its border is not drawn
there: it is the edge of that paper, and goes with it to the sheets."""

from collections.abc import Callable, Iterable
from dataclasses import replace
from itertools import pairwise
from typing import Final

from arqstudiocad.core import (
    CadApplication,
    CadBounds2,
    CadDocument,
    CadEntityInfo,
    CadLayout,
    CadLine,
    CadPage,
)
from arqstudiocad.i18n import tr
from arqstudiocad.sheet_templates import SheetTemplate, SheetTemplates, blank_sheet, sheet_alone
from arqstudiocad.title_blocks import (
    DATA,
    FRAME,
    LEAST,
    LINES,
    MOST,
    TEXTS,
    Said,
    Size,
    layers_for,
    said_of,
)
from arqstudiocad.title_placing import Title

#: What a new one measures.
USUAL: Final[Size] = (180.0, 50.0)
#: How high its letters are: those of what is fixed, and those of the data.
LETTERS, WRITTEN = 3.5, 5.0
#: The text style of ours, and its font.
STYLE: Final = "Title block"
#: How many millimeters a unit is, as INSUNITS numbers them.
MILLIMETERS: Final = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 14: 100.0}
NO_MARGINS = (0.0, 0.0, 0.0, 0.0)

type Point = tuple[float, float]


class TitleDraft:
    """One called ``name``: a copy of ``start``; the block ``start`` of the
    drawing ``of``; or an empty one. Raises ``CadError`` and ``ValueError``."""

    def __init__(
        self,
        app: CadApplication,
        name: str,
        start: Title | str | None = None,
        of: CadDocument | None = None,
    ) -> None:
        self._app = app
        if isinstance(start, Title):
            self.document, _ = sheet_alone(app, start.source, start.sheet.id, name)
        else:
            self.document = blank_sheet(app, (USUAL, NO_MARGINS), name)
        try:
            if isinstance(start, str):
                assert of is not None
                self._take_block(start, of)
            self.layers = layers_for(self.document)
            self._style()
        except BaseException:
            self.close()
            raise
        #: The steps it was made with are not undone.
        self._first = len(self.document.undo_history)
        self._kept = self._first, ""

    def _take_block(self, name: str, source: CadDocument) -> None:
        """Its objects, on a paper as large as they are."""
        document = self.document
        document.copy_block(name, source)
        info = document.block_info(name)
        units = 0 if info is None else info.units
        placed, _ = document.insert_block(name, (0.0, 0.0), MILLIMETERS.get(units, 1.0))
        ids, _ = document.explode_entities([placed])
        document.purge_blocks([name], nested=False)
        bounds = document.get_bounds()
        if not ids or bounds is None:
            raise ValueError(tr("There is nothing drawn in it."))
        size = bounds.max[0] - bounds.min[0], bounds.max[1] - bounds.min[1]
        if not all(LEAST <= side <= MOST for side in size):
            measures = " x ".join(f"{side:.4g}" for side in size)
            raise ValueError(tr("A title block cannot measure {size} mm.", size=measures))
        document.move_entities(ids, (-bounds.min[0], -bounds.min[1]))
        self._give_paper(size)

    def _style(self) -> None:
        if self.document.text_style(STYLE) is None:
            self.document.create_text_style(STYLE)
            style = self.document.text_style(STYLE)
            assert style is not None
            arial = style.replace(font_file="arial.ttf", font_family="Arial")
            self.document.set_text_style(STYLE, arial)
        self.document.set_current_text_style(STYLE)

    # What it is

    @property
    def sheet(self) -> CadLayout:
        return self.document.layouts[0]

    @property
    def size(self) -> Size:
        size = self.sheet.paper_size
        assert size is not None
        return size

    @property
    def strip(self) -> bool:
        said = said_of(self.document, self.sheet.id)
        return said is not None and said.strip

    @property
    def parts(self) -> list[CadEntityInfo]:
        return [each for each in self.document.get_entities() if each.kind != "VIEWPORT"]

    def part(self, part: int) -> CadEntityInfo | None:
        return next((each for each in self.parts if each.id == part), None)

    def is_datum(self, part: CadEntityInfo) -> bool:
        """Whether it is written on each sheet."""
        return part.text is not None and part.layer == DATA

    def corners(self) -> tuple[list[float], list[float]]:
        """Where its lines and its edges are, across and upward."""
        wide, high = self.size
        across, upward = [0.0, wide], [0.0, high]
        for each in self.parts:
            if isinstance(each.geometry, CadLine):
                for x, y in (each.geometry.start, each.geometry.end):
                    across.append(x)
                    upward.append(y)
        return across, upward

    def at(self, point: Point, near: float) -> int | None:
        """The part at ``point``: a text when it is over it."""
        for each in reversed(self.parts):
            box = None if each.text is None else each.bounds
            if box is not None and _within(box, point, near):
                return each.id
        return self.document.pick(point, near)

    # What is changed. Each is a step that is undone.

    def _step(self, does: Callable[[], object]) -> None:
        self.document.begin_group("TITLE")
        try:
            does()
        except BaseException:
            if self.document.in_group:
                self.document.cancel_group()
            raise
        self.document.end_group()

    def set_size(self, size: Size) -> None:
        """Another size; what is drawn stays where it is, from its lower left
        corner."""
        if not all(LEAST <= side <= MOST for side in size):
            raise ValueError(tr("From {least:g} to {most:g} mm.", least=LEAST, most=MOST))
        self._step(lambda: self._give_paper(size))

    def _give_paper(self, size: Size) -> None:
        self.document.change_page([self.sheet.id], CadPage(size, NO_MARGINS))

    def set_strip(self, strip: bool) -> None:
        said = replace(said_of(self.document, self.sheet.id) or Said(), strip=strip)
        self.document.set_sheet_title(self.sheet.id, said.text)

    def add_lines(self, points: Iterable[Point]) -> None:
        """One after another through ``points``."""
        self._on(LINES)
        there = list(points)
        self._step(
            lambda: [
                self.document.add_line(one, other) for one, other in pairwise(there) if one != other
            ]
        )

    def add_text(self, content: str, at: Point, datum: bool) -> int:
        self._on(DATA if datum else TEXTS)
        return self.document.add_text(content, at, WRITTEN if datum else LETTERS, 0.0)[0]

    def _on(self, layer: str) -> None:
        if self.document.current_layer.name != layer:
            self.document.set_current_layer(self.layers[layer])

    def move(self, part: int, by: Point) -> None:
        if by != (0.0, 0.0):
            self.document.move_entities([part], by)

    def remove(self, part: int) -> None:
        self.document.delete_entities([part])

    def set_line(self, part: int, start: Point, end: Point) -> None:
        self.document.set_entity_geometry(part, CadLine(start, end))

    def set_layer(self, part: int, layer: str) -> None:
        self.document.set_entity_layer([part], self.layers[layer])

    # Undoing, and keeping it

    @property
    def can_undo(self) -> bool:
        return len(self.document.undo_history) > self._first

    def undo(self) -> None:
        if self.can_undo:
            self.document.undo()

    def changed(self, name: str) -> bool:
        """Whether it is not as it was kept, or as it began."""
        return (len(self.document.undo_history), name) != self._kept

    def began(self, name: str) -> None:
        """It is called ``name`` from the start."""
        self._kept = self._first, name

    def save(self, titles: SheetTemplates, name: str, now: str) -> SheetTemplate:
        """Keeps it. Raises ``OSError`` and ``CadError``."""
        if self.sheet.name != name:
            self.document.rename_layout(self.sheet.id, name)
        return titles.save(self.document, name, now)

    def close(self) -> None:
        self._app.close_document(self.document.id)


def _within(bounds: CadBounds2, point: Point, near: float) -> bool:
    return all(
        low - near <= at <= high + near
        for low, at, high in zip(bounds.min, point, bounds.max, strict=True)
    )


__all__ = ["FRAME", "LINES", "STYLE", "TitleDraft"]
