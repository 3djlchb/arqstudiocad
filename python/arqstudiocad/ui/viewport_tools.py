"""What the interface does to the viewports of a layout (ADR 0072 D4, D5): the
scale, the lock, what shows and Maximize of the one entered or of those
selected, in the Layout tab of the ribbon, the status bar, their menu and
Properties."""

from collections.abc import Callable, Mapping
from functools import partial
from typing import Literal

from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLineEdit, QMenu, QToolButton, QWidget

from arqstudiocad.annotation_scales import other_scale
from arqstudiocad.core import CadDocument, CadError, CadLayoutViewport
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import (
    chosen_viewports,
    nearest_scale,
    scale_text,
    set_scale,
)
from arqstudiocad.missing_scales import (
    MissingScales,
    give_missing,
    missing_scales,
    viewports_scaled,
)
from arqstudiocad.session import Session
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.command_help import set_help_key
from arqstudiocad.ui.command_icons import viewport_icon
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.help_popup import Side, explain
from arqstudiocad.ui.scale_menu import add_scale_commands, add_scales
from arqstudiocad.ui.theme import Theme
from arqstudiocad.workspaces import VIEWPORT_SCALE


def tool_labels() -> dict[str, str]:
    """The tools' names, by key."""
    return {
        "viewport:content": tr("Show Content"),
        "viewport:lock": tr("Lock View"),
        "viewport:maximize": tr("Maximize"),
    }


