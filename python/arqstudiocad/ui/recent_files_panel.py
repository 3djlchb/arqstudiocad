"""Recent Files in the quick access toolbar (ADR 0065): a button
after Open whose ▾ opens the recent drawings as a list.

The list is the one of File > Open Recent and the start page
(:class:`RecentFilesMenu`): a pin, an opening or a removal here shows there
too. Pinned drawings first, then the recent ones; each row has its shortcut
1 to 9, its thumbnail (the preview the drawing keeps, read in the
background as the start page's; a file icon without one), its name, its
folder, when it was last used, its pin and a ⋯ menu. The row under the
pointer, or chosen with the keyboard, shows larger beside the list. Search
filters by name and folder; the order (by last use, by name, by type) is
kept in the settings. A drawing no longer found is struck through, and
opening it offers to remove it, to look for it, or to keep it.
"""

from collections.abc import Iterable
from pathlib import Path, PurePath

from PySide6.QtCore import (
    QDateTime,
    QEvent,
    QLocale,
    QPoint,
    QRect,
    QSettings,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QActionEvent,
    QColor,
    QDesktopServices,
    QEnterEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPixmap,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from arqstudiocad.i18n import tr
from arqstudiocad.recent_files import same_file
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.interface_font import relative, section, section_font
from arqstudiocad.ui.previews import Previews
from arqstudiocad.ui.recent_menu import RecentFilesMenu
from arqstudiocad.ui.start_page_files import corner_color, file_size_text, pin_icon
from arqstudiocad.ui.theme import Theme

#: Where the list's order is kept.
SORT_SETTING = "recent_files_sort"
#: The orders: as used (the list's own), by name, by type.
BY_USE, BY_NAME, BY_TYPE = "use", "name", "type"
SORTS = (BY_USE, BY_NAME, BY_TYPE)
#: Where a row keeps its drawing's path.
PATH_ROLE = Qt.ItemDataRole.UserRole
#: The list's width, as the approved mockup's.
WIDTH = 460
#: The house orange of the panel's top edge (ADR 0061 D7).
EDGE = "#FF8A1F"
#: A row's height and its thumbnail, and the larger preview beside the list:
#: its picture and its width, as the approved mockup's.
ROW_HEIGHT = 40
THUMBNAIL = QSize(56, 32)
PEEK_PICTURE = QSize(252, 139)
PEEK_WIDTH = 270
#: The gap between the list and the preview.
PEEK_GAP = 4
#: The pictures are asked for this long after the list shows, in
#: milliseconds: reading them would hold its first frame.
PICTURES_AFTER = 20
#: "not found", in the row's date.
MISSING_COLOR = "#E5484D"
#: The rows the list shows before it scrolls.
VISIBLE_ROWS = 9


def when_text(seconds: float, now: QDateTime | None = None, locale: QLocale | None = None) -> str:
    """``today 9:15``, ``yesterday``, else the locale's short date."""
    locale = locale or QLocale()
    now = now or QDateTime.currentDateTime()
    when = QDateTime.fromSecsSinceEpoch(int(seconds))
    days = when.date().daysTo(now.date())
    if days == 0:
        return tr("today {time}", time=locale.toString(when.time(), QLocale.FormatType.ShortFormat))
    if days == 1:
        return tr("yesterday")
    return locale.toString(when.date(), QLocale.FormatType.ShortFormat)


def in_order(paths: Iterable[Path], sort: str) -> list[Path]:
    """``paths`` in the order ``sort`` names; by use keeps the list's."""
    paths = list(paths)
    if sort == BY_NAME:
        return sorted(paths, key=lambda p: p.name.lower())
    if sort == BY_TYPE:
        return sorted(paths, key=lambda p: (p.suffix.lower(), p.name.lower()))
    return paths


def matches(path: PurePath, query: str) -> bool:
    """Whether ``path``'s name or folder holds ``query``, case ignored, and
    either separator for the other: ``/`` finds Windows folders too."""
    query = query.strip().lower().replace("\\", "/")
    folder = str(path.parent).lower().replace("\\", "/")
    return not query or query in path.name.lower() or query in folder


def folder_text(path: PurePath) -> str:
    """The drawing's folder as the row shows it, ending in its separator."""
    folder = str(path.parent)
    separator = "\\" if "\\" in folder else "/"
    return folder if folder.endswith(separator) else folder + separator


def last_used_text(recent: RecentFilesMenu, path: Path, modified: float) -> str:
    """When ``path`` was last used; when it was ``modified`` for a drawing
    listed before the uses were kept."""
    used = recent.recent.last_used(path)
    return when_text(modified if used is None else used)


class Picture(QWidget):
    """A drawing's picture, whole, on its own background, in a thin frame;
    without one, a file icon."""

    def __init__(self, size: QSize, icon: QIcon, icon_size: int) -> None:
        super().__init__()
        self.setFixedSize(size)
        self._icon = icon
        self._icon_size = icon_size
        #: The picture shown, None without one.
        self.picture: QPixmap | None = None
        #: It at this size, reduced once.
        self._reduced: QPixmap | None = None
        self._ground = QColor()

    def set_picture(self, picture: QPixmap | None) -> None:
        self.picture = None if picture is None or picture.isNull() else picture
        self._reduced = None
        if self.picture is not None:
            self._ground = corner_color(self.picture)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        palette = self.palette()
        inside = self.rect().adjusted(1, 1, -1, -1)
        if self.picture is None:
            painter.fillRect(self.rect(), palette.color(QPalette.ColorRole.Base))
            place = QRect(0, 0, self._icon_size, self._icon_size)
            place.moveCenter(inside.center())
            self._icon.paint(painter, place)
        else:
            painter.fillRect(self.rect(), self._ground)
            size = self.picture.size().scaled(inside.size(), Qt.AspectRatioMode.KeepAspectRatio)
            if self._reduced is None:
                self._reduced = self.picture.scaled(
                    (size.toSizeF() * self.devicePixelRatioF()).toSize(),
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            place = QRect(QPoint(0, 0), size)
            place.moveCenter(inside.center())
            painter.drawPixmap(place, self._reduced)
        painter.setPen(palette.color(QPalette.ColorRole.Mid))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))


