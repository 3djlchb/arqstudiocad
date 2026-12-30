"""The plot style tables there are, and the commands that give a layout its
own and show it as plotted (ADR 0074 D2, D4)."""

import os
from pathlib import Path
from typing import Any

import pytest
from test_commands import FakeUi, Harness, harness

from arqstudiocad.core import CadColor, CadDocument, CadPlotStyles, CadView
from arqstudiocad.events import PlotStylesChanged
from arqstudiocad.plot_styles import OURS, PlotStyleLibrary, sheet_of, tables_in
from arqstudiocad.plot_table_tools import TableTools

A4 = ((297.0, 210.0), (5.0, 5.0, 5.0, 5.0))
BY_NAME = b"PIAFILEVERSION_2.0,STBVER1,compress\r\npmzlibcodec" + b"\0" * 40


def a_table(folder: Path, name: str, percent: int = 40) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(CadPlotStyles.screened(percent).file())
    return path


def made(tmp_path: Path, ui: Any = None) -> tuple[Harness, CadDocument]:
    """A drawing with two layouts, the second in front, and a folder for the
    user's tables, not made yet."""
    h = harness(ui)
    h.runner.context.plot_styles = PlotStyleLibrary(tmp_path / "mine")
    document = h.session.new_document()
    layout, _ = document.add_layout("A-02", *A4)
    h.session.show_layout(document, layout)
    return h, document


def named(document: CadDocument) -> list[str]:
    return [layout.plot_styles for layout in document.layouts]


def test_ours_are_there_without_a_folder() -> None:
    library = PlotStyleLibrary()
    assert library.names() == list(OURS)
    black = library.find("MONOCHROME.ctb")
    assert black is not None and black.pen(1) == ((0, 0, 0), False, 100, None)
    gray = library.find(" grayscale.ctb")
    assert gray is not None and gray.pen(1) == (None, True, 100, None)
    faint = library.find("Screening 25%.ctb")
    assert faint is not None and faint.pen(255) == (None, False, 25, None)
    assert library.find("acad.ctb") == library.find("Screening 100%.ctb") is not None
    assert [library.state(name) for name in ("", "monochrome.ctb", "x.ctb", "x.STB")] == [
        "none",
        "found",
        "missing",
        "by_name",
    ]
    assert library.bring_in(Path("x.ctb")) == "unreadable", "nowhere to"


def test_a_table_is_read_and_written(tmp_path: Path) -> None:
    table = CadPlotStyles.monochrome()
    assert CadPlotStyles.read(table.file()) == table
    assert table != CadPlotStyles.grayscale()
    for contents, why in (
        (b"", "not_a_table"),
        (BY_NAME, "by_name"),
        (table.file()[:-9], "damaged"),
    ):
        with pytest.raises(ValueError, match=why):
            CadPlotStyles.read(contents)


def test_the_users_go_before_ours_and_follow_their_file(tmp_path: Path) -> None:
    library = PlotStyleLibrary(tmp_path)
    path = a_table(tmp_path, "Office.CTB")
    a_table(tmp_path, "Monochrome.ctb", 60)
    (tmp_path / "bad.ctb").write_bytes(b"nothing")
    (tmp_path / "notes.txt").write_bytes(b"nothing")
    assert library.names() == [*OURS, "bad.ctb", "Office.CTB"], "no name twice"
    mine = library.find("monochrome.ctb")
    assert mine is not None and mine.pen(1)[2] == 60
    assert library.state("bad.ctb") == "missing"
    first = library.find("office.ctb")
    assert first is library.find("office.ctb"), "read once"
    path.write_bytes(CadPlotStyles.screened(70).file())
    os.utime(path, (1, 1))
    changed = library.find("office.ctb")
    assert changed is not None and changed.pen(1)[2] == 70
    path.unlink()
    assert library.find("office.ctb") is None


def test_a_table_is_copied_and_the_original_not_touched(tmp_path: Path) -> None:
    library = PlotStyleLibrary(tmp_path / "mine")
    path = a_table(tmp_path / "theirs", "Office.ctb")
    before = path.read_bytes()
    assert library.bring_in(path) == "brought"
    assert (tmp_path / "mine" / "Office.ctb").read_bytes() == before == path.read_bytes()
    assert library.bring_in(path) == "same"
    other = a_table(tmp_path / "others", "OFFICE.ctb", 80)
    assert library.bring_in(other) == "taken"
    assert (tmp_path / "mine" / "Office.ctb").read_bytes() == before
    assert library.bring_in(other, replace=True) == "brought"
    assert [each.name for each in (tmp_path / "mine").iterdir()] == ["Office.ctb"], "still one"
    found = library.find("office.ctb")
    assert found is not None and found.pen(1)[2] == 80
    for contents, outcome in ((b"", "not_a_table"), (BY_NAME, "by_name"), (before[:-9], "damaged")):
        (tmp_path / "wrong.ctb").write_bytes(contents)
        assert library.bring_in(tmp_path / "wrong.ctb") == outcome
    assert library.bring_in(tmp_path / "none.ctb") == "unreadable"
    assert len(list((tmp_path / "mine").iterdir())) == 1
    a_table(tmp_path / "theirs", "Second.CTB")
    (tmp_path / "theirs" / "a.txt").write_bytes(b"")
    assert [each.name for each in tables_in(tmp_path / "theirs")] == ["Office.ctb", "Second.CTB"]