class ViewportTools(QObject):
    """The tools, each an action (``actions``, by its key), as the viewports
    they act on are; what else shows them hears :attr:`refreshed`."""

    refreshed = Signal()

    def __init__(self, session: Session, events: QtEventBridge, parent: QWidget) -> None:
        super().__init__(parent)
        self._session = session
        self._theme: Theme = "dark"
        #: The viewports acted on, of the layout in front.
        self.chosen: list[CadLayoutViewport] = []
        #: Runs a command, by its name.
        self.run: Callable[[str], None] = lambda name: None
        #: Whether no command runs, whose viewports they are.
        self.idle: Callable[[], bool] = lambda: True
        #: Whether a viewport takes the whole view.
        self.maximized: Callable[[], bool] = lambda: False
        #: Asks what a unit of the model is (``UiServices.ask_scale_unit``).
        self.ask_unit: Callable[[CadDocument], int | Literal["units"] | None] = lambda document: (
            None
        )
        self.actions: dict[str, QAction] = {key: QAction(self) for key in tool_labels()}
        for key, action in self.actions.items():
            action.setObjectName(f"action_{key.replace(':', '_')}")
            set_help_key(action, key)
        for key in ("viewport:content", "viewport:lock"):
            self.actions[key].setCheckable(True)
        # Their "checked" is dropped: they show how the viewports are.
        self.actions["viewport:content"].triggered.connect(lambda _on=False: self.turn_content())
        self.actions["viewport:lock"].triggered.connect(lambda _on=False: self.turn_lock())
        self.actions["viewport:maximize"].triggered.connect(lambda _on=False: self.turn_whole())
        for signal in (
            events.active_document_changed,
            events.viewports_changed,
            events.document_changed,
            events.selection_changed,
            events.document_closed,
        ):
            signal.connect(lambda _event: self.refresh())
        self.retranslate()

    @property
    def document(self) -> CadDocument | None:
        """The active drawing, open."""
        document = self._session.active
        return document if document is not None and document.is_open else None

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._show_icons()

    def _show_icons(self) -> None:
        locked = self.locked
        whole = self.maximized()
        names = {
            "viewport:content": "viewport:content",
            "viewport:lock": "viewport:lock" if locked else "viewport:unlock",
            "viewport:maximize": "viewport:restore" if whole else "viewport:maximize",
        }
        for key, name in names.items():
            self.actions[key].setIcon(viewport_icon(name, self._theme))

    def retranslate(self) -> None:
        for key, label in tool_labels().items():
            self.actions[key].setText(label)
        self.refresh()

    # What they act on

    @property
    def locked(self) -> bool:
        """Whether all of them are locked."""
        return bool(self.chosen) and all(viewport.locked for viewport in self.chosen)

    @property
    def shown(self) -> bool:
        """Whether all of them show what they have."""
        return bool(self.chosen) and all(viewport.on for viewport in self.chosen)

    @property
    def scale(self) -> str:
        """The scale all have; that they vary; empty for none."""
        document = self.document
        if document is None or not self.chosen:
            return ""
        texts = {scale_text(document, viewport) for viewport in self.chosen}
        return texts.pop() if len(texts) == 1 else tr("*Varies*")

    @property
    def annotations(self) -> str:
        """The scale of the annotations they show, when it is not theirs
        (ADR 0073 D3); that they vary; empty when each shows its own."""
        document = self.document
        if document is None:
            return ""
        others = {other_scale(document, viewport) for viewport in self.chosen}
        if len(others) == 1:
            return others.pop() or ""
        return tr("*Varies*") if others else ""

    def refresh(self) -> None:
        document = self.document
        self.chosen = [] if document is None else chosen_viewports(self._session, document)
        some = bool(self.chosen)
        self.actions["viewport:content"].setChecked(self.shown)
        self.actions["viewport:lock"].setChecked(self.locked)
        self.actions["viewport:lock"].setText(tr("Unlock View") if self.locked else tr("Lock View"))
        self.actions["viewport:maximize"].setText(
            tr("Restore Viewport") if self.maximized() else tr("Maximize")
        )
        for key in ("viewport:content", "viewport:lock"):
            self.actions[key].setEnabled(some)
        self.actions["viewport:maximize"].setEnabled(len(self.chosen) == 1)
        self._show_icons()
        self.refreshed.emit()

    # What they do

    def _edit(self, said: str, on: bool | None = None, locked: bool | None = None) -> None:
        document = self.document
        if document is None or not self.chosen or not self.idle():
            self.refresh()
            return
        ids = [viewport.id for viewport in self.chosen]
        if self._done(
            lambda: self._session.edit(
                document, lambda d: d.change_viewports(ids, on=on, locked=locked)
            )
        ):
            self._say(said)

    def _done(self, edit: Callable[[], object]) -> bool:
        try:
            edit()
        except CadError as error:
            self._say(tr("Error: {message}", message=str(error)))
            self.refresh()
            return False
        return True

    def _say(self, text: str) -> None:
        self._session.bus.publish(CommandMessage(text))

    def turn_lock(self) -> None:
        """Locks what they show, or unlocks it."""
        if self.locked:
            self._edit(tr("View unlocked: the wheel changes the scale."), locked=False)
        else:
            self._edit(tr("View locked: the wheel zooms the sheet."), locked=True)

    def turn_content(self) -> None:
        """Shows what they have, or hides it."""
        if self.shown:
            self._edit(tr("Content hidden; the viewport is still there."), on=False)
        else:
            self._edit(tr("The viewport shows the model again."), on=True)

    def turn_whole(self) -> None:
        """Maximizes the one chosen, or restores it."""
        if self.idle():
            self.run("VPMIN" if self.maximized() else "VPMAX")

    def scale_to(self, reduction: float) -> None:
        """Has them at 1:``reduction``, locked; asks first what the model's
        unit is, when nobody has said."""
        document = self.document
        if document is None or not self.chosen or not self.idle():
            self.refresh()
            return
        ids = [viewport.id for viewport in self.chosen]
        unit: int | Literal["units"] | None = None
        if document.model_unit is None:
            unit = self.ask_unit(document)
            if unit == "units":
                self.run("UNITS")
            if not isinstance(unit, int):
                self.refresh()
                return

        missing = ""

        def edit() -> None:
            nonlocal missing
            document.begin_group("VPSCALE")
            try:
                if isinstance(unit, int):
                    self._session.report(document, document.set_scale_unit(unit))
                set_scale(self._session, document, ids, reduction)
                missing = viewports_scaled(self._session, document, ids)
            finally:
                document.end_group()

        if self._done(edit):
            name = document.scale_name(reduction)
            self._say(tr("Scale {scale}; the view is locked.", scale=name))
            if missing:
                self._say(missing)

    def scale_typed(self, text: str) -> None:
        """The same with a scale typed: ``1:75``, ``75`` or ``0.02``."""
        document = self.document
        reduction = None if document is None else document.parse_scale(text)
        if reduction is None:
            self._say(tr("{text} is not a scale.", text=text))
            self.refresh()
        else:
            self.scale_to(reduction)

    def scale_menu(self, parent: QWidget) -> QMenu:
        """The scales in use, theirs checked and those of the sheet's other
        viewports in bold; one near theirs that shows as much, when theirs
        is none of them; and any other, typed."""
        menu = QMenu(parent)
        menu.setTitle(tr("Scale"))
        document = self.document
        if document is None or not self.chosen:
            return menu
        now = self.chosen[0].reduction
        layout = document.front_layout
        others = [] if layout is None else document.layout_viewports(layout)
        used = [viewport.reduction for viewport in others]
        if self.annotations:
            note = menu.addAction(tr("Annotations at {scale}", scale=self.annotations))
            note.setObjectName("scale:annotations")
            note.setEnabled(False)
            menu.addSeparator()
        nearest = nearest_scale(document, now)
        if nearest is not None and now is not None:
            name, reduction = nearest
            action = menu.addAction(
                tr("From {now} to {scale}", now=document.scale_name(now), scale=name)
            )
            action.setObjectName("scale:nearest")
            action.triggered.connect(partial(self._chosen_scale, reduction))
            menu.addSeparator()
        add_scales(menu, document, now, used, self.scale_to)
        add_scale_commands(menu, "VPSCALE", self._run)
        return menu

    def _chosen_scale(self, reduction: float, _on: bool = False) -> None:
        self.scale_to(reduction)

    @property
    def nearest(self) -> tuple[str, float] | None:
        """The scale in use nearest to that of the one chosen that shows as
        much, when a zoom left it at none (ADR 0073 D3)."""
        document = self.document
        if document is None or len(self.chosen) != 1 or self.chosen[0].locked:
            return None
        return nearest_scale(document, self.chosen[0].reduction)

    def add_missing_scales(self, menu: QMenu) -> None:
        """What gives the annotations they leave out their scale, and how
        many those are (ADR 0073 D4); nothing when they leave out none."""
        document = self.document
        if document is None or not document.annotations.exist:
            return
        missing = missing_scales(document, [viewport.id for viewport in self.chosen])
        if missing is None or not missing.lacking or not missing.listed:
            return
        action = menu.addAction(
            tr(
                "Add {scale} to Those That Lack It ({count})",
                scale=missing.scale,
                count=str(len(missing.lacking)),
            )
        )
        action.setObjectName("scale:missing")
        action.triggered.connect(lambda _on=False: self.give_missing(missing))

    def give_missing(self, missing: MissingScales) -> None:
        """Gives them the scale: one undo step."""
        document = self.document
        if document is None or not self.idle():
            return
        said = ""

        def give() -> None:
            nonlocal said
            said = give_missing(self._session, document, missing, missing.lacking)

        if self._done(give):
            self._say(said)

    def _run(self, command: str) -> None:
        if self.idle():
            self.run(command)


