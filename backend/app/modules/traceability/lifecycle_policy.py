"""
Module: modules.traceability.lifecycle_policy

The lifecycle policy of governance profiles: which optional states a profile requires every project it applies to to keep
on, whether it forbids skipping steps, and after how many days without activity a record in a working state is reminded
about and abandoned automatically (`services.stale_policy`). Registered as the `lifecycle_policies` part's policy resolver and profile
contributor.

Responsibilities:
- Write a profile's policy (`set_required`, `set_skip_forbidden`, `set_stale`, `delete_stale`), validating against the registered lifecycles and
  recording one audit event each (type and state keys only).
- Read it for the organisation's profile screens (`profile_policy`).
- Answer the core `GovernanceSeam.LIFECYCLE` for one project (`resolve_project_policy`): the union of what every profile
  that applies to the project requires, with the names of the profiles, for `services.lifecycles` to bind.
- Count, export and import a profile's rows for the profile list and the organisation bundle (`count_rows`,
  `export_rows`, `import_rows`).

Design decisions:
- Which profiles apply to a project (Enforced, Default not opted out, opted-in; exempt projects skipped) is decided by
  `profile_resolution`; this file only reads the rows of those profiles.
- Merge rule: requirements are united and any one profile may forbid skipping, so a profile can only add to what binds a
  project, never relax what another binds. A stale threshold is the shortest any profile asks for, so a profile can only
  shorten what another source allows, and the comment is posted when any profile asks. A project's own turned-off states
  and the organisation's requirement are merged the same way in `services.lifecycles`.
- A profile requires only optional states of a registered type (`services.lifecycles.validated_states`): a gated or
  path-end state is never optional, so no profile can turn off an approval.
- Rows for a type or state that is no longer registered are kept and ignored by the core resolver, so a module being
  switched off or upgraded never loses them.
- Import writes the rows without a per-row audit event: the profile's own `created` event and the bundle import record it,
  and no row is a change a person made in the screen.

Dependencies: `services.lifecycles` (validation, availability), `profile_resolution`, `models`, `services.audit`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.record_outcome import EndReasonDefinition
from app.modules.registry import LifecycleDefinition, get_lifecycles
from app.modules.seams import LifecyclePolicy, StaleRule
from app.modules.traceability._shared import removal_actor_id
from app.modules.traceability.models import (
    GovernanceLifecycleRequirement,
    GovernanceLifecycleSkipPolicy,
    GovernanceProfile,
    GovernanceStalePolicy,
)
from app.modules.traceability.profile_resolution import applicable_profiles
from app.services import lifecycles, stale_policy
from app.services.audit import change_detail, log_event

AUDIT_ENTITY_TYPE = "governance_profile"
KIND_REQUIRED = "required_states"
KIND_SKIP = "skip"
KIND_STALE = "stale"


@dataclass(frozen=True)
class TypePolicy:
    """A profile's requirement for one record type, with the type's optional states for the screen.

    Attributes:
        artefact_type: The registered record type.
        module_key: The module that owns the type, empty for a core type.
        definition: The type's lifecycle definition.
        required: The optional states the profile requires, in path order.
    """

    artefact_type: str
    module_key: str
    definition: LifecycleDefinition
    required: list[str]


@dataclass(frozen=True)
class ProfileLifecyclePolicy:
    """A profile's lifecycle policy as the organisation sees it.

    Attributes:
        types: One entry per lifecycle with optional states that is in effect for the organisation, in type-name order.
        skip_forbidden: Whether the profile forbids skipping steps.
        stale: The profile's stale threshold rows, by record type (`*` first).
    """

    types: list[TypePolicy]
    skip_forbidden: bool
    stale: list[GovernanceStalePolicy] = field(default_factory=list)


def _required_rows(db: Session, profile_id: uuid.UUID) -> dict[str, set[str]]:
    """The profile's required states by type."""
    out: dict[str, set[str]] = defaultdict(set)
    for row in db.scalars(  # query-order-ok: fills sets keyed by type
        select(GovernanceLifecycleRequirement).where(GovernanceLifecycleRequirement.profile_id == profile_id)
    ):
        out[row.artefact_type].add(row.state)
    return out


