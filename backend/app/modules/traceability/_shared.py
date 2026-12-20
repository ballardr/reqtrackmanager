"""
Module: modules.traceability._shared

Keys the Traceability & Governance module shares across its files: the module key, its sub-component keys, its role
keys and its permission atoms.

Responsibilities:
- Name each constant once so the module definition, its services and its tests agree.
- Carry the acting user of a policy file import to the contributors' row removals (`removal_actor`), whose seam has no actor
  parameter, so each removal is audited under the person who imported the file.

Design decisions:
- The five atoms are bare administrative permissions the module contributes through
  `ModuleDefinition.administrative_permissions`; core's `ADMINISTRATIVE_PERMISSIONS` never names them.
- Governance atoms cover policy (lifecycle, approval, review, baseline, profiles, Health); traceability atoms cover
  rules, enforcement and matrices. Each is split into an organisation and a project atom so a project
  can be trusted with its own policy without being able to change what every project in the organisation inherits.

Dependencies: none.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

TRACEABILITY_MODULE_KEY = "traceability"

LIFECYCLE_POLICIES = "lifecycle_policies"
APPROVAL_POLICIES = "approval_policies"
REVIEW_POLICIES = "review_policies"
BASELINE_POLICIES = "baseline_policies"
GOVERNANCE_HEALTH = "governance_health"
REQUIRED_GROUPS = "required_groups"
TRACEABILITY_RULES = "traceability_rules"
TRACEABILITY_EXCEPTIONS = "traceability_exceptions"
TRACEABILITY_MATRICES = "traceability_matrices"
CROSS_PROJECT_TRACEABILITY = "cross_project_traceability"

GOVERNANCE_SUBCOMPONENTS = (
    LIFECYCLE_POLICIES, APPROVAL_POLICIES, REVIEW_POLICIES, BASELINE_POLICIES, GOVERNANCE_HEALTH, REQUIRED_GROUPS,
)
TRACEABILITY_SUBCOMPONENTS = (
    TRACEABILITY_RULES, TRACEABILITY_EXCEPTIONS, TRACEABILITY_MATRICES, CROSS_PROJECT_TRACEABILITY,
)

MANAGE_ORG_GOVERNANCE = "manage_org_governance"
MANAGE_PROJECT_GOVERNANCE = "manage_project_governance"
MANAGE_ORG_TRACEABILITY = "manage_org_traceability"
MANAGE_PROJECT_TRACEABILITY = "manage_project_traceability"
APPROVE_TRACEABILITY_EXCEPTIONS = "approve_traceability_exceptions"

GOVERNANCE_MANAGER_ROLE = "governance_manager"
GOVERNANCE_ORG_MANAGER_ROLE = "governance_org_manager"
TRACEABILITY_MANAGER_ROLE = "traceability_manager"
TRACEABILITY_ORG_MANAGER_ROLE = "traceability_org_manager"

#: The registered record type of a traceability exception and the prefix of its codes (`TEX-001`).
EXCEPTION_ARTEFACT_TYPE = "traceability_exception"
EXCEPTION_CODE_PREFIX = "TEX"

#: The audit entity type of the organisation's cross-project counting setting.
CROSS_PROJECT_SETTING_ENTITY_TYPE = "governance_cross_project_setting"

#: The module's kinds of project policy (core registers lifecycle settings and stage workflows).
APPROVAL_DEFINITION_KIND = "approval"
REVIEW_DEFINITION_KIND = "review"
LINK_REVIEW_DEFINITION_KIND = "link_review"
CONFIGURATION_DEFINITION_KIND = "configuration_requirements"
BASELINE_DEFINITION_KIND = "baseline"
RULE_DEFINITION_KIND = "traceability_rule"
MATRIX_DEFINITION_KIND = "traceability_matrix"
PROFILE_DEFINITION_KIND = "governance_profile"

#: The audit entity type of the organisation's control over what projects define.
DEFINITION_CONTROL_ENTITY_TYPE = "governance_definition_control"


_REMOVAL_ACTOR: ContextVar[uuid.UUID | None] = ContextVar("traceability_removal_actor", default=None)


@contextmanager
def removal_actor(actor_id: uuid.UUID) -> Iterator[None]:
    """Names the user a policy file import acts as while its contributors remove rows.

    Args:
        actor_id: The importing user.

    Yields:
        Nothing; `removal_actor_id` returns `actor_id` inside the block.
    """
    token = _REMOVAL_ACTOR.set(actor_id)
    try:
        yield
    finally:
        _REMOVAL_ACTOR.reset(token)


def removal_actor_id() -> uuid.UUID:
    """The user a row removal is audited under.

    Returns:
        The user named by the enclosing `removal_actor` block.

    Raises:
        RuntimeError: When called outside a `removal_actor` block, so a removal is never audited without a person.
    """
    actor_id = _REMOVAL_ACTOR.get()
    if actor_id is None:
        raise RuntimeError("A policy row removal needs an acting user.")
    return actor_id
