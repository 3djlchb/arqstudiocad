"""The status bar's annotation scale (ADR 0073 D4, D5, D7): the model's current
one with its list, the switch that shows all the annotations or only those
with it, and the one that gives them all a scale when it is chosen. On a sheet
each viewport has its own, and they are hidden."""

from collections.abc import Callable
from typing import Literal

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

from arqstudiocad.annotation_scales import change_annotations
from arqstudiocad.core import CadDocument
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import tr
from arqstudiocad.missing_scales import auto_scale_text, choose_current_scale
from arqstudiocad.session import Session
from arqstudiocad.ui.command_icons import drafting_icon
from arqstudiocad.ui.drafting_bar import show_icon
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.help_popup import Side, explain
from arqstudiocad.ui.panel_style import toggle_focus_style
from arqstudiocad.ui.popup import popup
from arqstudiocad.ui.scale_menu import add_scale_commands, add_scales
from arqstudiocad.ui.theme import Theme


class AnnotationScaleButton(QWidget):
    """The current scale of the active drawing, by its name, and its list on
    a click; beside it, the switches. Hidden without a drawing, on a sheet and
    in the block editor."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("annotation_scale_button")
        self._session = session
        #: Runs a command, by its name.
        self.run: Callable[[str], None] = lambda name: None
        #: Whether no command runs, whose drawing it is.
        self.idle: Callable[[], bool] = lambda: True
        #: Asks what a unit of the model is (``UiServices.ask_scale_unit``).
        self.ask_unit: Callable[[CadDocument], int | Literal["units"] | None] = lambda document: (
            None
        )
        self.scale = QToolButton()
        self.scale.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.scale.setAutoRaise(True)
        self.scale.clicked.connect(lambda _on=False: self.open_scales())
        explain(self.scale, "status:ANNOSCALE", Side.ABOVE)
        #: All the annotations, or only those with the scale.
        self.all_action = QAction(self)
        self.all_action.setCheckable(True)
        self.all_action.triggered.connect(self.show_all)
        self.all_button = QToolButton()
        self.all_button.setDefaultAction(self.all_action)
        self.all_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.all_button.setStyleSheet(toggle_focus_style())
        explain(self.all_button, "status:ANNOALL", Side.ABOVE)
        #: Whether a scale chosen is given to all of them.
        self.auto_action = QAction(self)
        self.auto_action.setCheckable(True)
        self.auto_action.triggered.connect(self.turn_auto)
        self.auto_button = QToolButton()
        self.auto_button.setDefaultAction(self.auto_action)
        self.auto_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.auto_button.setStyleSheet(toggle_focus_style())
        explain(self.auto_button, "status:ANNOAUTO", Side.ABOVE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.scale)
        layout.addWidget(self.all_button)
        layout.addWidget(self.auto_button)
        #: The list opened last.
        self.menu: QMenu | None = None
        for signal in (
            events.active_document_changed,
            events.annotations_changed,
            events.auto_scale_changed,
            events.document_changed,
            events.document_closed,
            events.viewports_changed,
        ):
            signal.connect(lambda _event: self.show_active())
        self.retranslate()

    def retranslate(self) -> None:
        self.all_action.setText(tr("ALL"))
        self.all_action.setToolTip(tr("Show All Annotations (ANNOALLVISIBLE)"))
        self.auto_action.setText(tr("AUTO"))
        self.auto_action.setToolTip(tr("Add Scales Automatically (ANNOAUTOSCALE)"))
        self.scale.setAccessibleName(tr("Annotation Scale"))
        self.show_active()

    def set_theme(self, theme: Theme) -> None:
        show_icon(self.all_action, self.all_button, drafting_icon("ANNOALL", theme))
        show_icon(self.auto_action, self.auto_button, drafting_icon("ANNOAUTO", theme))

    @property
    def document(self) -> CadDocument | None:
        """The drawing whose scale it shows: the active one, while its Model
        tab is in front."""
        document = self._session.active
        if document is None or not document.is_open or document.front_layout is not None:
            return None
        return None if self._session.block_editor_of(document) is not None else document

    def show_active(self) -> None:
        document = self.document
        if document is not None:
            annotations = document.annotations
            self.scale.setText(annotations.current.name)
            self.all_action.setChecked(annotations.all_visible)
        self.auto_action.setChecked(self._session.auto_scale.on)
        self.setVisible(document is not None)

    # Its list

    def scales_menu(self, parent: QWidget) -> QMenu:
        """The drawing's scales, the current one checked and those its
        annotations have in bold; any other, typed; whether linetypes go by
        it; the list and the units."""
        menu = QMenu(parent)
        menu.setTitle(tr("Annotation Scale"))
        document = self.document
        if document is None:
            return menu
        annotations = document.annotations
        used = [scale.reduction for scale in document.scale_list().scales if scale.annotations]
        add_scales(menu, document, annotations.current.reduction, used, self.choose)
        add_scale_commands(menu, "CANNOSCALE", self._run)
        menu.addSeparator()
        action = menu.addAction(tr("Linetypes at This Scale"))
        action.setObjectName("scale:linetypes")
        action.setCheckable(True)
        action.setChecked(annotations.scales_linetypes)
        action.triggered.connect(self.scale_linetypes)
        return menu

    def open_scales(self) -> None:
        """The list, over the button."""
        self.menu = self.scales_menu(self)
        corner = self.scale.mapToGlobal(QPoint(0, 0))
        popup(self.menu, corner - QPoint(0, self.menu.sizeHint().height()))

    # What it does

    def choose(self, reduction: float) -> None:
        """Makes 1:``reduction`` the current scale; asks first what the
        model's unit is, when nobody has said."""
        document = self.document
        if document is None or not self.idle():
            return
        if document.model_unit is None:
            unit = self.ask_unit(document)
            if unit == "units":
                self.run("UNITS")
            if not isinstance(unit, int):
                return
            self._session.report(document, document.set_scale_unit(unit))
        name = document.scale_name(reduction)
        said = choose_current_scale(self._session, document, name)
        if said is not None:
            self._say(said)

    def show_all(self, on: bool) -> None:
        """Shows all the annotations, those without the scale dimmed, or
        only those with it."""
        document = self.document
        if document is None or not self.idle():
            self.show_active()
            return
        change_annotations(self._session, document, lambda a: a.set_all_visible(on))
        self._say(
            tr("All the annotations show, dimmed those without the scale.")
            if on
            else tr("Only the annotations with the scale show.")
        )

    def turn_auto(self, on: bool) -> None:
        """Has a scale chosen given to all the annotations, or not."""
        self._session.auto_scale.set_on(on)
        self._say(auto_scale_text(on))

    def scale_linetypes(self, on: bool) -> None:
        """Has the model's linetypes drawn for the scale, or as they are."""
        document = self.document
        if document is not None and self.idle():
            change_annotations(self._session, document, lambda a: a.set_scales_linetypes(on))

    def _run(self, command: str) -> None:
        if self.idle():
            self.run(command)

    def _say(self, text: str) -> None:
        self._session.bus.publish(CommandMessage(text))
