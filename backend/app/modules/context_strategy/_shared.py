"""
Module: modules.context_strategy._shared

Internal helpers shared by the organisation-scoped (`router.py`) and project-scoped (`project_router.py`) routers, which
expose a near-identical CRUD, lifecycle, comment and file surface differing in which of `organization_id` or `project_id`
scopes the call and which role gates a mutation (`strategy_owner` and `strategy_approver` for a project,
`org_strategy_owner` and `org_strategy_approver` for an organisation; `module.py`). Each router file still declares its
own routes, as `modules.compliance.router` and `project_router` do, rather than building them from a factory.

Each artefact type has its own helpers in this file under distinct names (`strategy_to_out`, `get_strategy_in_scope`,
`require_manage_role`, `require_approve_permission` and the `pain_point_*`, `guiding_principle_*` and `open_question_*`
equivalents); their docstrings note any difference from the Strategy counterpart:
- Guiding Principle has the Strategy owner and approver shape (a project role pair and an organisation role pair),
  because it is dual-scoped.
- Pain Point is project-scoped with one role (`pain_point_manager`). `require_pain_point_decide_permission` (the
  triage, reject, duplicate, accept, address and close actions) also accepts a Fine-Grained Access Control permission
  atom; `require_pain_point_manage_role` (type-vocabulary CRUD) does not.
- Open Question is project-scoped with two roles (§9.4 names three tiers: members, "Question Owner / Project Manager",
  "Decision Maker"). `require_open_question_manage_role` (assign, prioritise, edit, change status; no permission
  fallback) uses `open_question_owner`; `require_open_question_resolve_permission` (the `resolve` transition, with a
  permission fallback) uses the separate `open_question_resolver` role (see `module.py`).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.models.enums import ArtefactType, PermissionLevel
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules.context_strategy import strategy_types
from app.modules.context_strategy.enums import GuidingPrincipleScope, StrategyScope
from app.modules.context_strategy.models import (
    GuidingPrinciple,
    GuidingPrincipleVersion,
    OpenQuestion,
    PainPoint,
    PainPointTypeDefinition,
    ProjectPainPointType,
    Strategy,
    StrategyVersion,
)
from app.modules.context_strategy.schemas import (
    ContextStrategyLinkOut,
    GuidingPrincipleOut,
    GuidingPrincipleVersionOut,
    OpenQuestionOut,
    PainPointOut,
    StrategyOut,
    StrategyUpdate,
    StrategyVersionOut,
)
from app.modules.context_strategy.service import (
    GUIDING_PRINCIPLE_ARTEFACT_TYPE,
    OPEN_QUESTION_ARTEFACT_TYPE,
    PAIN_POINT_ARTEFACT_TYPE,
    STRATEGY_ARTEFACT_TYPE,
    get_current_guiding_principle_version,
    get_current_version,
    is_guiding_principle_locked,
    is_locked,
    is_open_question_locked,
    is_pain_point_locked,
)
from app.schemas.principal import PrincipalOut
from app.services import approval_policy
from app.services.current_versions import current_versions
from app.services.permissions import encode_permission
from app.services.principals import principal_labels, principal_ref
from app.services.rbac import get_effective_permissions, permission_satisfied, user_satisfies_module_role

MODULE_KEY = "context_strategy"

# Resolved display data for owners, keyed by `(owner_type, owner_id)` (`services.principals.principal_labels`).
OwnerLabels = dict[tuple[str, uuid.UUID], PrincipalOut]

# The unscoped `(strategy, approve_baseline)` permission atom a Strategy approver role carries
# (`module.py`) and `services.approval_policy` consults: the only scope dimension (organisation or project) is
# structural, so there is no per-instance sub-type to resolve.
STRATEGY_APPROVE_PERMISSION = encode_permission(STRATEGY_ARTEFACT_TYPE, PermissionLevel.APPROVE_BASELINE.value)

# Guiding Principle's unscoped `(guiding_principle, approve_baseline)` atom, for the same reason as Strategy's.
GUIDING_PRINCIPLE_APPROVE_PERMISSION = encode_permission(
    GUIDING_PRINCIPLE_ARTEFACT_TYPE, PermissionLevel.APPROVE_BASELINE.value
)

# Pain Point's unscoped `(pain_point, approve_baseline)` atom, for the decide-tier actions
# (`require_pain_point_decide_permission`); it uses the `APPROVE_BASELINE` tier name as this artefact's "finalise the
# outcome" level.
PAIN_POINT_DECIDE_PERMISSION = encode_permission(PAIN_POINT_ARTEFACT_TYPE, PermissionLevel.APPROVE_BASELINE.value)

# Open Question's unscoped `(open_question, approve_baseline)` atom, for the `resolve` transition only
# (`require_open_question_resolve_permission`), standing in for §9.4's "Decision Maker" tier.
OPEN_QUESTION_RESOLVE_PERMISSION = encode_permission(OPEN_QUESTION_ARTEFACT_TYPE, PermissionLevel.APPROVE_BASELINE.value)

# The unscoped `(<type>, link)` atoms the management-level roles carry: whoever manages a type's records may link them to other
# records, approved ones included, without the project-wide Link editor role.
STRATEGY_LINK_PERMISSION = encode_permission(STRATEGY_ARTEFACT_TYPE, PermissionLevel.LINK.value)
GUIDING_PRINCIPLE_LINK_PERMISSION = encode_permission(GUIDING_PRINCIPLE_ARTEFACT_TYPE, PermissionLevel.LINK.value)
PAIN_POINT_LINK_PERMISSION = encode_permission(PAIN_POINT_ARTEFACT_TYPE, PermissionLevel.LINK.value)
OPEN_QUESTION_LINK_PERMISSION = encode_permission(OPEN_QUESTION_ARTEFACT_TYPE, PermissionLevel.LINK.value)

_OWNER_ROLE_KEY: dict[StrategyScope, str] = {
    StrategyScope.ORGANIZATION: "org_strategy_owner",
    StrategyScope.PROJECT: "strategy_owner",
}
_APPROVER_ROLE_KEY: dict[StrategyScope, str] = {
    StrategyScope.ORGANIZATION: "org_strategy_approver",
    StrategyScope.PROJECT: "strategy_approver",
}

_GP_OWNER_ROLE_KEY: dict[GuidingPrincipleScope, str] = {
    GuidingPrincipleScope.ORGANIZATION: "org_guiding_principle_owner",
    GuidingPrincipleScope.PROJECT: "guiding_principle_owner",
}
_GP_APPROVER_ROLE_KEY: dict[GuidingPrincipleScope, str] = {
    GuidingPrincipleScope.ORGANIZATION: "org_guiding_principle_approver",
    GuidingPrincipleScope.PROJECT: "guiding_principle_approver",
}


def strategy_versions_out(strategy: Strategy) -> list[StrategyVersionOut]:
    """The version history of `strategy` as API rows, each with the name of the type it held.

    Args:
        strategy: The record whose `versions` are read.

    Returns:
        The versions in the order the relationship holds them, with `strategy_type_name` filled from the type lists.
    """
    versions = list(strategy.versions)
    session = object_session(strategy)
    names = strategy_types.type_names_by_version(session, versions) if session is not None else {}
    rows: list[StrategyVersionOut] = []
    for version in versions:
        row = StrategyVersionOut.model_validate(version)
        row.strategy_type_name = names.get(version.id)
        rows.append(row)
    return rows


def strategy_to_out(
    strategy: Strategy, version: StrategyVersion, types: dict[uuid.UUID, strategy_types.TypeValue] | None = None,
) -> StrategyOut:
    """Merges a `Strategy` identity row with its current `StrategyVersion`'s
    content into the API-facing shape — see `schemas.StrategyOut`'s own
    docstring for why this is always built explicitly rather than via
    `from_attributes`.

    Args:
        strategy: The record.
        version: Its current version.
        types: `strategy_types.values_of` for the versions of a list (one read for every row); read for this version
            alone when omitted.
    """
    if types is None:
        session = object_session(version)
        types = strategy_types.values_of(session, [version]) if session is not None else {}
    type_value = types.get(version.id, strategy_types.TypeValue(None, None))
    return StrategyOut(
        id=strategy.id, scope=strategy.scope, organization_id=strategy.organization_id,
        project_id=strategy.project_id, unique_code=strategy.unique_code, creator_id=strategy.creator_id,
        title=version.title, objective=version.objective, current_state=version.current_state,
        desired_future_state=version.desired_future_state, rationale=version.rationale,
        expected_outcomes=version.expected_outcomes, constraints=version.constraints,
        measures_of_success=version.measures_of_success, priority=version.priority,
        time_horizon=version.time_horizon, target_date=version.target_date, assumptions=version.assumptions,
        strategy_type_id=type_value.id, strategy_type_name=type_value.name,
        status=version.status, version_number=version.version_number,
        is_locked=is_locked(version), created_at=strategy.created_at, updated_at=strategy.updated_at,
    )


def strategy_edit_fields(payload: StrategyUpdate) -> dict[str, Any]:
    """The keyword fields `edits.edit_strategy_record` takes for a Strategy edit request.

    A field the request leaves out stays unchanged where it is optional; `target_date` changes only when the request
    names it (`null` clears it).

    Args:
        payload: The validated edit request.

    Returns:
        The keyword arguments for `edit_strategy_record`.
    """
    return {
        "title": payload.title, "objective": payload.objective, "current_state": payload.current_state,
        "desired_future_state": payload.desired_future_state, "rationale": payload.rationale,
        "expected_outcomes": payload.expected_outcomes, "constraints": payload.constraints,
        "measures_of_success": payload.measures_of_success, "priority": payload.priority,
        "time_horizon": payload.time_horizon, "assumptions": payload.assumptions,
        "target_date": payload.target_date, "target_date_explicitly_set": "target_date" in payload.model_fields_set,
        "strategy_type_id": payload.strategy_type_id, "change_note": payload.change_note,
    }


def get_strategy_in_scope(
    db: Session,
    scope: StrategyScope,
    *,
    organization_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    strategy_id: uuid.UUID,
) -> Strategy:
    """Loads `strategy_id`, 404ing unless it exists, matches `scope`, and
    belongs to the given `organization_id`/`project_id` — the same
    "doesn't exist" 404 (never a 403 that would confirm cross-tenant
    existence) every other module's own ownership-chain lookup uses."""
    strategy = db.get(Strategy, strategy_id)
    if strategy is None or strategy.scope != scope:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Strategy not found.")
    if scope == StrategyScope.ORGANIZATION and strategy.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Strategy not found.")
    if scope == StrategyScope.PROJECT and strategy.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Strategy not found.")
    return strategy


