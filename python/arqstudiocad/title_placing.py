"""Puts the title blocks and their frames on the sheets (ADR 0074 D13), and
takes them away. What somebody wrote in the data of a title block stays when it
changes, and what they drew in its place goes with it."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace

from arqstudiocad.core import (
    CadApplication,
    CadBounds2,
    CadChangeSet,
    CadDocument,
    CadError,
    CadLayout,
    CadLine,
)
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import Box
from arqstudiocad.sheet_templates import (
    SheetTemplate,
    TemplateTools,
    blank_sheet,
    opened,
    sheet_alone,
)
from arqstudiocad.title_blocks import (
    DATA,
    FRAME,
    Datum,
    Said,
    Size,
    draw_frame,
    find_title,
    frame_name,
    is_title,
    layers_for,
    rectangle,
    room_over,
    said_of,
    title_box,
)

#: What the block with the data is called while they are being copied.
LOOSE = "arqstudiocad_title_data"
#: How far a text may be from where it was put, in millimeters, and still be
#: taken for it.
NEAR = 0.05


def data_on(document: CadDocument, sheet: CadLayout) -> dict[int, Datum]:
    """The texts of the title block written on ``sheet`` that are written on
    each of its sheets, each with its place on it, in millimeters."""
    with in_front(document, sheet.id):
        corner = _corner(sheet)
        return {
            each.id: Datum(each.text.content, *_from(corner, each.text.anchor, sheet.unit))
            for each in document.get_entities()
            if each.text is not None and each.layer == DATA
        }


def _corner(sheet: CadLayout) -> tuple[float, float]:
    """The lower left corner of its paper, in its units."""
    paper = sheet.paper
    # Without the minus that a zero may have.
    return (0.0, 0.0) if paper is None else (paper.min[0] + 0.0, paper.min[1] + 0.0)


def _from(
    corner: tuple[float, float], point: tuple[float, float], unit: float
) -> tuple[float, float]:
    return (point[0] - corner[0]) * unit, (point[1] - corner[1]) * unit


@contextmanager
def in_front(document: CadDocument, layout: int) -> Iterator[None]:
    """Has ``layout`` in front while something is done on it."""
    before = document.front_layout
    document.bring_to_front(layout)
    try:
        yield
    finally:
        document.bring_to_front(before)


@dataclass(frozen=True, slots=True)
class Title:
    """A title block read, to be put on sheets: its drawing, open while it
    is."""

    title: SheetTemplate
    source: CadDocument
    sheet: CadLayout

    @property
    def size(self) -> Size:
        size = self.sheet.paper_size
        assert size is not None
        return size

    @property
    def strip(self) -> bool:
        said = said_of(self.source, self.sheet.id)
        return said is not None and said.strip


@contextmanager
def read(app: CadApplication, title: SheetTemplate) -> Iterator[Title]:
    """``title``, while it is needed. Raises ``CadError``."""
    with opened(app, title) as (source, sheet):
        if sheet.paper_size is None:
            raise CadError(tr("It has no paper."))
        yield Title(title, source, sheet)


def _sheet(document: CadDocument, layout: int) -> CadLayout:
    return next(each for each in document.layouts if each.id == layout)


def put(app: CadApplication, document: CadDocument, layout: int, title: Title) -> CadChangeSet:
    """Puts ``title`` on ``layout``, in the place of the one it has, with the
    frame of its paper: what was written in the data that both have stays, and
    so does anything else that somebody drew there. The block that the drawing
    has of it is made anew. Raises ``CadError``."""
    sheet = _sheet(document, layout)
    paper = sheet.paper_size
    if paper is None:
        raise CadError(tr("{layout} has no paper.", layout=sheet.name))
    was = said_of(document, layout)
    box = title_box(paper, title.size, title.strip)
    wide = box[1][0] - box[0][0]
    data = tuple(data_on(title.source, title.sheet).values())
    made = Said(
        title.title.name,
        title.title.own,
        title.strip,
        title.size[0],
        (wide, title.size[1]),
        paper,
        _corner(sheet),
        data=tuple(each._replace(x=each.x * wide / title.size[0]) for each in data),
    )
    with in_front(document, layout):
        written = _take_away(document, sheet, was, box)
        made = replace(made, frame=_put_frame(app, document, sheet, paper))
        made = replace(made, block=_put_block(app, document, sheet, title, made, box))
        _write(document, sheet, box, made, written)
        _forget_unused(document, was, made)
        return document.set_sheet_title(layout, made.text)


def take_off(document: CadDocument, layout: int) -> CadChangeSet:
    """Leaves ``layout`` without its title block and its frame."""
    sheet, was = _sheet(document, layout), said_of(document, layout)
    with in_front(document, layout):
        _take_away(document, sheet, was, None)
        _forget_unused(document, was, None)
        return document.set_sheet_title(layout, None)


def put_everywhere(
    app: CadApplication, document: CadDocument, layouts: Iterable[int], title: Title
) -> None:
    """Puts ``title`` on ``layouts``, and again on those that have it: they
    share its block. Raises ``CadError``."""
    for layout in dict.fromkeys((*layouts, *having(document, title.title))):
        put(app, document, layout, title)


def room_on(document: CadDocument, sheet: CadLayout) -> CadBounds2 | None:
    """What the viewports of ``sheet`` may fill: what is printed of its paper
    or, with a title block, what its frame leaves over it."""
    said, paper = said_of(document, sheet.id), sheet.paper_size
    if said is None or paper is None:
        return sheet.printable
    low, high = room_over(paper, said.size)
    if low[0] >= high[0] or low[1] >= high[1]:
        return None
    return CadBounds2(*_box_of(sheet, (low, high)))


def viewports_out(document: CadDocument, sheet: CadLayout) -> list[int]:
    """The viewports of ``sheet`` that are partly out of what they may
    fill."""
    room = room_on(document, sheet)
    if said_of(document, sheet.id) is None or room is None:
        return document.viewports_cut(sheet.id)
    near = NEAR / sheet.unit
    return [
        each.id
        for each in document.layout_viewports(sheet.id)
        if any(
            at - side / 2 < low - near or at + side / 2 > high + near
            for at, side, low, high in zip(
                each.center, (each.width, each.height), room.min, room.max, strict=True
            )
        )
    ]


def having(document: CadDocument, title: SheetTemplate) -> list[int]:
    """The layouts of ``document`` that have ``title``."""
    return [each.id for each in document.layouts if is_title(said_of(document, each.id), title)]


def templates_having(tools: TemplateTools, title: SheetTemplate) -> list[str]:
    """The user's templates that have ``title`` and can be read."""
    found = []
    for each in tools.library.own():
        with suppress(CadError), opened(tools.app, each) as (source, _):
            if having(source, title):
                found.append(each.name)
    return found


