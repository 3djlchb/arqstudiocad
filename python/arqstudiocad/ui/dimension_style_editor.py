"""AutoCAD's Modify and New Dimension Style dialog (DIMSTYLE, ADR 0059
delivery 8b): the Lines, Symbols and Arrows, Text, Fit and Primary Units
tabs, only what the generator draws, beside a preview the generator
draws with the values as they stand. Alternate Units and Tolerances come
with delivery 9, shown greyed.

The dialog edits a dict of the style's variables by AutoCAD's names
(``CadDocument.dimension_style_settings``); nothing reaches the drawing
until the manager sets them, on OK."""

from collections.abc import Callable, Mapping

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadColor, CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.color_picker import ColorPickerDialog, color_name, remember_color
from arqstudiocad.ui.dimension_properties import (
    ARROWS,
    angle_format_name,
    arrow_name,
    center_mark_name,
    text_above_name,
)
from arqstudiocad.ui.dimension_styles_dialog import DimensionPreview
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
        self.setMinimumSize(860, 560)

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._lines_tab(), tr("Lines"))
        self.tabs.addTab(self._arrows_tab(), tr("Symbols and Arrows"))
        self.tabs.addTab(self._text_tab(), tr("Text"))
        self.tabs.addTab(self._fit_tab(), tr("Fit"))
        self.tabs.addTab(self._units_tab(), tr("Primary Units"))
        for later in (tr("Alternate Units"), tr("Tolerances")):
            index = self.tabs.addTab(QWidget(), later)
            self.tabs.setTabEnabled(index, False)
            self.tabs.setTabToolTip(index, tr("Coming in a later version"))

        self.preview = DimensionPreview(self)
        self.preview.setMinimumSize(QSize(300, 260))
        side = QVBoxLayout()
        side.addWidget(QLabel(tr("Preview"), self))
        side.addWidget(self.preview, 1)
        body = QHBoxLayout()
        body.addWidget(self.tabs, 3)
        body.addLayout(side, 2)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addWidget(buttons)
        for show in self._shows:
            show()
        self._changed()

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
        self.preview.show_style(self._document, self._name, self._values)

    def _put(self, key: str, value: object) -> None:
        if self._values.get(key) != value:
            self._values[key] = value
            self._changed()

    # Fields, each kept in step with its variable.

    def _number(self, key: str) -> QLineEdit:
        field = QLineEdit(self)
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
        return field

    def _check(self, key: str, label: str, bit: int = 0) -> QCheckBox:
        box = QCheckBox(label, self)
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

    def _choice(self, key: str, choices: list[tuple[str, object]]) -> Dropdown:
        combo = Dropdown(self)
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

    def _color(self, key: str) -> Dropdown:
        combo = Dropdown(self)
        combo.setObjectName(f"dimstyle_{key}")

        def fill() -> None:
            current = self._values[key]
            colors = [CadColor.by_block(), CadColor.by_layer(), *quick_color_choices()]
            if isinstance(current, CadColor) and current not in colors:
                colors.append(current)
            combo.blockSignals(True)
            combo.clear()
            for color in colors:
                combo.addItem(swatch(color), color_name(color), color)
            combo.addItem(tr("Select Color…"), MORE_COLORS)
            # By equality: Qt's findData compares Python objects by identity.
            combo.setCurrentIndex(next(i for i, c in enumerate(colors) if c == current))
            combo.blockSignals(False)

        def chosen(index: int) -> None:
            color = combo.itemData(index)
            if color == MORE_COLORS:
                color = self.pick_color(self._values[key])  # type: ignore[arg-type]
            if isinstance(color, CadColor):
                remember_color(color)
                self._put(key, color)
            fill()

        combo.activated.connect(chosen)
        self._shows.append(fill)
        return combo

    def pick_color(self, current: CadColor) -> CadColor | None:
        """A color from the color picker, None if cancelled; replaced in
        tests."""
        picker = ColorPickerDialog(current, parent=self)
        if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
            return None
        return picker.selected_color()

    def _radios(self, key: str, choices: list[tuple[str, object]]) -> QWidget:
        holder = QWidget(self)
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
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

    def _lines_tab(self) -> QWidget:
        tab = QWidget(self)
        weights: list[tuple[str, object]] = list(lineweight_choices())
        lines = QGroupBox(tr("Dimension lines"), tab)
        form = QFormLayout(lines)
        form.addRow(tr("Color:"), self._color("DIMCLRD"))
        form.addRow(tr("Linetype:"), self._choice("DIMLTYPE", self._linetypes()))
        form.addRow(tr("Lineweight:"), self._choice("DIMLWD", list(weights)))
        form.addRow(tr("Extend beyond ticks:"), self._number("DIMDLE"))
        form.addRow(tr("Baseline spacing:"), self._number("DIMDLI"))
        suppress = QHBoxLayout()
        suppress.addWidget(self._check("DIMSD1", tr("Dim line 1")))
        suppress.addWidget(self._check("DIMSD2", tr("Dim line 2")))
        form.addRow(tr("Suppress:"), suppress)

        ext = QGroupBox(tr("Extension lines"), tab)
        form = QFormLayout(ext)
        form.addRow(tr("Color:"), self._color("DIMCLRE"))
        form.addRow(tr("Linetype ext line 1:"), self._choice("DIMLTEX1", self._linetypes()))
        form.addRow(tr("Linetype ext line 2:"), self._choice("DIMLTEX2", self._linetypes()))
        form.addRow(tr("Lineweight:"), self._choice("DIMLWE", list(weights)))
        suppress = QHBoxLayout()
        suppress.addWidget(self._check("DIMSE1", tr("Ext line 1")))
        suppress.addWidget(self._check("DIMSE2", tr("Ext line 2")))
        form.addRow(tr("Suppress:"), suppress)
        form.addRow(tr("Extend beyond dim lines:"), self._number("DIMEXE"))
        form.addRow(tr("Offset from origin:"), self._number("DIMEXO"))

        column = QVBoxLayout(tab)
        column.addWidget(lines)
        column.addWidget(ext)
        column.addStretch(1)
        return tab

    def _arrows_tab(self) -> QWidget:
        tab = QWidget(self)
        # A user block the style names joins the list as it is (_choice).
        arrows: list[tuple[str, object]] = [(arrow_name(a), a) for a in ARROWS]
        heads = QGroupBox(tr("Arrowheads"), tab)
        form = QFormLayout(heads)
        form.addRow(tr("First:"), self._choice("DIMBLK1", list(arrows)))
        form.addRow(tr("Second:"), self._choice("DIMBLK2", list(arrows)))
        form.addRow(tr("Arrow size:"), self._number("DIMASZ"))

        marks = QGroupBox(tr("Center marks"), tab)
        grid = QGridLayout(marks)
        self.center_kind = QButtonGroup(marks)
        self.center_size = QLineEdit(marks)
        self.center_size.setObjectName("dimstyle_DIMCEN")
        for index, label in enumerate(center_mark_name(kind) for kind in (0, 1, -1)):
            button = QRadioButton(label, marks)
            button.setObjectName(f"dimstyle_DIMCEN_{index}")
            self.center_kind.addButton(button, index)
            grid.addWidget(button, index, 0)
        grid.addWidget(QLabel(tr("Size:"), marks), 0, 1)
        grid.addWidget(self.center_size, 0, 2)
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
            self.center_size.setEnabled(kind != 0)

        def put() -> None:
            kind = self.center_kind.checkedId()
            self.center_size.setEnabled(kind != 0)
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

        column = QVBoxLayout(tab)
        column.addWidget(heads)
        column.addWidget(marks)
        column.addStretch(1)
        return tab

    def _text_tab(self) -> QWidget:
        tab = QWidget(self)
        look = QGroupBox(tr("Text appearance"), tab)
        form = QFormLayout(look)
        styles: list[tuple[str, object]] = [(s, s) for s in self._document.text_styles()]
        form.addRow(tr("Text style:"), self._choice("DIMTXSTY", styles))
        form.addRow(tr("Text color:"), self._color("DIMCLRT"))
        form.addRow(tr("Text height:"), self._number("DIMTXT"))

        place = QGroupBox(tr("Text placement"), tab)
        form = QFormLayout(place)
        vertical: list[tuple[str, object]] = [(text_above_name(n), n) for n in range(5)]
        horizontal: list[tuple[str, object]] = [(justification_name(n), n) for n in range(5)]
        form.addRow(tr("Vertical:"), self._choice("DIMTAD", vertical))
        form.addRow(tr("Horizontal:"), self._choice("DIMJUST", horizontal))
        form.addRow(tr("Offset from dim line:"), self._number("DIMGAP"))

        align = QGroupBox(tr("Text alignment"), tab)
        column = QVBoxLayout(align)
        self.alignment = QButtonGroup(align)
        # DIMTIH and DIMTOH together: horizontal, aligned, ISO standard.
        pairs = ((True, True), (False, False), (False, True))
        labels = (tr("Horizontal"), tr("Aligned with dimension line"), tr("ISO standard"))
        for index, label in enumerate(labels):
            button = QRadioButton(label, align)
            button.setObjectName(f"dimstyle_alignment_{index}")
            self.alignment.addButton(button, index)
            column.addWidget(button)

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

        layout = QVBoxLayout(tab)
        layout.addWidget(look)
        layout.addWidget(place)
        layout.addWidget(align)
        layout.addStretch(1)
        return tab

    def _fit_tab(self) -> QWidget:
        tab = QWidget(self)
        options = QGroupBox(tr("Fit options"), tab)
        column = QVBoxLayout(options)
        column.addWidget(
            QLabel(
                tr(
                    "If there isn't enough room to place both text and arrows inside "
                    "extension lines, the first thing to move outside is:"
                ),
                options,
            )
        )
        column.itemAt(0).widget().setWordWrap(True)  # type: ignore[union-attr]
        fits: list[tuple[str, object]] = [
            (tr("Either text or arrows (best fit)"), 3),
            (tr("Arrows"), 1),
            (tr("Text"), 2),
            (tr("Both text and arrows"), 0),
        ]
        column.addWidget(self._radios("DIMATFIT", fits))
        column.addWidget(self._check("DIMTIX", tr("Always keep text between ext lines")))

        placement = QGroupBox(tr("Text placement"), tab)
        column = QVBoxLayout(placement)
        column.addWidget(
            QLabel(tr("When text is not in the default position, place it:"), placement)
        )
        moves: list[tuple[str, object]] = [
            (tr("Beside the dimension line"), 0),
            (tr("Over dimension line, with leader"), 1),
            (tr("Over dimension line, without leader"), 2),
        ]
        column.addWidget(self._radios("DIMTMOVE", moves))

        scale = QGroupBox(tr("Scale for dimension features"), tab)
        form = QFormLayout(scale)
        form.addRow(tr("Use overall scale of:"), self._number("DIMSCALE"))

        tuning = QGroupBox(tr("Fine tuning"), tab)
        column = QVBoxLayout(tuning)
        column.addWidget(self._check("DIMTOFL", tr("Draw dim line between ext lines")))

        layout = QVBoxLayout(tab)
        for box in (options, placement, scale, tuning):
            layout.addWidget(box)
        layout.addStretch(1)
        return tab

    def _units_tab(self) -> QWidget:
        tab = QWidget(self)
        linear = QGroupBox(tr("Linear dimensions"), tab)
        form = QFormLayout(linear)
        formats: list[tuple[str, object]] = [(unit_format_name(n), n) for n in range(1, 7)]
        form.addRow(tr("Unit format:"), self._choice("DIMLUNIT", formats))
        precisions: list[tuple[str, object]] = [(precision_text(n), n) for n in range(9)]
        form.addRow(tr("Precision:"), self._choice("DIMDEC", list(precisions)))
        separators: list[tuple[str, object]] = [
            (tr("'.' (Period)"), "."),
            (tr("',' (Comma)"), ","),
            (tr("' ' (Space)"), " "),
        ]
        form.addRow(tr("Decimal separator:"), self._choice("DIMDSEP", separators))
        form.addRow(tr("Round off:"), self._number("DIMRND"))
        post = QLineEdit(linear)
        post.setObjectName("dimstyle_DIMPOST")
        post.setToolTip(tr("The measurement is written where <> stands: <> mm"))

        def show_post() -> None:
            post.setText(str(self._values["DIMPOST"]))

        post.textEdited.connect(lambda text: self._put("DIMPOST", text))
        self._shows.append(show_post)
        form.addRow(tr("Prefix and suffix:"), post)
        form.addRow(tr("Scale factor:"), self._number("DIMLFAC"))
        zeros = QHBoxLayout()
        zeros.addWidget(self._check("DIMZIN", tr("Leading"), LEADING))
        zeros.addWidget(self._check("DIMZIN", tr("Trailing"), TRAILING))
        form.addRow(tr("Zero suppression:"), zeros)

        angular = QGroupBox(tr("Angular dimensions"), tab)
        form = QFormLayout(angular)
        angles: list[tuple[str, object]] = [(angle_format_name(n), n) for n in range(4)]
        form.addRow(tr("Units format:"), self._choice("DIMAUNIT", angles))
        form.addRow(tr("Precision:"), self._choice("DIMADEC", list(precisions)))

        layout = QVBoxLayout(tab)
        layout.addWidget(linear)
        layout.addWidget(angular)
        layout.addStretch(1)
        return tab
