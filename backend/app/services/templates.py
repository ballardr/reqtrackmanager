"""
Module: services.templates

"Create a new project from an existing template project" (C-E-05).

Responsibilities:
- Cloning copies project groups and their members (including nested org-group and cross-project member-source refs),
  direct `UserProjectRole` grants, configuration (components, categories, terminology, custom field and action type
  definitions) and requirements. Module switches, tags, report setup and module configuration and starter records are
  copied by `services.template_content`.

Design decisions:
- Stages, baselines and change-request history are not copied: a template is a starting point for a new lifecycle.
- Direct role grants are copied (docs/decisions.md, template role grants), since an initial manager is normally a direct
  grant and would otherwise vanish for everyone but the cloner (who still gets manager through
  `_ensure_project_has_a_manager`).
- The new project's `status_id` is not copied (a status is lifecycle state); it starts at the organisation's default.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.action_type import ActionTypeDefinition
from app.models.custom_field import CustomFieldDefinition
from app.models.custom_role import ProjectGroupCustomRoleGrant
from app.models.enums import ArtefactType, PrincipalType, RequirementStatus
from app.models.group_manager import GroupManager
from app.models.module_role import ProjectGroupModuleRole
from app.models.project import (
    Project,
    ProjectCategory,
    ProjectComponent,
    ProjectGroup,
    ProjectGroupMember,
    ProjectGroupRole,
    ProjectStage,
    UserProjectRole,
)
from app.models.relationship import ArtefactLink
from app.models.requirement import Requirement, RequirementVersion
from app.models.requirement_alias import RequirementAlias
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.stage_workflow import ComponentStageState, StageWorkflow
from app.models.user import User
from app.services import (
    approval_separation,
    code_prefixes,
    group_membership,
    lifecycles,
    managed_grants,
    project_definitions,
    role_links,
)
from app.services.bundle_common import BundleImportWarnings
from app.services.codes import generate_project_code
from app.services.definitions import get_default_project_status_id
from app.services.external_references import copy_project_systems
from app.services.group_audit import GroupRef, GroupSource, entry_principal, record, record_manager, record_role
from app.services.group_membership import Member
from app.services.link_type_scope import resolve_link_type_scope
from app.services.relationships import create_link as create_artefact_link
from app.services.requirement_aliases import aliases_for_requirements
from app.services.requirement_state import live_requirement
from app.services.requirement_types import REQUIREMENT_TYPES, copy_project_requirement_types
from app.services.requirements import get_current_version, get_keywords, set_keywords
from app.services.stage_workflows import PhaseInput, effective_workflows, new_stage, phases_of, start_phase, write_workflow
from app.services.template_content import copy_module_content, copy_module_enablement, copy_project_setup


def copy_component_tracks(
    db: Session, source: Project, new_project: Project, new_stage_row: ProjectStage, component_id_map: dict[UUID, UUID],
) -> None:
    """Copies the template's own component-phases switch and the workflow each component followed for the stage
    that the new project starts with (matched by name), resetting every track to its workflow's starting phase.

    Stages are lifecycle state and are not cloned, so only the new project's first stage can receive a choice.
    A workflow the new project cannot use is skipped; owners are not copied (a template's people are not the
    new project's), and the "not applicable" flag is.
    """
    new_project.component_phases_mode = source.component_phases_mode
    new_project.phase_reminder_lead_days = source.phase_reminder_lead_days
    template_stage = db.scalar(select(ProjectStage).where(ProjectStage.project_id == source.id, ProjectStage.name == new_stage_row.name))
    if template_stage is None:
        return
    usable = {w.name.casefold(): w for w in effective_workflows(db, new_project)}
    source_workflows = {w.id: w for w in db.scalars(select(StageWorkflow).where(StageWorkflow.organization_id == source.organization_id)).all()}
    # query-order-ok: each row is copied independently
    for state in db.scalars(select(ComponentStageState).where(ComponentStageState.stage_id == template_stage.id)).all():
        workflow = usable.get(source_workflows[state.workflow_id].name.casefold()) if state.workflow_id in source_workflows else None
        component_id = component_id_map.get(state.component_id)
        if workflow is None or component_id is None:
            continue
        db.add(ComponentStageState(
            project_id=new_project.id, component_id=component_id, stage_id=new_stage_row.id, workflow_id=workflow.id,
            phase_id=start_phase(db, workflow.id).id, not_applicable=state.not_applicable,
        ))
    db.flush()


def clone_project(
    db: Session, source: Project, *, name: str, summary: str, creator: User, parent_project_id: UUID | None = None,
    code: str | None = None, report_name: str | None = None, skip_files: bool = False,
) -> Project:
    """Creates a new project by copying a template project's configuration.

    Args:
        db: An active database session (changes are flushed but not
            committed; the caller commits).
        source: The template project to copy from.
        name: The new project's name.
        summary: The new project's summary.
        creator: The user creating the new project.
        parent_project_id: Optional parent for the new project (hierarchical projects). The caller validates it
            (same organisation, caller manages the parent) in `routers.projects.create_project`.
        code: The new project's code, already validated by the caller; when omitted one is
            generated from `name` under the organisation's policy. The template's own code
            is never copied.
        report_name: The new project's Project report name; the template's is never copied (a name identifies one project).
        skip_files: Copy the template without its files (report pictures, starter record attachments); honoured only
            while files cannot be stored (`services.files.resolve_bundle_files`).

    Returns:
        The newly created Project.

    Raises:
        HTTPException: 403 (`uploads_disabled`) when the template has files, they cannot be stored and `skip_files`
            is not set; nothing is committed.
    """
    new_project = Project(
        organization_id=source.organization_id, name=name, summary=summary, report_name=report_name,
        code=code or generate_project_code(db, source.organization_id, name),
        allow_member_change_requests=source.allow_member_change_requests, allow_ai_approvals=source.allow_ai_approvals,
        require_change_request_for_approved_links=source.require_change_request_for_approved_links,
        exempt_from_org_link_lock=source.exempt_from_org_link_lock,
        terminology=dict(source.terminology),
        requirement_aliases=source.requirement_aliases,
        member_role_visibility=source.member_role_visibility,
        nav_label_overrides=dict(source.nav_label_overrides or {}),
        overview_widgets=copy.deepcopy(source.overview_widgets),
        status_id=get_default_project_status_id(db, source.organization_id),
        parent_project_id=parent_project_id,
    )
    db.add(new_project)
    db.flush()

    # The template's own workflows come along (the organisation's are shared already); stages and their
    # phases are lifecycle state and are not copied, so the first stage starts in the default workflow.
    for workflow in db.scalars(select(StageWorkflow).where(StageWorkflow.project_id == source.id)
        .order_by(StageWorkflow.sort_order, StageWorkflow.id)).all():
        write_workflow(
            db, organization_id=source.organization_id, project_id=new_project.id, name=workflow.name,
            phases=[PhaseInput(name=p.name, kind=p.kind) for p in phases_of(db, workflow.id)],
        )
    new_scoping_stage = new_stage(db, new_project, "Scoping", 0, is_current=True)

    component_id_map = {}
    for component in db.scalars(select(ProjectComponent).where(ProjectComponent.project_id == source.id)
        .order_by(ProjectComponent.sort_order, ProjectComponent.created_at, ProjectComponent.id)
    ).all():
        new_component = ProjectComponent(
            project_id=new_project.id, name=component.name, prefix=component.prefix, sort_order=component.sort_order
        )
        db.add(new_component)
        db.flush()
        component_id_map[component.id] = new_component.id

    copy_component_tracks(db, source, new_project, new_scoping_stage, component_id_map)

    category_id_map = {}
    for category in db.scalars(select(ProjectCategory).where(ProjectCategory.project_id == source.id)
        .order_by(ProjectCategory.sort_order, ProjectCategory.created_at, ProjectCategory.id)
    ).all():
        new_category = ProjectCategory(
            project_id=new_project.id, component_id=component_id_map[category.component_id],
            name=category.name, prefix=category.prefix, sort_order=category.sort_order,
        )
        db.add(new_category)
        db.flush()
        category_id_map[category.id] = new_category.id

    field_id_map = {}
    for definition in db.scalars(select(CustomFieldDefinition).where(CustomFieldDefinition.project_id == source.id)
        .order_by(CustomFieldDefinition.sort_order, CustomFieldDefinition.created_at, CustomFieldDefinition.id)
    ).all():
        new_definition = CustomFieldDefinition(
            project_id=new_project.id, entity_kind=definition.entity_kind, name=definition.name,
            field_type=definition.field_type, options=definition.options, required=definition.required,
            sort_order=definition.sort_order,
        )
        db.add(new_definition)
        db.flush()
        field_id_map[str(definition.id)] = str(new_definition.id)

    for action_type in db.scalars(select(ActionTypeDefinition).where(ActionTypeDefinition.project_id == source.id)
        .order_by(ActionTypeDefinition.sort_order, ActionTypeDefinition.created_at, ActionTypeDefinition.id)
    ).all():
        db.add(
            ActionTypeDefinition(
                project_id=new_project.id, name=action_type.name, sort_order=action_type.sort_order
            )
        )

    code_prefixes.copy_overrides(db, source, new_project, creator.id)
    lifecycles.copy_project(db, source, new_project, creator.id)
    approval_separation.copy_project(db, source, new_project)
    project_definitions.copy_project(db, source, new_project)
    copy_project_systems(db, source, new_project)
    requirement_types = copy_project_requirement_types(db, source, new_project)

    # Old project group id -> its copy in the new project, so a requirement owned by (or assigned for review
    # to) one of the template's project groups is owned by the copy, not by a group of another project.
    group_id_map: dict[UUID, UUID] = {}
    group_refs: dict[UUID, GroupRef] = {}
    # A role a requirement granted the template is not copied: the copy receives its own requirements' roles.
    managed_rows = managed_grants.managed_role_rows(db, source.id)
    for group in db.scalars(select(ProjectGroup).where(ProjectGroup.project_id == source.id)
        .order_by(ProjectGroup.created_at, ProjectGroup.id)
    ).all():
        new_group = ProjectGroup(project_id=new_project.id, name=group.name)
        db.add(new_group)
        db.flush()
        group_id_map[group.id] = new_group.id
        new_ref = GroupRef.of(db, new_group)
        group_refs[new_group.id] = new_ref
        record(
            db, new_ref, "created", actor_id=creator.id, source=GroupSource.TEMPLATE, after={"name": new_group.name},
            name=new_group.name,
        )
        # A group's roles live in `ProjectGroupRole`; every role the template's group holds is copied.
        for group_role in db.scalars(  # query-order-ok: each row is copied independently
            select(ProjectGroupRole).where(ProjectGroupRole.project_group_id == group.id)
        ).all():
            if (group.id, "project", group_role.role.value) not in managed_rows:
                db.add(ProjectGroupRole(project_group_id=new_group.id, role=group_role.role))
                record_role(
                    db, new_ref, "project", granted=True, actor_id=creator.id, source=GroupSource.TEMPLATE,
                    role=group_role.role.value,
                )
        for module_role in db.scalars(  # query-order-ok: each row is copied independently
            select(ProjectGroupModuleRole).where(ProjectGroupModuleRole.project_group_id == group.id)
        ).all():
            if (group.id, "module", f"{module_role.module_key}:{module_role.role_key}") not in managed_rows:
                db.add(ProjectGroupModuleRole(
                    project_group_id=new_group.id, module_key=module_role.module_key, role_key=module_role.role_key,
                    granted_by=creator.id,
                ))
                record_role(
                    db, new_ref, "module", granted=True, actor_id=creator.id, source=GroupSource.TEMPLATE,
                    module_key=module_role.module_key, role_key=module_role.role_key,
                )
        for custom in db.scalars(  # query-order-ok: each row is copied independently
            select(ProjectGroupCustomRoleGrant).where(ProjectGroupCustomRoleGrant.project_group_id == group.id)
        ).all():
            if (group.id, "custom", str(custom.custom_role_id)) not in managed_rows:
                db.add(ProjectGroupCustomRoleGrant(
                    project_group_id=new_group.id, custom_role_id=custom.custom_role_id, granted_by=creator.id,
                ))
                record_role(
                    db, new_ref, "custom", granted=True, actor_id=creator.id, source=GroupSource.TEMPLATE,
                    custom_role_id=str(custom.custom_role_id),
                )
        # query-order-ok: each row is copied independently
        for member in db.scalars(select(ProjectGroupMember).where(ProjectGroupMember.project_group_id == group.id)).all():
            # All three member-target kinds are copied (`user_id`, `org_group_id` and `source_project_id`, "this
            # group's members = that project's direct members"). `source_project_id` keeps pointing at the original
            # project even when it is the template being cloned: the clone still means "the template's roster".
            copied = (
                Member("user", member.user_id) if member.user_id is not None
                else Member("org_group", member.org_group_id) if member.org_group_id is not None
                else Member("source_project", member.source_project_id) if member.source_project_id is not None
                else None
            )
            if copied is not None:
                group_membership.add_member(db, new_group, copied, actor_id=creator.id, source=GroupSource.TEMPLATE)

    db.flush()
    # query-order-ok: each row is copied independently
    for manager in db.scalars(select(GroupManager).where(GroupManager.project_group_id.in_(list(group_id_map)))).all():
        new_manager = GroupManager(
            project_group_id=group_id_map[manager.project_group_id] if manager.project_group_id else None,
            manager_user_id=manager.manager_user_id, manager_org_group_id=manager.manager_org_group_id,
            manager_project_group_id=group_id_map.get(manager.manager_project_group_id) if manager.manager_project_group_id else None,
            may_appoint=manager.may_appoint, appointed_by_id=creator.id,
        )
        db.add(new_manager)
        if new_manager.project_group_id is not None:
            record_manager(
                db, group_refs[new_manager.project_group_id], "manager_added", entry_principal(new_manager),
                may_appoint=new_manager.may_appoint, actor_id=creator.id, source=GroupSource.TEMPLATE,
            )
    db.flush()
    managed_grants.copy_group_records(db, source.id, new_project.id, group_id_map)

    # Direct role grants are copied verbatim, including any `PROJECT_MANAGER` grant;
    # `_ensure_project_has_a_manager` (`routers.projects.create_project`) adds a fallback only when none remain.
    # query-order-ok: each row is copied independently
    for role_grant in db.scalars(select(UserProjectRole).where(UserProjectRole.project_id == source.id)).all():
        db.add(UserProjectRole(project_id=new_project.id, user_id=role_grant.user_id, role=role_grant.role))

    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == source.id, live_requirement())
        .order_by(Requirement.created_at, Requirement.id)
    ).all()
    copied_requirements: dict[UUID, UUID] = {}
    for requirement in requirements:
        current_version = get_current_version(db, requirement.id)
        new_component_id = component_id_map.get(requirement.component_id)
        new_category_id = category_id_map.get(requirement.category_id)
        if new_component_id is None or new_category_id is None:
            continue

        # The template's own code is kept (components and categories keep their prefixes), so a link from a
        # copied record to a requirement, which names it by code, still reaches the same requirement.
        new_requirement = Requirement(
            project_id=new_project.id, component_id=new_component_id, category_id=new_category_id,
            unique_code=requirement.unique_code, creator_id=creator.id,
        )
        db.add(new_requirement)
        db.flush()
        copied_requirements[requirement.id] = new_requirement.id

        remapped_custom_fields = {
            field_id_map[k]: v for k, v in current_version.custom_fields.items() if k in field_id_map
        }
        now = datetime.now(UTC)
        db.add(
            RequirementVersion(
                requirement_id=new_requirement.id, version_number=1, valid_from=now, valid_to=None,
                name=current_version.name, reasoning=current_version.reasoning,
                clarification=current_version.clarification, description=current_version.description,
                status=RequirementStatus.DRAFT,
                # The source's `target_stage_id` belongs to the template's stages, which are not copied, so every
                # clone targets the new project's starting stage; `level` copies across.
                target_stage_id=new_scoping_stage.id, level=current_version.level,
                project_type_id=requirement_types.row_id(_type_name(db, current_version)),
                **_cloned_owner(current_version, group_id_map, creator), sort_order=current_version.sort_order,
                created_by=creator.id, created_at=now, change_note=f"Copied from template project '{source.name}'.",
                custom_fields=remapped_custom_fields,
            )
        )
        keywords = get_keywords(db, requirement.id)
        if keywords:
            set_keywords(db, new_requirement, keywords, creator.id)
        # Every further place comes along with its code, so a citation of an alias code still reaches the requirement.
        for alias in aliases_for_requirements(db, [requirement.id]).get(requirement.id, []):
            if alias.component_id is None or alias.category_id is None:
                continue
            alias_component_id = component_id_map.get(alias.component_id)
            alias_category_id = category_id_map.get(alias.category_id)
            if alias_component_id is not None and alias_category_id is not None:
                db.add(RequirementAlias(
                    project_id=new_project.id, requirement_id=new_requirement.id, component_id=alias_component_id,
                    category_id=alias_category_id, unique_code=alias.unique_code, created_by=creator.id,
                ))

    new_project.next_requirement_seq = source.next_requirement_seq
    copy_requirement_links(db, source, new_project, creator, {r.id: r.unique_code for r in requirements})

    # Everything beyond the core records: module switches first (a module the template has off stays off), then
    # settings, tags and report setup, then each module's configuration and starter records (`template_content`).
    warnings = BundleImportWarnings()
    copy_module_enablement(db, source, new_project)
    role_links.copy_project_links(db, source, new_project, actor_id=creator.id)
    copy_project_setup(db, source, new_project, creator, warnings, skip_files=skip_files)
    copy_module_content(db, source, new_project, creator, warnings, copied_requirements, skip_files=skip_files)

    return new_project


def copy_requirement_links(
    db: Session, source: Project, new_project: Project, creator: User, copied_codes: dict[UUID, str],
) -> None:
    """Recreates the template's links between the requirements that were copied.

    A link's type is matched by name among the types the new project can use; a link whose type is not
    available to it (a type local to the template) is left out rather than given a different meaning.

    Args:
        db: An active database session; flushed by the caller.
        source: The template project.
        new_project: The new project, whose requirements already exist with the template's codes.
        creator: The user creating the project (creator of every recreated link).
        copied_codes: `{template requirement id: code}` for the requirements that were copied.
    """
    if not copied_codes:
        return
    new_ids = {r.unique_code: r.id for r in db.scalars(select(Requirement).where(Requirement.project_id == new_project.id))}
    links = db.scalars(select(ArtefactLink).where(
        ArtefactLink.source_type == ArtefactType.REQUIREMENT, ArtefactLink.source_id.in_(list(copied_codes)),
        ArtefactLink.target_type == ArtefactType.REQUIREMENT, ArtefactLink.target_id.in_(list(copied_codes)),
        ArtefactLink.source_project_id.is_(None),
    ).order_by(ArtefactLink.created_at, ArtefactLink.id)).all()
    type_ids = {link.link_type_id for link in links if link.link_type_id}
    type_names = {
        t.id: t.forward_name
        for t in db.scalars(select(RequirementLinkTypeDefinition).where(RequirementLinkTypeDefinition.id.in_(type_ids)))
    } if type_ids else {}
    usable = {
        scoped.link_type.forward_name: scoped.link_type.id
        for scoped in resolve_link_type_scope(db, new_project) if scoped.shadowed_by is None
    }
    for link in links:
        if copied_codes[link.source_id] not in new_ids or copied_codes[link.target_id] not in new_ids:
            continue  # an end that was not copied (it had no component or category in the new project)
        link_type_id = None
        if link.link_type_id:
            link_type_id = usable.get(type_names.get(link.link_type_id, ""))
            if link_type_id is None:
                continue
        create_artefact_link(
            db, source_type=ArtefactType.REQUIREMENT, source_id=new_ids[copied_codes[link.source_id]],
            target_type=ArtefactType.REQUIREMENT, target_id=new_ids[copied_codes[link.target_id]],
            link_type_id=link_type_id, created_by=creator.id, enforce_rules=False,
        )


def _type_name(db: Session, version: RequirementVersion) -> str | None:
    """The name of the requirement type a version holds, or `None` when it is untyped."""
    return REQUIREMENT_TYPES.display_name(db, org_type_id=None, project_type_id=version.project_type_id)


def _cloned_owner(version: RequirementVersion, group_id_map: dict[UUID, UUID], creator: User) -> dict:
    """The owner columns for a requirement cloned into a new project. A user or an organisation group carries
    across unchanged; a project group becomes its copy in the new project; a group the template does not have
    leaves the creator as owner. (Review scheduling is not cloned, so neither is the reviewer.)"""
    type_value = version.owner_type
    principal_id: UUID | None = version.owner_id
    if type_value == PrincipalType.PROJECT_GROUP.value and principal_id is not None:
        principal_id = group_id_map.get(principal_id)
    if principal_id is None:
        type_value, principal_id = PrincipalType.USER.value, creator.id
    return {"owner_type": type_value, "owner_id": principal_id}