def profile_policy(db: Session, organization: Organization, profile: GovernanceProfile) -> ProfileLifecyclePolicy:
    """The profile's lifecycle policy over the types the organisation can use.

    Args:
        db: Active session (read only).
        organization: The profile's organisation.
        profile: The profile.

    Returns:
        Every lifecycle with optional states whose module is in effect for the organisation (a core type always is), with
        the states the profile requires of it.
    """
    required = _required_rows(db, profile.id)
    types = [
        TypePolicy(
            artefact_type=artefact_type, module_key=module_key, definition=definition,
            required=[s for s in definition.optional if s in required.get(artefact_type, ())],
        )
        for artefact_type, (module_key, definition) in sorted(get_lifecycles().items())
        if definition.optional and lifecycles.enabled_for_organization(db, organization.id, artefact_type, module_key)
    ]
    forbidden = db.scalar(
        select(GovernanceLifecycleSkipPolicy.forbidden).where(GovernanceLifecycleSkipPolicy.profile_id == profile.id)
    )
    return ProfileLifecyclePolicy(types=types, skip_forbidden=bool(forbidden), stale=profile_stale(db, profile.id))


def _write_required(db: Session, profile_id: uuid.UUID, artefact_type: str, states: Sequence[str]) -> None:
    """Makes the profile's rows for one type equal `states` (flushed, not audited)."""
    rows = {
        row.state: row for row in db.scalars(
            select(GovernanceLifecycleRequirement).where(
                GovernanceLifecycleRequirement.profile_id == profile_id,
                GovernanceLifecycleRequirement.artefact_type == artefact_type,
            )
        )
    }
    for state, row in rows.items():
        if state not in states:
            db.delete(row)
    for state in states:
        if state not in rows:
            db.add(GovernanceLifecycleRequirement(profile_id=profile_id, artefact_type=artefact_type, state=state))
    db.flush()


def set_required(
    db: Session, *, profile: GovernanceProfile, artefact_type: str, required: Iterable[str], actor_id: uuid.UUID,
) -> None:
    """Sets the states a profile requires of one record type.

    Args:
        db: Active session (not committed).
        profile: The profile.
        artefact_type: The registered record type.
        required: The optional states to require; an empty list removes the profile's requirement for the type.
        actor_id: The acting user.

    Raises:
        HTTPException: 404 for an unknown record type; 422 for a state that is not an optional state of the type.
    """
    _, definition = lifecycles.validated_type(artefact_type)
    states = lifecycles.validated_states(definition, required)
    before = sorted(_required_rows(db, profile.id).get(artefact_type, ()))
    _write_required(db, profile.id, artefact_type, states)
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="lifecycle_updated", actor_id=actor_id,
        organization_id=profile.organization_id,
        detail=change_detail(
            {"required_states": before}, {"required_states": sorted(states)}, name=profile.name, artefact_type=artefact_type,
        ),
    )


def _write_skip(db: Session, profile_id: uuid.UUID, forbidden: bool) -> None:
    """Sets the profile's skip policy row (flushed, not audited)."""
    row = db.scalar(select(GovernanceLifecycleSkipPolicy).where(GovernanceLifecycleSkipPolicy.profile_id == profile_id))
    if row is None:
        db.add(GovernanceLifecycleSkipPolicy(profile_id=profile_id, forbidden=forbidden))
    else:
        row.forbidden = forbidden
    db.flush()


def set_skip_forbidden(db: Session, *, profile: GovernanceProfile, forbidden: bool, actor_id: uuid.UUID) -> None:
    """Sets whether a profile forbids skipping steps in the projects it applies to."""
    before = bool(db.scalar(
        select(GovernanceLifecycleSkipPolicy.forbidden).where(GovernanceLifecycleSkipPolicy.profile_id == profile.id)
    ))
    _write_skip(db, profile.id, forbidden)
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="lifecycle_skip_updated", actor_id=actor_id,
        organization_id=profile.organization_id,
        detail=change_detail({"forbidden": before}, {"forbidden": forbidden}, name=profile.name),
    )


def profile_stale(db: Session, profile_id: uuid.UUID) -> list[GovernanceStalePolicy]:
    """The profile's stale threshold rows, by record type."""
    return list(db.scalars(
        select(GovernanceStalePolicy).where(GovernanceStalePolicy.profile_id == profile_id)
        .order_by(GovernanceStalePolicy.artefact_type)
    ))


