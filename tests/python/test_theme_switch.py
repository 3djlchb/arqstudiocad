"""Switching themes leaves nothing of the other one (maintainer, 2026-12-07):
every widget, shown or not, takes the new palette, style sheets hold no
color of the other theme, and previews drawn by hand follow the text color."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QApplication, QDockWidget, QToolButton
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.ui.crosshair import Crosshair
from arqstudiocad.ui.linetype_preview import linetype_preview
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.ui.ribbon import NamePanel
from arqstudiocad.ui.theme import DARK, DARK_DISABLED, LIGHT, LIGHT_DISABLED, Theme, apply_theme

ROLES = (
    QPalette.ColorRole.Window,
    QPalette.ColorRole.WindowText,
    QPalette.ColorRole.Base,
    QPalette.ColorRole.Text,
    QPalette.ColorRole.Button,
    QPalette.ColorRole.ButtonText,
)
DARK_ONLY = {c for _, c in DARK + DARK_DISABLED} - {c for _, c in LIGHT + LIGHT_DISABLED}
LIGHT_ONLY = {c for _, c in LIGHT + LIGHT_DISABLED} - {c for _, c in DARK + DARK_DISABLED}


@pytest.fixture
def app() -> Iterator[QApplication]:
    application = QApplication.instance()
    assert isinstance(application, QApplication)
    original_style, original = application.style().name(), application.palette()
    yield application
    application.setStyle(original_style)
    application.setPalette(original)


def _leftovers(app: QApplication, theme: Theme) -> list[str]:
    """Widgets still showing the other theme: an inherited palette that is
    not the application's, or a style sheet with the other theme's colors."""
    other = LIGHT_ONLY if theme == "dark" else DARK_ONLY
    expected = app.palette()
    found = []
    for widget in app.allWidgets():
        name = f"{type(widget).__name__} {widget.objectName()!r}"
        if not widget.testAttribute(Qt.WidgetAttribute.WA_SetPalette):
            colors = widget.palette()
            found += [
                f"{name}: {role.name}"
                for role in ROLES
                if colors.color(QPalette.ColorGroup.Active, role)
                != expected.color(QPalette.ColorGroup.Active, role)
            ]
        stale = {h.lower() for h in re.findall(r"#[0-9a-fA-F]{6}\b", widget.styleSheet())}
        found += [f"{name}: style sheet {color}" for color in sorted(stale & other)]
    return found


@pytest.mark.parametrize("first", ["dark", "light"])
def test_no_widget_keeps_the_other_theme_s_colors(
    qtbot: QtBot, app: QApplication, first: Theme
) -> None:
    apply_theme(app, first)
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    window.runner.execute("NEW")
    for dock in window.findChildren(QDockWidget):
        dock.show()
    window.change_theme(first)
    app.processEvents()
    assert _leftovers(app, first) == []
    second: Theme = "light" if first == "dark" else "dark"
    for theme in (second, first):
        window.change_theme(theme)
        app.processEvents()
        assert _leftovers(app, theme) == [], f"{first} then {theme}"
    # The toggles with a style sheet of their own, the first to keep the
    # last theme's text on its buttons.
    osnap = window.drafting_bar.osnap_button
    assert isinstance(osnap, QToolButton)
    assert osnap.palette().color(QPalette.ColorRole.ButtonText) == app.palette().color(
        QPalette.ColorRole.ButtonText
    )


@pytest.mark.parametrize("first", ["dark", "light"])
@pytest.mark.parametrize("left_open", [False, True], ids=["closed", "open"])
def test_a_panel_under_a_group_s_name_follows_the_theme(
    qtbot: QtBot, app: QApplication, first: Theme, left_open: bool
) -> None:
    """Its controls are inside a widget with a style sheet, made when it
    first opens (ADR 0061 D7): once opened, they kept that theme's colors."""
    apply_theme(app, first)
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    window.runner.execute("NEW")
    second: Theme = "light" if first == "dark" else "dark"
    with_controls = 0
    for panel in window.findChildren(NamePanel):
        panel.popup(window.mapToGlobal(QPoint(100, 100)))
        qtbot.waitUntil(panel.isVisible)
        with_controls += bool(panel.controls)
        if not left_open:
            panel.close()
        for theme in (second, first):
            window.change_theme(theme)
            app.processEvents()
            assert panel.isVisible() == left_open
            assert _leftovers(app, theme) == [], f"{first} then {theme}"
        panel.close()
    assert with_controls >= 2, "Text's and Dimensions', in Home"


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_linetype_previews_are_drawn_in_the_theme_s_text_color(
    qtbot: QtBot, app: QApplication, theme: Theme
) -> None:
    # qtbot: drawing a pixmap needs the application.
    apply_theme(app, theme)
    text = app.palette().color(QPalette.ColorRole.Text)
    image = linetype_preview((0.5, -0.25)).pixmap(64, 16).toImage()
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    drawn = [QColor.fromRgba(image.pixel(x, y)) for x in range(64) for y in range(16)]
    strongest = max(c.alpha() for c in drawn)
    assert strongest >= 128, "the dashes show"
    for color in (c for c in drawn if c.alpha() == strongest):
        channels = zip(
            (color.red(), color.green(), color.blue()),
            (text.red(), text.green(), text.blue()),
            strict=True,
        )
        assert all(abs(a - b) <= 2 for a, b in channels), (color.name(), text.name())


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("background", [(33, 40, 48), (255, 255, 255)], ids=["dark", "white"])
def test_the_rubber_band_is_seen_in_both_themes(
    qtbot: QtBot,
    app: QApplication,
    tmp_path: Path,
    theme: Theme,
    background: tuple[int, int, int],
) -> None:
    """It took the text's color of the light theme over a drawing that stays
    dark (maintainer, 2026-12-28)."""
    from test_point_input import mouse, plan

    apply_theme(app, theme)
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    viewport = plan(window, tmp_path)
    window.session.drafting.set_osnap(False)
    window.session.drafting.set_polar(False)
    viewport.set_crosshair(Crosshair(type="arrow"))
    viewport.set_background(background)
    viewport.ask_point((10.0, 20.0))
    mouse(viewport, QEvent.Type.MouseMove, (35.0, 20.0))
    start = viewport.screen_point((10.0, 20.0))
    bands = [
        item.color
        for item in viewport.overlay().items
        if isinstance(item, Stroke) and (start.x(), start.y()) in item.points
    ]
    assert bands
    seen = QColor(*background).lightness()
    assert all(abs(QColor(*color).lightness() - seen) > 100 for color in bands)
