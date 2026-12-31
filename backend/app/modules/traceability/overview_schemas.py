"""
Module: modules.traceability.overview_schemas

Response models of the project's governance starting page (`GET .../governance-overview`) and of a profile read as it
applies to a project (`GET .../profiles/{profile_id}/in-project`).
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.modules.traceability.enums import ProfileMode, ProfileOutcome
from app.modules.traceability.schemas import RequiredGroupSummaryOut

OverviewArea = Literal["profiles", "policies", "traceability", "lifecycle"]
OverviewSourceKind = Literal["profile", "project", "ancestor", "organisation", "default"]


class OverviewSourceOut(BaseModel):
    """Where part of a setting comes from.

    Attributes:
        kind: `profile` (a governance profile), `project` (this project's own choice), `ancestor` (a parent project's),
            `organisation` (an organisation default) or `default` (nothing is set, so the built-in value applies).
        name: The profile's or the parent project's name; `None` for the other kinds.
        profile_id: The profile, so the screen can open it; `None` for the other kinds.
        enforced: Whether an Enforced profile gives it, so this project cannot remove it.
    """

    kind: OverviewSourceKind
    name: str | None = None
    profile_id: UUID | None = None
    enforced: bool = False


class OverviewChangersOut(BaseModel):
    """The people who hold the right that changes a setting.

    Attributes:
        right: The right, in formal words ("Manage project governance").
        names: Display names of the first holders, in name order.
        more: How many further holders were found.
        complete: Whether every candidate was examined; `False` means the count is a lower bound.
        names_hidden: Whether the holders are withheld because the caller may not see who holds which role in the project.
            `names` is then empty and `more` is 0, whoever holds the right.
    """

    right: str
    names: list[str]
    more: int
    complete: bool
    names_hidden: bool = False


class OverviewRowOut(BaseModel):
    """One governance setting of the project.

    Attributes:
        key: The setting's key, which the screen maps to the section that edits it.
        name: Its formal name.
        area: The group it is listed under.
        summary: What is set, in one sentence.
        sources: Where it comes from; a single `default` entry when nothing sets it.
        locked_by: Names of the Enforced profiles that give part of it, so this project can add to it and not remove it.
        changers: The people who may change the project's own part of it.
        can_change: Whether the caller holds that right.
    """

    key: str
    name: str
    area: OverviewArea
    summary: str
    sources: list[OverviewSourceOut]
    locked_by: list[str]
    changers: OverviewChangersOut
    can_change: bool


class OverviewLockedSettingOut(BaseModel):
    """A project setting a governance profile locks.

    Attributes:
        key: The setting's registry key.
        name: Its display name.
        sources: The profiles that lock it.
        required: The value that must be held, in words.
    """

    key: str
    name: str
    sources: list[str]
    required: str


class GovernanceOverviewOut(BaseModel):
    """Every governance setting of a project with its source, lock and who can change it.

    Attributes:
        rows: The settings, grouped by `area`, in display order.
        locked_settings: The project settings a profile locks, empty while configuration requirements are off.
        organisation_changers: The people who may change an Enforced profile, `None` when no setting is locked.
    """

    rows: list[OverviewRowOut]
    locked_settings: list[OverviewLockedSettingOut]
    organisation_changers: OverviewChangersOut | None


class ProfileSettingOut(BaseModel):
    """One kind of policy a profile holds.

    Attributes:
        key: The policy kind, namespaced as `<module_key>:<key>`.
        name: Its formal name.
        count: The profile's rows of that kind.
        row_key: The overview row (and section) where the project reads what applies.
    """

    key: str
    name: str
    count: int
    row_key: str


class ProjectProfileViewOut(BaseModel):
    """A profile that reaches a project, read as it applies there.

    Attributes:
        id: The profile.
        organization_id: The project's organisation, whose profile page opens it.
        name: Its name.
        description: Its summary.
        mode: `enforced`, `default` or `opt_in`.
        outcome: What it does for this project.
        owner_project_id: The project that owns it, `None` for an organisation profile.
        owner_project_name: The owning project's name.
        required_groups: The groups it requires of the projects it applies to.
        settings: The kinds of policy it holds, with how many rows each has.
        changers: The people who may change the profile.
        can_open: Whether the caller may manage the profile, so its own page is offered.
    """

    id: UUID
    organization_id: UUID
    name: str
    description: str
    mode: ProfileMode
    outcome: ProfileOutcome
    owner_project_id: UUID | None = None
    owner_project_name: str | None = None
    required_groups: list[RequiredGroupSummaryOut]
    settings: list[ProfileSettingOut]
    changers: OverviewChangersOut
    can_open: bool
