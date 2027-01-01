"""
Module: modules.decisions.comparisons.models

The tables of an options comparison.

Responsibilities:
- `OptionsComparison`: the record, its settings, conclusion and approval.
- `OrganizationComparisonSettings`, `ProjectComparisonSettings`: what an organisation and a project have chosen for their
  comparisons as a whole.
- `ComparisonTypeDefinition`, `ProjectComparisonType`: the type vocabulary, an organisation list with a project view.
- `ComparisonTypeTemplate`, `ComparisonTemplateCriterion`: what a type copies into a new comparison.
- `ComparisonOption`, `ComparisonCriterion`, `ComparisonScore`: the matrix.
- `ComparisonWeightJudgement`, `ComparisonOptionJudgement`: pairwise answers about criteria, and about options.
- `ComparisonEvaluator`, `ComparisonEvaluatorCriterion`: who scores separately, and which criteria.
- `ComparisonReference`, `ComparisonFile`: records and files named by a part.
- `ComparisonVersion`, `ComparisonVersionOption`: what each conclusion said, kept as it was.

Design decisions:
- The columns shared with other assessments come from `models.assessment`; the keys and the constraints between the tables
  are declared here.
- A score names the evaluator's row, not the person or group, so only `ComparisonEvaluator` refers to a principal and a
  group's deletion or reassignment changes one row.
- The two kinds of pairwise judgement have a table each, so both items are real foreign keys and a deleted option or
  criterion takes its judgements with it.
- Totals, ranks and sensitivity are never stored for the comparison; they are calculated from these rows. A version stores
  them, because it has to keep saying what it said.
- A version is a copy, not rows that point at the parts, so later work on the comparison cannot reach it. Its options are rows
  of their own, so a page of a large one is read without the rest.

Dependencies: `models.assessment`, `models.principal`.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.assessment import (
    AssessmentEvaluatorMixin,
    AssessmentScoreMixin,
    AssessmentSettingsMixin,
    CriterionImportanceMixin,
    EvaluationCriterionMixin,
    PairwiseJudgementMixin,
    ReassessmentMixin,
    RecordReferenceMixin,
    assessment_settings_constraint,
    criterion_constraint,
    judgement_constraint,
    score_constraint,
)
from app.models.base import TimestampMixin, UUIDPKMixin, str_enum
from app.models.principal import principal_check_constraint, principal_id_column, principal_type_column
from app.modules.decisions.comparisons.enums import ComparisonStatus, ModerationBy, VersionEnd


class ComparisonTypeDefinition(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The organisation's list of comparison types (Solution selection, Tender evaluation, ...).

    Attributes:
        organization_id: The owning organisation.
        name: Display name, unique in the organisation.
        sort_order: Display order.
        is_active: An inactive type is no longer offered and is kept for the comparisons that use it.
    """

    __tablename__ = "comparison_type_definitions"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_comparison_type_definitions_org_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProjectComparisonType(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project's view of one comparison type: an organisation type, optionally renamed, reordered or disabled, or a type
    of the project's own. A comparison references this row.

    Attributes:
        project_id: The owning project.
        org_type_id: The organisation type this row stands for, or `None` for the project's own type.
        name_override: The name here; required for the project's own type.
        display_order_override: Replaces the organisation type's `sort_order` here.
        is_enabled: Whether the type is offered when a comparison is created here.
    """

    __tablename__ = "project_comparison_types"
    __table_args__ = (
        UniqueConstraint("project_id", "org_type_id", name="uq_project_comparison_types_project_org_type"),
        CheckConstraint(
            "org_type_id IS NOT NULL OR name_override IS NOT NULL", name="ck_project_comparison_types_local_has_name"
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    org_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_type_definitions.id", ondelete="SET NULL"), nullable=True
    )
    name_override: Mapped[str | None] = mapped_column(String(100), nullable=True)
    display_order_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class ComparisonTypeTemplate(UUIDPKMixin, TimestampMixin, AssessmentSettingsMixin, RequestCached, Base):
    """What a comparison type copies into a new comparison: the settings here and the criteria of
    `ComparisonTemplateCriterion`. A comparison is never linked to the template afterwards.

    Attributes:
        org_type_id: The organisation type it belongs to, or `None` for a project's own template.
        project_type_id: The project's row of the type, or `None`. A project's own template replaces the organisation
            type's there. Exactly one of the two is set.
    """

    __tablename__ = "comparison_type_templates"
    __table_args__ = (
        UniqueConstraint("org_type_id", name="uq_comparison_type_templates_org_type"),
        UniqueConstraint("project_type_id", name="uq_comparison_type_templates_project_type"),
        CheckConstraint("(org_type_id IS NULL) <> (project_type_id IS NULL)", name="ck_comparison_type_templates_one_owner"),
        assessment_settings_constraint("ck_comparison_type_templates_settings"),
    )

    org_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_type_definitions.id", ondelete="CASCADE"), nullable=True
    )
    project_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_comparison_types.id", ondelete="CASCADE"), nullable=True
    )


class ComparisonTemplateCriterion(UUIDPKMixin, TimestampMixin, EvaluationCriterionMixin, RequestCached, Base):
    """An evaluation criterion of a type's template."""

    __tablename__ = "comparison_template_criteria"
    __table_args__ = (
        Index("ix_comparison_template_criteria_template_id", "template_id", "position"),
        criterion_constraint("ck_comparison_template_criteria_weight"),
    )

    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_type_templates.id", ondelete="CASCADE")
    )