class ElidedLabel(QLabel):
    """A line cut with … where its place ends: it never widens the row."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        shown = QFontMetrics(self.font()).elidedText(
            self.text(), Qt.TextElideMode.ElideRight, self.width()
        )
        side = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.drawText(self.rect(), side, shown)


class RecentPeek(QFrame):
    """The drawing under the pointer, larger, beside the list: its picture,
    name, whole path, last use, size and type (ADR 0065 D2)."""

    def __init__(self, panel: "RecentFilesPanel") -> None:
        super().__init__(panel, Qt.WindowType.ToolTip)
        section(self, "ribbon")
        self.setObjectName("recent_peek")
        self.setStyleSheet("#recent_peek { border: 1px solid palette(mid); }")
        self.setFixedWidth(PEEK_WIDTH)
        self._panel = panel
        self.path: Path | None = None
        self.picture = Picture(PEEK_PICTURE, panel.file_icon, 32)
        self.no_picture = QLabel()
        self.no_picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.no_picture.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        # In the picture's place, under the icon.
        over = QVBoxLayout(self.picture)
        over.addStretch(1)
        over.addWidget(self.no_picture)
        self.name = QLabel()
        bold = self.name.font()
        bold.setBold(True)
        self.name.setFont(bold)
        self.whole_path = QLabel()
        self.whole_path.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.about = QLabel()
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(6)
        column.addWidget(self.picture)
        for label in (self.name, self.whole_path, self.about):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            column.addWidget(label)

    def show_drawing(self, path: Path) -> None:
        self.path = path
        self.name.setText(_breakable(path.name))
        self.whole_path.setText(_breakable(str(path)))
        self.name.setAccessibleName(path.name)
        self.whole_path.setAccessibleName(str(path))
        recent = self._panel.recent
        try:
            stat = path.stat()
        except OSError:
            self.about.setText(tr("Not found in its folder."))
        else:
            when = last_used_text(recent, path, stat.st_mtime)
            used = recent.recent.last_used(path) is not None
            parts = (
                tr("Used {when}", when=when) if used else tr("Modified {when}", when=when),
                file_size_text(stat.st_size),
                path.suffix.lstrip(".").upper(),
            )
            self.about.setText(" · ".join(part for part in parts if part))
        self.show_picture()
        layout = self.layout()
        assert layout is not None
        self.setFixedHeight(layout.totalHeightForWidth(PEEK_WIDTH))
        self._place()
        self.show()

    def show_picture(self) -> None:
        """Its picture, as read by now."""
        assert self.path is not None
        self.picture.set_picture(self._panel.picture(self.path))
        self.no_picture.setText(tr("No preview saved"))
        self.no_picture.setVisible(self.picture.picture is None)

    def _place(self) -> None:
        """At the right of the list, or at its left where the screen ends."""
        panel = self._panel
        at = panel.mapToGlobal(QPoint(panel.width() + PEEK_GAP, 0))
        if at.x() + self.width() > panel.screen().availableGeometry().right():
            at = panel.mapToGlobal(QPoint(-PEEK_GAP - self.width(), 0))
        self.move(at)


def _breakable(text: str) -> str:
    """``text`` that a label may break anywhere: names and paths have few
    spaces."""
    return "\u200b".join(text)


class RecentRows(QListWidget):
    """The rows: one tab stop; the arrows move (the headings are skipped),
    Enter or 1 to 9 opens, Delete removes."""

    #: Enter on a row: its path.
    open_row = Signal(object)
    #: Delete on a row: its path.
    remove_row = Signal(object)
    #: A digit 1 to 9: the row of that number.
    open_number = Signal(int)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        item = self.currentItem()
        path = item.data(PATH_ROLE) if item is not None else None
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and path is not None:
            self.open_row.emit(path)
            return
        if key == Qt.Key.Key_Delete and path is not None:
            self.remove_row.emit(path)
            return
        if Qt.Key.Key_1 <= key <= Qt.Key.Key_9 and not event.modifiers():
            self.open_number.emit(key - Qt.Key.Key_0)
            return
        super().keyPressEvent(event)


class RecentRow(QWidget):
    """One drawing's row: shortcut, thumbnail, name over folder, last use,
    pin, ⋯."""

    #: The pointer came onto it.
    entered = Signal()

    def __init__(self, panel: "RecentFilesPanel", path: Path, number: int | None) -> None:
        super().__init__()
        self.path = path
        self.setObjectName("recent_row")
        found = path.is_file()
        self.number = QLabel(str(number) if number is not None else "")
        self.number.setFixedWidth(12)
        self.number.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.picture = Picture(THUMBNAIL, panel.file_icon, 16)
        self.picture.set_picture(panel.picture(path))
        self.name = ElidedLabel(path.name)
        font = self.name.font()
        font.setStrikeOut(not found)
        self.name.setFont(font)
        self.folder = ElidedLabel(folder_text(path))
        relative(self.folder, 0.85, least=6, name="ribbon")
        self.folder.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        words = QVBoxLayout()
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(0)
        words.addWidget(self.name)
        words.addWidget(self.folder)
        try:
            modified = path.stat().st_mtime if found else None
        except OSError:
            modified = None
        self.date = QLabel(
            tr("not found") if modified is None else last_used_text(panel.recent, path, modified)
        )
        relative(self.date, 0.85, least=6, name="ribbon")
        self._missing = modified is None
        pinned = panel.recent.recent.is_pinned(path)
        self._pinned, self._pins = pinned, panel.pins
        self.pin = QToolButton()
        self.pin.setObjectName("recent_pin")
        self.pin.setAutoRaise(True)
        self.pin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.pin.setIcon(panel.pins[1] if pinned else panel.pins[0])
        tip = (
            tr("Unpin {name} from the list", name=path.name)
            if pinned
            else tr("Pin {name} to the list", name=path.name)
        )
        self.pin.setToolTip(tip)
        self.pin.setAccessibleName(tip)
        self.pin.clicked.connect(lambda: panel.recent.pin(path, not pinned))
        self.more = QToolButton()
        self.more.setObjectName("recent_more")
        self.more.setText("⋯")
        self.more.setAutoRaise(True)
        self.more.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        more = tr("More actions for {name}", name=path.name)
        self.more.setToolTip(more)
        self.more.setAccessibleName(more)
        self.more.clicked.connect(
            lambda: panel.show_menu(path, self.more.mapToGlobal(QPoint(0, self.more.height())))
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 1, 4, 1)
        row.setSpacing(8)
        row.addWidget(self.number)
        row.addWidget(self.picture)
        row.addLayout(words, 1)
        row.addWidget(self.date)
        row.addWidget(self.pin)
        row.addWidget(self.more)
        self.set_chosen(False)

    def set_chosen(self, chosen: bool) -> None:
        """Its texts on the list's selection, or off it."""
        roles = QPalette.ColorRole
        self.name.setForegroundRole(roles.HighlightedText if chosen else roles.Text)
        for label in (self.number, self.folder, self.date):
            label.setForegroundRole(roles.HighlightedText if chosen else roles.PlaceholderText)
        self.more.setStyleSheet("color: palette(highlighted-text);" if chosen else "")
        if not self._pinned:
            self.pin.setIcon(self._pins[2] if chosen else self._pins[0])
        if self._missing:
            # Placeholder text is see-through: a color of its own is not.
            self.date.setForegroundRole(roles.HighlightedText if chosen else roles.Text)
            self.date.setStyleSheet("" if chosen else f"color: {MISSING_COLOR};")

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802 (Qt API)
        super().enterEvent(event)
        self.entered.emit()


