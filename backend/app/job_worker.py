"""
Module: job_worker

The process that prepares files in the background (`python -m app.job_worker`), outside the web workers, so a large export
slows no page and the memory it took is given back when the process ends.

Responsibilities:
- Work the queue (`services.report_run_jobs.run_next`) until it has been empty for `--idle-exit` seconds, or for ever
  without that option (a container of its own).
- Load what a job needs of the application: the models, the registered modules, the report fonts.

Design decisions:
- Pages come first: the process lowers its own CPU priority, and marks itself as the first to be killed when the
  container runs out of memory, so a job too large for the server fails alone.
- Python keeps the memory of a large job, so the process replaces itself after one: it ends when it was started for the
  work at hand (`--idle-exit`), else it starts itself again.
- Asked to stop (SIGTERM, SIGINT), it puts the job it is running back in the queue. One that is killed leaves the job
  to `fail_lost`. Started by a web worker that has gone, it ends after the job it is on.
- It applies no migrations: a separate container starts after the backend is healthy.

Dependencies: `services.report_run_jobs`, `modules.registry`, `services.report_font_catalogue`.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from pathlib import Path
from types import FrameType

logger = logging.getLogger(__name__)

#: Seconds between looks at the queue when it was empty.
POLL_SECONDS = 2.0
#: Added to the process's niceness.
NICENESS = 10
#: Raises the chance that the kernel ends this process, not a web worker, when memory runs out (-1000 to 1000).
OOM_SCORE = 500
#: A process larger than this after a job is replaced.
MAX_RESIDENT_BYTES = 600 * 1024 * 1024


def _yield_to_pages() -> None:
    """Lowers this process's CPU priority and offers it first to the out-of-memory killer, where the system allows it."""
    try:
        os.nice(NICENESS)
        Path("/proc/self/oom_score_adj").write_text(str(OOM_SCORE))
    except OSError:
        logger.debug("The priority of the job process could not be changed.")


def _load_application() -> None:
    """Registers the models, the modules and the hooks a job relies on, and scans the report fonts."""
    import app.models  # noqa: F401  (populates the model registry)
    from app.modules.registry import get_module_registry, import_all_module_models
    from app.services import markdown_fields, report_font_catalogue

    import_all_module_models()
    get_module_registry()
    markdown_fields.install()
    try:  # a bad font directory never stops the process: the scan itself skips what it cannot read
        report_font_catalogue.rescan()
    except Exception:  # noqa: BLE001
        logger.exception("report font scan failed")


def _work(idle_exit: float | None) -> None:
    """Runs jobs until the queue has been empty for `idle_exit` seconds, the parent is gone or the process has grown."""
    from app.metrics import read_resident_memory_bytes
    from app.services import report_run_jobs

    report_run_jobs.end_process_at_deadline = True
    parent, idle_since = os.getppid(), time.monotonic()
    while idle_exit is None or os.getppid() == parent:
        try:
            found = report_run_jobs.run_next()
        except Exception as exc:  # noqa: BLE001 - the database may be restarting; the queue outlives a failed look at it
            logger.error("The background queue could not be read (%s)", type(exc).__name__)
            found = False
        if found:
            idle_since = time.monotonic()
            if read_resident_memory_bytes() > MAX_RESIDENT_BYTES:
                return
            continue
        if idle_exit is not None and time.monotonic() - idle_since >= idle_exit:
            return
        time.sleep(POLL_SECONDS)


def main(arguments: list[str] | None = None) -> None:
    """Runs the job process.

    Args:
        arguments: The command line, for a test; `sys.argv` by default.
    """
    parser = argparse.ArgumentParser(prog="python -m app.job_worker", description="Prepares files in the background.")
    parser.add_argument("--idle-exit", type=float, default=None, help="End after the queue has been empty this many seconds.")
    options = parser.parse_args(arguments)
    # Each process would leave its own metric files behind; the web worker that leads reports on the queue.
    os.environ.pop("PROMETHEUS_MULTIPROC_DIR", None)
    logging.basicConfig(level=logging.INFO)
    _yield_to_pages()
    from app.services import after_commit
    from app.services.report_run_jobs import JobStopped

    def stop(_signal: int, _frame: FrameType | None) -> None:
        raise JobStopped

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        _load_application()
        _work(options.idle_exit)
    except JobStopped:
        logger.info("The job process was asked to stop.")
        after_commit.drain(5)
        return
    after_commit.drain(30)
    if options.idle_exit is None:
        os.execv(sys.executable, [sys.executable, "-m", "app.job_worker"])


if __name__ == "__main__":
    main()
