"""
Module: tests.test_garbage_collection

The objects a server process builds at start-up are outside the garbage collector's reach, so a full collection never stops its
requests for the time it takes to examine them.
"""

from __future__ import annotations

import gc

from app.garbage_collection import exclude_startup_objects


def test_a_started_server_has_its_startup_objects_excluded(client):
    """Most of what the process holds is frozen. The count is compared and not a duration, which depends on the host."""
    assert gc.get_freeze_count() > 1_000_000


def test_a_later_call_excludes_nothing_more(client):
    before = gc.get_freeze_count()
    kept = [[] for _ in range(1000)]
    exclude_startup_objects()
    assert gc.get_freeze_count() <= before
    assert len(kept) == 1000


def test_a_reference_cycle_made_by_a_request_is_still_collected(client):
    gc.collect()
    cycle: list = []
    cycle.append(cycle)
    del cycle
    assert gc.collect() >= 1
