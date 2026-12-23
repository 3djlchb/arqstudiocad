"""The application's style: Fusion, and every dropdown a `Dropdown`, which
opens as a list of at most its visible rows and a scroll bar on its right
(ADR 0060 D4).

Fusion opens a dropdown that cannot be typed in as a "popup" laid over the
control. Qt sizes that popup to all its rows and ignores
``QComboBox.maxVisibleItems``: a drawing with 31 layers opened a layer list
31 rows tall. Here every dropdown opens below its control, as AutoCAD's,
``maxVisibleItems`` rows tall (10 unless a list says otherwise). Widgets
with a style sheet of their own (the ribbon, the palettes) draw through
this style too, so the rule holds for them.

Qt widens only the overlaid popup to its longest row; a list opened below
its control kept the control's width and cut a longer row short (a color
name on Windows). Here the list is as wide as its longest row, never
narrower than its control.

Only the dropdowns get `DropdownStyle`: as the application's style, Qt
asked its Python `styleHint` thousands of times for every widget, which
cost start-up about 80 ms on the reference machine (2026-12-15)."""

from PySide6.QtCore import QRect
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QProxyStyle,
    QStyle,
    QStyleFactory,
    QStyleHintReturn,
    QStyleOption,
    QStyleOptionComplex,
    QWidget,
)

#: The rows a dropdown shows when it opens; the rest scroll (ADR 0060 D4).
DROPDOWN_ROWS = 10


class DropdownStyle(QProxyStyle):
    """Fusion, a dropdown opening as a list of its visible rows."""

    def name(self) -> str:
        """Fusion's: what the style is, for whoever asks its name."""
        return self.baseStyle().name()

    def styleHint(  # noqa: N802 (Qt API)
        self,
        hint: QStyle.StyleHint,
        option: QStyleOption | None = None,
        widget: QWidget | None = None,
        returnData: QStyleHintReturn | None = None,  # noqa: N803 (Qt API)
    ) -> int:
        if hint == QStyle.StyleHint.SH_ComboBox_Popup:
            return 0
        return super().styleHint(hint, option, widget, returnData)

    def subControlRect(  # noqa: N802 (Qt API)
        self,
        control: QStyle.ComplexControl,
        option: QStyleOptionComplex,
        sub: QStyle.SubControl,
        widget: QWidget | None = None,
    ) -> QRect:
        # Qt takes no widget here; PySide6's stub asks for one.
        rect = super().subControlRect(control, option, sub, widget)  # type: ignore[arg-type]
        if (
            control == QStyle.ComplexControl.CC_ComboBox
            and sub == QStyle.SubControl.SC_ComboBoxListBoxPopup
            and isinstance(widget, QComboBox)
        ):
            rect.setWidth(max(rect.width(), popup_width(widget)))
        return rect


def popup_width(box: QComboBox) -> int:
    """The width ``box``'s list needs to show its longest row whole: the
    row, the scroll bar when the list scrolls, the frames of the list and of
    the window around it."""
    view = box.view()
    width = view.sizeHintForColumn(box.modelColumn()) + 2 * view.frameWidth()
    container = view.parentWidget()
    if isinstance(container, QFrame):
        width += 2 * container.frameWidth()
    if box.count() > box.maxVisibleItems():
        # The bar's own width, as the list lays it out: the style asked
        # without the bar's font can say another (on macOS).
        width += view.verticalScrollBar().sizeHint().width()
    return width


def install_style(app: QApplication) -> None:
    """Gives ``app`` the application's style, Fusion: every widget polished
    again."""
    app.setStyle(QStyleFactory.create("Fusion"))


_dropdown_style: DropdownStyle | None = None


def dropdown_style() -> DropdownStyle:
    """The one style every dropdown shares, made once it is first asked."""
    global _dropdown_style
    if _dropdown_style is None:
        _dropdown_style = DropdownStyle(QStyleFactory.create("Fusion"))
    return _dropdown_style


class Dropdown(QComboBox):
    """Every dropdown of the application: a QComboBox that opens as a list
    of at most ``maxVisibleItems`` rows, as wide as its longest row. A
    style sheet over it still draws it, through its style."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyle(dropdown_style())
