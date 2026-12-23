"""The Text Styles dialog (STYLE, ADR 0061 D4), AutoCAD's Text Style
manager: the drawing's styles in a list, all or those in use, with Set
Current, New..., Delete and, on the list's right-click menu or F2,
Rename; the selected style's font, height, width factor, oblique angle
and Annotative, with a preview, set with Apply. Each change goes to the
drawing at once, one undo step.

The fonts are the system's TrueType families and the SHX fonts the
drawing names (maintainer, 2026-12-21). A TrueType font is previewed in
itself; an SHX font, which is not read yet (milestone 04.7), in the
built-in stroke font that draws the texts."""

import math
from collections.abc import Callable

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
    QTransform,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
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

from arqstudiocad._core import text_strokes
from arqstudiocad.core import CadChangeSet, CadDocument, CadError, CadTextStyle
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.dialog_look import accent
from arqstudiocad.ui.number_format import format_number, parse_number

Report = Callable[[CadChangeSet], object]

ALL, USED = range(2)
#: A font in the list: its kind and what the style keeps of it.
TRUETYPE, SHX = "ttf", "shx"
#: The style every drawing has: never renamed or deleted.
STANDARD = "Standard"
#: What the preview writes, as AutoCAD's.
SAMPLE = "AaBb123"


def is_shx(font_file: str) -> bool:
    """Whether a style's font file names an SHX font: ``romans.shx`` or,
    as AutoCAD's own ``txt``, a name without extension."""
    name = font_file.strip().casefold()
    return name.endswith(".shx") or "." not in name


def truetype_file(family: str) -> str:
    """The file a TrueType ``family`` is written with when the style has
    none of its own: the family's name, ``arial.ttf`` for Arial. AutoCAD
    and the other programs find the font by its family, which the drawing
    keeps beside it."""
    return "".join(family.split()).casefold() + ".ttf"


