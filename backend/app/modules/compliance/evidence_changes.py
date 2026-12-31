"""
Module: modules.compliance.evidence_changes

What a change to a piece of evidence does to the compliance approvals that rest on it.

Responsibilities:
- `invalidate_approvals_supported_by_evidence`: downgrades each in-flight or decided approval the evidence supports to
  `REQUIRES_REASSESSMENT`, logs it on the requirement's history and notifies the project's compliance officers.
- `on_artefact_changed`: the module's `ModuleDefinition.on_artefact_changed` behaviour, so evidence leaving force by
  any route (the shared Withdraw move, the lifecycle track) invalidates what it supported, never one route only.

Design decisions:
- The notifier is imported when called: `project_router` imports this module, so a top-level import would be circular.

External dependencies: `modules.compliance.service`, `services.audit`, `modules.registry.ArtefactChange`.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.compliance.models import ARTEFACT_TYPE_EVIDENCE, ComplianceEvidence
from app.modules.compliance.service import find_pcrs_linked_to_evidence, invalidate_approval_if_in_flight
from app.modules.registry import ArtefactChange, RecordRef
from app.services.audit import log_event


def invalidate_approvals_supported_by_evidence(
    db: Session, project_id: UUID, evidence: ComplianceEvidence, actor_id: UUID | None, *, reason: str
) -> None:
    """Applies §12, §16 and §27's evidence-side invalidation: for every `ProjectComplianceRequirement` this evidence
    supports (directly or through a required-action assessment, `service.find_pcrs_linked_to_evidence`), downgrades an
    in-flight or decided approval to `REQUIRES_REASSESSMENT` (`service.invalidate_approval_if_in_flight`) and logs the
    transition on that requirement's history. Called when evidence is withdrawn (`on_artefact_changed`) and by
    `revalidate_evidence`; a no-op when the evidence supports nothing or the linked rows are not `PENDING_APPROVAL` or
    `APPROVED`. `actor_id` is the user whose evidence change triggered it (`None` for a system change).

    Does not commit; the caller commits in its own transaction.
    """
    from app.modules.compliance.project_router._shared import _notify_approval_invalidated

    for pcr in find_pcrs_linked_to_evidence(db, evidence_id=evidence.id):
        previous_approval_state = invalidate_approval_if_in_flight(pcr)
        if previous_approval_state is None:
            continue
        log_event(
            db, entity_type="project_compliance_requirement", entity_id=pcr.id, action="approval_invalidated",
            actor_id=actor_id, project_id=project_id,
            detail={
                "reason": reason, "evidence_id": str(evidence.id),
                "previous_approval_state": previous_approval_state.value,
                "new_approval_state": pcr.approval_state.value,
            },
        )
        _notify_approval_invalidated(db, project_id, pcr, actor_id=actor_id)


def artefact_dependents(_db: Session, refs: set[RecordRef]) -> set[RecordRef]:
    """`ModuleDefinition.artefact_dependents`: the pieces of evidence among `refs`, whose withdrawal invalidates approvals."""
    return {ref for ref in refs if ref[0] == ARTEFACT_TYPE_EVIDENCE}


def on_artefact_changed(db: Session, change: ArtefactChange) -> None:
    """Invalidates the approvals that rest on a piece of evidence that has just been withdrawn.

    Args:
        db: Active session; the caller commits.
        change: The change announced by `services.artefact_changes`; any change that is not the withdrawal of a piece of
            evidence is ignored.
    """
    if change.artefact_type != ARTEFACT_TYPE_EVIDENCE or change.kind != "withdrawn":
        return
    evidence = db.get(ComplianceEvidence, change.artefact_id)
    if evidence is not None:
        invalidate_approvals_supported_by_evidence(
            db, evidence.project_id, evidence, change.actor_id, reason="evidence_archived",
        )
