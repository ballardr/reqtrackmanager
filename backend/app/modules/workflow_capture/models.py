"""
Module: modules.workflow_capture.models

The module's tables:

- `Workflow` — a documented way of working (`WFL-nnn`), owned by a project or by the organisation.
- `WorkflowDiagram` — one of a workflow's views of itself: a written outline, a BPMN diagram or a service blueprint.
- `WorkflowStep` — an activity, event, gateway or note of a diagram (`STP-nnn`): a record in its own right, so it can be
  linked, tagged, placed, commented on and searched.
- `WorkflowLane` — a pool or lane of a diagram; on a service blueprint, a row.
- `WorkflowStage` — a column of a service blueprint.
- `WorkflowFlow` — a directed connection between two steps of one diagram.
- `WorkflowFile` — a file attached to a workflow.
- `WorkflowVersion` — an immutable copy of a workflow with its diagrams, taken at each lifecycle move or on request.
- `WorkflowSetting` — one of the module's settings, for the organisation or one project.

Design decisions:
- A workflow and each of its steps is owned by exactly one of a project or an organisation (a CHECK). A step repeats its
  workflow's owner so its code is unique per owner and it can be found without a join.
- A step is soft-deleted (`removed_at`), so its code is never given to another step.
- A BPMN diagram's `diagram_xml` is its drawing, and its steps and flows are a projection of it, matched by
  `diagram_element_id` (`bpmn_save`, `bpmn_write`). A step with no element id is not on the drawing. The document is
  loaded only where it is used.
- A service blueprint is a grid: a step sits where its lane (the row) and its stage (the column) cross. A blueprint lane
  belongs to one of five areas, which fix where the three lines of the blueprint are drawn.
- `row_version` is an optimistic counter a save quotes; changing what a diagram holds advances the diagram's.
- `active_version_id` is set only while an active workflow is being revised: it names the version still served.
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
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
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
        perspective: A `Perspective` value.
        lane_label: A `LaneLabel` value: what drawings write on a lane that has an actor.
        default_failure_description / default_failure_step_id: What happens to a failure no step handles itself, and
            optionally the step it goes to.
        derived_from_workflow_id: The workflow this one was drawn up from, or `None`.
        published_from_workflow_id: On an organisation workflow, the project workflow it was published from, or `None`.
        takes_republish: Whether publishing that project workflow again replaces this one's content. At most one copy
            of a source does; a copy published separately does not.
        adopted_at: When a proposal was adopted as the current workflow (UTC), or `None`.
        status: A `WorkflowStatus` value.
        active_version_id: While an active workflow is being revised, the version still served; otherwise `None`.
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
            "derived_from_workflow_id IS NULL OR derived_from_workflow_id <> id", name="ck_workflows_not_derived_from_self"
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
    perspective: Mapped[str] = mapped_column(String(16), default="current", server_default="current")
    lane_label: Mapped[str] = mapped_column(String(16), default="name", server_default="name")
    default_failure_description: Mapped[str] = mapped_column(Text, default="", server_default="")
    default_failure_step_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "workflow_steps.id", ondelete="SET NULL", use_alter=True, name="fk_workflows_default_failure_step",
        ),
        nullable=True,
        index=True,
    )
    derived_from_workflow_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="SET NULL"), nullable=True, index=True
    )
    published_from_workflow_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="SET NULL"), nullable=True, index=True
    )
    takes_republish: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    adopted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workflow_versions.id", ondelete="SET NULL", use_alter=True, name="fk_workflows_active_version"),
        nullable=True,
    )
    owner_type: Mapped[str | None] = principal_type_column(nullable=True)
    owner_id: Mapped[uuid.UUID | None] = principal_id_column(nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    review_editor_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    creator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class WorkflowDiagram(UUIDPKMixin, TimestampMixin, Base):
    """One view of a workflow, holding steps, lanes and flows.

    Attributes:
        workflow_id: The workflow.
        name: Unique within the workflow, so a file import can name it.
        kind: A `DiagramKind` value.
        position: Order among the workflow's diagrams.
        is_primary: Whether it is the diagram shown first; at most one per workflow.
        diagram_xml: The BPMN 2.0 document of a BPMN diagram, or `None` for another kind.
        publish_key: Identity shared with the copies made by publishing (also on lanes, stages and steps).
        row_version: Optimistic counter, advanced by every change to the diagram or what it holds.
    """

    __tablename__ = "workflow_diagrams"
    __table_args__ = (UniqueConstraint("workflow_id", "name", name="uq_workflow_diagrams_workflow_name"),)

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    kind: Mapped[str] = mapped_column(String(24), default="written", server_default="written")
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    diagram_xml: Mapped[str | None] = mapped_column(Text, nullable=True, deferred=True)
    publish_key: Mapped[uuid.UUID] = _publish_key()
    row_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class WorkflowLane(UUIDPKMixin, TimestampMixin, Base):
    """A pool or lane of a diagram.

    Attributes:
        diagram_id: The diagram.
        name: Display name.
        kind: A `LaneKind` value.
        area: On a service blueprint, the `BlueprintArea` the row belongs to; otherwise `None`.
        position: Order among the diagram's lanes.
        diagram_element_id: Its pool or lane in the diagram's BPMN document, or `None` on a diagram that has none.
        actor_type / actor_id: The record the lane stands for (`actors.ACTOR_TYPES`), or both `None`. No foreign key:
            the record belongs to another module.
    """

    __tablename__ = "workflow_lanes"
    __table_args__ = (CheckConstraint("(actor_type IS NULL) = (actor_id IS NULL)", name="ck_workflow_lanes_actor"),)

    diagram_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_diagrams.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    kind: Mapped[str] = mapped_column(String(16), default="lane", server_default="lane")
    area: Mapped[str | None] = mapped_column(String(32), nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    diagram_element_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    publish_key: Mapped[uuid.UUID] = _publish_key()
    actor_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class WorkflowStage(UUIDPKMixin, TimestampMixin, Base):
    """A column of a service blueprint: one stage of what happens, in order.

    Attributes:
        diagram_id: The service blueprint.
        name: Display name.
        position: Order among the diagram's stages.
    """

    __tablename__ = "workflow_stages"

    diagram_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_diagrams.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    publish_key: Mapped[uuid.UUID] = _publish_key()


class WorkflowStep(UUIDPKMixin, TimestampMixin, Base):
    """A step of a diagram.

    Attributes:
        diagram_id: The diagram.
        project_id / organization_id: The workflow's owner, repeated.
        unique_code: Identifier unique within the owner (`STP-001`).
        name / description: Display name and free text.
        step_type: A `StepType` value.
        position: Order in the diagram's outline.
        lane_id: The lane it sits in, or `None`.
        stage_id: On a service blueprint, the stage (column) it sits in, or `None`.
        diagram_element_id: Its element in the diagram's BPMN document, or `None` when it is not on a drawing.
        removed_at: When it was deleted (UTC), or `None` while it is part of the diagram.
        called_diagram_id: The diagram the step calls, of this or another workflow, or `None` (`calls`).
        row_version: Optimistic counter, starting at 1.
        review_editor_ids: Ids of the users who changed the workflow during the review it is in.
        creator_id: Who created the record.
    """

    __tablename__ = "workflow_steps"
    __table_args__ = (
        UniqueConstraint("project_id", "unique_code", name="uq_workflow_steps_project_unique_code"),
        UniqueConstraint("organization_id", "unique_code", name="uq_workflow_steps_org_unique_code"),
        CheckConstraint(_ONE_OWNER, name="ck_workflow_steps_one_owner"),
    )

    diagram_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_diagrams.id", ondelete="CASCADE"), index=True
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
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    lane_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_lanes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    stage_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_stages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    diagram_element_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    called_diagram_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_diagrams.id", ondelete="SET NULL"), nullable=True, index=True
    )
    publish_key: Mapped[uuid.UUID] = _publish_key()
    row_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    creator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class WorkflowFlow(UUIDPKMixin, TimestampMixin, Base):
    """A directed connection between two steps of one diagram.

    Attributes:
        diagram_id: The diagram.
        source_step_id / target_step_id: The ends.
        flow_kind: A `FlowKind` value.
        label: Words on the connection, such as a gateway's condition.
        diagram_element_id: Its element in the diagram's BPMN document, or `None` on a diagram that has none.
    """

    __tablename__ = "workflow_flows"

    diagram_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_diagrams.id", ondelete="CASCADE"), index=True
    )
    source_step_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_steps.id", ondelete="CASCADE"), index=True
    )
    target_step_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_steps.id", ondelete="CASCADE"), index=True
    )
    flow_kind: Mapped[str] = mapped_column(String(16), default="sequence", server_default="sequence")
    label: Mapped[str] = mapped_column(String(NAME_MAX), default="", server_default="")
    diagram_element_id: Mapped[str | None] = mapped_column(String(255), nullable=True)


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
        content: The fields, diagrams, lanes, steps and connections as they stood (`versions.content_of`).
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
    value: Mapped[str] = mapped_column(String(32))
    locked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
