"""The preview a DWG keeps (ADR 0063 D5), read from its own block, and the
pictures read in the background."""

import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage
from pytestqt.qtbot import QtBot

from arqstudiocad.commands import Outcome
from arqstudiocad.dwg_preview import BMP, LIMIT, PNG, START, read_preview
from arqstudiocad.ui.previews import WIDTH, Previews

CORPUS = Path(__file__).parents[2] / "target" / "corpus"


def picture(form: str, width: int = 24, height: int = 13, color: str = "#204060") -> bytes:
    """A plain picture as a BMP or PNG file's bytes."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, form)  # type: ignore[call-overload]
    return bytes(data.data())


def dwg(path: Path, *images: tuple[int, bytes], mark: bytes = START, address: int = 64) -> Path:
    """A file with a DWG's header and the preview block alone."""
    head = b"AC1032" + bytes(7) + struct.pack("<i", address)
    at = 64 + 21 + 9 * len(images)
    entries, data = b"", b""
    for kind, image in images:
        entries += struct.pack("<BII", kind, at + len(data), len(image))
        data += image
    block = mark + struct.pack("<I", 1 + len(entries) + len(data)) + bytes([len(images)])
    path.write_bytes(head.ljust(64, b"\0") + block + entries + data)
    return path


@pytest.mark.parametrize(("kind", "form"), [(BMP, "BMP"), (PNG, "PNG")])
def test_the_preview_is_read_whatever_comes_before_it(tmp_path: Path, kind: int, form: str) -> None:
    data = picture(form)
    kept = data[14:] if kind == BMP else data  # a DWG keeps no BMP file header
    path = dwg(tmp_path / "a.dwg", (1, bytes(80)), (kind, kept))
    assert read_preview(path) == data


def test_a_palette_bitmap_finds_its_pixels(tmp_path: Path) -> None:
    image = QImage(16, 9, QImage.Format.Format_Indexed8)
    image.setColorTable([QColor("#112233").rgb(), QColor("#ff8a1f").rgb()])
    image.fill(1)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "BMP")  # type: ignore[call-overload]
    read = read_preview(dwg(tmp_path / "a.dwg", (BMP, bytes(data.data())[14:])))
    assert read is not None
    assert QImage.fromData(read).pixelColor(3, 3) == QColor("#ff8a1f")


def test_files_without_a_readable_preview_give_none(tmp_path: Path) -> None:
    png = picture("PNG")
    cases = {
        "no image": dwg(tmp_path / "1.dwg"),
        "only the header": dwg(tmp_path / "2.dwg", (1, bytes(80))),
        "a WMF": dwg(tmp_path / "3.dwg", (3, b"wmf")),
        "another mark": dwg(tmp_path / "4.dwg", (PNG, png), mark=bytes(16)),
        "no address": dwg(tmp_path / "5.dwg", (PNG, png), address=0),
        "an address past the end": dwg(tmp_path / "6.dwg", (PNG, png), address=10**6),
    }
    cut = dwg(tmp_path / "7.dwg", (PNG, png))
    cut.write_bytes(cut.read_bytes()[:-5])
    cases["cut short"] = cut
    huge = dwg(tmp_path / "8.dwg", (PNG, png))
    huge.write_bytes(
        huge.read_bytes().replace(struct.pack("<I", len(png)), struct.pack("<I", LIMIT + 1))
    )
    cases["a size past the limit"] = huge
    (tmp_path / "9.dwg").write_bytes(b"AC10")
    cases["four bytes"] = tmp_path / "9.dwg"
    (tmp_path / "10.dwg").write_bytes(b"0\nSECTION\n" * 40)
    cases["not a DWG"] = tmp_path / "10.dwg"
    cases["missing"] = tmp_path / "none.dwg"
    for case, path in cases.items():
        assert read_preview(path) is None, case


def test_the_corpus_drawings_are_read_or_refused_without_an_error() -> None:
    drawings = sorted(CORPUS.rglob("*.dwg")) if CORPUS.is_dir() else []
    if not drawings:
        pytest.skip("tools/fetch_codec_samples.py was not run")
    for path in drawings:
        data = read_preview(path)
        assert data is None or not QImage.fromData(data).isNull(), path.name


class LaterWorker:
    """Keeps the work until the test asks for it."""

    def __init__(self) -> None:
        self.waiting: list[tuple[Callable[[], Any], Callable[[Outcome], None]]] = []

    def run(self, task: Callable[[], Any], done: Callable[[Outcome], None]) -> None:
        self.waiting.append((task, done))

    def work(self) -> None:
        waiting, self.waiting = self.waiting, []
        for task, done in waiting:
            done(Outcome(value=task()))


def test_pictures_follow_in_the_background_and_are_kept(qtbot: QtBot, tmp_path: Path) -> None:
    path = dwg(tmp_path / "a.dwg", (PNG, picture("PNG", WIDTH * 2, 100)))
    worker = LaterWorker()
    previews = Previews(worker)
    ready: list[Path] = []
    previews.ready.connect(ready.append)
    assert previews.picture(path) is None and previews.picture(path) is None
    assert len(worker.waiting) == 1, "asked for once"
    worker.work()
    shown = previews.picture(path)
    assert ready == [path] and shown is not None
    assert shown.width() == WIDTH, "a large one is reduced"
    assert worker.waiting == [], "kept: not read again"

    dwg(path, (PNG, picture("PNG", 50, 40)))
    assert previews.picture(path) is None and len(worker.waiting) == 1, "saved since: read again"
    worker.work()
    again = previews.picture(path)
    assert again is not None and again.width() == 50

    none = dwg(tmp_path / "b.dwg")
    previews.picture(none)
    worker.work()
    assert previews.picture(none) is None and worker.waiting == [], "known to have none"
    assert previews.picture(tmp_path / "missing.dwg") is None and worker.waiting == []
