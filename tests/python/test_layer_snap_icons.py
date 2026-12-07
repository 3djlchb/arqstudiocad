"""The Layers panel's state icons and the drafting switches' icons, sorted by
theme (maintainer, 2026-12-07): each theme's folder holds the same names,
drawn in colors that read on that theme's backgrounds."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.paths import icons_dir
from arqstudiocad.ui.layers_panel import CURRENT, FROZEN, LOCKED, ON, PLOT
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.theme import Theme, palette

FOLDERS = ("icons_layers", "icons_snaps")
THEME_DIRECTORY: dict[Theme, str] = {"dark": "dark-themes", "light": "clear-themes"}
#: The house accent and the off state's red slash read as signals; every
#: other color must stand out from the backgrounds by WCAG's 3:1 for
#: graphics.
SIGNALS = {"#FF8A1F", "#E5484D"}


def _contrast(a: QColor, b: QColor) -> float:
    def luminance(color: QColor) -> float:
        def channel(value: float) -> float:
            return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

        return (
            0.2126 * channel(color.redF())
            + 0.7152 * channel(color.greenF())
            + 0.0722 * channel(color.blueF())
        )

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _drawings(folder: str, theme: Theme) -> dict[str, Path]:
    return {p.name: p for p in (icons_dir() / folder / THEME_DIRECTORY[theme]).glob("*.svg")}


@pytest.mark.parametrize("folder", FOLDERS)
def test_both_themes_have_the_same_icons_and_none_is_shared(folder: str) -> None:
    dark, light = _drawings(folder, "dark"), _drawings(folder, "light")
    assert dark and sorted(dark) == sorted(light)
    assert not list((icons_dir() / folder).glob("*.svg")), "no icon for both themes"


def _colors(path: Path) -> set[str]:
    text = re.sub(r"<mask.*?</mask>", "", path.read_text(encoding="utf-8"), flags=re.S)
    return {c.upper() for c in re.findall(r"#[0-9a-fA-F]{6}\b", text)}


def _icons() -> Iterator[tuple[str, Theme, Path]]:
    for folder in FOLDERS:
        for theme in THEME_DIRECTORY:
            for path in _drawings(folder, theme).values():
                yield folder, theme, path


@pytest.mark.parametrize(
    ("folder", "theme", "path"), list(_icons()), ids=lambda v: getattr(v, "name", v)
)
def test_each_icon_reads_on_its_theme(folder: str, theme: Theme, path: Path) -> None:
    colors = palette(theme)
    backgrounds = [colors.color(r) for r in (QPalette.ColorRole.Base, QPalette.ColorRole.Window)]
    for color in _colors(path) - SIGNALS:
        for background in backgrounds:
            ratio = _contrast(QColor(color), background)
            assert ratio >= 3, f"{path.name}: {color} on {background.name()} {ratio:.1f}:1"
    text = path.read_text(encoding="utf-8")
    for leftover in ("<metadata", "inkscape", "sodipodi", "c2pa", "<?xml"):
        assert leftover not in text, f"{path.name}: plain SVG, no {leftover}"


@pytest.mark.parametrize("folder", FOLDERS)
def test_the_themes_differ_in_color_only(folder: str) -> None:
    for name, dark in _drawings(folder, "dark").items():
        light = _drawings(folder, "light")[name]

        def shapes(path: Path) -> str:
            return re.sub(r"#[0-9a-fA-F]{3,6}\b", "#", path.read_text(encoding="utf-8"))

        assert shapes(dark) == shapes(light), name


@pytest.fixture
def app() -> Iterator[QApplication]:
    application = QApplication.instance()
    assert isinstance(application, QApplication)
    original_style, original = application.style().name(), application.palette()
    yield application
    application.setStyle(original_style)
    application.setPalette(original)


def test_the_layers_panel_shows_the_theme_s_drawings(qtbot: QtBot, app: QApplication) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    window.runner.execute("NEW")
    table = window.layers_panel.table
    # Layer 0: current, on, thawed, unlocked, plotted.
    files = {
        CURRENT: "layer-state-on.svg",
        ON: "bulb-on.svg",
        FROZEN: "sun-off.svg",
        LOCKED: "lock-off.svg",
        PLOT: "printer-on.svg",
    }
    for theme in ("light", "dark", "light"):
        window.change_theme(theme)
        for column, name in files.items():
            item = table.item(0, column)
            assert item is not None
            drawn = QIcon(str(_drawings("icons_layers", theme)[name])).pixmap(16, 16).toImage()
            assert item.icon().pixmap(16, 16).toImage() == drawn, f"{theme} {name}"
