"""Decision Management: options comparisons

Revision ID: 0261
Revises: 0260
Create Date: 2026-12-31

Adds the tables of an options comparison (`modules.decisions.comparisons.models`): the record, its types with their
templates, the organisation's and the project's settings, options, criteria, scores, pairwise judgements, evaluators, the
records and files its parts name, and its concluded versions. Existing Decisions are untouched. Every existing organisation
receives the default comparison types and their templates, because a comparison needs a type and the part is switched on with Decisions. The link
type "Supports" may also run from a comparison and to a Decision, in every organisation whose restrictions are still those it
was created with. Guarded so a database built from the current models passes.
"""

import json
from collections.abc import Sequence

from sqlalchemy import text

from alembic import op

revision: str = "0261"
down_revision: str | None = "0260"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS comparison_type_definitions (
        organization_id UUID NOT NULL,
        name VARCHAR(100) NOT NULL,
        sort_order INTEGER NOT NULL,
        is_active BOOLEAN NOT NULL,
        template JSONB,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_comparison_type_definitions_org_name UNIQUE (organization_id, name),
        FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS project_comparison_types (
        project_id UUID NOT NULL,
        org_type_id UUID,
        name_override VARCHAR(100),
        display_order_override INTEGER,
        is_enabled BOOLEAN NOT NULL,
        template JSONB,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_project_comparison_types_project_org_type UNIQUE (project_id, org_type_id),
        CONSTRAINT ck_project_comparison_types_local_has_name
            CHECK (org_type_id IS NOT NULL OR name_override IS NOT NULL),
        FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE,
        FOREIGN KEY (org_type_id) REFERENCES comparison_type_definitions (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS options_comparisons (
        project_id UUID NOT NULL,
        unique_code VARCHAR(64) NOT NULL,
        title VARCHAR(300) NOT NULL,
        question TEXT,
        comparison_type_id UUID NOT NULL,
        status VARCHAR(20) NOT NULL,
        owner_type VARCHAR(20) NOT NULL,
        owner_id UUID NOT NULL,
        moderator_type VARCHAR(20),
        moderator_id UUID,
        due_date DATE,
        scoring_opened_at TIMESTAMPTZ,
        scoring_opened_by_id UUID,
        scoring_opened_reason VARCHAR(500),
        rescored_after_opening BOOLEAN NOT NULL,
        weights_changed_at TIMESTAMPTZ,
        weights_changed_by_id UUID,
        summary TEXT,
        recommendation TEXT,
        recommendation_reason TEXT,
        concluded_at TIMESTAMPTZ,
        concluded_by_id UUID,
        approved_at TIMESTAMPTZ,
        approved_by_id UUID,
        approval_comment TEXT,
        status_reason TEXT,
        creator_id UUID NOT NULL,
        row_version INTEGER NOT NULL,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        scale_min INTEGER NOT NULL,
        scale_max INTEGER NOT NULL,
        weighting_method VARCHAR(20) NOT NULL,
        scoring_mode VARCHAR(20) NOT NULL,
        spread_threshold NUMERIC(8, 3) NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_options_comparisons_project_code UNIQUE (project_id, unique_code),
        CONSTRAINT ck_owner_principal CHECK (owner_type IN ('user', 'org_group', 'project_group')),
        CONSTRAINT ck_moderator_principal
            CHECK ((moderator_type IS NULL OR moderator_type IN ('user', 'org_group', 'project_group'))
                AND (moderator_type IS NULL) = (moderator_id IS NULL)),
        CONSTRAINT ck_options_comparisons_settings
            CHECK (scale_min >= 0 AND scale_max > scale_min AND spread_threshold >= 0),
        FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE,
        FOREIGN KEY (comparison_type_id) REFERENCES project_comparison_types (id),
        FOREIGN KEY (scoring_opened_by_id) REFERENCES users (id),
        FOREIGN KEY (weights_changed_by_id) REFERENCES users (id),
        FOREIGN KEY (concluded_by_id) REFERENCES users (id),
        FOREIGN KEY (approved_by_id) REFERENCES users (id),
        FOREIGN KEY (creator_id) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_options_comparisons_comparison_type_id ON options_comparisons (comparison_type_id)",
    "CREATE INDEX IF NOT EXISTS ix_options_comparisons_unique_code ON options_comparisons (unique_code)",
    """
    CREATE TABLE IF NOT EXISTS organization_comparison_settings (
        organization_id UUID NOT NULL,
        concluded_counts_as_approved BOOLEAN,
        moderation_by VARCHAR(20),
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_organization_comparison_settings_organization UNIQUE (organization_id),
        FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS project_comparison_settings (
        project_id UUID NOT NULL,
        concluded_counts_as_approved BOOLEAN,
        moderation_by VARCHAR(20),
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_project_comparison_settings_project UNIQUE (project_id),
        FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS comparison_criteria (
        comparison_id UUID NOT NULL,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        label VARCHAR(300) NOT NULL,
        description TEXT,
        criterion_type VARCHAR(20) NOT NULL,
        is_mandatory BOOLEAN NOT NULL,
        minimum_score NUMERIC(8, 3),
        is_weighted BOOLEAN NOT NULL,
        scale_min INTEGER,
        scale_max INTEGER,
        pass_score NUMERIC(8, 3),
        fail_score NUMERIC(8, 3),
        number_scoring JSONB,
        given_by_evaluators BOOLEAN NOT NULL,
        unit VARCHAR(40),
        score_method VARCHAR(20) NOT NULL,
        weight NUMERIC(12, 6) NOT NULL,
        importance_rank INTEGER,
        position INTEGER NOT NULL,
        lowest_meaning VARCHAR(500),
        highest_meaning VARCHAR(500),
        basis VARCHAR(20) NOT NULL,
        recorded_by_id UUID,
        recorded_at TIMESTAMPTZ,
        confirmed_by_id UUID,
        confirmed_at TIMESTAMPTZ,
        importance_rationale TEXT,
        PRIMARY KEY (id),
        CONSTRAINT ck_comparison_criteria_settings CHECK (
            weight >= 0 AND (NOT is_weighted OR criterion_type <> 'text')
            AND (minimum_score IS NOT NULL) = (is_mandatory AND criterion_type = 'scale')
            AND num_nonnulls(scale_min, scale_max) IN (0, 2) AND (scale_min IS NULL OR (scale_min >= 0 AND scale_max > scale_min))
            AND (scale_min IS NULL OR is_weighted OR criterion_type = 'scale')
            AND (number_scoring IS NOT NULL) = (is_weighted AND criterion_type = 'number')
            AND (num_nonnulls(pass_score, fail_score) = 0 OR (is_weighted AND criterion_type = 'pass_fail'))
        ),
        FOREIGN KEY (comparison_id) REFERENCES options_comparisons (id) ON DELETE CASCADE,
        FOREIGN KEY (recorded_by_id) REFERENCES users (id),
        FOREIGN KEY (confirmed_by_id) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_criteria_comparison_id ON comparison_criteria (comparison_id, position)",
    """
    CREATE TABLE IF NOT EXISTS comparison_evaluators (
        comparison_id UUID NOT NULL,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        evaluator_type VARCHAR(20) NOT NULL,
        evaluator_id UUID NOT NULL,
        all_criteria BOOLEAN NOT NULL,
        submitted_at TIMESTAMPTZ,
        submitted_by_id UUID,
        withdrawn_at TIMESTAMPTZ,
        withdrawn_reason VARCHAR(500),
        PRIMARY KEY (id),
        CONSTRAINT uq_comparison_evaluators_principal UNIQUE (comparison_id, evaluator_type, evaluator_id),
        CONSTRAINT ck_evaluator_principal CHECK (evaluator_type IN ('user', 'org_group', 'project_group')),
        FOREIGN KEY (comparison_id) REFERENCES options_comparisons (id) ON DELETE CASCADE,
        FOREIGN KEY (submitted_by_id) REFERENCES users (id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS comparison_options (
        comparison_id UUID NOT NULL,
        label VARCHAR(500) NOT NULL,
        description TEXT,
        position INTEGER NOT NULL,
        supplier VARCHAR(200),
        external_reference VARCHAR(200),
        url VARCHAR(900),
        is_recommended BOOLEAN NOT NULL,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY (comparison_id) REFERENCES options_comparisons (id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_options_comparison_id ON comparison_options (comparison_id, position)",
    """
    CREATE TABLE IF NOT EXISTS comparison_evaluator_criteria (
        evaluator_id UUID NOT NULL,
        criterion_id UUID NOT NULL,
        PRIMARY KEY (evaluator_id, criterion_id),
        FOREIGN KEY (evaluator_id) REFERENCES comparison_evaluators (id) ON DELETE CASCADE,
        FOREIGN KEY (criterion_id) REFERENCES comparison_criteria (id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_evaluator_criteria_criterion_id "
    "ON comparison_evaluator_criteria (criterion_id)",
    """
    CREATE TABLE IF NOT EXISTS comparison_files (
        comparison_id UUID NOT NULL,
        option_id UUID,
        file_id UUID NOT NULL,
        linked_by UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        id UUID NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_comparison_files_file UNIQUE NULLS NOT DISTINCT (comparison_id, option_id, file_id),
        FOREIGN KEY (comparison_id) REFERENCES options_comparisons (id) ON DELETE CASCADE,
        FOREIGN KEY (option_id) REFERENCES comparison_options (id) ON DELETE CASCADE,
        FOREIGN KEY (file_id) REFERENCES file_assets (id) ON DELETE CASCADE,
        FOREIGN KEY (linked_by) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_files_file_id ON comparison_files (file_id)",
    "CREATE INDEX IF NOT EXISTS ix_comparison_files_option_id ON comparison_files (option_id)",
    """
    CREATE TABLE IF NOT EXISTS comparison_option_judgements (
        criterion_id UUID NOT NULL,
        preferred_id UUID NOT NULL,
        other_id UUID NOT NULL,
        evaluator_id UUID,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        strength INTEGER NOT NULL,
        rationale TEXT,
        basis VARCHAR(20) NOT NULL,
        recorded_by_id UUID,
        recorded_at TIMESTAMPTZ,
        confirmed_by_id UUID,
        confirmed_at TIMESTAMPTZ,
        needs_reassessment_since TIMESTAMPTZ,
        PRIMARY KEY (id),
        CONSTRAINT ck_comparison_option_judgements_pair CHECK (preferred_id <> other_id AND strength BETWEEN 1 AND 9),
        FOREIGN KEY (criterion_id) REFERENCES comparison_criteria (id) ON DELETE CASCADE,
        FOREIGN KEY (preferred_id) REFERENCES comparison_options (id) ON DELETE CASCADE,
        FOREIGN KEY (other_id) REFERENCES comparison_options (id) ON DELETE CASCADE,
        FOREIGN KEY (evaluator_id) REFERENCES comparison_evaluators (id) ON DELETE CASCADE,
        FOREIGN KEY (recorded_by_id) REFERENCES users (id),
        FOREIGN KEY (confirmed_by_id) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_option_judgements_evaluator_id "
    "ON comparison_option_judgements (evaluator_id)",
    "CREATE INDEX IF NOT EXISTS ix_comparison_option_judgements_other_id ON comparison_option_judgements (other_id)",
    "CREATE INDEX IF NOT EXISTS ix_comparison_option_judgements_preferred_id "
    "ON comparison_option_judgements (preferred_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_comparison_option_judgements_pair "
    "ON comparison_option_judgements (criterion_id, evaluator_id, least(preferred_id, other_id), greatest(preferred_id, other_id)) "
    "NULLS NOT DISTINCT",
    """
    CREATE TABLE IF NOT EXISTS comparison_scores (
        option_id UUID NOT NULL,
        criterion_id UUID NOT NULL,
        evaluator_id UUID,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        score NUMERIC(8, 3),
        result VARCHAR(20),
        text_value TEXT,
        number_value NUMERIC(18, 6),
        rationale TEXT,
        needs_reassessment_since TIMESTAMPTZ,
        basis VARCHAR(20) NOT NULL,
        recorded_by_id UUID,
        recorded_at TIMESTAMPTZ,
        confirmed_by_id UUID,
        confirmed_at TIMESTAMPTZ,
        PRIMARY KEY (id),
        CONSTRAINT uq_comparison_scores_cell UNIQUE NULLS NOT DISTINCT (option_id, criterion_id, evaluator_id),
        CONSTRAINT ck_comparison_scores_one_value CHECK (num_nonnulls(score, result, text_value, number_value) <= 1),
        FOREIGN KEY (option_id) REFERENCES comparison_options (id) ON DELETE CASCADE,
        FOREIGN KEY (criterion_id) REFERENCES comparison_criteria (id) ON DELETE CASCADE,
        FOREIGN KEY (evaluator_id) REFERENCES comparison_evaluators (id) ON DELETE CASCADE,
        FOREIGN KEY (recorded_by_id) REFERENCES users (id),
        FOREIGN KEY (confirmed_by_id) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_scores_criterion_id ON comparison_scores (criterion_id)",
    "CREATE INDEX IF NOT EXISTS ix_comparison_scores_evaluator_id ON comparison_scores (evaluator_id)",
    """
    CREATE TABLE IF NOT EXISTS comparison_weight_judgements (
        preferred_id UUID NOT NULL,
        other_id UUID NOT NULL,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        strength INTEGER NOT NULL,
        rationale TEXT,
        basis VARCHAR(20) NOT NULL,
        recorded_by_id UUID,
        recorded_at TIMESTAMPTZ,
        confirmed_by_id UUID,
        confirmed_at TIMESTAMPTZ,
        PRIMARY KEY (id),
        CONSTRAINT ck_comparison_weight_judgements_pair CHECK (preferred_id <> other_id AND strength BETWEEN 1 AND 9),
        FOREIGN KEY (preferred_id) REFERENCES comparison_criteria (id) ON DELETE CASCADE,
        FOREIGN KEY (other_id) REFERENCES comparison_criteria (id) ON DELETE CASCADE,
        FOREIGN KEY (recorded_by_id) REFERENCES users (id),
        FOREIGN KEY (confirmed_by_id) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_weight_judgements_other_id ON comparison_weight_judgements (other_id)",
    "CREATE INDEX IF NOT EXISTS ix_comparison_weight_judgements_preferred_id "
    "ON comparison_weight_judgements (preferred_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_comparison_weight_judgements_pair "
    "ON comparison_weight_judgements (least(preferred_id, other_id), greatest(preferred_id, other_id))",
    """
    CREATE TABLE IF NOT EXISTS comparison_references (
        option_id UUID,
        criterion_id UUID,
        score_id UUID,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        record_type VARCHAR(40) NOT NULL,
        record_id UUID,
        label VARCHAR(500) NOT NULL,
        link_id UUID,
        own_code VARCHAR(100),
        PRIMARY KEY (id),
        CONSTRAINT ck_comparison_references_one_owner CHECK (num_nonnulls(option_id, criterion_id, score_id) = 1),
        CONSTRAINT uq_comparison_references_option UNIQUE (option_id),
        CONSTRAINT uq_comparison_references_criterion_record UNIQUE (criterion_id, record_type, record_id),
        CONSTRAINT uq_comparison_references_score_record UNIQUE (score_id, record_type, record_id),
        FOREIGN KEY (option_id) REFERENCES comparison_options (id) ON DELETE CASCADE,
        FOREIGN KEY (criterion_id) REFERENCES comparison_criteria (id) ON DELETE CASCADE,
        FOREIGN KEY (score_id) REFERENCES comparison_scores (id) ON DELETE CASCADE,
        FOREIGN KEY (link_id) REFERENCES artefact_links (id) ON DELETE SET NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_references_link_id ON comparison_references (link_id)",
    "CREATE INDEX IF NOT EXISTS ix_comparison_references_record ON comparison_references (record_type, record_id)",
    """
    CREATE TABLE IF NOT EXISTS comparison_versions (
        comparison_id UUID NOT NULL,
        version_number INTEGER NOT NULL,
        content JSONB NOT NULL,
        concluded_at TIMESTAMPTZ NOT NULL,
        concluded_by_id UUID,
        approved_at TIMESTAMPTZ,
        approved_by_id UUID,
        approval_comment TEXT,
        is_self_approved BOOLEAN NOT NULL,
        ended_as VARCHAR(20),
        ended_at TIMESTAMPTZ,
        ended_by_id UUID,
        ended_reason TEXT,
        named_record_ids UUID[] NOT NULL,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_comparison_versions_number UNIQUE (comparison_id, version_number),
        CONSTRAINT ck_comparison_versions_end CHECK ((ended_as IS NULL) = (ended_at IS NULL)),
        FOREIGN KEY (comparison_id) REFERENCES options_comparisons (id) ON DELETE CASCADE,
        FOREIGN KEY (concluded_by_id) REFERENCES users (id),
        FOREIGN KEY (approved_by_id) REFERENCES users (id),
        FOREIGN KEY (ended_by_id) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_versions_named_record_ids ON comparison_versions USING gin (named_record_ids)",
    """
    CREATE TABLE IF NOT EXISTS comparison_version_options (
        version_id UUID NOT NULL,
        option_id UUID NOT NULL,
        label VARCHAR(500) NOT NULL,
        position INTEGER NOT NULL,
        place INTEGER NOT NULL,
        is_recommended BOOLEAN NOT NULL,
        content JSONB NOT NULL,
        named_record_ids UUID[] NOT NULL,
        id UUID NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY (version_id) REFERENCES comparison_versions (id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_comparison_version_options_version_id ON comparison_version_options (version_id, position)",
)

#: The new tables, each after those it refers to.
_TABLES = (
    "comparison_type_definitions",
    "project_comparison_types",
    "options_comparisons",
    "organization_comparison_settings",
    "project_comparison_settings",
    "comparison_criteria",
    "comparison_evaluators",
    "comparison_options",
    "comparison_evaluator_criteria",
    "comparison_files",
    "comparison_option_judgements",
    "comparison_scores",
    "comparison_weight_judgements",
    "comparison_references",
    "comparison_versions",
    "comparison_version_options",
)


def _criterion(label: str, description: str, lowest: str | None = None, highest: str | None = None, *, must_pass: bool = False) -> dict:
    """A template's criterion as the column stores it: scored on the scale, with a weight still to be given, or with `must_pass` a
    mandatory Pass or Fail."""
    return {
        "label": label, "description": description, "criterion_type": "pass_fail" if must_pass else "scale", "is_mandatory": must_pass,
        "minimum_score": None, "is_weighted": not must_pass, "scale_min": None, "scale_max": None, "pass_score": None, "fail_score": None,
        "number_scoring": None, "given_by_evaluators": False, "unit": None, "score_method": "scale",
        "weight": None, "importance_rank": None, "lowest_meaning": lowest, "highest_meaning": highest,
    }


def _template(criteria: list[dict], scoring_mode: str = "agreed") -> dict:
    """A template as the column stores it: the default scale and threshold, and direct weights."""
    return {
        "scale_min": 1, "scale_max": 5, "weighting_method": "direct", "scoring_mode": scoring_mode, "spread_threshold": "2",
        "criteria": criteria,
    }


#: The comparison types every organisation starts with, in order, and what each copies into a new comparison.
_DEFAULT_TYPES: dict[str, dict] = {
    "Solution selection": {
        "criteria": [
            _criterion(
                "Fit with the need",
                "How completely the option solves the problem stated in the question.",
                "Solves little of it", "Solves all of it",
            ),
            _criterion(
                "Total cost",
                "The cost to introduce and to operate the option over its expected life.",
                "Highest cost", "Lowest cost",
            ),
        ],
    },
    "Architecture": {
        "criteria": [
            _criterion(
                "Quality attributes",
                "How well the option meets the performance, availability and security that are required.",
                "Meets few of them", "Meets all of them",
            ),
            _criterion(
                "Ease of change",
                "How easily the option can be maintained and extended.",
                "Costly to change", "Simple to change",
            ),
        ],
    },
    "Product selection": {
        "criteria": [
            _criterion(
                "Functional fit",
                "How much of the required functionality the product provides without modification.",
                "Little of it", "All of it",
            ),
            _criterion(
                "Total cost of ownership",
                "Licences, introduction, operation and support over the expected period of use.",
                "Highest cost", "Lowest cost",
            ),
        ],
    },
    "Tender evaluation": {
        "scoring_mode": "independent",
        "criteria": [
            _criterion(
                "Compliance with the mandatory conditions",
                "Whether the tender meets every condition stated as mandatory in the request for tender.",
                must_pass=True,
            ),
            _criterion(
                "Value for money",
                "The quality of what is offered in relation to its price.",
                "Poor value", "Excellent value",
            ),
        ],
    },
    "Prioritisation": {
        "criteria": [
            _criterion(
                "Benefit",
                "The improvement that is expected once the item is delivered.",
                "Little benefit", "Greatest benefit",
            ),
            _criterion(
                "Effort",
                "The work needed to deliver the item.",
                "Most effort", "Least effort",
            ),
        ],
    },
}
_TYPE_KIND = "comparison_type"

#: The restrictions "Supports" is created with, without and with options comparisons: `(source types, target types)`.
_SUPPORTS_BEFORE = (["decision", "guiding_principle"], ["strategy"])
_SUPPORTS_AFTER = ([*_SUPPORTS_BEFORE[0], "options_comparison"], [*_SUPPORTS_BEFORE[1], "decision"])


def _restrict_supports(held: tuple[list[str], list[str]], wanted: tuple[list[str], list[str]]) -> None:
    """Changes the restrictions of every organisation's "Supports" from `held` to `wanted`. One an administrator has changed is
    left as it is; the order of the names does not matter."""
    op.get_bind().execute(
        text(
            "UPDATE requirement_link_type_definitions "
            "SET allowed_source_types = CAST(:new_sources AS jsonb), allowed_target_types = CAST(:new_targets AS jsonb) "
            "WHERE project_id IS NULL AND forward_name = 'Supports' "
            "AND allowed_source_types @> CAST(:sources AS jsonb) AND allowed_source_types <@ CAST(:sources AS jsonb) "
            "AND allowed_target_types @> CAST(:targets AS jsonb) AND allowed_target_types <@ CAST(:targets AS jsonb)"
        ),
        {
            "sources": json.dumps(held[0]), "targets": json.dumps(held[1]),
            "new_sources": json.dumps(wanted[0]), "new_targets": json.dumps(wanted[1]),
        },
    )


def upgrade() -> None:
    """Creates the tables and gives every organisation the default comparison types."""
    for statement in _STATEMENTS:
        op.execute(statement)
    for order, (name, content) in enumerate(_DEFAULT_TYPES.items()):
        op.get_bind().execute(
            text(
                "INSERT INTO comparison_type_definitions "
                "(id, organization_id, name, sort_order, is_active, template, created_at, updated_at) "
                "SELECT gen_random_uuid(), id, :name, :order, true, CAST(:template AS jsonb), now(), now() FROM organizations "
                "ON CONFLICT DO NOTHING"
            ),
            {"name": name, "order": order, "template": json.dumps(_template(**content))},
        )
    _restrict_supports(_SUPPORTS_BEFORE, _SUPPORTS_AFTER)


def downgrade() -> None:
    """Removes the tables, everything stored in them and the types projects hid, and restores the restrictions of "Supports"."""
    _restrict_supports(_SUPPORTS_AFTER, _SUPPORTS_BEFORE)
    op.get_bind().execute(
        text("DELETE FROM project_definition_suppressions WHERE definition_kind = :kind"), {"kind": _TYPE_KIND},
    )
    for table in reversed(_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