def _write_stale(
    db: Session, profile: GovernanceProfile, artefact_type: str, remind: int, abandon: int | None, post_comment: bool,
    reason_id: uuid.UUID | None,
) -> None:
    """Creates or replaces the profile's row for a type after validating it (flushed, not audited)."""
    stale_policy.validate_row(db, profile.organization_id, artefact_type, remind, abandon, reason_id)
    row = db.scalar(select(GovernanceStalePolicy).where(
        GovernanceStalePolicy.profile_id == profile.id, GovernanceStalePolicy.artefact_type == artefact_type,
    ))
    if row is None:
        row = GovernanceStalePolicy(profile_id=profile.id, artefact_type=artefact_type, remind_after_days=remind)
        db.add(row)
    row.remind_after_days, row.abandon_after_days = remind, abandon
    row.post_comment, row.abandon_reason_id = post_comment, reason_id
    db.flush()


def set_stale(
    db: Session, *, profile: GovernanceProfile, artefact_type: str, remind_after_days: int, abandon_after_days: int | None,
    post_comment: bool, abandon_reason_id: uuid.UUID | None, actor_id: uuid.UUID,
) -> None:
    """Sets the stale thresholds a profile asks for one record type, or `*` for every type (one audit event).

    Raises:
        HTTPException: As `services.stale_policy.validate_row`.
    """
    before = next((r for r in profile_stale(db, profile.id) if r.artefact_type == artefact_type), None)
    previous = None if before is None else {
        "remind_after_days": before.remind_after_days, "abandon_after_days": before.abandon_after_days,
        "post_comment": before.post_comment,
    }
    _write_stale(db, profile, artefact_type, remind_after_days, abandon_after_days, post_comment, abandon_reason_id)
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="stale_updated", actor_id=actor_id,
        organization_id=profile.organization_id,
        detail=change_detail(previous, {
            "remind_after_days": remind_after_days, "abandon_after_days": abandon_after_days, "post_comment": post_comment,
        }, name=profile.name, artefact_type=artefact_type),
    )


def delete_stale(db: Session, *, profile: GovernanceProfile, artefact_type: str, actor_id: uuid.UUID) -> bool:
    """Removes the profile's stale thresholds for one record type (one audit event); `False` when it had none."""
    row = next((r for r in profile_stale(db, profile.id) if r.artefact_type == artefact_type), None)
    if row is None:
        return False
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="stale_updated", actor_id=actor_id,
        organization_id=profile.organization_id,
        detail=change_detail({
            "remind_after_days": row.remind_after_days, "abandon_after_days": row.abandon_after_days,
            "post_comment": row.post_comment,
        }, None, name=profile.name, artefact_type=artefact_type),
    )
    db.delete(row)
    db.flush()
    return True


def _merged_stale(rows: Sequence[GovernanceStalePolicy], names: Mapping[uuid.UUID, str], position: Mapping[uuid.UUID, int]) -> dict[str, StaleRule]:
    """The profiles' stale rows merged per record type: the shortest threshold, the comment when any asks, the reason of the
    first profile (in precedence order) whose abandon threshold won."""
    merged: dict[str, StaleRule] = {}
    for row in sorted(rows, key=lambda r: (r.artefact_type, position[r.profile_id])):
        current = merged.get(row.artefact_type)
        sources = (names[row.profile_id],) if current is None else (*current.sources, names[row.profile_id])
        if current is None:
            merged[row.artefact_type] = StaleRule(
                remind_after_days=row.remind_after_days, abandon_after_days=row.abandon_after_days,
                post_comment=row.post_comment, abandon_reason_id=row.abandon_reason_id, sources=sources,
            )
            continue
        shorter_abandon = row.abandon_after_days is not None and (
            current.abandon_after_days is None or row.abandon_after_days < current.abandon_after_days
        )
        merged[row.artefact_type] = StaleRule(
            remind_after_days=min(current.remind_after_days or row.remind_after_days, row.remind_after_days),
            abandon_after_days=row.abandon_after_days if shorter_abandon else current.abandon_after_days,
            post_comment=current.post_comment or row.post_comment,
            abandon_reason_id=row.abandon_reason_id if shorter_abandon else current.abandon_reason_id, sources=sources,
        )
    return merged


# --- the seam ------------------------------------------------------------------------------------


