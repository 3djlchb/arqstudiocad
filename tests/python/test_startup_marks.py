"""The start-up marks tool (tools/startup_marks.py): the recent lists it
seeds, its medians, one real start without a screen, every mark in order,
and the Recent Files list opened."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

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
    # The whole error: a crashed child's stacks are at its end.
    assert done.returncode == 0, done.stderr[-8000:]
    result = json.loads(out.read_text(encoding="utf-8"))
    (start,) = result["starts"]
    assert not start["late"]
    assert 0 < start["a"] <= start["s"] <= start["r"], start
    assert "b" in start and start["renderer"]
    # The window's workers were stopped before leaving.
    assert isinstance(start["threads_at_exit"], list), start
    # The medians are rounded to a tenth: with one start, its own mark so
    # rounded. Not within 0.05 of it: 415.05 rounds to 415.1, and their
    # difference in binary floats is a hair over 0.05 (CI, 2026-12-21).
    assert result["medians"]["r"] == round(start["r"], 1)
    assert result["recent"] == 12 and result["platform"] == "offscreen"


def test_the_recent_drawings_come_from_a_folder_by_name(tmp_path: Path) -> None:
    tool = load_tool()
    (tmp_path / "b").mkdir()
    for name in ("b/Two.DWG", "one.dwg", "three.dxf", "notes.txt"):
        (tmp_path / name).write_text("", encoding="ascii")
    assert tool.drawings_in(tmp_path, 2) == [str(tmp_path / "one.dwg"), str(tmp_path / "three.dxf")]
    assert len(tool.drawings_in(tmp_path, 3)) == 3
    with pytest.raises(SystemExit, match="4 drawings asked for, 3"):
        tool.drawings_in(tmp_path, 4)


def test_the_list_summary_keeps_the_first_opening_apart() -> None:
    tool = load_tool()

    def opening(call: float, pictures: float | None, read: int) -> dict[str, object]:
        return {
            "call": call,
            "shown": call + 5,
            "pictures": pictures,
            "pictures_read": read,
            "rows": 10,
        }

    starts = [
        {"recent_list": [opening(20.0, 200.0, 10), opening(10.0, None, 0), opening(12.0, None, 0)]},
        {"recent_list": [opening(30.0, 260.0, 10), opening(14.0, None, 0)]},
    ]
    assert tool.list_summary(starts) == {
        "first_call": 25.0,
        "first_shown": 30.0,
        "first_pictures": 230.0,
        "again_call": 12.0,
        "again_shown": 17.0,
        "again_pictures": None,
        "first_pictures_read": [10],
        "again_pictures_read": [0],
        "rows": [10],
    }


def test_the_recent_list_opened_without_a_screen(tmp_path: Path) -> None:
    out = tmp_path / "marks.json"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    command = [sys.executable, str(TOOL), "--runs", "1", "--recent", "3", "--recent-list", "2"]
    done = subprocess.run(
        [*command, "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-8000:]
    result = json.loads(out.read_text(encoding="utf-8"))
    (start,) = result["starts"]
    first, again = start["recent_list"]
    for opening in (first, again):
        assert opening["rows"] == 3
        assert 0 < opening["call"] <= opening["shown"], opening
    # Tiny DXF files keep no preview: nothing to read.
    assert first["pictures_read"] == again["pictures_read"] == 0
    assert result["recent_list_medians"]["rows"] == [3]


def test_the_threads_still_running_are_named() -> None:
    import threading

    tool = load_tool()
    stop = threading.Event()
    waiting = threading.Thread(target=stop.wait, name="still-here")
    waiting.start()
    try:
        assert "still-here" in tool.other_threads()
    finally:
        stop.set()
        waiting.join()
    assert "still-here" not in tool.other_threads()


def test_a_failed_child_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    tool = load_tool()

    def crashed(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 3221225477, stdout="{}\n", stderr="")

    monkeypatch.setattr(tool.subprocess, "run", crashed)
    with pytest.raises(RuntimeError, match=r"the seed child failed \(3221225477\), after"):
        tool._child(["--seed", "{}"], {}, "seed")
    with pytest.raises(RuntimeError, match=r"the start child failed"):
        tool._child(["--child"], {})


def test_the_seed_child_ends_at_once_with_the_settings_written(tmp_path: Path) -> None:
    tool = load_tool()
    env = tool._env(str(tmp_path / "config"), str(tmp_path / "data"))
    env["QT_QPA_PLATFORM"] = "offscreen"
    seeded = {"startup": 1, "recent": [str(tmp_path / f"plan-{i}.dxf") for i in range(12)]}
    done = subprocess.run(
        [sys.executable, "-I", str(TOOL), "--seed", json.dumps(seeded)],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "{}"
    # Read back as the app reads them (an INI file here, the registry on Windows).
    read = (
        "from PySide6.QtCore import QCoreApplication\n"
        "from arqstudiocad.application import open_settings\n"
        "from arqstudiocad.product import APP_NAME, ORGANIZATION\n"
        "QCoreApplication.setApplicationName(APP_NAME)\n"
        "QCoreApplication.setOrganizationName(ORGANIZATION)\n"
        "s = open_settings()\n"
        "print(s.value('startup'), s.value('recent_files')[-1])\n"
    )
    back = subprocess.run(
        [sys.executable, "-c", read], capture_output=True, text=True, env=env, timeout=120
    )
    assert back.returncode == 0, back.stderr
    startup, last = back.stdout.split()
    assert int(startup) == 1 and last.endswith("plan-11.dxf"), back.stdout


CRASHING_CHILD = """
import faulthandler, importlib.util, sys
spec = importlib.util.spec_from_file_location("startup_marks", sys.argv[1])
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

