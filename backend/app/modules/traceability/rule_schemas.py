"""
Module: modules.traceability.rule_schemas

Request and response models of the traceability rule API: the rule tree as it crosses the wire, a rule with the facts the
screens need (its problems, where it came from, whether the project may change or hide it), the editor's options, the
a rule's evaluation counts, records' traceability status and the derived hierarchy.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.traceability.enums import (
    CrossProjectCounting,
    EnforcementPoint,
    NotEnforcedReason,
    RecordTraceabilityStatus,
    RuleLevel,
    TraceabilityState,
)
from app.modules.traceability.models import RULE_DESCRIPTION_MAX_LENGTH, RULE_NAME_MAX_LENGTH
from app.modules.traceability.rule_tree import ApprovalCondition, LinkProject, OwnerScope
from app.schemas.project_scope import ProjectScopedRow


class RuleLinkTypesModel(BaseModel):
    """The links a link leaf counts: `any`, `untyped` or the listed link types (`types`, with `ids`)."""

    mode: Literal["any", "untyped", "types"] = "any"
    ids: list[UUID] | None = None


class RuleReferenceModel(BaseModel):
    """A record, person or group a condition names, by type and id."""

    type: str
    id: UUID


class RuleTargetConditionModel(BaseModel):
    """A registered condition on the record at the other end of a link: its key (see the options' `target_conditions`) and,
    for one that names records or people, the names, any one of which is enough."""

    key: str
    references: list[RuleReferenceModel] | None = None


class RuleTargetModel(BaseModel):
    """A record type, optionally narrowed to a sub-type, at the other end of a link. `owner_scope` limits it to records the
    organisation or a project owns, `approval` to records that have, or have not, passed their approval, and `conditions`
    to records that meet every condition listed; each is omitted for no limit."""

    artefact_type: str
    subtype: str | None = None
    owner_scope: OwnerScope | None = None
    approval: ApprovalCondition | None = None
    conditions: list[RuleTargetConditionModel] | None = None


class RuleNodeModel(BaseModel):
    """One part of a rule tree. `all` and `any` use `children`, `not` uses `child`, `condition` uses `field`, `operator` and
    `value`, and `link` uses `link_types`, `direction`, `targets`, `min`, `max`, `label` and `projects` (where the record
    at the other end may be; omitted for no limit). The service validates which parts each kind may carry, against what
    the owner may name."""

    op: Literal["all", "any", "not", "condition", "link"]
    children: list[RuleNodeModel] | None = None
    child: RuleNodeModel | None = None
    field: str | None = None
    operator: str | None = None
    value: str | int | list[str | int] | None = None
    link_types: RuleLinkTypesModel | None = None
    direction: Literal["outgoing", "incoming"] | None = None
    targets: list[RuleTargetModel] | None = None
    min: int | None = None
    max: int | None = None
    label: str | None = None
    projects: list[LinkProject] | None = None

    def document(self) -> dict[str, Any]:
        """The node as the plain document `rule_tree` parses."""
        return self.model_dump(mode="json", exclude_none=True)


class RuleCreate(BaseModel):
    """A rule to create. `level` defaults to informational, which never blocks anything."""

    name: str = Field(max_length=RULE_NAME_MAX_LENGTH)
    description: str = Field(default="", max_length=RULE_DESCRIPTION_MAX_LENGTH)
    source_type: str
    source_subtype: str | None = None
    level: RuleLevel = RuleLevel.INFORMATIONAL
    enabled: bool = True
    applies_when: RuleNodeModel | None = None
    requires: RuleNodeModel
    enforce_at: list[EnforcementPoint] | None = None
    refuse_link: bool = True
    refuse_move: bool = False
    refuse_move_states: list[str] | None = None


class RuleUpdate(BaseModel):
    """Changes to a rule: a field left out is kept; `applies_when` sent as null removes the scope."""

    name: str | None = Field(default=None, max_length=RULE_NAME_MAX_LENGTH)
    description: str | None = Field(default=None, max_length=RULE_DESCRIPTION_MAX_LENGTH)
    source_type: str | None = None
    source_subtype: str | None = None
    level: RuleLevel | None = None
    enabled: bool | None = None
    sort_order: int | None = None
    applies_when: RuleNodeModel | None = None
    requires: RuleNodeModel | None = None
    enforce_at: list[EnforcementPoint] | None = None
    refuse_link: bool | None = None
    refuse_move: bool | None = None
    refuse_move_states: list[str] | None = None


class RuleOut(BaseModel):
    """A rule. The trees are the canonical documents (`RuleNodeModel` shape); `problems` says why a rule that no longer matches
    what exists is not evaluated. In `requires`, each record, person or group a target condition names carries its current name
    (`label`) and whether it still exists (`exists`) beside its type and id."""

    id: UUID
    name: str
    description: str
    source_type: str
    source_type_label: str
    source_subtype: str | None
    level: RuleLevel
    enabled: bool
    sort_order: int
    applies_when: dict[str, Any] | None
    requires: dict[str, Any]
    enforce_at: list[EnforcementPoint] | None
    refuse_link: bool
    refuse_move: bool
    refuse_move_states: list[str] | None
    problems: list[str]
    created_at: datetime
    updated_at: datetime


class EffectiveRuleOut(RuleOut):
    """A rule in effect for a project.

    Attributes:
        source: `profile`, `project` (its own) or `parent_project` (the nearest ancestor's).
        source_name: The profile or ancestor project name; null for the project's own.
        enforced: An Enforced profile gave it.
        hidden: The project has hidden it.
        can_edit: The project owns it and the caller may change it.
        can_hide: An optional profile gave it and the caller may hide it.
        in_effect: False for a rule of the project's own that takes no effect because the organisation does not allow the
            project to define its own; it can only be deleted.
        enforced_at: For a Blocking rule, the baselines and approvals that refuse a record that does not meet it.
        refuses_moves: Whether a forward change of status is refused in this project for a record that does not meet the rule.
        not_enforced_reason: For a Blocking rule that refuses nothing, why; null otherwise.
    """

    source: Literal["profile", "project", "parent_project"]
    source_name: str | None
    enforced: bool
    hidden: bool
    can_edit: bool
    can_hide: bool
    enforced_at: list[EnforcementPoint]
    not_enforced_reason: NotEnforcedReason | None
    refuses_moves: bool = False
    in_effect: bool = True


class ProjectRulesOut(BaseModel):
    """A project's traceability rules."""

    can_manage: bool
    rules: list[EffectiveRuleOut]


class RuleRestoreSet(BaseModel):
    """The hidden rules to show again; null restores every hidden rule."""

    rule_ids: list[UUID] | None = None


class RuleChoiceOut(BaseModel):
    """One value a condition may name: the stored value and its label."""

    value: str
    label: str


class RuleFieldOptionOut(BaseModel):
    """A record property an `applies_when` condition may test.

    Attributes:
        options: The closed set of values for every record type, or `None` when any value may be typed (or the choices
            depend on the record type, see `options_by_type`).
        options_by_type: For a property whose values depend on the record type (a status), the choices of each record
            type that has any.
    """

    key: str
    label: str
    value_kind: Literal["text", "number"]
    operators: list[str]
    artefact_types: list[str]
    options: list[RuleChoiceOut] | None
    options_by_type: dict[str, list[RuleChoiceOut]] = Field(default_factory=dict)


class RuleTypeOptionOut(BaseModel):
    """A record type a rule may apply to or link to, with its sub-type names.

    Attributes:
        available: The module (and sub-component) serving the type is in effect for the owner. An editor offers an
            unavailable type only where a stored definition already names it.
        move_states: The statuses a record of the type moves forward into, which a rule may check (`refuse_move_states`);
            empty for a type with no forward change of status.
    """

    artefact_type: str
    label: str
    subtypes: list[str]
    can_be_source: bool
    available: bool
    move_states: list[RuleChoiceOut] = Field(default_factory=list)


class RuleLinkTypeOptionOut(BaseModel):
    """A link type a rule may name."""

    id: UUID
    forward_name: str
    reverse_name: str


class RuleReferenceChoiceOut(BaseModel):
    """One record a target condition may name."""

    type: str
    id: UUID
    label: str


class RuleTargetConditionOptionOut(BaseModel):
    """A condition a rule may put on the record at the other end of a link.

    Attributes:
        label: Its name in the editor.
        help: What counts as meeting it.
        phrase: What a record that meets it does, before the names ("covers persona").
        artefact_types: The record types at the other end it applies to.
        reference_types: The types it names; empty for a condition that names nothing.
        choices: The records it may name; `None` when it names people and groups, or nothing.
    """

    key: str
    label: str
    help: str
    phrase: str
    artefact_types: list[str]
    reference_types: list[str]
    choices: list[RuleReferenceChoiceOut] | None = None


class RuleOptionsOut(BaseModel):
    """What the rule editor may offer: record types, condition fields, conditions on a linked record, link types, levels and
    limits, with the owner the rule belongs to (`project_id` is null for an organisation profile's rule)."""

    organization_id: UUID
    project_id: UUID | None

    types: list[RuleTypeOptionOut]
    fields: list[RuleFieldOptionOut]
    target_conditions: list[RuleTargetConditionOptionOut]
    link_types: list[RuleLinkTypeOptionOut]
    levels: list[RuleLevel]
    max_depth: int
    max_nodes: int


class RuleLeafCountOut(BaseModel):
    """How many in-scope records meet one link leaf, meet it only through carried-over links, and do not meet it."""

    path: str
    label: str
    met: int
    inherited: int
    unmet: int


class RuleCountsOut(BaseModel):
    """Counts of what a rule finds: never record codes or titles.

    Attributes:
        source_total: Records of the source type (and sub-type) the project holds.
        in_scope: Records the rule applies to.
        satisfied: In-scope records that meet the rule.
        inherited: In-scope records that meet it only by counting links carried over from another record.
        excepted: In-scope records that do not meet it and are covered by an approved exception.
        unsatisfied: In-scope records that do not meet it and have no such exception.
        leaves: Per requirement leaf, the in-scope records meeting it.
        problems: Why the rule could not be evaluated.
        links_left_out: A link into a parent or child project was not counted because the caller may not open the record it
            leads to.
    """

    source_total: int
    in_scope: int
    satisfied: int
    inherited: int
    excepted: int
    unsatisfied: int
    leaves: list[RuleLeafCountOut]
    problems: list[str]
    links_left_out: bool = False


class RuleProjectCountsOut(RuleCountsOut, ProjectScopedRow):
    """One project's counts; `from_project_*` name a project other than the one asked."""

    project_id: UUID


class RuleEvaluationOut(RuleCountsOut):
    """What a rule finds in the project, or in the projects of the requested scope that hold it.

    Attributes:
        cross_project_counting: Which links into parent and child projects these counts include; null when cross-project
            traceability is off for the project.
        projects: The counts of each project the totals add up, the project asked first.
    """

    cross_project_counting: CrossProjectCounting | None = None
    projects: list[RuleProjectCountsOut]


class BlockingRecordOut(BaseModel):
    """A record that stands in the way of a requirement, as a screen links it (`services.refusal_detail.RecordNamer`)."""

    artefact_type: str
    artefact_id: UUID
    type_label: str
    label: str
    status: str | None
    project_id: UUID | None
    organization_id: UUID | None
    project_code: str | None
    organization_code: str | None
    reason: str


class LeafStatusOut(BaseModel):
    """How a record fares against one requirement of a rule.

    Attributes:
        count: Distinct records found at the other end of the links.
        confirmed: Those reached by a link a person authored or confirmed.
        state: `met`, `inherited` (met only counting carried-over links) or `unmet`.
        set_aside: Records at the other end not counted because the link is marked for review and the link review policy
            says a marked link is not valid.
        blocking: For a requirement that is not met, the linked records in the way, those the caller may open, each with why.
        hidden_blocking: How many records in the way are not named because the caller may not open them.
    """

    path: str
    label: str
    count: int
    confirmed: int
    minimum: int
    maximum: int | None
    state: TraceabilityState
    set_aside: int = 0
    blocking: list[BlockingRecordOut] = []
    hidden_blocking: int = 0


class RuleExceptionOut(BaseModel):
    """The approved exception covering a rule for a record.

    Attributes:
        rule_changed: The rule's logic differs from what the exception was approved against.
    """

    id: UUID
    unique_code: str
    title: str
    expires_on: date | None
    rule_changed: bool


class RuleStatusOut(BaseModel):
    """One rule that applies to a record.

    Attributes:
        excepted_by: For an `excepted` rule, the covering exception; null for a caller who may not read exceptions.
        enforced_at: For a Blocking rule, where a record that does not meet it is refused.
        not_enforced_reason: For a Blocking rule that refuses nothing, why; null otherwise.
        refuses_links: Whether a link that would break the rule is refused when it is made (a Blocking rule with the option on).
        refuses_moves: Whether a forward change of status is refused while the record does not meet the rule.
        refuse_move_states: The labels of the statuses whose entry is checked; null for every forward change.
    """

    rule_id: UUID
    name: str
    level: RuleLevel
    source: Literal["profile", "project", "parent_project"]
    source_name: str | None
    state: TraceabilityState
    enforced_at: list[EnforcementPoint]
    not_enforced_reason: NotEnforcedReason | None
    refuses_links: bool = False
    refuses_moves: bool = False
    refuse_move_states: list[str] | None = None
    leaves: list[LeafStatusOut]
    excepted_by: RuleExceptionOut | None = None


class RecordStatusOut(BaseModel):
    """A record's traceability status with every rule that applies to it.

    Attributes:
        status: `complete`, `excepted`, `inherited`, `incomplete` or `not_applicable` (no rule applies).
        highest_level: The highest level among the rules neither met nor excepted; null when there is none.
        unevaluated_rules: Names of rules for the record's type that cannot be evaluated.
        cross_project_counting: Which links into parent and child projects this status includes; null when cross-project
            traceability is off. `viewer` counts only projects the caller can open, while baseline and approval checks
            count every link.
        links_left_out: A link into a parent or child project was not counted because the caller may not open the record it
            leads to.
    """

    record_id: UUID
    status: RecordTraceabilityStatus
    highest_level: RuleLevel | None
    rules: list[RuleStatusOut]
    unevaluated_rules: list[str]
    cross_project_counting: CrossProjectCounting | None = None
    links_left_out: bool = False


class RecordStatusSummaryOut(ProjectScopedRow):
    """One record's standing in a list: its code and title, its status, the highest level it fails and how many rules it
    does not meet, meets only through carried-over links, or is excepted from. `code` is empty for a type with no code,
    whose name is then `title`."""

    record_id: UUID
    code: str
    title: str
    status: RecordTraceabilityStatus
    highest_level: RuleLevel | None
    applicable: int
    unmet: int
    inherited: int
    excepted: int


class TypeStatusOut(BaseModel):
    """The traceability status of the records of one type, in a project or the projects of the requested scope.

    Attributes:
        records: The records asked for: all of them, or a page.
        total: The records matching the request, across every page.
        links_left_out: A link of a record judged for this answer was not counted because the caller may not open the record
            it leads to.
    """

    artefact_type: str
    records: list[RecordStatusSummaryOut]
    total: int
    unevaluated_rules: list[str]
    cross_project_counting: CrossProjectCounting | None = None
    links_left_out: bool = False


class HierarchyNodeOut(BaseModel):
    """A kind of record the rules relate."""

    artefact_type: str
    label: str
    subtype: str | None
    rank: int | None


class HierarchyEdgeOut(BaseModel):
    """A required link from a child kind of record to a parent kind."""

    child: HierarchyNodeOut
    parent: HierarchyNodeOut
    rule_id: UUID
    rule_name: str
    level: RuleLevel
    minimum: int
    optional: bool
    rank_conflict: bool
    projects: list[LinkProject]


class HierarchyOut(BaseModel):
    """The traceability hierarchy the project's rules describe."""

    nodes: list[HierarchyNodeOut]
    edges: list[HierarchyEdgeOut]
    roots: list[HierarchyNodeOut]


RuleNodeModel.model_rebuild()