def test_a_sheet_is_seen_with_its_table(tmp_path: Path) -> None:
    h, document = made(tmp_path)
    layout = document.front_layout
    assert layout is not None
    line, _ = document.add_line((10, 100), (290, 100))
    document.set_entity_color([line], CadColor.from_index(1))
    library = h.runner.context.plot_styles
    document.set_plot_styles([layout], "monochrome.ctb")
    assert library.shown_with(document, layout) is None, "not asked for"
    document.show_plot_styles(layout, True)
    table = library.shown_with(document, layout)
    assert table is not None

    def red(view: CadView) -> bool:
        pixels = view.render()
        return any(abs(pixels[i] - pixels[i + 2]) > 40 for i in range(0, len(pixels), 4))

    plain = CadView(document, 300, 200, None, layout)
    plain.zoom_extents()
    assert red(plain)
    plain.rebuild(table)
    assert not red(plain)
    plain.rebuild()
    assert red(plain)
    seen = CadView(document, 300, 200, None, layout, None, table)
    seen.zoom_extents()
    assert not red(seen)
    changes = document.show_plot_styles(layout, False)
    assert seen.update(changes) and red(seen)


# ASPLOTTED


def test_as_plotted_turns_on_and_off(tmp_path: Path) -> None:
    h, document = made(tmp_path)
    layout = document.front_layout
    assert layout is not None

    def shown() -> bool:
        sheet = sheet_of(document, layout)
        return sheet is not None and sheet.plot_styles_shown

    for name, words in (
        ("", "names no plot styles"),
        ("grayscale.ctb", "as plotted with grayscale.ctb"),
        ("gone.ctb", "gone.ctb is not among your plot styles"),
        ("office.stb", "office.stb is a table of named plot styles"),
    ):
        document.set_plot_styles([layout], name)
        h.run("ASPLOTTED")
        assert shown() and words in h.messages()[-1]
        h.run("ASPLOTTED")
        assert not shown() and "own colors" in h.messages()[-1]
    h.session.report(document, document.undo())
    assert shown(), "a step to undo"


def test_the_model_has_no_plot_styles(tmp_path: Path) -> None:
    h, document = made(tmp_path)
    h.session.show_layout(document, None)
    for lines in (("ASPLOTTED",), ("-STYLESMANAGER", "C")):
        h.run(*lines)
        assert named(document) == ["", ""]
        h.runner.cancel()
    assert not document.layouts[1].plot_styles_shown


# STYLESMANAGER


def test_a_table_is_chosen_and_given_to_every_layout(tmp_path: Path) -> None:
    h, document = made(tmp_path)
    a_table(tmp_path / "mine", "Office.ctb")
    h.run("-STYLESMANAGER", "", "OFFICE")
    assert named(document) == ["", "Office.ctb"]
    assert any("None, monochrome.ctb" in line for line in h.messages())
    h.run("-STYLESMANAGER", "C", "nothing", "")
    assert named(document) == ["", "Office.ctb"], "Enter keeps it"
    assert any("nothing is not among" in line for line in h.messages())
    h.run("-STYLESMANAGER", "A")
    assert named(document) == ["Office.ctb"] * 2
    h.session.report(document, document.undo())
    assert named(document) == ["", "Office.ctb"], "one step"
    h.run("-STYLESMANAGER", "C", "none")
    assert named(document) == ["", ""]


def test_tables_are_brought_in(tmp_path: Path) -> None:
    ui = FakeUi()
    h, _ = made(tmp_path, ui)
    told: list[PlotStylesChanged] = []
    h.session.bus.subscribe(PlotStylesChanged, told.append)
    first = a_table(tmp_path / "theirs", "Office.ctb")
    wrong = tmp_path / "theirs" / "wrong.ctb"
    wrong.write_bytes(b"")
    chosen: list[Path] = [first, wrong]
    ui.choose_plot_style_files = lambda: chosen  # type: ignore[method-assign]
    h.run("-STYLESMANAGER", "B")
    library = h.runner.context.plot_styles
    assert library.state("office.ctb") == "found" and len(told) == 1
    assert h.messages()[-2:] == [
        "Plot styles brought in: Office.ctb.",
        "wrong.ctb is not a plot style table.",
    ]
    chosen[:] = [a_table(tmp_path / "others", "Office.ctb", 80)]
    h.run("-STYLESMANAGER", "B", "")
    assert "yours by that name stays" in h.messages()[-1] and len(told) == 1
    h.run("-STYLESMANAGER", "B", "Y")
    found = library.find("Office.ctb")
    assert found is not None and found.pen(1)[2] == 80 and len(told) == 2
    chosen.clear()
    h.run("-STYLESMANAGER", "B")
    assert h.runner.active is None and len(told) == 2