class ScaleControl(Dropdown):
    """The scale of the viewports chosen, in the ribbon: one in use, or
    typed."""

    def __init__(self, tools: ViewportTools, parent: QWidget | None = None) -> None:
        super().__init__("ribbon.viewport_scale", parent)
        self.setObjectName("ribbon_viewport_scale")
        self._tools = tools
        self._filling = False
        self.setEditable(True)
        #: Where a scale is typed.
        self.field = QLineEdit(self)
        self.setLineEdit(self.field)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        # Qt takes None (no completer); the PySide6 stubs do not say so.
        self.setCompleter(None)  # type: ignore[arg-type]
        self.field.editingFinished.connect(self._typed)
        self.activated.connect(self._on_activated)
        tools.refreshed.connect(self.refresh)
        self.retranslate()

    def retranslate(self) -> None:
        self.setAccessibleName(tr("Viewport scale"))
        self.setToolTip(tr("Viewport scale"))
        self.field.setPlaceholderText(tr("Scale"))
        self.refresh()

    def refresh(self) -> None:
        if self.field.hasFocus() and self.field.isModified():
            return  # being typed: an unrelated change keeps it
        document, shown = self._tools.document, self._tools.scale
        self._filling = True
        try:
            self.clear()
            if document is not None and shown:
                for name, reduction in document.usual_scales():
                    self.addItem(name, reduction)
                self.setCurrentIndex(self.findText(shown))
            self.setEditText(shown)
            self.field.setModified(False)
        finally:
            self._filling = False
        self.setEnabled(bool(shown))

    def _on_activated(self, index: int) -> None:
        reduction = self.itemData(index)
        if not self._filling and isinstance(reduction, float):
            self.field.setModified(False)
            self._tools.scale_to(reduction)

    def _typed(self) -> None:
        if not self.field.isModified():
            return
        self.field.setModified(False)
        text = self.currentText().strip()
        if text and text != self._tools.scale:
            self._tools.scale_typed(text)
        self.refresh()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        # Enter was heard by the field; Esc gives the scale back.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and self.field.isModified():
            self.field.setModified(False)
            self.refresh()
            event.accept()
            return
        super().keyPressEvent(event)