class OptionsComparison(UUIDPKMixin, TimestampMixin, AssessmentSettingsMixin, Base):
    """Options scored against evaluation criteria, normally concluded once and kept as the evidence behind a Decision.

    Attributes:
        project_id: The owning project.
        unique_code: Project-scoped code (`"MCA-001"`).
        title: Short display title.
        question: What has to be chosen, in Markdown.
        comparison_type_id: The project's row for the type.
        status: `ComparisonStatus`.
        owner_type / owner_id: The user or group that maintains the record and may edit and conclude it.
        moderator_type / moderator_id: Who opens independent scores and records the agreed ones; empty for the owner.
        due_date: A calendar date in the day of the person who sets it.
        scoring_opened_at / scoring_opened_by_id: When (UTC) and by whom independent scores were opened; while the
            mode is independent and this is empty, the scores are sealed.
        scoring_opened_reason: Why they were opened before every evaluator had submitted.
        rescored_after_opening: Whether scoring was reopened after the scores had been read, so they are no longer
            independent.
        weights_changed_at / weights_changed_by_id: The last change of a weight, kind, method or criterion made after a
            score existed (UTC).
        summary / recommendation: The conclusion, in Markdown.
        recommendation_reason: Why the recommended options are not the highest ranked, in Markdown.
        concluded_at / concluded_by_id: When (UTC) and by whom it was concluded.
        approved_at / approved_by_id / approval_comment: When (UTC), by whom and with what comment it was approved.
        status_reason: Why the comparison was last returned or reopened, in Markdown.
        creator_id: Who created the record; separated from its approval as for other types.
        row_version: Advanced by every change; a save quotes the one it was based on.
    """

    __tablename__ = "options_comparisons"
    __table_args__ = (
        UniqueConstraint("project_id", "unique_code", name="uq_options_comparisons_project_code"),
        principal_check_constraint("owner"),
        principal_check_constraint("moderator", nullable=True),
        assessment_settings_constraint("ck_options_comparisons_settings"),
        Index("ix_options_comparisons_comparison_type_id", "comparison_type_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    unique_code: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(300))
    question: Mapped[str | None] = mapped_column(Text, nullable=True)
    comparison_type_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project_comparison_types.id"))
    status: Mapped[ComparisonStatus] = mapped_column(str_enum(ComparisonStatus, 20), default=ComparisonStatus.DRAFT)
    owner_type: Mapped[str] = principal_type_column()
    owner_id: Mapped[uuid.UUID] = principal_id_column()
    moderator_type: Mapped[str | None] = principal_type_column(nullable=True)
    moderator_id: Mapped[uuid.UUID | None] = principal_id_column(nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    scoring_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scoring_opened_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    scoring_opened_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rescored_after_opening: Mapped[bool] = mapped_column(Boolean, default=False)
    weights_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    weights_changed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    concluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    concluded_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    approval_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    creator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class ComparisonSettingsMixin:
    """The settings of options comparisons that an organisation and a project may each choose. An empty one is not chosen
    here: a project follows its nearest ancestor that has chosen, then the organisation, then the built-in default.

    Attributes:
        concluded_counts_as_approved: Whether a Concluded comparison counts as approved where a rule asks for an approved
            record.
        moderation_by: `ModerationBy`.
    """

    concluded_counts_as_approved: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    moderation_by: Mapped[ModerationBy | None] = mapped_column(str_enum(ModerationBy, 20), nullable=True)


class OrganizationComparisonSettings(UUIDPKMixin, TimestampMixin, ComparisonSettingsMixin, RequestCached, Base):
    """What an organisation has chosen for the options comparisons of its projects.

    Attributes:
        organization_id: The organisation.
    """

    __tablename__ = "organization_comparison_settings"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_organization_comparison_settings_organization"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))


class ProjectComparisonSettings(UUIDPKMixin, TimestampMixin, ComparisonSettingsMixin, RequestCached, Base):
    """What a project has chosen for its options comparisons.

    Attributes:
        project_id: The project.
    """

    __tablename__ = "project_comparison_settings"
    __table_args__ = (UniqueConstraint("project_id", name="uq_project_comparison_settings_project"),)

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))


class ComparisonOption(UUIDPKMixin, TimestampMixin, Base):
    """Something that could be chosen. Only the label is required: an option may be a product, a tender or an approach that
    is recorded nowhere else, or name any record (`ComparisonReference`).

    Attributes:
        comparison_id: The comparison.
        label: Short name.
        description: What it is, in Markdown.
        position: The order the options are listed in.
        supplier: Who offers it.
        external_reference: A product, quotation or tender number.
        url: An `http` or `https` address, stored and never fetched by the server.
        is_recommended: Whether the conclusion recommends it; there may be several.
    """

    __tablename__ = "comparison_options"
    __table_args__ = (Index("ix_comparison_options_comparison_id", "comparison_id", "position"),)

    comparison_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("options_comparisons.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    supplier: Mapped[str | None] = mapped_column(String(200), nullable=True)
    external_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    url: Mapped[str | None] = mapped_column(String(900), nullable=True)
    is_recommended: Mapped[bool] = mapped_column(Boolean, default=False)


class ComparisonCriterion(UUIDPKMixin, TimestampMixin, EvaluationCriterionMixin, CriterionImportanceMixin, Base):
    """An evaluation criterion of one comparison. Where the weights come from pairwise answers, the basis of a weighted criterion
    is that of the last weight given directly and no result uses it.

    Attributes:
        comparison_id: The comparison.
    """

    __tablename__ = "comparison_criteria"
    __table_args__ = (
        Index("ix_comparison_criteria_comparison_id", "comparison_id", "position"),
        criterion_constraint("ck_comparison_criteria_weight"),
    )

    comparison_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("options_comparisons.id", ondelete="CASCADE"))


class ComparisonEvaluator(UUIDPKMixin, TimestampMixin, AssessmentEvaluatorMixin, Base):
    """A person or group that scores a comparison separately.

    Attributes:
        comparison_id: The comparison.
    """

    __tablename__ = "comparison_evaluators"
    __table_args__ = (
        UniqueConstraint("comparison_id", "evaluator_type", "evaluator_id", name="uq_comparison_evaluators_principal"),
        principal_check_constraint("evaluator"),
    )

    comparison_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("options_comparisons.id", ondelete="CASCADE"))


