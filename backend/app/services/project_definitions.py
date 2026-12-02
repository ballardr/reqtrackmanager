"""
Module: services.project_definitions

Whether a project's own policy of a kind takes effect, and whose rows of it reach the project.

Responsibilities:
- Register the kinds core owns (lifecycle settings and stage workflows) beside those modules declare.
- Answer, for one project, whether it may define a kind (`restriction`, `may_define`, `require_may_define`) and which
  projects' own rows of the kind take effect for it, nearest first (`effective_chain`). Every resolver of a kind reads
  its rows along that chain, so a stored row of a disallowed kind never takes effect.
- Hold each project's choice not to share a kind with child projects, and describe a project's position per kind
  (`project_status`) for its screens.
- Carry the sharing choices in project bundles and template copies, and report the imported rows that take no effect.

Design decisions:
- With no module answering `GovernanceSeam.PROJECT_DEFINITION`, every project may define every kind and inherits along
  its whole chain.
- The seam is asked while the answering module is on for the organisation, not per project: a parent project with the
  module off is limited all the same.
- A project that may not define a kind keeps its rows; nothing here deletes them. Removing them stays possible.
- Sharing only matters to a child project that may not define the kind; other children inherit as usual.

Dependencies: `modules.registry`, `modules.seams`, `services.project_hierarchy`, `services.audit`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.lifecycle import ProjectLifecycleSetting, ProjectLifecycleSkipSetting
from app.models.project import Project
from app.models.project_definition import ProjectDefinitionWithheld
from app.models.stage_workflow import StageWorkflow
from app.modules import registry
from app.modules.seams import DefinitionPolicy, DefinitionRestriction, GovernanceSeam, ProjectDefinitionKind
from app.services.audit import change_detail, log_event
from app.services.project_hierarchy import get_project_chain_ids
from app.services.rbac import MANAGE_PROJECT_LIFECYCLES

LIFECYCLE_KIND = "lifecycle"
STAGE_WORKFLOW_KIND = "stage_workflow"
AUDIT_ENTITY_TYPE = "project_definition_sharing"
SKIP_ITEM = "step_skipping"
#: The one item key of a kind that is inherited as a whole.
WHOLE = "set"


def _lifecycle_owned(db: Session, project_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, frozenset[str]]:
    """The record types each project chose lifecycle states for, with `SKIP_ITEM` where it chose about skipping."""
    found: dict[uuid.UUID, set[str]] = {}
    for project_id, artefact_type in db.execute(  # query-order-ok: fills sets keyed by project
        select(ProjectLifecycleSetting.project_id, ProjectLifecycleSetting.artefact_type)
        .where(ProjectLifecycleSetting.project_id.in_(project_ids))
    ).tuples():
        found.setdefault(project_id, set()).add(artefact_type)
    for project_id in db.scalars(  # query-order-ok: fills sets keyed by project
        select(ProjectLifecycleSkipSetting.project_id).where(ProjectLifecycleSkipSetting.project_id.in_(project_ids))
    ):
        found.setdefault(project_id, set()).add(SKIP_ITEM)
    return {project_id: frozenset(items) for project_id, items in found.items()}


def _lifecycle_label(item: str) -> str:
    """The record type's name, or the rule on skipping steps."""
    if item == SKIP_ITEM:
        return "Step skipping"
    found = registry.get_lifecycles().get(item)
    return item if found is None else found[1].label


def _workflows_owned(db: Session, project_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, frozenset[str]]:
    """The projects that have stage workflows of their own."""
    ids = db.scalars(select(StageWorkflow.project_id).where(StageWorkflow.project_id.in_(project_ids)).distinct())
    return {project_id: frozenset({WHOLE}) for project_id in ids if project_id is not None}


def whole_label(item: str) -> str:
    """The item label of a kind inherited as a whole: none."""
    return ""


CORE_KINDS = (
    ProjectDefinitionKind(
        key=LIFECYCLE_KIND, label="lifecycle settings", share_permission=MANAGE_PROJECT_LIFECYCLES,
        owned=_lifecycle_owned, item_label=_lifecycle_label,
    ),
    ProjectDefinitionKind(
        key=STAGE_WORKFLOW_KIND, label="stage workflows", share_permission=None,
        owned=_workflows_owned, item_label=whole_label,
    ),
)


def kinds() -> dict[str, ProjectDefinitionKind]:
    """Every registered kind by key: core's first, then each module's in registry order."""
    found = {kind.key: kind for kind in CORE_KINDS}
    for _module_key, kind in registry.get_module_definition_kinds():
        found.setdefault(kind.key, kind)
    return found


def get_kind(key: str) -> ProjectDefinitionKind:
    """A registered kind.

    Raises:
        HTTPException: 404 for an unknown kind.
    """
    found = kinds().get(key)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown kind of project policy.")
    return found


