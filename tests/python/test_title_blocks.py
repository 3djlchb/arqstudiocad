"""One's own title blocks (ADR 0074 D13): what a drawing says of them, putting
them on sheets and changing them there."""

from dataclasses import replace
from pathlib import Path

import pytest

from arqstudiocad.core import CadApplication, CadBounds2, CadDocument, CadError, CadPage
from arqstudiocad.layout_making import DEFAULT_PAPER
from arqstudiocad.paths import sheet_template, title_blocks_template
from arqstudiocad.sheet_templates import SheetTemplate, SheetTemplates, TemplateTools
from arqstudiocad.template_draft import TemplateDraft
from arqstudiocad.title_blocks import (
    DATA,
    Datum,
    Said,
    every_title,
    find_title,
    frame_name,
    own_titles,
    said_of,
    title_box,
)
from arqstudiocad.title_draft import TitleDraft
from arqstudiocad.title_placing import (
    can_take,
    change_templates,
    follow_papers,
    having,
    misplaced,
    put,
    put_everywhere,
    read,
    room_on,
    take_off,
    templates_having,
    viewports_out,
)

A3, A2, A1 = (420.0, 297.0), (594.0, 420.0), (841.0, 594.0)
NO_MARGINS = (0.0, 0.0, 0.0, 0.0)


def tools_in(folder: Path, app: CadApplication | None = None) -> TemplateTools:
    return TemplateTools(
        app or CadApplication(),
        SheetTemplates(folder / "templates"),
        sheet_template("en"),
        title_blocks_template("en"),
    )


def made(
    tools: TemplateTools,
    name: str = "Office",
    size: tuple[float, float] = (100.0, 40.0),
    strip: bool = False,
) -> SheetTemplate:
    """One of the user's: a line up its middle, a text at each side of it."""
    draft = TitleDraft(tools.app, name)
    draft.set_size(size)
    draft.set_strip(strip)
    middle = size[0] / 2
    draft.add_lines([(middle, 0.0), (middle, size[1])])
    draft.add_text("Client", (5.0, 5.0), datum=False)
    draft.add_text("Who", (middle + 5.0, 5.0), datum=True)
    kept = draft.save(own_titles(tools), name, "")
    draft.close()
    return kept


def sheet_of(document: CadDocument, paper: tuple[float, float] = A3, name: str = "S") -> int:
    layout, _ = document.add_layout(name, paper, NO_MARGINS)
    document.bring_to_front(layout)
    return layout


def drawing(tools: TemplateTools) -> CadDocument:
    return tools.app.create_document("House")


def give(tools: TemplateTools, document: CadDocument, layout: int, title: SheetTemplate) -> None:
    with read(tools.app, title) as found:
        put(tools.app, document, layout, found)


def texts(document: CadDocument, layout: int) -> list[tuple[str, tuple[float, float]]]:
    """What is written on a sheet, and where."""
    document.bring_to_front(layout)
    return [
        (each.text.content, (round(each.text.anchor[0], 3), round(each.text.anchor[1], 3)))
        for each in document.get_entities()
        if each.text is not None
    ]


def blocks_on(document: CadDocument, layout: int) -> dict[str, CadBounds2 | None]:
    document.bring_to_front(layout)
    return {
        dict(each.details)["Block name"]: each.bounds
        for each in document.get_entities()
        if each.kind == "INSERT"
    }


def write(document: CadDocument, layout: int, what: str, instead_of: str) -> None:
    document.bring_to_front(layout)
    (one,) = (
        each.id
        for each in document.get_entities()
        if each.text is not None and each.text.content == instead_of
    )
    document.set_text([one], content=what)


# What a drawing says


