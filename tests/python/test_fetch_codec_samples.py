"""The samples' downloads wait for a busy server
(tools/fetch_codec_samples.py), tried on a server of this test's own."""

import importlib.util
import threading
import urllib.error
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import ModuleType

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "fetch_codec_samples.py"
CUT = 0  #: An answer that ends before what it announced.


class Server(HTTPServer):
    """Gives each of ``answers`` in turn, then what was asked for."""

    answers: list[int]
    asked: int

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/sample.dwg"


class Handler(BaseHTTPRequestHandler):
    server: Server

    def do_GET(self) -> None:
        self.server.asked += 1
        status = self.server.answers.pop(0) if self.server.answers else 200
        body = b"a drawing" if status == 200 else b"busy"
        self.send_response(status or 200)
        self.send_header("Content-Length", str(len(body) + (status == CUT)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    # No proxy of this machine between the test and its server.
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    server = Server(("127.0.0.1", 0), Handler)
    server.answers, server.asked = [], 0
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


@pytest.fixture
def waited() -> list[int]:
    return []


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch, waited: list[int]) -> ModuleType:
    """The tool, which writes how long it waits and does not wait."""
    spec = importlib.util.spec_from_file_location("fetch_codec_samples", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", waited.append)
    return module


@pytest.mark.parametrize("answers", [[], [503], [429, 503], [CUT], [500, 502, 504, 408]])
def test_a_busy_server_is_asked_again(
    tool: ModuleType, server: Server, waited: list[int], answers: list[int]
) -> None:
    server.answers = list(answers)
    assert tool.download(server.url) == b"a drawing"
    assert waited == [5, 15, 30, 60][: len(answers)], "longer each time"
    assert server.asked == len(answers) + 1


def test_it_gives_up_in_the_end(tool: ModuleType, server: Server, waited: list[int]) -> None:
    server.answers = [503] * 9
    with pytest.raises(urllib.error.HTTPError, match="503"):
        tool.download(server.url)
    assert server.asked == 5 and len(waited) == 4


def test_what_is_refused_is_not_asked_again(
    tool: ModuleType, server: Server, waited: list[int]
) -> None:
    server.answers = [404]
    with pytest.raises(urllib.error.HTTPError, match="404"):
        tool.download(server.url)
    assert server.asked == 1 and not waited


def test_a_connection_that_fails_is_tried_again(tool: ModuleType, waited: list[int]) -> None:
    with HTTPServer(("127.0.0.1", 0), Handler) as closed:
        port = closed.server_port
    with pytest.raises(urllib.error.URLError):
        tool.download(f"http://127.0.0.1:{port}/")
    assert len(waited) == 4


def test_every_download_waits(
    tool: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """LibreDWG's drawings and the engine's package, both."""
    asked = []

    def download(url: str) -> bytes:
        asked.append(url)
        return b"not what it should be"

    monkeypatch.setattr(tool, "download", download)
    monkeypatch.setattr(tool, "DESTINATION", tmp_path / "acadrust")
    monkeypatch.setattr(tool, "LIBREDWG_DESTINATION", tmp_path / "libredwg")
    assert tool.main() == 1
    assert len(asked) == len(tool.LIBREDWG_SAMPLES) + 1 and tool.CRATE_URL in asked
