"""
Module: services.job_kinds

The kinds of file the background queue can prepare: the core's own (reports, report packs, project and organisation
exports) and every kind a registered module declares (`ModuleDefinition.job_kinds`).

Responsibilities: `job_kinds()` (every kind by key) and `job_kind(key)`.

Design decision: the core kinds are imported when first asked for, since each belongs to a service that uses the queue.
Dependencies: `modules.registry`, `modules.seams.BackgroundJobKind`.
"""

from __future__ import annotations

from functools import lru_cache

from app.modules.registry import get_module_registry
from app.modules.seams import BackgroundJobKind


@lru_cache
def job_kinds() -> dict[str, BackgroundJobKind]:
    """Every kind of background job, by key.

    Raises:
        ValueError: If two registrations use one key, or a module's key does not start with its module key.
    """
    from app.services import export_jobs, report_run_jobs

    kinds = {kind.key: kind for kind in (*report_run_jobs.KINDS, *export_jobs.KINDS)}
    for definition in get_module_registry().values():
        for kind in definition.job_kinds:
            if kind.key in kinds or not kind.key.startswith(f"{definition.key}."):
                raise ValueError(f"Background job kind {kind.key!r} of module {definition.key!r} is not usable.")
            kinds[kind.key] = kind
    return kinds


def job_kind(key: str) -> BackgroundJobKind | None:
    """The kind registered under `key`, or `None` when its module is not installed."""
    return job_kinds().get(key)
