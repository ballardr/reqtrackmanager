"""
Module: modules.workflow_capture.models

The module's tables:

- `Workflow` — a documented way of working (`WFL-nnn`), owned by a project or by the organisation.
- `WorkflowStep` — an activity, event, gateway or note of a workflow (`STP-nnn`): a record in its own right, so it can be
  linked, tagged, placed, commented on and searched. A workflow is one tree of steps shown through several views.
- `WorkflowLane` — a pool or a lane of the workflow; on a service blueprint, a row.
- `WorkflowArea` — a band of a service blueprint that groups lanes, with an optional line above it.
- `WorkflowStage` — a column of a service blueprint.
- `WorkflowFlow` — an explicit directed connection between two steps; the outline implies the rest (`outline`).
- `WorkflowFile` — a file attached to a workflow.
- `WorkflowVersion` — an immutable copy of a workflow with its steps, taken at each lifecycle move or on request.
- `WorkflowSetting` — one of the module's settings, for the organisation or one project.
- `WorkflowTypeDefinition` / `ProjectWorkflowType` — the organisation's list of workflow types and a project's view of it
  (`workflow_types`).

Design decisions:
- A workflow and each of its steps is owned by exactly one of a project or an organisation (a CHECK). A step repeats its
  workflow's owner so its code is unique per owner and it can be found without a join.
- A step is soft-deleted (`removed_at`), so its code is never given to another step.
- The steps are the only copy of what a workflow does. A step's pool or lane, stage and BPMN position are stored only
  where the person set them; every other value is read from the previous step or the parent when the outline is
  resolved (`outline`), so moving a step re-inherits at once. A BPMN drawing, a blueprint and a BPMN file are drawn from
  the steps and store nothing.
- A service blueprint is a grid: a step sits where its lane (the row) and its stage (the column) cross. A lane belongs to
  an area; the areas and their lines are the workflow's own.
- `row_version` is an optimistic counter a save quotes; a workflow's counts its own fields and a step's its own.
- `approved_version_id` is set only while an approved workflow is being revised: it names the version still served.
- A workflow's type is optional and references the owner's own list: a project's workflow a project type row
  (`project_type_id`, which may stand for an organisation type), an organisation's workflow an organisation type
  (`org_type_id`). A CHECK keeps each owner to its own column.
- A step is soft-deleted, so whatever deletes the step named by `default_failure_step_id` clears that column too.

Dependencies: core `projects`, `organizations`, `users` and `file_assets`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ColumnElement,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    and_,
    case,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.base import TimestampMixin, UUIDPKMixin
from app.models.principal import principal_check_constraint, principal_id_column, principal_type_column
from app.modules.workflow_capture.constants import NAME_MAX

_ONE_OWNER = "(project_id IS NULL) <> (organization_id IS NULL)"


def _publish_key() -> Mapped[uuid.UUID]:
    """The `publish_key` column of a record that publishing copies."""
    return mapped_column(UUID(as_uuid=True), default=uuid.uuid4, server_default=text("gen_random_uuid()"))


class Workflow(UUIDPKMixin, TimestampMixin, Base):
    """A documented way of working.

    Attributes:
        project_id / organization_id: The owner; exactly one is set.
        unique_code: Identifier unique within the owner (`WFL-001`).
        title / purpose / description: What it is called, why it exists and how it runs.
        lane_label: A `LaneLabel` value: what drawings write on a lane that has an actor.
        line_names: A `LineNames` value: where the service blueprint writes the names of its lines.
        connection_routing: A `ConnectionRouting` value: whether connections that share a side of a shape merge or are drawn apart.
        boundary_symbol: A `BoundarySymbol` value: the mark of an error boundary event.
        boundary_position: A `BoundaryPosition` value: whether an error boundary event is centred on or outside its activity's edge.
        hidden_views: The `ViewKind` values the workflow does not show; at least one view stays visible.
        drawing_places: `{key: place}` for the shapes of the BPMN view that no record holds (`drawing_places`).
        default_failure_description / default_failure_step_id: What happens to a failure no step handles itself, and
            optionally the step it goes to.
        published_from_workflow_id: On an organisation workflow, the project workflow it was published from, or `None`.
        takes_republish: Whether publishing that project workflow again replaces this one's content. At most one copy
            of a source does; a copy published separately does not.
        project_type_id / org_type_id: The workflow's type (at most one is set): a project type row for a project's
            workflow, an organisation type for an organisation's; both `None` for a workflow with no type.
        status: A `WorkflowStatus` value.
        is_archived / archived_at / archived_by: The archive flag. A workflow that was never approved is archived with the
            flag alone and keeps its status; an approved one is withdrawn with the reason Archived and flagged too.
        approved_version_id: While an approved workflow is being revised, the version still served; otherwise `None`.
        owner_type / owner_id: Optional principal (a user or a group) accountable for the workflow.
        row_version: Optimistic counter, starting at 1.
        review_editor_ids: Ids of the users who changed the workflow during the review it is in.
        creator_id: Who created the record.
    """

    __tablename__ = "workflows"
    __table_args__ = (
        UniqueConstraint("project_id", "unique_code", name="uq_workflows_project_unique_code"),
        UniqueConstraint("organization_id", "unique_code", name="uq_workflows_org_unique_code"),
        CheckConstraint(_ONE_OWNER, name="ck_workflows_one_owner"),
        CheckConstraint(
            "(project_id IS NULL OR org_type_id IS NULL) AND (organization_id IS NULL OR project_type_id IS NULL)",
            name="ck_workflows_type_of_owner",
        ),
        principal_check_constraint("owner", nullable=True),
    )

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    unique_code: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(NAME_MAX))
    purpose: Mapped[str] = mapped_column(Text, default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    lane_label: Mapped[str] = mapped_column(String(16), default="name", server_default="name")
    line_names: Mapped[str] = mapped_column(String(16), default="header", server_default="header")
    connection_routing: Mapped[str] = mapped_column(String(16), default="merge", server_default="merge")
    boundary_symbol: Mapped[str] = mapped_column(String(16), default="cross", server_default="cross")
    boundary_position: Mapped[str] = mapped_column(String(16), default="on_edge", server_default="on_edge")
    hidden_views: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    drawing_places: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    default_failure_description: Mapped[str] = mapped_column(Text, default="", server_default="")
    default_failure_step_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "workflow_steps.id", ondelete="SET NULL", use_alter=True, name="fk_workflows_default_failure_step",
        ),
        nullable=True,
        index=True,
    )
    published_from_workflow_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="SET NULL"), nullable=True, index=True
    )
    takes_republish: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    project_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_workflow_types.id", ondelete="SET NULL"), nullable=True, index=True
    )
    org_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_type_definitions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", index=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    approved_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workflow_versions.id", ondelete="SET NULL", use_alter=True, name="fk_workflows_approved_version"),
        nullable=True,
    )
    owner_type: Mapped[str | None] = principal_type_column(nullable=True)
    owner_id: Mapped[uuid.UUID | None] = principal_id_column(nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    review_editor_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    creator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))

    @hybrid_property
    def served_status(self) -> str:
        """The status readers see: `approved` while an approved version is still served beside a pending revision (whose
        own stage, draft or under review, is `status`), otherwise `status`. In a query it is the matching SQL expression."""
        return "approved" if self.approved_version_id is not None else self.status

    @hybrid_property
    def in_use(self) -> bool:
        """Whether the workflow is neither archived nor withdrawn: the workflows the default lists, reports and pickers offer.
        In a query it is the matching SQL expression."""
        return not self.is_archived and self.status != "withdrawn"

    @in_use.inplace.expression
    @classmethod
    def _in_use_expression(cls) -> ColumnElement[bool]:
        """The SQL form of `in_use`."""
        return and_(cls.is_archived.is_(False), cls.status != "withdrawn")

    @served_status.inplace.expression
    @classmethod
    def _served_status_expression(cls) -> ColumnElement[str]:
        """The SQL form of `served_status`."""
        return case((cls.approved_version_id.is_not(None), "approved"), else_=cls.status)


class WorkflowTypeDefinition(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The organisation's list of workflow types (Data flow, User interaction, ...), the base every project's list starts
    from.

    Attributes:
        organization_id: The organisation.
        name: Display name, unique within the organisation.
        sort_order: Order in the list.
        is_active: Inactive types are not offered.
        definition: What the type means, shown in the Type field's help; `None` for none.
    """

    __tablename__ = "workflow_type_definitions"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_workflow_type_definitions_org_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)