def user_satisfies_owner_role(
    db: Session,
    current_user: User,
    scope: StrategyScope,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> bool:
    return user_satisfies_module_role(
        db, current_user, MODULE_KEY, _OWNER_ROLE_KEY[scope], organization_id=organization_id, project_id=project_id,
    )


def require_manage_role(
    db: Session,
    current_user: User,
    scope: StrategyScope,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> None:
    """Gate for create/edit/archive-type actions — satisfied by the scope's
    own `..._owner` module role, which itself composes with
    `OrgRole.ORG_ADMIN`/`ProjectRole.PROJECT_MANAGER` via
    `user_satisfies_module_role`. Mirrors Decision Management's
    `_require_edit_role` (manage-tier actions there stay flat-role-gated
    only, no Fine-Grained Access Control permission-atom fallback — this
    matches that precedent rather than adding one only for Strategy)."""
    if not user_satisfies_owner_role(db, current_user, scope, organization_id=organization_id, project_id=project_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Strategy Owner (or admin/manager) may do this.")


def require_approve_permission(
    db: Session,
    current_user: User,
    scope: StrategyScope,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
    strategy: Strategy | None = None,
) -> None:
    """Gate for approve/activate/supersede/retire, made through `services.approval_policy`: satisfied by a server
    administrator, the scope's own `..._approver` module role (which itself composes with `OrgRole.ORG_ADMIN`/
    `ProjectRole.PROJECT_MANAGER`), a custom-role grant of the unscoped `(strategy, approve_baseline)` permission atom,
    or (in a project) a role the project's approval policy names for the record's type (its Strategy type is the policy's
    sub-type). The permission atom has no sub-type dimension to narrow against.

    Args:
        db: Active session.
        current_user: The person acting.
        scope: The Strategy's scope.
        organization_id: The owning organisation.
        project_id: The project, or `None` for an organisation-owned Strategy.
        strategy: The record being moved; its current type selects the policy that applies (the whole-type policy when
            omitted).

    Raises:
        HTTPException: 403 when the person may not approve.
    """
    subtype = None if strategy is None else strategy_types.name_of(db, get_current_version(db, strategy.id))
    approval_policy.require_approver(
        db, current_user, artefact_type=STRATEGY_ARTEFACT_TYPE, organization_id=organization_id, project_id=project_id,
        subtype=subtype,
        default=user_satisfies_module_role(
            db, current_user, MODULE_KEY, _APPROVER_ROLE_KEY[scope], organization_id=organization_id, project_id=project_id,
        ),
        denied="Insufficient permissions.",
    )


def apply_value_error_as_conflict(fn, *args, **kwargs):
    """Calls a `service.py` lifecycle function, translating its `ValueError`
    (an illegal transition) into an HTTP 409 — mirrors `modules.decisions.
    project_router.workflow._apply_value_error_as_conflict`. Shared as-is
    by every router of this module — this helper is generic over the
    callable."""
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


# --- Pain Points ---------------------------------------------------


def _effective_pain_point_type_name(db: Session, project_pain_point_type: ProjectPainPointType) -> str:
    """Resolves a `ProjectPainPointType` row's effective display name —
    its own `name_override` if set, else its underlying org type's `name`
    (`org_type_id` is always set when `name_override` is `None`, enforced
    by that table's own CHECK constraint) — for `pain_point_to_out`."""
    if project_pain_point_type.name_override is not None:
        return project_pain_point_type.name_override
    org_type = db.get(PainPointTypeDefinition, project_pain_point_type.org_type_id)
    return org_type.name if org_type is not None else "Unknown type"


def owner_labels(db: Session, rows: Sequence[Any]) -> OwnerLabels:
    """Display data for the owner of every row in `rows` (anything with `owner_type` / `owner_id`), in one batch."""
    return principal_labels(db, [principal_ref(r.owner_type, r.owner_id) for r in rows])


def owner_of(labels: OwnerLabels, row: Any) -> PrincipalOut | None:
    """The resolved owner of `row`, or None when it has no owner."""
    return None if row.owner_id is None else labels[(row.owner_type, row.owner_id)]


def pain_point_type_names(db: Session, type_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The effective display name of each project pain point type, in two statements however many types: the project
    rows, then the organisation types the rows without an override point at."""
    rows = db.scalars(select(ProjectPainPointType).where(ProjectPainPointType.id.in_(set(type_ids)))).all()
    org_ids = {r.org_type_id for r in rows if r.name_override is None and r.org_type_id is not None}
    org_names = (
        {t.id: t.name for t in db.scalars(select(PainPointTypeDefinition).where(PainPointTypeDefinition.id.in_(org_ids)))}
        if org_ids else {}
    )
    return {
        r.id: r.name_override if r.name_override is not None
        else org_names.get(r.org_type_id, "Unknown type") if r.org_type_id is not None else "Unknown type"
        for r in rows
    }


def pain_point_to_out(
    db: Session, pain_point: PainPoint, labels: OwnerLabels | None = None, type_names: dict[uuid.UUID, str] | None = None
) -> PainPointOut:
    """Builds the API-facing shape for a `PainPoint` — no separate version
    row to merge in (see `models.py`'s own docstring), so this reads
    `pain_point`'s own columns directly plus its effective type name
    (`_effective_pain_point_type_name`) and its resolved owner.

    Args:
        labels: Pre-resolved owner labels (`owner_labels`) when building many; resolved here when omitted.
        type_names: Pre-resolved type names (`pain_point_type_names`) when building many; resolved here when omitted.
    """
    labels = labels if labels is not None else owner_labels(db, [pain_point])
    type_names = type_names if type_names is not None else pain_point_type_names(db, [pain_point.pain_point_type_id])
    type_name = type_names.get(pain_point.pain_point_type_id, "")
    return PainPointOut(
        id=pain_point.id, project_id=pain_point.project_id, unique_code=pain_point.unique_code,
        pain_point_type_id=pain_point.pain_point_type_id,
        pain_point_type_name=type_name, creator_id=pain_point.creator_id,
        title=pain_point.title, description=pain_point.description, source=pain_point.source,
        impact=pain_point.impact, evidence=pain_point.evidence, priority=pain_point.priority,
        status=pain_point.status, owner=owner_of(labels, pain_point), date_identified=pain_point.date_identified,
        is_intentional=pain_point.is_intentional, is_locked=is_pain_point_locked(pain_point),
        created_at=pain_point.created_at, updated_at=pain_point.updated_at,
    )


def get_pain_point_in_scope(db: Session, *, project_id: uuid.UUID, pain_point_id: uuid.UUID) -> PainPoint:
    """Loads `pain_point_id`, 404ing unless it exists and belongs to
    `project_id` — same "doesn't exist" 404 convention as
    `get_strategy_in_scope` (Pain Point is project-scoped only, so there is
    no `scope` discriminator to also check)."""
    pain_point = db.get(PainPoint, pain_point_id)
    if pain_point is None or pain_point.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pain Point not found.")
    return pain_point


def require_pain_point_type_admin_role(db: Session, current_user: User, *, organization_id: uuid.UUID) -> None:
    """Gate for organisation-scoped `PainPointTypeDefinition` CRUD —
    satisfied by the `pain_point_type_admin` module role alone (which
    itself composes with `OrgRole.ORG_ADMIN` via `user_
    satisfies_module_role`), mirroring `require_manage_role`'s flat-role-
    only shape."""
    if not user_satisfies_module_role(
        db, current_user, MODULE_KEY, "pain_point_type_admin", organization_id=organization_id, project_id=None,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Pain Point Type Admin (or org admin) may do this.")


def can_manage_pain_points(db: Session, current_user: User, *, organization_id: uuid.UUID, project_id: uuid.UUID) -> bool:
    """True when `current_user` holds the Pain Point manager tier (the `pain_point_manager` module
    role, composed with project manager); the non-raising form of
    `require_pain_point_manage_role`, for a form that must hide what the user may not do."""
    return user_satisfies_module_role(
        db, current_user, MODULE_KEY, "pain_point_manager", organization_id=organization_id, project_id=project_id,
    )


def require_pain_point_manage_role(db: Session, current_user: User, *, organization_id: uuid.UUID, project_id: uuid.UUID) -> None:
    """Gate for Pain Point type-vocabulary CRUD (`ProjectPainPointType`
    create/override/delete), direct content updates (`PUT`) and scoring — satisfied
    by the `pain_point_manager` module role alone (which itself composes
    with `ProjectRole.PROJECT_MANAGER` via `user_
    satisfies_module_role`), no Fine-Grained Access Control fallback —
    mirrors `require_manage_role`. Pain Point's broad-creation model
    (§6.5) grants create/comment/evidence to any project member, not a
    standing right to edit submitted content afterwards — see
    `project_router.py`'s own docstring."""
    if not can_manage_pain_points(db, current_user, organization_id=organization_id, project_id=project_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Pain Point Manager (or admin/manager) may do this.")


def pain_point_decide_allowed(
    db: Session, current_user: User, *, organization_id: uuid.UUID, project_id: uuid.UUID
) -> bool:
    """Whether `current_user` holds the "decide"-tier right over Pain Points: the `pain_point_manager` module
    role, or a Fine-Grained Access Control custom-role grant of the unscoped `(pain_point, approve_baseline)` permission atom."""
    if user_satisfies_module_role(
        db, current_user, MODULE_KEY, "pain_point_manager", organization_id=organization_id, project_id=project_id,
    ):
        return True
    held = get_effective_permissions(db, current_user.id, organization_id=organization_id, project_id=project_id)
    return permission_satisfied(held, PAIN_POINT_DECIDE_PERMISSION)


def require_pain_point_decide_permission(
    db: Session, current_user: User, *, organization_id: uuid.UUID, project_id: uuid.UUID
) -> None:
    """Gate for the "decide"-tier triage/reject/mark-duplicate/address/close actions (`pain_point_decide_allowed`); accepting
    is the type's approval step and goes through `require_pain_point_acceptor`.

    Raises:
        HTTPException: 403 when the person lacks the right.
    """
    if not pain_point_decide_allowed(db, current_user, organization_id=organization_id, project_id=project_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")


def require_pain_point_acceptor(
    db: Session, current_user: User, *, organization_id: uuid.UUID, project_id: uuid.UUID
) -> None:
    """Gate for accepting a Pain Point, made through `services.approval_policy`: the "decide"-tier right, or a role the
    project's approval policy names.

    Raises:
        HTTPException: 403 when the person may not accept.
    """
    approval_policy.require_approver(
        db, current_user, artefact_type=PAIN_POINT_ARTEFACT_TYPE, organization_id=organization_id, project_id=project_id,
        default=pain_point_decide_allowed(db, current_user, organization_id=organization_id, project_id=project_id),
        denied="Insufficient permissions.",
    )


# --- Guiding Principles --------------------------------------------


def guiding_principle_to_out(
    db: Session, guiding_principle: GuidingPrinciple, version: GuidingPrincipleVersion,
    labels: OwnerLabels | None = None,
) -> GuidingPrincipleOut:
    """Merges a `GuidingPrinciple` identity row with its current
    `GuidingPrincipleVersion`'s content into the API-facing shape — exact
    mirror of `strategy_to_out`, plus the resolved owner.

    Args:
        labels: Pre-resolved owner labels (`owner_labels`) when building many; resolved here when omitted.
    """
    labels = labels if labels is not None else owner_labels(db, [version])
    return GuidingPrincipleOut(
        id=guiding_principle.id, scope=guiding_principle.scope, organization_id=guiding_principle.organization_id,
        project_id=guiding_principle.project_id, unique_code=guiding_principle.unique_code,
        creator_id=guiding_principle.creator_id,
        name=version.name, principle_statement=version.principle_statement, rationale=version.rationale,
        priority=version.priority, status=version.status, owner=owner_of(labels, version),
        version_number=version.version_number, is_locked=is_guiding_principle_locked(version),
        created_at=guiding_principle.created_at, updated_at=guiding_principle.updated_at,
    )


def guiding_principles_to_out(db: Session, guiding_principles: Sequence[GuidingPrinciple]) -> list[GuidingPrincipleOut]:
    """Builds the list response, loading each current version and resolving every owner in one batch."""
    by_id = current_versions(db, GuidingPrincipleVersion, "guiding_principle_id", [gp.id for gp in guiding_principles])
    versions = [by_id[gp.id] for gp in guiding_principles]
    labels = owner_labels(db, versions)
    return [guiding_principle_to_out(db, gp, v, labels) for gp, v in zip(guiding_principles, versions, strict=True)]


def guiding_principle_versions_out(
    db: Session, versions: Sequence[GuidingPrincipleVersion]
) -> list[GuidingPrincipleVersionOut]:
    """Builds the version-history response, resolving every owner in one batch."""
    labels = owner_labels(db, versions)
    return [
        GuidingPrincipleVersionOut(
            id=v.id, guiding_principle_id=v.guiding_principle_id, version_number=v.version_number,
            valid_from=v.valid_from, valid_to=v.valid_to, name=v.name, principle_statement=v.principle_statement,
            rationale=v.rationale, priority=v.priority, status=v.status, owner=owner_of(labels, v),
            change_note=v.change_note, created_by=v.created_by, created_at=v.created_at,
        )
        for v in versions
    ]


def get_guiding_principle_in_scope(
    db: Session,
    scope: GuidingPrincipleScope,
    *,
    organization_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    guiding_principle_id: uuid.UUID,
) -> GuidingPrinciple:
    """Loads `guiding_principle_id`, 404ing unless it exists, matches
    `scope`, and belongs to the given `organization_id`/`project_id` —
    exact mirror of `get_strategy_in_scope`."""
    guiding_principle = db.get(GuidingPrinciple, guiding_principle_id)
    if guiding_principle is None or guiding_principle.scope != scope:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Guiding Principle not found.")
    if scope == GuidingPrincipleScope.ORGANIZATION and guiding_principle.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Guiding Principle not found.")
    if scope == GuidingPrincipleScope.PROJECT and guiding_principle.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Guiding Principle not found.")
    return guiding_principle


def user_satisfies_guiding_principle_owner_role(
    db: Session,
    current_user: User,
    scope: GuidingPrincipleScope,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> bool:
    return user_satisfies_module_role(
        db, current_user, MODULE_KEY, _GP_OWNER_ROLE_KEY[scope],
        organization_id=organization_id, project_id=project_id,
    )


def require_guiding_principle_manage_role(
    db: Session,
    current_user: User,
    scope: GuidingPrincipleScope,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> None:
    """Gate for create/edit/archive-type actions on a Guiding Principle —
    exact mirror of `require_manage_role`,
    satisfied by the scope's own `..._owner` module role."""
    if not user_satisfies_guiding_principle_owner_role(
        db, current_user, scope, organization_id=organization_id, project_id=project_id
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Guiding Principle Owner (or admin/manager) may do this.")


def require_guiding_principle_approve_permission(
    db: Session,
    current_user: User,
    scope: GuidingPrincipleScope,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> None:
    """Gate for approve/activate/supersede/retire on a Guiding Principle —
    exact mirror of `require_approve_permission`."""
    approval_policy.require_approver(
        db, current_user, artefact_type=GUIDING_PRINCIPLE_ARTEFACT_TYPE, organization_id=organization_id, project_id=project_id,
        default=user_satisfies_module_role(
            db, current_user, MODULE_KEY, _GP_APPROVER_ROLE_KEY[scope], organization_id=organization_id, project_id=project_id,
        ),
        denied="Insufficient permissions.",
    )


# --- Open Questions -------------------------------------------------


def open_question_to_out(db: Session, open_question: OpenQuestion, labels: OwnerLabels | None = None) -> OpenQuestionOut:
    """Builds the API-facing shape for an `OpenQuestion` — no separate
    version row to merge in (see `models.py`'s own docstring), so this
    reads `open_question`'s own columns directly — exact mirror of
    `pain_point_to_out`, simpler since Open Question has no type reference
    to also resolve.

    Args:
        labels: Pre-resolved owner labels (`owner_labels`) when building many; resolved here when omitted.
    """
    labels = labels if labels is not None else owner_labels(db, [open_question])
    return OpenQuestionOut(
        id=open_question.id, project_id=open_question.project_id, unique_code=open_question.unique_code,
        creator_id=open_question.creator_id, question=open_question.question, context=open_question.context,
        evidence=open_question.evidence, priority=open_question.priority, status=open_question.status,
        owner=owner_of(labels, open_question), due_date=open_question.due_date, is_locked=is_open_question_locked(open_question),
        created_at=open_question.created_at, updated_at=open_question.updated_at,
    )


def get_open_question_in_scope(db: Session, *, project_id: uuid.UUID, open_question_id: uuid.UUID) -> OpenQuestion:
    """Loads `open_question_id`, 404ing unless it exists and belongs to
    `project_id` — same "doesn't exist" 404 convention as `get_pain_point_
    in_scope` (Open Question is project-scoped only, so there is no `scope`
    discriminator to also check)."""
    open_question = db.get(OpenQuestion, open_question_id)
    if open_question is None or open_question.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Open Question not found.")
    return open_question


def require_open_question_manage_role(
    db: Session, current_user: User, *, organization_id: uuid.UUID, project_id: uuid.UUID
) -> None:
    """Gate for direct content updates (`PUT`), archive, and the "change
    status"-tier lifecycle transitions (`investigate`/`mark-ready-for-
    decision`/`withdraw`) — satisfied by the `open_question_owner` module
    role alone (which itself composes with `ProjectRole.
    PROJECT_MANAGER` via `user_satisfies_module_role`), no Fine-Grained
    Access Control fallback — mirrors `require_pain_point_manage_role`.
    §9.4's "Question Owner / Project Manager" tier: assign, prioritise,
    change status, close."""
    if not user_satisfies_module_role(
        db, current_user, MODULE_KEY, "open_question_owner", organization_id=organization_id, project_id=project_id,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an Open Question Owner (or admin/manager) may do this.")


def require_open_question_resolve_permission(
    db: Session, current_user: User, *, organization_id: uuid.UUID, project_id: uuid.UUID
) -> None:
    """Gate for the `resolve` transition only — satisfied by (in order):
    the `open_question_resolver` module role (deliberately
    *separate* from `open_question_owner` — §9.4 names "Decision Maker" as
    its own tier, distinct from "Question Owner / Project Manager"); or a
    Fine-Grained Access Control custom-role grant of the unscoped
    `(open_question, approve_baseline)` permission atom — mirrors
    `require_pain_point_decide_permission`/`require_approve_permission`."""
    if user_satisfies_module_role(
        db, current_user, MODULE_KEY, "open_question_resolver", organization_id=organization_id, project_id=project_id,
    ):
        return
    held = get_effective_permissions(db, current_user.id, organization_id=organization_id, project_id=project_id)
    if permission_satisfied(held, OPEN_QUESTION_RESOLVE_PERMISSION):
        return
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")


# --- cross-artefact relationships -----------------------------------


def _resolve_other_artefact_display(db: Session, other_type: str, other_id: uuid.UUID) -> tuple[str | None, str | None]:
    """Best-effort resolution of a relationship's *other* artefact's own
    display code/name, for `ContextStrategyLinkOut` — mirrors `modules.
    decisions.project_router.relationships._resolve_other_artefact_display`
    exactly, extended to this module's five own artefact types plus core
    `Requirement`. Returns `(None, None)` for any other `other_type`
    (in practice, only ever `"decision"` today — see `service.py`'s own
    "Decision-target relationships stay reserved" docstring section)."""
    if other_type == STRATEGY_ARTEFACT_TYPE:
        strategy = db.get(Strategy, other_id)
        if strategy is not None:
            return None, get_current_version(db, strategy.id).title
    elif other_type == PAIN_POINT_ARTEFACT_TYPE:
        pain_point = db.get(PainPoint, other_id)
        if pain_point is not None:
            return None, pain_point.title
    elif other_type == GUIDING_PRINCIPLE_ARTEFACT_TYPE:
        guiding_principle = db.get(GuidingPrinciple, other_id)
        if guiding_principle is not None:
            return None, get_current_guiding_principle_version(db, guiding_principle.id).name
    elif other_type == OPEN_QUESTION_ARTEFACT_TYPE:
        open_question = db.get(OpenQuestion, other_id)
        if open_question is not None:
            return None, open_question.question
    elif other_type == ArtefactType.REQUIREMENT.value:
        from app.models.requirement import Requirement
        from app.services.requirements import get_current_version as get_current_requirement_version

        requirement = db.get(Requirement, other_id)
        if requirement is not None:
            version = get_current_requirement_version(db, requirement.id)
            return requirement.unique_code, version.name if version is not None else None
    return None, None


def context_strategy_link_to_out(
    db: Session, link: ArtefactLink, *, viewpoint_type: str, viewpoint_id: uuid.UUID
) -> ContextStrategyLinkOut:
    """Resolves an `ArtefactLink` into `ContextStrategyLinkOut` from the
    perspective of `viewpoint_type`/`viewpoint_id` (whichever source
    artefact's own `GET`/`POST .../relationships` endpoint this came from)
    — shared by every source artefact type's relationship endpoints (one
    shape, per `schemas.ContextStrategyLinkOut`'s own docstring). Mirrors
    `modules.decisions.project_router.relationships._link_to_out` exactly."""
    is_outgoing = link.source_type == viewpoint_type and link.source_id == viewpoint_id
    other_type = link.target_type if is_outgoing else link.source_type
    other_id = link.target_id if is_outgoing else link.source_id
    link_type = db.get(RequirementLinkTypeDefinition, link.link_type_id) if link.link_type_id else None
    if link_type is not None:
        display_name = link_type.forward_name if is_outgoing else link_type.reverse_name
    else:
        display_name = "Related to"
    other_code, other_name = _resolve_other_artefact_display(db, other_type, other_id)
    return ContextStrategyLinkOut(
        id=link.id, source_type=link.source_type, source_id=link.source_id,
        target_type=link.target_type, target_id=link.target_id, link_type_id=link.link_type_id,
        direction="outgoing" if is_outgoing else "incoming", display_name=display_name,
        other_type=other_type, other_id=other_id,
        other_display_code=other_code, other_display_name=other_name,
        created_by=link.created_by, created_at=link.created_at,
    )
