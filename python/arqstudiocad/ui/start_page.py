"""The start page (ADR 0063): the first tab, filling the window while in
front, with three columns: start (open, new, help), the recent drawings with
their previews (:mod:`arqstudiocad.ui.start_page_files`), and the manuals,
disabled until they exist.

The recent drawings are the one list of File > Open Recent
(:class:`RecentFilesMenu`): a pin or a removal here shows there too.

:class:`FullWindow` hides the rest of the window while the page is in front
and brings it back as it was (D1).
"""

import sys
from collections.abc import Callable, Iterable
from itertools import pairwise
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QByteArray, QDateTime, QLocale, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QEnterEvent,
    QFontMetrics,
    QIcon,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.paths import icons_dir
from arqstudiocad.product import APP_ID, APP_NAME
from arqstudiocad.recent_files import LIMIT
from arqstudiocad.ui.command_icons import command_icon, start_icon
from arqstudiocad.ui.interface_font import (
    fix_height,
    fix_width,
    follow,
    grown,
    line_height,
    relative,
    section,
)
from arqstudiocad.ui.previews import Previews
from arqstudiocad.ui.recent_menu import RecentFilesMenu
from arqstudiocad.ui.start_page_files import (
    DATE_ROLE,
    FOUND_ROLE,
    PATH_ROLE,
    PICTURE_ROLE,
    PINNED_ROLE,
    SIZE_ROLE,
    TYPE_ROLE,
    ListHeadings,
    RecentDrawings,
    View,
    file_size_text,
    small_font,
    strong_font,
)
from arqstudiocad.ui.theme import Theme

#: Below this window width the manuals fold into the left column (D7).
WIDE = 1600
#: The side columns' widths, wide and narrow (D7).
LEFT_WIDTH = (300, 250)
RIGHT_WIDTH = 340
#: The width of the badge on a manual's card.
BADGE = 42

#: What to do with a recent drawing that is not found (ADR 0065 D3).
Missing = Literal["remove", "browse", "keep"]


class ClickLabel(QLabel):
    """A label that does ``clicked`` when pressed: a wrapping check box's
    text."""

    def __init__(self, clicked: Callable[[], None]) -> None:
        super().__init__()
        self._clicked = clicked

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._clicked()


class Rule(QWidget):
    """A line, one pixel wide or tall, in the palette's Mid."""

    def __init__(self, vertical: bool) -> None:
        super().__init__()
        if vertical:
            self.setFixedWidth(1)
        else:
            self.setFixedHeight(1)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        QPainter(self).fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Mid))


