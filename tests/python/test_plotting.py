"""A sheet as a PDF from Python, and -PLOT (ADR 0074)."""

import re
import zlib
from pathlib import Path
from typing import Any

import pytest
from test_commands import Harness, harness

from arqstudiocad.core import CadColor, CadDocument, CadPlotStyles, CadPlotter
from arqstudiocad.layout_making import GivenPaper
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plotting import (
    PlotLook,
    PlotSettings,
    PlotSheet,
    file_part,
    page_settings,
    plot,
    scale_of,
    scale_text,
    suggested_path,
    typed_path,
    write,
)

A3: GivenPaper = ((420.0, 297.0), (10.0, 10.0, 10.0, 10.0))


def texts(pdf: bytes) -> list[str]:
    """What the pages of a PDF draw, as text."""
    packed = re.findall(rb"stream\n(.*?)\nendstream", pdf, re.DOTALL)
    return [zlib.decompress(each).decode("ascii") for each in packed]


def box(pdf: bytes) -> tuple[float, float]:
    """The first page's size, in millimeters."""
    found = re.search(rb"/MediaBox ?\[0 0 ([\d.]+) ([\d.]+)\]", pdf)
    assert found is not None
    return (
        round(float(found[1]) / 72 * 25.4, 2),
        round(float(found[2]) / 72 * 25.4, 2),
    )


def drawn(document: CadDocument) -> int:
    """A layout of A3 in front, with a viewport that shows a red wall and a
    line on a layer that is not plotted."""
    walls, _ = document.create_layer("Walls")
    notes, _ = document.create_layer("Notes")
    document.set_layer_plottable(notes, False)
    for y, layer in ((0.0, walls), (500.0, notes)):
        line, _ = document.add_line((0.0, y), (2000.0, y))
        document.set_entity_layer([line], layer)
    document.set_layer_color(walls, CadColor.from_index(1))
    layout, _ = document.add_layout("A-02", *A3)
    document.bring_to_front(layout)
    ids, _ = document.add_viewports([((50.0, 50.0), (250.0, 200.0))])
    document.change_viewports(ids, factor=0.05)
    return layout


def made(tmp_path: Path) -> tuple[Harness, CadDocument, int]:
    h = harness()
    h.runner.context.plot_styles = PlotStyleLibrary(tmp_path / "mine")
    document = h.session.new_document()
    layout = drawn(document)
    h.session.save(document, tmp_path / "House.dwg")
    return h, document, layout


def test_a_sheet_is_a_page_of_its_size_with_its_layers(tmp_path: Path) -> None:
    _, document, layout = made(tmp_path)
    done = plot(document, [PlotSheet(layout, PlotSettings())], PlotLook(), "House")
    assert done.pdf.startswith(b"%PDF-1.7") and box(done.pdf) == (420.0, 297.0)
    assert "Walls" in done.layers and "Notes" not in done.layers
    (sheet,) = done.sheets
    assert (sheet.paper, sheet.scale, sheet.fits, sheet.missing) == ((420.0, 297.0), 1.0, True, 0)
    (page,) = texts(done.pdf)
    assert "1 0 0 RG" in page, "the wall is red"
    black = PlotSheet(layout, PlotSettings(layers=False), CadPlotStyles.monochrome())
    done = plot(document, [black], PlotLook())
    assert done.layers == () and "1 0 0 RG" not in texts(done.pdf)[0]


def test_settings_place_the_sheet(tmp_path: Path) -> None:
    _, document, layout = made(tmp_path)

    def placed(**how: Any) -> tuple[bytes, Any]:
        done = plot(document, [PlotSheet(layout, PlotSettings(**how))], PlotLook())
        return done.pdf, done.sheets[0]

    pdf, sheet = placed(paper=(210.0, 148.5), scale=None, offset=None)
    assert box(pdf) == (210.0, 148.5) and sheet.scale == 0.5 and sheet.fits
    _, sheet = placed(paper=(210.0, 148.5))
    assert sheet.scale == 1.0 and not sheet.fits, "larger than its paper"
    _, sheet = placed(area=(50.0, 50.0, 250.0, 200.0), scale=None)
    assert sheet.scale == pytest.approx(277.0 / 150.0), "inside the margins"
    pdf, _ = placed(upside_down=True)
    assert texts(pdf)[0].startswith("-1 0 0 -1 ")
    thin, _ = placed(lineweights=False)
    assert re.findall(r"^([\d.]+) w$", texts(thin)[0], re.MULTILINE) == ["0.142"] * len(
        re.findall(r" w$", texts(thin)[0], re.MULTILINE)
    )


def test_what_cannot_be_plotted_is_refused_and_the_rest_goes_on(tmp_path: Path) -> None:
    _, document, layout = made(tmp_path)
    plotter = CadPlotter("t", "c")
    for wrong in (
        {"layout": 999},
        {"paper": (0.0, 10.0)},
        {"scale": -1.0},
        {"area": "model"},
        {"lineweight_default": float("nan")},
    ):
        with pytest.raises(ValueError):
            plotter.add_sheet(document, **({"layout": layout} | wrong))
    plotter.add_sheet(document, layout)
    plotter.add_sheet(document, layout, area="extents", scale=None, offset=None)
    pdf, _ = plotter.finish()
    assert len(texts(pdf)) == 2
    with pytest.raises(RuntimeError):
        plotter.finish()
    with pytest.raises(RuntimeError):
        plotter.add_sheet(document, layout)


