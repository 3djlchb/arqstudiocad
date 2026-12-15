"""The application's style: Fusion, with every dropdown opening as a list
of at most its visible rows and a scroll bar on its right (ADR 0060 D4).

Fusion opens a dropdown that cannot be typed in as a "popup" laid over the
control. Qt sizes that popup to all its rows and ignores
``QComboBox.maxVisibleItems``: a drawing with 31 layers opened a layer list
31 rows tall. Here every dropdown opens below its control, as AutoCAD's,
``maxVisibleItems`` rows tall (10 unless a list says otherwise). Widgets
with a style sheet of their own (the ribbon, the palettes) draw through
this style too, so the rule holds for them."""

from PySide6.QtWidgets import (
    QApplication,
    QProxyStyle,
    QStyle,
    QStyleFactory,
    QStyleHintReturn,
    QStyleOption,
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


def install_style(app: QApplication) -> None:
    """Gives ``app`` the application's style, as ``setStyle("Fusion")``
    did: every widget polished again."""
    app.setStyle(AppStyle(QStyleFactory.create("Fusion")))
