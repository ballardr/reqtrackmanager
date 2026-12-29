"""
Module: modules.traceability.matrix_schemas

Request and response models of the traceability matrix and coverage API: a definition as it crosses the wire, a saved
matrix with where it came from, a generated matrix (chain table or grid) and the coverage report.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.traceability.enums import CrossProjectCounting, RuleLevel
from app.modules.traceability.matrix_definition import MAX_LABEL
from app.modules.traceability.models import MATRIX_DESCRIPTION_MAX_LENGTH, MATRIX_NAME_MAX_LENGTH
from app.modules.traceability.rule_schemas import (
    RuleFieldOptionOut,
    RuleLinkTypeOptionOut,
    RuleLinkTypesModel,
    RuleNodeModel,
    RuleTargetModel,
    RuleTypeOptionOut,
)
from app.modules.traceability.rule_tree import LinkProject

MatrixLayout = Literal["chain", "grid"]


class MatrixRowsModel(BaseModel):
    """The records of the first column: a record type, optionally a sub-type of it and a rule's scope tree."""

    artefact_type: str
    subtype: str | None = None
    applies_when: RuleNodeModel | None = None


class MatrixLevelModel(BaseModel):
    """One further column: the record types it holds and the links that reach them from the column before it.
    `either` follows links in both directions."""

    targets: list[RuleTargetModel]
    link_types: RuleLinkTypesModel = Field(default_factory=RuleLinkTypesModel)
    direction: Literal["outgoing", "incoming", "either"] = "either"
    label: str = Field(default="", max_length=MAX_LABEL)
    projects: list[LinkProject] | None = None


class MatrixDefinitionModel(BaseModel):
    """A matrix definition: the first column and one to five further ones."""

    rows: MatrixRowsModel
    levels: list[MatrixLevelModel]

    def document(self) -> dict[str, Any]:
        """The definition as the plain document `matrix_definition` parses."""
        return self.model_dump(mode="json", exclude_none=True)


class MatrixCreate(BaseModel):
    """A matrix to save."""

    name: str = Field(max_length=MATRIX_NAME_MAX_LENGTH)
    description: str = Field(default="", max_length=MATRIX_DESCRIPTION_MAX_LENGTH)
    definition: MatrixDefinitionModel


class MatrixUpdate(BaseModel):
    """Changes to a saved matrix: a field left out is kept."""

    name: str | None = Field(default=None, max_length=MATRIX_NAME_MAX_LENGTH)
    description: str | None = Field(default=None, max_length=MATRIX_DESCRIPTION_MAX_LENGTH)
    sort_order: int | None = None
    definition: MatrixDefinitionModel | None = None


class MatrixOut(BaseModel):
    """A saved matrix. `definition` is the canonical document; `problems` says why one that no longer matches what exists
    is not generated."""

    id: UUID
    name: str
    description: str
    definition: dict[str, Any]
    sort_order: int
    problems: list[str]
    created_at: datetime
    updated_at: datetime


class EffectiveMatrixOut(BaseModel):
    """A matrix in effect for a project.

    Attributes:
        source: `built_in`, `profile`, `project` (its own) or `parent_project`.
        source_name: The profile or ancestor project name, else null.
        can_edit: The project owns it and the caller may change it.
        can_hide: It is the built-in one or an optional profile's and the caller may hide it.
        grid_available: It has one further column, so it can be shown as a grid.
        in_effect: False for a matrix of the project's own that takes no effect because the organisation does not allow
            the project to define its own; it can only be deleted.
    """

    id: UUID
    name: str
    description: str
    definition: dict[str, Any]
    sort_order: int
    problems: list[str]
    source: Literal["built_in", "profile", "project", "parent_project"]
    source_name: str | None
    enforced: bool
    hidden: bool
    can_edit: bool
    can_hide: bool
    grid_available: bool
    in_effect: bool = True


class ProjectMatricesOut(BaseModel):
    """The matrices in effect for a project, hidden ones included and flagged."""

    can_manage: bool
    matrices: list[EffectiveMatrixOut]


class MatrixRestoreSet(BaseModel):
    """The hidden matrices to show again; null restores every one."""

    matrix_ids: list[UUID] | None = None