def test_a_page_says_how_it_is_plotted(tmp_path: Path) -> None:
    _, document, layout = made(tmp_path)
    document.set_plot_styles([layout], "monochrome.ctb")
    sheet = next(each for each in document.layouts if each.id == layout)
    how = page_settings(sheet)
    assert how.plot_styles == ("monochrome.ctb" if sheet.plots_styles else "")
    assert how.lineweights and how.transparency and how.paper_on_top
    assert how.area == "layout" and how.scale == 1.0


def test_names_and_scales() -> None:
    assert [scale_of(t) for t in ("1:2", "2=1", "0.5", " 1 : 1 ")] == [0.5, 2.0, 0.5, 1.0]
    assert [scale_of(t) for t in ("", "a", "1:0", "-1", "nan", "1:x")] == [None] * 6
    assert [scale_text(s) for s in (1.0, 0.5, 2.0, 0.7071)] == ["1:1", "1:2", "2:1", "70.71 %"]
    assert file_part('A/01: "Plan"?') == "A_01_ _Plan__"
    assert file_part(" .. ") == "_"
    beside = Path("folder") / "House.pdf"
    assert typed_path("Other", beside) == Path("folder") / "Other.pdf"
    assert typed_path('"v1.2"', beside) == Path("folder") / "v1.2.pdf"
    assert typed_path("Other.PDF", beside) == Path("folder") / "Other.PDF"


def test_the_file_is_beside_the_drawing(tmp_path: Path) -> None:
    _, document, layout = made(tmp_path)
    sheet = next(each for each in document.layouts if each.id == layout)
    assert suggested_path(document, sheet) == tmp_path / "House-A-02.pdf"
    assert suggested_path(document, None) == tmp_path / "House.pdf"


def test_a_file_is_written_whole_or_not_at_all(tmp_path: Path) -> None:
    _, document, layout = made(tmp_path)
    done = plot(document, [PlotSheet(layout, PlotSettings())], PlotLook())
    path = tmp_path / "out.pdf"
    write(path, done)
    assert path.read_bytes() == done.pdf
    folder = tmp_path / "taken.pdf"
    folder.mkdir()
    with pytest.raises(OSError):
        write(folder, done)
    assert not list(tmp_path.glob("*.tmp"))


# -PLOT


def test_plot_asks_little(tmp_path: Path) -> None:
    h, _, _ = made(tmp_path)
    h.run("-PLOT", "", "", "", "")
    path = tmp_path / "House-A-02.pdf"
    assert box(path.read_bytes()) == (420.0, 297.0)
    assert h.messages()[-1] == f"Plotted {path}: A3, landscape, 420 x 297 mm, scale 1:1."


def test_plot_asks_before_writing_over_a_file(tmp_path: Path) -> None:
    h, _, _ = made(tmp_path)
    mine = tmp_path / "mine.pdf"
    mine.write_bytes(b"mine")
    h.run("-PLOT", "", "", "mine", "", "other", "")
    assert mine.read_bytes() == b"mine" and (tmp_path / "other.pdf").is_file()
    h.run("-PLOT", "", "", "mine", "Y", "N")
    assert mine.read_bytes() == b"mine", "not proceeded with"
    h.run("-PLOT", "", "", "mine", "Y", "Y")
    assert mine.read_bytes().startswith(b"%PDF")


def test_plot_in_detail(tmp_path: Path) -> None:
    h, _, _ = made(tmp_path)
    # Its layout, an A4 lying down, not turned, all of it, fitted, centred,
    # in black, with lineweights as they are, opaque, without layers.
    answers = ("A-02", "A4", "L", "", "", "wrong", "", "x", "", "Y", "monochrome")
    h.run("-PLOT", "Y", *answers, "Y", "", "N", "N", "small", "")
    pdf = (tmp_path / "small.pdf").read_bytes()
    assert box(pdf) == (297.0, 210.0) and b"/OCG" not in pdf
    page = texts(pdf)[0]
    assert "1 0 0 RG" not in page and "0 G" in page
    said = h.messages()
    assert "wrong is not a scale." in said and "x is not an offset." in said
    assert said[-1].endswith("scale 70.71 %.")


def test_plot_a_window(tmp_path: Path) -> None:
    h, _, _ = made(tmp_path)
    corners = ("W", "50,50", "50,60", "250,200")
    h.run("-PLOT", "Y", "", "", "", "", *corners, "1:1", "0,0", "N", "N", "", "", "part", "")
    assert "The plot area needs a width and a height." in h.messages()
    page = texts((tmp_path / "part.pdf").read_bytes())[0]
    # The box, 200 by 150 mm, from the margins' corner.
    assert "28.346 28.346 m\n595.276 28.346 l\n595.276 453.543 l\n" in page


def test_a_missing_table_is_said(tmp_path: Path) -> None:
    h, document, layout = made(tmp_path)
    for name, words in (
        ("gone.ctb", "gone.ctb is not among your plot styles"),
        ("office.stb", "office.stb is a table of named plot styles"),
    ):
        document.set_plot_styles([layout], name)
        h.run("-PLOT", "", "", "said", *(["Y"] if (tmp_path / "said.pdf").exists() else []), "")
        assert h.messages()[-1].startswith(words)


def test_a_file_that_cannot_be_written_is_said(tmp_path: Path) -> None:
    h, _, _ = made(tmp_path)
    h.run("-PLOT", "", "", str(tmp_path / "nowhere" / "x"), "")
    assert "x.pdf could not be written" in h.messages()[-1]
    assert h.runner.active is None
