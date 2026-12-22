"""
Module: services.bundle_legacy_end

Maps the archive flag of a bundle written before records had end states onto the status the record now carries.

Responsibilities:
- `legacy_end_status`: for a record that carried `is_archived`, the end state it now takes: Withdrawn from an in-force state,
  Abandoned from a working state, and unchanged from a state that already ended.

Design decisions:
- The state is found from the type's registered lifecycle (`state_kinds`), so a module needs no table of its own.
- A bundle is untrusted input: an unknown status is returned unchanged for the caller's own validation to reject.

Dependencies: `modules.registry`.
"""

from __future__ import annotations

from app.modules.registry import (
    END_STATE_KINDS,
    STATE_KIND_ABANDONED,
    STATE_KIND_APPROVED,
    STATE_KIND_WITHDRAWN,
    get_lifecycles,
)


def legacy_end_status(artefact_type: str, status: str, archived: bool) -> str:
    """The status a record takes when its bundle flags it archived.

    Args:
        artefact_type: The registered record type.
        status: The status the bundle names.
        archived: Whether the bundle flags the record archived (`is_archived`).

    Returns:
        `status` unchanged when the record was not archived, already ended, or the type has no matching end state;
        otherwise the type's Withdrawn state (from an in-force state) or Abandoned state (from any other).
    """
    entry = get_lifecycles().get(artefact_type)
    if not archived or entry is None:
        return status
    kinds = entry[1].state_kinds
    kind = kinds.get(status)
    if kind in END_STATE_KINDS:
        return status
    wanted = STATE_KIND_WITHDRAWN if kind == STATE_KIND_APPROVED else STATE_KIND_ABANDONED
    return next((s for s in sorted(kinds) if kinds[s] == wanted), status)