class ComparisonEvaluatorCriterion(Base):
    """A criterion assigned to an evaluator who does not score all of them."""

    __tablename__ = "comparison_evaluator_criteria"
    __table_args__ = (Index("ix_comparison_evaluator_criteria_criterion_id", "criterion_id"),)

    evaluator_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_evaluators.id", ondelete="CASCADE"), primary_key=True
    )
    criterion_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_criteria.id", ondelete="CASCADE"), primary_key=True
    )


class ComparisonScore(UUIDPKMixin, TimestampMixin, AssessmentScoreMixin, Base):
    """The score of one option under one criterion: the agreed one, or one evaluator's.

    Attributes:
        option_id / criterion_id: The cell.
        evaluator_id: The evaluator, or `None` for the agreed score the ranking uses.
    """

    __tablename__ = "comparison_scores"
    __table_args__ = (
        UniqueConstraint(
            "option_id", "criterion_id", "evaluator_id", name="uq_comparison_scores_cell", postgresql_nulls_not_distinct=True,
        ),
        Index("ix_comparison_scores_criterion_id", "criterion_id"),
        Index("ix_comparison_scores_evaluator_id", "evaluator_id"),
        score_constraint("ck_comparison_scores_one_value"),
    )

    option_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("comparison_options.id", ondelete="CASCADE"))
    criterion_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("comparison_criteria.id", ondelete="CASCADE"))
    evaluator_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_evaluators.id", ondelete="CASCADE"), nullable=True
    )


