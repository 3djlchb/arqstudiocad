"""The scales of the selected annotations (OBJECTSCALE, ADR 0073 D6), as the
approved mockup has them: the drawing's list, checked those all have, with a
dash those only some have, which stay so while they are not touched."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, CadObjectScales
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import same_scale
from arqstudiocad.object_scales import Has, ObjectScalesEdit
from arqstudiocad.scale_lists import exact_number
from arqstudiocad.ui.number_format import format_number

_CHECKS = {
    Has.ALL: Qt.CheckState.Checked,
    Has.SOME: Qt.CheckState.PartiallyChecked,
    Has.NONE: Qt.CheckState.Unchecked,
}
#: The most of a text its first line shows.
_LONGEST = 40


def objects_text(document: CadDocument, held: CadObjectScales) -> str:
    """Which they are: the text and how high it is on the paper, or how
    many."""
    if len(held.annotative) != 1:
        return tr("{count} annotations selected", count=str(len(held.annotative)))
    entity = document.get_entities(held.annotative)[0]
    if entity.text is None or len(held.paper_heights) != 1:
        return tr("1 annotation selected")
    text = " ".join(entity.text.content.split())
    if len(text) > _LONGEST:
        text = f"{text[: _LONGEST - 1]}…"
    height = format_number(held.paper_heights[0])
    return tr("“{text}”, {height} high on the paper", text=text, height=height)


class _Scales(QTreeWidget):
    """The scales, each with its box: a click anywhere on one, or the space
    bar, changes it."""

    toggled = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setColumnCount(2)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.itemClicked.connect(lambda item, _column: self._toggle(item))

    def _toggle(self, item: QTreeWidgetItem) -> None:
        self.toggled.emit(self.indexOfTopLevelItem(item))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        item = self.currentItem()
        if event.key() == Qt.Key.Key_Space and item is not None:
            self._toggle(item)
            return
        super().keyPressEvent(event)


class ObjectScalesDialog(QDialog):
    """The list, and why it cannot be left so when an object would be left
    without a scale."""

    def __init__(
        self, document: CadDocument, held: CadObjectScales, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("object_scales_dialog")
        self.setWindowTitle(tr("Object Scales"))
        self.edited = ObjectScalesEdit(held)
        self.which = QLabel(objects_text(document, held))
        self.which.setTextFormat(Qt.TextFormat.PlainText)
        self.list = _Scales()
        self.list.setObjectName("object_scales_list")
        self.list.setAccessibleName(tr("Object Scales"))
        listed = document.scale_list()
        numbers = {
            s.drawing / s.paper * listed.measure: (s.paper, s.drawing) for s in listed.scales
        }
        #: What the second column says of each while they are not only some.
        self._numbers: list[str] = []
        for name, reduction, _objects in held.scales:
            pair = next((n for r, n in numbers.items() if same_scale(r, reduction)), None)
            self._numbers.append(
                "" if pair is None else f"{exact_number(pair[0])} = {exact_number(pair[1])}"
            )
            item = QTreeWidgetItem([name, ""])
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.list.addTopLevelItem(item)
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.list.toggled.connect(self.toggle)
        self.said = QLabel()
        self.said.setWordWrap(True)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.which)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.said)
        layout.addWidget(self.buttons)
        self.resize(380, 440)
        self._show()
        # Those they have, in sight: the list is long.
        at = next((n for n, has in enumerate(self.edited.now) if has is not Has.NONE), 0)
        first = self.list.topLevelItem(at)
        if first is not None:
            self.list.setCurrentItem(first)
            self.list.scrollToItem(first, QAbstractItemView.ScrollHint.PositionAtCenter)

    def toggle(self, at: int) -> None:
        """Gives all of them the scale ``at``, or takes it from them."""
        self.edited.toggle(at)
        self._show()

    def _show(self) -> None:
        for at, (_name, _reduction, objects) in enumerate(self.edited.held.scales):
            item, has = self.list.topLevelItem(at), self.edited.now[at]
            if item is not None:
                item.setCheckState(0, _CHECKS[has])
                some = has is Has.SOME
                item.setText(
                    1, tr("with it: {count}", count=str(objects)) if some else self._numbers[at]
                )
        complete = self.edited.complete
        self.said.setText(
            tr("Checked: all have it. With a dash: only some, and it stays so if not touched.")
            if complete
            else tr("At least one scale is needed.")
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(complete)


def edit_object_scales(
    document: CadDocument, held: CadObjectScales, parent: QWidget | None = None
) -> ObjectScalesEdit | None:
    """The scales as they were left; None if it was cancelled."""
    dialog = ObjectScalesDialog(document, held, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    return dialog.edited if accepted else None
