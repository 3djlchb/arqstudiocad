"""AutoCAD's Modify and New Dimension Style dialog (DIMSTYLE, ADR 0059
delivery 8b): the Lines, Symbols and Arrows, Text, Fit and Primary Units
tabs, only what the generator draws, beside a preview the generator
draws with the values as they stand. Alternate Units and Tolerances come
with delivery 9, shown greyed. It looks as its approved mockup, the
canvas board "Modificar estilo de cota" (``dialog_look``).

The dialog edits a dict of the style's variables by AutoCAD's names
(``CadDocument.dimension_style_settings``); nothing reaches the drawing
until the manager sets them, on OK."""

from collections.abc import Callable, Mapping

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadColor, CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.ui.color_picker import ColorPickerDialog, color_name, remember_color
from arqstudiocad.ui.dialog_look import (
    LIST,
    Check,
    Choice,
    Fieldset,
    NumberField,
    align,
    dialog_sheet,
)
from arqstudiocad.ui.dimension_preview import DimensionPreview
from arqstudiocad.ui.dimension_properties import (
    ARROWS,
    COLORED_ARROWS,
    angle_format_name,
    arrow_name,
    center_mark_name,
    text_above_name,
)
from arqstudiocad.ui.layers_panel import LINEWEIGHTS, lineweight_label, quick_color_choices, swatch
from arqstudiocad.ui.number_format import format_number, parse_number

Settings = dict[str, object]

#: The tabs, in AutoCAD's order; the last two come with delivery 9.
TABS = ("lines", "arrows", "text", "fit", "units", "alternate", "tolerances")
#: "Select Color…" in a color list.
MORE_COLORS = "more"
#: DIMZIN's bits the dialog shows: leading and trailing zeros.
LEADING, TRAILING = 4, 8


def lineweight_choices() -> list[tuple[str, int]]:
    """DIMLWD's and DIMLWE's choices: ByBlock, ByLayer, Default and each
    lineweight, in hundredths of a millimetre."""
    choices = [(tr("ByBlock"), -2), (tr("ByLayer"), -1)]
    for value in LINEWEIGHTS:
        if value == "Default":
            choices.append((lineweight_label(value), -3))
        else:
            choices.append((lineweight_label(value), round(float(value.split()[0]) * 100)))
    return choices


def justification_name(value: int) -> str:
    """DIMJUST as AutoCAD's dialog names it."""
    names = {
        0: tr("Centered"),
        1: tr("At Ext Line 1"),
        2: tr("At Ext Line 2"),
        3: tr("Over Ext Line 1"),
        4: tr("Over Ext Line 2"),
    }
    return names.get(value, str(value))


def unit_format_name(value: int) -> str:
    """DIMLUNIT as AutoCAD's dialog names it."""
    names = {
        1: tr("Scientific"),
        2: tr("Decimal"),
        3: tr("Engineering"),
        4: tr("Architectural"),
        5: tr("Fractional"),
        6: tr("Windows Desktop"),
    }
    return names.get(value, str(value))


def precision_text(decimals: int, separator: str = ".") -> str:
    """A precision as AutoCAD's list shows it: 0, 0.0, 0.00…"""
    return "0" if decimals <= 0 else "0" + separator + "0" * decimals


