"""The scales the drawing offers, in a menu: what the lists of a viewport's
scale and of the model's annotations share (ADR 0073 D3, D7)."""

from collections.abc import Callable, Collection
from functools import partial

from PySide6.QtWidgets import QMenu

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import same_scale


def add_scales(
    menu: QMenu,
    document: CadDocument,
    now: float | None,
    used: Collection[float | None],
    choose: Callable[[float], None],
) -> None:
    """The drawing's scales, ``now`` checked and those ``used`` in bold;
    ``choose`` is told how many times smaller than life the one taken is."""
    for name, reduction in document.usual_scales():
        action = menu.addAction(name)
        action.setObjectName(f"scale:{name}")
        action.setCheckable(True)
        action.setChecked(same_scale(now, reduction))
        if any(same_scale(each, reduction) for each in used):
            font = action.font()
            font.setBold(True)
            action.setFont(font)
        action.triggered.connect(partial(_chosen, choose, reduction))


def add_scale_commands(menu: QMenu, other: str, run: Callable[[str], None]) -> None:
    """Any other scale, typed at the command ``other``; the list itself, and
    the units it goes by. ``run`` is told the command chosen."""
    menu.addSeparator()
    _command(menu, "scale:other", tr("Other Scale…"), other, run)
    menu.addSeparator()
    _command(menu, "scale:list", tr("Scale List…"), "SCALELISTEDIT", run)
    _command(menu, "scale:units", tr("Drawing Units…"), "UNITS", run)


def _command(menu: QMenu, key: str, label: str, command: str, run: Callable[[str], None]) -> None:
    action = menu.addAction(label)
    action.setObjectName(key)
    action.triggered.connect(partial(_run, run, command))


def _chosen(choose: Callable[[float], None], reduction: float, _on: bool = False) -> None:
    choose(reduction)


def _run(run: Callable[[str], None], command: str, _on: bool = False) -> None:
    run(command)
