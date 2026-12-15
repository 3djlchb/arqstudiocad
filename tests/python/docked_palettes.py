"""The palettes as the window first placed them until 2026-12-14: tabs
on the right, History stacked under them. Tests of how palettes pin,
fold, slide out and dock start from it; the first places of today are
tested in test_palette_settings."""

from arqstudiocad.ui.main_window import DEFAULT_PALETTE_LOCATIONS, PALETTE_ORDER, MainWindow
from arqstudiocad.ui.palette_layout import DOCKED, STACK, TAB

#: The modes then.
DOCKED_MODES = {
    "layers": TAB,
    "properties": TAB,
    "blocks": TAB,
    "budget": TAB,
    "history": STACK,
    "command_line": DOCKED,
}


def docked_palettes(window: MainWindow) -> MainWindow:
    """Docks every palette on the right, unless the window put back an
    arrangement kept from before; that is then what the workspace's reset
    puts back too."""
    if window.arrangement_restored or window.palette_layout_kept:
        return window
    window._arrange_palettes(
        dict(DOCKED_MODES), list(PALETTE_ORDER), dict(DEFAULT_PALETTE_LOCATIONS)
    )
    window.layers_panel.raise_()
    window.workspaces.remember_default()
    return window
