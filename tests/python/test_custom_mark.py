"""The custom mark (ADR 0050 D6): a filled silhouette, head and shoulders,
drawn at 16 and 32 px in both themes, on the right of what the user made:
POLAR's additional angles in the status bar's menu and in Drafting
Settings' list, in the highlighted text's color on a highlighted row."""

import math
import xml.etree.ElementTree as ET

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QListWidget, QMenu
from pytestqt.qtbot import QtBot

from arqstudiocad.drafting import Drafting
from arqstudiocad.events import EventBus
from arqstudiocad.tracking import PolarSettings
from arqstudiocad.ui.command_icons import mark_icon, mark_icon_files
from arqstudiocad.ui.custom_mark import (
    MARK_SPACE,
    MarkDelegate,
    MarkedMenu,
    palette_theme,
)
from arqstudiocad.ui.drafting_settings_dialog import DraftingSettingsDialog
from arqstudiocad.ui.theme import THEMES, Theme, palette

FILL = {"dark": "#D4D7DC", "light": "#3D434B"}


@pytest.mark.parametrize("theme", THEMES)
def test_the_mark_is_drawn_at_16_and_32_px_in_both_themes(qtbot: QtBot, theme: Theme) -> None:
    # qtbot: drawing a pixmap needs the application.
    files = mark_icon_files("custom", theme)
    assert sorted(files) == [16, 32]
    assert all(p.is_file() for p in files.values())
    assert files[16].parent.name == ("dark-themes" if theme == "dark" else "clear-themes")
    assert files[16].parent.parent.name == "icons_marks"
    names = {p.name for p in files[16].parent.glob("*.svg")}
    assert names == {"custom-16.svg", "custom-32.svg"}, "the folder holds only the mark"
    assert not mark_icon("custom", theme).isNull()
    assert mark_icon("custom", theme).pixmap(32, 32).width() == 32
    assert mark_icon_files("LINE", theme) == {} and mark_icon("LINE", theme).isNull()


@pytest.mark.parametrize("theme", THEMES)
def test_the_mark_is_a_filled_silhouette_without_background(theme: Theme) -> None:
    """Filled in the theme's stroke color, nothing stroked, nothing behind
    it: backgrounds are kept for its later variants."""
    for size, path in mark_icon_files("custom", theme).items():
        root = ET.parse(path).getroot()
        assert root.get("viewBox") == "0 0 24 24", path.name
        assert root.get("width") == root.get("height") == str(size), path.name
        assert root.get("fill") == "none", "no background"
        (group,) = list(root)
        assert group.get("fill") == FILL[theme] and group.get("stroke") is None, path.name
        shapes = list(group)
        assert len(shapes) == 2, "a head and shoulders"
        assert all(s.tag.rsplit("}", 1)[-1] == "path" for s in shapes)
        text = path.read_text(encoding="utf-8")
        assert "<rect" not in text and "<style" not in text and "<image" not in text
    for size in (16, 32):
        dark = mark_icon_files("custom", "dark")[size].read_text(encoding="utf-8")
        light = mark_icon_files("custom", "light")[size].read_text(encoding="utf-8")
        assert dark.replace(FILL["dark"], FILL["light"]) == light, "color only"


def test_a_palette_tells_its_theme(qtbot: QtBot) -> None:
    assert palette_theme(palette("dark")) == "dark"
    assert palette_theme(palette("light")) == "light"


def colored(image: QImage, rect: QRect, color: QColor, tolerance: int = 40) -> int:
    """How many pixels of ``rect`` (in logical pixels) are near ``color``."""
    ratio = image.devicePixelRatio()
    count = 0
    for y in range(int(rect.top() * ratio), int((rect.bottom() + 1) * ratio)):
        for x in range(int(rect.left() * ratio), int((rect.right() + 1) * ratio)):
            pixel = image.pixelColor(x, y)
            if all(
                abs(a - b) <= tolerance
                for a, b in (
                    (pixel.red(), color.red()),
                    (pixel.green(), color.green()),
                    (pixel.blue(), color.blue()),
                )
            ):
                count += 1
    return count


def right(item: QRect) -> QRect:
    """The strip kept on an item's right for the mark."""
    return QRect(item.right() + 1 - MARK_SPACE, item.top(), MARK_SPACE, item.height())


def left(item: QRect) -> QRect:
    """The rest of the item: its text."""
    return QRect(item.left(), item.top(), item.width() - MARK_SPACE, item.height())


@pytest.mark.parametrize("theme", THEMES)
def test_a_marked_menu_item_shows_the_mark_on_its_right(qtbot: QtBot, theme: Theme) -> None:
    menu = MarkedMenu()
    qtbot.addWidget(menu)
    menu.setPalette(palette(theme))
    built_in = menu.addAction("90°")
    users = menu.addAction("33°")
    menu.mark(users)
    plain = QMenu()
    qtbot.addWidget(plain)
    plain.addAction("90°")
    plain.addAction("33°")
    assert menu.sizeHint().width() == plain.sizeHint().width() + MARK_SPACE, "room for it"
    menu.resize(menu.sizeHint())
    assert menu.actionGeometry(users).right() > menu.width() - 4, "the row reaches the mark"

    mark = QColor(FILL[theme])
    image = menu.grab().toImage()
    assert colored(image, right(menu.actionGeometry(users)), mark) > 20, "the user's"
    assert colored(image, right(menu.actionGeometry(built_in)), mark) == 0, "built in"

    menu.setActiveAction(users)
    highlighted = menu.palette().color(QPalette.ColorRole.HighlightedText)
    image = menu.grab().toImage()
    assert colored(image, right(menu.actionGeometry(users)), highlighted, 10) > 20

    menu.unmark(users)
    assert menu.sizeHint().width() == plain.sizeHint().width(), "no mark, no room"


@pytest.mark.parametrize("theme", THEMES)
def test_a_marked_list_shows_the_mark_on_each_items_right(qtbot: QtBot, theme: Theme) -> None:
    listing = QListWidget()
    qtbot.addWidget(listing)
    listing.setPalette(palette(theme))
    listing.setItemDelegate(MarkDelegate(listing))
    listing.addItems(["33°", "127.5°"])
    listing.resize(160, 80)
    listing.show()
    qtbot.waitExposed(listing)

    mark = QColor(FILL[theme])
    first = listing.visualItemRect(listing.item(0))
    image = listing.viewport().grab().toImage()
    assert colored(image, right(first), mark) > 20
    text = listing.palette().color(QPalette.ColorRole.Text)
    assert colored(image, left(first), text, 60) > 5, "the angle still written"

    listing.setCurrentRow(0)
    highlighted = listing.palette().color(QPalette.ColorRole.HighlightedText)
    image = listing.viewport().grab().toImage()
    assert colored(image, right(first), highlighted, 10) > 20, "white when selected"
    second = listing.visualItemRect(listing.item(1))
    assert colored(image, right(second), mark) > 20, "the others as they were"


def test_polars_additional_angles_carry_it(qtbot: QtBot) -> None:
    """In Drafting Settings' list every additional angle is the user's."""
    drafting = Drafting(EventBus())
    drafting.set_polar_settings(PolarSettings(math.pi / 2, (math.radians(33.0),)))
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    assert isinstance(dialog.additional_list.itemDelegate(), MarkDelegate)
