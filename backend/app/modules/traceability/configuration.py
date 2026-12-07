"""
Module: traceability.configuration

The Traceability and Governance settings a project reads through `GET /projects/{id}/configuration`: the governance
profiles that apply and the approval, review and baseline policies in effect.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Design decisions:
- Each section reads through the function behind the matching project route, so the effective policy (profiles applied,
  organisation requirements merged) is the one that screen shows.

Dependencies: `traceability.project_router` (imported when a section is read, so the router and module do not import each
other), `traceability._shared`.
"""

from __future__ import annotations

from typing import Any

from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.modules.traceability._shared import APPROVAL_POLICIES, BASELINE_POLICIES, REVIEW_POLICIES


def _profiles(scope: ConfigurationScope) -> Any:
    """The governance profiles that apply to the project and where each comes from."""
    from app.modules.traceability.project_router import get_project_profiles

    return get_project_profiles(scope.project.id, scope.user, scope.db)


def _approval_policies(scope: ConfigurationScope) -> Any:
    """Who may approve each record type in the project."""
    from app.modules.traceability.project_router import get_project_approval_policies

    return get_project_approval_policies(scope.project.id, scope.user, scope.db)


def _review_policies(scope: ConfigurationScope) -> Any:
    """How often each record type is reviewed in the project."""
    from app.modules.traceability.project_router import get_project_review_policies

    return get_project_review_policies(scope.project.id, scope.user, scope.db)


def _baseline_policy(scope: ConfigurationScope) -> Any:
    """When a baseline is taken in the project and what is checked first."""
    from app.modules.traceability.project_router import get_project_baseline_policy

    return get_project_baseline_policy(scope.project.id, scope.user, scope.db)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="profiles", name="Governance profiles", description="The governance profiles that apply to the project.",
        access="view", read=_profiles,
    ),
    ConfigurationSection(
        key="approval_policies", name="Approval policies", description="Who may approve each record type.",
        access="view", read=_approval_policies, sub_component=APPROVAL_POLICIES,
    ),
    ConfigurationSection(
        key="review_policies", name="Review policies", description="How often each record type is reviewed.",
        access="view", read=_review_policies, sub_component=REVIEW_POLICIES,
    ),
    ConfigurationSection(
        key="baseline_policy", name="Baseline policy", description="When a baseline is taken and what is checked first.",
        access="view", read=_baseline_policy, sub_component=BASELINE_POLICIES,
    ),
)