class ComparisonWeightJudgement(UUIDPKMixin, TimestampMixin, PairwiseJudgementMixin, Base):
    """One answer about which of two criteria matters more. The criteria weights are one agreed set, so it names no
    evaluator. Both criteria belong to one comparison.

    Attributes:
        preferred_id / other_id: The two criteria.
    """

    __tablename__ = "comparison_weight_judgements"
    __table_args__ = (
        Index(
            "uq_comparison_weight_judgements_pair", text("least(preferred_id, other_id)"), text("greatest(preferred_id, other_id)"),
            unique=True,
        ),
        Index("ix_comparison_weight_judgements_preferred_id", "preferred_id"),
        Index("ix_comparison_weight_judgements_other_id", "other_id"),
        judgement_constraint("ck_comparison_weight_judgements_pair"),
    )

    preferred_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("comparison_criteria.id", ondelete="CASCADE"))
    other_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("comparison_criteria.id", ondelete="CASCADE"))


class ComparisonOptionJudgement(UUIDPKMixin, TimestampMixin, PairwiseJudgementMixin, ReassessmentMixin, Base):
    """One answer about which of two options is better under a criterion scored in pairs.

    Attributes:
        criterion_id: The criterion.
        preferred_id / other_id: The two options.
        evaluator_id: The evaluator, or `None` for the agreed set.
    """

    __tablename__ = "comparison_option_judgements"
    __table_args__ = (
        Index(
            "uq_comparison_option_judgements_pair", "criterion_id", "evaluator_id",
            text("least(preferred_id, other_id)"), text("greatest(preferred_id, other_id)"),
            unique=True, postgresql_nulls_not_distinct=True,
        ),
        Index("ix_comparison_option_judgements_preferred_id", "preferred_id"),
        Index("ix_comparison_option_judgements_other_id", "other_id"),
        Index("ix_comparison_option_judgements_evaluator_id", "evaluator_id"),
        judgement_constraint("ck_comparison_option_judgements_pair"),
    )

    criterion_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("comparison_criteria.id", ondelete="CASCADE"))
    preferred_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("comparison_options.id", ondelete="CASCADE"))
    other_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("comparison_options.id", ondelete="CASCADE"))
    evaluator_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_evaluators.id", ondelete="CASCADE"), nullable=True
    )


class ComparisonReference(UUIDPKMixin, TimestampMixin, RecordReferenceMixin, Base):
    """A record named by a comparison: the record an option stands for, a source of a criterion, or evidence for a score.
    Exactly one of the three owners is set, and an option names one record at most.

    Attributes:
        option_id / criterion_id / score_id: The part that names the record.
    """

    __tablename__ = "comparison_references"
    __table_args__ = (
        CheckConstraint("num_nonnulls(option_id, criterion_id, score_id) = 1", name="ck_comparison_references_one_owner"),
        UniqueConstraint("option_id", name="uq_comparison_references_option"),
        UniqueConstraint("criterion_id", "record_type", "record_id", name="uq_comparison_references_criterion_record"),
        UniqueConstraint("score_id", "record_type", "record_id", name="uq_comparison_references_score_record"),
        Index("ix_comparison_references_record", "record_type", "record_id"),
        Index("ix_comparison_references_link_id", "link_id"),
    )

    option_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_options.id", ondelete="CASCADE"), nullable=True
    )
    criterion_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_criteria.id", ondelete="CASCADE"), nullable=True
    )
    score_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_scores.id", ondelete="CASCADE"), nullable=True
    )