def resolve_project_policy(db: Session, project_id: uuid.UUID) -> LifecyclePolicy | None:
    """`PolicyResolver.resolve_project` for `GovernanceSeam.LIFECYCLE`: what the profiles that apply to the project add.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        The states required and the profiles forbidding skipping, each source named in precedence order (Enforced,
        then Default, then opted-in, each by name); `None` when no applicable profile has lifecycle policy.
    """
    applied = applicable_profiles(db, project_id)
    if not applied:
        return None
    position = {a.profile_id: i for i, a in enumerate(applied)}
    names = {a.profile_id: a.name for a in applied}
    rows = sorted(
        db.scalars(select(GovernanceLifecycleRequirement).where(GovernanceLifecycleRequirement.profile_id.in_(position))),
        key=lambda r: (position[r.profile_id], r.artefact_type, r.state),
    )
    required: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        required[row.artefact_type][row.state].append(names[row.profile_id])
    forbidding = sorted(
        db.scalars(
            select(GovernanceLifecycleSkipPolicy.profile_id).where(
                GovernanceLifecycleSkipPolicy.profile_id.in_(position), GovernanceLifecycleSkipPolicy.forbidden.is_(True)
            )
        ),
        key=position.__getitem__,
    )
    stale_rows = list(db.scalars(
        select(GovernanceStalePolicy).where(GovernanceStalePolicy.profile_id.in_(position))
        .order_by(GovernanceStalePolicy.artefact_type, GovernanceStalePolicy.id)
    ))
    if not required and not forbidding and not stale_rows:
        return None
    return LifecyclePolicy(
        required={t: {s: tuple(n) for s, n in states.items()} for t, states in required.items()},
        skip_forbidden_by=tuple(names[p] for p in forbidding), stale=_merged_stale(stale_rows, names, position),
    )


# --- the profile contributor ---------------------------------------------------------------------