class PageButton(QPushButton):
    """A flat button of the page: a frame, its icon and text on the left,
    its shortcut on the right."""

    def __init__(self) -> None:
        super().__init__()
        fix_height(self, 30, 8)
        self.keys = ""

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802 (Qt API)
        super().enterEvent(event)
        self.update()

    def frame(self, painter: QPainter) -> None:
        """The background and the frame, for the button's state."""
        role = QPalette.ColorRole
        palette = self.palette()
        back = role.Button
        if self.isEnabled() and self.isDown():
            back = role.Mid
        elif self.isEnabled() and self.underMouse():
            back = role.Midlight
        edge = role.Highlight if self.hasFocus() else role.Mid
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(palette.color(edge))
        painter.setBrush(palette.color(back))
        painter.drawRoundedRect(self.rect().toRectF().adjusted(0.5, 0.5, -0.5, -0.5), 2, 2)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        self.frame(painter)
        middle = Qt.AlignmentFlag.AlignVCenter
        inside = self.rect().adjusted(11, 0, -10, 0)
        painter.setOpacity(1.0 if self.isEnabled() else 0.45)
        self.icon().paint(painter, QRect(inside.left(), (self.height() - 16) // 2, 16, 16))
        painter.setOpacity(1.0)
        painter.setPen(self.palette().color(QPalette.ColorRole.ButtonText))
        painter.drawText(
            inside.adjusted(24, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | middle, self.text()
        )
        painter.setOpacity(0.75)
        painter.drawText(inside, Qt.AlignmentFlag.AlignRight | middle, self.keys)


class ManualLink(PageButton):
    """A manual's place: a card with its badge, title and what it holds, or
    a plain row in the narrow column."""

    @property
    def words(self) -> int:
        """The width of the card's words, beside the badge."""
        return grown(RIGHT_WIDTH, "start_page") - 32 - 21 - grown(BADGE, "start_page") - 10

    def __init__(self, badge: str, card: bool) -> None:
        super().__init__()
        self._badge = badge
        self._card = card
        self.about = ""
        follow(self, ManualLink._fit)

    def set_words(self, title: str, about: str) -> None:
        self.setText(title)
        self.about = about
        self.setAccessibleDescription(about)
        self._fit()

    def _fit(self) -> None:
        height = line_height(self.fontMetrics(), 24)
        if self._card:
            height = max(
                46, 12 + QFontMetrics(strong_font(self.font())).height() + self._about_height()
            )
        self.setFixedHeight(height)

    def _about_height(self) -> int:
        wrap = Qt.TextFlag.TextWordWrap
        metrics = QFontMetrics(small_font(self.font()))
        return metrics.boundingRect(QRect(0, 0, self.words, 200), wrap, self.about).height()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        palette = self.palette()
        badge = strong_font(self.font())
        badge.setPointSizeF(max(6.0, badge.pointSizeF() * 0.84))
        text = palette.color(QPalette.ColorRole.ButtonText)
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        if not self._card:
            painter.setPen(text)
            painter.drawText(
                self.rect().adjusted(grown(40, "start_page"), 0, 0, 0), left, self.text()
            )
            painter.setFont(badge)
            painter.drawText(self.rect().adjusted(4, 0, 0, 0), left, self._badge)
            return
        self.frame(painter)
        box = QRect(11, (self.height() - 30) // 2, grown(BADGE, "start_page"), 30)
        painter.setPen(palette.color(QPalette.ColorRole.Mid))
        painter.drawRect(box.toRectF().adjusted(0.5, 0.5, -0.5, -0.5))
        painter.setPen(text)
        painter.setFont(badge)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self._badge)
        title = strong_font(self.font())
        high = QFontMetrics(title).height()
        about = self._about_height()
        top = (self.height() - high - about) // 2
        painter.setFont(title)
        painter.drawText(QRect(21 + box.width(), top, self.words, high), left, self.text())
        painter.setFont(small_font(self.font()))
        painter.drawText(
            QRect(21 + box.width(), top + high, self.words, about),
            int(Qt.TextFlag.TextWordWrap),
            self.about,
        )


#: The manuals' badges, in order: the manual, the videos, the command
#: reference, the frequent questions.
BADGES = ("PDF", "▶", "CMD", "?")


class Manuals(QWidget):
    """The manuals and references (D4): their links, disabled until their
    content exists. ``cards`` for the right column; without, for the foot of
    the left one on a narrow window."""

    def __init__(self, cards: bool) -> None:
        super().__init__()
        self._cards = cards
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8 if cards else 4)
        self._title = QLabel()
        self._title.setFont(strong_font(self.font()))
        if cards:
            relative(self._title, HEADING, name="start_page")
        self._none = QLabel()
        self._later = QLabel()
        self._later.setWordWrap(True)
        self._book = QLabel()
        if cards:
            layout.addWidget(self._title)
            words = QWidget()
            inside = QVBoxLayout(words)
            inside.setContentsMargins(12, 16, 12, 16)
            inside.setSpacing(6)
            center = Qt.AlignmentFlag.AlignCenter
            for label in (self._book, self._none, self._later):
                label.setAlignment(center)
                inside.addWidget(label)
            self._later.setForegroundRole(QPalette.ColorRole.PlaceholderText)
            layout.addWidget(Framed(words))
        else:
            layout.addWidget(Rule(vertical=False))
            layout.addSpacing(6)
            layout.addWidget(self._title)
            layout.addWidget(self._later)
        self.links = [ManualLink(badge, cards) for badge in BADGES]
        for link in self.links:
            link.setEnabled(False)
            layout.addWidget(link)

    def retranslate(self) -> None:
        self._title.setText(tr("Manuals and References"))
        none = tr("No manuals yet")
        later = tr("Their links come in as each one exists.")
        self._none.setText(none)
        self._later.setText(later if self._cards else f"{none}. {later}")
        words = (
            (tr("User Manual"), tr("How the application works, chapter by chapter")),
            (tr("Getting-Started Videos"), tr("First steps, drawing, dimensions, printing")),
            (tr("Command Reference"), tr("Each command, its options and variables")),
            (tr("Frequently Asked Questions"), tr("DWG, units, printing")),
        )
        for link, (title, about) in zip(self.links, words, strict=True):
            link.set_words(title, about)
            link.setToolTip(tr("Not available yet"))

    def set_theme(self, theme: Theme) -> None:
        self._book.setPixmap(faded(start_icon("manuals", theme), 34, self.devicePixelRatioF()))


def keys_text(keys: QKeySequence) -> str:
    """``Ctrl+O`` in every language, as the tooltips say it; macOS's signs
    there."""
    form = QKeySequence.SequenceFormat
    return keys.toString(form.NativeText if sys.platform == "darwin" else form.PortableText)


#: How much larger than the text a column's heading is.
HEADING = 1.25


def faded(icon: QIcon, size: int, ratio: float) -> QPixmap:
    """``icon`` ``size`` pixels tall, dimmed as muted text."""
    drawn = icon.pixmap(QSize(size, size), ratio)
    pixmap = QPixmap(drawn.size())
    pixmap.setDevicePixelRatio(drawn.devicePixelRatio())
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setOpacity(0.6)
    painter.drawPixmap(0, 0, drawn)
    painter.end()
    return pixmap


def scrolled(column: QWidget, width: int) -> QScrollArea:
    """``column`` in an area ``width`` wide that scrolls when the window is
    too low for it (D7)."""
    area = QScrollArea()
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidgetResizable(True)
    area.setWidget(column)
    area.setFixedWidth(width)
    return area


class StartPage(QWidget):
    """The page in the Start tab. It asks the window for what it does: the
    signals open the Open dialog, start a drawing, open a recent one."""

    open_files_requested = Signal()
    new_requested = Signal()
    recent_requested = Signal(object)
    #: Browse… for a recent drawing not found: its path.
    browse_requested = Signal(object)
    #: The check box changed: True shows the page at start-up.
    show_at_startup_changed = Signal(bool)
    #: The recent drawings' view was changed: ``thumbnails`` or ``list``.
    view_changed = Signal(str)

    def __init__(
        self,
        recent: RecentFilesMenu,
        theme: Theme,
        show_at_startup: bool = True,
        parent: QWidget | None = None,
        previews: Previews | None = None,
        view: View = "thumbnails",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("start_page")
        self._recent = recent
        self._theme = theme
        self._previews = previews
        #: The page has been painted: from then on it asks for the pictures.
        self._painted = False
        self._wide = True

        self._left = scrolled(self._start_column(show_at_startup), LEFT_WIDTH[0])
        self._right = QWidget()
        self.manuals = Manuals(cards=True)
        self._manuals_foot = QLabel()
        self._manuals_foot.setWordWrap(True)
        references = QWidget()
        column = QVBoxLayout(references)
        column.setContentsMargins(16, 16, 16, 12)
        column.addWidget(self.manuals)
        column.addStretch(1)
        column.addWidget(self._manuals_foot)
        beside = QHBoxLayout(self._right)
        beside.setContentsMargins(0, 0, 0, 0)
        beside.setSpacing(0)
        beside.addWidget(Rule(vertical=True))
        self._references = scrolled(references, RIGHT_WIDTH - 1)
        beside.addWidget(self._references)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._left)
        row.addWidget(Rule(vertical=True))
        row.addWidget(self._recent_column(), 1)
        row.addWidget(self._right)
        # Tab order (D7): the left column top to bottom, the search, the two
        # views, the list.
        order = (
            self.open_button,
            self.new_button,
            self.news_button,
            self.startup_box,
            self.search,
            *self.view_buttons.values(),
            self.list,
        )
        for before, after in pairwise(order):
            QWidget.setTabOrder(before, after)

        self._recent.changed.connect(self._fill)
        if previews is not None:
            previews.ready.connect(self._show_picture)
        self._show_view(view)
        self.set_theme(theme)
        section(self, "start_page")
        follow(self, StartPage._font_changed)
        self.retranslate()

    # The columns

    def _start_column(self, show_at_startup: bool) -> QWidget:
        content = QWidget()
        left = QVBoxLayout(content)
        left.setContentsMargins(18, 18, 18, 12)
        left.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(QIcon(str(icons_dir() / f"{APP_ID}.svg")).pixmap(32, 32))
        name = QLabel(APP_NAME)
        name.setFont(strong_font(name.font()))
        relative(name, 1.5, name="start_page")
        header.addWidget(logo)
        header.addWidget(name, 1)
        left.addLayout(header)
        left.addSpacing(10)
        self.open_button = PageButton()
        self.open_button.clicked.connect(self.open_files_requested)
        self.new_button = PageButton()
        self.new_button.clicked.connect(self.new_requested)
        self.help_button = PageButton()
        self.help_button.setEnabled(False)
        self.news_button = PageButton()
        self.news_button.setEnabled(False)
        for button, keys in (
            (self.open_button, QKeySequence.StandardKey.Open),
            (self.new_button, QKeySequence.StandardKey.New),
            (self.help_button, QKeySequence.StandardKey.HelpContents),
            (self.news_button, None),
        ):
            if keys is not None:
                button.keys = keys_text(QKeySequence(keys))
            left.addWidget(button)
        self.folded_manuals = Manuals(cards=False)
        self.folded_manuals.hide()
        left.addSpacing(4)
        left.addWidget(self.folded_manuals)
        left.addStretch(1)
        # A check box whose text wraps in the narrow column (D7): Qt's own
        # does not wrap, so its text is a label beside it that toggles it.
        self.startup_box = QCheckBox()
        self.startup_box.setChecked(not show_at_startup)
        self.startup_box.toggled.connect(lambda on: self.show_at_startup_changed.emit(not on))
        self._startup_label = ClickLabel(self.startup_box.toggle)
        self._startup_label.setWordWrap(True)
        startup = QHBoxLayout()
        startup.setSpacing(6)
        startup.addWidget(self.startup_box, 0, Qt.AlignmentFlag.AlignTop)
        startup.addWidget(self._startup_label, 1)
        left.addLayout(startup)
        return content

    def _recent_column(self) -> QWidget:
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(16, 16, 16, 12)
        column.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(8)
        self._recent_title = QLabel()
        self._recent_title.setFont(strong_font(self.font()))
        relative(self._recent_title, HEADING, name="start_page")
        top.addWidget(self._recent_title, 1)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        fix_width(self.search, 190, "start_page")
        fix_height(self.search, 24)
        self.search.textChanged.connect(self._fill)
        top.addWidget(self.search)
        #: The two views' buttons, by view.
        self.view_buttons: dict[View, QToolButton] = {}
        views = QHBoxLayout()
        views.setSpacing(1)
        group = QButtonGroup(self)
        for view in ("thumbnails", "list"):
            button = QToolButton()
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setFixedSize(26, 24)
            button.setIconSize(QSize(16, 16))
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(lambda _on=False, v=view: self.set_view(v))
            group.addButton(button)
            views.addWidget(button)
            self.view_buttons[view] = button
        top.addLayout(views)
        column.addLayout(top)

        self.list = RecentDrawings()
        self.list.setObjectName("start_page_list")
        self.list.open_requested.connect(self.open_path)
        self.list.pin_requested.connect(self._toggle_pin)
        self.list.remove_requested.connect(self._recent.remove)
        self.list.menu_requested.connect(self._show_menu)
        self.headings = ListHeadings(self.list, self._heading_titles)
        entries = QWidget()
        self._entries = QVBoxLayout(entries)
        self._entries.setSpacing(0)
        self._entries.addWidget(self.headings)
        self._entries.addWidget(self.list, 1)
        self._empty_icon = QLabel()
        self._empty_title = QLabel()
        self._empty_text = QLabel()
        self._empty_text.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.empty = QWidget()
        nothing = QVBoxLayout(self.empty)
        nothing.setSpacing(8)
        nothing.addStretch(1)
        for label in (self._empty_icon, self._empty_title, self._empty_text):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            nothing.addWidget(label)
        nothing.addStretch(1)
        self.recent_stack = QStackedWidget()
        self.recent_stack.addWidget(entries)
        self.recent_stack.addWidget(self.empty)
        frame = Framed(self.recent_stack)
        column.addWidget(frame, 1)
        self._count = QLabel()
        self._count.setWordWrap(True)
        column.addWidget(self._count)
        return content

    # Language and theme

    def retranslate(self) -> None:
        self.open_button.setText(tr("Open Files…"))
        self.open_button.setToolTip(tr("Open one or more drawings (OPEN, Ctrl+O)"))
        self.new_button.setText(tr("New Drawing"))
        self.new_button.setToolTip(tr("Start a new drawing (NEW, Ctrl+N)"))
        self.help_button.setText(tr("Help and Support"))
        self.help_button.setToolTip(tr("Available once the manual exists"))
        self.news_button.setText(tr("What's New"))
        self.news_button.setToolTip(tr("Available once the release notes exist"))
        self._startup_label.setText(tr("Do not show the start page at start-up"))
        self.startup_box.setAccessibleName(self._startup_label.text())
        self._recent_title.setText(tr("Recent Files"))
        self.list.setAccessibleName(tr("Recent Files"))
        self.search.setPlaceholderText(tr("Search…"))
        self.search.setAccessibleName(tr("Search the recent files"))
        titles: dict[View, str] = {"thumbnails": tr("Thumbnails"), "list": tr("List")}
        for view, button in self.view_buttons.items():
            button.setToolTip(titles[view])
            button.setAccessibleName(titles[view])
        self.manuals.retranslate()
        self.folded_manuals.retranslate()
        self._manuals_foot.setText(
            tr(
                "The PDF manual opens from the installation, without a connection; "
                "the videos open in the browser."
            )
        )
        self._fill()

    def _heading_titles(self) -> list[str]:
        return [tr("Thumbnail"), tr("Name"), tr("Modified"), tr("Type"), tr("Size")]

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.open_button.setIcon(command_icon("OPEN", theme))
        self.new_button.setIcon(command_icon("NEW", theme))
        self.help_button.setIcon(start_icon("help", theme))
        self.news_button.setIcon(start_icon("whats-new", theme))
        for view, button in self.view_buttons.items():
            button.setIcon(start_icon(view, theme))
        self.list.sheet = start_icon("drawing-file", theme)
        self._empty_icon.setPixmap(faded(self.list.sheet, 44, self.devicePixelRatioF()))
        self.manuals.set_theme(theme)
        self.list.viewport().update()

    # The recent drawings

    def set_view(self, view: View) -> None:
        """Shows the recent drawings as ``view`` and tells to remember it."""
        if view != self.list.view:
            self._show_view(view)
            self.view_changed.emit(view)

    def _show_view(self, view: View) -> None:
        self.view_buttons[view].setChecked(True)
        self.headings.setVisible(view == "list")
        margin = 5 if view == "thumbnails" else 0
        self._entries.setContentsMargins(margin, margin, margin, margin)
        self.list.set_view(view)

    def _fill(self, *_args: object) -> None:
        """The entries again, keeping the chosen one."""
        chosen = self.list.currentItem()
        chosen_path = chosen.data(PATH_ROLE) if chosen is not None else None
        row = self.list.currentRow()
        query = self.search.text().strip().lower()
        paths = self._recent.recent.paths
        shown = [p for p in paths if not query or query in p.name.lower()]
        self.list.clear()
        for path in shown:
            self.list.addItem(self._entry(path))
        self.list.fit()
        self.list.choose(shown.index(chosen_path) if chosen_path in shown else max(0, row))
        if not shown:
            self._empty_title.setText(
                tr("No recent files yet") if not paths else tr("No recent file matches")
            )
            self._empty_text.setText(
                tr("Open a drawing or start a new one.")
                if not paths
                else tr("Try another part of the name.")
            )
        self.recent_stack.setCurrentIndex(0 if shown else 1)
        pinned = len(self._recent.recent.pinned)
        text = ""
        if paths and pinned:
            text = tr(
                "{count} recent files, {pinned} pinned (the pinned do not count "
                "towards the limit of {limit}).",
                count=len(paths),
                pinned=pinned,
                limit=LIMIT,
            )
        elif paths:
            text = tr("{count} recent files, {pinned} pinned.", count=len(paths), pinned=0)
        self._count.setText(text)

    def _entry(self, path: Path) -> QListWidgetItem:
        locale = QLocale()
        item = QListWidgetItem(path.name)
        item.setData(PATH_ROLE, path)
        kind = path.suffix.lstrip(".").upper()
        item.setData(TYPE_ROLE, kind)
        item.setData(PINNED_ROLE, self._recent.recent.is_pinned(path))
        try:
            stat = path.stat()
        except OSError:
            item.setData(FOUND_ROLE, False)
            date, size = tr("not found"), ""
        else:
            item.setData(FOUND_ROLE, True)
            when = QDateTime.fromSecsSinceEpoch(int(stat.st_mtime))
            date = locale.toString(when, QLocale.FormatType.ShortFormat)
            size = file_size_text(stat.st_size, locale)
            if self._previews is not None:
                item.setData(PICTURE_ROLE, self._previews.picture(path, ask=self._painted))
        item.setData(DATE_ROLE, date)
        item.setData(SIZE_ROLE, size)
        said = [path.name, date, kind, size]
        if item.data(PINNED_ROLE):
            said.append(tr("pinned"))
        item.setData(Qt.ItemDataRole.AccessibleTextRole, ", ".join(t for t in said if t))
        return item

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        if not self._painted:
            self._painted = True
            QTimer.singleShot(0, self, self._ask_pictures)

    def _ask_pictures(self) -> None:
        """The pictures, asked for once the page is on screen: read while
        it was being made, they took Python's time from it, and the window
        answered later (ADR 0063 D5)."""
        if self._previews is None:
            return
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(FOUND_ROLE):
                item.setData(PICTURE_ROLE, self._previews.picture(item.data(PATH_ROLE)))

    def _show_picture(self, path: Path) -> None:
        """A drawing's picture was read."""
        if self._previews is None:
            return
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(PATH_ROLE) == path:
                item.setData(PICTURE_ROLE, self._previews.picture(path))

    def open_path(self, path: Path) -> None:
        """Opens ``path``; one not found asks what to do (ADR 0065 D3)."""
        if path.is_file():
            self.recent_requested.emit(path)
            return
        answer = self.ask_missing(path)
        if answer == "remove":
            self._recent.remove(path)
        elif answer == "browse":
            self.browse_requested.emit(path)

    def ask_missing(self, path: Path) -> Missing:
        """Remove from List, Browse… or Keep It (Esc)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("Recent Files"))
        box.setText(
            tr(
                "{name} is not in {folder}. It may have been moved or renamed, "
                "or its drive may not be connected.",
                name=path.name,
                folder=str(path.parent),
            )
        )
        remove = box.addButton(tr("&Remove from List"), QMessageBox.ButtonRole.DestructiveRole)
        browse = box.addButton(tr("&Browse…"), QMessageBox.ButtonRole.ActionRole)
        keep = box.addButton(tr("&Keep It"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.exec()
        if box.clickedButton() is remove:
            return "remove"
        return "browse" if box.clickedButton() is browse else "keep"

    def _toggle_pin(self, path: Path) -> None:
        self._recent.pin(path, not self._recent.recent.is_pinned(path))

    def entry_menu(self, path: Path) -> QMenu:
        """An entry's menu: Open, Pin or Unpin, Remove from List."""
        menu = QMenu(self)
        open_action = menu.addAction(tr("&Open"))
        open_action.triggered.connect(lambda: self.open_path(path))
        menu.setDefaultAction(open_action)
        pinned = self._recent.recent.is_pinned(path)
        pin = menu.addAction(tr("Unpin from the list") if pinned else tr("Pin to the list"))
        pin.triggered.connect(lambda: self._toggle_pin(path))
        menu.addAction(tr("Remove from List")).triggered.connect(lambda: self._recent.remove(path))
        return menu

    def _show_menu(self, path: Path, at: QPoint) -> None:
        menu = self.entry_menu(path)
        menu.exec(at)
        menu.deleteLater()

    # Small screens

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """Below :data:`WIDE` the manuals fold into the left column and the
        side columns narrow (D7)."""
        wide = self.width() >= grown(WIDE, "start_page")
        if wide != self._wide:
            self._wide = wide
            self._fit_columns()

    def _font_changed(self) -> None:
        if self.isVisible():
            self._fit()
        self._fit_columns()

    def _fit_columns(self) -> None:
        """The side columns shown and their widths, wider with a larger
        font (ADR 0068 D4)."""
        wide = self._wide
        self._right.setVisible(wide)
        self.folded_manuals.setVisible(not wide)
        self._left.setFixedWidth(grown(LEFT_WIDTH[0 if wide else 1], "start_page"))
        self._right.setFixedWidth(grown(RIGHT_WIDTH, "start_page"))
        self._references.setFixedWidth(grown(RIGHT_WIDTH, "start_page") - 1)


class Framed(QWidget):
    """``inside`` on the palette's Base, in a frame one pixel wide."""

    def __init__(self, inside: QWidget) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.addWidget(inside)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.color(QPalette.ColorRole.Base))
        painter.setPen(palette.color(QPalette.ColorRole.Mid))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))


