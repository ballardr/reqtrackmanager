"""
Module: schemas.report_run

The API form of a file prepared in the background (`models.generated_report`): a report, a report pack, a project or
organisation export, or a kind a module registers.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.generated_report import GeneratedReport
from app.services.job_kinds import job_kind


class ReportRunOut(BaseModel):
    """One of the caller's background runs."""

    id: UUID
    kind: str = Field(description="The kind of job: report, report_pack, project_export, organization_export or a module's own kind.")
    noun: str = Field(description="What the file is called in a message: report, export.")
    organization_id: UUID
    project_id: UUID | None
    scope: str
    layout_name: str = Field(description="The report's name, or the name of the project or organisation exported.")
    layout_version: int | None
    format: str
    status: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    expires_at: datetime | None
    output_filename: str | None
    output_size: int | None
    error: str | None

    @classmethod
    def of(cls, row: GeneratedReport) -> ReportRunOut:
        """The API form of a run row."""
        kind = job_kind(row.kind)
        return cls(
            id=row.id, kind=row.kind, noun=kind.noun if kind else "file", organization_id=row.organization_id,
            project_id=row.project_id, scope=row.scope, layout_name=row.layout_name, layout_version=row.layout_version,
            format=row.format, status=row.status, created_at=row.created_at, started_at=row.started_at,
            finished_at=row.finished_at, expires_at=row.expires_at, output_filename=row.output_filename,
            output_size=row.output_size, error=row.error,
        )


class ExportRequestOut(BaseModel):
    """How a requested export is delivered."""

    run: ReportRunOut | None = Field(
        description="The job preparing a large export: the caller is notified when it is ready. Empty for an export small enough "
        "to download at once from `download_path`."
    )
    download_path: str = Field(description="The address that answers with the file.")
