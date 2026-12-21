"""The start page (ADR 0063): the first tab, filling the window while in
front, with three columns: start (open, new, help), the recent drawings,
and the manuals, empty until they exist.

Delivery 1: the recent drawings as a list, without previews; the
thumbnails come with the previews (delivery 2). The list is the one of File
> Open Recent (:class:`RecentFilesMenu`): a pin or a removal here shows
there too.

:class:`FullWindow` hides the rest of the window while the page is in front
and brings it back as it was (D1).
"""

from collections.abc import Callable, Iterable

from PySide6.QtCore import QByteArray, QDateTime, QLocale, QPoint, QPointF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPalette,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QStyle,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.paths import icons_dir
from arqstudiocad.product import APP_ID, APP_NAME
from arqstudiocad.ui.command_icons import command_icon
from arqstudiocad.ui.recent_menu import RecentFilesMenu
from arqstudiocad.ui.theme import Theme

#: Below this window width the manuals fold into the left column (D7).
WIDE = 1600
#: The side columns' widths, wide and narrow (D7).
LEFT_WIDTH = (300, 250)
RIGHT_WIDTH = 340
#: The list's columns.
NAME, MODIFIED, TYPE, SIZE, PIN = range(5)
#: Where an entry keeps its path.
PATH_ROLE = Qt.ItemDataRole.UserRole


def file_size_text(size: int, locale: QLocale | None = None) -> str:
    """``412 KB``, ``1.6 MB``: traditional units, as Windows and AutoCAD
    show them (maintainer, 2026-12-21), in the locale's decimals."""
    locale = locale or QLocale()
    if size >= 1024 * 1024:
        return f"{locale.toString(size / (1024 * 1024), 'f', 1)} MB"
    return f"{locale.toString(max(1, round(size / 1024)))} KB"


def pin_icon(color: QColor, filled: bool, selected: QColor | None = None) -> QIcon:
    """A drawing pin, outlined or filled, 16 px drawn at twice the size; in
    ``selected`` on the chosen row."""
    icon = QIcon(_pin_pixmap(color, filled))
    if selected is not None:
        icon.addPixmap(_pin_pixmap(selected, filled), QIcon.Mode.Selected)
    return icon


def _pin_pixmap(color: QColor, filled: bool) -> QPixmap:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = painter.pen()
    pen.setColor(color)
    pen.setWidthF(2.4)
    painter.setPen(pen)
    head = QPainterPath()
    head.moveTo(11, 4)
    head.lineTo(21, 4)
    head.lineTo(19.5, 13)
    head.lineTo(24, 18)
    head.lineTo(24, 20)
    head.lineTo(8, 20)
    head.lineTo(8, 18)
    head.lineTo(12.5, 13)
    head.closeSubpath()
    painter.setBrush(color if filled else Qt.GlobalColor.transparent)
    painter.drawPath(head)
    painter.drawLine(QPointF(16, 20), QPointF(16, 29))
    painter.end()
    return pixmap


class ClickLabel(QLabel):
    """A label that does ``clicked`` when pressed: a wrapping check box's
    text."""

    def __init__(self, clicked: Callable[[], None]) -> None:
        super().__init__()
        self._clicked = clicked

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._clicked()


class RecentList(QTreeWidget):
    """The recent drawings: one tab stop; Enter opens, Delete removes, the
    Menu key or Shift+F10 opens the entry's menu (D7)."""

    remove_requested = Signal(object)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        item = self.currentItem()
        if event.key() == Qt.Key.Key_Delete and item is not None:
            self.remove_requested.emit(item.data(NAME, PATH_ROLE))
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and item is not None:
            self.itemActivated.emit(item, NAME)
            return
        super().keyPressEvent(event)


