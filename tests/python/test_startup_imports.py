"""Start-up reads only what the first window needs: the settings windows'
modules are read when they are first opened."""

import subprocess
import sys

LATER = (
    "arqstudiocad.commands.hatch",
    "arqstudiocad.commands.hatch_editing",
    "arqstudiocad.commands.hatch_making",
    "arqstudiocad.hatch_settings",
    "arqstudiocad.ui.custom_lists_page",
    "arqstudiocad.ui.drafting_settings_dialog",
    "arqstudiocad.fill_library",
    "arqstudiocad.ui.hatch_fills",
    "arqstudiocad.ui.hatch_fills_page",
    "arqstudiocad.ui.hatch_manager",
    "arqstudiocad.ui.hatch_patterns_page",
    "arqstudiocad.ui.hatch_preview",
    "arqstudiocad.ui.hatch_tab",
    "arqstudiocad.ui.interface_settings_dialog",
    "arqstudiocad.hatch_patterns",
    "arqstudiocad.pattern_drafts",
    "arqstudiocad.ui.pattern_drawing_dialog",
    "arqstudiocad.ui.pattern_lines_dialog",
    "arqstudiocad.list_drafts",
    "arqstudiocad.pattern_library",
    "arqstudiocad.value_library",
    "arqstudiocad.value_list_files",
)


def test_the_main_window_reads_the_settings_windows_only_when_opened() -> None:
    probe = (
        "import sys\n"
        "import arqstudiocad.ui.main_window\n"
        f"print(' '.join(m for m in {LATER!r} if m in sys.modules))\n"
    )
    shown = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True, timeout=120
    )
    assert shown.stdout.split() == []