@registry.scoped_memo
def _project_definition_policy(db: Session, project_id: uuid.UUID) -> DefinitionPolicy | None:
    """The first answer of the modules on for the project's organisation, or `None` when none limits anything there."""
    resolvers = registry.get_policy_resolvers(GovernanceSeam.PROJECT_DEFINITION)
    if not resolvers:
        return None
    organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
    if organization_id is None:
        return None
    for module_key, resolver in resolvers:
        if resolver.resolve_project is None or not registry.is_module_enabled(db, organization_id, module_key):
            continue
        policy = resolver.resolve_project(db, project_id)
        if isinstance(policy, DefinitionPolicy):
            return policy
    return None


def restriction(db: Session, project_id: uuid.UUID, kind: str) -> DefinitionRestriction | None:
    """Why the project may not define the kind, or `None` when it may.

    Args:
        db: Active session (read only).
        project_id: The project.
        kind: A registered kind key.
    """
    policy = _project_definition_policy(db, project_id)
    return None if policy is None else policy.restricted.get(kind)


def excluded_owners(db: Session, project_id: uuid.UUID, kind: str) -> frozenset[uuid.UUID]:
    """The members of the project's chain (itself and its parents) whose own rows of the kind take no effect, because
    they may not define it. Unlike `effective_chain`, whether the project inherits is not asked: a kind that reaches
    child projects by its own targets (a project's profiles) binds them whatever they may define.

    Args:
        db: Active session (read only).
        project_id: The project.
        kind: A registered kind key.
    """
    policy = _project_definition_policy(db, project_id)
    return frozenset() if policy is None else policy.excluded.get(kind, frozenset())


def may_define(db: Session, project_id: uuid.UUID, kind: str) -> bool:
    """Whether the project's own policy of the kind takes effect."""
    return restriction(db, project_id, kind) is None


def refusal_message(kind: str, found: DefinitionRestriction) -> str:
    """The refusal of a project write of a disallowed kind."""
    return (
        f"The organisation does not allow this project to define its own {get_kind(kind).label} "
        f"(decided by {found.decided_by}), so it cannot be added or changed."
    )


def require_may_define(db: Session, project: Project, kind: str) -> None:
    """Refuses a write of the project's own policy of a kind it may not define. Removing it needs no such check.

    Raises:
        HTTPException: 409 naming what decided.
    """
    found = restriction(db, project.id, kind)
    if found is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, refusal_message(kind, found))


def _withheld(db: Session, project_ids: Collection[uuid.UUID], kind: str) -> set[uuid.UUID]:
    """The given projects that do not share the kind with their children."""
    if not project_ids:
        return set()
    return set(db.scalars(
        select(ProjectDefinitionWithheld.project_id).where(
            ProjectDefinitionWithheld.project_id.in_(project_ids), ProjectDefinitionWithheld.kind == kind,
        )
    ))


def effective_chain(db: Session, project_id: uuid.UUID, kind: str) -> list[uuid.UUID]:
    """The projects whose own rows of the kind take effect for `project_id`, nearest first.

    Args:
        db: Active session (read only).
        project_id: The project.
        kind: A registered kind key.

    Returns:
        The project's chain (itself first) without the members that may not define the kind. A project that may not
        define it is never in its own chain; its parents are in it only when it may inherit, and then only those that
        share. Callers compare an owner's id with the project's, never its position.
    """
    chain = get_project_chain_ids(db, project_id)
    policy = _project_definition_policy(db, project_id)
    if policy is None:
        return chain
    found = policy.restricted.get(kind)
    withheld = _withheld(db, chain[1:], kind) if found is not None and found.inherit else set()
    return chain_in_effect(chain, project_id, policy, kind, withheld)


def chain_in_effect(
    chain: Sequence[uuid.UUID], project_id: uuid.UUID, policy: DefinitionPolicy, kind: str, withheld: Collection[uuid.UUID],
) -> list[uuid.UUID]:
    """The rule behind `effective_chain`, for a caller that holds the chain, the policy and the withholding projects of
    many projects at once.

    Args:
        chain: The project's chain, itself first.
        project_id: The project.
        policy: What limits it and which members of its chain may not define each kind.
        kind: A registered kind key.
        withheld: The projects that do not share the kind with their children.
    """
    excluded = policy.excluded.get(kind, frozenset())
    found = policy.restricted.get(kind)
    if found is None:
        return [owner for owner in chain if owner not in excluded]
    if not found.inherit:
        return []
    return [owner for owner in chain if owner != project_id and owner not in excluded and owner not in withheld]