class DimensionStyleEditor(QDialog):
    """Edits ``settings``, style ``name``'s variables (or those it starts
    from, for a new one); :meth:`values` is what OK sets."""

    def __init__(
        self,
        document: CadDocument,
        name: str,
        settings: Mapping[str, object],
        title: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._name = name
        self._values: Settings = dict(settings)
        #: What updates each field from the values, for a fresh read.
        self._shows: list[Callable[[], None]] = []
        self.setWindowTitle(title)
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))

        #: The tabs, over the pages and the preview, all seven in view.
        self.tabs = QTabBar(self)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.pages = QStackedWidget(self)
        for title, page in (
            (tr("Lines"), self._lines_tab()),
            (tr("Symbols and Arrows"), self._arrows_tab()),
            (tr("Text"), self._text_tab()),
            (tr("Fit"), self._fit_tab()),
            (tr("Primary Units"), self._units_tab()),
        ):
            self.tabs.addTab(title)
            self.pages.addWidget(page)
        for later in (tr("Alternate Units"), tr("Tolerances")):
            index = self.tabs.addTab(later)
            self.tabs.setTabEnabled(index, False)
            self.tabs.setTabToolTip(index, tr("Coming in a later version"))

        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        for keys, by in ((QKeySequence.StandardKey.NextChild, 1), ("Ctrl+Shift+Tab", -1)):
            QShortcut(QKeySequence(keys), self, lambda by=by: self._turn(by))

        self.preview = DimensionPreview(self)
        self.preview.setFixedSize(360, 276)
        self.preview.zoom_turned.connect(self._say_zoom)
        self._note = note = QLabel(tr("Drawn as you change the values."), self)
        note.setWordWrap(True)
        note.setForegroundRole(note.palette().ColorRole.PlaceholderText)
        side = QVBoxLayout()
        side.setSpacing(6)
        side.addWidget(QLabel(tr("Preview"), self))
        side.addWidget(self.preview)
        side.addWidget(note)
        side.addStretch(1)
        body = QHBoxLayout()
        body.setSpacing(18)
        body.addWidget(self.pages, 1)
        body.addLayout(side)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 14)
        layout.setSpacing(12)
        layout.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addLayout(body, 1)
        layout.addWidget(buttons)
        for show in self._shows:
            show()
        self._changed()
        align(self)
        self.resize(self.sizeHint().expandedTo(QSize(940, 628)))

    def _say_zoom(self, on: bool) -> None:
        """Under the preview, how its zoom works while it is on."""
        self._note.setText(
            tr(
                "Wheel or click: enlarge at the cursor. Drag or arrow keys: move. "
                "Shift+wheel: sideways; Ctrl+wheel: up and down. Esc: leave."
            )
            if on
            else tr("Drawn as you change the values.")
        )

    def _turn(self, by: int) -> None:
        """The next page, or the one before, round and round, as Ctrl+Tab
        in a tabbed dialog."""
        index = self.tabs.currentIndex()
        for _ in range(self.tabs.count()):
            index = (index + by) % self.tabs.count()
            if self.tabs.isTabEnabled(index):
                self.tabs.setCurrentIndex(index)
                return

    # What the dialog edits.

    def values(self) -> Settings:
        """The variables as the fields stand."""
        return dict(self._values)

    def set_value(self, key: str, value: object) -> None:
        """Sets variable ``key`` as its field would, the fields and the
        preview following."""
        self._values[key] = value
        for show in self._shows:
            show()
        self._changed()

    def _changed(self) -> None:
        # A precision is listed with the style's own decimal separator.
        separator = str(self._values["DIMDSEP"])
        for combo in self._precisions:
            for index in range(1, min(9, combo.count())):
                combo.setItemText(index, precision_text(index, separator))
        # A block, and no arrow, take no color.
        arrows = (self._values["DIMBLK1"], self._values["DIMBLK2"])
        self._arrow_color.setEnabled(any(arrow in COLORED_ARROWS for arrow in arrows))
        self.preview.show_style(self._document, self._name, self._values)

    def _put(self, key: str, value: object) -> None:
        if self._values.get(key) != value:
            self._values[key] = value
            self._changed()

    # Fields, each kept in step with its variable.

    def _number(self, key: str, least: float | None = 0.0, zero: bool = True) -> NumberField:
        box = NumberField(least, zero, self)
        field = box.lineEdit()
        field.setObjectName(f"dimstyle_{key}")

        def show() -> None:
            field.setText(format_number(float(self._values[key])))  # type: ignore[arg-type]

        def edited(text: str) -> None:
            value = parse_number(text)
            field.setProperty("invalid", value is None)
            if value is not None:
                self._put(key, value)

        field.textEdited.connect(edited)
        self._shows.append(show)
        return box

    def _check(self, key: str, label: str, bit: int = 0) -> Check:
        box = Check(label, self)
        box.setObjectName(f"dimstyle_{key}{bit or ''}")

        def show() -> None:
            value = self._values[key]
            box.blockSignals(True)
            box.setChecked(bool(int(value) & bit) if bit else bool(value))  # type: ignore[call-overload]
            box.blockSignals(False)

        def toggled(on: bool) -> None:
            if bit:
                now = int(self._values[key])  # type: ignore[call-overload]
                self._put(key, (now | bit) if on else (now & ~bit))
            else:
                self._put(key, on)

        box.toggled.connect(toggled)
        self._shows.append(show)
        return box

    def _choice(self, key: str, kind: str, choices: list[tuple[str, object]]) -> Choice:
        """The list of variable ``key``; ``kind``: what it lists, which the
        fields listing the same open alike by."""
        combo = Choice(f"dimension_style.{kind}", self)
        combo.setObjectName(f"dimstyle_{key}")
        for label, value in choices:
            combo.addItem(label, value)

        def show() -> None:
            value = self._values[key]
            index = next((i for i, (_l, v) in enumerate(choices) if v == value), -1)
            combo.blockSignals(True)
            if index < 0:  # a value the list lacks: shown as it is
                combo.addItem(str(value), value)
                choices.append((str(value), value))
                index = combo.count() - 1
            combo.setCurrentIndex(index)
            combo.blockSignals(False)

        combo.activated.connect(lambda i: self._put(key, choices[i][1]))
        self._shows.append(show)
        return combo

    def _color(self, key: str, without: str = "") -> Choice:
        """A list of colors; with ``without``, its first entry is that text,
        for no color of its own (None), instead of ByBlock, the same."""
        combo = Choice("dimension_style.color", self)
        combo.setObjectName(f"dimstyle_{key}")

        def fill() -> None:
            current = self._values[key]
            first = None if without else CadColor.by_block()
            colors = [first, CadColor.by_layer(), *quick_color_choices()]
            if isinstance(current, CadColor) and current not in colors:
                colors.append(current)
            combo.blockSignals(True)
            combo.clear()
            for color in colors:
                if color is None:
                    combo.addItem(without)
                else:
                    combo.addItem(swatch(color), color_name(color), color)
            combo.addItem(tr("Select Color…"), MORE_COLORS)
            # By equality: Qt's findData compares Python objects by identity.
            combo.setCurrentIndex(next(i for i, c in enumerate(colors) if c == current))
            combo.blockSignals(False)

        def chosen(index: int) -> None:
            color = combo.itemData(index)
            if color == MORE_COLORS:
                now = self._values[key]
                color = self.pick_color(now if isinstance(now, CadColor) else CadColor.by_block())
                if color is None:  # cancelled
                    fill()
                    return
            if without and color == CadColor.by_block():
                color = None
            if color is None:
                self._put(key, None)
            elif isinstance(color, CadColor):
                remember_color(color)
                self._put(key, color)
            fill()

        combo.activated.connect(chosen)
        self._shows.append(fill)
        return combo

    def pick_color(self, current: CadColor) -> CadColor | None:
        """A color from the color picker, None if cancelled; replaced in
        tests."""
        picker = ColorPickerDialog(current, document=self._document, parent=self)
        if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
            return None
        return picker.selected_color()

    def _radios(self, key: str, choices: list[tuple[str, object]]) -> QWidget:
        holder = QWidget(self)
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        group = QButtonGroup(holder)
        buttons = []
        for index, (label, _value) in enumerate(choices):
            button = QRadioButton(label, holder)
            button.setObjectName(f"dimstyle_{key}_{index}")
            group.addButton(button, index)
            column.addWidget(button)
            buttons.append(button)

        def show() -> None:
            value = self._values[key]
            for button, (_label, v) in zip(buttons, choices, strict=True):
                button.blockSignals(True)
                button.setChecked(v == value)
                button.blockSignals(False)

        group.idClicked.connect(lambda i: self._put(key, choices[i][1]))
        self._shows.append(show)
        return holder

    def _linetypes(self) -> list[tuple[str, object]]:
        names = ["ByBlock", "ByLayer", *self._document.get_linetypes()]
        labels = {"ByBlock": tr("ByBlock"), "ByLayer": tr("ByLayer")}
        return [(labels.get(n, n), n) for n in names]

    # The tabs.

    def _page(self, *boxes: Fieldset) -> QWidget:
        page = QWidget(self)
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        for box in boxes:
            column.addWidget(box)
        column.addStretch(1)
        return page

    def _lines_tab(self) -> QWidget:
        weights: list[tuple[str, object]] = list(lineweight_choices())
        lines = Fieldset(tr("Dimension lines"), self)
        lines.field(tr("Color:"), self._color("DIMCLRD"))
        lines.field(tr("Linetype:"), self._choice("DIMLTYPE", "linetype", self._linetypes()))
        lines.field(tr("Lineweight:"), self._choice("DIMLWD", "lineweight", list(weights)))
        lines.field(tr("Extend beyond ticks:"), self._number("DIMDLE"))
        lines.field(tr("Baseline spacing:"), self._number("DIMDLI"))
        lines.line(
            self._check("DIMSD1", tr("Dim line 1")),
            self._check("DIMSD2", tr("Dim line 2")),
            title=tr("Suppress:"),
        )

        ext = Fieldset(tr("Extension lines"), self)
        ext.field(tr("Color:"), self._color("DIMCLRE"))
        ext.field(
            tr("Linetype ext line 1:"), self._choice("DIMLTEX1", "linetype", self._linetypes())
        )
        ext.field(
            tr("Linetype ext line 2:"), self._choice("DIMLTEX2", "linetype", self._linetypes())
        )
        ext.field(tr("Lineweight:"), self._choice("DIMLWE", "lineweight", list(weights)))
        ext.line(
            self._check("DIMSE1", tr("Ext line 1")),
            self._check("DIMSE2", tr("Ext line 2")),
            title=tr("Suppress:"),
        )
        ext.field(tr("Extend beyond dim lines:"), self._number("DIMEXE"))
        ext.field(tr("Offset from origin:"), self._number("DIMEXO"))
        return self._page(lines, ext)

    def _arrows_tab(self) -> QWidget:
        # A user block the style names joins the list as it is (_choice).
        arrows: list[tuple[str, object]] = [(arrow_name(a), a) for a in ARROWS]
        heads = Fieldset(tr("Arrowheads"), self)
        heads.field(tr("First:"), self._choice("DIMBLK1", "arrowhead", list(arrows)))
        heads.field(tr("Second:"), self._choice("DIMBLK2", "arrowhead", list(arrows)))
        # Not AutoCAD's: kept in the arrows' blocks (ADR 0059).
        self._arrow_color = self._color("arrow_color", tr("As the dimension line"))
        heads.field(tr("Color:"), self._arrow_color)
        heads.field(tr("Arrow size:"), self._number("DIMASZ"))

        marks = Fieldset(tr("Center marks"), self)
        self.center_kind = QButtonGroup(marks)
        size = NumberField(zero=False, parent=marks)
        self.center_size = size.lineEdit()
        self.center_size.setObjectName("dimstyle_DIMCEN")
        for index, label in enumerate(center_mark_name(kind) for kind in (0, 1, -1)):
            button = QRadioButton(label, marks)
            button.setObjectName(f"dimstyle_DIMCEN_{index}")
            self.center_kind.addButton(button, index)
        marks.line(*self.center_kind.buttons())
        marks.field(tr("Size:"), size)
        #: The size kept while None is chosen, as AutoCAD keeps it.
        self._center_size = 2.5

        def show() -> None:
            value = float(self._values["DIMCEN"])  # type: ignore[arg-type]
            if value:
                self._center_size = abs(value)
            kind = 0 if value == 0 else (1 if value > 0 else 2)
            self.center_kind.blockSignals(True)
            self.center_kind.button(kind).setChecked(True)
            self.center_kind.blockSignals(False)
            self.center_size.setText(format_number(self._center_size))
            size.setEnabled(kind != 0)

        def put() -> None:
            kind = self.center_kind.checkedId()
            size.setEnabled(kind != 0)
            sign = (0.0, 1.0, -1.0)[kind]
            self._put("DIMCEN", sign * self._center_size)

        def sized(text: str) -> None:
            value = parse_number(text)
            if value is not None and value > 0:
                self._center_size = value
                put()

        self.center_kind.idClicked.connect(lambda _i: put())
        self.center_size.textEdited.connect(sized)
        self._shows.append(show)

        return self._page(heads, marks)

    def _text_tab(self) -> QWidget:
        look = Fieldset(tr("Text appearance"), self)
        styles: list[tuple[str, object]] = [(s, s) for s in self._document.text_styles()]
        look.field(tr("Text style:"), self._choice("DIMTXSTY", "text_style", styles))
        look.field(tr("Text color:"), self._color("DIMCLRT"))
        look.field(tr("Text height:"), self._number("DIMTXT"))

        place = Fieldset(tr("Text placement"), self)
        vertical: list[tuple[str, object]] = [(text_above_name(n), n) for n in range(5)]
        horizontal: list[tuple[str, object]] = [(justification_name(n), n) for n in range(5)]
        place.field(tr("Vertical:"), self._choice("DIMTAD", "text_vertical", vertical))
        place.field(tr("Horizontal:"), self._choice("DIMJUST", "text_horizontal", horizontal))
        place.field(tr("Offset from dim line:"), self._number("DIMGAP"))

        turned = Fieldset(tr("Text alignment"), self)
        self.alignment = QButtonGroup(turned)
        # DIMTIH and DIMTOH together: horizontal, aligned, ISO standard.
        pairs = ((True, True), (False, False), (False, True))
        labels = (tr("Horizontal"), tr("Aligned with dimension line"), tr("ISO standard"))
        for index, label in enumerate(labels):
            button = QRadioButton(label, turned)
            button.setObjectName(f"dimstyle_alignment_{index}")
            self.alignment.addButton(button, index)
            turned.add(button)

        def show() -> None:
            pair = (bool(self._values["DIMTIH"]), bool(self._values["DIMTOH"]))
            index = pairs.index(pair) if pair in pairs else 0
            self.alignment.blockSignals(True)
            self.alignment.button(index).setChecked(True)
            self.alignment.blockSignals(False)

        def chosen(index: int) -> None:
            self._values["DIMTIH"], self._values["DIMTOH"] = pairs[index]
            self._changed()

        self.alignment.idClicked.connect(chosen)
        self._shows.append(show)

        return self._page(look, place, turned)

    def _fit_tab(self) -> QWidget:
        options = Fieldset(tr("Fit options (without room, move out first)"), self)
        fits: list[tuple[str, object]] = [
            (tr("Either text or arrows (best fit)"), 3),
            (tr("Arrows"), 1),
            (tr("Text"), 2),
            (tr("Both text and arrows"), 0),
        ]
        options.add(self._radios("DIMATFIT", fits))
        options.add(self._check("DIMTIX", tr("Always keep text between ext lines")))

        placement = Fieldset(tr("Text placement when not in its default position"), self)
        moves: list[tuple[str, object]] = [
            (tr("Beside the dimension line"), 0),
            (tr("Over dimension line, with leader"), 1),
            (tr("Over dimension line, without leader"), 2),
        ]
        placement.add(self._radios("DIMTMOVE", moves))

        scale = Fieldset(tr("Scale for dimension features"), self)
        scale.field(tr("Overall scale:"), self._number("DIMSCALE"))

        tuning = Fieldset(tr("Fine tuning"), self)
        tuning.add(self._check("DIMTOFL", tr("Draw dim line between ext lines")))
        return self._page(options, placement, scale, tuning)

    def _units_tab(self) -> QWidget:
        linear = Fieldset(tr("Linear dimensions"), self)
        formats: list[tuple[str, object]] = [(unit_format_name(n), n) for n in range(1, 7)]
        linear.field(tr("Unit format:"), self._choice("DIMLUNIT", "length_format", formats))
        precisions: list[tuple[str, object]] = [(precision_text(n), n) for n in range(9)]
        self._precisions = [
            self._choice(k, "precision", list(precisions)) for k in ("DIMDEC", "DIMADEC")
        ]
        linear.field(tr("Precision:"), self._precisions[0])
        separators: list[tuple[str, object]] = [
            (tr("'.' (Period)"), "."),
            (tr("',' (Comma)"), ","),
            (tr("' ' (Space)"), " "),
        ]
        linear.field(
            tr("Decimal separator:"), self._choice("DIMDSEP", "decimal_separator", separators)
        )
        linear.field(tr("Round off:"), self._number("DIMRND"))
        post = QLineEdit(linear)
        post.setObjectName("dimstyle_DIMPOST")
        post.setFixedWidth(LIST)
        post.setToolTip(tr("The measurement is written where <> stands: <> mm"))

        def show_post() -> None:
            post.setText(str(self._values["DIMPOST"]))

        post.textEdited.connect(lambda text: self._put("DIMPOST", text))
        self._shows.append(show_post)
        linear.field(tr("Prefix and suffix:"), post)
        linear.field(tr("Scale factor:"), self._number("DIMLFAC", least=None, zero=False))
        linear.line(
            self._check("DIMZIN", tr("Leading"), LEADING),
            self._check("DIMZIN", tr("Trailing"), TRAILING),
            title=tr("Zero suppression:"),
        )

        angular = Fieldset(tr("Angular dimensions"), self)
        angles: list[tuple[str, object]] = [(angle_format_name(n), n) for n in range(4)]
        angular.field(tr("Units format:"), self._choice("DIMAUNIT", "angle_format", angles))
        angular.field(tr("Precision:"), self._precisions[1])

        return self._page(linear, angular)