class Preview(QWidget):
    """:data:`SAMPLE` in a style's font, width factor and oblique angle,
    with its height beside it when it fixes one."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(200, 110)
        self._family = ""
        self._width = 1.0
        self._oblique = 0.0
        self._height = 0.0

    def show_style(
        self, family: str, width_factor: float, oblique: float, height: float = 0.0
    ) -> None:
        """Previews a TrueType ``family``, or the stroke font for ``""``;
        ``height`` is the capitals', 0 when each text has its own."""
        self._family, self._width, self._oblique = family, width_factor, oblique
        self._height = height
        self.update()

    @property
    def family(self) -> str:
        """The TrueType family previewed; ``""`` for the stroke font."""
        return self._family

    def paintEvent(self, event: object) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The theme's field, as the dimension styles' preview.
        painter.fillRect(self.rect(), self.palette().base())
        painter.setPen(QPen(self.palette().mid().color(), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        ink = self.palette().text().color()
        box = QRectF(self.rect()).adjusted(10, 10, -10, -10)
        painter.setClipRect(box)
        fixed = f"{self._height:.10g}" if self._height > 0 else ""
        if fixed:  # room for its height, at the left
            box.setLeft(box.left() + painter.fontMetrics().horizontalAdvance(fixed) + 18)
        # The letters' own outline, whatever the font, from their baseline.
        letters = QPainterPath()
        font = QFont(self._family)
        font.setPixelSize(100)
        if self._family:
            letters.addText(QPointF(0, 0), font, SAMPLE)
        else:
            for (x1, y1), (x2, y2) in text_strokes(SAMPLE):
                letters.moveTo(x1 * 100, -y1 * 100)
                letters.lineTo(x2 * 100, -y2 * 100)
        # A slant leans them right of their baseline, as AutoCAD's.
        slanted = QTransform().shear(-math.tan(self._oblique), 0).scale(self._width, 1.0)
        letters = slanted.map(letters)
        bounds = letters.boundingRect()
        if bounds.width() > 0 and bounds.height() > 0:
            # In the middle, half the box tall; a wide one, as wide as it.
            scale = min(box.height() * 0.55 / bounds.height(), box.width() / bounds.width())
            middle = bounds.center()
            placed = QTransform(
                scale,
                0,
                0,
                scale,
                box.center().x() - middle.x() * scale,
                box.center().y() - middle.y() * scale,
            )
            if self._family:
                painter.fillPath(placed.map(letters), ink)
            else:
                painter.strokePath(placed.map(letters), QPen(ink, 1.5))
            if fixed:
                capitals = QFontMetricsF(font).capHeight() if self._family else 100.0
                top, bottom = placed.map(QPointF(0, -capitals)).y(), placed.map(QPointF(0, 0)).y()
                self._mark_height(painter, box.left() - 8, top, bottom, fixed)
        painter.end()

    def _mark_height(
        self, painter: QPainter, x: float, top: float, bottom: float, says: str
    ) -> None:
        """A dimension of the capitals, from ``top`` to ``bottom``."""
        painter.setPen(QPen(accent(self.palette()), 1.2))
        painter.drawLine(QPointF(x, top), QPointF(x, bottom))
        for y in (top, bottom):
            painter.drawLine(QPointF(x - 3, y), QPointF(x + 4, y))
        room = QRectF(0, (top + bottom) / 2 - 12, x - 6, 24)
        painter.drawText(room, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, says)


class TextStylesDialog(QDialog):
    """Manages ``document``'s text styles; each change goes to ``report``
    at once, as one undo step."""

    def __init__(self, document: CadDocument, report: Report, parent: QWidget | None = None):
        super().__init__(parent)
        self._document = document
        self._report = report
        #: The style the settings show, as they were read.
        self._shown: CadTextStyle | None = None
        self.setWindowTitle(tr("Text Styles"))
        self.setMinimumSize(720, 400)

        self._current = QLabel(self)
        self._list = QListWidget(self)
        self._list.setObjectName("text_styles_list")
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._context_menu)
        self._filter = Dropdown("text_styles.filter", self)
        self._filter.addItem(tr("All styles"), ALL)
        self._filter.addItem(tr("Styles in use"), USED)
        self.preview = Preview(self)

        left = QVBoxLayout()
        left.addWidget(QLabel(tr("Styles:"), self))
        left.addWidget(self._list, 1)
        left.addWidget(self._filter)
        left.addWidget(self.preview)

        self.font_name = Dropdown("text_styles.font", self)
        self.font_name.setObjectName("text_style_font")
        # A system's longest family would widen the dialog past its fields.
        self.font_name.setSizeAdjustPolicy(
            Dropdown.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.font_name.setMinimumContentsLength(18)
        font_box = QGroupBox(tr("Font"), self)
        font_form = QFormLayout(font_box)
        font_form.addRow(tr("Font Name:"), self.font_name)

        self.annotative = QCheckBox(tr("Annotative"), self)
        self.height_field = QLineEdit(self)
        size_box = QGroupBox(tr("Size"), self)
        size_form = QFormLayout(size_box)
        size_form.addRow(self.annotative)
        size_form.addRow(tr("Height:"), self.height_field)

        self._upside_down = QCheckBox(tr("Upside down"), self)
        self._backwards = QCheckBox(tr("Backwards"), self)
        self._vertical = QCheckBox(tr("Vertical"), self)
        for kept in (self._upside_down, self._backwards, self._vertical):
            kept.setEnabled(False)  # shown as the drawing has them
        self.width_factor = QLineEdit(self)
        self.oblique = QLineEdit(self)
        effects = QGroupBox(tr("Effects"), self)
        effects_grid = QGridLayout(effects)
        effects_grid.addWidget(self._upside_down, 0, 0)
        effects_grid.addWidget(self._backwards, 1, 0)
        effects_grid.addWidget(self._vertical, 2, 0)
        effects_grid.addWidget(QLabel(tr("Width Factor:"), self), 0, 1)
        effects_grid.addWidget(self.width_factor, 0, 2)
        effects_grid.addWidget(QLabel(tr("Oblique Angle:"), self), 1, 1)
        effects_grid.addWidget(self.oblique, 1, 2)

        middle = QVBoxLayout()
        middle.addWidget(font_box)
        middle.addWidget(size_box)
        middle.addWidget(effects)
        middle.addStretch(1)

        self.set_current_button = QPushButton(tr("Set Current"), self)
        self.new_button = QPushButton(tr("New..."), self)
        self.delete_button = QPushButton(tr("Delete"), self)
        self.apply_button = QPushButton(tr("Apply"), self)
        self.close_button = QPushButton(tr("Close"), self)
        right = QVBoxLayout()
        for button in (self.set_current_button, self.new_button, self.delete_button):
            right.addWidget(button)
        right.addStretch(1)
        right.addWidget(self.apply_button)
        right.addWidget(self.close_button)

        body = QHBoxLayout()
        body.addLayout(left, 2)
        body.addLayout(middle, 3)
        body.addLayout(right)
        layout = QVBoxLayout(self)
        layout.addWidget(self._current)
        layout.addLayout(body, 1)

        self._fill_fonts()
        self._list.currentItemChanged.connect(self._picked)
        self._filter.currentIndexChanged.connect(lambda *_args: self.refresh(self.selected()))
        self.font_name.currentIndexChanged.connect(lambda *_args: self._edited())
        self.annotative.toggled.connect(lambda *_args: self._edited())
        for field in (self.height_field, self.width_factor, self.oblique):
            field.textEdited.connect(lambda *_args: self._edited())
        self.set_current_button.clicked.connect(self.make_current)
        self.new_button.clicked.connect(self.new_style)
        self.delete_button.clicked.connect(self.delete_selected)
        self.apply_button.clicked.connect(self.apply)
        self.close_button.clicked.connect(self.close_dialog)
        QShortcut(QKeySequence(Qt.Key.Key_F2), self._list, self.rename_selected)
        self.refresh(document.current_text_style())

    # The list.

    def refresh(self, selected: str | None = None) -> None:
        """Lists the styles the filter shows, ``selected`` chosen (or the
        first)."""
        self._shown = None  # read again: nothing left to ask about
        names = self._document.text_styles()
        if self._filter.currentData() == USED:
            current = self._document.current_text_style()
            names = [n for n in names if n == current or self._document.text_style_in_use(n)]
        self._list.blockSignals(True)
        self._list.clear()
        for name in names:
            self._list.addItem(QListWidgetItem(name))
        self._list.blockSignals(False)
        wanted = (selected or "").casefold()
        rows = [i for i, n in enumerate(names) if n.casefold() == wanted]
        self._list.setCurrentRow(rows[0] if rows else 0 if names else -1)
        self._current.setText(
            tr("Current text style: {name}", name=self._document.current_text_style())
        )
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
        """Shows the selected style's settings; those changed and not
        applied on the style left are applied first if the user says so,
        as AutoCAD asks."""
        left, chosen = self._shown, self.chosen()
        if (
            left is not None
            and chosen is not None
            and chosen != left
            and self._document.text_style(left.name) is not None
            and self.confirm(
                tr("The current style has been modified. Do you want to save your changes?")
            )
        ):
            try:
                self._report(self._document.set_text_style(left.name, chosen))
            except CadError as error:
                self._warn(error)
        name = self.selected()
        style = None if name is None else self._document.text_style(name)
        self._shown = style
        for widget in (self.font_name, self.annotative, self.height_field):
            widget.blockSignals(True)
        if style is not None:
            self._choose_font(style)
            self.annotative.setChecked(style.annotative)
            self.height_field.setText(format_number(style.height))
            self.width_factor.setText(format_number(style.width_factor))
            self.oblique.setText(format_number(math.degrees(style.oblique)))
            self._upside_down.setChecked(style.upside_down)
            self._backwards.setChecked(style.backwards)
            self._vertical.setChecked(style.vertical)
        for widget in (self.font_name, self.annotative, self.height_field):
            widget.blockSignals(False)
        protected = style is None or style.external or style.name.casefold() == STANDARD.casefold()
        current = self._document.current_text_style()
        self.delete_button.setEnabled(not protected and style is not None and style.name != current)
        self.set_current_button.setEnabled(style is not None and style.name != current)
        editable = style is not None and not style.external
        for field in (
            self.font_name,
            self.annotative,
            self.height_field,
            self.width_factor,
            self.oblique,
        ):
            field.setEnabled(editable)
        self._edited()

    # The settings.

    def _fill_fonts(self) -> None:
        """The system's TrueType families, then the drawing's SHX fonts."""
        shx: dict[str, str] = {}
        for name in self._document.text_styles():
            style = self._document.text_style(name)
            if style is not None and not style.font_family and is_shx(style.font_file):
                shx.setdefault(style.font_file.casefold(), style.font_file)
        for family in QFontDatabase.families():
            self.font_name.addItem(family, (TRUETYPE, family))
        for file in sorted(shx.values(), key=str.casefold):
            self.font_name.addItem(file, (SHX, file))

    def _choose_font(self, style: CadTextStyle) -> None:
        """Chooses ``style``'s font in the list, added if the system lacks
        it, so that what the drawing names is kept."""
        if style.font_family:
            data: tuple[str, str] = (TRUETYPE, style.font_family)
            shown = style.font_family
        else:
            data = (SHX, style.font_file)
            shown = style.font_file
        index = self.font_index(data)
        if index < 0:
            self.font_name.addItem(shown, data)
            index = self.font_name.count() - 1
        self.font_name.setCurrentIndex(index)

    def font_index(self, data: tuple[str, str]) -> int:
        """The row of font ``data`` in the list, or -1. Not ``findData``:
        Qt cannot compare a Python tuple, and would add the font again each
        time its style is shown."""
        return next(
            (i for i in range(self.font_name.count()) if self.font_name.itemData(i) == data),
            -1,
        )

    def chosen(self) -> CadTextStyle | None:
        """The selected style as the settings stand, or None while one of
        them is not a number."""
        style = self._shown
        if style is None:
            return None
        height = parse_number(self.height_field.text())
        width = parse_number(self.width_factor.text())
        oblique = parse_number(self.oblique.text())
        if height is None or width is None or oblique is None:
            return None
        kind, font = self.font_name.currentData() or (SHX, style.font_file)
        if kind == TRUETYPE:
            same = style.font_family.casefold() == font.casefold()
            file = style.font_file if same and style.font_file else truetype_file(font)
            family = font
        else:
            file, family = font, ""
        return style.replace(
            font_file=file,
            font_family=family,
            height=height,
            width_factor=width,
            oblique=math.radians(oblique),
            annotative=self.annotative.isChecked(),
        )

    def unsaved(self) -> bool:
        """Whether the settings differ from the selected style's."""
        chosen = self.chosen()
        return self._shown is not None and (chosen is None or chosen != self._shown)

    def _edited(self) -> None:
        chosen = self.chosen()
        self.apply_button.setEnabled(self.unsaved() and chosen is not None)
        shown = chosen or self._shown
        if shown is not None:
            self.preview.show_style(
                shown.font_family, shown.width_factor, shown.oblique, shown.height
            )

    # AutoCAD's actions.

    def _warn(self, error: Exception) -> None:
        QMessageBox.warning(self, tr("Text Styles"), str(error))

    def tell(self, message: str) -> None:
        """Says ``message``; replaced in tests."""
        QMessageBox.information(self, tr("Text Styles"), message)

    def confirm(self, question: str) -> bool:
        """Asks ``question``; replaced in tests."""
        answer = QMessageBox.question(self, tr("Text Styles"), question)
        return answer == QMessageBox.StandardButton.Yes

    def ask_name(self, title: str, label: str, text: str) -> str | None:
        """A name typed in a small dialog, None if cancelled; replaced in
        tests."""
        name, ok = QInputDialog.getText(self, title, label, text=text)
        return name.strip() if ok and name.strip() else None

    def apply(self) -> bool:
        """Sets the selected style as the settings stand, as Apply: False
        when the drawing refuses it, which is said."""
        chosen = self.chosen()
        if self._shown is None or chosen is None or chosen == self._shown:
            return chosen is not None
        try:
            self._report(self._document.set_text_style(self._shown.name, chosen))
        except CadError as error:
            self._warn(error)
            return False
        self.refresh(self._shown.name)
        return True

    def _keep_or_drop(self) -> bool:
        """Before leaving the shown settings: AutoCAD asks whether to apply
        what was changed. False if that was cancelled or refused."""
        if not self.unsaved():
            return True
        if self.confirm(
            tr("The current style has been modified. Do you want to save your changes?")
        ):
            return self.apply()
        return True

    def make_current(self) -> None:
        """Makes the selected style current (TEXTSTYLE): new texts take it."""
        name = self.selected()
        if name is None or not self._keep_or_drop():
            return
        try:
            self._report(self._document.set_current_text_style(name))
        except CadError as error:
            self._warn(error)
        self.refresh(name)

    def new_style(self) -> None:
        """A new style, a copy of the selected one, named as typed."""
        if not self._keep_or_drop():
            return
        like = self.selected()
        name = self.ask_name(tr("New Text Style"), tr("Style Name:"), self._free_name())
        if name is None:
            return
        try:
            self._report(self._document.create_text_style(name, like))
        except CadError as error:
            self._warn(error)
            return
        self._filter.setCurrentIndex(self._filter.findData(ALL))
        self.refresh(name)

    def _free_name(self) -> str:
        """AutoCAD's first proposal: style1, style2…"""
        taken = {n.casefold() for n in self._document.text_styles()}
        number = 1
        while f"style{number}" in taken:
            number += 1
        return f"style{number}"

    def rename_selected(self) -> None:
        """Renames the selected style, as typed; its texts follow it."""
        name = self.selected()
        if name is None or name.casefold() == STANDARD.casefold():
            return
        new = self.ask_name(tr("Rename Text Style"), tr("Style Name:"), name)
        if new is None or new == name:
            return
        try:
            self._report(self._document.rename_text_style(name, new))
        except CadError as error:
            self._warn(error)
            return
        self.refresh(new)

    def delete_selected(self) -> None:
        """Deletes the selected style after asking; one in use is kept, and
        said, as AutoCAD's."""
        name = self.selected()
        if name is None:
            return
        if self._document.text_style_in_use(name):
            self.tell(tr("Style {name} is in use and cannot be deleted.", name=name))
            return
        if not self.confirm(tr("Delete style {name}?", name=name)):
            return
        try:
            self._report(self._document.delete_text_style(name))
        except CadError as error:
            self._warn(error)
        self.refresh(self._document.current_text_style())

    def close_dialog(self) -> None:
        """Closes, asking first about settings not applied."""
        if self._keep_or_drop():
            self.accept()

    def _context_menu(self, at: QPoint) -> None:
        menu = QMenu(self)
        name = self.selected()
        rename = menu.addAction(tr("Rename"), self.rename_selected)
        rename.setEnabled(name is not None and name.casefold() != STANDARD.casefold())
        menu.addAction(tr("Delete"), self.delete_selected).setEnabled(
            self.delete_button.isEnabled()
        )
        menu.exec(self._list.viewport().mapToGlobal(at))
