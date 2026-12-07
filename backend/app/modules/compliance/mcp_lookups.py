"""
Module: modules.compliance.mcp_lookups

The read-only MCP tools that list the records whose identifiers other Compliance tools require (standard versions, action
types, mapping relationship types, required actions, project assignments, their requirements, evidence, reviews and
required action assessments), so an AI client can find every identifier it must pass.

Each tool is a declaration over an existing read route; `ModuleDefinition.mcp_id_sources` (`ID_SOURCES`) names the tool
that lists each required identifier.
"""

from __future__ import annotations

from app.modules.registry import McpToolDefinition

_ORG = "/api/v1/orgs/{organization_id}/modules/compliance"
_PROJECT = "/api/v1/projects/{project_id}/modules/compliance"


def _path(name: str, what: str, *, required: bool = True) -> dict:
    return {"name": name, "type": "uuid", "required": required, "in": "path", "description": what}


_ORGANIZATION = _path("organization_id", "The organisation that owns the standards.")
_PROJECT_ID = _path("project_id", "The project.")
_STANDARD = _path("standard_id", "The compliance standard.")
_VERSION = _path("version_id", "The version of the standard.")
_ASSIGNMENT = _path("project_compliance_id", "The standard assigned to the project.")


def _list(name: str, description: str, path: str, params: list[dict]) -> McpToolDefinition:
    return McpToolDefinition(name=name, description=description, method="GET", path_template=path, params=params)


LOOKUP_TOOLS: tuple[McpToolDefinition, ...] = (
    _list(
        "list_standard_versions", "Lists the versions of a compliance standard, newest first, with their status.",
        f"{_ORG}/standards/{{standard_id}}/versions", [_ORGANIZATION, _STANDARD],
    ),
    _list(
        "list_action_types", "Lists the organisation's required action types.",
        f"{_ORG}/action-types", [_ORGANIZATION],
    ),
    _list(
        "list_mapping_relationship_types", "Lists the relationship types a requirement mapping can use.",
        f"{_ORG}/mapping-relationship-types", [_ORGANIZATION],
    ),
    _list(
        "list_required_actions", "Lists the required actions of one requirement of a standard version.",
        f"{_ORG}/standards/{{standard_id}}/versions/{{version_id}}/requirements/{{requirement_id}}/required-actions",
        [_ORGANIZATION, _STANDARD, _VERSION, _path("requirement_id", "The requirement of the version.")],
    ),
    _list(
        "list_standard_reviews", "Lists the reviews of a compliance standard.",
        f"{_ORG}/standards/{{standard_id}}/reviews", [_ORGANIZATION, _STANDARD],
    ),
    _list(
        "list_project_compliance", "Lists the compliance standards assigned to a project.",
        f"{_PROJECT}/project-compliance", [_PROJECT_ID],
    ),
    _list(
        "list_project_compliance_requirements",
        "Lists the requirements of a standard assigned to a project, with their assessment status.",
        f"{_PROJECT}/project-compliance/{{project_compliance_id}}/requirements", [_PROJECT_ID, _ASSIGNMENT],
    ),
    _list(
        "list_evidence", "Lists the supporting evidence of a project.",
        f"{_PROJECT}/evidence", [_PROJECT_ID],
    ),
    _list(
        "list_project_compliance_reviews", "Lists the reviews of a standard assigned to a project.",
        f"{_PROJECT}/project-compliance/{{project_compliance_id}}/reviews", [_PROJECT_ID, _ASSIGNMENT],
    ),
    _list(
        "list_evidence_files", "Lists the files attached to one piece of evidence.",
        f"{_PROJECT}/evidence/{{evidence_id}}/files", [_PROJECT_ID, _path("evidence_id", "The evidence.")],
    ),
    _list(
        "list_required_action_assessments", "Lists the required action assessments of one project requirement.",
        f"{_PROJECT}/project-compliance/{{project_compliance_id}}/requirements/{{pcr_id}}/required-action-assessments",
        [_PROJECT_ID, _ASSIGNMENT, _path("pcr_id", "The project's requirement.")],
    ),
)

# The tool that lists each required identifier a Compliance tool takes (`ModuleDefinition.mcp_id_sources`).
ID_SOURCES: dict[str, str] = {
    "action_id": "list_required_actions",
    "action_type_id": "list_action_types",
    "assessment_id": "list_required_action_assessments",
    "required_action_assessment_id": "list_required_action_assessments",
    "evidence_id": "list_evidence",
    "mapping_id": "list_requirement_mappings",
    "requirement_id": "list_requirements",
    "from_requirement_id": "list_requirements",
    "to_requirement_id": "list_requirements",
    "version_id": "list_standard_versions",
    "other_version_id": "list_standard_versions",
    "standard_version_id": "list_standard_versions",
    "new_standard_version_id": "list_standard_versions",
    "pcr_id": "list_project_compliance_requirements",
    "project_compliance_requirement_id": "list_project_compliance_requirements",
    "project_compliance_id": "list_project_compliance",
    "relationship_type_id": "list_mapping_relationship_types",
    "review_id": "list_standard_reviews",
    "update_project_review.review_id": "list_project_compliance_reviews",
    "delete_project_review.review_id": "list_project_compliance_reviews",
    "link_review_evidence.review_id": "list_project_compliance_reviews",
    "unlink_review_evidence.review_id": "list_project_compliance_reviews",
    "unlink_evidence_file.file_id": "list_evidence_files",
    "link_evidence_file.file_id": "list_organization_resources",
}