def viewport_controls(tools: ViewportTools) -> Mapping[str, Callable[[], QWidget]]:
    """What builds the controls of the ribbon's Layout tab."""
    return {VIEWPORT_SCALE: lambda: ScaleControl(tools)}


class ViewportSwitch(QWidget):
    """The status bar's lock and scale of the viewports chosen, seen only
    while there are some (ADR 0072 D4, D5)."""

    def __init__(self, tools: ViewportTools, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("viewport_switch")
        self._tools = tools
        self.lock, self.scale = QToolButton(), QToolButton()
        #: Takes the nearest scale in use, after a zoom.
        self.nearest = QToolButton()
        for button in (self.lock, self.scale, self.nearest):
            button.setAutoRaise(True)
        self.lock.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.scale.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.lock.clicked.connect(lambda _on=False: tools.turn_lock())
        self.scale.clicked.connect(lambda _on=False: self.open_scales())
        self.nearest.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.nearest.clicked.connect(lambda _on=False: self.take_nearest())
        explain(self.nearest, "viewport:nearest", Side.ABOVE)
        explain(self.lock, "viewport:lock", Side.ABOVE)
        explain(self.scale, VIEWPORT_SCALE, Side.ABOVE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.lock)
        layout.addWidget(self.scale)
        layout.addWidget(self.nearest)
        #: The list opened last.
        self.menu: QMenu | None = None
        tools.refreshed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        tools = self._tools
        self.setVisible(bool(tools.chosen))
        self.lock.setIcon(tools.actions["viewport:lock"].icon())
        self.lock.setText(tr("Locked") if tools.locked else tr("Unlocked"))
        text = tools.scale
        if tools.annotations:
            text += " · " + tr("Annotations at {scale}", scale=tools.annotations)
        self.scale.setText(text)
        nearest = tools.nearest
        self.nearest.setVisible(nearest is not None)
        if nearest is not None:
            self.nearest.setText(tr("To {scale}", scale=nearest[0]))

    def take_nearest(self) -> None:
        nearest = self._tools.nearest
        if nearest is not None:
            self._tools.scale_to(nearest[1])

    def open_scales(self) -> None:
        """The scales, over the button."""
        self.menu = self._tools.scale_menu(self)
        corner = self.scale.mapToGlobal(QPoint(0, 0))
        self.menu.popup(corner - QPoint(0, self.menu.sizeHint().height()))
