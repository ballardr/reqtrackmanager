"""
Module: models.notification

In-app and email notification models (Pelion v2, C-N-01..05). `Notification`
rows back the in-UI notification centre (C-N-02); `NotificationPreference`
lets a user opt in/out of each notification type per channel (C-N-04);
`User.email_digest_mode` (in models.user) controls whether email
notifications go out instantly, as a daily digest, or not at all (C-N-05).

`type` is stored as a plain string: the core `NotificationType` values plus any
kind a module declares on `ModuleDefinition.notification_types`, validated by
`services.notifications.resolve_notification_type`.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import UUIDPKMixin


class NotificationType(str, enum.Enum):
    """Notification event types (C-N-01)."""

    PROJECT_JOINED = "project_joined"
    STAGE_SCOPING = "stage_scoping"
    STAGE_REVIEW = "stage_review"
    STAGE_APPROVED = "stage_approved"
    STAGE_COMPLETED = "stage_completed"
    CHANGE_REQUEST_SUBMITTED = "change_request_submitted"
    STAKEHOLDER_INPUT_REQUESTED = "stakeholder_input_requested"
    CHANGE_REQUEST_APPROVED = "change_request_approved"
    CHANGE_REQUEST_REJECTED = "change_request_rejected"
    REQUIREMENTS_UPDATED = "requirements_updated"
    PASSWORD_CHANGED = "password_changed"
    PERMISSION_GRANTED = "permission_granted"
    PERMISSION_REVOKED = "permission_revoked"
    COMMENT_ADDED = "comment_added"
    REQUIREMENT_REVIEW_DUE = "requirement_review_due"
    STAGE_REVIEW_AUTO_APPROVED = "stage_review_auto_approved"
    STAGE_REVIEW_DEADLINE = "stage_review_deadline"
    # A stage's automatic approval was refused because a baseline check failed (services/stages.py).
    STAGE_BASELINE_REFUSED = "stage_baseline_refused"
    # Phase schedule reminders for a stage or a component's track (services/stage_phase_plans.py).
    STAGE_PHASE_UPCOMING = "stage_phase_upcoming"
    STAGE_PHASE_OVERDUE = "stage_phase_overdue"
    STAGE_PHASE_COMPLETED = "stage_phase_completed"
    PROJECT_MEMBERS_CHANGED_BY_ORG = "project_members_changed_by_org"
    # Deployment health alert sent to server admins (services/storage_health.py, services/disk_monitor.py).
    SYSTEM_STORAGE_ALERT = "system_storage_alert"
    # A server-wide or organisation announcement sent as a notification (services/announcements.py).
    SYSTEM_ANNOUNCEMENT = "system_announcement"
    # An organisation policy published with "notify members" chosen (services/org_policies.py).
    POLICY_PUBLISHED = "policy_published"
    # A policy that requires acceptance was published or a reminder was sent (services/policy_acknowledgements.py).
    POLICY_ACKNOWLEDGEMENT_REQUIRED = "policy_acknowledgement_required"
    # An organisation's stored files reached 90% of its storage limit (services/storage_usage.py).
    STORAGE_LIMIT_NEAR = "storage_limit_near"
    # A background custom report finished or failed (services/report_run_jobs.py).
    REPORT_RUN_FINISHED = "report_run_finished"

    # Compliance Module (§18) — every event §18 lists. These
    # predate the registry-backed mechanism below and stay here; a module added
    # since declares its kinds on `ModuleDefinition.notification_types` instead
    # of adding members to this enum.
    COMPLIANCE_REQUIRED_ACTION_DUE_SOON = "compliance_required_action_due_soon"
    COMPLIANCE_REQUIRED_ACTION_OVERDUE = "compliance_required_action_overdue"
    COMPLIANCE_TARGET_DATE_APPROACHING = "compliance_target_date_approaching"
    COMPLIANCE_TARGET_DATE_EXCEEDED = "compliance_target_date_exceeded"
    COMPLIANCE_APPROVAL_REQUESTED = "compliance_approval_requested"
    COMPLIANCE_ASSESSMENT_REJECTED = "compliance_assessment_rejected"
    COMPLIANCE_APPROVAL_INVALIDATED = "compliance_approval_invalidated"
    COMPLIANCE_REVIEW_DUE = "compliance_review_due"
    COMPLIANCE_REVIEW_OVERDUE = "compliance_review_overdue"
    COMPLIANCE_EVIDENCE_EXPIRING_SOON = "compliance_evidence_expiring_soon"
    COMPLIANCE_EVIDENCE_EXPIRED = "compliance_evidence_expired"
    COMPLIANCE_REQUIREMENT_NON_COMPLIANT = "compliance_requirement_non_compliant"
    COMPLIANCE_STANDARD_UPDATE_REVIEW_NEEDED = "compliance_standard_update_review_needed"
    COMPLIANCE_ASSIGNMENT_CREATED = "compliance_assignment_created"

    # A record of any type moved into the step before its approval (services/record_notices.py).
    RECORD_APPROVAL_REQUESTED = "record_approval_requested"
    # A record of any type was approved or refused (services/record_notices.py).
    RECORD_DECIDED = "record_decided"
    # A record of any type with a review date is due for review, or the review is overdue (services/record_reviews.py).
    RECORD_REVIEW_DUE = "record_review_due"
    RECORD_REVIEW_OVERDUE = "record_review_overdue"
    # A record of any type in a working state has had no activity for the period its policy sets
    # (services/record_staleness.py), and the automatic abandon that follows when the policy sets one.
    RECORD_STALE_REMINDER = "record_stale_reminder"
    RECORD_ABANDONED_STALE = "record_abandoned_stale"
    # A record a link points at left force (withdrawn, rejected, cancelled or archived), so the link needs review
    # (services/link_review.py).
    LINK_REVIEW_REQUIRED = "link_review_required"
    # A person who may not change a link asked the Link holders to remove or confirm it (services/link_requests.py).
    LINK_CHANGE_REQUESTED = "link_change_requested"


class DigestMode(str, enum.Enum):
    """How often email notifications are sent (C-N-05)."""

    INSTANT = "instant"
    DAILY = "daily"
    NONE = "none"


class Notification(UUIDPKMixin, Base):
    """A single notification event for a user (C-N-01, C-N-02).

    Attributes:
        emailed_at: When the email channel actually sent this notification
            (instantly, or as part of a daily digest batch); null if the
            user has email disabled for this type or digest mode is "none".
    """

    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text, default="")
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    # Set for a notification about a record the organisation itself owns (it has no project), so opening it finds the
    # organisation page of the record.
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True
    )
    entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationPreference(UUIDPKMixin, Base):
    """Per-user, per-type, per-channel notification opt-in (C-N-04)."""

    __tablename__ = "notification_preferences"
    __table_args__ = (UniqueConstraint("user_id", "type"),)

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(50))
    ui_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
