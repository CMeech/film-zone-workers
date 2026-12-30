import logging

from config.config import getConfig


class WorkerConsoleHandler(logging.StreamHandler):
    _console_methods = {
        logging.DEBUG: "debug",
        logging.INFO: "info",
        logging.WARNING: "warn",
        logging.ERROR: "error",
        logging.CRITICAL: "error",
    }

    def emit(self, record: logging.LogRecord) -> None:
        try:
            from js import console
        except ImportError:
            # Native Python has no Workers console bridge.
            super().emit(record)
            return

        # Workers assigns the event severity from the console method.
        method = self._console_methods.get(record.levelno, "log")
        try:
            getattr(console, method)(self.format(record))
        except Exception:
            self.handleError(record)


logger = logging.getLogger(__name__)
logger.setLevel(getConfig().LOG_LEVEL)
logger.propagate = False

handler = WorkerConsoleHandler()
handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
logger.addHandler(handler)
