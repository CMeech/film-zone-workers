import logging
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from libs.logging.logging import WorkerConsoleHandler, logger


@pytest.fixture
def worker_console(monkeypatch: pytest.MonkeyPatch) -> Mock:
    console = Mock(spec=["debug", "info", "warn", "error"])
    monkeypatch.setitem(sys.modules, "js", SimpleNamespace(console=console))
    return console


@pytest.mark.parametrize(("level", "method"), [
    (logging.DEBUG, "debug"),
    (logging.INFO, "info"),
    (logging.WARNING, "warn"),
    (logging.ERROR, "error"),
    (logging.CRITICAL, "error"),
])
def test_worker_console_severity(worker_console: Mock, level: int, method: str) -> None:
    test_logger = logging.Logger("test", level=logging.DEBUG)
    test_logger.addHandler(WorkerConsoleHandler())

    test_logger.log(level, "Worker message %s", "example")

    getattr(worker_console, method).assert_called_once_with("Worker message example")
    assert len(worker_console.mock_calls) == 1


def test_default_logger_filters_debug(worker_console: Mock) -> None:
    assert logger.getEffectiveLevel() == logging.INFO

    logger.debug("Suppressed message")
    logger.info("Visible message")

    worker_console.debug.assert_not_called()
    worker_console.info.assert_called_once()
    assert worker_console.info.call_args.args[0].endswith("Visible message")
