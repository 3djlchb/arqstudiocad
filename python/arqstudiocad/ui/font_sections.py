"""Options > Font's controls (ADR 0068 D2): a size with its minus and +, a title
that folds its group, and the table of the sections with a font of their
own."""

from collections.abc import Iterable
from functools import partial

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.interface_font import (
    FONT_SECTIONS,
    FONT_SIZES,
    FONT_STEP,
    SectionFont,
    fix_width,
)
from arqstudiocad.ui.number_format import with_cad_numbers

#: The section whose texts line up in columns: monospaced families only.
MONOSPACED = "command_line"


def font_section_title(name: str) -> str:
    return {
        "ribbon": tr("Ribbon and icon groups"),
        "popups": tr("Help popups"),
        "command_line": tr("Command line"),
        "menus": tr("Menus"),
        "tabs": tr("Drawing tabs"),
        "palettes": tr("Palettes"),
        "model_space": tr("Model space labels"),
        "status_bar": tr("Status bar"),
        "dialogs": tr("Dialogs"),
        "start_page": tr("Start page"),
    }[name]


def font_families() -> list[str]:
    """The families installed, without the system's private ones or
    Windows' vertical twins."""
    return [
        family
        for family in QFontDatabase.families()
        if not QFontDatabase.isPrivateFamily(family) and not family.startswith("@")
    ]


def as_list(first: str, families: Iterable[str]) -> QStandardItemModel:
    """``first``, for no family chosen, then ``families``."""
    model = QStandardItemModel()
    for text, family in ((first, ""), *((family, family) for family in families)):
        item = QStandardItem(text)
        item.setData(family, Qt.ItemDataRole.UserRole)
        model.appendRow(item)
    return model


def choose_family(box: QComboBox, family: str) -> None:
    """Shows ``family`` in ``box``, added when it is not installed."""
    if box.findData(family) < 0:
        box.addItem(tr("{font} (not installed)", font=family), family)
    box.setCurrentIndex(box.findData(family))


