"""The preview a drawing's DWG keeps, written on save (ADR 0063 delivery 3):
the model space as the current viewport draws it, in AutoCAD's form for the
version saved."""

import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QImage
from pytestqt.qtbot import QtBot
from test_commands import harness
from ui_fakes import QuietUi

from arqstudiocad._core import CadApplication, CadDocument
from arqstudiocad.dwg_preview import read_preview
from arqstudiocad.session import DEFAULT_PREVIEW_LOOK, PreviewLook
from arqstudiocad.ui.main_window import MainWindow

DARK = DEFAULT_PREVIEW_LOOK[0]


def kept(path: Path) -> QImage:
    """The preview ``path`` keeps, decoded; a null image if none."""
    data = read_preview(path)
    return QImage.fromData(data) if data else QImage()


def rgb(image: QImage, x: int, y: int) -> tuple[int, int, int]:
    color = QColor(image.pixel(x, y))
    return (color.red(), color.green(), color.blue())


def cross(document: CadDocument) -> None:
    document.add_line((0, 0), (300, 200))
    document.add_line((0, 200), (300, 0))


def test_a_dwg_keeps_a_png_of_the_model_space(tmp_path: Path) -> None:
    document = CadApplication().create_document("Plano")
    cross(document)
    path = tmp_path / "plano.dwg"
    document.save(path, ((250, 250, 250), "top", "2dwireframe"))
    assert (read_preview(path) or b"")[:4] == b"\x89PNG", "AutoCAD's form from 2013"
    image = kept(path)
    assert (image.width(), image.height()) == (360, 240)
    assert rgb(image, 2, 120) == (250, 250, 250), "the background given"
    assert max(rgb(image, 180, 120)) < 60, "ACI 7 dark on a light background"


def test_without_a_look_the_preview_held_is_kept(tmp_path: Path) -> None:
    document = CadApplication().create_document("Plano")
    cross(document)
    plain = tmp_path / "plain.dwg"
    document.save(plain)
    assert read_preview(plain) is None, "a new drawing holds none"
    with pytest.raises(ValueError, match="no view"):
        document.save(tmp_path / "x.dwg", (DARK, "sideways", "2dwireframe"))
    document.save(tmp_path / "custom.dwg", (DARK, "custom", "2dwireframe"))
    assert not kept(tmp_path / "custom.dwg").isNull(), "a custom view draws the plan"


def test_save_draws_it_as_the_session_says_once_on_this_thread(tmp_path: Path) -> None:
    h = harness()
    looks: list[str] = []

    def look(_document: CadDocument) -> PreviewLook:
        looks.append(threading.current_thread().name)
        return ((10, 200, 10), "top", "2dwireframe")

    h.run("NEW")
    document = h.session.active
    assert document is not None
    cross(document)
    h.session.preview_look = look
    h.run("SAVEAS", str(tmp_path / "planta.dwg"))
    path = tmp_path / "planta.dwg"
    assert path.is_file() and document.path == path
    assert looks == [threading.current_thread().name], "read once, here, not in the worker"
    assert rgb(kept(path), 2, 120) == (10, 200, 10)

    looks.clear()
    h.session.preview_look = lambda _d: DEFAULT_PREVIEW_LOOK
    h.session.save(document, tmp_path / "again.dwg")
    assert rgb(kept(tmp_path / "again.dwg"), 2, 120) == DARK, "without a window, AutoCAD's dark"


def test_the_window_saves_its_viewport_s_look(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(settings, ui=QuietUi())
    qtbot.addWidget(window)
    window.show()
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    cross(document)
    viewport = window.viewports.get(document.id)
    assert viewport is not None
    viewport.set_background((240, 230, 200))
    look = window.session.preview_look(document)
    assert look == ((240, 230, 200), "top", "2dwireframe")
    viewport.set_visual_style("shadededges")
    assert window.session.preview_look(document) == ((240, 230, 200), "top", "shadededges")
    path = tmp_path / "ventana.dwg"
    window.session.save(document, path)
    assert rgb(kept(path), 2, 120) == (240, 230, 200)


def test_shaded_with_edges_keeps_the_edges_over_the_faces(tmp_path: Path) -> None:
    document = CadApplication().create_document("Caja")
    document.add_box((0, 0, 0), (300, 200, 100))
    document.save(tmp_path / "shaded.dwg", (DARK, "swiso", "shaded"))
    document.save(tmp_path / "edges.dwg", (DARK, "swiso", "shadededges"))
    shaded, edges = kept(tmp_path / "shaded.dwg"), kept(tmp_path / "edges.dwg")
    assert shaded.size() == edges.size()
    changed = sum(
        rgb(shaded, x, y) != rgb(edges, x, y)
        for y in range(shaded.height())
        for x in range(shaded.width())
    )
    assert changed > 300, f"{changed} pixels of edges"


def test_hidden_keeps_the_faces_in_the_background_s_color(tmp_path: Path) -> None:
    document = CadApplication().create_document("Caja")
    document.add_box((0, 0, 0), (300, 200, 100))
    document.save(tmp_path / "hidden.dwg", (DARK, "swiso", "hidden"))
    document.save(tmp_path / "shaded.dwg", (DARK, "swiso", "shaded"))
    hidden, shaded = kept(tmp_path / "hidden.dwg"), kept(tmp_path / "shaded.dwg")
    middle = (hidden.width() // 2, hidden.height() // 2)
    assert rgb(hidden, *middle) == DARK, "the box's face, the background's color"
    assert rgb(shaded, *middle) != DARK
    lit = sum(
        rgb(hidden, x, y) != DARK for y in range(hidden.height()) for x in range(hidden.width())
    )
    assert lit > 300, f"{lit} pixels of edges"
    with pytest.raises(ValueError, match="no visual style"):
        document.save(tmp_path / "x.dwg", (DARK, "top", "realistic"))


def test_xray_shows_the_faces_half_see_through_and_the_edges(tmp_path: Path) -> None:
    document = CadApplication().create_document("Caja")
    document.add_box((0, 0, 0), (300, 200, 100))
    looks = {}
    for style in ("xray", "shaded", "shadededges"):
        document.save(tmp_path / f"{style}.dwg", (DARK, "swiso", style))
        looks[style] = kept(tmp_path / f"{style}.dwg")
    xray, shaded = looks["xray"], looks["shaded"]
    middle = (xray.width() // 2, xray.height() // 2)
    face, solid = rgb(xray, *middle), rgb(shaded, *middle)
    # Half see-through: between the background and the face as Shaded lights it.
    assert all(min(b, s) < f < max(b, s) for f, b, s in zip(face, DARK, solid, strict=True)), (
        face,
        solid,
    )

    # The edges behind the faces too: more lines drawn than where they hide.
    assert lines(xray) > lines(looks["shadededges"]) * 1.15, (
        lines(xray),
        lines(looks["shadededges"]),
    )


def lines(image: QImage) -> int:
    """How many pixels of `image` are lines: brighter by 25 than the pixels
    two away on both sides, across or down."""

    def level(x: int, y: int) -> int:
        return sum(rgb(image, x, y))

    count = 0
    for y in range(2, image.height() - 2):
        for x in range(2, image.width() - 2):
            here = level(x, y)
            across = here > max(level(x - 2, y), level(x + 2, y)) + 75
            down = here > max(level(x, y - 2), level(x, y + 2)) + 75
            count += across or down
    return count
