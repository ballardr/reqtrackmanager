"""
Tests for the options comparison tables: what the database itself refuses, what a deleted part takes with it, and the
sealed-score condition over stored rows. Rows are inserted directly, because no endpoint writes them.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.assessment import CriterionKind, MandatoryResult, ValueBasis, WeightingMethod
from app.models.user import User
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonEvaluatorCriterion,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonReference,
    ComparisonScore,
    ComparisonTemplateCriterion,
    ComparisonTypeDefinition,
    ComparisonTypeTemplate,
    ComparisonWeightJudgement,
    OptionsComparison,
    ProjectComparisonType,
)
from app.services.assessment import readable_scores
from tests.conftest import create_project


class Matrix:
    """A stored comparison with two options, two criteria and two evaluators."""

    def __init__(self, db: Session, project_id: str):
        self.db = db
        self.user_id = db.scalars(select(User.id).where(User.email == "admin@example.com")).one()
        self.project_type = self.add(ProjectComparisonType(project_id=uuid.UUID(project_id), name_override="Own type"))
        self.comparison = self.add(OptionsComparison(
            project_id=uuid.UUID(project_id), unique_code="MCA-001", title="Which one", comparison_type_id=self.project_type.id,
            owner_type="user", owner_id=self.user_id, creator_id=self.user_id,
        ))
        self.first, self.second = (self.add(ComparisonOption(comparison_id=self.comparison.id, label=label)) for label in ("A", "B"))
        self.cost, self.fit = (
            self.add(ComparisonCriterion(comparison_id=self.comparison.id, label=label)) for label in ("Cost", "Fit")
        )
        self.mine, self.theirs = (
            self.add(ComparisonEvaluator(comparison_id=self.comparison.id, evaluator_type="user", evaluator_id=uuid.uuid4()))
            for _ in range(2)
        )

    def add(self, row):
        self.db.add(row)
        self.db.flush()
        return row

    def refused(self, row) -> str:
        """Adds `row`, expects the database to refuse it and returns the name of the constraint."""
        with pytest.raises(IntegrityError) as refusal, self.db.begin_nested():
            self.db.add(row)
            self.db.flush()
        return str(refusal.value.orig)

    def score(self, evaluator=None, option=None, criterion=None, **values) -> ComparisonScore:
        return ComparisonScore(
            option_id=(option or self.first).id, criterion_id=(criterion or self.cost).id,
            evaluator_id=evaluator.id if evaluator else None, **values,
        )

    def count(self, model) -> int:
        return self.db.scalar(select(func.count()).select_from(model)) or 0


@pytest.fixture
def matrix(client, admin_token, org_id) -> Iterator[Matrix]:
    project = create_project(client, admin_token, org_id, "Comparison Tables")
    db = SessionLocal()
    try:
        yield Matrix(db, project["id"])
    finally:
        db.rollback()
        db.close()


def test_a_new_comparison_has_the_stated_defaults(matrix):
    matrix.db.refresh(matrix.comparison)
    row = matrix.comparison
    assert (row.status, row.scale_min, row.scale_max, row.weighting_method) == (ComparisonStatus.DRAFT, 1, 5, WeightingMethod.DIRECT)
    assert row.spread_threshold == Decimal(2) and row.scoring_opened_at is None and not row.rescored_after_opening
    assert (matrix.cost.kind, matrix.cost.weight, matrix.cost.basis) == (CriterionKind.WEIGHTED, Decimal(1), ValueBasis.ENTERED)


def test_a_cell_has_one_agreed_score_and_one_of_each_evaluator(matrix):
    matrix.add(matrix.score(score=Decimal(3)))
    matrix.add(matrix.score(matrix.mine, score=Decimal(3)))
    matrix.add(matrix.score(matrix.theirs, score=Decimal(4)))
    assert "uq_comparison_scores_cell" in matrix.refused(matrix.score(score=Decimal(4)))
    assert "uq_comparison_scores_cell" in matrix.refused(matrix.score(matrix.mine, score=Decimal(4)))


def test_a_score_is_a_number_or_a_result(matrix):
    assert "ck_comparison_scores_one_value" in matrix.refused(matrix.score(score=Decimal(3), result=MandatoryResult.PASS))


def test_a_pair_is_judged_once_whichever_item_is_preferred(matrix):
    matrix.add(ComparisonWeightJudgement(preferred_id=matrix.cost.id, other_id=matrix.fit.id, strength=3))
    assert "uq_comparison_weight_judgements_pair" in matrix.refused(
        ComparisonWeightJudgement(preferred_id=matrix.fit.id, other_id=matrix.cost.id, strength=1))
    pair = {"criterion_id": matrix.cost.id, "strength": 3}
    matrix.add(ComparisonOptionJudgement(preferred_id=matrix.first.id, other_id=matrix.second.id, **pair))
    matrix.add(ComparisonOptionJudgement(preferred_id=matrix.first.id, other_id=matrix.second.id, evaluator_id=matrix.mine.id, **pair))
    assert "uq_comparison_option_judgements_pair" in matrix.refused(
        ComparisonOptionJudgement(preferred_id=matrix.second.id, other_id=matrix.first.id, **pair))


@pytest.mark.parametrize("strength", [0, 10])
def test_a_judgement_outside_the_nine_point_scale_or_of_one_item_is_refused(matrix, strength):
    constraint = "ck_comparison_weight_judgements_pair"
    assert constraint in matrix.refused(
        ComparisonWeightJudgement(preferred_id=matrix.cost.id, other_id=matrix.fit.id, strength=strength))
    assert constraint in matrix.refused(ComparisonWeightJudgement(preferred_id=matrix.cost.id, other_id=matrix.cost.id, strength=1))


def test_settings_and_weights_outside_their_range_are_refused(matrix):
    assert "ck_comparison_criteria_weight" in matrix.refused(
        ComparisonCriterion(comparison_id=matrix.comparison.id, label="Negative", weight=Decimal(-1)))
    organisation_type = {"project_type_id": matrix.project_type.id}
    assert "ck_comparison_type_templates_settings" in matrix.refused(ComparisonTypeTemplate(scale_min=5, scale_max=5, **organisation_type))


def test_a_template_belongs_to_one_type_and_a_type_has_one(matrix, org_id):
    organisation_type = matrix.add(ComparisonTypeDefinition(organization_id=uuid.UUID(org_id), name="Site selection"))
    assert "ck_comparison_type_templates_one_owner" in matrix.refused(ComparisonTypeTemplate())
    assert "ck_comparison_type_templates_one_owner" in matrix.refused(
        ComparisonTypeTemplate(org_type_id=organisation_type.id, project_type_id=matrix.project_type.id))
    template = matrix.add(ComparisonTypeTemplate(org_type_id=organisation_type.id))
    assert "uq_comparison_type_templates_org_type" in matrix.refused(ComparisonTypeTemplate(org_type_id=organisation_type.id))
    matrix.add(ComparisonTemplateCriterion(template_id=template.id, label="Cost"))
    matrix.db.delete(organisation_type)
    matrix.db.flush()
    assert matrix.count(ComparisonTypeTemplate) == matrix.count(ComparisonTemplateCriterion) == 0


def test_a_reference_belongs_to_one_part(matrix):
    record = {"record_type": "requirement", "record_id": uuid.uuid4(), "label": "REQ-001 Fast"}
    matrix.add(ComparisonReference(option_id=matrix.first.id, **record))
    matrix.add(ComparisonReference(criterion_id=matrix.cost.id, **record))
    assert "ck_comparison_references_one_owner" in matrix.refused(ComparisonReference(**record))
    assert "ck_comparison_references_one_owner" in matrix.refused(
        ComparisonReference(option_id=matrix.second.id, criterion_id=matrix.fit.id, **record))
    assert "uq_comparison_references_option" in matrix.refused(
        ComparisonReference(option_id=matrix.first.id, **{**record, "record_id": uuid.uuid4()}))
    assert "uq_comparison_references_criterion_record" in matrix.refused(ComparisonReference(criterion_id=matrix.cost.id, **record))


def test_deleting_a_part_takes_what_depends_on_it(matrix):
    score = matrix.add(matrix.score(matrix.mine, score=Decimal(3)))
    matrix.add(ComparisonReference(score_id=score.id, record_type="requirement", record_id=uuid.uuid4(), label="REQ-001"))
    matrix.add(ComparisonEvaluatorCriterion(evaluator_id=matrix.mine.id, criterion_id=matrix.cost.id))
    matrix.add(ComparisonWeightJudgement(preferred_id=matrix.cost.id, other_id=matrix.fit.id, strength=3))
    matrix.db.delete(matrix.cost)
    matrix.db.flush()
    for model in (ComparisonScore, ComparisonReference, ComparisonEvaluatorCriterion, ComparisonWeightJudgement):
        assert matrix.count(model) == 0, model.__name__
    matrix.db.delete(matrix.comparison)
    matrix.db.flush()
    for part in (ComparisonOption, ComparisonCriterion, ComparisonEvaluator):
        assert matrix.count(part) == 0, part.__name__


def test_a_read_returns_what_the_stage_and_the_reader_allow(matrix):
    agreed = matrix.add(matrix.score(score=Decimal(3), recorded_at=datetime.now(UTC)))
    mine = matrix.add(matrix.score(matrix.mine, score=Decimal(2)))
    theirs = matrix.add(matrix.score(matrix.theirs, score=Decimal(5)))

    def read(*, sealed: bool, own: list[uuid.UUID], others: bool = True) -> set[uuid.UUID]:
        condition = readable_scores(ComparisonScore.evaluator_id, sealed=sealed, own_evaluator_ids=own, reads_others=others)
        return set(matrix.db.scalars(select(ComparisonScore.id).where(condition)))  # query-order-ok: compared as a set

    assert read(sealed=True, own=[matrix.mine.id]) == {mine.id}
    assert read(sealed=True, own=[]) == set()
    assert read(sealed=False, own=[]) == {agreed.id, mine.id, theirs.id}
    assert read(sealed=False, own=[matrix.mine.id], others=False) == {agreed.id, mine.id}
    assert read(sealed=False, own=[], others=False) == {agreed.id}