def change_templates(tools: TemplateTools, was: SheetTemplate, now: SheetTemplate) -> None:
    """Gives the user's templates that have ``was`` what it is ``now``.
    Raises ``OSError`` and ``CadError``."""
    for name in templates_having(tools, was):
        template = tools.library.find(name)
        assert template is not None
        with opened(tools.app, template) as (source, sheet), read(tools.app, now) as title:
            put(tools.app, source, sheet.id, title)
            tools.library.save(source, name, name)


def can_take(document: CadDocument, layout: int) -> bool:
    """Whether a title block can be put on ``layout`` without covering what
    somebody drew there: one of ours is replaced."""
    if said_of(document, layout) is not None:
        return True
    with in_front(document, layout):
        return all(each.kind == "VIEWPORT" for each in document.get_entities())


def follow_papers(tools: TemplateTools, document: CadDocument) -> None:
    """Puts each title block of ``document`` where it goes on the paper its
    sheet has now, with its frame. One that is not among those there are is
    moved as it is. Raises ``CadError``."""
    for layout in misplaced(document):
        title = find_title(tools, said_of(document, layout))
        if title is None:
            _move_along(tools.app, document, layout)
        else:
            with read(tools.app, title) as found:
                put(tools.app, document, layout, found)


def _move_along(app: CadApplication, document: CadDocument, layout: int) -> None:
    sheet, was = _sheet(document, layout), said_of(document, layout)
    assert was is not None and sheet.paper_size is not None
    paper = sheet.paper_size
    old, new = (title_box(each, was.size, False) for each in (was.paper, paper))
    with in_front(document, layout):
        ids = _references(document, was.block)
        there, here = _box_of(sheet, old, was.corner), _box_of(sheet, new)
        ids += [each for each in _inside(document, sheet, there) if each not in ids]
        _move(document, ids, there, here)
        _delete(document, _references(document, was.frame))
        frame = _put_frame(app, document, sheet, paper)
        now = replace(was, paper=paper, corner=_corner(sheet), frame=frame)
        _forget_unused(document, was, now)
        document.set_sheet_title(layout, now.text)