class ProjectWorkflowType(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project's view of the workflow type list: an override of an organisation type (`org_type_id` set) or a type of
    the project's own (`org_type_id` null, named by `name_override`; enforced by a CHECK). A bare row with no override is
    created when a workflow uses an organisation type.

    Attributes:
        project_id: The project.
        org_type_id: The organisation type this overrides, or `None` for a project-only type.
        name_override / display_order_override / is_enabled: The project's own name, order and availability.
        definition: The project's own definition text; `None` follows the organisation's.
    """

    __tablename__ = "project_workflow_types"
    __table_args__ = (
        UniqueConstraint("project_id", "org_type_id", name="uq_project_workflow_types_project_org_type"),
        CheckConstraint(
            "org_type_id IS NOT NULL OR name_override IS NOT NULL", name="ck_project_workflow_types_local_has_name"
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    org_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_type_definitions.id", ondelete="SET NULL"), nullable=True
    )
    name_override: Mapped[str | None] = mapped_column(String(100), nullable=True)
    display_order_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)


class WorkflowArea(UUIDPKMixin, TimestampMixin, Base):
    """A band of a service blueprint that groups lanes: the lanes of an area sit together between the lines.

    Attributes:
        workflow_id: The workflow.
        name: Display name, unique within the workflow (case-insensitive).
        position: Order among the workflow's areas, from the top of the grid.
        line_above: Whether a line is drawn above the area.
        line_label: What the line is called; may be empty.
        publish_key: Identity shared with the copies made by publishing.
    """

    __tablename__ = "workflow_areas"
    __table_args__ = (Index("uq_workflow_areas_workflow_name", "workflow_id", text("lower(name)"), unique=True),)

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    line_above: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    line_label: Mapped[str] = mapped_column(String(NAME_MAX), default="", server_default="")
    publish_key: Mapped[uuid.UUID] = _publish_key()


class WorkflowLane(UUIDPKMixin, TimestampMixin, Base):
    """A pool or a lane of a workflow. On a service blueprint a lane is a row.

    Attributes:
        workflow_id: The workflow.
        name: Display name, unique among the workflow's pools and among the lanes of one pool (case-insensitive).
        kind: A `LaneKind` value.
        pool_id: On a lane, the pool it belongs to, or `None` for a lane of no pool; always `None` on a pool.
        area_id: On a lane, the blueprint area it sits in, or `None`; always `None` on a pool.
        position: Order among the pools, or among the lanes of one pool.
        publish_key: Identity shared with the copies made by publishing.
        actor_type / actor_id: The record the lane stands for (`actors.ACTOR_TYPES`), or both `None`. No foreign key:
            the record belongs to another module.
    """

    __tablename__ = "workflow_lanes"
    __table_args__ = (
        CheckConstraint("(actor_type IS NULL) = (actor_id IS NULL)", name="ck_workflow_lanes_actor"),
        CheckConstraint("kind = 'lane' OR (pool_id IS NULL AND area_id IS NULL)", name="ck_workflow_lanes_pool_is_plain"),
    )

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    kind: Mapped[str] = mapped_column(String(16), default="lane", server_default="lane")
    pool_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_lanes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_areas.id", ondelete="SET NULL"), nullable=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    publish_key: Mapped[uuid.UUID] = _publish_key()
    actor_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class WorkflowStage(UUIDPKMixin, TimestampMixin, Base):
    """A column of a service blueprint: one stage of what happens, in order.

    Attributes:
        workflow_id: The workflow.
        name: Display name.
        position: Order among the workflow's stages.
    """

    __tablename__ = "workflow_stages"

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    publish_key: Mapped[uuid.UUID] = _publish_key()


class WorkflowStep(UUIDPKMixin, TimestampMixin, Base):
    """A step of a workflow.

    Attributes:
        workflow_id: The workflow.
        project_id / organization_id: The workflow's owner, repeated.
        unique_code: Identifier unique within the owner (`STP-001`).
        name / description: Display name and free text.
        step_type: A `StepType` value.
        flow_role: A `FlowRole` value: what an event does to the flow where the order cannot say. `automatic` for every
            step that is not an event.
        trigger: An `EventTrigger` value: what an event waits for. `none` for every step that is not an event.
        trigger_detail: What the event waits for in words (the message, how long, the condition); empty for a step that is
            not an event and for a trigger of `none`.
        parent_step_id: The step this one is a child of, or `None` at the top of the outline.
        position: Order among the steps with the same parent, from 0.
        lane_id: The pool or lane the step is set in, or `None` to continue the previous step's (`outline`).
        stage_id: The stage the step is set in, or `None` to continue the previous step's.
        bpmn_x / bpmn_y: A position the person gave the step in the BPMN view, in the coordinates of its effective pool
            (the page when it has none); `None` leaves it to the layout.
        removed_at: When it was deleted (UTC), or `None` while it is part of the workflow.
        called_workflow_id: The workflow the step calls, or `None` (`calls`). A step has children or a call, not both.
        row_version: Optimistic counter, starting at 1.
        creator_id: Who created the record.
    """

    __tablename__ = "workflow_steps"
    __table_args__ = (
        UniqueConstraint("project_id", "unique_code", name="uq_workflow_steps_project_unique_code"),
        UniqueConstraint("organization_id", "unique_code", name="uq_workflow_steps_org_unique_code"),
        CheckConstraint(_ONE_OWNER, name="ck_workflow_steps_one_owner"),
        CheckConstraint("parent_step_id IS NULL OR parent_step_id <> id", name="ck_workflow_steps_not_own_parent"),
        CheckConstraint("(bpmn_x IS NULL) = (bpmn_y IS NULL)", name="ck_workflow_steps_position_pair"),
    )

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    unique_code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    step_type: Mapped[str] = mapped_column(String(32), default="task", server_default="task")
    flow_role: Mapped[str] = mapped_column(String(16), default="automatic", server_default="automatic")
    trigger: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    trigger_detail: Mapped[str] = mapped_column(String(NAME_MAX), default="", server_default="")
    parent_step_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_steps.id", ondelete="SET NULL"), nullable=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    lane_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_lanes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    stage_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_stages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    bpmn_x: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bpmn_y: Mapped[int | None] = mapped_column(Integer, nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    called_workflow_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="SET NULL"), nullable=True, index=True
    )
    publish_key: Mapped[uuid.UUID] = _publish_key()
    row_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    creator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class WorkflowFlow(UUIDPKMixin, TimestampMixin, Base):
    """An explicit directed connection between two steps of one workflow. A connection the outline implies is not stored.

    Attributes:
        workflow_id: The workflow.
        source_step_id / target_step_id: The ends.
        flow_kind: A `FlowKind` value.
        label: Words on the connection, such as a gateway's condition.
    """

    __tablename__ = "workflow_flows"

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    source_step_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_steps.id", ondelete="CASCADE"), index=True
    )
    target_step_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_steps.id", ondelete="CASCADE"), index=True
    )
    flow_kind: Mapped[str] = mapped_column(String(16), default="sequence", server_default="sequence")
    label: Mapped[str] = mapped_column(String(NAME_MAX), default="", server_default="")


class WorkflowFile(UUIDPKMixin, Base):
    """A file attached to a workflow."""

    __tablename__ = "workflow_files"
    __table_args__ = (UniqueConstraint("workflow_id", "file_id", name="uq_workflow_files_workflow_file"),)

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("file_assets.id", ondelete="CASCADE"), index=True
    )
    linked_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkflowVersion(UUIDPKMixin, Base):
    """An immutable copy of a workflow's content.

    Attributes:
        workflow_id: The workflow.
        version_no: Number within the workflow, from 1.
        event: A `VersionEvent` value: what caused the copy.
        comment: The note given with it.
        content: The fields, lanes, areas, stages, steps and connections as they stood (`versions.content_of`).
        source_workflow_id / source_version_no: On a copy made by publishing, the project workflow and version the
            content came from.
        created_by / created_at: Who caused it, and when (UTC).
    """

    __tablename__ = "workflow_versions"
    __table_args__ = (UniqueConstraint("workflow_id", "version_no", name="uq_workflow_versions_workflow_number"),)

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    version_no: Mapped[int] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(24))
    comment: Mapped[str] = mapped_column(Text, default="", server_default="")
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    source_workflow_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_version_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkflowSetting(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One of the module's settings. A row exists only where someone chose.

    Attributes:
        organization_id: The owning organisation.
        project_id: The project, or `None` for the organisation's value.
        key: Which setting (`settings.VALUES`).
        value: The choice.
        locked: On the organisation's row only: projects cannot choose otherwise.
    """

    __tablename__ = "workflow_settings"
    __table_args__ = (
        Index(
            "uq_workflow_settings_org", "organization_id", "key", unique=True,
            postgresql_where=text("project_id IS NULL"),
        ),
        Index("uq_workflow_settings_project", "project_id", "key", unique=True),
        CheckConstraint("project_id IS NULL OR NOT locked", name="ck_workflow_settings_lock_is_org"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    key: Mapped[str] = mapped_column(String(32))
    value: Mapped[str] = mapped_column(String(512))
    locked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