def count_rows(db: Session, profile_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """`ProfileContributor.count_rows`: per profile, the record types it requires states of, plus one when it forbids
    skipping steps, plus one for each record type (or `*`) it sets stale thresholds for."""
    counts: dict[uuid.UUID, int] = defaultdict(int)
    for profile_id, types in db.execute(  # query-order-ok: fills a count per profile
        select(GovernanceLifecycleRequirement.profile_id, func.count(func.distinct(GovernanceLifecycleRequirement.artefact_type)))
        .where(GovernanceLifecycleRequirement.profile_id.in_(profile_ids))
        .group_by(GovernanceLifecycleRequirement.profile_id)
    ).tuples():
        counts[profile_id] += types
    for profile_id in db.scalars(  # query-order-ok: counted per profile
        select(GovernanceLifecycleSkipPolicy.profile_id).where(
            GovernanceLifecycleSkipPolicy.profile_id.in_(profile_ids), GovernanceLifecycleSkipPolicy.forbidden.is_(True)
        )
    ):
        counts[profile_id] += 1
    for profile_id, stale in db.execute(  # query-order-ok: fills a count per profile
        select(GovernanceStalePolicy.profile_id, func.count()).where(GovernanceStalePolicy.profile_id.in_(profile_ids))
        .group_by(GovernanceStalePolicy.profile_id)
    ).tuples():
        counts[profile_id] += stale
    return dict(counts)


def export_rows(db: Session, profile_id: uuid.UUID) -> list[dict[str, Any]]:
    """`ProfileContributor.export_rows`: one entry per type with required states (`kind` `required_states`, ordered by
    type), one `skip` entry when the profile forbids skipping steps and one `stale` entry per record type with stale
    thresholds (the abandon reason is named, not referenced by id)."""
    required = _required_rows(db, profile_id)
    rows: list[dict[str, Any]] = [
        {"kind": KIND_REQUIRED, "artefact_type": artefact_type, "states": sorted(required[artefact_type])}
        for artefact_type in sorted(required)
    ]
    if db.scalar(
        select(GovernanceLifecycleSkipPolicy.forbidden).where(GovernanceLifecycleSkipPolicy.profile_id == profile_id)
    ):
        rows.append({"kind": KIND_SKIP, "forbidden": True})
    reasons = {
        reason_id: name for reason_id, name in db.execute(
            select(EndReasonDefinition.id, EndReasonDefinition.name).where(
                EndReasonDefinition.id.in_([r.abandon_reason_id for r in profile_stale(db, profile_id) if r.abandon_reason_id])
            )
        )
    }
    rows.extend(
        {
            "kind": KIND_STALE, "artefact_type": r.artefact_type, "remind_after_days": r.remind_after_days,
            "abandon_after_days": r.abandon_after_days, "post_comment": r.post_comment,
            "abandon_reason": reasons.get(r.abandon_reason_id) if r.abandon_reason_id else None,
        }
        for r in profile_stale(db, profile_id)
    )
    return rows


def import_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.import_rows`: writes bundle entries into the profile. A type that is no longer registered, a
    state a type does not let a project turn off and an unknown entry are reported through `warn` and skipped."""
    for entry in rows:
        kind = entry.get("kind")
        if kind == KIND_REQUIRED:
            artefact_type = str(entry.get("artefact_type", ""))
            try:
                _, definition = lifecycles.validated_type(artefact_type)
                states = lifecycles.validated_states(definition, [str(s) for s in entry.get("states") or []])
            except HTTPException as error:
                warn(f"The required lifecycle states for {artefact_type or 'an unnamed type'} were not imported: {error.detail}")
                continue
            _write_required(db, profile_id, artefact_type, states)
        elif kind == KIND_SKIP:
            _write_skip(db, profile_id, bool(entry.get("forbidden")))
        elif kind == KIND_STALE:
            _import_stale(db, profile_id, entry, warn)
        else:
            warn("A lifecycle policy entry of an unknown kind was not imported.")


def _import_stale(db: Session, profile_id: uuid.UUID, entry: Mapping[str, Any], warn: Callable[[str], None]) -> None:
    """Writes one `stale` bundle entry; an entry that fails validation, or names a reason the organisation lacks, is reported
    through `warn` (the reason is then left out) and skipped when invalid."""
    profile = db.get(GovernanceProfile, profile_id)
    artefact_type = str(entry.get("artefact_type", ""))
    if profile is None:
        return
    reason_id: uuid.UUID | None = None
    name = entry.get("abandon_reason")
    if name:
        reason_id = db.scalar(select(EndReasonDefinition.id).where(
            EndReasonDefinition.organization_id == profile.organization_id, EndReasonDefinition.name == str(name),
        ))
        if reason_id is None:
            warn(f"The abandon reason {name!r} of the stale policy for {artefact_type or 'an unnamed type'} does not exist and was left out.")
    try:
        _write_stale(
            db, profile, artefact_type, int(entry.get("remind_after_days") or 0), _optional_int(entry.get("abandon_after_days")),
            bool(entry.get("post_comment")), reason_id,
        )
    except HTTPException as error:
        warn(f"The stale policy for {artefact_type or 'an unnamed type'} was not imported: {error.detail}")


def _optional_int(value: Any) -> int | None:
    """`value` as an integer, `None` for none."""
    return None if value in (None, "") else int(value)


def row_key(row: Mapping[str, Any]) -> str:
    """`ProfileContributor.row_key`: a required-states row is identified by its record type, a stale row by its record type
    under `stale`; the skip row is one."""
    if row.get("kind") == KIND_SKIP:
        return KIND_SKIP
    if row.get("kind") == KIND_STALE:
        return f"{KIND_STALE}:{row.get('artefact_type', '')}"
    return f"{KIND_REQUIRED}:{row.get('artefact_type', '')}"


def remove_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_rows`: clears the required states of each given type (`set_required`), lets the
    profile allow skipping steps again (`set_skip_forbidden`) and removes its stale thresholds of a type
    (`delete_stale`), so each removal is audited as on the screen. A type that
    cannot be set is reported through `warn` and kept."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    actor_id = removal_actor_id()
    for entry in rows:
        try:
            if entry.get("kind") == KIND_SKIP:
                set_skip_forbidden(db, profile=profile, forbidden=False, actor_id=actor_id)
            elif entry.get("kind") == KIND_STALE:
                delete_stale(db, profile=profile, artefact_type=str(entry.get("artefact_type", "")), actor_id=actor_id)
            else:
                set_required(db, profile=profile, artefact_type=str(entry.get("artefact_type", "")), required=[], actor_id=actor_id)
        except HTTPException as error:
            warn(f"The lifecycle policy {row_key(entry)!r} was not removed: {error.detail}")