def misplaced(document: CadDocument) -> list[int]:
    """The layouts whose paper is not the one their title block was put on, or
    is not where it was."""
    found = []
    for each in document.layouts:
        said, paper = said_of(document, each.id), each.paper_size
        if said is not None and said.name and paper is not None:
            sides = zip((*said.paper, *said.corner), (*paper, *_corner(each)), strict=True)
            if any(abs(was - now) >= NEAR for was, now in sides):
                found.append(each.id)
    return found


def _references(document: CadDocument, block: str) -> list[int]:
    """Where ``block`` is on the sheet in front."""
    return document.find_block_references(block)[0] if block in document.block_names else []


def _delete(document: CadDocument, ids: list[int]) -> None:
    if ids:
        document.delete_entities(ids)


def _box_of(sheet: CadLayout, box: Box, corner: Size | None = None) -> Box:
    """``box`` of millimeters of its paper, in the units of ``sheet``; of the
    paper it had, whose corner was at ``corner``."""
    (x, y), unit = _corner(sheet) if corner is None else corner, sheet.unit
    (x0, y0), (x1, y1) = box
    return (x + x0 / unit, y + y0 / unit), (x + x1 / unit, y + y1 / unit)


def _inside(document: CadDocument, sheet: CadLayout, box: Box) -> list[int]:
    """What is drawn whole in ``box`` of the sheet in front, but viewports."""
    (x0, y0), (x1, y1) = box
    near = NEAR / sheet.unit
    return [
        each.id
        for each in document.get_entities()
        if each.kind != "VIEWPORT"
        and each.bounds is not None
        and x0 - near <= each.bounds.min[0]
        and y0 - near <= each.bounds.min[1]
        and each.bounds.max[0] <= x1 + near
        and each.bounds.max[1] <= y1 + near
    ]


def _move(document: CadDocument, ids: list[int], old: Box, new: Box) -> None:
    """Moves ``ids`` with the corner of the title block that stays: the lower
    right one."""
    x, y = new[1][0] - old[1][0], new[0][1] - old[0][1]
    if ids and (x or y):
        document.move_entities(ids, (x, y))


def _take_away(
    document: CadDocument, sheet: CadLayout, was: Said | None, new: Box | None
) -> dict[str, str]:
    """Takes ``was`` away from the sheet in front; what was written in each of
    its data. What else is drawn in its place goes with the corner of the
    ``new`` one."""
    if was is None or not was.name:
        return {}
    old = _box_of(sheet, title_box(was.paper, was.size, False), was.corner)
    for name in (was.block, was.frame):
        _delete(document, _references(document, name))
    corner = old[0]
    texts = [each for each in document.get_entities() if each.text is not None]
    written, gone = dict[str, str](), list[int]()
    for datum in was.data:
        for each in texts:
            assert each.text is not None
            x, y = _from(corner, each.text.anchor, sheet.unit)
            if each.id not in gone and abs(x - datum.x) < NEAR and abs(y - datum.y) < NEAR:
                if each.text.content != datum.name:
                    written[datum.name] = each.text.content
                gone.append(each.id)
                break
    _delete(document, gone)
    if new is not None:
        _move(document, _inside(document, sheet, old), old, _box_of(sheet, new))
    return written


def _put_frame(app: CadApplication, document: CadDocument, sheet: CadLayout, paper: Size) -> str:
    """Puts the frame of ``paper`` on the sheet in front; its block."""
    name = frame_name(paper)
    if name not in document.block_names:
        drawn = blank_sheet(app, (paper, (0.0, 0.0, 0.0, 0.0)), name)
        try:
            drawn.define_block(name, (0.0, 0.0), draw_frame(drawn, paper), "delete", units=0)
            document.copy_block(name, drawn)
        finally:
            app.close_document(drawn.id)
    _insert(document, sheet, name, _corner(sheet))
    return name


def _insert(document: CadDocument, sheet: CadLayout, name: str, at: Size) -> int:
    """Puts the block ``name`` on the sheet in front, on its layer."""
    # The current layer is left alone: changing it goes through all the drawing.
    placed, _ = document.insert_block(name, at, 1.0 / sheet.unit)
    document.set_entity_layer([placed], layers_for(document)[FRAME])
    return placed


