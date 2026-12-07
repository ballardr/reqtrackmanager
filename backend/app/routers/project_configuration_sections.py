"""
Module: routers.project_configuration_sections

The core sections of `GET /projects/{id}/configuration` (`CORE_SECTIONS`): a project's settings, structure, vocabularies and
rules as an AI client or a person reads them.

Responsibilities:
- Each section reads through the function behind the matching existing route (so the value is the effective one that
  screen shows) and declares that route's permission as its `access`.
- `_general` lists named fields of the project and its organisation settings; it never returns a settings row.

Design decisions:
- The route functions are called directly with the caller and the session; their own dependencies (organisation active,
  two-factor, token scope) are applied once by the configuration route.
- A typed list is read through `services.project_configuration.vocabulary_values`, which leaves out extra columns (a link
  template is integration configuration).
- Nothing here returns a credential, a token, a webhook or an integration setting.

Dependencies: the route modules named above, `services.project_configuration`.
"""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import TypeAdapter

from app.models.project import Project
from app.models.project_status import ProjectStatusDefinition
from app.modules.registry import get_all_registered_scoring_schemes, is_module_enabled_for_project
from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.routers import action_types as action_types_router
from app.routers import approval_separation, code_prefixes, custom_fields, lifecycles, nav_labels, project_link_types, stage_workflows, tags
from app.routers.member_role_visibility import _settings_out as role_visibility_out
from app.routers.projects import core as projects_core
from app.routers.projects import hierarchy, module_roles, scoring, stages, taxonomy
from app.schemas.action_type import ActionTypeOut
from app.schemas.custom_field import CustomFieldDefinitionOut
from app.schemas.project import CategoryOut, ComponentOut
from app.services.external_references import EXTERNAL_SYSTEMS
from app.services.handles import handles_enabled
from app.services.project_configuration import vocabulary_values
from app.services.requirement_types import REQUIREMENT_TYPES

_Out = TypeVar("_Out")


def _rows(out_type: type[_Out], rows: Any) -> list[_Out]:
    """Validates ORM rows into the response schema of the route that lists them."""
    adapter = TypeAdapter(out_type)
    return [adapter.validate_python(row, from_attributes=True) for row in rows]


def _general(scope: ConfigurationScope) -> dict[str, Any]:
    """The project's own settings and the settings of its organisation that decide how it behaves."""
    project: Project = scope.project
    out = projects_core.get_project(project.id, scope.user, scope.db)
    status = scope.db.get(ProjectStatusDefinition, project.status_id)
    visibility = role_visibility_out(scope.db, project, scope.user)
    return {
        "code": out.code,
        "name": out.name,
        "summary": out.summary,
        "report_name": out.report_name,
        "status": status.name if status is not None else None,
        "archived": out.is_archived,
        "template": out.is_template,
        "visibility": out.visibility,
        "allow_member_change_requests": out.allow_member_change_requests,
        "require_change_request_for_approved_links": out.require_change_request_for_approved_links,
        "exempt_from_organization_link_lock": out.exempt_from_org_link_lock,
        "allow_ai_approvals": out.allow_ai_approvals,
        "code_change_locked": out.code_change_locked,
        "member_role_visibility": {
            "effective": visibility.visibility,
            "source": visibility.source,
            "enforced_by_organization": visibility.enforced,
            "caller_can_see_roles": visibility.can_see_roles,
        },
        "handles_enabled": handles_enabled(scope.db, project.organization_id),
    }


def _hierarchy(scope: ConfigurationScope) -> dict[str, Any]:
    """The parent project (only when the caller may open it) and how roles pass down from it."""
    out = projects_core.get_project(scope.project.id, scope.user, scope.db)
    ancestors = hierarchy.get_project_ancestors(scope.project.id, scope.user, scope.db)
    return {
        "parent_project_id": out.parent_project_id,
        "parent_project_name": out.parent_project_name,
        "ancestors": ancestors,
        "can_be_parent": out.can_be_parent,
        "role_inheritance_mode": out.role_inheritance_mode,
        "role_inheritance_filter_role": out.role_inheritance_filter_role,
    }