class StartPage(QWidget):
    """The page in the Start tab. It asks the window for what it does: the
    signals open the Open dialog, start a drawing, open a recent one."""

    open_files_requested = Signal()
    new_requested = Signal()
    recent_requested = Signal(object)
    #: The check box changed: True shows the page at start-up.
    show_at_startup_changed = Signal(bool)

    def __init__(
        self,
        recent: RecentFilesMenu,
        theme: Theme,
        show_at_startup: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("start_page")
        self._recent = recent
        self._theme = theme
        self._wide = True

        self._left = QFrame()
        self._left.setObjectName("start_page_start")
        left = QVBoxLayout(self._left)
        left.setContentsMargins(18, 18, 18, 12)
        left.setSpacing(8)
        header = QHBoxLayout()
        self._logo = QLabel()
        self._logo.setPixmap(QIcon(str(icons_dir() / f"{APP_ID}.svg")).pixmap(32, 32))
        self._name = QLabel(APP_NAME)
        font = self._name.font()
        font.setPointSizeF(font.pointSizeF() * 1.5)
        font.setBold(True)
        self._name.setFont(font)
        header.addWidget(self._logo)
        header.addWidget(self._name, 1)
        left.addLayout(header)
        left.addSpacing(10)
        self.open_button = self._button(left)
        self.open_button.clicked.connect(self.open_files_requested)
        self.new_button = self._button(left)
        self.new_button.clicked.connect(self.new_requested)
        self.help_button = self._button(left)
        self.help_button.setEnabled(False)
        self.news_button = self._button(left)
        self.news_button.setEnabled(False)
        self._fold = QVBoxLayout()
        self._fold.setContentsMargins(0, 12, 0, 0)
        left.addLayout(self._fold)
        left.addStretch(1)
        # A check box whose text wraps in the narrow column (D7): Qt's own
        # does not wrap, so its text is a label beside it that toggles it.
        self.startup_box = QCheckBox()
        self.startup_box.setChecked(not show_at_startup)
        self.startup_box.toggled.connect(lambda on: self.show_at_startup_changed.emit(not on))
        self._startup_label = ClickLabel(self.startup_box.toggle)
        self._startup_label.setWordWrap(True)
        startup = QHBoxLayout()
        startup.addWidget(self.startup_box, 0, Qt.AlignmentFlag.AlignTop)
        startup.addWidget(self._startup_label, 1)
        left.addLayout(startup)

        middle = QWidget()
        middle.setObjectName("start_page_recent")
        column = QVBoxLayout(middle)
        column.setContentsMargins(16, 16, 16, 12)
        column.setSpacing(10)
        top = QHBoxLayout()
        self._recent_title = QLabel()
        self._recent_title.setFont(self._heading_font())
        top.addWidget(self._recent_title, 1)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(200)
        self.search.textChanged.connect(self._fill)
        top.addWidget(self.search)
        column.addLayout(top)
        self.list = RecentList()
        self.list.setObjectName("start_page_list")
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setAllColumnsShowFocus(True)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setIconSize(QSize(16, 16))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)
        self.list.itemActivated.connect(self._activated)
        self.list.itemClicked.connect(self._clicked)
        self.list.remove_requested.connect(self._recent.remove)
        head = self.list.header()
        head.setStretchLastSection(False)
        head.setSectionResizeMode(NAME, QHeaderView.ResizeMode.Stretch)
        for section in (MODIFIED, TYPE, SIZE):
            head.setSectionResizeMode(section, QHeaderView.ResizeMode.ResizeToContents)
        head.setSectionResizeMode(PIN, QHeaderView.ResizeMode.Fixed)
        head.resizeSection(PIN, 28)
        self._empty = QLabel()
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setWordWrap(True)
        self._recent_stack = QStackedWidget()
        self._recent_stack.addWidget(self.list)
        self._recent_stack.addWidget(self._empty)
        column.addWidget(self._recent_stack, 1)
        self._count = QLabel()
        column.addWidget(self._count)

        self._right = QFrame()
        self._right.setObjectName("start_page_manuals")
        self._right.setFixedWidth(RIGHT_WIDTH)
        right = QVBoxLayout(self._right)
        right.setContentsMargins(16, 16, 16, 12)
        self.manuals = QWidget()
        self.manuals.setObjectName("start_page_manual_links")
        manuals = QVBoxLayout(self.manuals)
        manuals.setContentsMargins(0, 0, 0, 0)
        manuals.setSpacing(6)
        self._manuals_title = QLabel()
        self._manuals_title.setFont(self._heading_font())
        manuals.addWidget(self._manuals_title)
        self._no_manuals = QLabel()
        self._no_manuals.setWordWrap(True)
        manuals.addWidget(self._no_manuals)
        #: The manual, the videos, the command reference, the questions:
        #: disabled until their content exists (D4).
        self.manual_links = [QPushButton() for _ in range(4)]
        for link in self.manual_links:
            link.setEnabled(False)
            manuals.addWidget(link)
        self._manuals_foot = QLabel()
        self._manuals_foot.setWordWrap(True)
        manuals.addWidget(self._manuals_foot)
        self._right_layout = right
        right.addWidget(self.manuals)
        right.addStretch(1)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._left)
        row.addWidget(middle, 1)
        row.addWidget(self._right)
        self._left.setFixedWidth(LEFT_WIDTH[0])
        # Tab order (D7): the left column top to bottom, then the search
        # and the list.
        QWidget.setTabOrder(self.open_button, self.new_button)
        QWidget.setTabOrder(self.new_button, self.startup_box)
        QWidget.setTabOrder(self.startup_box, self.search)
        QWidget.setTabOrder(self.search, self.list)

        self._recent.changed.connect(self._fill)
        self.retranslate()

    def _button(self, layout: QVBoxLayout) -> QPushButton:
        button = QPushButton()
        button.setMinimumHeight(30)
        button.setStyleSheet("text-align: left; padding: 0 10px;")
        layout.addWidget(button)
        return button

    def _heading_font(self) -> QFont:
        font = self.font()
        font.setPointSizeF(font.pointSizeF() * 1.25)
        font.setBold(True)
        return font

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
        self.search.setPlaceholderText(tr("Search…"))
        self.search.setAccessibleName(tr("Search the recent files"))
        self.list.setHeaderLabels([tr("Name"), tr("Modified"), tr("Type"), tr("Size"), ""])
        self._manuals_title.setText(tr("Manuals and References"))
        self._no_manuals.setText(tr("No manuals yet. Their links come in as each one exists."))
        titles = (
            tr("User Manual"),
            tr("Getting-Started Videos"),
            tr("Command Reference"),
            tr("Frequently Asked Questions"),
        )
        for link, title in zip(self.manual_links, titles, strict=True):
            link.setText(title)
            link.setToolTip(tr("Not available yet"))
        self._manuals_foot.setText(
            tr(
                "The PDF manual opens from the installation, without a connection; "
                "the videos open in the browser."
            )
        )
        self._fill()

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.open_button.setIcon(command_icon("OPEN", theme))
        self.new_button.setIcon(command_icon("NEW", theme))
        self._fill()

    # The recent drawings

    def _pins(self) -> tuple[QIcon, QIcon]:
        palette = self.palette()
        selected = palette.color(QPalette.ColorRole.HighlightedText)
        return (
            pin_icon(palette.color(QPalette.ColorRole.PlaceholderText), False, selected),
            pin_icon(palette.color(QPalette.ColorRole.Highlight), True, selected),
        )

    def _fill(self, *_args: object) -> None:
        """The list again, keeping the chosen entry."""
        chosen = self.list.currentItem()
        chosen_path = chosen.data(NAME, PATH_ROLE) if chosen is not None else None
        query = self.search.text().strip().lower()
        paths = self._recent.recent.paths
        shown = [p for p in paths if not query or query in p.name.lower()]
        unpinned, pinned = self._pins()
        locale = QLocale()
        file_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        self.list.clear()
        for path in shown:
            is_pinned = self._recent.recent.is_pinned(path)
            item = QTreeWidgetItem()
            item.setText(NAME, path.name)
            item.setIcon(NAME, file_icon)
            item.setToolTip(NAME, str(path))
            item.setData(NAME, PATH_ROLE, path)
            item.setText(TYPE, path.suffix.lstrip(".").upper())
            try:
                stat = path.stat()
            except OSError:
                item.setText(MODIFIED, tr("not found"))
            else:
                when = QDateTime.fromSecsSinceEpoch(int(stat.st_mtime))
                item.setText(MODIFIED, locale.toString(when, QLocale.FormatType.ShortFormat))
                item.setText(SIZE, file_size_text(stat.st_size, locale))
                item.setTextAlignment(
                    SIZE, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
            item.setIcon(PIN, pinned if is_pinned else unpinned)
            item.setToolTip(PIN, tr("Unpin from the list") if is_pinned else tr("Pin to the list"))
            self.list.addTopLevelItem(item)
            if chosen_path is not None and path == chosen_path:
                self.list.setCurrentItem(item)
        first = self.list.topLevelItem(0)
        if self.list.currentItem() is None and first is not None:
            self.list.setCurrentItem(first)
        if shown:
            self._recent_stack.setCurrentWidget(self.list)
        else:
            self._empty.setText(
                tr("No recent files yet. Open a drawing or start a new one.")
                if not paths
                else tr("No recent file matches. Try another part of the name.")
            )
            self._recent_stack.setCurrentWidget(self._empty)
        count = len(self._recent.recent.pinned)
        self._count.setText(
            tr("{count} recent files, {pinned} pinned.", count=len(paths), pinned=count)
            if paths
            else ""
        )

    def _activated(self, item: QTreeWidgetItem, _column: int) -> None:
        self.recent_requested.emit(item.data(NAME, PATH_ROLE))

    def _clicked(self, item: QTreeWidgetItem, column: int) -> None:
        if column == PIN:
            path = item.data(NAME, PATH_ROLE)
            self._recent.pin(path, not self._recent.recent.is_pinned(path))

    def _show_menu(self, at: QPoint) -> None:
        item = self.list.itemAt(at) or self.list.currentItem()
        if item is None:
            return
        path = item.data(NAME, PATH_ROLE)
        pinned = self._recent.recent.is_pinned(path)
        menu = QMenu(self)
        open_action = menu.addAction(tr("&Open"))
        open_action.triggered.connect(lambda: self.recent_requested.emit(path))
        menu.setDefaultAction(open_action)
        pin = menu.addAction(tr("Unpin from the list") if pinned else tr("Pin to the list"))
        pin.triggered.connect(lambda: self._recent.pin(path, not pinned))
        menu.addAction(tr("Remove from List")).triggered.connect(lambda: self._recent.remove(path))
        rect = self.list.visualItemRect(item)
        menu.exec(self.list.viewport().mapToGlobal(rect.bottomLeft()))

    # Small screens

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._fit(self.width() >= WIDE)

    def _fit(self, wide: bool) -> None:
        """Below :data:`WIDE` the manuals fold into the left column and the
        side columns narrow (D7)."""
        if wide == self._wide:
            return
        self._wide = wide
        if wide:
            self._fold.removeWidget(self.manuals)
            self._right_layout.insertWidget(0, self.manuals)
        else:
            self._right_layout.removeWidget(self.manuals)
            self._fold.addWidget(self.manuals)
        self._right.setVisible(wide)
        self._left.setFixedWidth(LEFT_WIDTH[0 if wide else 1])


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
    ) -> None:
        """``keep``: the toolbars that stay (the document tabs' strip);
        ``before`` runs before hiding (slid-out palettes slide back),
        ``after`` after the arrangement is back (auto-hidden palettes stay
        hidden)."""
        self._window = window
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
