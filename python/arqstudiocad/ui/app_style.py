"""The application's style: Fusion, with every dropdown opening as a list
of at most its visible rows and a scroll bar on its right (ADR 0060 D4).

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
narrower than its control."""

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


class AppStyle(QProxyStyle):
    """Fusion, its dropdowns opening as lists of their visible rows."""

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
        if widget is None:
            return super().subControlRect(control, option, sub)
        rect = super().subControlRect(control, option, sub, widget)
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
        width += view.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, view)
    return width


def install_style(app: QApplication) -> None:
    """Gives ``app`` the application's style, as ``setStyle("Fusion")``
    did: every widget polished again."""
    app.setStyle(AppStyle(QStyleFactory.create("Fusion")))