def test_what_is_said_is_read_again_and_what_is_not_is_left() -> None:
    data = (Datum("x", 1.0, 2.5),)
    size, corner = (564.0, 28.0), (-7.0, -8.5)
    said = Said("Cajetín", True, True, 390.0, size, A2, corner, "b", "f", data)
    assert Said.read(said.text) == said
    assert Said.read(Said(strip=True).text) == Said(strip=True)
    for wrong in (None, "", "{", "3", "[]", '["a"]', said.text.replace("390.0", '"x"')):
        assert Said.read(wrong) is None, wrong
    fields = said.text[1:-1]
    assert Said.read(f"[{fields}, 1]") is None
    assert Said.read(said.text.replace('"Cajetín"', "3").replace('"Cajet\\u00edn"', "3")) is None
    assert Said.read(said.text.replace("[564.0, 28.0]", "[564.0]")) is None


def test_the_place_of_one_is_in_the_frame() -> None:
    assert title_box(A3, (180.0, 42.0), False) == ((230.0, 10.0), (410.0, 52.0))
    assert title_box(A3, (180.0, 42.0), True) == ((20.0, 10.0), (410.0, 52.0))
    assert title_box(A3, (900.0, 42.0), False) == ((20.0, 10.0), (410.0, 52.0))
    assert frame_name(A3) == "Frame A3" and frame_name((297.0, 420.0)) == "Frame 297 x 420"


def test_the_users_come_before_ours(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office = made(tools)
    names = [(each.name, each.own) for each in every_title(tools)]
    assert names == [
        ("Office", True),
        ("Title block", False),
        ("Title block along the foot", False),
    ]
    assert (tmp_path / "templates" / "title_blocks" / "Office.dwg").is_file()
    assert tools.library.own() == [], "they are no templates"
    assert find_title(tools, Said("OFFICE", True)) == office
    assert find_title(tools, Said("Office")) is None and find_title(tools, None) is None
    assert every_title(TemplateTools(tools.app, SheetTemplates(), Path())) == []


# On a sheet


def test_it_is_put_in_the_corner_with_the_frame(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)
    document.bring_to_front(None)
    layer = document.current_layer.id
    give(tools, document, layout, office)
    assert document.front_layout is None and document.current_layer.id == layer
    blocks = blocks_on(document, layout)
    assert set(blocks) == {"Frame A3", "Office"} == set(document.block_names)
    frame, title = blocks["Frame A3"], blocks["Office"]
    assert frame is not None and title is not None
    assert frame.min == pytest.approx((20.0, 5.0)) and frame.max == pytest.approx((410.0, 292.0))
    assert title.min == pytest.approx((310.0, 10.0)) and title.max == pytest.approx((410.0, 50.0))
    # The data alone are texts of the sheet, over the block.
    assert texts(document, layout) == [("Who", (365.0, 15.0))]
    assert document.get_entities()[-1].layer == DATA
    said = said_of(document, layout)
    data, size = (Datum("Who", 55.0, 5.0),), (100.0, 40.0)
    none = (0.0, 0.0)
    assert said == Said("Office", True, False, 100.0, size, A3, none, "Office", "Frame A3", data)
    assert having(document, office) == [layout]


def test_it_is_one_step_that_is_undone(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)
    before = document.undo_history
    document.begin_group("PAGESETUP")
    give(tools, document, layout, office)
    document.end_group()
    assert len(document.undo_history) == len(before) + 1
    document.undo()
    assert document.get_entities() == [] and document.block_names == []
    assert said_of(document, layout) is None
    document.redo()
    assert said_of(document, layout) is not None and len(document.get_entities()) == 3


def test_what_was_written_stays_and_what_was_drawn_goes_with_it(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)
    give(tools, document, layout, office)
    write(document, layout, "Ana", "Who")
    stamp, _ = document.add_line((320.0, 30.0), (330.0, 35.0))
    far, _ = document.add_line((100.0, 100.0), (120.0, 110.0))
    # Another title block with data of that name, elsewhere.
    other = made(tools, "Other", (120.0, 60.0))
    give(tools, document, layout, other)
    assert texts(document, layout) == [("Ana", (355.0, 15.0))]
    assert set(document.block_names) == {"Frame A3", "Other"}, "nothing else had it"
    # On another paper.
    document.change_page([layout], _page(A2))
    assert misplaced(document) == [layout]
    follow_papers(tools, document)
    assert misplaced(document) == [] and set(document.block_names) == {"Frame A2", "Other"}
    assert texts(document, layout) == [("Ana", (529.0, 15.0))]
    lines = {each.id: each.bounds for each in document.get_entities() if each.kind == "LINE"}
    moved, still = lines[stamp], lines[far]
    assert moved is not None and still is not None
    assert moved.min == pytest.approx((494.0, 30.0)) and still.min == pytest.approx((100.0, 100.0))
    # Without any, the frame goes too, and nobody else's work.
    take_off(document, layout)
    assert document.block_names == [] and said_of(document, layout) is None
    assert {each.id for each in document.get_entities()} == {stamp, far}


def _page(
    paper: tuple[float, float], margins: tuple[float, float, float, float] = NO_MARGINS
) -> CadPage:
    return CadPage(paper, margins)


@pytest.mark.parametrize("there", [True, False])
def test_other_margins_leave_it_where_it_was_on_the_paper(tmp_path: Path, there: bool) -> None:
    """The origin of a sheet is the corner of what is printed: it moves."""
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)
    give(tools, document, layout, office)
    write(document, layout, "Ana", "Who")
    document.add_line((320.0, 30.0), (330.0, 35.0))
    if not there:
        office.path.unlink()
    document.change_page([layout], _page(A3, (7.0, 8.0, 9.0, 10.0)))
    sheet = next(each for each in document.layouts if each.id == layout)
    assert sheet.paper is not None and sheet.paper.min == pytest.approx((-7.0, -8.0))
    assert misplaced(document) == [layout]
    follow_papers(tools, document)
    assert misplaced(document) == []
    blocks = blocks_on(document, layout)
    frame, title = blocks["Frame A3"], blocks["Office"]
    assert frame is not None and frame.max == pytest.approx((403.0, 284.0))
    assert title is not None and title.min == pytest.approx((303.0, 2.0))
    assert texts(document, layout) == [("Ana", (358.0, 7.0))]
    (stamp,) = (each.bounds for each in document.get_entities() if each.kind == "LINE")
    assert stamp is not None and stamp.min == pytest.approx((313.0, 22.0))


