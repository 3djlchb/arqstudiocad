"""The sheets with title blocks shipped with the application (ADR 0072 D7;
delivery 7): ours, generated, public domain, in each language."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from arqstudiocad.core import CadApplication, CadDocument, CadEntityInfo, CadLayout
from arqstudiocad.i18n import available_languages, set_language
from arqstudiocad.layout_making import paper_name
from arqstudiocad.paths import sheet_template, templates_dir, title_blocks_template
from arqstudiocad.title_blocks import FRAME, said_of

TOOL = Path(__file__).resolve().parents[2] / "tools" / "make_sheet_templates.py"
LANGUAGES = ("en", "es")


def loaded() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_sheet_templates", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = loaded()


@pytest.fixture(params=LANGUAGES)
def template(request: pytest.FixtureRequest) -> CadDocument:
    return CadApplication().open_document(sheet_template(request.param))


def on_sheet(document: CadDocument, layout: CadLayout) -> list[CadEntityInfo]:
    document.bring_to_front(layout.id)
    return document.get_entities()


def drawn(document: CadDocument, layout: CadLayout) -> list[tuple[object, ...]]:
    """What is on its sheet, one description each, without its number."""
    return [
        (each.kind, each.layer, each.details, each.bounds and (each.bounds.min, each.bounds.max))
        for each in on_sheet(document, layout)
    ]


def test_every_language_has_its_sheets() -> None:
    assert {"en", *(pack.code for pack in available_languages())} == set(LANGUAGES)
    for language in LANGUAGES:
        assert sheet_template(language).name == f"arqstudiocad-sheets.{language}.dwt"
    assert sheet_template("xx") == sheet_template("en")
    assert set(tool.LANGUAGES) == set(LANGUAGES)


def test_the_sheets_go_from_a4_to_a0_at_their_size(template: CadDocument) -> None:
    assert template.recovery_problems == [] and template.undecoded_objects == []
    assert template.entity_count == 0, "a template's model is empty"
    assert template.front_layout is None and template.insertion_units == 6
    papers = [paper_name(each.paper_size or (0.0, 0.0)) for each in template.layouts]
    assert papers == [paper for paper, _ in tool.SHEETS]
    for layout in template.layouts:
        assert layout.name.startswith(paper_name(layout.paper_size or (0.0, 0.0)) or "?")
        assert layout.paper is not None and layout.paper.min == (0.0, 0.0), "from its corner"


@pytest.mark.parametrize("paper", tool.PAPERS)
def test_a_sheet_folds_to_a4_with_the_filing_margin_free(paper: str) -> None:
    """Folded one way and the other from the left, it is as wide as an A4,
    the title block's end in sight, and nothing covers the filing margin."""
    (width, height), across, upward = tool.PAPERS[paper]
    at, way, reached = 0.0, 1, 0.0
    folded = [0.0]
    for x in (*across, width):
        at += way * (x - reached)
        folded.append(at)
        way, reached = -way, x
    assert at == max(folded) == pytest.approx(210.0) and way == -1, "the right end on top"
    assert min(folded[1:]) >= 18.0, "the holes are free"
    for low, high in zip((0.0, *upward), (*upward, height), strict=True):
        assert 0.0 < high - low <= 297.0


def test_the_title_block_and_the_frame_are_blocks_and_the_data_texts(template: CadDocument) -> None:
    for layout, (paper, kind) in zip(template.layouts, tool.SHEETS, strict=True):
        kinds = [each.kind for each in on_sheet(template, layout)]
        plain = kind == "plain"
        assert kinds.count("TEXT") == (0 if plain else len(tool.CORNER_CELLS)), layout.name
        assert kinds.count("INSERT") == (0 if plain else 2), layout.name
        said = said_of(template, layout.id)
        assert (said is None) == plain and (said is None or not said.own)
        windows = template.layout_viewports(layout.id)
        assert len(windows) == (0 if kind == "empty" else 1), layout.name
        (left, bottom), (right, top) = tool.frame_of(tool.PAPERS[paper][0])
        for window in windows:
            assert window.locked and window.reduction == pytest.approx(100.0)
            x, y = window.center
            half = window.width / 2, window.height / 2
            low = bottom if plain else bottom + tool.CORNER[1]
            assert x - half[0] >= (tool.EDGE if plain else left) and x + half[0] <= right
            assert y - half[1] >= low and y + half[1] <= top, "it covers nothing"


def test_the_frame_of_a_viewport_is_not_plotted(template: CadDocument) -> None:
    layers = {layer.name: layer for layer in template.get_layers()}
    assert not layers[tool.WINDOWS].is_plottable and layers[FRAME].is_plottable
    (window,) = (
        each for each in on_sheet(template, template.layouts[0]) if each.kind == "VIEWPORT"
    )
    assert window.layer == tool.WINDOWS


@pytest.mark.parametrize("titles", [False, True])
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_shipped_sheets_are_what_the_script_makes(language: str, titles: bool) -> None:
    """Nobody edits the files by hand: they match a fresh build."""
    app, words = CadApplication(), tool.LANGUAGES[language]
    shipped = app.open_document((title_blocks_template if titles else sheet_template)(language))
    set_language(language)
    built = tool.build_titles(app, words)
    if not titles:
        built = tool.build(app, words, built)
    set_language("en")
    assert shipped.block_names == built.block_names
    for ours, theirs in zip(shipped.layouts, built.layouts, strict=True):
        assert (ours.name, ours.paper_size) == (theirs.name, theirs.paper_size)
        assert drawn(shipped, ours) == drawn(built, theirs), ours.name
        assert shipped.sheet_title(ours.id) == built.sheet_title(theirs.id), ours.name
    for name in shipped.block_names:
        dark = (33, 40, 48)
        assert shipped.block_preview(name, 96, dark) == built.block_preview(name, 96, dark), name


def test_our_title_blocks_are_drawn_on_a_paper_of_their_size() -> None:
    assert title_blocks_template("xx") == title_blocks_template("en")
    for language in LANGUAGES:
        source = CadApplication().open_document(title_blocks_template(language))
        assert source.recovery_problems == [] and source.front_layout is None
        assert [each.paper_size for each in source.layouts] == [tool.CORNER, tool.STRIP]
        for layout, cells in zip(
            source.layouts, (tool.CORNER_CELLS, tool.STRIP_CELLS), strict=True
        ):
            wide, high = layout.paper_size or (0.0, 0.0)
            assert sum(each.wide * each.high for each in cells.values()) == wide * high
            said = said_of(source, layout.id)
            assert said is not None and said.strip == (cells is tool.STRIP_CELLS)
            words = [each.text.content for each in on_sheet(source, layout) if each.text]
            assert len(set(words)) == len(words) == 2 * len(cells)


def test_they_are_public_domain() -> None:
    notice = " ".join((templates_dir() / "README.md").read_text(encoding="utf-8").split())
    assert "arqstudiocad-sheets" in notice and "arqstudiocad-title-blocks" in notice
    assert "nothing in them comes from another application's templates" in notice
