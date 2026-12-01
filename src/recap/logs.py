"""recap's logging: structlog renders every message (recap's `logging` calls too) in the terminal
and in log files; Logfire turns messages and timed steps (spans) into OpenTelemetry, which goes
only to an OpenTelemetry server you name. Nothing is ever sent to Logfire's own service.

    RECAP_LOG_LEVEL                 DEBUG, INFO or WARNING for the terminal (or --log-level).
                                    Default: INFO for gui, run, tune and train, WARNING otherwise.
    RECAP_LOG_FILE=0                no log file in the user settings folder (the tests set it)
    OTEL_EXPORTER_OTLP_ENDPOINT     e.g. http://localhost:4318 (OTLP over HTTP): send logs and spans
                                    there too. The other standard OTEL_* variables apply
                                    (OTEL_EXPORTER_OTLP_HEADERS for a token, ..._LOGS_ENDPOINT, ...).

Where messages go:
    terminal (stderr)               coloured when it is a terminal, from the level above
    <user settings folder>/logs/recap.log   INFO and up, every command and the app, 3 x 1 MB kept
    processed/runs/<date>/run_<date>.log    each run (runlog.setup_logging)
    the OpenTelemetry server        if OTEL_EXPORTER_OTLP_ENDPOINT (or a per-signal endpoint) is set

Library code keeps using `logging.getLogger(__name__)`; new code may use `get_logger()` for
key-value messages (`log.info("image counted", nuclei=472)`). `span(name, **attributes)` times a
step (a run, an image, a tuning trial) for the OpenTelemetry server; without one it costs nothing.
"""

from __future__ import annotations

import contextlib
import logging
import logging.handlers
import os
import platform
import sys
from pathlib import Path
from typing import Any

ROOT = "recap"
LONG_COMMANDS = ("gui", "run", "tune", "train")
_state: dict[str, Any] = {"configured": False, "logfire": None, "console": None}


def otlp_endpoint(environ=None) -> str | None:
    """The OpenTelemetry server named by the standard variables, or None (nothing is sent)."""
    env = os.environ if environ is None else environ
    for k in ("OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
        if env.get(k):
            return env[k]
    return None


def log_dir() -> Path:
    from recap.fiji import settings_path

    return settings_path().parent / "logs"


def _level(level: str | int | None, command: str | None) -> int:
    level = level or os.environ.get("RECAP_LOG_LEVEL") or ("INFO" if command in LONG_COMMANDS else "WARNING")
    if isinstance(level, int):
        return level
    value = logging.getLevelName(str(level).upper())
    if not isinstance(value, int):
        raise ValueError(f"log level must be DEBUG, INFO, WARNING or ERROR, not {level!r}")
    return value


def _shared() -> list:
    import structlog

    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="%Y-%m-%d %H:%M:%S", utc=False),
    ]


def _formatter(colours: bool) -> logging.Formatter:
    import structlog

    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=[*_shared(), structlog.stdlib.ExtraAdder()],
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.dev.ConsoleRenderer(colors=colours, pad_event_to=0),
        ],
    )


class _Stderr(logging.StreamHandler):
    """Writes to whatever sys.stderr is at the time (tests and the app may replace it)."""

    @property
    def stream(self):
        return sys.stderr

    @stream.setter
    def stream(self, _value) -> None:
        pass


def configure(level: str | int | None = None, command: str | None = None, file: bool = True) -> None:
    """Set up logging once per process (again with another level: only the level changes)."""
    import structlog

    root = logging.getLogger(ROOT)
    lvl = _level(level, command)
    if _state["configured"]:
        _state["console"].setLevel(lvl)
        return
    root.setLevel(logging.DEBUG)
    console = _Stderr()
    console.setLevel(lvl)
    console.setFormatter(_formatter(colours=bool(getattr(sys.stderr, "isatty", lambda: False)())))
    console._recap = True  # (runlog.close_logging leaves it)
    root.addHandler(console)
    _state["console"] = console
    if file and os.environ.get("RECAP_LOG_FILE", "1") != "0":
        try:
            log_dir().mkdir(parents=True, exist_ok=True)
            fh = logging.handlers.RotatingFileHandler(log_dir() / "recap.log", maxBytes=2**20, backupCount=2,
                                                      encoding="utf-8")  # fmt: skip
            fh.setLevel(logging.INFO)
            fh.setFormatter(_formatter(colours=False))
            fh._recap = True
            root.addHandler(fh)
        except OSError:
            pass  # (a read-only home folder: the terminal still gets everything)
    structlog.configure(
        processors=[
            *_shared(),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],  # fmt: skip
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    if otlp_endpoint():
        _start_logfire(root)
    _state["configured"] = True


def _start_logfire(root: logging.Logger) -> None:
    """Logfire's SDK as a plain OpenTelemetry client: it exports to OTEL_EXPORTER_OTLP_ENDPOINT
    (the standard variables) and never to Logfire's service (send_to_logfire=False)."""
    try:
        import logfire

        from recap import __version__

        logfire.configure(send_to_logfire=False, console=False, service_name="recap", service_version=__version__,
                          inspect_arguments=False, metrics=False)  # fmt: skip
        try:
            logfire.instrument_pydantic_ai()  # the assistant's model and tool calls, as spans
        except Exception:  # noqa: BLE001
            pass
        handler = logfire.LogfireLoggingHandler(level=logging.INFO)
        handler._recap = True
        root.addHandler(handler)
        _state["logfire"] = logfire
    except Exception as e:  # noqa: BLE001  (telemetry must never stop recap)
        logging.getLogger(__name__).warning("OpenTelemetry export is off: %s", e)


def is_configured() -> bool:
    return _state["configured"]


def get_logger(name: str = ROOT):
    """A structlog logger (key-value messages) that goes wherever recap's logging goes."""
    import structlog

    return structlog.get_logger(name if name.startswith(ROOT) else f"{ROOT}.{name}")


def span(template: str, /, **attributes):
    """Time a step for the OpenTelemetry server (a no-op without one). template: its name, with
    {attribute} placeholders, as Logfire's spans."""
    lf = _state["logfire"]
    return lf.span(template, **attributes) if lf is not None else contextlib.nullcontext()


def startup_info(command: str | None = None) -> dict[str, Any]:
    """What is useful at the top of a log: which recap, from where, which Python and system."""
    from recap import __version__
    from recap.fiji import settings_path

    launcher = os.environ.get("RECAP_LAUNCHER")
    return {
        "recap": __version__,
        "command": command or "",
        "python": platform.python_version(),
        "system": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "installed": str(Path(launcher).parent) if launcher else f"from source ({Path(__file__).parents[2]})",
        "settings": str(settings_path().parent),
        "log_file": str(log_dir() / "recap.log"),
        "telemetry": f"OpenTelemetry to {otlp_endpoint()}" if otlp_endpoint() else "local only",
    }


def log_startup(command: str | None = None) -> None:
    info = startup_info(command)
    log = get_logger("recap.start")
    log.info(f"recap {info.pop('recap')} starting", **info)


def shutdown() -> None:
    """Flush the OpenTelemetry export (if any) before the process ends."""
    lf = _state["logfire"]
    if lf is not None:
        with contextlib.suppress(Exception):
            lf.force_flush()
