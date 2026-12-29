"""
Module: modules.traceability.policy_file_schemas

Request and response shapes of the governance policy file routes.

Responsibilities:
- Validate an uploaded policy file as untrusted input: its format name, version, and the size of every list and of the
  whole document, so a hostile or oversized file is refused before any of it is read.
- Describe the import preview and result (`PlanOut`), the choices a person makes per file profile (`ProfileSelection`),
  whether the import replaces what the file lacks (`PolicyImportIn.replace`), and the export request.

Design decisions:
- Policy rows are carried as opaque mappings: each kind's own importer validates its rows, so this file names no kind.
- An apply carries the fingerprint of the preview it follows; the route refuses it when the data has moved on.

Dependencies: `modules.traceability.policy_file` (format constants), `modules.traceability.models` (limits).
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.traceability.models import (
    EXEMPTION_REASON_MAX_LENGTH,
    PROFILE_DESCRIPTION_MAX_LENGTH,
    PROFILE_NAME_MAX_LENGTH,
    GovernanceProfile,
)
from app.modules.traceability.policy_file import FORMAT, VERSION
from app.schemas.names import name_of

MAX_PROFILES = 200
MAX_REACH_ENTRIES = 5000
MAX_ROWS_IN_FILE = 20000
MAX_FILE_CHARACTERS = 8_000_000
_CODE_MAX_LENGTH = 64


class FileSource(BaseModel):
    """Where a file was exported from.

    Attributes:
        level: `organisation` or `project`.
        project_code: The exporting project's code at project level.
        scope: `own` for the profiles the exporter holds, `in_effect` for every profile whose policy applies to the
            exporting project. An import reads both alike.
    """

    level: Literal["organisation", "project"]
    project_code: str | None = Field(default=None, max_length=_CODE_MAX_LENGTH)
    scope: Literal["own", "in_effect"] = "own"


class FileTarget(BaseModel):
    """A project a file profile reaches, by project code.

    Attributes:
        project_code: The project's code.
        include_children: Whether its nested projects are included.
    """

    project_code: str = Field(min_length=1, max_length=_CODE_MAX_LENGTH)
    include_children: bool = False


class FileExemption(FileTarget):
    """A project exempt from an Enforced file profile.

    Attributes:
        reason: Why it is exempt.
    """

    reason: str = Field(default="", max_length=EXEMPTION_REASON_MAX_LENGTH)


class FileProfile(BaseModel):
    """One profile of a file.

    Attributes:
        name: The profile's name.
        description: A short summary.
        mode: `enforced`, `default` or `opt_in`; checked when the profile is written.
        target_kind: `all_projects` or `selected_projects`; checked when the profile is written.
        targets: The projects a `selected_projects` profile reaches.
        exemptions: The projects exempt from an Enforced profile.
        policies: Policy rows by kind key (`traceability:approval`).
        owner_project_code: The code of the project that owns the profile, in an `in_effect` file; information only.
    """

    name: Annotated[str, name_of(GovernanceProfile.name)]
    description: str = Field(default="", max_length=PROFILE_DESCRIPTION_MAX_LENGTH)
    mode: str = Field(max_length=32)
    target_kind: str = Field(max_length=32)
    targets: list[FileTarget] = Field(default_factory=list, max_length=MAX_REACH_ENTRIES)
    exemptions: list[FileExemption] = Field(default_factory=list, max_length=MAX_REACH_ENTRIES)
    policies: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    owner_project_code: str | None = Field(default=None, max_length=_CODE_MAX_LENGTH)

    @field_validator("policies")
    @classmethod
    def _bounded_keys(cls, value: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
        """Refuses a policy kind key that is not a short `module:kind` name."""
        if any(not key or len(key) > 120 for key in value):
            raise ValueError("A policy kind key needs between 1 and 120 characters.")
        return value


class PolicyFile(BaseModel):
    """A governance policy file.

    Attributes:
        format: The format name.
        version: The format version.
        source: Where it was exported from.
        profiles: The profiles it carries.
        own_policies: A project's own policy rows by kind key, absent at organisation level.
        own_policies_owner: In an `in_effect` file, the code of the project each kind of own policy belongs to (a kind the
            project does not set follows its nearest ancestor's); information only.
    """

    format: str
    version: int
    source: FileSource
    profiles: list[FileProfile] = Field(default_factory=list, max_length=MAX_PROFILES)
    own_policies: dict[str, list[dict[str, Any]]] | None = None
    own_policies_owner: dict[str, str] | None = None

    @model_validator(mode="after")
    def _supported(self) -> PolicyFile:
        """Refuses a file of another format or version, with too many rows, or that is too large."""
        if self.format != FORMAT:
            raise ValueError("This is not a governance policy file.")
        if self.version != VERSION:
            raise ValueError(f"Policy file version {self.version} is not supported; this version reads version {VERSION}.")
        rows = sum(len(r) for p in self.profiles for r in p.policies.values()) + sum(len(r) for r in (self.own_policies or {}).values())
        if rows > MAX_ROWS_IN_FILE:
            raise ValueError(f"A policy file holds at most {MAX_ROWS_IN_FILE} policy rows.")
        if len(json.dumps(self.model_dump(), default=str)) > MAX_FILE_CHARACTERS:
            raise ValueError("The policy file is too large.")
        return self


class ProfileSelection(BaseModel):
    """What to do with one profile of the file.

    Attributes:
        file_name: The profile's name in the file.
        target_name: The destination profile's name (an existing profile, or a new name); the file name when empty.
        include: Whether to import it.
    """

    file_name: str = Field(max_length=PROFILE_NAME_MAX_LENGTH)
    target_name: str | None = Field(default=None, max_length=PROFILE_NAME_MAX_LENGTH)
    include: bool = True


class PolicyImportIn(BaseModel):
    """A request to preview an import.

    Attributes:
        file: The policy file.
        selections: Per-profile choices; a profile with none goes to its own name.
        include_own_policies: Whether a project's own policy rows in the file are imported.
        replace: Whether the import also removes what the file lacks (profiles, rows, targets and exemptions; an Enforced
            profile is never changed that way); a merge when false.
    """

    file: PolicyFile
    selections: list[ProfileSelection] = Field(default_factory=list, max_length=MAX_PROFILES)
    include_own_policies: bool = True
    replace: bool = False


class PolicyApplyIn(PolicyImportIn):
    """A request to apply an import.

    Attributes:
        preview_digest: The `digest` of the preview the person saw.
    """

    preview_digest: str = Field(min_length=64, max_length=64)


class FieldPlanOut(BaseModel):
    """A profile field the file changes (`policy_file.FieldPlan`)."""

    field: str
    before: str | None
    after: str | None
    state: str
    reason: str | None = None


class ReachPlanOut(BaseModel):
    """A target or exemption the file names (`policy_file.ReachPlan`)."""

    kind: str
    project_code: str
    project_name: str | None
    include_children: bool
    state: str
    reason: str | None = None


class RowPlanOut(BaseModel):
    """A policy row the file holds (`policy_file.RowPlan`)."""

    policy_key: str
    policy_name: str
    row_key: str
    state: str
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    reason: str | None = None


class ProfilePlanOut(BaseModel):
    """What the file does to one profile (`policy_file.ProfilePlan`)."""

    file_name: str
    target_name: str
    owner: str
    state: str
    reason: str | None = None
    fields: list[FieldPlanOut]
    reach: list[ReachPlanOut]
    rows: list[RowPlanOut]
    warnings: list[str]


class OwnPoliciesPlanOut(BaseModel):
    """What the file does to the project's own policy (`policy_file.OwnPoliciesPlan`)."""

    state: str
    reason: str | None = None
    rows: list[RowPlanOut]
    warnings: list[str]


class PlanOut(BaseModel):
    """The preview or result of an import.

    Attributes:
        profiles: One entry per profile of the file.
        own_policies: The project's own policy, absent when the file carries none.
        warnings: File-level notes.
        counts: Profiles and rows by state (`profile_create`, `row_change`, `profile_remove`, `row_remove`, ...) and
            `reach_remove` for removed targets and exemptions.
        digest: Fingerprint of the plan; an apply must carry the one it was previewed with.
        can_apply: Whether applying would write anything.
    """

    profiles: list[ProfilePlanOut]
    own_policies: OwnPoliciesPlanOut | None
    warnings: list[str]
    counts: dict[str, int]
    digest: str
    can_apply: bool
