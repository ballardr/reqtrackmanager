"""
Module: modules.decisions.comparisons.perf_dataset

The dataset generator of the `options_comparison` type: comparisons in every status with an owner, a type, a question, a
conclusion once concluded, comments, tags, links, audit events and the sequence counter.

Dependencies: `perf_dataset.records`, this package's models.
"""

from __future__ import annotations

from datetime import timedelta

from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import ComparisonTypeDefinition, OptionsComparison, ProjectComparisonType
from app.modules.decisions.comparisons.service import COMPARISON_CODE_PREFIX
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.services.perf_dataset import textgen
from app.services.perf_dataset.context import PerfProjectContext
from app.services.perf_dataset.records import (
    RecordBatch,
    add_record_comments,
    add_tags,
    created_at,
    link_to_earlier,
    pick_weighted,
    project_type_ids,
)

_STATUS_MIX = (
    (ComparisonStatus.DRAFT, 0.15), (ComparisonStatus.IN_PROGRESS, 0.25), (ComparisonStatus.CONCLUDED, 0.3),
    (ComparisonStatus.APPROVED, 0.2), (ComparisonStatus.WITHDRAWN, 0.05), (ComparisonStatus.ABANDONED, 0.05),
)


def generate_comparisons(ctx: PerfProjectContext) -> dict[str, int]:
    """Writes the project's options comparisons.

    Args:
        ctx: The project's context.

    Returns:
        Rows written by table name.
    """
    rng = ctx.rng
    count = ctx.spec.ratios.count_for(COMPARISON_ARTEFACT_TYPE, len(ctx.shared.get("requirement", [])))
    if count == 0:
        return {}
    type_ids = project_type_ids(ctx, ProjectComparisonType, ComparisonTypeDefinition)
    if not type_ids:
        return {}
    start = dict(ctx.counts)
    batch = RecordBatch.start(ctx, COMPARISON_ARTEFACT_TYPE, COMPARISON_CODE_PREFIX, OptionsComparison)
    for _ in range(count):
        creator, created = rng.choice(ctx.user_ids), created_at(rng)
        status = pick_weighted(rng, _STATUS_MIX)
        concluded = status in (ComparisonStatus.CONCLUDED, ComparisonStatus.APPROVED, ComparisonStatus.WITHDRAWN)
        approved = status is ComparisonStatus.APPROVED
        concluder, approver = rng.choice(ctx.user_ids), rng.choice(ctx.user_ids)
        moderator = rng.choice(ctx.user_ids) if rng.random() < 0.3 else None
        title = textgen.title(rng)
        record_id = batch.add(
            {
                "title": title, "question": textgen.paragraphs(rng, empty_chance=0.1, short_max=3),
                "comparison_type_id": rng.choice(type_ids), "status": status,
                "owner_type": "user", "owner_id": rng.choice(ctx.user_ids),
                "moderator_type": "user" if moderator else None, "moderator_id": moderator,
                "due_date": (created + timedelta(days=rng.randint(10, 120))).date() if rng.random() < 0.6 else None,
                "summary": textgen.paragraphs(rng, empty_chance=0.1, short_max=3) if concluded else None,
                "recommendation": textgen.sentences(rng, 2) if concluded else None,
                "concluded_at": created + timedelta(days=5) if concluded else None,
                "concluded_by_id": concluder if concluded else None,
                "approved_at": created + timedelta(days=7) if approved else None,
                "approved_by_id": approver if approved else None,
            },
            creator=creator, at=created, title=title,
        )
        if concluded:
            batch.audit_event(record_id, "concluded", concluder, created + timedelta(days=5))
        if approved:
            batch.audit_event(record_id, "approved", approver, created + timedelta(days=7))
    batch.write()
    add_record_comments(ctx, batch)
    add_tags(ctx, batch)
    link_to_earlier(ctx, batch, [("requirement", 0.5), ("decision", 0.5), ("risk", 0.2)])
    return {table: ctx.counts.get(table, 0) - start.get(table, 0) for table in ctx.counts}