def _modules(scope: ConfigurationScope) -> list[Any]:
    """The modules the organisation offers, with this project's effective state of each."""
    return module_roles.list_project_modules(scope.project.id, scope.user, scope.db)


def _my_roles(scope: ConfigurationScope) -> dict[str, Any]:
    """The caller's effective roles in the project and whether they may manage its settings."""
    roles = projects_core.get_my_project_roles(scope.project.id, scope.user, scope.db)
    from app.services.rbac import can_manage_project_settings

    return {"roles": roles.roles, "can_manage_settings": can_manage_project_settings(scope.db, scope.user, scope.project)}


def _structure(scope: ConfigurationScope) -> dict[str, Any]:
    """The project's components and the categories under each."""
    components = _rows(ComponentOut, taxonomy.list_components(scope.project.id, scope.user, scope.db))
    categories = _rows(CategoryOut, taxonomy.list_categories(scope.project.id, scope.user, scope.db))
    return {
        "components": [
            {
                "id": c.id,
                "name": c.name,
                "prefix": c.prefix,
                "categories": [{"id": k.id, "name": k.name, "prefix": k.prefix} for k in categories if k.component_id == c.id],
            }
            for c in components
        ],
    }


def _stages(scope: ConfigurationScope) -> dict[str, Any]:
    """The project's stages, each with its workflow and current status, and the workflows it may use."""
    project_id, user, db = scope.project.id, scope.user, scope.db
    return {
        "stages": [
            {
                "id": st.id, "name": st.name, "workflow_id": st.workflow_id, "workflow": st.workflow_name,
                "status_id": st.phase_id, "status": st.phase_name, "status_type": st.phase_kind,
                "current": st.is_current, "owner": st.owner, "review_deadline": st.review_deadline,
                "completed_at": st.completed_at,
            }
            for st in stages.list_stages(project_id, user, db)
        ],
        "uses_stages_beyond_default": stages.get_stage_usage(project_id, user, db).in_use,
        "workflows": [
            {
                "id": w.id, "name": w.name, "scope": w.scope, "offered": w.offered, "inherited": w.inherited,
                "required_by_profiles": w.required_by,
                "statuses": [{"id": ph.id, "name": ph.name, "type": ph.kind} for ph in w.phases],
            }
            for w in stage_workflows.list_project_workflows(project_id, user, db)
        ],
    }


def _types(scope: ConfigurationScope) -> dict[str, Any]:
    """The typed lists and custom fields a record of the project can use, as effective in the project."""
    return {
        "requirement_types": vocabulary_values(scope.db, scope.project, REQUIREMENT_TYPES),
        "action_types": _rows(ActionTypeOut, action_types_router.list_action_types(scope.project.id, scope.user, scope.db)),
        "custom_fields": _rows(
            CustomFieldDefinitionOut,
            custom_fields.list_custom_fields(scope.project.id, None, scope.user, scope.db),
        ),
    }


def _lifecycles(scope: ConfigurationScope) -> Any:
    """Each lifecycle of the project's enabled modules: the states in use and the moves allowed."""
    return lifecycles.get_project_lifecycles(scope.project.id, scope.user, scope.db)


def _approvals(scope: ConfigurationScope) -> Any:
    """Where the person who made a record may not also approve it, per record type."""
    return approval_separation.get_project_separations(scope.project.id, scope.user, scope.db)


def _code_prefixes(scope: ConfigurationScope) -> Any:
    """The code prefix of each record type and the tier that set it."""
    return code_prefixes.list_project_prefixes(scope.project.id, scope.user, scope.db)


