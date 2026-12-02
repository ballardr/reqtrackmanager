"""
Module: schemas.setup_file

Request and response shapes of the module setup-file routes (`routers.setup_files`).

Responsibilities:
- Validate an uploaded setup file as untrusted input: its format name, version, the number of sections, the length of their
  keys and the size of the whole document, so a hostile or oversized file is refused before any section reads it.
- Describe the import request (`SetupImportIn`, with the person's section choices and the merge or replace choice), the apply
  request (the preview's fingerprint) and the plan returned (`SetupPlanOut`).

Design decisions:
- A section's data is carried as an opaque value: each section validates its own shape, so this file names no section.
- An apply carries the fingerprint of the preview it follows; the route refuses it when the data has moved on.

Dependencies: `services.setup_files` (version constant).
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.services.setup_files import VERSION

MAX_SECTIONS = 60
MAX_FILE_CHARACTERS = 8_000_000
MAX_OPTIONS_CHARACTERS = 200_000
_KEY_MAX_LENGTH = 120


class SetupFileSource(BaseModel):
    """Where a file was exported from.

    Attributes:
        level: `organisation` or `project`.
        project_code: The exporting project's code at project level.
    """

    level: Literal["organisation", "project"]
    project_code: str | None = Field(default=None, max_length=64)


class SetupFile(BaseModel):
    """A module setup file.

    Attributes:
        format: The format name, checked against the module's.
        version: The format version.
        module: The module key the file is for.
        source: Where it was exported from.
        sections: Each section's data by file key (`<owner>:<key>`).
        omitted: Sections the exporter could not carry, with the reason (information only).
    """

    format: str = Field(max_length=80)
    version: int
    module: str = Field(max_length=80)
    source: SetupFileSource
    sections: dict[str, Any] = Field(default_factory=dict)
    omitted: dict[str, str] = Field(default_factory=dict)

    @field_validator("sections")
    @classmethod
    def _bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Refuses too many sections or a section key that is not a short name."""
        if len(value) > MAX_SECTIONS:
            raise ValueError(f"A setup file holds at most {MAX_SECTIONS} sections.")
        if any(not key or len(key) > _KEY_MAX_LENGTH for key in value):
            raise ValueError(f"A section key needs between 1 and {_KEY_MAX_LENGTH} characters.")
        return value

    @model_validator(mode="after")
    def _supported(self) -> SetupFile:
        """Refuses a file of another version or that is too large."""
        if self.version != VERSION:
            raise ValueError(f"Setup file version {self.version} is not supported; this version reads version {VERSION}.")
        if len(json.dumps(self.model_dump(), default=str)) > MAX_FILE_CHARACTERS:
            raise ValueError("The setup file is too large.")
        return self


class SetupImportIn(BaseModel):
    """A request to preview an import.

    Attributes:
        file: The setup file.
        include: Per file key, whether to import the section; a section with no entry is imported.
        replace: Whether the import also removes what the file lacks from the sections it imports.
        options: A section's own choices by file key (the policy section's per-profile destinations).
    """

    file: SetupFile
    include: dict[str, bool] = Field(default_factory=dict)
    replace: bool = False
    options: dict[str, Any] = Field(default_factory=dict)

    @field_validator("options")
    @classmethod
    def _small(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Refuses an oversized options document."""
        if len(json.dumps(value, default=str)) > MAX_OPTIONS_CHARACTERS:
            raise ValueError("The import options are too large.")
        return value


class SetupApplyIn(SetupImportIn):
    """A request to apply an import.

    Attributes:
        preview_digest: The `digest` of the preview the person saw.
    """

    preview_digest: str = Field(min_length=64, max_length=64)


class SetupRowOut(BaseModel):
    """One row of a section (`seams.SetupRowChange`)."""

    key: str
    label: str
    state: str
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    reason: str | None = None


class SetupSectionPlanOut(BaseModel):
    """What the file does to one section (`setup_files.SectionPlan`)."""

    key: str
    name: str
    description: str
    state: str
    reason: str | None = None
    rows: list[SetupRowOut]
    warnings: list[str]
    detail: dict[str, Any] | None = None


class SetupPlanOut(BaseModel):
    """The preview or result of an import.

    Attributes:
        replace: Whether the import removes what the file lacks.
        sections: One entry per section the file carries, in write order.
        warnings: File-level notes.
        counts: Sections and rows by state.
        digest: Fingerprint of the plan; an apply must carry the one it was previewed with.
        can_apply: Whether applying would write anything.
    """

    replace: bool
    sections: list[SetupSectionPlanOut]
    warnings: list[str]
    counts: dict[str, int]
    digest: str
    can_apply: bool


class SetupSectionOut(BaseModel):
    """A section a module's file can carry at a level, for the export dialog.

    Attributes:
        key: The key in the file.
        name: Display name.
        description: What it carries.
        available: Whether the person may export it (and import it back).
        reason: Why not, when unavailable.
    """

    key: str
    name: str
    description: str
    available: bool
    reason: str | None = None
