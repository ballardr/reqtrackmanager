"""
Module: garbage_collection

Keeps the interpreter's garbage collector from stopping a server process.

Responsibilities:
- `exclude_startup_objects`: move everything alive at the end of start-up out of the collector's reach.

Design decisions:
- A process holds about 2.6 million objects that live until it exits (routes, schemas, mappers, the module registry). A full
  collection examines each of them while every request of the process waits, which takes about a second and frees nothing.
- The objects are frozen, not the collector turned off: reference cycles that requests create are still collected.

External dependencies: SQLAlchemy (its mappers).
"""

from __future__ import annotations

import gc

from sqlalchemy.orm import configure_mappers

#: Whether this process has excluded its start-up objects. The collector's own count is no answer: a library or the
#: interpreter may have frozen objects of its own.
_done = False


def exclude_startup_objects() -> None:
    """Excludes the objects that exist now from every later garbage collection of this process.

    Called once start-up is complete. The mappers are configured first, so that what they build is excluded as well, and
    garbage is collected first, so that none is kept. A later call does nothing: by then some objects belong to requests.
    """
    global _done
    if _done:
        return
    _done = True
    configure_mappers()
    gc.collect()
    gc.freeze()
