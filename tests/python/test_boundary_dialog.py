"""The Boundary Creation dialog (ADR 0066 D5, delivery 5b): AutoCAD's
fields, Pick Points and Select Objects (as HATCH's), the boundary set with
New, boundary retention always on, and why it closed."""

import pytest
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QWidget
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.commands import BoundaryState
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import boundary_dialog
from arqstudiocad.ui.boundary_dialog import BoundaryDialog, create_boundary
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.qt_services import QtUiServices


def opened(qtbot: QtBot, state: BoundaryState) -> BoundaryDialog:
    dialog = BoundaryDialog(state)
    qtbot.addWidget(dialog)
    return dialog


def test_it_opens_with_autocad_s_fields_filled_from_the_state(qtbot: QtBot) -> None:
    dialog = opened(qtbot, BoundaryState())
    assert dialog.windowTitle() == "Boundary Creation"
    assert (dialog.pick_points.text(), dialog.select_objects.text()) == (
        "Pick Points",
        "Select Objects",
    )
    assert not dialog.pick_points.icon().isNull() and not dialog.select_objects.icon().isNull()
    assert not dialog.new_set.icon().isNull()
    dialog.show()
    assert dialog.pick_points.width() == dialog.select_objects.width(), "one column"
    assert dialog.islands.isChecked()
    assert dialog.retain.isChecked() and not dialog.retain.isEnabled(), "always on, greyed"
    assert [dialog.object_type.itemText(k) for k in range(2)] == ["Polyline", "Region"]
    assert dialog.object_type.currentText() == "Polyline"
    assert dialog.boundary_set.count() == 1, "no existing set to offer"
    assert dialog.boundary_set.currentText() == "Current viewport"
    assert dialog.state() == BoundaryState()
    dialog.object_type.setCurrentIndex(1)
    assert dialog.state() == BoundaryState(regions=True)


def test_the_existing_set_is_offered_once_there_is_one(qtbot: QtBot) -> None:
    dialog = opened(qtbot, BoundaryState(islands=False, regions=True, existing=True, has_set=True))
    assert not dialog.islands.isChecked()
    assert dialog.object_type.currentText() == "Region"
    assert [dialog.boundary_set.itemText(k) for k in range(2)] == [
        "Current viewport",
        "Existing set",
    ]
    assert dialog.boundary_set.currentText() == "Existing set"
    dialog.boundary_set.setCurrentIndex(0)
    dialog.islands.setChecked(True)
    dialog.object_type.setCurrentIndex(0)
    assert dialog.state() == BoundaryState(has_set=True)


@pytest.mark.parametrize(
    "button, action",
    [("pick_points", "pick_points"), ("select_objects", "select_objects"), ("new_set", "new_set")],
)
def test_each_button_closes_it_for_its_action(qtbot: QtBot, button: str, action: str) -> None:
    dialog = opened(qtbot, BoundaryState())
    getattr(dialog, button).click()
    assert dialog.result() == QDialog.DialogCode.Accepted.value
    assert dialog.action == action


def test_ok_and_cancel(qtbot: QtBot) -> None:
    dialog = opened(qtbot, BoundaryState())
    dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).click()
    assert (dialog.result(), dialog.action) == (QDialog.DialogCode.Accepted.value, "ok")
    dialog = opened(qtbot, BoundaryState())
    dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel).click()
    assert dialog.result() == QDialog.DialogCode.Rejected.value


def test_create_boundary_gives_the_action_and_state_or_none(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def pick(self: BoundaryDialog) -> int:
        self.islands.setChecked(False)
        self.action = "pick_points"
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(BoundaryDialog, "exec", pick)
    assert create_boundary(BoundaryState()) == ("pick_points", BoundaryState(islands=False))
    monkeypatch.setattr(BoundaryDialog, "exec", lambda self: QDialog.DialogCode.Rejected.value)
    assert create_boundary(BoundaryState()) is None


def test_the_window_s_services_show_it_in_the_window_s_theme(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    window.theme = "light"
    seen: list[tuple[BoundaryState, str, QWidget | None]] = []

    def shown(state: BoundaryState, theme: str, parent: QWidget | None) -> None:
        seen.append((state, theme, parent))

    monkeypatch.setattr(boundary_dialog, "create_boundary", shown)
    QtUiServices(window).create_boundary(BoundaryState(islands=False))
    assert seen == [(BoundaryState(islands=False), "light", window)]
    QtUiServices(QWidget()).create_boundary(BoundaryState())
    assert seen[-1][1] == "dark", "a parent without a theme: the first"


def test_it_speaks_spanish(qtbot: QtBot) -> None:
    set_language("es")
    try:
        dialog = opened(qtbot, BoundaryState(has_set=True))
        assert dialog.windowTitle() == "Crear contorno"
        assert (dialog.pick_points.text(), dialog.select_objects.text()) == (
            "Designar puntos",
            "Seleccionar objetos",
        )
        assert dialog.retain.text() == "Conservar contornos"
        assert dialog.boundary_set.itemText(1) == "Conjunto existente"
    finally:
        set_language("en")
