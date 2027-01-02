"""
Module: modules.seams

Contracts for the registration points a module uses to take part in core behaviour it does not own: a permission atom
it contributes, the sub-type of a record, a review schedule, a pre-baseline check, a policy for one of the core
engine seams (lifecycle move, approval check, review, baseline check), a table of policy rows a governance profile
can own, and the kinds of policy a project defines for itself with what limits that.

Responsibilities:
- Define the frozen dataclasses `ModuleDefinition` carries (`administrative_permissions`, `record_subtypes`,
  `review_adapters`, `baseline_check_providers`, `policy_resolvers`, `profile_contributors`, `health_providers`,
  `rule_condition_fields`, `rule_target_conditions`, `record_list_filters`, `record_column_contributors`,
  `managed_group_providers`, `definition_kinds`, `shell_reads`, `record_page_reads`, `job_kinds`,
  `record_expectation_providers`);
  `registry.py` merges them
  and `services.governance_seams` resolves them for a project.

Design decisions:
- Each seam lives in core `services/` with the type's own behaviour as the built-in default; a module only registers what
  applies on top, so a project whose module is off behaves exactly as before and core never imports a module.
- A registration may name a `sub_component` of its own module: it applies to a project only while that sub-component is
  effective (`registry.is_module_subcomponent_enabled`), so switching a part off removes its contribution.
- A contract holds only what every registrant needs now; a seam's phase extends it when it builds the seam.
- This file imports no registry code (the registry imports it), so it cannot create an import cycle.

Dependencies: SQLAlchemy `Session` for the callable signatures and `app.models.enums` for the role vocabulary.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import IO, TYPE_CHECKING, Any, Literal

from sqlalchemy.orm import Session

from app.models.enums import OrgRole, ProjectRole
from app.schemas.principal import PrincipalRef

if TYPE_CHECKING:
    from app.models.generated_report import GeneratedReport
    from app.models.organization import Organization
    from app.models.project import Project
    from app.models.user import User

_ATOM_KEY = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class ModuleAdministrativePermission:
    """One administrative permission atom a module contributes (a bare key such as `manage_project_governance`, with no
    artefact type or level), added to the vocabulary `services.permissions.get_all_permissions` offers and resolved by
    `services.rbac.get_effective_permissions`.

    Attributes:
        key: The atom's stable bare key: lower-case words joined by underscores, unique across every module and distinct
            from the core `ADMINISTRATIVE_PERMISSIONS`. It is stored in custom role grants, so it never changes.
        label: Formal display name for the permission picker.
        org_roles: Organisation roles that hold the atom in their organisation (organisation administrators by default,
            as for the core atoms). It applies in every project of the organisation.
        project_roles: Project roles that hold the atom in their own project.

    Raises:
        ValueError: If `key` is not a bare lower-case key.
    """

    key: str
    label: str
    org_roles: tuple[OrgRole, ...] = (OrgRole.ORG_ADMIN,)
    project_roles: tuple[ProjectRole, ...] = ()

    def __post_init__(self) -> None:
        if not _ATOM_KEY.match(self.key):
            raise ValueError(f"Administrative permission key {self.key!r} must be lower-case words joined by underscores.")


class GovernanceSeam(str, Enum):
    """The core engine seams a module's policy can take part in. The set is closed because each seam is core code
    (`services.lifecycles.check_move`, the approval check, the review engine, the baseline check, the stage workflow choice,
    `services.project_definitions`: whether a project's own policy of a kind takes effect, and
    `services.configuration_requirements`: the modules and configuration checks a project is required to have, and
    `services.link_gate`: whether a link that is being made may be made)."""

    LIFECYCLE = "lifecycle"
    APPROVAL = "approval"
    REVIEW = "review"
    BASELINE = "baseline"
    STAGE_WORKFLOW = "stage_workflow"
    PROJECT_DEFINITION = "project_definition"
    LINK_REVIEW = "link_review"
    CONFIGURATION_REQUIREMENTS = "configuration_requirements"
    LINK = "link"


@dataclass(frozen=True)
class ProjectDefinitionKind:
    """One kind of policy a project defines for itself (`ModuleDefinition.definition_kinds`; core kinds in
    `services.project_definitions`).

    Attributes:
        key: Stable identifier, unique across core and every module.
        label: Formal name of the kind, lower case, for messages ("approval policy").
        share_permission: The permission atom that changes whether child projects may inherit the project's rows of the
            kind; `None` when managing the project is the right.
        owned: `owned(db, project_ids)` returns `{project id: item keys}` of the rows of the kind each project holds
            itself. A project with several independent items (one per record type) returns one key per item; a kind that
            is inherited as a whole returns one fixed key. It reads in a fixed number of statements.
        item_label: `item_label(key)` returns the display name of an item, or `""` for a kind inherited as a whole.
        inheritable: Whether a project that may not define the kind can take a parent's rows of it. `False` for a kind
            that reaches child projects by its own targets (a project's profiles), where neither the organisation's
            `inherit` choice nor a parent's sharing choice applies.
    """

    key: str
    label: str
    share_permission: str | None
    owned: Callable[[Session, Collection[uuid.UUID]], Mapping[uuid.UUID, frozenset[str]]]
    item_label: Callable[[str], str]
    inheritable: bool = True


@dataclass(frozen=True)
class DefinitionRestriction:
    """Why a project may not define one kind of policy, and what it takes from its parents instead.

    Attributes:
        decided_by: What says so, in formal words ("the organisation setting").
        inherit: Whether the project still takes the rows of the nearest parent project that shares them.
    """

    decided_by: str
    inherit: bool = False


@dataclass(frozen=True)
class DefinitionPolicy:
    """The answer of `GovernanceSeam.PROJECT_DEFINITION` for one project (`services.project_definitions` reads it).

    Attributes:
        restricted: `{kind: restriction}` for the kinds the project may not define.
        excluded: `{kind: project ids}`: the projects of the project's chain (itself and its parents) that may not define
            the kind, so their stored rows of it take no effect.
    """

    restricted: Mapping[str, DefinitionRestriction] = field(default_factory=dict)
    excluded: Mapping[str, frozenset[uuid.UUID]] = field(default_factory=dict)


@dataclass(frozen=True)
class StaleRule:
    """What the profiles that apply to a project ask for stale records of one type (or of every type): the thresholds
    after which a record in a working state is reminded about and abandoned (`services.stale_policy`).

    Attributes:
        remind_after_days: Whole days without activity before the reminder, or `None` for none from any profile.
        abandon_after_days: Whole days without activity before the automatic abandon, or `None` for none.
        post_comment: Whether any profile also asks for the reminder to be posted as a comment.
        abandon_reason_id: The end reason of the first profile (in precedence order) that names one, or `None`.
        sources: The names of the profiles that contributed, in precedence order.
    """

    remind_after_days: int | None = None
    abandon_after_days: int | None = None
    post_comment: bool = False
    abandon_reason_id: uuid.UUID | None = None
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class LifecyclePolicy:
    """What governance policy adds to a project's lifecycles: the answer of `GovernanceSeam.LIFECYCLE`
    (`services.lifecycles` reads it for every type and for the rule on skipping steps).

    Attributes:
        required: `{artefact type: {state: names of the profiles that require it}}`. A required state binds the project
            like an organisation's requirement: it cannot be turned off. Policies of several profiles are merged by
            union, so one profile never relaxes another.
        skip_forbidden_by: Names of the profiles that forbid skipping steps; any one forbids it for the project.
        reinstate_window_days: The shortest reinstate window any applicable profile sets (`0` means never), or `None` when
            none sets one; the shortest wins, so a profile can only shorten what another source allows.
        stale: `{record type or "*": StaleRule}` merged over the applicable profiles (the shortest threshold wins, so a
            profile can only shorten what another source allows); `"*"` is the rule for every type without its own.
    """

    required: Mapping[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)
    skip_forbidden_by: tuple[str, ...] = ()
    reinstate_window_days: int | None = None
    stale: Mapping[str, StaleRule] = field(default_factory=dict)


@dataclass(frozen=True)
class StageWorkflowPolicy:
    """What governance policy asks of the stage workflows a project may use: the answer of `GovernanceSeam.STAGE_WORKFLOW`
    (`services.stage_workflows` reads it when it lists the project's workflows and picks the one a new stage starts in).

    Attributes:
        default_workflow_id: The organisation workflow new stages start in when none is chosen: the first source in
            precedence order that names one. Existing stages are never moved.
        required: `{workflow id: names of the profiles requiring it}`. A required workflow is always one the project may
            use and cannot be hidden. Policies of several profiles are merged by union, so one never removes another's.
        restricted_by: Names of the profiles that limit the project to the required workflows; any one limits it, so the
            project may then create stages and change workflow only within them.
    """

    default_workflow_id: uuid.UUID | None = None
    required: Mapping[uuid.UUID, tuple[str, ...]] = field(default_factory=dict)
    restricted_by: tuple[str, ...] = ()


@dataclass(frozen=True)
class ApproverRole:
    """A role named by policy: one more way to satisfy a record type's approval check, or a role a required group holds.

    Attributes:
        kind: `project` (a fixed project role such as `project_manager`), `module` (a role a module contributes, with the
            key written `<module key>:<role key>`) or `custom` (an organisation's custom role, with the key its id).
        key: The role within its kind.
    """

    kind: Literal["project", "module", "custom"]
    key: str


@dataclass(frozen=True)
class RequiredGroup:
    """A group a module requires one project to hold, with the roles it holds there
    (`services.managed_grants` grants them and locks them).

    Exactly one of `org_group_id` and `group_name` is set.

    Attributes:
        requirement_id: The module's requirement, stable while the requirement exists.
        source_id: What the requirement belongs to (for example a governance profile); a requirement removed and added
            back under the same name within the same source finds its project group again.
        source_name: The source's name, shown to people beside the locked group.
        roles: The roles the group holds; each is granted only while it is available in the project.
        org_group_id: An existing organisation group of the project's organisation.
        group_name: The name of a project group the requirement defines; members are the project's to manage.

    Raises:
        ValueError: If not exactly one of `org_group_id` and `group_name` is set.
    """

    requirement_id: uuid.UUID
    source_id: uuid.UUID
    source_name: str
    roles: tuple[ApproverRole, ...]
    org_group_id: uuid.UUID | None = None
    group_name: str | None = None

    def __post_init__(self) -> None:
        if (self.org_group_id is None) == (self.group_name is None):
            raise ValueError("A required group names an organisation group or defines a project group, not both.")


@dataclass(frozen=True)
class ResolvedRequirement:
    """A requirement found again from the portable reference a project bundle carries.

    Attributes:
        requirement_id: The requirement.
        source_id: What it belongs to.
        group_name: The project group name it asks for.
    """

    requirement_id: uuid.UUID
    source_id: uuid.UUID
    group_name: str


#: The key of `RequirementReach.future` that stands for every project and so covers any other key.
EVERY_PROJECT = "all"


@dataclass(frozen=True)
class RequirementReach:
    """Where a requirement gives its group roles, whatever is switched on or off today
    (`services.managed_grants.grant_authority` compares it before and after a change).

    Attributes:
        requirement_id: The requirement.
        roles: The roles the group holds.
        project_ids: The existing projects it reaches.
        future: Opaque keys of its open-ended reach, each of which brings in projects created later (`EVERY_PROJECT`
            covers the others); empty when no later project is reached without a further choice.
        future_excluded: Opaque keys of the parts of that open-ended reach that are left out.
    """

    requirement_id: uuid.UUID
    roles: tuple[ApproverRole, ...]
    project_ids: frozenset[uuid.UUID]
    future: frozenset[str] = frozenset()
    future_excluded: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ManagedGroupProvider:
    """Registers the groups a module requires projects to hold.

    Attributes:
        key: Stable identifier, unique within its module; the registry namespaces it as `<module_key>:<key>`.
        required_groups: `required_groups(db, project)` returns what the project must hold now; empty when the module,
            or the part that requires groups, is not in effect for the project.
        has_requirements: `has_requirements(db, organization_id)` says whether the organisation has any requirement,
            so reconciliation of an organisation with none costs one read.
        portable_ref: `portable_ref(db, requirement_id)` returns the reference a project bundle carries, or `None`.
        resolve_ref: `resolve_ref(db, project, reference)` finds the requirement a bundle reference names in the
            project's organisation, or `None`.
        names_requiring_org_group: `(db, org_group_id)` returns the names of the sources that require the organisation
            group, which cannot be deleted while any does.
        names_requiring_custom_role: `(db, custom_role_id)` returns the names of the sources whose required groups hold
            the custom role, which cannot be deleted while any does.
        reach: `reach(db, organization_id)` returns where each requirement of the organisation gives roles.
        authority_checked: `authority_checked(db, organization_id)` says whether the organisation has a person widen a
            requirement only where they may grant its roles themselves.
    """

    key: str
    required_groups: Callable[[Session, Any], Sequence[RequiredGroup]]
    has_requirements: Callable[[Session, uuid.UUID], bool]
    portable_ref: Callable[[Session, uuid.UUID], dict[str, str] | None]
    resolve_ref: Callable[[Session, Any, Mapping[str, Any]], ResolvedRequirement | None]
    names_requiring_org_group: Callable[[Session, uuid.UUID], list[str]]
    names_requiring_custom_role: Callable[[Session, uuid.UUID], list[str]]
    reach: Callable[[Session, uuid.UUID], Sequence[RequirementReach]]
    authority_checked: Callable[[Session, uuid.UUID], bool]


@dataclass(frozen=True)
class ApproverGroup:
    """A group named by an approval policy: its effective members may approve.

    Attributes:
        kind: `org_group` (an organisation group) or `project_group` (a project's group).
        group_id: The group.
        name: Its name, for messages and screens.
    """

    kind: Literal["org_group", "project_group"]
    group_id: uuid.UUID
    name: str


@dataclass(frozen=True)
class ApprovalPolicy:
    """What governance policy says about the approval check of one record type in one project: the answer of
    `GovernanceSeam.APPROVAL` (`services.approval_policy` reads it at every approval path).

    Attributes:
        roles: Roles whose holders may approve the type.
        groups: Groups whose effective members may approve the type.
        only: `False`: the roles and groups are more approvers beside whoever the type's own check admits. `True`: nobody
            else may approve, so the type's own check and its `approve_baseline` permission no longer admit anyone; with no
            role and no group, nobody may. The approval separation rule applies either way.
        change_requests: With `only`, whether approving a change request that changes records of the type also needs the
            person to be one of these approvers.
    """

    roles: tuple[ApproverRole, ...] = ()
    groups: tuple[ApproverGroup, ...] = ()
    only: bool = False
    change_requests: bool = False


@dataclass(frozen=True)
class PolicyResolver:
    """A module's answer to "which policy applies" for one core seam.

    Attributes:
        seam: The seam it answers for.
        resolve: `resolve(db, project_id, artefact_type, subtype)` returns the seam's policy object for the type in the
            project, or `None` when the module has no policy there, in which case the next resolver or the type's built-in
            default applies. `subtype` names the record's sub-type (a requirement, decision or workflow type) or is `None`
            for the type as a whole; a seam whose policy does not differ by sub-type ignores it. It reads only and never
            commits. The policy object's shape belongs to the seam. Used by a seam that asks one type at a time (approval,
            review).
        sub_component: The sub-component of the registering module that must be effective in the project for the resolver
            to be asked; `None` means the whole module being on is enough.
        resolve_project: `resolve_project(db, project_id)` returns the seam's policy for the whole project (every type at
            once), or `None`. Used by a seam that reads all types in one pass (lifecycle), so the answer costs a fixed
            number of statements however many types are registered.
        may_apply: `may_apply(db, project_id, scope)` is a conservative test the engine makes before it resolves the policy
            on a path every write takes (`scope` names the path, `move` for a record moving forward). It returns `False`
            only when the module certainly holds no policy that could apply, from one statement at most and without
            checking that the module is on, so a project with no policy pays one statement instead of resolving the policy.
            `None` means the engine always resolves it.

    Raises:
        ValueError: If neither or both of `resolve` and `resolve_project` are given.
    """

    seam: GovernanceSeam
    resolve: Callable[[Session, uuid.UUID, str, str | None], Any | None] | None = None
    sub_component: str | None = None
    resolve_project: Callable[[Session, uuid.UUID], Any | None] | None = None
    may_apply: Callable[[Session, uuid.UUID, str], bool] | None = None

    def __post_init__(self) -> None:
        if (self.resolve is None) == (self.resolve_project is None):
            raise ValueError("A policy resolver gives exactly one of resolve and resolve_project.")


@dataclass(frozen=True)
class ApprovalGateDefinition:
    """A record type that has an approval gate but no lifecycle with a gated state (`ModuleDefinition.approval_gates`).

    Attributes:
        label: The type's singular display name.
        record_context: `record_context(db, record_id)` returns `(creator id, project id, organisation id)` of the record
            (the organisation id only for a record the organisation owns), or `None` when the record does not exist or
            has no creator to separate the approver from. It reads only.
    """

    label: str
    record_context: Callable[[Session, uuid.UUID], tuple[uuid.UUID, uuid.UUID | None, uuid.UUID | None] | None]


@dataclass(frozen=True)
class ReviewPolicy:
    """What governance policy adds to the review of one record type in one project: the answer of
    `GovernanceSeam.REVIEW` (`services.review_engine` reads it).

    Attributes:
        interval_days: The longest gap between two reviews, in days. A record's next review falls due no later than this
            many days after the last one (`review_engine.next_due_date`, `check_next_review_date`). `None` sets no
            interval, so each type keeps the schedule it has.
        lead_days: Days before the due date that the reminder is sent, for a record that sets no lead of its own. `None`
            leaves the project's default lead.
        default_owner: Who is reminded, and may record the review, for a record that has no reviewer of its own: a user or a
            group. `None` leaves the project managers as the fallback.
    """

    interval_days: int | None = None
    lead_days: int | None = None
    default_owner: PrincipalRef | None = None


@dataclass(frozen=True)
class LinkReviewRule:
    """One row of a link review policy: what happens to a link of one record type (the dependant, the record that holds
    the link) when the record at its other end leaves force.

    Attributes:
        artefact_type: The dependant's registered type, or `None` for every type.
        link_type_id: The link type the row covers, or `None` for every link type.
        review_required: A marked link blocks the dependant's approval and baselines until a person handles it.
        not_valid: A marked link is not counted by traceability rules and the record shows as incomplete.
        notify: Whether the dependant's owner and the project managers are told; `None` states nothing.
    """

    artefact_type: str | None = None
    link_type_id: uuid.UUID | None = None
    review_required: bool = False
    not_valid: bool = False
    notify: bool | None = None


@dataclass(frozen=True)
class LinkReviewEffect:
    """What applies to the marked links of one dependant type and link type.

    Attributes:
        review_required: Any matching row requires the review.
        not_valid: Any matching row stops the link counting.
        notify: The owner and managers are told: `True` unless a matching row says `False` and none says `True` (a project
            with no policy notifies).
    """

    review_required: bool = False
    not_valid: bool = False
    notify: bool = True


@dataclass(frozen=True)
class LinkReviewPolicy:
    """The answer of `GovernanceSeam.LINK_REVIEW` for a project: the merged rows of the profiles that apply and of the
    project's own policy (`services.link_review` reads it).

    Attributes:
        rules: Every row that applies; a policy only tightens, so the rows of every source are kept and combined by `effect`.
    """

    rules: tuple[LinkReviewRule, ...] = ()

    def effect(self, artefact_type: str, link_type_id: uuid.UUID | None) -> LinkReviewEffect:
        """What applies to a link of `link_type_id` held by a record of `artefact_type`.

        Args:
            artefact_type: The dependant's registered type.
            link_type_id: The link's type, `None` for an untyped link.

        Returns:
            The combined effect of every matching row.
        """
        review = invalid = False
        says: list[bool] = []
        for rule in self.rules:
            if rule.artefact_type not in (None, artefact_type) or rule.link_type_id not in (None, link_type_id):
                continue
            review = review or rule.review_required
            invalid = invalid or rule.not_valid
            if rule.notify is not None:
                says.append(rule.notify)
        return LinkReviewEffect(review, invalid, True if not says else any(says))


@dataclass(frozen=True)
class ProposedLink:
    """A link that is about to be made, as the `GovernanceSeam.LINK` guard reads it.

    Attributes:
        source_type: The registered type of the link's source record.
        source_id: The source record.
        source_project_id: The project that holds the source record.
        target_type: The registered type of the link's target record.
        target_id: The target record.
        target_project_id: The project that holds the target record (the source's project for a link within one project).
        link_type_id: The link type, `None` for an untyped link.
    """

    source_type: str
    source_id: uuid.UUID
    source_project_id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    target_project_id: uuid.UUID
    link_type_id: uuid.UUID | None


@dataclass(frozen=True)
class BlockingRecord:
    """A record that stands in the way of a refused action: one a rule counts against its limit, or one a rule does not count
    because it does not meet the rule's condition at the other end of a link.

    Attributes:
        artefact_type: The record's registered type.
        artefact_id: The record's id.
        reason: Formal phrase that completes "The record ..." (`is not approved`, `counts towards the limit`).
    """

    artefact_type: str
    artefact_id: uuid.UUID
    reason: str


@dataclass(frozen=True)
class LinkRefusal:
    """Why a `LinkGuard` refuses a link.

    Attributes:
        message: The sentence returned to the person; it names the policy and never another record.
        log: Keys and counts the application log records for the refusal (an id of the policy, the count and its limit),
            never record content.
        check_name: The policy's name, shown beside the refusal.
        record: `(type, id)` of the record the policy judged (one end of the link), or `None`.
        blockers: The records that stand in the way. The gate names only those the person may read.
    """

    message: str
    log: Mapping[str, str | int] = field(default_factory=dict)
    check_name: str = ""
    record: tuple[str, uuid.UUID] | None = None
    blockers: tuple[BlockingRecord, ...] = ()


@dataclass(frozen=True)
class LinkGuard:
    """The answer of `GovernanceSeam.LINK` for a project: whether a link being made may be made (`services.link_gate`
    reads it). The check runs in two steps because a rule that limits a count can be judged only by comparing the count
    before the link with the count after it.

    Attributes:
        before: `before(db, project_id, link)` reads what the link could break for the records of `link` that `project_id`
            holds, before the link exists. It returns an opaque snapshot, or `None` when nothing the module governs applies
            to those records, in which case `refusal` is not called. It only reads.
        refusal: `refusal(db, project_id, link, snapshot)` is called once the link exists (flushed, not
            committed) and returns the refusal, or `None` to allow it. It only reads.
    """

    before: Callable[[Session, uuid.UUID, ProposedLink], Any | None]
    refusal: Callable[[Session, uuid.UUID, ProposedLink, Any], LinkRefusal | None]


@dataclass(frozen=True)
class DueReview:
    """One record whose review falls due.

    Attributes:
        artefact_id: The record's id.
        due_on: The calendar date the review is due.
        owner: The record's own reviewer, or `None` when it has none.
    """

    artefact_id: uuid.UUID
    due_on: date
    owner: PrincipalRef | None = None


@dataclass(frozen=True)
class ReviewReminder:
    """One record whose review reminder may still have to be sent for its current due date.

    Attributes:
        artefact_id: The record's id.
        project_id: The project that holds the record, `None` for a record the organisation owns (then `organization_id`
            is set, no review policy applies and no project default lead is read).
        due_on: The calendar date the review is due.
        title: The record's name, shown in the notification title.
        code: The record's code as it reads outside its project (qualified), shown in the notification body.
        owner: The record's own reviewer, or `None` when it has none.
        lead_days: The record's own reminder lead in days, or `None` to follow the policy and the project.
        organization_id: The organisation of a record with no project.
        entity: The `(entity type, entity id)` a notification opens, when it is not the record itself (a review of a
            standard opens the standard).
        reminded_for: The due date the "due" reminder was last sent for, or `None`. The engine sends no second "due"
            reminder for the same date.
        overdue_reminded_for: The due date the "overdue" reminder was last sent for, or `None`. Used only by a type that
            sets `ReviewAdapter.overdue_notification_type`.
        kind: `"due"` or `"overdue"` when the adapter itself says which reminder this is, `None` to let the engine infer it
            from `due_on` (a date that has passed is overdue, for a type with an overdue notification). A row with two
            dates yields two reminders, each with its own `due_on` and `kind`; an `"overdue"` one is sent only once its date
            has passed and has no lead window.
        detail: Text the adapter's own `message` shows (a schedule range); the engine's wording ignores it.
    """

    artefact_id: uuid.UUID
    project_id: uuid.UUID | None
    due_on: date
    title: str
    code: str
    owner: PrincipalRef | None = None
    lead_days: int | None = None
    organization_id: uuid.UUID | None = None
    entity: tuple[str, str] | None = None
    reminded_for: date | None = None
    overdue_reminded_for: date | None = None
    kind: Literal["due", "overdue"] | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        if self.project_id is None and self.organization_id is None:
            raise ValueError("A reminder of a record with no project names its organisation.")


@dataclass(frozen=True)
class ReminderMark:
    """One reminder the engine has sent, for the adapter to record.

    Attributes:
        artefact_id: The record's id.
        due_on: The due date the reminder was sent for.
        overdue: `True` for the "overdue" reminder, `False` for the "due" one.
    """

    artefact_id: uuid.UUID
    due_on: date
    overdue: bool = False


@dataclass(frozen=True)
class ReviewAdapter:
    """How the review engine reads one artefact type's review schedule.

    Attributes:
        schedule: `review_record` when a review is a separate row and the record leaves the due list because a review
            dated on or after the due date exists (requirements); `next_review_date` when completing a review writes
            the record's next review date (risks). The engine supports both.
        due_reviews: `due_reviews(db, project_id, as_of)` returns the project's records whose review is due on or before
            `as_of`, oldest first. It reads only.
        pending_reminders: `pending_reminders(db)` returns, across every project, the records whose reminder may still
            have to be sent for their current due date and that are open to review (not archived or closed). It reads
            only. `None` leaves the type's own sweep in charge of its reminders.
        mark_reminded: `mark_reminded(db, marks, when)` records each reminder the engine sent. It flushes and never
            commits.
        notification_type: The registered notification type of the "due" reminder; required with `pending_reminders`.
        overdue_notification_type: The registered notification type of a separate "overdue" reminder, sent once per due
            date once the date has passed. `None` sends the "due" reminder throughout (requirements).
        message: `message(reminder, overdue)` returns the notification `(title, body)` of a reminder. `None` uses the
            engine's wording.
        fallback_recipients: `fallback_recipients(db, reminder)` returns who is reminded when the record has no reviewer
            and the policy names no default owner. `None` falls back to the project managers.
        also_notify: `also_notify(db, reminder)` returns people told of every reminder in addition to the reviewer, the
            default owner or the fallback (Compliance: its officers). `None` adds nobody.
        default_lead_days: The type's own reminder lead, used in place of the project's default lead when neither the
            record nor the policy sets one. `None` follows the project's default.
        project_lead_days: `project_lead_days(db, project_id)` returns the project's lead for this type (a schedule's own
            setting), used in place of the project's default review lead; the policy's lead still overrides it. Cannot be
            combined with `default_lead_days`.
        reminder_day: `reminder_day(now, kind)` returns the calendar day a reminder of that kind is compared with, given the
            sweep's instant. `None` compares with the UTC date. A type whose dates are in the planner's own day uses it to
            judge "due" against the latest day anywhere and "overdue" against the earliest.
        sub_component: The sub-component of the registering module that must also be effective in a project for the
            adapter to apply; `None` means the module being on is enough.
    """

    schedule: Literal["review_record", "next_review_date"]
    due_reviews: Callable[[Session, uuid.UUID, date], Sequence[DueReview]]
    pending_reminders: Callable[[Session], Sequence[ReviewReminder]] | None = None
    mark_reminded: Callable[[Session, Sequence[ReminderMark], datetime], None] | None = None
    notification_type: str | None = None
    overdue_notification_type: str | None = None
    message: Callable[[ReviewReminder, bool], tuple[str, str]] | None = None
    fallback_recipients: Callable[[Session, ReviewReminder], set[uuid.UUID]] | None = None
    also_notify: Callable[[Session, ReviewReminder], set[uuid.UUID]] | None = None
    default_lead_days: int | None = None
    project_lead_days: Callable[[Session, uuid.UUID], int | None] | None = None
    reminder_day: Callable[[datetime, Literal["due", "overdue"]], date] | None = None
    sub_component: str | None = None

    def __post_init__(self) -> None:
        reminding = (self.pending_reminders, self.mark_reminded, self.notification_type)
        if any(x is None for x in reminding) and any(x is not None for x in reminding):
            raise ValueError("A review adapter gives pending_reminders, mark_reminded and notification_type together.")
        if self.pending_reminders is None and any(
            x is not None
            for x in (
                self.overdue_notification_type, self.message, self.fallback_recipients, self.also_notify,
                self.default_lead_days, self.project_lead_days, self.reminder_day,
            )
        ):
            raise ValueError("A review adapter that sends no reminders cannot set reminder options.")
        if self.default_lead_days is not None and self.project_lead_days is not None:
            raise ValueError("A review adapter sets default_lead_days or project_lead_days, not both.")


@dataclass(frozen=True)
class ReviewDateSchedule:
    """A record type that can be given a review date, kept in the shared `record_reviews` table
    (`services.record_reviews`), with the review engine's adapter built for it.

    Attributes:
        closed_statuses: Further statuses (a working state) in which no review is due and no reminder is sent. A state of
            an end kind (`LifecycleDefinition.state_kinds`) is always closed; an archived record is never reminded either.

    The sub-component that serves the type (`registry.subcomponent_serving`) must also be effective in a project for the
    review date to apply.
    """

    closed_statuses: frozenset[str] = frozenset()


@dataclass(frozen=True)
class BaselinePolicy:
    """What governance policy asks of a project's baselines and approvals: the answer of `GovernanceSeam.BASELINE`
    (`services.baseline` reads it before a baseline is written or a record is approved).

    Attributes:
        stage_checks: Namespaced keys (`<module key>:<check key>`) of the checks that run before a stage baseline, the one
            written when a stage enters a locked phase, whether a person or the review deadline moved it.
        manual_checks: The keys of the checks that run before a manual baseline.
        manual_approval_checks: The keys of the checks that run when a person approves one record.
        automated_approval_checks: The keys of the checks that run, beside `stage_checks`, when the product approves a
            stage itself because its review deadline passed.
        move_checks: The keys of the checks that run when a record moves forward on its state path (submitted for review,
            approved or any later step). Only a provider with `BaselineCheckProvider.at_moves` runs there.
        notify_managers: Whether the project's managers are told when the automatic approval of a stage is refused by a
            check (the review-deadline sweep, which retries daily).
        A check key names a registered `BaselineCheckProvider`; one that is not registered or not in effect for the project
        is skipped. The checks of several sources are merged by union, so no source relaxes another.
    """

    stage_checks: tuple[str, ...] = ()
    manual_checks: tuple[str, ...] = ()
    manual_approval_checks: tuple[str, ...] = ()
    automated_approval_checks: tuple[str, ...] = ()
    move_checks: tuple[str, ...] = ()
    notify_managers: bool = True

    def checks_for(self, kind: Literal["stage", "manual", "approval", "move"], *, automated: bool = False) -> tuple[str, ...]:
        """The check keys that run before a baseline of `kind`, before a person's approval of a record (`approval`) or when a
        record moves forward on its state path (`move`). `automated` marks a stage baseline taken by the review deadline,
        which also runs the automated approval checks."""
        if kind == "move":
            return self.move_checks
        if kind == "approval":
            return self.manual_approval_checks
        if kind == "manual":
            return self.manual_checks
        if automated:
            return tuple(sorted({*self.stage_checks, *self.automated_approval_checks}))
        return self.stage_checks


@dataclass(frozen=True)
class BaselineCheckContext:
    """What a baseline check is told about the baseline being written or the approval being made.

    Attributes:
        project_id: The project.
        kind: `stage` (a stage entering a locked phase, which is itself the approval act for drafts), `manual`,
            `approval` (one person approving one record; no baseline is written) or `move` (one record moving forward on
            its state path; no baseline is written and `actor_id` is `None`).
        actor_id: The person who triggered it (a project manager standing in for the product when `automated`).
        automated: The product is approving a stage because its review deadline passed.
        target_state: For a `move`, the state the record is moving to; `None` otherwise.
    """

    project_id: uuid.UUID
    kind: Literal["stage", "manual", "approval", "move"]
    actor_id: uuid.UUID | None
    automated: bool = False
    target_state: str | None = None


@dataclass(frozen=True)
class BaselineCheckFailure:
    """One reason a baseline is refused.

    Attributes:
        artefact_type: The failing record's registered type.
        artefact_id: The failing record's id.
        check_key: The `BaselineCheckProvider.key` that failed.
        message: Formal sentence naming what is missing; carries no personal data and does not repeat the code.
        code: The record's own code (`REQ-001`), shown beside the message; empty for a record with none.
        blockers: The records that stand in the way of the failing record meeting the check; the refusal names only those
            the person may read.
    """

    artefact_type: str
    artefact_id: uuid.UUID
    check_key: str
    message: str
    code: str = ""
    blockers: tuple[BlockingRecord, ...] = ()


@dataclass(frozen=True)
class BaselineCheckProvider:
    """A check run before a baseline is taken. One failing check refuses the whole baseline, listing every failure.

    Attributes:
        key: Stable identifier, unique within its module; the registry namespaces it as `<module_key>:<key>`.
        name: Formal display name shown where a failure is listed.
        artefact_types: The registered types the check inspects, so a baseline that holds none of them skips it. Empty
            means every type the baseline holds (a check that reads each type through its own record table).
        check: `check(db, context, record_ids)` takes the baseline's records of `artefact_types` keyed by type and returns
            every failure. It reads only and never commits.
        sub_component: As `PolicyResolver.sub_component`.
        at_moves: Whether the check can also run when one record moves forward on its state path (`context.kind == "move"`,
            no actor, one record). A check that needs a baseline's whole record set leaves it `False`.
        runs_at_moves: `(db, project_id) -> bool` for a check whose own settings ask it to run at a move, whatever the
            project's baseline policy runs there (`at_moves` is then `True`). It is asked only when the module's
            `GovernanceSeam.BASELINE` resolver answers `may_apply` for `move`, so that answer covers those settings too.
    """

    key: str
    name: str
    artefact_types: tuple[str, ...]
    check: Callable[[Session, BaselineCheckContext, dict[str, Sequence[uuid.UUID]]], Sequence[BaselineCheckFailure]]
    sub_component: str | None = None
    at_moves: bool = False
    runs_at_moves: Callable[[Session, uuid.UUID], bool] | None = None


@dataclass(frozen=True)
class ProfileContributor:
    """A table of policy rows a governance profile can own, so the profile screens, counts and bundles need no per-table
    code.

    The table carries a `profile_id` column (a foreign key to `governance_profiles.id` with `ON DELETE CASCADE`, so
    deleting a profile removes its rows) beside its own columns; a row with no profile belongs to a project.

    Attributes:
        key: Stable identifier, unique within its module; the registry namespaces it as `<module_key>:<key>`.
        name: Formal display name of the kind of policy shown beside a profile (for example "Approval policies").
        count_rows: `count_rows(db, profile_ids)` returns the number of rows each profile holds, keyed by profile id
            (a profile with none may be absent). It reads in bulk.
        export_rows: `export_rows(db, profile_id)` returns the profile's rows as JSON-serialisable bundle entries,
            ordered stably, referring to other records by portable key.
        import_rows: `import_rows(db, profile_id, rows, warn)` writes bundle entries into the profile, reporting an
            entry it cannot apply through `warn` and never failing the import for one. It flushes and never commits.
        audit_rows: `audit_rows(db, profile_id)` returns the rows as the audit trail records them when the profile is
            deleted; given only where `export_rows` carries personal data (an email address), which an audit event
            never holds. `None` records `export_rows`.
        sub_component: The sub-component of the registering module the rows belong to. The profile screens list the
            kind only while it is in effect for the organisation; the data is kept and still travels in bundles when
            it is off.
        row_key: `row_key(row)` names one exported row within its profile (a type, a rule name), so a policy file can
            tell a changed row from a new one. `None` identifies a row by its whole content, so any edit reads as a new row.
        definition_kind: The project definition kind (`ProjectDefinitionKind.key`) an organisation may stop a project
            defining, checked before a project's profile or own policy takes this kind of row. `None` is never restricted.
        org_permission: The organisation permission that changes this kind of row on an organisation profile, held in
            addition to the right to manage the profile; `None` needs nothing more.
        project_permission: The project permission that changes this kind of row for a project (its own policy or its
            profile); `None` needs nothing more.
        export_project: `export_project(db, project)` returns the project's own rows of this kind in the same shape as
            `export_rows`; `None` when a project holds no rows of its own of this kind.
        import_project: `import_project(db, project, rows, warn)` writes rows as the project's own, reporting through
            `warn`. It flushes and never commits.
        remove_rows: `remove_rows(db, profile_id, rows, warn)` deletes the given profile rows (in `export_rows` shape,
            identified by `row_key`) through the delete functions and audit events the screens use, reporting a row it
            cannot remove through `warn`. It flushes and never commits. `None` when a kind cannot be removed by a file.
        remove_project: `remove_project(db, project, rows, warn)` does the same for a project's own rows (it pairs with
            `export_project` and `import_project`).
        tables: The names of the tables with a `profile_id` column whose rows this contributor exports, so a test fails
            for a profile-owned table that no contributor claims and `ModuleDefinition.profile_tables_not_in_file` does
            not explain.
        describe_row: `describe_row(row)` words one exported row for the readable policy summary, in formal terms
            (what it requires, locks or sets); `None` shows the row's fields as `name: value` pairs.
    """

    key: str
    name: str
    count_rows: Callable[[Session, Sequence[uuid.UUID]], dict[uuid.UUID, int]]
    export_rows: Callable[[Session, uuid.UUID], list[dict[str, Any]]]
    import_rows: Callable[[Session, uuid.UUID, Sequence[dict[str, Any]], Callable[[str], None]], None]
    sub_component: str | None = None
    audit_rows: Callable[[Session, uuid.UUID], list[dict[str, Any]]] | None = None
    row_key: Callable[[Mapping[str, Any]], str] | None = None
    definition_kind: str | None = None
    org_permission: str | None = None
    project_permission: str | None = None
    export_project: Callable[[Session, Project], list[dict[str, Any]]] | None = None
    import_project: Callable[[Session, Project, Sequence[dict[str, Any]], Callable[[str], None]], None] | None = None
    remove_rows: Callable[[Session, uuid.UUID, Sequence[dict[str, Any]], Callable[[str], None]], None] | None = None
    remove_project: Callable[[Session, Project, Sequence[dict[str, Any]], Callable[[str], None]], None] | None = None
    tables: tuple[str, ...] = ()
    describe_row: Callable[[Mapping[str, Any]], str] | None = None


@dataclass(frozen=True)
class HealthMeasure:
    """How far one record type has got in one project, as two counts.

    Attributes:
        total: The records that count (live records: archived and terminally set-aside ones are left out by the provider).
        done: How many of them have reached the provider's settled outcome. Never above `total`.
    """

    total: int
    done: int

    @property
    def outstanding(self) -> int:
        """The records that have not reached the settled outcome."""
        return self.total - self.done


@dataclass(frozen=True)
class HealthProvider:
    """How a record type reports its progress to the governance health view (a share complete, or a count outstanding).

    Attributes:
        key: Stable identifier, unique within its module; the registry namespaces it as `<module_key>:<key>`.
        label: Formal plural display name of the category (`"Requirements"`).
        artefact_type: The registered type the figures describe. The view shows the category only to a person who may
            read the type (`view`) in the project, so a figure never reveals records they cannot open.
        kind: `completion` headlines the share that is done; `outstanding` headlines the count that is not (a question
            still open).
        measure: `measure(db, project_id)` returns the project's own records of the type (never a related project's) as a
            `HealthMeasure`, or `None` when the project reports no figure for the category (a switch that governs it is
            off). It reads in bulk, never commits and never lists records one at a time.
        sub_component: As `PolicyResolver.sub_component`.
        open_to_members: The figure describes something every member of the project may see (the project's stages), not
            records a `view` permission on `artefact_type` governs, so the view shows it to every member. `artefact_type`
            then names the audit entity type whose events change the figure.
    """

    key: str
    label: str
    artefact_type: str
    kind: Literal["completion", "outstanding"]
    measure: Callable[[Session, uuid.UUID], HealthMeasure | None]
    sub_component: str | None = None
    open_to_members: bool = False


class ExpectationLevel(str, Enum):
    """How strongly a project asks something of a record, strongest first."""

    BLOCKING = "blocking"
    WARNING = "warning"
    NOTE = "note"


@dataclass(frozen=True)
class ExpectedLinkType:
    """One way to make an expected link, in the terms a link is created with.

    Attributes:
        link_type_id: The link type.
        direction: `outgoing` when the record is the link's source, `incoming` when it is the target.
        phrase: How the link reads from the record.
        other_types: The record types it reaches that the expectation accepts.
    """

    link_type_id: uuid.UUID
    direction: Literal["outgoing", "incoming"]
    phrase: str
    other_types: tuple[str, ...]


@dataclass(frozen=True)
class ExpectedRecord:
    """A kind of record that satisfies an expected link.

    Attributes:
        artefact_type: Its record type.
        subtype: The sub-type it must have, `None` for any.
        conditions: What else must hold of it, each a phrase (`approved`, `owned by the organisation`).
    """

    artefact_type: str
    subtype: str | None = None
    conditions: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExpectedLink:
    """Links a record is expected to have.

    Attributes:
        label: What is asked, as a status view names it.
        link_types: The ways to make the link; empty when none can be made as a general link from the record.
        records: The records that satisfy it, any of them.
        minimum: The fewest records at the other end.
        maximum: The most, `None` for no limit.
        found: How many the record has, `None` when no record was asked about.
        projects: Where the other record may be (`this_project`, `parent_project`, `child_project`); empty for no limit.
        more_link_types: How many further ways `link_types` leaves out.
    """

    label: str
    link_types: tuple[ExpectedLinkType, ...]
    records: tuple[ExpectedRecord, ...]
    minimum: int = 1
    maximum: int | None = None
    found: int | None = None
    projects: tuple[str, ...] = ()
    more_link_types: int = 0


@dataclass(frozen=True)
class ExpectedField:
    """A field a record is expected to have filled: its column key and its label."""

    key: str
    label: str


@dataclass(frozen=True)
class ExpectationGroup:
    """Several needs together: every one of them (`all`) or any one of them (`any`)."""

    match: Literal["all", "any"]
    items: tuple[ExpectationNeed, ...]


ExpectationNeed = ExpectationGroup | ExpectedLink | ExpectedField


@dataclass(frozen=True)
class RecordExpectation:
    """One thing a project asks of a record.

    Attributes:
        source: What asks: a `rule` or a `policy`.
        name: Its name.
        level: How strongly it asks.
        needs: What would satisfy it.
        subtype: The sub-type of the record it is asked of, `None` for every record of the type.
        applies_when: The condition under which it is asked, as a phrase; empty when it always is.
        enforced_at: What is refused while it is not satisfied, as phrases; empty when nothing is.
    """

    source: Literal["rule", "policy"]
    name: str
    level: ExpectationLevel
    needs: ExpectationNeed
    subtype: str | None = None
    applies_when: str = ""
    enforced_at: tuple[str, ...] = ()


@dataclass(frozen=True)
class RecordExpectations:
    """What one provider answers.

    Attributes:
        entries: The expectations: every one the record type may meet, or for one record those it does not satisfy.
        unevaluated: The names of those that could not be judged.
    """

    entries: tuple[RecordExpectation, ...] = ()
    unevaluated: tuple[str, ...] = ()


@dataclass(frozen=True)
class RecordExpectationProvider:
    """What a module asks of a project's records, read before a record is created and again to see what it still lacks
    (`services.record_expectations`).

    Attributes:
        key: Stable identifier, unique within its module.
        expectations: `expectations(db, project, artefact_type, record_id, viewer)`. Without a record it returns everything
            the type may be asked; with one, only what that record does not satisfy. The caller has checked that the
            viewer may read the type and the record. It only reads, and never names a record the viewer may not open.
        sub_component: As `PolicyResolver.sub_component`.
    """

    key: str
    expectations: Callable[[Session, Project, str, uuid.UUID | None, User], RecordExpectations]
    sub_component: str | None = None


@dataclass(frozen=True)
class ApprovalAdvisory:
    """Something a person should know before they approve a record. It never stops the approval.

    Attributes:
        code: What kind of advisory it is, for the audit event of the approval: fixed text that names no record.
        text: The advisory as a sentence.
        record_type / record_id / project_id: The record it is about, when it is about one.
    """

    code: str
    text: str
    record_type: str | None = None
    record_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None


@dataclass(frozen=True)
class ApprovalAdvisoryProvider:
    """What a module tells the approver of a record (`services.approval_advisories`).

    Attributes:
        key: Stable identifier, unique within its module.
        artefact_types: The record types it has something to say about.
        advisories: `advisories(db, project, artefact_type, record_id, viewer)`. The caller has checked that the viewer may
            read the record. It only reads, and never names a record the viewer may not view, nor says that there is one.
        sub_component: As `PolicyResolver.sub_component`.
    """

    key: str
    artefact_types: frozenset[str]
    advisories: Callable[[Session, Project, str, uuid.UUID, User], Sequence[ApprovalAdvisory]]
    sub_component: str | None = None


@dataclass(frozen=True)
class RecordRightsProvider:
    """What a person may do to one record of a type (`services.record_rights`), so that its page draws only the controls they
    may use.

    Attributes:
        rights: Every name `held` may return: a short verb such as `edit` or `approve`.
        held: `held(db, user, project, record_id)`, the rights the person holds. It calls the checks the type's own routes
            enforce, and answers for the person alone: what the record's state allows is the page's to decide. The caller has
            checked that the person may read the record, which the organisation may own where the type allows it.
        held_in_organization: `held_in_organization(db, user, organization_id, record_id)`, the same for a record the
            organisation owns, opened from the organisation's own page. `None` for a type with no such page.
    """

    rights: frozenset[str]
    held: Callable[[Session, User, Project, uuid.UUID], frozenset[str]]
    held_in_organization: Callable[[Session, User, uuid.UUID, uuid.UUID], frozenset[str]] | None = None


@dataclass(frozen=True)
class ModuleHold:
    """Why a module is kept switched on for one project, whatever the project's own switches say.

    Attributes:
        sources: The names of what keeps it on, in display order; never empty.
        sub_components: The module's own sub-component keys kept on with it. Whatever they require is kept on too.
        source_label: What the sources of this hold are called, when not the provider's `source_label`.
    """

    sources: tuple[str, ...]
    sub_components: frozenset[str] = frozenset()
    source_label: str | None = None


@dataclass(frozen=True)
class ModuleHoldProvider:
    """A module's demand that it stays switched on in some projects (`ModuleDefinition.hold_provider`), applied by the
    registry's state resolution and by the routes that change module switches.

    A hold never crosses the organisation's floor: entitlement and the organisation's own switches decide first. The
    functions read the database only and must not ask whether their own module or its sub-components are enabled, which
    would recurse into the resolution that is asking.

    Attributes:
        source_label: What one source is, in formal words, for the messages that name sources ("Enforced governance
            profile").
        for_project: `(db, project_id)` returns the project's hold, or `None`. It is asked only when a project's stored
            state is off, so it must cost one read for an organisation with nothing to hold.
        for_organization: `(db, organization_id)` returns every held project of the organisation with its hold, in a
            number of reads that does not grow with the number of projects.
    """

    source_label: str
    for_project: Callable[[Session, uuid.UUID], ModuleHold | None]
    for_organization: Callable[[Session, uuid.UUID], Mapping[uuid.UUID, ModuleHold]]


#: The levels a configuration requirement has, from the weakest: reported, highlighted, and refusing a baseline. The same
#: words as a traceability rule's level.
ConfigurationLevel = Literal["informational", "warning", "required"]
CONFIGURATION_LEVELS: tuple[ConfigurationLevel, ...] = ("informational", "warning", "required")


def configuration_level(value: str) -> ConfigurationLevel | None:
    """`value` as a configuration level, or `None` when it is not one."""
    return next((level for level in CONFIGURATION_LEVELS if level == value), None)


@dataclass(frozen=True)
class ModuleDemand:
    """What a policy source asks of one module in one project: that it is on, and which of its parts.

    Attributes:
        sources: The names of the sources that ask, in display order; never empty.
        sub_components: The module's own sub-component keys asked for. Whatever they require is asked for too.
        binding: Whether the module is kept on (an Enforced source) or only reported when it is off.
        source_label: What the sources are called, when not the provider's `source_label`.
    """

    sources: tuple[str, ...]
    sub_components: frozenset[str] = frozenset()
    binding: bool = False
    source_label: str | None = None


@dataclass(frozen=True)
class ModuleDemandProvider:
    """A module's demands on other modules (`ModuleDefinition.module_demands`): the modules and parts a policy source
    asks to be on in a project. The registry merges the binding demands into each module's hold, so the hold shows on
    the module switches and the warnings before an organisation switches the module off, and reports the rest.

    The functions read the database only and must not ask whether a module or sub-component is enabled, which would
    recurse into the resolution that is asking.

    Attributes:
        source_label: What one source is, in formal words ("Enforced governance profile").
        for_project: `(db, project_id)` returns `{module key: demand}` for the project. It is asked only when a
            module's stored state is off, so it must cost one read for an organisation with nothing to demand.
        for_organization: `(db, organization_id)` returns `{project id: {module key: demand}}` for every project of the
            organisation with a demand, in a number of reads that does not grow with the number of projects.
    """

    source_label: str
    for_project: Callable[[Session, uuid.UUID], Mapping[str, ModuleDemand]]
    for_organization: Callable[[Session, uuid.UUID], Mapping[uuid.UUID, Mapping[str, ModuleDemand]]]


@dataclass(frozen=True)
class ConfigurationFailure:
    """One way a project's configuration falls short of what a check asks.

    Attributes:
        message: Formal sentence naming what is missing; carries no personal data.
        artefact_type: The registered type of the record that falls short, or `None` for a fact about the project.
        artefact_id: That record's id; set with `artefact_type`.
        code: The record's own code, shown beside the message; empty when there is none.
    """

    message: str
    artefact_type: str | None = None
    artefact_id: uuid.UUID | None = None
    code: str = ""


@dataclass(frozen=True)
class ProjectConfigurationCheck:
    """A fact about how a project is configured that a policy can require (`ModuleDefinition.configuration_checks`):
    a standard is assigned, every workflow has a diagram. Unlike a `BaselineCheckProvider`, which judges the records a
    baseline holds, it judges the project.

    Attributes:
        key: Stable identifier, unique within its module; the registry namespaces it as `<module key>:<key>`.
        name: Formal display name of what is required ("A standard is assigned").
        description: One or two sentences saying what the check looks at and when it passes, for the screen that
            chooses it.
        check: `check(db, project_id)` returns every failure, none when the check passes. It reads only, in a number of
            statements that does not grow with the records, and never commits.
        sub_component: A sub-component of the registering module that must be in effect for the check to run; while it
            is not, the requirement reports that the module is not enabled.
        artefact_types: The registered record types the check reads. A health figure is shown only to a person who may
            read all of them, so a count never reveals records they cannot open.
        audit_entity_types: The audit entity types whose events change the answer, so a stored health snapshot goes
            stale when one is recorded.
    """

    key: str
    name: str
    description: str
    check: Callable[[Session, uuid.UUID], Sequence[ConfigurationFailure]]
    sub_component: str | None = None
    artefact_types: tuple[str, ...] = ()
    audit_entity_types: tuple[str, ...] = ()


#: What a requirement does beyond reporting: `check` reports a mismatch, `apply` writes the required value once (the
#: project may change it later and the check then reports the drift), `lock` keeps the value in place and refuses the
#: project's own change. Ordered from the weakest.
Enforcement = Literal["check", "apply", "lock"]
ENFORCEMENTS: tuple[Enforcement, ...] = ("check", "apply", "lock")


def enforcement_of(value: str) -> Enforcement | None:
    """`value` as an enforcement, or `None` when it is not one."""
    return next((mode for mode in ENFORCEMENTS if mode == value), None)


@dataclass(frozen=True)
class SettingChoice:
    """One value a setting accepts.

    Attributes:
        value: The stored value.
        label: Formal display name.
    """

    value: str
    label: str


@dataclass(frozen=True)
class SettingKey:
    """One entry of a mapping setting (a terminology word, a scoring scheme's default model).

    Attributes:
        key: The entry's key.
        label: Formal display name.
        choices: The values the entry accepts; empty when it takes free text.
    """

    key: str
    label: str
    choices: tuple[SettingChoice, ...] = ()


SettingValueType = Literal["choice", "set", "mapping"]


@dataclass(frozen=True)
class ProjectConfigurationSetting:
    """A project setting a governance profile can require, apply or lock (`ModuleDefinition.configuration_settings`).

    A value is a string (`choice`), a sorted list of strings (`set`) or a mapping of strings (`mapping`). How sources
    combine follows the type and `ordered`: ordered choices take the stricter value, sets take the union, and an
    unordered choice or the entry of a mapping takes the first source (an Enforced profile before others, then by name).

    Attributes:
        key: Stable identifier, unique within its module; the registry namespaces it as `<module key>:<key>`.
        name: Formal display name.
        description: One or two sentences saying what the setting changes, for the screen that chooses it.
        value_type: `choice`, `set` or `mapping`.
        read: `read(db, project)` returns the value in effect in the project (`None`, an empty list or an empty mapping
            when nothing is chosen). Reads only.
        write: `write(db, project, value, actor_id)` stores the project's own value (a full value of `value_type`) through
            the setting's own audited writer, flushed and not committed. It does not apply the project lock: the lock is
            the caller's concern (`services.configuration_enforcement`).
        choices: `choices(db, organization_id)` lists the accepted values of a `choice` or `set` setting, from the weakest
            to the strictest when `ordered`.
        keys: `keys(db, organization_id)` lists the entries of a `mapping` setting.
        ordered: Whether `choices` run from the weakest to the strictest, so the stricter value wins and a project that is
            stricter already meets the requirement.
        sub_component: A sub-component of the registering module that must be in effect for the setting to exist in a
            project.
        check_only_reason: When set, the setting can only be checked, never applied or locked, for this stated safety
            reason (an approval gate, a secret).
    """

    key: str
    name: str
    description: str
    value_type: SettingValueType
    read: Callable[[Session, Project], Any]
    write: Callable[[Session, Project, Any, uuid.UUID | None], None]
    choices: Callable[[Session, uuid.UUID], Sequence[SettingChoice]] | None = None
    keys: Callable[[Session, uuid.UUID], Sequence[SettingKey]] | None = None
    ordered: bool = False
    sub_component: str | None = None
    check_only_reason: str | None = None


ConfigurationKind = Literal["module", "check", "setting", "type"]


@dataclass(frozen=True)
class ConfigurationRequirement:
    """One thing a project is required to have: a module (or a part of one) on, a configuration check passing, a
    setting holding a value or a sub-type of a record type offered.

    Attributes:
        kind: `module`, `check`, `setting` or `type`.
        key: The module's registry key, the namespaced check or setting key, or for a `type` the record type.
        level: One of `CONFIGURATION_LEVELS`.
        sub_component: For a `module` requirement, the part that must be on, `None` for the module as a whole; for a
            `type`, the name of the sub-type (compared without case).
        sources: The names of what asks for it (profiles, `project`), in display order; the strictest level of them
            applies.
        value: For a `setting`, the value required (a string, a sorted list or a mapping), `None` otherwise.
        enforcement: What is done beyond reporting a mismatch (`ENFORCEMENTS`); the strongest of the sources applies.
    """

    kind: ConfigurationKind
    key: str
    level: ConfigurationLevel
    sub_component: str | None = None
    sources: tuple[str, ...] = ()
    value: Any = None
    enforcement: Enforcement = "check"


@dataclass(frozen=True)
class ConfigurationRequirementPolicy:
    """The answer of `GovernanceSeam.CONFIGURATION_REQUIREMENTS` for a project (`services.configuration_requirements`
    reads it).

    Attributes:
        requirements: Every requirement that applies, one per kind, key and part with the strictest level of its sources.
    """

    requirements: tuple[ConfigurationRequirement, ...] = ()


@dataclass(frozen=True)
class RuleConditionChoice:
    """One value the rule editor offers for a condition property: the value stored in the rule and the label shown.

    Attributes:
        value: The value a rule stores and compares (a state key, a name).
        label: Formal display name for the editor and for the rule described in words.
    """

    value: str
    label: str


@dataclass(frozen=True)
class RuleConditionField:
    """One property of a record that a traceability rule's "applies when" condition may test.

    Attributes:
        key: The stable field key stored in rules (`"requirement_type_rank"`); unique across every module.
        label: Formal display name for the rule editor.
        value_kind: `"text"` (compared as text, ignoring case) or `"number"` (compared as whole numbers).
        values: `(db, project_id, artefact_type, record_ids) -> {record id: values}`, read in bulk for the records of one
            project; a record with no value is absent (or maps to an empty list). A record may hold several values (a tag
            set), and a condition holds when any of them satisfies it.
        options: Optional `(db, project_id, artefact_type) -> value choices` the editor offers; `None` when any value may
            be typed. A choice is a plain string (stored and shown as it is) or a `RuleConditionChoice` (a stored value with
            its own label). `project_id` is `None` for an organisation's profile rule, so a property read from a project's
            own configuration offers no choices there.
        options_per_type: The choices depend on the record type (the states of its lifecycle), so `options` is read for
            each record type and the editor offers the ones of the rule's record type; otherwise `options` is read once
            with an empty type.
        artefact_types: The record types the field applies to; empty means every registered type.
        sub_component: A sub-component of the registering module that must be in effect for the field to apply.
    """

    key: str
    label: str
    value_kind: Literal["text", "number"]
    values: Callable[[Session, uuid.UUID, str, Sequence[uuid.UUID]], Mapping[uuid.UUID, Sequence[str | int]]]
    options: Callable[[Session, uuid.UUID | None, str], Sequence[str | RuleConditionChoice]] | None = None
    options_per_type: bool = False
    artefact_types: tuple[str, ...] = ()
    sub_component: str | None = None


@dataclass(frozen=True)
class RuleReference:
    """One record a rule's target condition may name.

    Attributes:
        id: The record.
        name: Its current name, as a person reads it.
        organization_id: The owning organisation of a record the organisation owns, else `None`.
        project_id: The owning project of a record a project owns, else `None`.
        ended: It has left force, so an editor does not offer it; a rule that already names it keeps it.
    """

    id: uuid.UUID
    name: str
    organization_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    ended: bool = False


@dataclass(frozen=True)
class RuleReferenceSource:
    """The records of one type a rule's target condition may name.

    Attributes:
        artefact_type: The record type, stored in the rule beside each id.
        offered: `(db, organization_id, project_id) -> references` in display order: the organisation's records, with the
            project's own when `project_id` is given.
        named: `(db, ids) -> {id: reference}` whoever owns them; an id that no longer exists is absent.
    """

    artefact_type: str
    offered: Callable[[Session, uuid.UUID, uuid.UUID | None], Sequence[RuleReference]]
    named: Callable[[Session, Collection[uuid.UUID]], Mapping[uuid.UUID, RuleReference]]


@dataclass(frozen=True)
class RuleTargetCondition:
    """A condition a traceability rule may put on the record at the other end of a link, beyond its owner and approval (an
    engagement that covers a persona).

    The rule stores the key and, where the condition names records or people, their type and id, so a rename changes no rule.

    Attributes:
        key: The stable key stored in rules; unique across every module.
        label: Formal display name for the rule editor.
        help: One or two sentences for the editor: what counts as meeting the condition.
        phrase: What a record that meets it does, completing "a record that ..." before the names ("covers persona").
        unmet: Why a record that does not meet it is not counted, before the names ("does not cover persona").
        artefact_types: The record types at the other end it applies to.
        matches: `(db, project_id, artefact_type, record_ids, references) -> the ids that meet it`, in a number of
            statements that does not grow with the records. `references` are `(type, id)` pairs of which any one is enough,
            empty for a condition that names nothing.
        references: The records it names, or `None`.
        names_principals: It names users, organisation groups and project groups instead (never together with `references`).
    """

    key: str
    label: str
    help: str
    phrase: str
    unmet: str
    artefact_types: tuple[str, ...]
    matches: Callable[
        [Session, uuid.UUID, str, Collection[uuid.UUID], Collection[tuple[str, uuid.UUID]]], Collection[uuid.UUID]
    ]
    references: RuleReferenceSource | None = None
    names_principals: bool = False


_PAGE_READ_PLACEHOLDERS = frozenset({
    "project_id", "organization_id", "artefact_type", "record_type", "record_id", "artefact_id", "requirement_id",
})


@dataclass(frozen=True)
class PageRead:
    """An existing GET route answered as one part of a combined read (`services.combined_reads`), because the page that
    makes the combined read always asks for it.

    The route runs as it does on its own, its own access checks included; a part that is refused is left out.

    Attributes:
        path: The route's path exactly as it is registered (`/api/v1/projects/{project_id}/nav-labels`).
        query: Its query string, without the question mark; it may use the same placeholders as `path`.
        live: The answer changes without anything the person does on the page (a notification arrives), so a client uses it
            once and never answers a later refresh from it.
        artefact_types: The record types whose page asks for it; empty for every type. Used by a record page read only.
    """

    path: str
    query: str = ""
    live: bool = False
    artefact_types: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        unknown = set(re.findall(r"{(\w+)}", self.path + self.query)) - _PAGE_READ_PLACEHOLDERS
        if unknown:
            raise ValueError(f"Page read {self.path!r} names unknown placeholders: {', '.join(sorted(unknown))}.")


RecordSubtypeResolver = Callable[[Session, uuid.UUID, Sequence[uuid.UUID]], dict[uuid.UUID, str]]
"""`resolver(db, project_id, record_ids)` returns each record's sub-type key (a Decision Type name, an action type name),
for the records that have one. A record without a sub-type is absent. It reads in bulk, never per record."""


@dataclass(frozen=True)
class RecordListFilter:
    """A named filter every record list can offer, over any record type (`?record_filter=<key>`), resolved by
    `services.record_extensions` and applied by the shared list filter, so no list carries code of its own.

    Attributes:
        key: Stable identifier a request names; unique across modules.
        label: Formal name of the filter in a list's filter panel.
        badge: Formal name of what a matching record is, for a badge on the record.
        description: One sentence saying which records match.
        matching: `matching(db, project_id, artefact_type, record_ids)` returns the ids that match. The ids are records
            the project's list shows; it reads in bulk, so its statements do not grow with the number of records.
        applies_to: `applies_to(artefact_type)` says whether the filter is meaningful for the type.
        sub_component: The registering module's sub-component the filter belongs to; offered in a project only while it
            is in effect.
    """

    key: str
    label: str
    badge: str
    description: str
    matching: Callable[[Session, uuid.UUID, str, Sequence[uuid.UUID]], set[uuid.UUID]]
    applies_to: Callable[[str], bool]
    sub_component: str | None = None


@dataclass(frozen=True)
class ContributedColumn:
    """One column a module adds to the lists of other record types.

    Attributes:
        key: Stable column key (the CSV header); unique among the contributor's columns.
        label: The name a person sees.
    """

    key: str
    label: str


@dataclass(frozen=True)
class ContributedReference:
    """A record a contributed cell names.

    Attributes:
        artefact_type: The named record's type.
        record_id: The named record.
        text: What the cell shows: the record's code as this project shows it, or its name for a type with no code.
        project_id: The project the record is in, `None` for an organisation-owned record.
    """

    artefact_type: str
    record_id: uuid.UUID
    text: str
    project_id: uuid.UUID | None


@dataclass(frozen=True)
class ContributedCell:
    """One record's value in one contributed column.

    Attributes:
        references: The records the viewer may be shown, in display order.
        hidden: How many further records the viewer may not be shown.
    """

    references: tuple[ContributedReference, ...] = ()
    hidden: int = 0


@dataclass(frozen=True)
class RecordColumnContributor:
    """Read-only columns a module adds to every record type's list, export and record-list report.

    Attributes:
        key: Stable identifier, unique within its module.
        columns: `columns(db, project)` returns every column the contributor could show in the project. An import uses
            it to recognise an exported column it must not write.
        values: `values(db, project, artefact_type, record_ids, user_id)` returns `{record_id: {column key: cell}}` for
            the records with a value, showing only what the user may see. It reads in bulk.
        applies_to: `applies_to(artefact_type)` says whether the type takes these columns.
        sub_component: The registering module's sub-component the columns belong to; offered in a project only while it
            is in effect.
    """

    key: str
    columns: Callable[[Session, Any], Sequence[ContributedColumn]]
    values: Callable[[Session, Any, str, Sequence[uuid.UUID], uuid.UUID], dict[uuid.UUID, dict[str, ContributedCell]]]
    applies_to: Callable[[str], bool]
    sub_component: str | None = None


# --- setup files -----------------------------------------------------------------------------------------

SetupLevel = Literal["organisation", "project"]
SetupState = Literal["create", "change", "unchanged", "remove", "keep", "refused", "skipped"]


@dataclass
class SetupScope:
    """Where one setup-file run reads and writes, and who runs it.

    Attributes:
        db: Active session. A run writes inside savepoints, so a section never commits.
        organization: The destination organisation.
        project: The destination project, `None` for the organisation level.
        user: The importer or exporter; their rights decide what is skipped.
        held: The permission atoms the user holds at the destination's level.
        replace: Whether the import also removes what the file lacks (a merge when false).
        options: The caller's per-section choices, by section key (a policy file's per-profile destinations).
    """

    db: Session
    organization: Any
    project: Project | None
    user: Any
    held: set[str]
    replace: bool = False
    options: dict[str, Any] = field(default_factory=dict)

    @property
    def level(self) -> SetupLevel:
        """`project` when the destination is a project, else `organisation`."""
        return "project" if self.project is not None else "organisation"


@dataclass
class SetupRowChange:
    """One setting or row of a section and what an import does to it.

    Attributes:
        key: The row's identity within its section (a type name, a setting name).
        label: How it reads on screen.
        state: `create`, `change`, `unchanged`, `remove` (replace only), `keep` (a row the file lacks that a merge
            leaves), `refused` (a rule stops it) or `skipped` (a right or a part that is not switched on).
        before: The row now, for a change or removal.
        after: The row as it would be.
        reason: Why it was refused or skipped.
    """

    key: str
    label: str
    state: SetupState
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    reason: str | None = None


@dataclass
class SetupOutcome:
    """What one section's apply did (or, in a preview, would do).

    Attributes:
        rows: The section's rows by state.
        warnings: What could not be resolved here (a person who is not a member, a project code not found).
        detail: A section's own plan when its rows are not a flat list (the policy section's profiles); shown by the
            screen that knows its shape, never inspected by the engine.
        changed: Whether the section wrote anything beyond what `rows` shows; `rows` with a `create`, `change` or `remove`
            state count on their own.
    """

    rows: list[SetupRowChange] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    detail: dict[str, Any] | None = None
    changed: bool = False


@dataclass(frozen=True)
class SetupSection:
    """One named part of a module's setup file: how it is read, written and checked.

    Attributes:
        key: Stable identifier, unique within its owner; the file names a section `<owner>:<key>` (`core:` for a section
            core registers, else the module key).
        name: Formal display name.
        description: One or two sentences on what the section carries, for the help text of its checkbox.
        levels: The levels at which the section exists.
        export: `export(scope)` returns the section's JSON-serialisable data, referring to other records by portable key
            (a project code, a role, a group, an email address).
        apply: `apply(scope, data)` writes the data through the functions the screens use and returns the outcome. It
            honours `scope.replace`, refuses what must not be changed by a file with a `refused` row, flushes and never
            commits.
        bundle_keys: The project bundle keys (`ModuleProjectBundleHooks.template_configuration_keys`) this section carries;
            a test fails for a configuration key no section names.
        org_permission: The permission atom an organisation-level import of the section needs beside the file's own gate.
        project_permission: The permission atom a project-level import needs beside the file's own gate.
        allowed: `allowed(scope)` returns why the importer may not change the section (a role the atoms do not express),
            or `None`.
        sub_component: The owner's sub-component the section belongs to; skipped while it is not in effect.
        works_when_module_off: Whether the section can be written while the owning module is off (the switches that turn it
            on); every other section of a module is skipped there.
    """

    key: str
    name: str
    description: str
    levels: tuple[SetupLevel, ...]
    export: Callable[[SetupScope], Any]
    apply: Callable[[SetupScope, Any], SetupOutcome]
    bundle_keys: frozenset[str] = frozenset()
    org_permission: str | None = None
    project_permission: str | None = None
    allowed: Callable[[SetupScope], str | None] | None = None
    sub_component: str | None = None
    works_when_module_off: bool = False


@dataclass(frozen=True)
class SetupFileDefinition:
    """A module's setup file: who may use it, its own sections and the core sections it carries.

    Attributes:
        org_permission: The permission atom that exports and imports the file at organisation level.
        project_permission: The permission atom at project level.
        sections: The module's own sections, in the order they are written (the switches first).
        core_sections: Keys of the sections core registers (`services.setup_sections_core`) this file also carries, such as
            `requirement_types`; written after the module's own.
        format: Format name of the file.
    """

    org_permission: str
    project_permission: str
    sections: tuple[SetupSection, ...]
    core_sections: tuple[str, ...] = ()
    format: str = "reqtrack-module-setup"


ConfigurationAccess = Literal["view", "view_or_manage", "manage"]


@dataclass(frozen=True)
class ConfigurationScope:
    """What a configuration section is read for: one project and the caller.

    Attributes:
        db: The session (read only).
        user: The caller.
        project: The project whose configuration is read.
    """

    db: Session
    user: Any
    project: Project


@dataclass(frozen=True)
class ConfigurationSection:
    """One named part of a project's readable configuration (`services.project_configuration`).

    Attributes:
        key: Stable identifier, unique within its owner; a module's section is addressed as `<module key>.<key>`.
        name: Formal display name.
        description: One sentence on what the section carries, shown in the list of sections.
        access: The permission of the existing read the section repeats: `view` (any project role), `view_or_manage` (a
            project role or the right to manage the project's settings) or `manage` (the right to manage the project's
            settings).
        read: `read(scope)` returns the JSON-serialisable effective values: inheritance resolved, hidden organisation
            defaults left out, and never a secret, a credential or an integration setting.
        sub_component: The owning module's sub-component the section belongs to; omitted while it is not in effect.
    """

    key: str
    name: str
    description: str
    access: ConfigurationAccess
    read: Callable[[ConfigurationScope], Any]
    sub_component: str | None = None


class JobFailure(Exception):
    """A background job that cannot be produced; its message is shown to the requester, so it never quotes a record."""


@dataclass(frozen=True)
class JobOutput:
    """The file a background job produced.

    Attributes:
        content: The bytes, or an open file (stored without being read whole into memory, then closed).
        extension: The file name's extension, without a dot.
        stem: The download name without its extension.
        columns: Columns of the job's row to set when it finishes (the record of what was run).
    """

    content: bytes | IO[bytes]
    extension: str
    stem: str
    columns: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BackgroundJobKind:
    """One kind of file prepared in the background (`services.report_run_jobs`): how it is run and who may have it.

    Attributes:
        key: Stable identifier stored on the job (at most 64 characters); a module's key starts with its module key.
        noun: What a person calls the result ("report", "export"), used in messages.
        run: `run(db, row, user, organization)` produces the file as the requester. It reads what was asked from the row,
            raises `JobFailure` with a sentence for the requester, commits nothing and leaves no state behind on failure.
        may_access: `may_access(db, user, row, organization)`: whether the person may have this file now. Asked when the job
            runs, and again at each download. The queue has already checked the account and the organisation.
        again: `again(db, user, row)` adds a fresh `queued` row for an expired or failed job's request and says whether what it
            runs has changed since.
        deadline_seconds: Longest a run may take; a job past it is stopped and marked failed.
        max_output_bytes: Largest file that is kept.
        too_large: The sentence for a file over that size.
        audited: Whether the download and the deletion at expiry write audit events (the request is audited by its route).
    """

    key: str
    noun: str
    run: Callable[[Session, GeneratedReport, User, Organization], JobOutput]
    may_access: Callable[[Session, User, GeneratedReport, Organization], bool]
    again: Callable[[Session, User, GeneratedReport], tuple[GeneratedReport, bool]]
    deadline_seconds: float
    max_output_bytes: int
    too_large: str
    audited: bool = False
