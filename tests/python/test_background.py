"""The worker's threads, and what is asked of them once they are closed."""

from pytestqt.qtbot import QtBot

from arqstudiocad.commands import Outcome
from arqstudiocad.ui.background import QtWorker


def test_the_outcome_comes_back(qtbot: QtBot) -> None:
    worker = QtWorker()
    outcomes: list[Outcome] = []
    worker.run(lambda: 7, outcomes.append)
    qtbot.waitUntil(lambda: bool(outcomes))
    assert outcomes[0].value == 7 and outcomes[0].error is None
    worker.shutdown()


def test_nothing_runs_once_closed(qtbot: QtBot) -> None:
    worker = QtWorker()
    worker.shutdown()
    called: list[object] = []
    worker.run(lambda: called.append("task"), called.append)
    qtbot.wait(20)
    assert called == []
