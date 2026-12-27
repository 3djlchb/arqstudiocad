"""The Hatch tab's tools (ADR 0070 D4): what the ribbon does to the hatch
HATCH is making, or, as the Hatch Editor, to those selected (D5).

The buttons say what the next click is for by answering the command's prompt,
as if typed; everything else changes what the hatch is made with, seen in the
drawing at once. :class:`HatchTools` holds them for the window, from start-up;
the fields, the gallery and what is drawn over the drawing are read when a
hatch is first made (:mod:`~arqstudiocad.ui.hatch_tab`,
:mod:`~arqstudiocad.ui.hatch_preview`)."""

from collections.abc import Callable, Mapping
from functools import partial
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QWidget

from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_icons import hatch_icon
from arqstudiocad.ui.theme import Theme
from arqstudiocad.workspaces import (
    HATCH_ANGLE,
    HATCH_BACK_TRANSPARENCY,
    HATCH_COLOR,
    HATCH_GALLERY,
    HATCH_GAP,
    HATCH_LAYER,
    HATCH_ORIGIN,
    HATCH_SCALE,
    HATCH_SECOND_COLOR,
    HATCH_TRANSPARENCY,
)

if TYPE_CHECKING:
    from arqstudiocad.commands.hatch_editing import Clicked, HatchShown
    from arqstudiocad.commands.hatch_making import HatchMaking, Mode
    from arqstudiocad.fill_library import FillLibrary
    from arqstudiocad.hatch_patterns import HatchPattern
    from arqstudiocad.hatch_settings import Filling


def tool_labels() -> dict[str, str]:
    """The tools' names, by key."""
    return {
        "hatch:points": tr("Pick Points"),
        "hatch:objects": tr("Select Objects"),
        "hatch:remove": tr("Remove Boundaries"),
        "hatch:recreate": tr("Recreate Boundary"),
        "hatch:solid": tr("Solid"),
        "hatch:gradient": tr("Gradient"),
        "hatch:pattern": tr("Pattern"),
        "hatch:manager": tr("Hatch Manager"),
        "hatch:origin": tr("Set Origin"),
        "hatch:origin_tl": tr("Top Left"),
        "hatch:origin_tr": tr("Top Right"),
        "hatch:origin_bl": tr("Bottom Left"),
        "hatch:origin_br": tr("Bottom Right"),
        "hatch:origin_c": tr("Center"),
        "hatch:origin_drawing": tr("Drawing's Origin"),
        "hatch:centered": tr("Centered"),
        "hatch:normal": tr("Normal"),
        "hatch:outer": tr("Outer"),
        "hatch:ignore": tr("Ignore"),
        "hatch:texts": tr("Leave Texts Clear"),
        "hatch:island": tr("Take or Give Back an Island"),
        "hatch:marks": tr("Mark the Islands"),
        "hatch:associative": tr("Associative Hatch"),
        "hatch:separate": tr("Separate Hatches"),
        "hatch:match": tr("Match Hatch"),
        "hatch:close": tr("Close"),
    }


#: What is of the areas of a hatch: of one being made, or of the only one
#: selected.
BOUNDING = ("points", "objects", "texts", "marks")
#: What answers the command's prompt so that the next click is for that.
MODES: "dict[Mode, str]" = {
    "points": "K",
    "remove": "R",
    "island": "IS",
    "origin": "O",
    "match": "M",
}
ISLANDS = ("normal", "outer", "ignore")
CORNERS = ("tl", "tr", "bl", "br", "c")
#: The most questions of an option there are, one after another.
MOST_QUESTIONS = 20