class RecentFilesPanel(QFrame):
    """The list the button opens: heading with the order, search, a notice
    for a drawing not found, the rows, and the foot (Open…, Clear List)."""

    #: A drawing found was chosen: its path.
    open_requested = Signal(object)
    #: Open… was chosen.
    open_dialog_requested = Signal()
    #: Browse… for a drawing not found: its path.
    browse_requested = Signal(object)
    #: The list is done with: the popup closes.
    done = Signal()

    def __init__(
        self,
        recent: RecentFilesMenu,
        settings: QSettings | None,
        parent: QWidget | None = None,
        previews: Previews | None = None,
    ) -> None:
        """``previews``: the drawings' pictures; without them, file icons."""
        super().__init__(parent)
        self.setObjectName("recent_files_panel")
        self._previews = previews
        #: Whether the list is open, and whether it asks for the pictures
        #: not read yet: only once it has shown.
        self._open = False
        self._asking = False
        self._filling = False
        #: The larger preview, made when first shown.
        self.peek: RecentPeek | None = None
        self.recent = recent
        self._settings = settings
        self.setFixedWidth(WIDTH)
        self.setAutoFillBackground(True)
        self.setBackgroundRole(QPalette.ColorRole.Base)
        self.file_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        self.pins = self._pin_icons()
        #: The drawing not found whose notice shows, if any.
        self.missing: Path | None = None

        # The orange edge on top, as the group panels' (ADR 0061 D7).
        edge = QFrame()
        edge.setFixedHeight(2)
        edge.setObjectName("recent_edge")
        edge.setStyleSheet(f"#recent_edge {{ background-color: {EDGE}; }}")

        self.title = QLabel()
        bold = self.title.font()
        bold.setWeight(QFont.Weight.DemiBold)
        self.title.setFont(bold)
        self.sort_label = QLabel()
        self.sort = Dropdown("recent_files.sort")
        self.sort.setObjectName("recent_sort")
        self.sort_label.setBuddy(self.sort)
        heading = QHBoxLayout()
        heading.addWidget(self.title, 1)
        heading.addWidget(self.sort_label)
        heading.addWidget(self.sort)

        self.search = QLineEdit()
        self.search.setObjectName("recent_search")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._searched)

        self.notice = QFrame()
        self.notice.setObjectName("recent_missing")
        self.notice.setFrameShape(QFrame.Shape.StyledPanel)
        self.notice_text = QLabel()
        self.notice_text.setWordWrap(True)
        self.remove_button = QPushButton()
        self.remove_button.clicked.connect(self._remove_missing)
        self.browse_button = QPushButton()
        self.browse_button.clicked.connect(self._browse_missing)
        self.keep_button = QPushButton()
        self.keep_button.setFlat(True)
        self.keep_button.clicked.connect(self._keep_missing)
        notice_buttons = QHBoxLayout()
        for button in (self.remove_button, self.browse_button, self.keep_button):
            notice_buttons.addWidget(button)
        notice_buttons.addStretch(1)
        notice_layout = QVBoxLayout(self.notice)
        notice_layout.addWidget(self.notice_text)
        notice_layout.addLayout(notice_buttons)
        self.notice.hide()

        self.rows = RecentRows()
        self.rows.setObjectName("recent_rows")
        self.rows.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.rows.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.rows.itemActivated.connect(self._activated)
        self.rows.itemClicked.connect(self._activated)
        self.rows.currentItemChanged.connect(self._chosen)
        self.rows.open_row.connect(self.open_path)
        self.rows.remove_row.connect(self.recent.remove)
        self.rows.open_number.connect(self.open_number)
        self.empty = QLabel()
        self.empty.setObjectName("recent_empty")
        self.empty.setWordWrap(True)
        self.empty.setForegroundRole(QPalette.ColorRole.PlaceholderText)

        self.open_button = QPushButton()
        self.open_button.clicked.connect(self._open_dialog)
        self.clear_button = QPushButton()
        self.clear_button.clicked.connect(self.clear_list)
        self.count = QLabel()
        self.count.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        foot = QHBoxLayout()
        foot.addWidget(self.open_button)
        foot.addWidget(self.clear_button)
        foot.addStretch(1)
        foot.addWidget(self.count)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(6)
        layout.addWidget(edge)
        inner = QVBoxLayout()
        inner.setContentsMargins(10, 4, 10, 0)
        inner.setSpacing(6)
        inner.addLayout(heading)
        inner.addWidget(self.search)
        inner.addWidget(self.notice)
        inner.addWidget(self.rows)
        inner.addWidget(self.empty)
        inner.addLayout(foot)
        layout.addLayout(inner)

        self.retranslate()
        saved = "" if settings is None else str(settings.value(SORT_SETTING, BY_USE))
        self.sort.setCurrentIndex(max(0, self.sort.findData(saved)))
        self.sort.currentIndexChanged.connect(self._sorted)
        self.recent.changed.connect(self.refresh)
        if previews is not None:
            previews.ready.connect(self._show_picture)

    # What can be replaced in tests

    def confirm(self, text: str) -> bool:
        """Asks ``text``; True on Yes."""
        answer = QMessageBox.question(self, tr("Recent Files"), text)
        return answer == QMessageBox.StandardButton.Yes

    def copy_path(self, path: Path) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(str(path))

    def open_folder(self, path: Path) -> None:
        """Opens the folder that holds ``path`` in the system's file
        manager."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

    # Shown

    @property
    def shown_paths(self) -> list[Path]:
        """The rows' drawings, in order."""
        return [
            item.data(PATH_ROLE)
            for item in (self.rows.item(i) for i in range(self.rows.count()))
            if item is not None and item.data(PATH_ROLE) is not None
        ]

    def row_widget(self, path: Path) -> RecentRow | None:
        for index in range(self.rows.count()):
            item = self.rows.item(index)
            if item is not None and item.data(PATH_ROLE) == path:
                widget = self.rows.itemWidget(item)
                return widget if isinstance(widget, RecentRow) else None
        return None

    def picture(self, path: Path) -> QPixmap | None:
        """``path``'s picture if it was read; asked for only once the
        list has shown."""
        if self._previews is None or not self._open:
            return None
        return self._previews.picture(path, ask=self._asking)

    def opened(self) -> None:
        """The list is about to show: its drawings again, with the
        pictures already read."""
        self._open = True
        self.refresh()

    def ask_pictures(self) -> None:
        """The list has shown: the pictures missing are asked for."""
        if self._open and not self._asking:
            self._asking = True
            for path in self.shown_paths:
                self._show_picture(path)

    def closed(self) -> None:
        self._open = self._asking = False
        self.hide_peek()

    def show_peek(self, path: Path) -> None:
        """``path`` larger beside the list; not while a notice is there."""
        if not self._open or not self.isVisible() or self.notice.isVisible():
            return
        if self.peek is None:
            self.peek = RecentPeek(self)
        elif self.peek.isVisible() and self.peek.path == path:
            return
        self.peek.show_drawing(path)

    def hide_peek(self) -> None:
        if self.peek is not None:
            self.peek.hide()

    def refresh(self) -> None:
        """The rows again, from the list, keeping the chosen one. Nothing
        while the list is closed: :meth:`opened` fills it, whatever changed
        meanwhile (the list, the language, the theme)."""
        if not self._open:
            return
        self._filling = True
        try:
            self._fill()
        finally:
            self._filling = False
        self._mark_chosen()
        if self.peek is not None and self.peek.path not in self.shown_paths:
            self.hide_peek()

    def _fill(self) -> None:
        chosen = self.rows.currentItem()
        chosen_path = chosen.data(PATH_ROLE) if chosen is not None else None
        recent = self.recent.recent
        sort = str(self.sort.currentData())
        query = self.search.text()
        pinned = in_order((p for p in recent.pinned if matches(p, query)), sort)
        others = in_order(
            (p for p in recent.paths if not recent.is_pinned(p) and matches(p, query)), sort
        )
        self.rows.clear()
        number = 1
        for heading, paths in ((tr("Pinned"), pinned), (tr("Recent"), others)):
            if not paths:
                continue
            self._heading(heading)
            for path in paths:
                self._row(path, number if number <= 9 else None)
                number += 1
        if self.missing is not None and not any(same_file(self.missing, p) for p in recent.paths):
            self._keep_missing()
        for index in range(self.rows.count()):
            item = self.rows.item(index)
            if item is not None and chosen_path is not None and item.data(PATH_ROLE) == chosen_path:
                self.rows.setCurrentItem(item)
        if self.rows.currentItem() is None:
            self._choose_first()
        shown = number > 1
        self.rows.setVisible(shown)
        self.empty.setVisible(not shown)
        self.empty.setText(
            tr("The drawings you open or save will show here.")
            if not recent.paths
            else tr("No recent file matches. Try another part of the name.")
        )
        self.clear_button.setEnabled(len(recent.paths) > len(recent.pinned))
        self.count.setText(
            tr(
                "{count} recent files, {pinned} pinned.",
                count=len(recent.paths),
                pinned=len(recent.pinned),
            )
            if recent.paths
            else ""
        )
        self._fit()

    def retranslate(self) -> None:
        self.title.setText(tr("Recent Files"))
        self.sort_label.setText(tr("&Sort:"))
        index = self.sort.currentIndex()
        self.sort.blockSignals(True)
        self.sort.clear()
        for key, text in (
            (BY_USE, tr("By last use")),
            (BY_NAME, tr("By name")),
            (BY_TYPE, tr("By type")),
        ):
            self.sort.addItem(text, key)
        self.sort.setCurrentIndex(max(0, index))
        self.sort.blockSignals(False)
        self.search.setPlaceholderText(tr("Search…"))
        self.search.setAccessibleName(tr("Search the recent files"))
        self.remove_button.setText(tr("&Remove from List"))
        self.browse_button.setText(tr("&Browse…"))
        self.keep_button.setText(tr("&Keep It"))
        self.open_button.setText(tr("&Open…"))
        self.clear_button.setText(tr("&Clear List"))
        self.rows.setAccessibleName(tr("Recent Files"))
        if self.missing is not None:
            self._say_missing(self.missing)
        self.refresh()

    def set_theme(self, _theme: Theme) -> None:
        """The pins and the file icon in the palette's new colors."""
        self.file_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        self.pins = self._pin_icons()
        if self.peek is not None:
            self.peek.deleteLater()
            self.peek = None
        self.refresh()

    def focus_rows(self) -> None:
        """The focus on the chosen row, the first if none, as the list
        opens."""
        if self.rows.currentItem() is None:
            self._choose_first()
        if self.rows.isVisible():
            self.rows.setFocus()
        else:
            self.search.setFocus()
        # Once the list has its place on the screen.
        QTimer.singleShot(0, self, self._peek_at_chosen)
        QTimer.singleShot(PICTURES_AFTER, self, self.ask_pictures)

    # Choosing

    def open_path(self, path: Path) -> None:
        """Opens ``path`` if found; else says so here and offers what to do
        (D3)."""
        if not path.is_file():
            self.missing = path
            self._say_missing(path)
            self.hide_peek()
            self.notice.show()
            self._fit()
            return
        self.open_requested.emit(path)
        self.done.emit()

    def open_number(self, number: int) -> None:
        """The row numbered ``number`` (1 to 9), if shown."""
        paths = self.shown_paths
        if 1 <= number <= min(9, len(paths)):
            self.open_path(paths[number - 1])

    def clear_list(self) -> None:
        """Clear List: asks first; the pinned drawings stay."""
        if self.confirm(tr("Clear the list of recent files? The pinned drawings stay.")):
            self.recent.clear_list()

    def show_menu(self, path: Path, at: QPoint) -> None:
        """A row's ⋯ menu at ``at`` (global)."""
        self.hide_peek()
        self.row_menu(path).exec(at)

    def row_menu(self, path: Path) -> QMenu:
        pinned = self.recent.recent.is_pinned(path)
        menu = QMenu(self)
        menu.setObjectName("recent_row_menu")
        open_action = menu.addAction(tr("&Open"))
        open_action.triggered.connect(lambda: self.open_path(path))
        menu.setDefaultAction(open_action)
        menu.addAction(
            tr("Unpin from the list") if pinned else tr("Pin to the list")
        ).triggered.connect(lambda: self.recent.pin(path, not pinned))
        menu.addAction(tr("&Copy Path")).triggered.connect(lambda: self.copy_path(path))
        menu.addAction(tr("Open Containing &Folder")).triggered.connect(
            lambda: self.open_folder(path)
        )
        menu.addSeparator()
        remove = menu.addAction(tr("&Remove from List"))
        remove.setShortcut(Qt.Key.Key_Delete)
        remove.triggered.connect(lambda: self.recent.remove(path))
        return menu

    # Inside

    def _heading(self, text: str) -> None:
        item = QListWidgetItem(text.upper())
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        font = section_font("ribbon")
        font.setPointSizeF(max(6.0, font.pointSizeF() * 0.8))
        font.setWeight(QFont.Weight.DemiBold)
        item.setFont(font)
        item.setForeground(self.palette().color(QPalette.ColorRole.PlaceholderText))
        self.rows.addItem(item)

    def _row(self, path: Path, number: int | None) -> None:
        item = QListWidgetItem()
        item.setData(PATH_ROLE, path)
        widget = RecentRow(self, path, number)
        widget.entered.connect(lambda: self.show_peek(path))
        item.setData(Qt.ItemDataRole.AccessibleTextRole, str(path))
        self.rows.addItem(item)
        self.rows.setItemWidget(item, widget)
        # There, in the list's font.
        item.setSizeHint(QSize(0, max(ROW_HEIGHT, widget.sizeHint().height())))

    def _searched(self, _text: str) -> None:
        self.hide_peek()
        self.refresh()

    def _chosen(self) -> None:
        """Another row is the chosen one: by the keyboard or a click."""
        if self._filling:
            return
        self._mark_chosen()
        self._peek_at_chosen()

    def _mark_chosen(self) -> None:
        current = self.rows.currentItem()
        for index in range(self.rows.count()):
            item = self.rows.item(index)
            widget = self.rows.itemWidget(item)
            if isinstance(widget, RecentRow):
                widget.set_chosen(item is current)

    def _peek_at_chosen(self) -> None:
        item = self.rows.currentItem()
        path = item.data(PATH_ROLE) if item is not None else None
        if path is not None:
            self.show_peek(path)

    def _show_picture(self, path: Path) -> None:
        """A drawing's picture was read."""
        if not self._open:
            return
        row = self.row_widget(path)
        if row is not None:
            row.picture.set_picture(self.picture(path))
        if self.peek is not None and self.peek.path == path:
            self.peek.show_picture()

    def _choose_first(self) -> None:
        for index in range(self.rows.count()):
            item = self.rows.item(index)
            if item is not None and item.data(PATH_ROLE) is not None:
                self.rows.setCurrentItem(item)
                return

    def _fit(self) -> None:
        """The rows' height: all of them up to :data:`VISIBLE_ROWS` drawings,
        then a scroll bar."""
        height = 0
        drawings = 0
        for index in range(self.rows.count()):
            item = self.rows.item(index)
            if item is None:
                continue
            if item.data(PATH_ROLE) is not None:
                drawings += 1
                if drawings > VISIBLE_ROWS:
                    break
            height += self.rows.sizeHintForRow(index)
        self.rows.setFixedHeight(height + 2 * self.rows.frameWidth() + 2)
        self.adjustSize()

    def _activated(self, item: QListWidgetItem) -> None:
        path = item.data(PATH_ROLE)
        if path is not None:
            self.open_path(path)

    def _say_missing(self, path: Path) -> None:
        self.notice_text.setText(
            tr(
                "{name} is not in {folder}. It may have been moved or renamed, "
                "or its drive may not be connected.",
                name=path.name,
                folder=str(path.parent),
            )
        )

    def _remove_missing(self) -> None:
        path = self.missing
        self._keep_missing()
        if path is not None:
            self.recent.remove(path)

    def _browse_missing(self) -> None:
        path = self.missing
        self._keep_missing()
        if path is not None:
            self.browse_requested.emit(path)
            self.done.emit()

    def _keep_missing(self) -> None:
        self.missing = None
        self.notice.hide()
        self._fit()

    def _open_dialog(self) -> None:
        self.open_dialog_requested.emit()
        self.done.emit()

    def _sorted(self) -> None:
        if self._settings is not None:
            self._settings.setValue(SORT_SETTING, self.sort.currentData())
        self.refresh()

    def _pin_icons(self) -> tuple[QIcon, QIcon, QIcon]:
        """Not pinned, pinned, and not pinned on the chosen row."""
        palette = self.palette()
        selected = palette.color(QPalette.ColorRole.HighlightedText)
        return (
            pin_icon(palette.color(QPalette.ColorRole.PlaceholderText), False, selected),
            # Orange, as the approved mockup's: seen on the chosen row too.
            pin_icon(QColor(EDGE), True),
            pin_icon(selected, False),
        )


class RecentFilesPopup(QMenu):
    """The button's drop-down: the panel, which takes the focus as it
    opens; Esc or a click outside closes it."""

    def __init__(
        self,
        recent: RecentFilesMenu,
        settings: QSettings | None,
        parent: QWidget | None = None,
        previews: Previews | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("recent_files_popup")
        section(self, "ribbon")
        self.panel = RecentFilesPanel(recent, settings, self, previews)
        self.panel.done.connect(self.close)
        self._holder = QWidgetAction(self)
        self._holder.setDefaultWidget(self.panel)
        self.addAction(self._holder)
        self.aboutToShow.connect(self._fill)
        self.aboutToHide.connect(self.panel.closed)

    def _fill(self) -> None:
        """The list as it is now, and the popup at its size: Qt keeps the
        size of the last opening unless told that the entry changed."""
        self.panel.opened()
        QApplication.sendEvent(self, QActionEvent(QEvent.Type.ActionChanged, self._holder))

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self.panel.focus_rows()