class FoldButton(QToolButton):
    """A group's title: a click folds and unfolds ``body``."""

    def __init__(self, body: QWidget) -> None:
        super().__init__()
        self._body = body
        self.setAutoRaise(True)
        self.setCheckable(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        bold = QFont()
        bold.setBold(True)
        self.setFont(bold)
        self.setChecked(True)
        self.setArrowType(Qt.ArrowType.DownArrow)
        # Not before: a body not yet in the page would open as a window.
        self.toggled.connect(self._show)

    def set_title(self, title: str) -> None:
        self.setText(title)
        self._body.setAccessibleName(title)

    def _show(self, unfolded: bool) -> None:
        self._body.setVisible(unfolded)
        self.setArrowType(Qt.ArrowType.DownArrow if unfolded else Qt.ArrowType.RightArrow)


class SizeBox(QWidget):
    """A font's size in points between its minus and its plus."""

    #: The size changed, by a button or by typing it.
    changed = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.spin = with_cad_numbers(QDoubleSpinBox())
        self.spin.setRange(*FONT_SIZES)
        self.spin.setSingleStep(FONT_STEP)
        self.spin.setDecimals(1)
        self.spin.setSuffix(" pt")
        self.spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Typing 12 does not pass through 1.
        self.spin.setKeyboardTracking(False)
        self.spin.valueChanged.connect(self._changed)
        self.less, self.more = QToolButton(), QToolButton()
        for button, sign, step in ((self.less, "\u2212", -1), (self.more, "+", 1)):
            button.setText(sign)
            button.setAutoRepeat(True)
            button.clicked.connect(partial(self.spin.stepBy, step))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        for widget in (self.less, self.spin, self.more):
            row.addWidget(widget)

    def show_size(self, size: float) -> None:
        """Shows ``size``, without announcing it."""
        self.spin.blockSignals(True)
        self.spin.setValue(size)
        self.spin.blockSignals(False)
        self._bound()

    def set_names(self, size: str, less: str, more: str) -> None:
        self.spin.setAccessibleName(size)
        for button, name in ((self.less, less), (self.more, more)):
            button.setToolTip(name)
            button.setAccessibleName(name)

    def _bound(self) -> None:
        self.less.setEnabled(self.spin.value() > FONT_SIZES[0])
        self.more.setEnabled(self.spin.value() < FONT_SIZES[1])

    def _changed(self, size: float) -> None:
        self._bound()
        self.changed.emit(size)


class FontSections(QWidget):
    """A row for each section: its family, its size and a button that
    returns it to the general font."""

    #: The sections' fonts changed: :attr:`chosen`.
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        #: The sections with a font of their own, in their order.
        self.chosen: tuple[SectionFont, ...] = ()
        self._general = FONT_SIZES[0]
        self._filling = False
        self.labels: dict[str, QLabel] = {}
        self.families: dict[str, Dropdown] = {}
        self.sizes: dict[str, SizeBox] = {}
        self.resets: dict[str, QToolButton] = {}
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(1, 1)
        for row, name in enumerate(FONT_SECTIONS):
            label, family = QLabel(), Dropdown("options.section_font")
            size, reset = SizeBox(), QToolButton()
            label.setWordWrap(True)
            family.setObjectName(f"font_family_{name}")
            # Its list is as wide as it needs; the box, what is left.
            family.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            family.setMinimumContentsLength(12)
            family.currentIndexChanged.connect(partial(self._family_chosen, name))
            size.changed.connect(partial(self._size_chosen, name))
            reset.setText("\u21ba")
            reset.setAutoRaise(True)
            reset.clicked.connect(partial(self._reset, name))
            for column, widget in enumerate((label, family, size, reset)):
                grid.addWidget(widget, row, column)
            self.labels[name], self.families[name] = label, family
            self.sizes[name], self.resets[name] = size, reset

    def align(self, width: int) -> None:
        """The labels ``width`` wide, as the page's others."""
        for label in self.labels.values():
            fix_width(label, width)

    def retranslate(self) -> None:
        for name, label in self.labels.items():
            title = font_section_title(name)
            label.setText(title)
            self.families[name].setAccessibleName(tr("Font: {section}", section=title))
            self.sizes[name].set_names(
                tr("Font size, in points: {section}", section=title),
                tr("Smaller font: {section}", section=title),
                tr("Larger font: {section}", section=title),
            )
            reset = self.resets[name]
            reset.setToolTip(tr("As the general font"))
            reset.setAccessibleName(tr("As the general font: {section}", section=title))

    def fill(self, families: list[str]) -> None:
        """The families offered: one list for every section, another for the
        one that takes monospaced ones only."""
        every = as_list(tr("As the general font"), families)
        fixed = as_list(tr("Default (monospaced)"), filter(QFontDatabase.isFixedPitch, families))
        self._filling = True
        try:
            for name, box in self.families.items():
                model = fixed if name == MONOSPACED else every
                model.setParent(self)
                box.setModel(model)
        finally:
            self._filling = False

    def show_fonts(self, chosen: tuple[SectionFont, ...], general: float) -> None:
        """Shows ``chosen``; a section without a size, the ``general`` one."""
        self.chosen, self._general = chosen, general
        own = {one.section: one for one in chosen}
        self._filling = True
        try:
            for name, box in self.families.items():
                font = own.get(name, SectionFont(name))
                choose_family(box, font.family)
                self.sizes[name].show_size(font.size or general)
                self.resets[name].setEnabled(name in own)
        finally:
            self._filling = False

    def _family_chosen(self, name: str, _index: int = -1) -> None:
        if not self._filling:
            family = str(self.families[name].currentData() or "")
            self._put(self._own(name)._replace(family=family))

    def _size_chosen(self, name: str, size: float) -> None:
        self._put(self._own(name)._replace(size=size))

    def _reset(self, name: str) -> None:
        self._put(SectionFont(name))

    def _own(self, name: str) -> SectionFont:
        return next((one for one in self.chosen if one.section == name), SectionFont(name))

    def _put(self, font: SectionFont) -> None:
        """``font`` in its place; one that chooses nothing, out."""
        own = {one.section: one for one in self.chosen} | {font.section: font}
        chosen = tuple(
            own[name] for name in FONT_SECTIONS if name in own and own[name] != SectionFont(name)
        )
        self.show_fonts(chosen, self._general)
        self.changed.emit()
