"""
Module: services.request_memo

A request-scoped cache for the module-availability and role lookups a read repeats many times: a route that judges many
record types, rules or modules asks the same questions once per type.

Responsibilities:
- `memoized_reads`: a FastAPI dependency that opens `memoize_module_state()` and `memoize_user_lookups()` around a GET.

Design decisions:
- Reads only: a request that writes module settings or memberships and reads them back would see the earlier answer, so
  every other method runs unmemoised.
- An `async` dependency, so the context variable it sets is copied into the thread each following synchronous dependency
  and the endpoint run in.

Dependencies: `modules.registry`, `services.rbac`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request

from app.modules.registry import memoize_module_state
from app.services.rbac import memoize_user_lookups


async def memoized_reads(request: Request) -> AsyncIterator[None]:
    """Caches module-availability and role lookups for the length of a GET request.

    Args:
        request: The request; any method but GET passes through unmemoised.
    """
    if request.method != "GET":
        yield
        return
    with memoize_module_state(), memoize_user_lookups():
        yield