class ComparisonFile(UUIDPKMixin, Base):
    """A file attached to a comparison, or to one of its options.

    Attributes:
        comparison_id: The comparison, always set, which decides who may read the file.
        option_id: The option the file belongs to, or `None` for the comparison as a whole.
        file_id: The file.
        linked_by: Who attached it.
        created_at: When (UTC).
    """

    __tablename__ = "comparison_files"
    __table_args__ = (
        UniqueConstraint(
            "comparison_id", "option_id", "file_id", name="uq_comparison_files_file", postgresql_nulls_not_distinct=True,
        ),
        Index("ix_comparison_files_option_id", "option_id"),
        Index("ix_comparison_files_file_id", "file_id"),
    )

    comparison_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("options_comparisons.id", ondelete="CASCADE"))
    option_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comparison_options.id", ondelete="CASCADE"), nullable=True
    )
    file_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("file_assets.id", ondelete="CASCADE"))
    linked_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ComparisonVersion(UUIDPKMixin, TimestampMixin, Base):
    """What one conclusion of a comparison said, with its approval. The content never changes, except that a record deleted for
    good loses its name in it.

    Attributes:
        comparison_id: The comparison.
        version_number: 1 for its first conclusion.
        content: `versions.StoredContent`: the question, settings, criteria, answers, evaluators, result and conclusion.
        concluded_at / concluded_by_id: When (UTC) and by whom it was concluded.
        approved_at / approved_by_id / approval_comment: When (UTC), by whom and with what comment it was approved.
        is_self_approved: Whether the approver had created the comparison.
        ended_as: `VersionEnd`, or `None` while this is the comparison's present conclusion.
        ended_at / ended_by_id / ended_reason: When (UTC), by whom and why it was returned or reopened.
        named_record_ids: The records the version names, so the erasure of one finds it.
    """

    __tablename__ = "comparison_versions"
    __table_args__ = (
        UniqueConstraint("comparison_id", "version_number", name="uq_comparison_versions_number"),
        CheckConstraint("(ended_as IS NULL) = (ended_at IS NULL)", name="ck_comparison_versions_end"),
        Index("ix_comparison_versions_named_record_ids", "named_record_ids", postgresql_using="gin"),
    )

    comparison_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("options_comparisons.id", ondelete="CASCADE"))
    version_number: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, deferred=True)
    concluded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    concluded_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    approval_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    ended_as: Mapped[VersionEnd | None] = mapped_column(str_enum(VersionEnd, 20), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    ended_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    named_record_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)


class ComparisonVersionOption(UUIDPKMixin, Base):
    """One option as a version holds it.

    Attributes:
        version_id: The version.
        option_id: The option's id when the comparison was concluded. The option itself may be deleted later.
        label: Its name. The rest of the version refers to the option by id.
        position / place: Its place in the options' own order, and in the result.
        is_recommended: Whether the conclusion recommended it.
        content: `versions.StoredOption`: its fields, scores and result.
        named_record_ids: The records it names.
    """

    __tablename__ = "comparison_version_options"
    __table_args__ = (Index("ix_comparison_version_options_version_id", "version_id", "position"),)

    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("comparison_versions.id", ondelete="CASCADE"))
    option_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    label: Mapped[str] = mapped_column(String(500))
    position: Mapped[int] = mapped_column(Integer)
    place: Mapped[int] = mapped_column(Integer)
    is_recommended: Mapped[bool] = mapped_column(Boolean, default=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, deferred=True)
    named_record_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