def crash_after_the_marks(values):
    print("{}", flush=True)
    faulthandler._sigsegv()

tool.seed = crash_after_the_marks
tool.main(["--seed", "{}"])
"""


def test_a_child_crashing_natively_prints_its_python_stack() -> None:
    done = subprocess.run(
        [sys.executable, "-c", CRASHING_CHILD, str(TOOL)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode != 0
    assert "Fatal Python error" in done.stderr, done.stderr
    assert "crash_after_the_marks" in done.stderr, done.stderr


HANGING_CHILD = """
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("startup_marks", sys.argv[1])
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
tool.CHILD_HANG_SECONDS = 1

def hang_at_the_start(values):
    time.sleep(30)

tool.seed = hang_at_the_start
tool.main(["--seed", "{}"])
"""


def test_a_child_that_hangs_ends_itself_and_prints_its_python_stack() -> None:
    tool = load_tool()
    assert tool.CHILD_HANG_SECONDS < tool.CHILD_TIMEOUT_SECONDS
    done = subprocess.run(
        [sys.executable, "-c", HANGING_CHILD, str(TOOL)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode != 0
    assert "hang_at_the_start" in done.stderr, done.stderr


def test_a_failed_child_s_error_keeps_its_marks_and_its_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool = load_tool()
    stacks = "Windows fatal exception: access violation\n" + "  File x, line 1\n" * 300
    marks = json.dumps({"a": 1.0, "threads_at_exit": ["preview"]})

    def run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 3221225477, f"noise\n{marks}\n", stacks)

    monkeypatch.setattr(tool.subprocess, "run", run)
    with pytest.raises(RuntimeError) as failed:
        tool._child(["--child"], {})
    message = str(failed.value)
    assert "start child failed (3221225477)" in message
    assert marks in message, "the marks it printed"
    assert "Windows fatal exception: access violation" in message, "the stacks' start"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ends the process its own way")
def test_a_child_leaves_without_unloading_on_windows() -> None:
    """``leave`` ends the process itself: ``os._exit``, which unloads Qt
    while its threads run, is never reached."""
    script = (
        "import os, runpy, sys\n"
        "leave = runpy.run_path(sys.argv[1])['leave']\n"
        "real = os._exit\n"
        "os._exit = lambda code: real(3)\n"
        "leave()\n"
    )
    done = subprocess.run([sys.executable, "-c", script, str(TOOL)], timeout=60, check=False)
    assert done.returncode == 0
