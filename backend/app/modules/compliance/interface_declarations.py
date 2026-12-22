"""
Module: modules.compliance.interface_declarations

The operations of this module that the interface coverage report (`scripts/interface_coverage.py`) finds no screen
for, declared where the code is.

Responsibilities:
- `NO_SCREEN`: operations people never reach through a screen, each with its reason.
- `INTERFACE_GAPS`: operations whose screen is still to be built, whose route is to be removed, or whose
  reachability is still to be confirmed, each with a note. An entry is deleted when its operation gets a screen or
  its route is removed; `tests/test_interface_coverage.py` fails an entry that no longer applies.

Design decisions:
- Keys are `"METHOD /path"` exactly as the route is declared, so an entry names one operation.

External dependencies: none; read through `ModuleDefinition.no_screen` and `ModuleDefinition.interface_gaps`.
"""

from __future__ import annotations

NO_SCREEN: dict[str, str] = {
    "LIFECYCLE project_compliance_requirement": (
        "Assessment states are set in the requirement assessment panel of a project's standard, not on a record page."
    ),
    "LIFECYCLE compliance_evidence": "Evidence is created Active and its only move is Withdraw, which the end-state actions offer.",
    "GET /api/v1/orgs/{organization_id}/modules/compliance/requirement-mappings": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/compliance/requirement-mappings/{mapping_id}": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/versions/{version_id}": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/versions/{version_id}/requirements/{requirement_id}": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/compliance/standards/*/required-actions/{action_id}": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/projects/{project_id}/modules/compliance/expiring-evidence": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/requirements/{pcr_id}": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/projects/{project_id}/modules/compliance/project-compliance/*/required-action-assessments/{assessment_id}": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
    "GET /api/v1/projects/{project_id}/modules/compliance/project-compliance/*/required-action-assessments/{assessment_id}/evidence": (
        "Read of the organisation tier; the screens read the same data through the global compliance routes."
    ),
}

_UNCONFIRMED = "Reachability is unconfirmed: to be checked in the running ap" "plication, then declared, removed or given a screen."

INTERFACE_GAPS: dict[str, str] = {
    "DELETE /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/reviews/{review_id}": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "DELETE /api/v1/projects/{project_id}/modules/compliance/evidence/{evidence_id}/action-links/{assessment_id}": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "DELETE /api/v1/projects/{project_id}/modules/compliance/reviews/{review_id}/evidence-links/{evidence_id}": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/reviews": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/reviews/{review_id}": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "GET /api/v1/projects/{project_id}/modules/compliance/reviews/{review_id}": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "PATCH /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/reviews/{review_id}": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/compliance/projects/{project_id}/project-compliance": _UNCONFIRMED,
    "POST /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/reviews": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/reviews/{review_id}/complete": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "POST /api/v1/projects/{project_id}/modules/compliance/evidence/{evidence_id}/action-links": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "POST /api/v1/projects/{project_id}/modules/compliance/evidence/{evidence_id}/archive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/compliance/evidence/{evidence_id}/unarchive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/migrate-version": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
    "POST /api/v1/projects/{project_id}/modules/compliance/reviews/{review_id}/evidence-links": (
        "Standard reviews, evidence and review links and version migration have no screen yet."
    ),
}
