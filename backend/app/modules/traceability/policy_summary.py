"""
Module: modules.traceability.policy_summary

The readable governance policy summary: one row per policy row of each profile and of a project's own policy, with the
profile's mode, reach and source, and the profiles' exemptions.

Responsibilities:
- Turn a policy file (`policy_file.export_file`) into the report tables, wording each row through its contributor's
  `describe_row`, so the summary states exactly what the file would write.
- Offer the choices of the report's profile parameter.

Design decisions:
- The summary is built from the file, never from the tables, so the two cannot drift; a kind added later appears with the
  generic `name: value` wording until its contributor words it.
- The first table is the policy rows, because a CSV export carries the first table only.
- Names, never identifiers, appear in a row; a row that holds a person's email address words it as the file does and the
  report is only run for a person who may export the file.

Dependencies: `modules.registry` (contributors), `modules.traceability.policy_file`, `policy_wording`,
`services.report_framework`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.modules import registry
from app.modules.traceability import policy_file, policy_wording
from app.modules.traceability.models import GovernanceProfile
from app.services.report_framework import ReportMetric, ReportSection

POLICY_COLUMNS = ["Profile", "Mode", "Reach", "Source", "Policy", "Requirement or setting"]
PROFILE_COLUMNS = ["Profile", "Mode", "Reach", "Source", "Exemptions", "Policy rows", "Description"]
EXEMPTION_COLUMNS = ["Profile", "Project", "Nested projects", "Reason"]
PROJECT_POLICY_NAME = "Project policy"


def _source(owner_project_code: str | None, level: str, project_code: str | None) -> str:
    """Where a profile comes from, as a person reads it."""
    if owner_project_code is None:
        return "Organisation"
    return "This project" if owner_project_code == project_code and level == "project" else f"Project {owner_project_code}"


def _wording() -> dict[str, tuple[str, Any]]:
    """Each registered kind's name and its row wording."""
    return {
        f"{module_key}:{c.key}": (c.name, c.describe_row or policy_wording.describe_fields)
        for module_key, c in registry.get_profile_contributors()
    }


def tables(file: Mapping[str, Any]) -> tuple[list[ReportSection], list[ReportMetric]]:
    """The summary tables and figures of a policy file.

    Args:
        file: A file from `policy_file.export_file`.

    Returns:
        The tables (policy rows first) and the headline figures.
    """
    kinds = _wording()
    level = str((file.get("source") or {}).get("level", "organisation"))
    project_code = (file.get("source") or {}).get("project_code")
    rows: list[list[str]] = []
    profiles: list[list[str]] = []
    exemptions: list[list[str]] = []
    for profile in file.get("profiles") or []:
        reach = policy_wording.reach_words(profile)
        mode = policy_wording.MODE_LABEL.get(str(profile.get("mode")), policy_wording.words(profile.get("mode")))
        source = _source(profile.get("owner_project_code"), level, project_code)
        count = 0
        for key, entries in (profile.get("policies") or {}).items():
            name, describe = kinds.get(key, (key, policy_wording.describe_fields))
            for entry in entries:
                rows.append([profile["name"], mode, reach, source, name, describe(entry)])
                count += 1
        for item in profile.get("exemptions") or []:
            exemptions.append([
                profile["name"], item["project_code"], "Yes" if item.get("include_children") else "No", item.get("reason") or "",
            ])
        profiles.append([
            profile["name"], mode, reach, source, str(len(profile.get("exemptions") or [])), str(count),
            profile.get("description") or "",
        ])
    own_owner = file.get("own_policies_owner") or {}
    for key, entries in (file.get("own_policies") or {}).items():
        name, describe = kinds.get(key, (key, policy_wording.describe_fields))
        owner = own_owner.get(key, project_code)
        for entry in entries:
            rows.append([
                PROJECT_POLICY_NAME, "", "This project" if owner == project_code else f"This project, from {owner}",
                "This project" if owner == project_code else f"Project {owner}", name, describe(entry),
            ])
    return (
        [
            ReportSection("policy", "Policy rows", POLICY_COLUMNS, rows),
            ReportSection("profiles", "Profiles", PROFILE_COLUMNS, profiles),
            ReportSection("exemptions", "Exemptions", EXEMPTION_COLUMNS, exemptions),
        ],
        [ReportMetric("Profiles", len(profiles)), ReportMetric("Policy rows", len(rows)), ReportMetric("Exemptions", len(exemptions))],
    )


def profile_choices(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> Sequence[tuple[str, str]]:
    """The profiles the report may be limited to: the organisation's, or those in effect for the project."""
    if project_id is not None:
        project = db.get(Project, project_id)
        found = policy_file.in_effect_profiles(db, project) if project is not None else []
    else:
        found = list(db.scalars(
            select(GovernanceProfile).where(
                GovernanceProfile.organization_id == organization_id, GovernanceProfile.project_id.is_(None),
            ).order_by(GovernanceProfile.name, GovernanceProfile.id)
        ))
    return [(str(p.id), p.name) for p in found]


def file_for(db: Session, organization: Organization, project: Project | None, profile_id: uuid.UUID | None) -> dict[str, Any]:
    """The policy file the summary describes: the organisation's profiles, or a project's policy in effect."""
    ids = None if profile_id is None else [profile_id]
    return policy_file.export_file(
        db, organization, project, ids, scope="in_effect" if project is not None else "own", include_own_policies=profile_id is None,
    )