class FullWindow:
    """While the start page is in front, the window shows only its title
    bar, menu bar and document tabs (ADR 0063 D1): the ribbon or toolbars,
    the palettes, the command window and the status bar hide, and come back
    as they were. The workspace's saved arrangement is never taken from
    this state: :attr:`active` tells the window not to save it."""

    def __init__(
        self,
        window: QMainWindow,
        keep: Iterable[QWidget],
        before: Callable[[], None] = lambda: None,
        after: Callable[[], None] = lambda: None,
        changed: Callable[[bool], None] = lambda _active: None,
    ) -> None:
        """``keep``: the toolbars that stay (the document tabs' strip);
        ``before`` runs before hiding (slid-out palettes slide back),
        ``after`` after the arrangement is back (auto-hidden palettes stay
        hidden); ``changed`` tells when Start comes to the front (True) and
        when it leaves it."""
        self._window = window
        self._changed = changed
        self._keep = list(keep)
        self._before = before
        self._after = after
        self._hidden: list[QWidget] = []
        self._state = QByteArray()
        self._status_shown = False
        self.active = False

    def enter(self) -> None:
        if self.active:
            return
        self._before()
        window = self._window
        self._state = window.saveState()
        bars = [b for b in window.findChildren(QToolBar) if b.parent() is window]
        docks = [d for d in window.findChildren(QDockWidget) if d.parent() is window]
        self._hidden = [w for w in (*bars, *docks) if w.isVisible() and w not in self._keep]
        self.active = True
        for widget in self._hidden:
            widget.hide()
        status = window.statusBar()
        self._status_shown = status.isVisible()
        status.hide()
        self._changed(True)

    def leave(self) -> None:
        if not self.active:
            return
        self.active = False
        window = self._window
        # The saved arrangement shows them again where they were; showing
        # them one by one first would leave Qt a stray tab bar.
        window.restoreState(self._state)
        for widget in self._hidden:
            if widget.isHidden():
                widget.show()
        window.statusBar().setVisible(self._status_shown)
        self._hidden = []
        self._after()
        self._changed(False)