def test_the_manager_does_things_in_the_drawing(tmp_path: Path) -> None:
    ui = FakeUi()
    h, document = made(tmp_path, ui)
    told: list[PlotStylesChanged] = []
    h.session.bus.subscribe(PlotStylesChanged, told.append)
    seen: list[TableTools] = []

    def answer(tools: TableTools) -> str:
        seen.append(tools)
        assert tools.use_everywhere is not None
        assert tools.use_everywhere("Old.ctb") == "Plot styles of every layout: Old.ctb."
        tools.renamed("OLD.ctb", "New.ctb")
        tools.renamed("Old.ctb", "Other.ctb")
        tools.tables_changed()
        return tools.use("grayscale.ctb")

    ui.tables_answer = answer
    h.run("STYLESMANAGER")
    assert named(document) == ["New.ctb", "grayscale.ctb"] and len(told) == 1
    assert h.messages()[-1] == "Plot styles: grayscale.ctb."
    assert seen[0].layout == document.front_layout
    for before in (["New.ctb"] * 2, ["Old.ctb"] * 2, ["", ""]):
        h.session.report(document, document.undo())
        assert named(document) == before, "a step each, and none for what nothing names"
    h.session.show_layout(document, None)
    said: list[str] = []

    def for_the_model(tools: TableTools) -> str:
        said.append(tools.use("grayscale.ctb"))
        return ""

    ui.tables_answer = for_the_model
    h.run("STYLESMANAGER")
    assert named(document) == ["", ""] and said == [""], "the model has none"


def test_without_a_window_it_is_asked(tmp_path: Path) -> None:
    h, _ = made(tmp_path)
    h.run("STYLESMANAGER")
    assert "Enter plot styles option" in h.prompts()[-1]


# The files of the user


def test_tables_are_kept_named_and_removed(tmp_path: Path) -> None:
    library = PlotStyleLibrary(tmp_path / "mine")
    office = CadPlotStyles.office().with_width([1], 50)
    library.save("Office.ctb", office)
    assert library.find("office.CTB") == office and library.whose("OFFICE.ctb") == "own"
    assert library.called("OFFICE.ctb") == "Office.ctb"
    library.save("OFFICE.ctb", CadPlotStyles.office())
    assert os.listdir(tmp_path / "mine") == ["Office.ctb"], "the same, by any capitals"
    assert library.find("Office.ctb") == CadPlotStyles.office()
    library.rename("office.ctb", "Pens.ctb")
    assert library.names()[-1] == "Pens.ctb" and library.find("Office.ctb") is None
    with pytest.raises(OSError, match="could not be moved"):
        library.remove("Pens.ctb", lambda _path: False)
    gone: list[Path] = []

    def away(path: Path) -> bool:
        gone.append(path)
        path.unlink()
        return True

    library.remove("Pens.ctb", away)
    assert gone == [tmp_path / "mine" / "Pens.ctb"] and library.names() == list(OURS)
    for name in ("Pens.ctb", "monochrome.ctb"):
        with pytest.raises(FileNotFoundError):
            library.remove(name, away)
    assert library.whose("monochrome.ctb") == "ours" and library.whose("x.ctb") == "nobodys"
    with pytest.raises(OSError, match="no folder"):
        PlotStyleLibrary().save("x.ctb", office)


def test_what_a_table_may_be_called(tmp_path: Path) -> None:
    library = PlotStyleLibrary(tmp_path)
    library.save("Office.ctb", CadPlotStyles.office())
    for wrong in ("", "  ", ".ctb", "a/b", "a:b", "x" * 300, "con", "LPT1", "a.", "a\tb"):
        assert library.name_problem(wrong), wrong
    for taken in ("office", "Office.CTB", "Monochrome"):
        assert library.name_problem(taken) == "There is another by that name."
    assert library.name_problem("OFFICE", "Office.ctb") == "", "itself, in capitals"
    assert library.name_problem("Plumas del estudio 1.5") == ""
    assert library.free_name("Office") == "Office 2.ctb" and library.free_name("A") == "A.ctb"


def test_a_folder_is_brought_in_from_the_model_without_a_window(tmp_path: Path) -> None:
    h, document = made(tmp_path)
    h.session.show_layout(document, None)
    a_table(tmp_path / "theirs", "One.ctb")
    a_table(tmp_path / "theirs", "Two.ctb")
    h.run("-STYLESMANAGER", "", f'"{tmp_path / "theirs"}"')
    assert h.runner.context.plot_styles.names()[-2:] == ["One.ctb", "Two.ctb"]
