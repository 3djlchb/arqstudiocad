"""Start-up reads only what the first window needs: the modules of the
dialogs, and those that write for other programs, are read when first used."""

import subprocess
import sys
from pathlib import Path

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
    "arqstudiocad.block_table_setup",
    "arqstudiocad.budget_export",
    "arqstudiocad.credits",
    "arqstudiocad.table_export",
    "arqstudiocad.table_files",
    "arqstudiocad.ui.block_clash_dialog",
    "arqstudiocad.ui.block_data_dialog",
    "arqstudiocad.ui.block_definition_dialog",
    "arqstudiocad.ui.block_table_dialog",
    "arqstudiocad.ui.boundary_dialog",
    "arqstudiocad.ui.choose_block_dialog",
    "arqstudiocad.ui.currencies_dialog",
    "arqstudiocad.ui.custom_palettes_page",
    "arqstudiocad.ui.edit_block_dialog",
    "arqstudiocad.ui.insert_table_dialog",
    "arqstudiocad.ui.linetype_load_dialog",
    "arqstudiocad.ui.linetype_manager_dialog",
    "arqstudiocad.ui.linetype_select_dialog",
    "arqstudiocad.ui.match_settings_dialog",
    "arqstudiocad.ui.palettes_dialog",
    "arqstudiocad.ui.point_style_dialog",
    "arqstudiocad.ui.purge_dialog",
    "arqstudiocad.ui.rename_block_dialog",
    "arqstudiocad.ui.text_styles_dialog",
    "arqstudiocad.ui.units_dialog",
)


def test_the_main_window_reads_the_dialogs_only_when_opened(tmp_path: Path) -> None:
    probe = (
        "import sys\n"
        "from PySide6.QtCore import QSettings\n"
        "from PySide6.QtWidgets import QApplication\n"
        "from arqstudiocad.ui.main_window import MainWindow\n"
        "app = QApplication([])\n"
        "window = MainWindow(settings=QSettings(sys.argv[1], QSettings.Format.IniFormat))\n"
        "window.show()\n"
        "app.processEvents()\n"
        f"print(' '.join(m for m in {LATER!r} if m in sys.modules))\n"
    )
    shown = subprocess.run(
        [sys.executable, "-c", probe, str(tmp_path / "settings.ini")],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert shown.stdout.split() == []
