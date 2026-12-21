"""The start-up marks tool (tools/startup_marks.py): the recent lists it
seeds, its medians, and one real start without a screen, every mark in
order."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

TOOL = Path(__file__).resolve().parents[2] / "tools" / "startup_marks.py"


def load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("startup_marks", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_beyond_ten_recent_drawings_the_newest_are_pinned() -> None:
    tool = load_tool()
    paths = [f"plan-{i}.dxf" for i in range(12)]
    assert tool.recent_lists(paths) == (paths, paths[:2])
    assert tool.recent_lists(paths[:10]) == (paths[:10], [])
    assert tool.recent_lists([]) == ([], [])


def test_the_medians_skip_a_mark_a_start_lacks() -> None:
    tool = load_tool()
    starts = [{"a": 10.0, "r": 30.0}, {"a": 20.0, "r": 50.0, "v": 70.0}, {"a": 40.0, "r": 40.0}]
    assert tool.summary(starts) == {"a": 20.0, "r": 40.0, "v": 70.0}


def test_the_switch_summary_counts_a_return_without_a_frame() -> None:
    tool = load_tool()
    switch = {
        "to_start": [{"call": 10.0, "page_paint": 20.0}, {"call": 14.0, "page_paint": None}],
        "back": [
            {"call": 90.0, "first_frame": 120.0, "frames": [[120.0, 900, 400, True]]},
            {"call": 100.0, "first_frame": None, "frames": []},
        ],
        "docks_same": True,
        "saved_state_same": False,
    }
    assert tool.switch_summary(switch) == {
        "to_start_call": 12.0,
        "to_start_page_paint": 20.0,
        "back_call": 95.0,
        "back_first_frame": 120.0,
        "back_without_frame": 1,
        "back_frames": [0, 1],
        "docks_same": True,
        "saved_state_same": False,
    }


def test_the_drawings_it_writes_open(tmp_path: Path) -> None:
    from arqstudiocad.core import CadApplication

    tool = load_tool()
    path = tool.tiny_drawing(tmp_path / "plan.dxf", 7)
    document = CadApplication().open_document(str(path))
    assert document.entity_count == 7


def test_one_start_without_a_screen_has_every_mark_in_order(tmp_path: Path) -> None:
    out = tmp_path / "marks.json"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    done = subprocess.run(
        [sys.executable, str(TOOL), "--runs", "1", "--recent", "12", "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    result = json.loads(out.read_text(encoding="utf-8"))
    (start,) = result["starts"]
    assert not start["late"]
    assert 0 < start["a"] <= start["s"] <= start["r"], start
    assert "b" in start and start["renderer"]
    # The medians are rounded to a tenth: with one start, its own mark so
    # rounded. Not within 0.05 of it: 415.05 rounds to 415.1, and their
    # difference in binary floats is a hair over 0.05 (CI, 2026-12-21).
    assert result["medians"]["r"] == round(start["r"], 1)
    assert result["recent"] == 12 and result["platform"] == "offscreen"