def _put_block(
    app: CadApplication,
    document: CadDocument,
    sheet: CadLayout,
    title: Title,
    made: Said,
    box: Box,
) -> str:
    """Puts what is fixed of ``title`` in ``box`` of the sheet in front, and
    its data as loose texts; its block."""
    # Each width is another block: its lines are longer, not its letters.
    wide = made.size[0]
    name = title.title.name if abs(wide - made.width) < NEAR else f"{title.title.name} {wide:g}"
    there = name in document.block_names
    at = _box_of(sheet, box)[0]
    with _copy(app, title) as copy:
        ids = _stretched(copy, wide / made.width)
        data = [each for each in ids if copy.get_entity(each).layer == DATA]
        data = [each for each in data if copy.get_entity(each).text is not None]
        fixed = [each for each in ids if each not in data]
        copy.set_current_layer(layers_for(copy)[FRAME])
        fixed.append(rectangle(copy, ((0.0, 0.0), made.size)))
        copy.define_block(name, (0.0, 0.0), fixed, "delete", units=0)
        document.copy_block(name, copy, redefine=[name] if there else [])
        _insert(document, sheet, name, at)
        if data:
            copy.define_block(LOOSE, (0.0, 0.0), data, "delete", units=0)
            document.copy_block(LOOSE, copy)
            document.explode_entities([_insert(document, sheet, LOOSE, at)])
            document.purge_blocks([LOOSE])
    return name


@contextmanager
def _copy(app: CadApplication, title: Title) -> Iterator[CadDocument]:
    """A drawing with ``title`` alone, to be changed."""
    copy, _ = sheet_alone(app, title.source, title.sheet.id, title.title.name)
    try:
        yield copy
    finally:
        app.close_document(copy.id)


def _stretched(document: CadDocument, times: float) -> list[int]:
    """What is drawn on the sheet in front, but viewports, ``times`` as wide:
    lines are longer and what else there is keeps its size, moved to where it
    goes. What there is then."""
    ids = []
    for each in document.get_entities():
        if each.kind == "VIEWPORT":
            continue
        ids.append(each.id)
        if abs(times - 1.0) < 1e-9 or each.bounds is None:
            continue
        line = each.geometry
        if isinstance(line, CadLine):
            start, end = ((point[0] * times, point[1]) for point in (line.start, line.end))
            document.set_entity_geometry(each.id, CadLine(start, end))
            continue
        x0, x1 = each.bounds.min[0], each.bounds.max[0]
        if each.text is not None:
            at = each.text.anchor[0]
            document.move_entities([each.id], (at * (times - 1.0), 0.0))
        elif each.kind == "LWPOLYLINE":
            _stretch_polyline(document, each.id, times)
        else:
            document.move_entities([each.id], ((x0 + x1) / 2 * (times - 1.0), 0.0))
    return ids


def _stretch_polyline(document: CadDocument, polyline: int, times: float) -> None:
    corners = [each.point for each in document.grips([polyline]) if each.kind == "VTX"]
    for index, (x, y) in enumerate(corners):
        document.set_polyline_vertex(polyline, index, (x * times, y))


def _write(
    document: CadDocument, sheet: CadLayout, box: Box, made: Said, written: dict[str, str]
) -> None:
    """Writes again what was written in the data that ``made`` has too."""
    corner = _box_of(sheet, box)[0]
    for datum in made.data:
        text = written.get(datum.name)
        if text is None:
            continue
        for each in document.get_entities():
            if each.text is None or each.text.content != datum.name:
                continue
            x, y = _from(corner, each.text.anchor, sheet.unit)
            if abs(x - datum.x) < NEAR and abs(y - datum.y) < NEAR:
                document.set_text([each.id], content=text)
                break


def _forget_unused(document: CadDocument, was: Said | None, now: Said | None) -> None:
    """Takes away the blocks of ``was`` that nothing uses any more."""
    if was is None:
        return
    kept = () if now is None else (now.block, now.frame)
    names = [each for each in (was.block, was.frame) if each and each not in kept]
    unused = [each for each in names if each in document.unused_blocks]
    if unused:
        document.purge_blocks(unused, nested=False)


__all__ = [
    "Title",
    "can_take",
    "change_templates",
    "data_on",
    "follow_papers",
    "having",
    "in_front",
    "misplaced",
    "put",
    "put_everywhere",
    "read",
    "room_on",
    "take_off",
    "templates_having",
    "viewports_out",
]