def withheld_by_kind(db: Session, project_ids: Collection[uuid.UUID]) -> dict[str, set[uuid.UUID]]:
    """`{kind: projects that do not share it}` among the given projects, in one read."""
    found: dict[str, set[uuid.UUID]] = {}
    if project_ids:
        for kind, project_id in db.execute(  # query-order-ok: fills sets keyed by kind
            select(ProjectDefinitionWithheld.kind, ProjectDefinitionWithheld.project_id)
            .where(ProjectDefinitionWithheld.project_id.in_(project_ids))
        ).tuples():
            found.setdefault(kind, set()).add(project_id)
    return found


def is_shared(db: Session, project_id: uuid.UUID, kind: str) -> bool:
    """Whether the project shares the kind with child projects that may not define their own."""
    return not _withheld(db, [project_id], kind)


def set_shared(db: Session, *, project: Project, kind: str, shared: bool, actor_id: uuid.UUID) -> None:
    """Sets whether the project shares a kind, recording one audit event (flushed, not committed). Setting the current
    value records nothing.

    Raises:
        HTTPException: 404 for an unknown kind.
    """
    get_kind(kind)
    row = db.scalar(
        select(ProjectDefinitionWithheld).where(
            ProjectDefinitionWithheld.project_id == project.id, ProjectDefinitionWithheld.kind == kind,
        )
    )
    if shared == (row is None):
        return
    if row is None:
        db.add(ProjectDefinitionWithheld(project_id=project.id, kind=kind))
    else:
        db.delete(row)
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=project.id, action="updated", actor_id=actor_id,
        organization_id=project.organization_id, project_id=project.id, organization_control=True,
        detail=change_detail({"shared": not shared}, {"shared": shared}, kind=kind),
    )
    db.flush()


@dataclass(frozen=True)
class KindStatus:
    """A project's position on one kind of policy.

    Attributes:
        kind: The registered kind.
        restriction: Why the project may not define it, or `None` when it may.
        has_own: Whether the project holds rows of its own.
        shared: Whether child projects that may not define their own can inherit its rows.
    """

    kind: ProjectDefinitionKind
    restriction: DefinitionRestriction | None
    has_own: bool
    shared: bool


def controlled(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether anything on for the organisation can limit what its projects define."""
    return any(
        registry.is_module_enabled(db, organization_id, module_key)
        for module_key, _ in registry.get_policy_resolvers(GovernanceSeam.PROJECT_DEFINITION)
    )


def has_children(db: Session, project_id: uuid.UUID) -> bool:
    """Whether any project is nested under this one."""
    return db.scalar(select(Project.id).where(Project.parent_project_id == project_id).limit(1)) is not None


def project_status(db: Session, project: Project) -> list[KindStatus]:
    """The project's position on every registered kind, in registration order."""
    registered = kinds()
    withheld = set(db.scalars(
        select(ProjectDefinitionWithheld.kind).where(ProjectDefinitionWithheld.project_id == project.id)
    ))
    return [
        KindStatus(
            kind=kind, restriction=restriction(db, project.id, key),
            has_own=bool(kind.owned(db, [project.id]).get(project.id)), shared=key not in withheld or not kind.inheritable,
        )
        for key, kind in registered.items()
    ]


def inactive_warnings(db: Session, project: Project) -> list[str]:
    """A message per kind of which the project holds rows that take no effect, for an import to report."""
    return [
        f"The project's own {entry.kind.label} were kept but are not in effect: "
        f"{entry.restriction.decided_by} does not allow this project to define them."
        for entry in project_status(db, project) if entry.restriction is not None and entry.has_own
    ]


def export_project(db: Session, project: Project) -> list[str]:
    """The kinds the project does not share, as a bundle entry."""
    return sorted(db.scalars(
        select(ProjectDefinitionWithheld.kind).where(ProjectDefinitionWithheld.project_id == project.id)
    ))


def import_project(db: Session, project: Project, entries: object, warn: Callable[[str], None]) -> None:
    """Applies a bundle's sharing choices; a kind not registered here is reported and skipped. Not committed."""
    registered = kinds()
    wanted = {str(entry) for entry in entries} if isinstance(entries, list) else set()
    current = set(export_project(db, project))
    for kind in sorted(wanted):
        if kind not in registered:
            warn(f"The sharing choice for {kind!r} was not imported: unknown kind of project policy.")
        elif kind not in current:
            db.add(ProjectDefinitionWithheld(project_id=project.id, kind=kind))
    db.flush()


def copy_project(db: Session, source: Project, target: Project) -> None:
    """Copies `source`'s sharing choices to `target` (a project made from a template)."""
    import_project(db, target, export_project(db, source), lambda _message: None)


def labels() -> Mapping[str, str]:
    """Each registered kind's label."""
    return {key: kind.label for key, kind in kinds().items()}
