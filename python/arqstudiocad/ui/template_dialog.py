"""The window of a drawing's layouts to bring to another (ADR 0072 D6): each
with its picture, its name and its paper."""

from collections.abc import Mapping

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QListView,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import Picture, page_text


class TemplateDialog(QDialog):
    """The layouts of ``source``; several may be chosen."""

    def __init__(
        self, source: CadDocument, pictures: Mapping[int, Picture], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("layout_template")
        self.setWindowTitle(tr("Layout from Template: {name}", name=source.name))
        #: Whether another drawing is wanted instead.
        self.another = False
        self.list = QListWidget(self)
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setSpacing(8)
        self.list.setWordWrap(True)
        self.list.setAccessibleName(tr("Layouts"))
        for layout in source.layouts:
            size = layout.paper_size
            page = tr("without a paper") if size is None else page_text(size)
            item = QListWidgetItem(f"{layout.name}\n{page}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            item.setData(Qt.ItemDataRole.UserRole, layout.id)
            picture = pictures.get(layout.id)
            if picture is not None:
                width, height, pixels = picture
                form = QImage.Format.Format_RGBA8888_Premultiplied
                image = QImage(pixels, width, height, 4 * width, form).copy()
                item.setIcon(QIcon(QPixmap.fromImage(image)))
                self.list.setIconSize(QSize(width, height))
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.list.itemSelectionChanged.connect(self._refresh)
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.create_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.create_button.setText(tr("Create"))
        self.other_button = buttons.addButton(
            tr("Another Drawing…"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.other_button.clicked.connect(self._other)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        rows = QVBoxLayout(self)
        rows.addWidget(self.list, 1)
        rows.addWidget(buttons)
        self.resize(780, 520)
        self._refresh()

    def _refresh(self) -> None:
        self.create_button.setEnabled(bool(self.list.selectedItems()))

    def _other(self) -> None:
        self.another = True
        self.accept()

    @property
    def chosen(self) -> list[int]:
        """Those chosen, in the order of their tabs; none for another
        drawing."""
        if self.another:
            return []
        items = [self.list.item(row) for row in range(self.list.count())]
        return [item.data(Qt.ItemDataRole.UserRole) for item in items if item.isSelected()]


def choose_layouts(
    source: CadDocument, pictures: Mapping[int, Picture], parent: QWidget | None = None
) -> list[int] | None:
    """The layouts chosen; none for another drawing; None if cancelled."""
    dialog = TemplateDialog(source, pictures, parent)
    return dialog.chosen if dialog.exec() == QDialog.DialogCode.Accepted else None
