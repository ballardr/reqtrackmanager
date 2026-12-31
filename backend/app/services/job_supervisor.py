"""
Module: services.job_supervisor

Looks after the background queue from the elected leader: starts a job process (`app.job_worker`) when work is waiting,
gives up jobs whose process died, deletes expired files and reports the size of the queue.

Responsibilities: `JobProcesses` (start, count and stop the processes) and `run_job_supervisor` (the singleton loop, started
through the lifespan's `start_singletons`).

Design decisions:
- A process is started only while work waits and ends by itself when there is none, so an idle installation pays no memory
  for it and a single container needs no other service. `BACKGROUND_JOB_PROCESSES=0` leaves the work to containers that run
  the job process on their own; the leader still deletes expired files.
- The leader does nothing heavy itself: it reads one count and starts processes.

Dependencies: `services.report_run_jobs`, `metrics`.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys

from app.config import get_settings
from app.database import SessionLocal
from app.metrics import background_jobs, background_jobs_oldest_wait_seconds
from app.services import report_run_jobs

logger = logging.getLogger(__name__)

#: Seconds between looks at the queue.
POLL_SECONDS = 2.0
#: Seconds between looks for jobs whose process died, and between expiry passes.
LOST_INTERVAL_SECONDS = 30.0
EXPIRY_INTERVAL_SECONDS = 15 * 60
#: Seconds an idle process stays, so a second request soon after the first does not wait for a start.
IDLE_EXIT_SECONDS = 60
#: Seconds a process has to put its job back in the queue when this process stops.
STOP_SECONDS = 5.0


class JobProcesses:
    """The job processes this process has started."""

    def __init__(self) -> None:
        """Starts with none."""
        self._running: list[subprocess.Popen] = []

    def ensure(self, wanted: int) -> None:
        """Starts processes until `wanted` are running; forgets those that ended.

        Args:
            wanted: How many should be running; a larger number already running is left alone.
        """
        for process in [p for p in self._running if p.poll() is not None]:
            self._running.remove(process)
            if process.returncode != 0:
                logger.error("A job process ended with status %s", process.returncode)
        while len(self._running) < wanted:
            self._running.append(subprocess.Popen(
                [sys.executable, "-m", "app.job_worker", "--idle-exit", str(IDLE_EXIT_SECONDS)]
            ))

    def stop(self) -> None:
        """Asks every process to stop, which returns its job to the queue, and waits briefly for them."""
        for process in self._running:
            if process.poll() is None:
                process.terminate()
        for process in self._running:
            try:
                process.wait(STOP_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
        self._running.clear()


def _look() -> tuple[report_run_jobs.QueueState, bool]:
    """The queue, and whether a process would find something to do."""
    with SessionLocal() as db:
        state = report_run_jobs.queue_state(db)
        startable = state.waiting > 0 and report_run_jobs.can_start(db)
    background_jobs.labels(state="waiting").set(state.waiting)
    background_jobs.labels(state="running").set(state.running)
    background_jobs_oldest_wait_seconds.set(state.oldest_wait_seconds)
    return state, startable


def _give_up_lost() -> None:
    with SessionLocal() as db:
        report_run_jobs.fail_lost(db)


def _expire() -> None:
    with SessionLocal() as db:
        report_run_jobs.expire(db)


async def run_job_supervisor() -> None:
    """Runs forever (leader process only); a failure in one pass is logged and the loop carries on."""
    processes = JobProcesses()
    loop = asyncio.get_running_loop()
    next_lost = next_expiry = loop.time()
    try:
        while True:
            try:
                state, startable = await asyncio.to_thread(_look)
                # Running jobs count too: a process at work is not free for the one that waits.
                wanted = min(get_settings().background_job_processes, state.waiting + state.running) if startable else 0
                processes.ensure(wanted)
                if loop.time() >= next_lost:
                    next_lost = loop.time() + LOST_INTERVAL_SECONDS
                    await asyncio.to_thread(_give_up_lost)
                if loop.time() >= next_expiry:
                    next_expiry = loop.time() + EXPIRY_INTERVAL_SECONDS
                    await asyncio.to_thread(_expire)
            except Exception as exc:  # noqa: BLE001 - the queue must outlive any single failure
                logger.error("Background queue pass failed (%s)", type(exc).__name__)
            await asyncio.sleep(POLL_SECONDS)
    finally:
        processes.stop()