def test_a_text_that_was_moved_is_left_where_it_is(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)
    give(tools, document, layout, office)
    (text,) = (each.id for each in document.get_entities() if each.text is not None)
    document.set_text([text], content="Ana")
    document.move_entities([text], (0.0, 100.0))
    give(tools, document, layout, office)
    assert texts(document, layout) == [("Ana", (365.0, 115.0)), ("Who", (365.0, 15.0))]


def test_a_strip_is_as_wide_as_the_frame(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    strip = made(tools, "Strip", (390.0, 20.0), strip=True)
    document = drawing(tools)
    small, large = sheet_of(document, A3), sheet_of(document, A2, "L")
    for layout in (small, large):
        give(tools, document, layout, strip)
    assert set(blocks_on(document, small)) == {"Frame A3", "Strip"}
    blocks = blocks_on(document, large)
    assert set(blocks) == {"Frame A2", "Strip 564"}
    title = blocks["Strip 564"]
    assert title is not None and title.min == pytest.approx((20.0, 10.0))
    assert title.max == pytest.approx((584.0, 30.0))
    # Its lines are farther apart, and its data go with them.
    assert texts(document, small) == [("Who", (220.0, 15.0))]
    ((who, at),) = texts(document, large)
    assert who == "Who" and at == pytest.approx((20 + 200 * 564 / 390, 15.0), abs=1e-3)
    write(document, large, "Ana", "Who")
    give(tools, document, large, strip)
    assert [what for what, _ in texts(document, large)] == ["Ana"], "it is found there"
    copy = tools.app.create_document("copy")
    copy.copy_block("Strip 564", document)
    ids, _ = copy.explode_entities([copy.insert_block("Strip 564", (0.0, 0.0))[0]])
    (line,) = (each for each in copy.get_entities(ids) if each.kind == "LINE")
    assert line.bounds is not None and line.bounds.min == pytest.approx((282.0, 0.0))
    letters = [each.text.height for each in copy.get_entities(ids) if each.text is not None]
    assert letters == [3.5]


def test_every_kind_of_object_is_stretched(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    draft = TitleDraft(tools.app, "Strip")
    draft.set_size((390.0, 20.0))
    draft.set_strip(True)
    draft.document.add_polyline([((39.0, 5.0), 0.0), ((78.0, 5.0), 0.0), ((78.0, 9.0), 0.0)])
    draft.document.add_circle((195.0, 10.0), 5.0)
    strip = draft.save(own_titles(tools), "Strip", "")
    draft.close()
    document = drawing(tools)
    give(tools, document, sheet_of(document, A2), strip)
    copy = tools.app.create_document("copy")
    copy.copy_block("Strip 564", document)
    ids, _ = copy.explode_entities([copy.insert_block("Strip 564", (0.0, 0.0))[0]])
    boxes = {each.kind: each.bounds for each in copy.get_entities(ids)}
    first, _border = (each.bounds for each in copy.get_entities(ids) if each.kind == "LWPOLYLINE")
    assert first is not None
    assert first.min == pytest.approx((56.4, 5.0)) and first.max == pytest.approx((112.8, 9.0))
    circle = boxes["CIRCLE"]
    assert circle is not None and circle.min == pytest.approx((277.0, 5.0))
    assert circle.max == pytest.approx((287.0, 15.0)), "as large as it was"


def test_changing_one_changes_every_sheet_that_has_it(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    first, second = sheet_of(document), sheet_of(document, A2, "L")
    plain = sheet_of(document, A2, "P")
    for layout in (first, second):
        give(tools, document, layout, office)
    write(document, second, "Eva", "Who")
    with read(tools.app, office) as found:
        draft = TitleDraft(tools.app, "Office", found)
    draft.set_size((120.0, 40.0))
    draft.add_text("When", (5.0, 30.0), datum=True)
    now = draft.save(own_titles(tools), "Studio", "Office")
    draft.close()
    assert [each.name for each in own_titles(tools).own()] == ["Studio"]
    with read(tools.app, now) as found:
        assert found.sheet.name == "Studio"
    with read(tools.app, now) as found:
        put_everywhere(tools.app, document, having(document, office), found)
    assert having(document, office) == [] and having(document, now) == [first, second]
    assert "Office" not in document.block_names and "Studio" in document.block_names
    assert texts(document, first) == [("Who", (345.0, 15.0)), ("When", (295.0, 40.0))]
    assert texts(document, second) == [("Eva", (519.0, 15.0)), ("When", (469.0, 40.0))]
    assert texts(document, plain) == []
    # Given to one, those that share its block are put again.
    now = made(tools, "Studio", (80.0, 40.0))
    with read(tools.app, now) as found:
        put_everywhere(tools.app, document, [plain], found)
    for layout in (first, second, plain):
        said = said_of(document, layout)
        assert said is not None and said.size == (80.0, 40.0)


def test_the_users_templates_change_too(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office = made(tools)
    for name, title in (("Plan", office), ("Plain", None)):
        draft = TemplateDraft(tools, name, DEFAULT_PAPER)
        draft.set_title(title)
        tools.library.save(draft.document, name)
        draft.close()
    assert templates_having(tools, office) == ["Plan"]
    now = made(tools, "Studio", (80.0, 40.0))
    change_templates(tools, office, now)
    assert templates_having(tools, office) == [] and templates_having(tools, now) == ["Plan"]
    assert tools.app.document_ids() == [], "nothing is left open"


def test_one_that_is_not_there_any_more_is_moved_as_it_is(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)
    give(tools, document, layout, office)
    write(document, layout, "Ana", "Who")
    office.path.unlink()
    document.change_page([layout], _page(A1))
    follow_papers(tools, document)
    assert set(document.block_names) == {"Frame A1", "Office"}
    title = blocks_on(document, layout)["Office"]
    assert title is not None and title.max == pytest.approx((831.0, 50.0))
    assert texts(document, layout) == [("Ana", (786.0, 15.0))] and misplaced(document) == []


def test_it_is_not_put_over_what_somebody_drew(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)
    document.add_viewports([((20.0, 20.0), (300.0, 200.0))])
    assert can_take(document, layout)
    line, _ = document.add_line((0.0, 0.0), (5.0, 5.0))
    assert not can_take(document, layout)
    document.delete_entities([line])
    give(tools, document, layout, office)
    document.add_line((0.0, 0.0), (5.0, 5.0))
    assert can_take(document, layout), "ours is replaced"


def test_it_is_measured_from_the_edge_of_the_paper(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout, _ = document.add_layout("S", A3, (7.0, 8.0, 9.0, 10.0))
    sheet = next(each for each in document.layouts if each.id == layout)
    assert sheet.paper is not None
    give(tools, document, layout, office)
    title = blocks_on(document, layout)["Office"]
    assert title is not None
    low = [
        (at - corner) * sheet.unit for at, corner in zip(title.min, sheet.paper.min, strict=True)
    ]
    assert low == pytest.approx((310.0, 10.0))


def test_on_a_sheet_in_inches_it_is_as_large(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document, file = made(tools), drawing(tools), tmp_path / "inches.dxf"
    sheet_of(document, (279.4, 215.9))
    document.save(file)
    # The units of its paper, which a sheet of ours always has in millimeters.
    text, at = file.read_bytes(), file.read_bytes().rindex(b"AcDbPlotSettings")
    line = text.index(b"\r\n 72\r\n     1", at)
    file.write_bytes(text[:line] + b"\r\n 72\r\n     0" + text[line + 13 :])
    document = tools.app.open_document(file)
    sheet = next(each for each in document.layouts if each.name == "S")
    assert sheet.in_inches and sheet.unit == pytest.approx(25.4)
    give(tools, document, sheet.id, office)
    title = blocks_on(document, sheet.id)["Office"]
    assert title is not None and title.max == pytest.approx((269.4 / 25.4, 50.0 / 25.4))
    assert title.max[0] - title.min[0] == pytest.approx(100.0 / 25.4)
    (text_there,) = (each.text for each in document.get_entities() if each.text is not None)
    assert text_there.height == pytest.approx(5.0 / 25.4)
    write(document, sheet.id, "Ana", "Who")
    give(tools, document, sheet.id, office)
    assert [each for each, _ in texts(document, sheet.id)] == ["Ana"]


def test_a_sheet_without_a_paper_has_none(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    blank = document.layouts[0].id
    assert document.layouts[0].paper_size is None
    with pytest.raises(CadError, match="no paper"):
        give(tools, document, blank, office)


def test_the_room_of_the_viewports_is_over_it(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)

    def room() -> CadBounds2 | None:
        sheet = next(each for each in document.layouts if each.id == layout)
        return room_on(document, sheet)

    def out() -> int:
        sheet = next(each for each in document.layouts if each.id == layout)
        return len(viewports_out(document, sheet))

    whole = room()
    assert whole is not None and whole.max == A3
    document.add_viewports([((30.0, 20.0), (400.0, 280.0))])
    assert out() == 0
    give(tools, document, layout, office)
    now = room()
    assert now is not None and (now.min, now.max) == ((25.0, 55.0), (405.0, 282.0))
    assert out() == 1
    document.fit_viewports(layout, whole, now)
    assert out() == 0
    (viewport,) = document.layout_viewports(layout)
    assert viewport.center[1] - viewport.height / 2 >= 55.0
    # One as high as the paper leaves none, and nothing is asked of them.
    give(tools, document, layout, made(tools, "Tall", (100.0, 280.0)))
    assert room() is None and out() == 0


def test_a_template_makes_room_for_it(tmp_path: Path) -> None:
    tools = tools_in(tmp_path)
    office, document = made(tools), drawing(tools)
    layout = sheet_of(document)
    document.add_viewports([((0.0, 0.0), A3)])
    draft = TemplateDraft(tools, "Plan", DEFAULT_PAPER, document, layout)

    def frame() -> tuple[float, ...]:
        (viewport,) = draft.document.layout_viewports(draft.sheet.id)
        (x, y), wide, high = viewport.center, viewport.width / 2, viewport.height / 2
        return x - wide, y - high, x + wide, y + high

    # The viewport it came with, trimmed; and on another paper, with it.
    draft.set_title(office)
    assert frame() == pytest.approx((25.0, 55.0, 405.0, 282.0))
    draft.set_page(replace(draft.page, paper=(A2, NO_MARGINS)))
    assert frame() == pytest.approx((25.0, 55.0, 579.0, 405.0))
    assert misplaced(draft.document) == [] and not draft.drawn
    title = blocks_on(draft.document, draft.sheet.id)["Office"]
    assert title is not None and title.max == pytest.approx((584.0, 50.0))
    draft.set_title(None)
    assert frame() == pytest.approx((0.0, 0.0, *A2))
    draft.close()


# Writing one


def test_one_is_written_and_undone() -> None:
    draft = TitleDraft(CadApplication(), "Mine")
    assert draft.size == (180.0, 50.0) and not draft.strip and draft.parts == []
    draft.began("Mine")
    assert not draft.can_undo and not draft.changed("Mine") and draft.changed("Other")
    draft.undo()
    draft.add_lines([(0.0, 20.0), (90.0, 20.0), (90.0, 20.0), (90.0, 0.0)])
    assert [each.kind for each in draft.parts] == ["LINE", "LINE"]
    assert draft.can_undo and draft.changed("Mine")
    assert draft.corners() == (
        [0.0, 180.0, 0.0, 90.0, 90.0, 90.0],
        [0.0, 50.0, 20.0, 20.0, 20.0, 0.0],
    )
    text = draft.add_text("Client", (5.0, 5.0), datum=False)
    datum = draft.add_text("Who", (5.0, 30.0), datum=True)
    found = {each.id: each for each in draft.parts}
    assert not draft.is_datum(found[text]) and draft.is_datum(found[datum])
    assert draft.at((6.0, 6.0), 1.0) == text and draft.at((45.0, 20.2), 1.0) == draft.parts[0].id
    assert draft.at((150.0, 40.0), 1.0) is None
    draft.add_lines([(5.0, 6.0), (15.0, 6.0)])
    assert draft.at((9.0, 6.0), 1.0) == text, "over a line"
    draft.undo()
    draft.set_strip(True)
    assert draft.strip
    draft.set_size((200.0, 30.0))
    assert draft.size == (200.0, 30.0) and draft.strip
    for wrong in ((9.0, 30.0), (200.0, 1201.0)):
        with pytest.raises(ValueError, match="From 10 to 1200"):
            draft.set_size(wrong)
    while draft.can_undo:
        draft.undo()
    assert draft.parts == [] and draft.size == (180.0, 50.0) and not draft.strip
    draft.close()


def test_one_is_made_from_a_block_of_the_drawing() -> None:
    app = CadApplication()
    document = app.create_document("House")
    document.set_units(document.units.replace(insertion_units=6))
    lines = [
        document.add_line(start, end)[0]
        for start, end in (((2.0, 1.0), (2.2, 1.0)), ((2.2, 1.0), (2.2, 1.05)))
    ]
    text, _ = document.add_text("Town", (2.02, 1.01), 0.005, 0.0)
    document.define_block("Town hall", (1.0, 0.5), [*lines, text], units=6)
    document.define_block("Speck", (0.0, 0.0), [document.add_line((0, 0), (1, 0))[0]], units=4)
    before = document.undo_history
    draft = TitleDraft(app, "Mine", "Town hall", document)
    assert draft.size == pytest.approx((200.0, 50.0)), "in millimeters"
    assert sorted(each.kind for each in draft.parts) == ["LINE", "LINE", "TEXT"]
    (word,) = (each.text for each in draft.parts if each.text is not None)
    assert word.height == pytest.approx(5.0) and word.anchor == pytest.approx((20.0, 10.0))
    assert draft.document.block_names == [] and not draft.can_undo
    draft.close()
    with pytest.raises(ValueError, match="cannot measure"):
        TitleDraft(app, "Mine", "Speck", document)
    assert app.document_ids() == [document.id] and document.undo_history == before