class MatrixOptionsOut(BaseModel):
    """What the matrix editor may offer."""

    types: list[RuleTypeOptionOut]
    fields: list[RuleFieldOptionOut]
    link_types: list[RuleLinkTypeOptionOut]
    directions: list[Literal["outgoing", "incoming", "either"]]
    max_levels: int


class MatrixColumnOut(BaseModel):
    """One column of a generated chain table."""

    label: str
    artefact_types: list[str]


class MatrixRecordOut(BaseModel):
    """A record as a matrix shows it: `code` (its name for a type with no code), `title` and status."""

    artefact_type: str
    record_id: UUID
    code: str
    title: str
    status: str | None
    project_id: UUID | None


class ChainCellOut(BaseModel):
    """One cell of a chain row. `record` is null for a gap; `not_shown` counts linked records the caller may not see, so
    such a gap is not a missing link. `inherited`: reached only through carried-over links."""

    record: MatrixRecordOut | None
    inherited: bool
    phrases: list[str]
    not_shown: int


class ChainOut(BaseModel):
    """A page of a matrix as a chain table: one row per path through the columns."""

    layout: Literal["chain"] = "chain"
    columns: list[MatrixColumnOut]
    rows: list[list[ChainCellOut]]
    total_rows: int
    gap_rows: int
    first_column_records: int
    offset: int


class GridCellOut(BaseModel):
    """A linked pair: indexes into the grid's rows and columns."""

    row: int
    column: int
    inherited: bool
    phrases: list[str]


class GridOut(BaseModel):
    """A matrix with one further column as rows against columns.

    Attributes:
        not_shown: Per row index, linked records the caller may not see.
        unreadable_types: Types of the columns the caller may not read.
        truncated: There are more rows or columns than a grid is laid out for.
    """

    layout: Literal["grid"] = "grid"
    columns_label: str
    rows: list[MatrixRecordOut]
    columns: list[MatrixRecordOut]
    cells: list[GridCellOut]
    not_shown: dict[int, int]
    unreadable_types: list[str]
    total_rows: int
    total_columns: int
    offset: int
    truncated: bool


class MatrixViewIn(BaseModel):
    """An ad hoc matrix to generate without saving it."""

    definition: MatrixDefinitionModel


class RuleCoverageOut(BaseModel):
    """How one rule stands over the records it applies to."""

    rule_id: UUID
    name: str
    level: RuleLevel
    in_scope: int
    met: int
    inherited: int
    excepted: int
    unmet: int


class RulesCoverageOut(BaseModel):
    """A record type against the traceability rules. Percentages are of the records a rule applies to, rounded down;
    an excepted record is never part of `percent_complete`."""

    applicable: int
    complete: int
    inherited: int
    excepted: int
    incomplete: int
    percent_complete: int | None
    percent_excepted: int | None
    rules: list[RuleCoverageOut]
    unevaluated: list[str]


class TypeCoverageOut(BaseModel):
    """A record type's coverage; `rules` is null while traceability rules are off."""

    artefact_type: str
    label: str
    total: int
    orphans: int
    percent_linked: int | None
    rules: RulesCoverageOut | None


class ColumnCoverageOut(BaseModel):
    """How many first-column records reach one further column of a matrix."""

    label: str
    reached: int
    inherited: int
    missing: int
    percent_reached: int | None


class MatrixCoverageOut(BaseModel):
    """A matrix's coverage; `columns` is empty when `problems` stops it being generated."""

    matrix_id: UUID
    name: str
    first_column_label: str
    total: int
    columns: list[ColumnCoverageOut]
    problems: list[str]


class CoverageOut(BaseModel):
    """The project's traceability coverage. `cross_project_counting` says whose access counted links into other projects
    (null while cross-project traceability is off). `links_left_out` is true when a link into a parent or child project was
    not counted because the caller may not open the record it leads to."""

    cross_project_counting: CrossProjectCounting | None
    rules_available: bool
    types: list[TypeCoverageOut]
    matrices: list[MatrixCoverageOut]
    links_left_out: bool = False
