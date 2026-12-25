"""Insert Function, of the Table Editor tab (ADR 0069 D7): the functions of
the formulas by groups, looked for by their name in either language or by what
they do, with what each does, what it asks for and an example worked out."""

from collections.abc import Sequence
from html import escape

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QFontDatabase, QKeyEvent, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.ui import function_library as words
from arqstudiocad.ui.cell_formulas import function_names, in_english

#: How wide the three parts are, and how high, in pixels.
GROUPS_WIDTH, NAMES_WIDTH, ABOUT_WIDTH, HEIGHT = 250, 210, 340, 380

_NAME = Qt.ItemDataRole.UserRole


class FunctionDialog(QDialog):
    """Asks for a function. Accepted, :attr:`chosen` is its English name."""

    def __init__(
        self,
        document: CadDocument,
        recent: Sequence[str],
        group: str = words.ALL,
        parent: QWidget | None = None,
    ) -> None:
        """``document`` works out the examples; ``recent`` are those used
        last, and ``group`` is the one shown first."""
        super().__init__(parent)
        self.setObjectName("function_dialog")
        self.setWindowTitle(tr("Function Library"))
        self.chosen: str | None = None
        self._document = document
        self._names = function_names()
        self._known = words.by_name()
        self._library = words.library()
        self._recent = [self._known[name] for name in recent if name in self._known]
        self._cells, self._blocks = words.example_cells(), words.example_blocks()

        self.search = QLineEdit()
        self.search.setObjectName("function_search")
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(
            tr("a name, in either language, or what it does: average, IF, round…")
        )
        self.search.installEventFilter(self)
        label = QLabel(tr("&Search:"))
        label.setBuddy(self.search)
        top = QHBoxLayout()
        top.addWidget(label)
        top.addWidget(self.search, 1)

        self.groups = QTreeWidget()
        self.groups.setObjectName("function_groups")
        self.groups.setAccessibleName(tr("Categories"))
        self.groups.setHeaderHidden(True)
        self.groups.setColumnCount(2)
        self.groups.setRootIsDecorated(False)
        self.groups.setUniformRowHeights(True)
        self.groups.header().setStretchLastSection(False)
        self.groups.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.groups.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        titles = {words.ALL: tr("All functions"), words.RECENT: tr("Recent")}
        titles |= words.group_titles()
        for key, title in titles.items():
            row = QTreeWidgetItem(self.groups, [title, str(len(self._of(key)))])
            row.setData(0, _NAME, key)
            row.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.names = QListWidget()
        self.names.setObjectName("function_names")
        self.names.setAccessibleName(tr("Functions"))
        self.names.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.nothing = QLabel(tr("None matches. Try another word."))
        self.nothing.setWordWrap(True)
        self.nothing.hide()

        self.about = QTextBrowser()
        self.about.setObjectName("function_about")
        self.about.setAccessibleName(tr("Description"))
        self.about.setOpenLinks(False)
        self.about.setTabChangesFocus(True)

        parts = QHBoxLayout()
        self.names_box = QGroupBox()
        for box, wide, inside, stretch in (
            (QGroupBox(tr("Categories")), GROUPS_WIDTH, (self.groups,), 0),
            (self.names_box, NAMES_WIDTH, (self.nothing, self.names), 0),
            (QGroupBox(tr("Description")), ABOUT_WIDTH, (self.about,), 1),
        ):
            column = QVBoxLayout(box)
            for widget in inside:
                column.addWidget(widget)
            box.setMinimumWidth(wide)
            parts.addWidget(box, stretch)
        self.groups.setMinimumHeight(HEIGHT)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.use_button = self.buttons.addButton(
            tr("&Insert in the Cell"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.use_button.setObjectName("function_use")
        close = self.buttons.button(QDialogButtonBox.StandardButton.Close)
        # Enter puts the function in, wherever the focus is.
        close.setAutoDefault(False)
        self.use_button.setDefault(True)
        self.buttons.accepted.connect(self._use)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(parts, 1)
        layout.addWidget(self.buttons)

        self.search.textChanged.connect(self._list)
        self.groups.currentItemChanged.connect(self._group_chosen)
        self.groups.itemClicked.connect(self._group_chosen)
        self.names.currentItemChanged.connect(self._describe)
        self.names.itemDoubleClicked.connect(self._use)
        self.show_group(group)
        self.search.setFocus()

    # What is shown

    @property
    def current(self) -> str | None:
        """The function described, by its English name."""
        item = self.names.currentItem()
        return None if item is None else str(item.data(_NAME))

    def show_group(self, key: str) -> None:
        """Shows the functions of a group."""
        for at in range(self.groups.topLevelItemCount()):
            row = self.groups.topLevelItem(at)
            if row is not None and row.data(0, _NAME) == key:
                self.groups.setCurrentItem(row)
        self._list()

    def _of(self, key: str) -> Sequence[words.Function]:
        if key == words.ALL:
            return words.all_functions()
        return self._recent if key == words.RECENT else self._library[key]

    def _group_chosen(self) -> None:
        # A group is looked at whole, not what was searched for in it.
        if self.search.text():
            self.search.clear()
        else:
            self._list()

    def _list(self) -> None:
        """The functions searched for, in every group, or those of one."""
        searched = self.search.text().strip()
        row = self.groups.currentItem()
        key = words.ALL if row is None else str(row.data(0, _NAME))
        # Those found are of no group.
        if row is not None:
            row.setSelected(not searched)
        shown = words.found(searched) if searched else self._of(key)
        self.names.clear()
        for each in shown:
            item = QListWidgetItem(self._names[each.name], self.names)
            item.setData(_NAME, each.name)
        count = len(shown)
        self.names_box.setTitle(
            tr("1 function") if count == 1 else tr("{count} functions", count=count)
        )
        self.nothing.setVisible(not shown)
        self.names.setVisible(bool(shown))
        self.names.setCurrentRow(0)
        self._describe()

    def _describe(self) -> None:
        name = self.current
        self.use_button.setEnabled(name is not None)
        self.about.setHtml("" if name is None else self._page(self._known[name]))

    def _page(self, function: words.Function) -> str:
        """What is said of a function."""
        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
        dim = self.palette().color(QPalette.ColorRole.PlaceholderText)
        gray = f"rgba({dim.red()},{dim.green()},{dim.blue()},{dim.alphaF():.2f})"
        code = f"font-family: '{escape(fixed)}', monospace"
        shown = self._names[function.name]
        parts = [f'<p><b style="font-size: large">{escape(shown)}</b>']
        if shown != function.name:
            english = escape(tr("in English, {name}", name=function.name))
            parts.append(f' &nbsp;<span style="color: {gray}">{english}</span>')
        parts.append(f"</p><p>{escape(function.about)}</p>")
        parts.append(f'<p style="{code}">{escape(words.syntax(function))}</p>')
        if function.values:
            rows = "".join(
                f'<tr><td style="{code}; padding-right: 10px">{escape(words.value_name(value))}'
                f"</td><td>{escape(words.value_meaning(value))}</td></tr>"
                for value in function.values
            )
            parts.append(f"<table>{rows}</table>")
        written = words.example(function)
        gives = self._document.work_out(in_english(written), self._cells, self._blocks)
        parts.append(
            f'<p style="color: {gray}">{escape(tr("Example, in the schedule of areas:"))}</p>'
            f'<p style="{code}">{escape(written)}</p>'
            f"<p>{escape(tr('Result:'))} <b>{escape(gives)}</b></p>"
        )
        said = (
            tr("AutoCAD calculates it again.")
            if function.is_autocad
            else tr("AutoCAD shows the last value calculated here, and does not calculate it.")
        )
        parts.append(f'<p style="color: {gray}">{escape(said)}</p>')
        return "".join(parts)

    # What is done

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        """The arrows go along the functions while one is searched for."""
        if watched is self.search and isinstance(event, QKeyEvent):
            keys = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)
            if event.type() == QEvent.Type.KeyPress and event.key() in keys:
                QApplication.sendEvent(self.names, event)
                return True
        return super().eventFilter(watched, event)

    def _use(self) -> None:
        self.chosen = self.current
        if self.chosen is not None:
            self.accept()


def ask_function(
    document: CadDocument,
    recent: Sequence[str],
    group: str = words.ALL,
    parent: QWidget | None = None,
) -> str | None:
    """Shows the window, modal: the English name of the function chosen;
    None when it is closed with none."""
    dialog = FunctionDialog(document, recent, group, parent)
    return dialog.chosen if dialog.exec() == QDialog.DialogCode.Accepted else None


__all__ = ["FunctionDialog", "ask_function"]