def _link_types(scope: ConfigurationScope) -> dict[str, Any]:
    """The link types the project can use and which link types each record type may use."""
    listed = project_link_types.list_project_link_types(scope.project.id, scope.user, scope.db)
    rules = project_link_types.list_project_artefact_link_rules(scope.project.id, scope.user, scope.db)
    return {
        "customisation_locked_by_organization": listed.locked,
        "link_types": [
            {
                "id": t.id, "forward_name": t.forward_name, "reverse_name": t.reverse_name, "flow": t.flow,
                "scope": t.scope, "hidden": t.hidden, "nesting_scope": t.nesting_scope,
                "allowed_source_types": t.allowed_source_types, "allowed_target_types": t.allowed_target_types,
            }
            for t in listed.items
        ],
        "rules_by_record_type": [
            {"record_type": r.artefact_type, "label": r.label, "link_type_ids": r.link_type_ids, "source": r.source}
            for r in rules
        ],
    }


def _scoring(scope: ConfigurationScope) -> dict[str, Any]:
    """Each scoring scheme of an enabled module with the models, bands and thresholds in effect."""
    result: dict[str, Any] = {}
    for key, registered in sorted(get_all_registered_scoring_schemes().items()):
        if is_module_enabled_for_project(scope.db, scope.project.id, registered.module_key):
            result[key] = scoring.get_project_scoring_scheme(scope.project.id, key, scope.user, scope.db)
    return result


def _terminology(scope: ConfigurationScope) -> dict[str, Any]:
    """The names the project gives its navigation entries and the words it uses for record types."""
    entries = nav_labels.get_project_nav_labels(scope.project.id, scope.user, scope.db).items
    return {
        "navigation": [{"key": e.key, "name": e.effective or e.label, "own": e.own is not None} for e in entries],
        "record_type_terms": dict(scope.project.terminology or {}),
    }


def _tags(scope: ConfigurationScope) -> Any:
    """The tags the project offers and how they are used."""
    return tags.get_project_tags(scope.project.id, scope.user, scope.db)


def _external_systems(scope: ConfigurationScope) -> list[dict[str, Any]]:
    """The external systems a record can refer to, by name (no link template, no integration setting)."""
    return vocabulary_values(scope.db, scope.project, EXTERNAL_SYSTEMS)


CORE_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        "general",
        "General settings",
        "The project's name, status, change-request and AI approval settings, who may see members' roles and whether handles are shown.",
        "view_or_manage",
        _general,
    ),
    ConfigurationSection(
        "hierarchy",
        "Parent project and inheritance",
        "The parent project, the ancestors the caller may open and how roles are inherited.",
        "view_or_manage",
        _hierarchy,
    ),
    ConfigurationSection(
        "modules", "Modules", "The modules the organisation offers and whether each is on in the project.", "view_or_manage", _modules
    ),
    ConfigurationSection("my_roles", "The caller's roles", "The caller's effective roles in the project.", "view_or_manage", _my_roles),
    ConfigurationSection("structure", "Components and categories", "The components of the project and the categories in each.", "view", _structure),
    ConfigurationSection("stages", "Stages and workflows", "The stages, the workflows available and the statuses in each workflow.", "view", _stages),
    ConfigurationSection("types", "Types and custom fields", "Requirement types, action types and custom fields.", "view", _types),
    ConfigurationSection("lifecycles", "Lifecycles", "The states each record type moves through and the moves allowed.", "view", _lifecycles),
    ConfigurationSection("approvals", "Approval separation", "Whether the creator of a record may also approve it.", "view", _approvals),
    ConfigurationSection("code_prefixes", "Code prefixes", "The prefix of each record type's code.", "view", _code_prefixes),
    ConfigurationSection(
        "link_types", "Link types", "The link types available and the link rules of each record type.", "view_or_manage", _link_types
    ),
    ConfigurationSection("scoring", "Scoring schemes", "The scoring models, bands and thresholds in effect.", "view_or_manage", _scoring),
    ConfigurationSection(
        "terminology", "Terminology and navigation names", "The names of navigation entries and record types.", "view", _terminology
    ),
    ConfigurationSection("tags", "Tags", "The tags the project offers.", "view", _tags),
    ConfigurationSection("external_systems", "External systems", "The external systems records can refer to, by name.", "view", _external_systems),
)