class HatchTools(QObject):
    """The tools, each an action (``actions``, by its key), pressed as the
    hatch being made is; what else shows it hears :attr:`refreshed`."""

    refreshed = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        #: The hatch they act on; None while none is made or selected.
        self.making: HatchShown | None = None
        #: Whether the islands are marked in the drawing.
        self.marks = False
        #: Answers the command's prompt, as if typed.
        self.answer: Callable[[str], None] = lambda text: None
        #: Asks for a click that changes the hatches selected.
        self.ask: Callable[[Clicked], None] = lambda mode: None
        #: Leaves the Hatch Editor.
        self.finish: Callable[[], None] = lambda: None
        #: The keyboard goes back to the drawing.
        self.leave: Callable[[], None] = lambda: None
        #: Opens the hatch manager; what is chosen in it to fill with, if
        #: anything.
        self.manage: Callable[[], Filling | None] = lambda: None
        #: The patterns there are, each with its group; and those found when
        #: the hatch began, or the manager closed.
        self.patterns: Callable[[], list[tuple[str, HatchPattern]]] = lambda: []
        self.offered: list[tuple[str, HatchPattern]] = []
        #: The same for the user's colors and gradients.
        self.library: Callable[[], FillLibrary | None] = lambda: None
        self.own: FillLibrary | None = None
        self.actions: dict[str, QAction] = {key: QAction(self) for key in tool_labels()}
        for key, action in self.actions.items():
            action.setObjectName(f"action_{key.replace(':', '_')}")
            action.setCheckable(key not in ("hatch:manager", "hatch:recreate", "hatch:close"))
        runs: dict[str, Callable[[], None]] = {
            "objects": self._objects,
            "manager": self._manager,
            "centered": partial(self._turn_over, "centered"),
            "texts": partial(self._turn_over, "texts"),
            "associative": partial(self._turn_over, "associative"),
            "separate": self._separate,
            "recreate": self._recreate,
            "marks": self._mark,
            "origin_drawing": partial(self.change, origin=(0.0, 0.0)),
            "close": self.close,
        }
        for mode in MODES:
            runs[mode] = partial(self._mode, mode)
        for kind in ("solid", "gradient", "pattern"):
            runs[kind] = partial(self.change, kind=kind)
        for islands in ISLANDS:
            runs[islands] = partial(self.change, islands=islands)
        for corner in CORNERS:
            runs[f"origin_{corner}"] = partial(self.change, origin=corner)
        for name, run in runs.items():
            # Its "checked" is dropped: what is pressed follows the hatch.
            self.actions[f"hatch:{name}"].triggered.connect(partial(self._run, run))
        self.retranslate()

    def _run(self, run: Callable[[], None], _checked: bool = False) -> None:
        if self.making is not None:
            run()
        self.refresh()

    def set_theme(self, theme: Theme) -> None:
        for key, action in self.actions.items():
            action.setIcon(hatch_icon(key, theme))

    def retranslate(self) -> None:
        for key, label in tool_labels().items():
            self.actions[key].setText(label)

    # What they act on

    def follow(self, making: "HatchShown | None") -> None:
        """Acts on ``making`` and shows how it is; None once it is made, or
        given up."""
        self.making = making
        if making is not None:
            self._offer()
            making.heard.append(self.refresh)
        self.refresh()

    def _offer(self) -> None:
        """Finds what there is to fill with now."""
        self.offered, self.own = self.patterns(), self.library()

    @property
    def kind(self) -> str:
        """The button pressed of the three; lines typed go with the
        patterns."""
        kind = "pattern" if self.making is None else self.making.settings.kind
        return "pattern" if kind == "lines" else kind

    def filled(self) -> "HatchMaking | None":
        """What is to be filled, while it is being chosen or its islands are
        marked: by the hatch being made, or by the one selected."""
        making = self.making
        if making is None or not making.editing:
            return making
        if making.one and (self.marks or making.mode in ("points", "remove", "island")):
            return making.bounds
        return None

    def refresh(self) -> None:
        """Presses what the hatch has."""
        making = self.making
        pressed: set[str] = set()
        # Of several hatches, the areas are those they have.
        alone = making is None or not making.editing or making.one
        if making is not None:
            settings = making.settings
            pressed = {making.mode or "", self.kind, settings.islands}
            pressed |= {
                name
                for name, on in {
                    "centered": settings.centered,
                    "texts": alone and settings.texts and settings.islands != "ignore",
                    "associative": settings.associative,
                    "separate": not making.editing and settings.separate,
                    "marks": alone and self.marks,
                }.items()
                if on
            }
            if isinstance(settings.origin, str):
                pressed.add(f"origin_{settings.origin}")
            elif settings.origin == (0.0, 0.0):
                pressed.add("origin_drawing")
            else:
                pressed.add("origin")
        for key, action in self.actions.items():
            action.setChecked(key.removeprefix("hatch:") in pressed)
        editing = making is not None and making.editing
        for name in BOUNDING:
            self.actions[f"hatch:{name}"].setEnabled(alone)
        picked = making is not None and (making.one if making.editing else bool(making.picks))
        for name in ("remove", "island"):
            self.actions[f"hatch:{name}"].setEnabled(picked)
        ignored = making is not None and making.settings.islands == "ignore"
        self.actions["hatch:texts"].setEnabled(not ignored and alone)
        self.actions["hatch:recreate"].setEnabled(editing)
        # One that follows nothing cannot be told what to follow.
        follows = making is not None and making.settings.associative
        self.actions["hatch:associative"].setEnabled(not editing or follows)
        self.refreshed.emit()

    def typing(self, on: bool) -> None:
        """A field is being typed in, or no longer: all of it is one change
        of the hatches selected."""
        if self.making is not None and self.making.editing:
            if on:
                self.making.begin_typing()
            else:
                self.making.end_typing()

    def leave_now(self) -> None:
        """The keyboard goes back to the drawing."""
        self.leave()

    def change(self, **values: Any) -> None:
        """Makes the hatch with ``values``, by the settings' names."""
        making = self.making
        if making is None:
            return
        for name, value in values.items():
            setattr(making.settings, name, value)
        making.changed()

    def fill_with(self, filling: "Filling") -> None:
        """Fills with ``filling``."""
        if self.making is not None:
            self.making.settings.fill_with(filling)
            self.making.changed()

    def totals(self) -> str:
        """How much is to be filled, for the status bar; nothing yet when
        nothing is picked."""
        filled = self.filled()
        if filled is None or not filled.picks:
            return ""
        areas, islands, size, unit = filled.totals()
        return tr(
            "Areas: {areas}. Islands: {islands}. Filled: {size} {unit}.",
            areas=areas,
            islands=islands,
            size=f"{size:.2f}",
            unit=unit,
        )

    # What the buttons do

    def _settled(self) -> None:
        """Ends the questions of an option, each with its default."""
        making = self.making
        for _question in range(MOST_QUESTIONS):
            if making is None or not making.asking:
                return
            self.answer("")

    def _asked(self, mode: "Clicked") -> bool:
        """Asks in the drawing for ``mode``, if hatches of it are changed."""
        if self.making is None or not self.making.editing:
            return False
        self.ask(mode)
        self.leave()
        return True

    def _mode(self, mode: "Mode") -> None:
        """The next click is for ``mode``; pressed already, for a point."""
        if self._asked(mode):
            return
        self._settled()
        making = self.making
        if making is None:
            return
        wanted = "points" if making.mode == mode else mode
        if making.mode != wanted:
            self.answer(MODES[wanted])
        self.leave()

    def _separate(self) -> None:
        if not self._asked("separate"):
            self._turn_over("separate")

    def _recreate(self) -> None:
        self._asked("recreate")

    def _objects(self) -> None:
        if self._asked("objects"):
            return
        making = self.making
        selecting = making is not None and making.mode == "objects"
        self._settled()
        if not selecting:
            self.answer("S")
        self.leave()

    def _turn_over(self, name: str) -> None:
        assert self.making is not None
        self.change(**{name: not getattr(self.making.settings, name)})

    def _mark(self) -> None:
        self.marks = not self.marks
        assert self.making is not None
        self.making.changed()

    def _manager(self) -> None:
        chosen = self.manage()
        self._offer()
        if chosen is not None:
            self.fill_with(chosen)

    def close(self) -> None:
        """Makes the hatch and ends the command; or leaves those selected."""
        if self.making is not None and self.making.editing:
            self.finish()
            return
        self._settled()
        if self.making is not None and self.making.mode != "points":
            self.answer(MODES["points"])
        if self.making is not None:
            self.answer("")


def hatch_controls(tools: HatchTools) -> Mapping[str, Callable[[], QWidget]]:
    """The tab's fields, by the name the ribbon gives them."""

    def made(name: str, *given: str) -> QWidget:
        from arqstudiocad.ui import hatch_tab

        control = getattr(hatch_tab, name)(tools, *given)
        assert isinstance(control, QWidget)
        return control

    return {
        HATCH_GALLERY: partial(made, "Gallery"),
        HATCH_COLOR: partial(made, "ColorField", "color"),
        HATCH_SECOND_COLOR: partial(made, "ColorField", "second_color"),
        HATCH_LAYER: partial(made, "LayerField"),
        HATCH_TRANSPARENCY: partial(made, "PercentField", "transparency"),
        HATCH_BACK_TRANSPARENCY: partial(made, "PercentField", "background_transparency"),
        HATCH_ANGLE: partial(made, "AngleField"),
        HATCH_SCALE: partial(made, "ScaleField"),
        HATCH_ORIGIN: partial(made, "OriginField"),
        HATCH_GAP: partial(made, "GapField"),
    }
