"""Every ribbon group under a widget. A ribbon makes a tab's groups when
the tab first comes to the front (start-up, 2026-12-15): asking each
ribbon for its groups makes them all, as a test looking through the
ribbon wants."""

from PySide6.QtWidgets import QWidget

from arqstudiocad.ui.ribbon import Ribbon, RibbonGroupWidget


def ribbon_groups(widget: QWidget) -> list[RibbonGroupWidget]:
    """Every ribbon group under ``widget``, each ribbon's tabs made."""
    for ribbon in widget.findChildren(Ribbon):
        ribbon.groups  # noqa: B018 (made as they are asked for)
    return widget.findChildren(RibbonGroupWidget)
