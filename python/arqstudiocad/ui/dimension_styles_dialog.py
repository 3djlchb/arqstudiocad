"""The Dimension Style Manager (DIMSTYLE, ADR 0059 delivery 8), AutoCAD's:
the drawing's dimension styles in a list, all or those in use, the
current one named above; the selected style's preview, drawn by the
same generator as the drawing's dimensions, and how much it is used;
Set Current, New... and Modify...; Rename and Delete on the list's
right-click menu, F2 and Delete. Each change goes to the drawing at once,
one undo step.

New... and Modify... open the five tabs (delivery 8b,
``dimension_style_editor``); a new style is created only on their OK.
Override... and Compare... come with 8c: shown, as the approved mockup,
not yet enabled."""

from collections.abc import Callable, Mapping

from PySide6.QtCore import QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QKeySequence, QPainter, QPalette, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadChangeSet, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown

Report = Callable[[CadChangeSet], object]

ALL, USED = range(2)
#: The style every drawing has: never renamed or deleted.
STANDARD = "Standard"


class DimensionPreview(QWidget):
    """A style's sample: a shape with its dimensions, as the generator
    draws them with that style."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dimension_style_preview")
        self.setMinimumSize(260, 200)
        self.setAutoFillBackground(True)
        self.setBackgroundRole(QPalette.ColorRole.Base)
        self._document: CadDocument | None = None
        self.style_name = ""
        #: Values not set yet, drawn instead of the style's (Modify).
        self.settings: Mapping[str, object] | None = None

    def show_style(
        self,
        document: CadDocument,
        name: str,
        settings: Mapping[str, object] | None = None,
    ) -> None:
        self._document, self.style_name, self.settings = document, name, settings
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(320, 240)

    def lines(self) -> list[list[tuple[float, float]]]:
        """What it draws, in its own pixels; none without a style."""
        if self._document is None or not self.style_name:
            return []
        try:
            return self._document.dimension_style_preview(
                self.style_name,
                self.width(),
                self.height(),
                None if self.settings is None else dict(self.settings),  # type: ignore[arg-type]
            )
        except CadError:
            return []

    def paintEvent(self, event: object) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.palette().text().color(), 1))
        for line in self.lines():
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in line]))
        painter.end()


class NewDimensionStyleDialog(QDialog):
    """AutoCAD's Create New Dimension Style: a name, and the style it
    starts as a copy of."""

    def __init__(self, names: list[str], like: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Create New Dimension Style"))
        self.name = QLineEdit(tr("Copy of {name}", name=like), self)
        self.name.selectAll()
        self.start_with = Dropdown(self)
        for name in names:
            self.start_with.addItem(name, name)
        self.start_with.setCurrentIndex(max(0, self.start_with.findData(like)))
        self.start_with.currentIndexChanged.connect(self._started_with)
        form = QFormLayout()
        form.addRow(tr("New Style Name:"), self.name)
        form.addRow(tr("Start With:"), self.start_with)
        buttons = QDialogButtonBox(self)
        buttons.addButton(tr("Continue"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _started_with(self, *_args: object) -> None:
        # A name still the proposal follows the style chosen, as AutoCAD's.
        like = str(self.start_with.currentData())
        if self.name.text().startswith(tr("Copy of {name}", name="")):
            self.name.setText(tr("Copy of {name}", name=like))

    def chosen(self) -> tuple[str, str]:
        """The name typed and the style to start with."""
        return self.name.text().strip(), str(self.start_with.currentData())


class DimensionStylesDialog(QDialog):
    """Manages ``document``'s dimension styles; each change goes to
    ``report`` at once, as one undo step."""

    def __init__(self, document: CadDocument, report: Report, parent: QWidget | None = None):
        super().__init__(parent)
        self._document = document
        self._report = report
        #: The listed styles' uses and origin, as last read.
        self._uses: dict[str, tuple[int, bool]] = {}
        self.setWindowTitle(tr("Dimension Style Manager"))
        self.setMinimumSize(720, 420)

        self._current = QLabel(self)
        self._list = QListWidget(self)
        self._list.setObjectName("dimension_styles_list")
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._context_menu)
        self._filter = Dropdown(self)
        self._filter.addItem(tr("All styles"), ALL)
        self._filter.addItem(tr("Styles in use"), USED)
        left = QVBoxLayout()
        left.addWidget(QLabel(tr("Styles:"), self))
        left.addWidget(self._list, 1)
        left.addWidget(QLabel(tr("List:"), self))
        left.addWidget(self._filter)

        self._preview_title = QLabel(self)
        self.preview = DimensionPreview(self)
        self.description = QLabel(self)
        self.description.setWordWrap(True)
        middle = QVBoxLayout()
        middle.addWidget(self._preview_title)
        middle.addWidget(self.preview, 1)
        middle.addWidget(QLabel(tr("Description"), self))
        middle.addWidget(self.description)

        self.set_current_button = QPushButton(tr("Set Current"), self)
        self.new_button = QPushButton(tr("New..."), self)
        self.modify_button = QPushButton(tr("Modify..."), self)
        self.override_button = QPushButton(tr("Override..."), self)
        self.compare_button = QPushButton(tr("Compare..."), self)
        for later in (self.override_button, self.compare_button):
            later.setEnabled(False)  # delivery 8c
        self.close_button = QPushButton(tr("Close"), self)
        right = QVBoxLayout()
        for button in (
            self.set_current_button,
            self.new_button,
            self.modify_button,
            self.override_button,
            self.compare_button,
        ):
            right.addWidget(button)
        right.addStretch(1)
        right.addWidget(self.close_button)

        body = QHBoxLayout()
        body.addLayout(left, 2)
        body.addLayout(middle, 3)
        body.addLayout(right)
        layout = QVBoxLayout(self)
        layout.addWidget(self._current)
        layout.addLayout(body, 1)

        self._list.currentItemChanged.connect(self._picked)
        self._filter.currentIndexChanged.connect(lambda *_args: self.refresh(self.selected()))
        self.set_current_button.clicked.connect(self.make_current)
        self.new_button.clicked.connect(self.new_style)
        self.modify_button.clicked.connect(self.modify_selected)
        self.close_button.clicked.connect(self.accept)
        QShortcut(QKeySequence(Qt.Key.Key_F2), self._list, self.rename_selected)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self._list, self.delete_selected)
        self.refresh(document.current_dimension_style())

    # The list.

    def refresh(self, selected: str | None = None) -> None:
        """Lists the styles the filter shows, ``selected`` chosen (or the
        first)."""
        current = self._document.current_dimension_style()
        summaries = self._document.dimension_style_summaries()
        self._uses = {name: (uses, external) for name, uses, external in summaries}
        names = [name for name, _uses, _external in summaries]
        if self._filter.currentData() == USED:
            names = [n for n in names if n == current or self._uses[n][0] > 0]
        self._list.blockSignals(True)
        self._list.clear()
        for name in names:
            self._list.addItem(QListWidgetItem(name))
        self._list.blockSignals(False)
        wanted = (selected or "").casefold()
        rows = [i for i, n in enumerate(names) if n.casefold() == wanted]
        self._list.setCurrentRow(rows[0] if rows else 0 if names else -1)
        self._current.setText(tr("Current dimension style: {name}", name=current))
        self._picked()

    def names(self) -> list[str]:
        """The styles listed, in order."""
        return [self._list.item(i).text() for i in range(self._list.count())]

    def selected(self) -> str | None:
        """The style selected in the list."""
        item = self._list.currentItem()
        return None if item is None else item.text()

    def select(self, name: str) -> None:
        """Selects style ``name`` (any case), as a click on it."""
        for index in range(self._list.count()):
            if self._list.item(index).text().casefold() == name.casefold():
                self._list.setCurrentRow(index)

    def _picked(self, *_args: object) -> None:
        """Shows the selected style's preview and use."""
        name = self.selected()
        uses, external = self._uses.get(name or "", (0, False))
        self._preview_title.setText(tr("Preview of: {name}", name=name or ""))
        self.preview.show_style(self._document, name or "")
        if name is None:
            self.description.setText("")
        elif uses:
            self.description.setText(tr("{name}: used {count} times.", name=name, count=uses))
        else:
            self.description.setText(tr("{name}: not used.", name=name))
        current = self._document.current_dimension_style()
        self.set_current_button.setEnabled(name is not None and name != current and not external)
        self.modify_button.setEnabled(name is not None and not external)

    def can_change(self, name: str | None) -> bool:
        """Whether style ``name`` may be renamed or deleted at all: not
        Standard, not an external one."""
        return (
            name is not None
            and name.casefold() != STANDARD.casefold()
            and not self._uses.get(name, (0, False))[1]
        )

    # AutoCAD's actions.

    def _warn(self, error: Exception) -> None:
        QMessageBox.warning(self, tr("Dimension Style Manager"), str(error))

    def tell(self, message: str) -> None:
        """Says ``message``; replaced in tests."""
        QMessageBox.information(self, tr("Dimension Style Manager"), message)

    def confirm(self, question: str) -> bool:
        """Asks ``question``; replaced in tests."""
        answer = QMessageBox.question(self, tr("Dimension Style Manager"), question)
        return answer == QMessageBox.StandardButton.Yes

    def ask_name(self, title: str, label: str, text: str) -> str | None:
        """A name typed in a small dialog, None if cancelled; replaced in
        tests."""
        name, ok = QInputDialog.getText(self, title, label, text=text)
        return name.strip() if ok and name.strip() else None

    def ask_new(self, like: str) -> tuple[str, str] | None:
        """The new style's name and the style it starts with, from Create
        New Dimension Style; None if cancelled. Replaced in tests."""
        names = [n for n, _uses, _external in self._document.dimension_style_summaries()]
        dialog = NewDimensionStyleDialog(names, like, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        name, start_with = dialog.chosen()
        return (name, start_with) if name else None

    def edit_style(
        self, title: str, name: str, settings: Mapping[str, object]
    ) -> dict[str, object] | None:
        """The variables as set in the five tabs, starting from
        ``settings`` and previewed as style ``name``; None if cancelled.
        Replaced in tests."""
        from arqstudiocad.ui.dimension_style_editor import DimensionStyleEditor

        editor = DimensionStyleEditor(self._document, name, settings, title, self)
        if editor.exec() != QDialog.DialogCode.Accepted:
            return None
        return editor.values()

    def make_current(self) -> None:
        """Makes the selected style current: new dimensions take it."""
        name = self.selected()
        if name is None:
            return
        try:
            self._report(self._document.set_current_dimension_style(name))
        except CadError as error:
            self._warn(error)
        self.refresh(name)

    def new_style(self) -> None:
        """A new style, the one chosen to start with (the selected one at
        first) as changed in the five tabs, named as typed: created on
        their OK, as AutoCAD's; their Cancel leaves no style."""
        like = self.selected() or self._document.current_dimension_style()
        chosen = self.ask_new(like)
        if chosen is None:
            return
        name, start_with = chosen
        taken = {n.casefold() for n, _uses, _external in self._document.dimension_style_summaries()}
        if name.casefold() in taken:
            self.tell(tr("Style {name} already exists.", name=name))
            return
        try:
            settings = self._document.dimension_style_settings(start_with)
        except CadError as error:
            self._warn(error)
            return
        title = tr("New Dimension Style: {name}", name=name)
        changed = self.edit_style(title, start_with, settings)
        if changed is None:
            return
        try:
            self._report(
                self._document.create_dimension_style(name, start_with, changed)  # type: ignore[arg-type]
            )
        except CadError as error:
            self._warn(error)
            return
        self._filter.setCurrentIndex(self._filter.findData(ALL))
        self.refresh(name)

    def modify_selected(self) -> None:
        """Changes the selected style in the five tabs; on their OK it is
        set, and every dimension of it redrawn, in one undo step."""
        name = self.selected()
        if name is None or self._uses.get(name, (0, False))[1]:
            return
        settings = self._document.dimension_style_settings(name)
        changed = self.edit_style(tr("Modify Dimension Style: {name}", name=name), name, settings)
        if changed is None or changed == settings:
            return
        try:
            self._report(self._document.set_dimension_style(name, changed))  # type: ignore[arg-type]
        except CadError as error:
            self._warn(error)
        self.refresh(name)

    def rename_selected(self) -> None:
        """Renames the selected style, as typed; its dimensions follow it."""
        name = self.selected()
        if not self.can_change(name):
            return
        assert name is not None
        new = self.ask_name(tr("Rename Dimension Style"), tr("Style Name:"), name)
        if new is None or new == name:
            return
        try:
            self._report(self._document.rename_dimension_style(name, new))
        except CadError as error:
            self._warn(error)
            return
        self.refresh(new)

    def delete_selected(self) -> None:
        """Deletes the selected style after asking; the current one and one
        in use are kept, and said, as AutoCAD's."""
        name = self.selected()
        if not self.can_change(name):
            return
        assert name is not None
        if name == self._document.current_dimension_style():
            self.tell(tr("The current style cannot be deleted."))
            return
        if self._uses.get(name, (0, False))[0]:
            self.tell(tr("Style {name} is in use and cannot be deleted.", name=name))
            return
        if not self.confirm(tr("Delete style {name}?", name=name)):
            return
        try:
            self._report(self._document.delete_dimension_style(name))
        except CadError as error:
            self._warn(error)
        self.refresh(self._document.current_dimension_style())

    def _context_menu(self, at: QPoint) -> None:
        menu = QMenu(self)
        name = self.selected()
        menu.addAction(tr("Set Current"), self.make_current).setEnabled(
            self.set_current_button.isEnabled()
        )
        menu.addAction(tr("Rename"), self.rename_selected).setEnabled(self.can_change(name))
        menu.addAction(tr("Delete"), self.delete_selected).setEnabled(
            self.can_change(name) and name != self._document.current_dimension_style()
        )
        menu.exec(self._list.viewport().mapToGlobal(at))
