"""
Module: services.project_export

Exports a project's full structure and history (components, categories, stages, custom field definitions,
groups, every requirement's version history, change requests with versions/tasks/votes/comments, baselines,
review outcomes and structural audit events) as a versioned zip bundle, and imports a bundle as a new
project in the same or a different organisation.

Every cross-reference uses a portable key, since source ids mean nothing in the target: requirements by
`unique_code`, change requests by `ref` (an import numbers them afresh), components/categories by prefix,
stages and custom field definitions by name, users by email (`services.bundle_common.UserResolver`).
Actions travel through `services.project_actions_bundle`.

Excluded:
- `Notification`, `NotificationPreference`, `Subscription` (per-user inbox state) and `LoginEvent` (security log).
- `ChangeRequestVersion.proposed_attachment_file_ids` (organisation-resource files outside this bundle's
  file enumeration); imported as empty.
- `ProjectGroupMember` rows: only group structure (name, roles) is recreated. Re-granting membership by email
  match would give an unrelated account project access (privilege escalation, especially across
  organisations); member emails stay in the export for reference. The importing user is always a project
  manager, as with `POST /projects`.

A module's project-level content travels through its `ModuleProjectBundleHooks`
(`app.modules.registry.get_all_module_project_bundle_hooks`), folded into `collect_project_data` and
`apply_project_data` as `services.org_export` folds in org-level content; this file never builds a module's
types. Compliance assessments travel here while standard definitions stay in the organisation bundle,
matched on import by `(standard reference, version label)` (`app.modules.compliance.export`).
"""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, date, datetime
from typing import IO, Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.change_request import (
    ChangeRequest,
    ChangeRequestTask,
    ChangeRequestVersion,
    ChangeRequestVote,
)
from app.models.custom_field import CustomFieldDefinition, CustomFieldEntityKind, CustomFieldType
from app.models.custom_role import CustomRoleDefinition, ProjectGroupCustomRoleGrant
from app.models.enums import (
    ArtefactType,
    BaselineKind,
    ChangeRequestKind,
    ChangeRequestStatus,
    ChangeRequestVoteChoice,
    PrincipalType,
    ProjectRole,
    RequirementLevel,
    RequirementReviewOutcome,
    RequirementStatus,
)
from app.models.file import FileAsset, RequirementFile
from app.models.group_manager import GroupManager
from app.models.module_role import ProjectGroupModuleRole
from app.models.organization import Organization, OrgGroup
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
from app.models.record_comment import RecordComment, RecordCommentFile
from app.models.relationship import ArtefactLink
from app.models.requirement import (
    Baseline,
    BaselineItem,
    Requirement,
    RequirementReview,
    RequirementVersion,
)
from app.models.requirement_alias import RequirementAlias
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules.registry import get_all_module_project_bundle_hooks, get_all_registered_artefact_types, get_module
from app.schemas.principal import PrincipalRef
from app.services import (
    approval_separation,
    bundle_outcomes,
    bundle_record_links,
    code_prefixes,
    configuration_enforcement,
    lifecycles,
    link_review,
    managed_grants,
    member_role_visibility,
    nav_labels,
    overview_widgets,
    project_definitions,
    role_links,
    stale_policy_bundle,
)
from app.services.audit import log_event, project_detail
from app.services.bundle_approval_state import count_approval_state, strip_approval_state
from app.services.bundle_common import (
    IMPORT_BY_TOKEN_INFO_KEY,
    LEGACY_REPORT_CONTENT_KEYS,
    BundleImportWarnings,
    UserResolver,
    import_bundled_file,
    new_bundle_file,
    open_bundle_zip,
    read_bundle_files,
    read_bundle_json,
    write_json_entry,
)
from app.services.change_request_summary import CHANGE_REQUEST_ARTEFACT_TYPE, CHANGE_REQUEST_CODE_PREFIX
from app.services.codes import generate_project_code
from app.services.definitions import get_default_project_status_id
from app.services.external_references import (
    EXTERNAL_SYSTEMS,
    prime_record_references,
    record_references,
    restore_record_references,
    share_system_resolver,
)
from app.services.files import read_file, resolve_bundle_files
from app.services.group_audit import GroupRef, GroupSource, record, record_manager, record_role
from app.services.import_names import fitting_names
from app.services.imported_people import PeopleChoices, PersonPreview, classify_people, people_section
from app.services.link_type_scope import resolve_link_type_scope
from app.services.lookups import get_or_404
from app.services.markdown_images import importing_images
from app.services.placements import prime_record_placements, record_placements, restore_record_placements
from app.services.principals import principal_columns_from_bundle, principal_to_bundle
from app.services.project_actions_bundle import export_project_actions, import_project_action_types, import_project_actions
from app.services.rbac import get_effective_project_managers
from app.services.relationships import create_link as create_artefact_link
from app.services.report_folder_bundle import export_project_folders, import_project_folders
from app.services.report_layout_bundle import export_project_layouts, import_project_layouts
from app.services.report_pack_bundle import export_project_packs, import_project_packs
from app.services.report_placement_bundle import export_project_placements, import_project_placements
from app.services.report_snippet_bundle import export_project_snippets, import_project_snippets
from app.services.requirement_aliases import MODES, aliases_for_requirements
from app.services.requirement_state import END_REQUIREMENT_STATUSES
from app.services.requirement_types import REQUIREMENT_TYPES
from app.services.requirement_types import type_names as requirement_type_names
from app.services.scoring_config import export_project_scoring, import_project_scoring
from app.services.sequences import generate_unique_code
from app.services.stage_workflow_bundle import (
    export_component_phases,
    export_phase_schedule,
    export_project_stage_workflows,
    export_stage_phases,
    import_component_phases,
    import_phase_schedule,
    import_project_stage_workflows,
    import_stage,
)
from app.services.tags import (
    export_vocabulary,
    import_vocabulary,
    keywords_for_requirements,
    prime_record_tag_names,
    record_tag_names,
    restore_record_tags,
    set_keywords,
)
from app.services.vocabulary_bundle import NameResolver, export_project_list

PROJECT_BUNDLE_KIND = "project-export"
PROJECT_BUNDLE_FORMAT_VERSION = 1


def _j(value: Any) -> Any:
    """Renders a value for embedding in the bundle's JSON — datetimes/dates
    as ISO strings (parsed back with `datetime.fromisoformat`/`date.
    fromisoformat` on import), enums as their plain string value, else
    unchanged."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def collect_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[UUID, FileAsset]]:
    """Assembles a project's structure/history as a plain dict (the exact
    content of a project bundle's `project.json`) plus every `FileAsset` its
    requirement/comment attachments reference.

    Split out from `build_project_bundle` so `services.org_export` can reuse
    this exact per-project logic when assembling an org bundle (each project
    entry inside an org bundle has this same shape) without going through
    "build one zip per project, then unzip it back out again."

    Returns:
        A `(project_json, file_assets_by_id)` pair.
    """
    with bundle_record_links.collecting() as collected:
        project_json, file_assets_by_id = _collect_project_data(db, project)
    project_json[bundle_record_links.PROJECT_SECTION] = bundle_record_links.export_record_links(
        db, collected, project=project,
    )
    project_json[bundle_outcomes.PROJECT_SECTION] = bundle_outcomes.export_record_outcomes(db, collected)
    return project_json, file_assets_by_id


def _collect_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[UUID, FileAsset]]:
    """The bundle's content apart from the links between records, stamping each record it writes for them."""
    stages = list(db.scalars(select(ProjectStage).where(ProjectStage.project_id == project.id).order_by(ProjectStage.sort_order, ProjectStage.id)))
    stage_phases = export_stage_phases(db, stages)
    components = list(
        db.scalars(select(ProjectComponent).where(ProjectComponent.project_id == project.id)
            .order_by(ProjectComponent.sort_order, ProjectComponent.id))
    )
    categories = list(db.scalars(
        select(ProjectCategory).where(ProjectCategory.project_id == project.id)
        .order_by(ProjectCategory.sort_order, ProjectCategory.name, ProjectCategory.id)
    ))
    definitions = list(
        db.scalars(select(CustomFieldDefinition).where(CustomFieldDefinition.project_id == project.id)
            .order_by(CustomFieldDefinition.sort_order, CustomFieldDefinition.id))
    )
    groups = list(db.scalars(select(ProjectGroup).where(ProjectGroup.project_id == project.id).order_by(ProjectGroup.name, ProjectGroup.id)))
    requirements = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id).order_by(Requirement.unique_code)))
    req_ids = [r.id for r in requirements]
    change_requests = list(
        db.scalars(select(ChangeRequest).where(ChangeRequest.project_id == project.id).order_by(ChangeRequest.created_at)).all()
    )
    cr_ids = [cr.id for cr in change_requests]
    baselines = list(db.scalars(select(Baseline).where(Baseline.project_id == project.id).order_by(Baseline.created_at, Baseline.id)))

    stage_name_by_id = {s.id: s.name for s in stages}
    component_prefix_by_id = {c.id: c.prefix for c in components}
    category_by_id = {c.id: c for c in categories}
    # Version custom_fields are keyed by the stringified definition id, so this lookup keys on the string form.
    cf_name_by_id = {str(d.id): d.name for d in definitions}
    req_code_by_id = {r.id: r.unique_code for r in requirements}
    cr_ref_by_id = {cr.id: cr.unique_code for cr in change_requests}

    versions = list(
        # query-order-ok: grouped by requirement and sorted by version number below
        db.scalars(select(RequirementVersion).where(RequirementVersion.requirement_id.in_(req_ids)))
        if req_ids else []
    )
    versions_by_req: dict[UUID, list[RequirementVersion]] = {}
    for v in versions:
        versions_by_req.setdefault(v.requirement_id, []).append(v)
    for vs in versions_by_req.values():
        vs.sort(key=lambda v: v.version_number)

    keywords_by_req = keywords_for_requirements(db, req_ids)
    aliases_by_req = aliases_for_requirements(db, req_ids, include_retired=True)

    # Requirement-to-requirement links only (action links have another source type). Same-project
    # links only: a link to an ancestor or descendant project's artefact is left out, because a
    # bundle must not embed another project's content; the manifest reports how many were left out.
    links = list(
        db.scalars(
            select(ArtefactLink).where(
                ArtefactLink.source_type == ArtefactType.REQUIREMENT, ArtefactLink.source_id.in_(req_ids),
                ArtefactLink.target_type == ArtefactType.REQUIREMENT,
                ArtefactLink.source_project_id.is_(None),
            ).order_by(ArtefactLink.created_at, ArtefactLink.id)
        )
        if req_ids else []
    )
    # Link types are exported by name, not id: an id means nothing in the target deployment
    # (`apply_project_data` matches `forward_name` within the target organisation's link types).
    # Only the types the exported links reference are loaded, so other projects' local types stay out.
    link_type_ids = {link.link_type_id for link in links if link.link_type_id is not None}
    link_type_forward_name_by_id = {
        lt.id: lt.forward_name
        for lt in db.scalars(
            select(RequirementLinkTypeDefinition).where(
                RequirementLinkTypeDefinition.organization_id == project.organization_id,
                RequirementLinkTypeDefinition.id.in_(link_type_ids),
            )
        )
    } if link_type_ids else {}

    attachments_by_req: dict[UUID, list[dict]] = {}
    file_assets_by_id: dict[UUID, FileAsset] = {}
    if req_ids:
        for req_file, asset, uploader in db.execute(
            select(RequirementFile, FileAsset, User)
            .join(FileAsset, FileAsset.id == RequirementFile.file_id)
            .join(User, User.id == RequirementFile.linked_by)
            .where(RequirementFile.requirement_id.in_(req_ids))
            .order_by(RequirementFile.created_at, RequirementFile.id)
        ).all():
            file_assets_by_id[asset.id] = asset
            attachments_by_req.setdefault(req_file.requirement_id, []).append({
                "file_ref": f"{asset.id}_{asset.filename}", "filename": asset.filename,
                "content_type": asset.content_type, "confidential": asset.confidential,
                "linked_by_email": uploader.email,
            })

    requirement_comments_raw = list(
        db.scalars(select(RecordComment).where(RecordComment.artefact_type == ArtefactType.REQUIREMENT.value, RecordComment.record_id.in_(req_ids))
            .order_by(RecordComment.created_at, RecordComment.id))
        if req_ids else []
    )
    cr_comments_raw = list(
        db.scalars(select(RecordComment).where(RecordComment.artefact_type == ArtefactType.CHANGE_REQUEST.value, RecordComment.record_id.in_(cr_ids))
            .order_by(RecordComment.created_at, RecordComment.id))
        if cr_ids else []
    )
    comment_ids = [c.id for c in requirement_comments_raw + cr_comments_raw]
    comment_attachments_by_comment: dict[UUID, list[dict]] = {}
    if comment_ids:
        for comment_file, asset, uploader in db.execute(
            select(RecordCommentFile, FileAsset, User)
            .join(FileAsset, FileAsset.id == RecordCommentFile.file_id)
            .join(User, User.id == RecordCommentFile.uploaded_by)
            .where(RecordCommentFile.comment_id.in_(comment_ids))
            .order_by(RecordCommentFile.created_at, RecordCommentFile.id)
        ).all():
            file_assets_by_id[asset.id] = asset
            comment_attachments_by_comment.setdefault(comment_file.comment_id, []).append({
                "file_ref": f"{asset.id}_{asset.filename}", "filename": asset.filename,
                "content_type": asset.content_type, "uploaded_by_email": uploader.email,
            })

    # query-order-ok: grouped by change request and sorted by version number below
    cr_versions = list(db.scalars(select(ChangeRequestVersion).where(ChangeRequestVersion.change_request_id.in_(cr_ids))) if cr_ids else [])
    cr_versions_by_cr: dict[UUID, list[ChangeRequestVersion]] = {}
    for cr_version in cr_versions:
        cr_versions_by_cr.setdefault(cr_version.change_request_id, []).append(cr_version)
    for cr_version_list in cr_versions_by_cr.values():
        cr_version_list.sort(key=lambda v: v.version_number)

    cr_tasks = list(db.scalars(select(ChangeRequestTask).where(ChangeRequestTask.change_request_id.in_(cr_ids))
        .order_by(ChangeRequestTask.created_at, ChangeRequestTask.id)) if cr_ids else [])
    cr_tasks_by_cr: dict[UUID, list[ChangeRequestTask]] = {}
    for t in cr_tasks:
        cr_tasks_by_cr.setdefault(t.change_request_id, []).append(t)

    cr_votes = list(db.scalars(select(ChangeRequestVote).where(ChangeRequestVote.change_request_id.in_(cr_ids))
        .order_by(ChangeRequestVote.voted_at, ChangeRequestVote.id)) if cr_ids else [])
    cr_votes_by_cr: dict[UUID, list[ChangeRequestVote]] = {}
    for cr_vote in cr_votes:
        cr_votes_by_cr.setdefault(cr_vote.change_request_id, []).append(cr_vote)

    cr_comments_by_cr: dict[UUID, list[RecordComment]] = {}
    for c in cr_comments_raw:
        cr_comments_by_cr.setdefault(c.record_id, []).append(c)

    baseline_ids = [b.id for b in baselines]
    baseline_items = list(db.scalars(select(BaselineItem).where(BaselineItem.baseline_id.in_(baseline_ids))
        .order_by(BaselineItem.item_type, BaselineItem.id)) if baseline_ids else [])
    baseline_items_by_baseline: dict[UUID, list[BaselineItem]] = {}
    for item in baseline_items:
        baseline_items_by_baseline.setdefault(item.baseline_id, []).append(item)

    requirement_reviews = list(db.scalars(select(RequirementReview).where(RequirementReview.requirement_id.in_(req_ids))
        .order_by(RequirementReview.reviewed_at, RequirementReview.id)) if req_ids else [])
    # The history is the longest section: read as plain columns, which costs far less than a
    # mapped object for each event.
    audit_events = db.execute(
        select(
            AuditEvent.entity_type, AuditEvent.entity_id, AuditEvent.action, AuditEvent.actor_id, AuditEvent.detail,
            AuditEvent.created_at,
        ).where(AuditEvent.project_id == project.id).order_by(AuditEvent.created_at, AuditEvent.id)
    ).all()

    # A single deployment-wide user lookup for every *_id field encountered
    # above, rather than N+1 queries per row.
    user_ids: set[UUID] = set()
    for v in versions:
        user_ids |= {v.created_by}
        if v.approval_authority_id:
            user_ids.add(v.approval_authority_id)
    for r in requirements:
        user_ids.add(r.creator_id)
        if r.completed_by:
            user_ids.add(r.completed_by)
    for link in links:
        user_ids.add(link.created_by)
    for cr in change_requests:
        user_ids.add(cr.creator_id)
        if cr.decided_by:
            user_ids.add(cr.decided_by)
    for cr_version in cr_versions:
        user_ids.add(cr_version.created_by)
    for t in cr_tasks:
        user_ids.add(t.created_by)
    for cr_vote in cr_votes:
        user_ids.add(cr_vote.user_id)
    for c in requirement_comments_raw + cr_comments_raw:
        if c.author_id is not None:
            user_ids.add(c.author_id)
    for b in baselines:
        user_ids.add(b.created_by)
    for rr in requirement_reviews:
        user_ids.add(rr.reviewed_by)
    for ev in audit_events:
        if ev.actor_id:
            user_ids.add(ev.actor_id)
    for group in groups:
        for member in db.scalars(select(ProjectGroupMember).where(ProjectGroupMember.project_group_id == group.id)
                                 .order_by(ProjectGroupMember.created_at, ProjectGroupMember.id)).all():
            if member.user_id:
                user_ids.add(member.user_id)
    user_ids.discard(None)
    email_by_user_id = {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}

    def email(user_id: UUID | None) -> str | None:
        return email_by_user_id.get(user_id) if user_id else None

    def custom_fields_by_name(values: dict[str, Any]) -> dict[str, Any]:
        return {cf_name_by_id[k]: v for k, v in (values or {}).items() if k in cf_name_by_id}

    def category_ref(category_id: UUID) -> tuple[str | None, str | None]:
        category = category_by_id.get(category_id)
        if category is None:
            return None, None
        return component_prefix_by_id.get(category.component_id), category.prefix

    # Types travel by name (a bundle moves between organisations); read once for every version and proposal.
    type_name_by_id = requirement_type_names(db, [
        *db.scalars(  # query-order-ok: distinct ids resolved to names in a dict
            select(RequirementVersion.project_type_id).join(Requirement, Requirement.id == RequirementVersion.requirement_id)
            .where(Requirement.project_id == project.id, RequirementVersion.project_type_id.is_not(None)).distinct()
        ),
        *db.scalars(  # query-order-ok: distinct ids resolved to names in a dict
            select(ChangeRequestVersion.proposed_project_type_id)
            .join(ChangeRequest, ChangeRequest.id == ChangeRequestVersion.change_request_id)
            .where(ChangeRequest.project_id == project.id, ChangeRequestVersion.proposed_project_type_id.is_not(None)).distinct()
        ),
    ])

    def serialize_requirement_version(v: RequirementVersion) -> dict:
        return {
            "version_number": v.version_number, "valid_from": _j(v.valid_from), "valid_to": _j(v.valid_to),
            "name": v.name, "reasoning": v.reasoning, "clarification": v.clarification, "description": v.description,
            "status": v.status.value, "target_stage": stage_name_by_id.get(v.target_stage_id), "level": v.level.value,
            "type": type_name_by_id.get(v.project_type_id) if v.project_type_id else None,
            "owner": principal_to_bundle(db, v.owner_type, v.owner_id), "approval_authority_email": email(v.approval_authority_id),
            "sort_order": v.sort_order, "custom_fields": custom_fields_by_name(v.custom_fields),
            "change_request_ref": cr_ref_by_id.get(v.change_request_id) if v.change_request_id else None,
            "change_note": v.change_note, "review_date": _j(v.review_date), "review_lead_days": v.review_lead_days,
            "reviewer": principal_to_bundle(db, v.reviewer_type, v.reviewer_id),
            "created_by_email": email(v.created_by), "created_at": _j(v.created_at),
        }

    def serialize_comment(c: RecordComment) -> dict:
        return {
            "author_email": email(c.author_id), "body": c.body, "created_at": _j(c.created_at), "edited_at": _j(c.edited_at),
            "attachments": comment_attachments_by_comment.get(c.id, []),
        }

    prime_record_references(db, ArtefactType.REQUIREMENT.value, [r.id for r in requirements])
    requirements_json = []
    for r in requirements:
        _, category_prefix = category_ref(r.category_id)
        requirements_json.append({
            "unique_code": r.unique_code, "component_prefix": component_prefix_by_id.get(r.component_id),
            bundle_record_links.LINK_KEY: bundle_record_links.link_key(ArtefactType.REQUIREMENT.value, r.id),
            "category_prefix": category_prefix, "creator_email": email(r.creator_id),
            # C-G-11 overlay marker (`models.requirement.Requirement.is_completed`).
            "is_completed": r.is_completed, "completed_at": _j(r.completed_at), "completed_by_email": email(r.completed_by),
            "versions": [serialize_requirement_version(v) for v in versions_by_req.get(r.id, [])],
            "keywords": keywords_by_req.get(r.id, []), "attachments": attachments_by_req.get(r.id, []),
            "external_references": record_references(db, ArtefactType.REQUIREMENT.value, r.id),
            # The further places the requirement sits in; a code is kept as it is, like the requirement's own.
            "aliases": [
                {
                    "unique_code": a.unique_code,
                    "component_prefix": component_prefix_by_id.get(a.component_id) if a.component_id else None,
                    "category_prefix": category_by_id[a.category_id].prefix if a.category_id and a.category_id in category_by_id else None,
                    "is_retired": a.is_retired, "retired_at": _j(a.retired_at),
                }
                for a in aliases_by_req.get(r.id, [])
            ],
        })

    requirement_links_json = [
        {
            "source_unique_code": req_code_by_id.get(link.source_id),
            "target_unique_code": req_code_by_id.get(link.target_id),
            "link_type_forward_name": (link_type_forward_name_by_id.get(link.link_type_id) if link.link_type_id else None),
            "created_by_email": email(link.created_by), "note": link.note,
            "review": link_review.mark_to_bundle(link),
        }
        for link in links if link.source_id in req_code_by_id and link.target_id in req_code_by_id
    ]

    requirement_comments_json = [
        {"requirement_unique_code": req_code_by_id[c.record_id], **serialize_comment(c)}
        for c in requirement_comments_raw if c.record_id in req_code_by_id
    ]

    prime_record_tag_names(db, CHANGE_REQUEST_ARTEFACT_TYPE, [cr.id for cr in change_requests])
    prime_record_placements(db, CHANGE_REQUEST_ARTEFACT_TYPE, [cr.id for cr in change_requests])
    prime_record_references(db, CHANGE_REQUEST_ARTEFACT_TYPE, [cr.id for cr in change_requests])
    change_requests_json = []
    for cr in change_requests:
        cr_versions_json = []
        for cr_version in cr_versions_by_cr.get(cr.id, []):
            proposed_component_prefix = component_prefix_by_id.get(cr_version.proposed_component_id) if cr_version.proposed_component_id else None
            proposed_category = category_by_id.get(cr_version.proposed_category_id) if cr_version.proposed_category_id else None
            proposed_category_prefix = proposed_category.prefix if proposed_category else None
            cr_versions_json.append({
                "version_number": cr_version.version_number, "proposed_name": cr_version.proposed_name,
                "proposed_reasoning": cr_version.proposed_reasoning,
                "proposed_clarification": cr_version.proposed_clarification, "proposed_description": cr_version.proposed_description,
                "proposed_component_prefix": proposed_component_prefix, "proposed_category_prefix": proposed_category_prefix,
                "proposed_target_stage": stage_name_by_id.get(cr_version.proposed_target_stage_id) if cr_version.proposed_target_stage_id else None,
                "proposed_level": cr_version.proposed_level.value if cr_version.proposed_level else None,
                "proposed_type": (
                    type_name_by_id.get(cr_version.proposed_project_type_id) if cr_version.proposed_project_type_id else None
                ),
                "proposed_review_date": _j(cr_version.proposed_review_date), "proposed_review_lead_days": cr_version.proposed_review_lead_days,
                "proposed_reviewer": principal_to_bundle(db, cr_version.proposed_reviewer_type, cr_version.proposed_reviewer_id),
                "changed_fields": cr_version.changed_fields, "reason": cr_version.reason,
                "custom_fields": custom_fields_by_name(cr_version.custom_fields),
                "created_by_email": email(cr_version.created_by), "created_at": _j(cr_version.created_at),
            })
        change_requests_json.append({
            "ref": cr_ref_by_id[cr.id], "requirement_unique_code": req_code_by_id.get(cr.requirement_id) if cr.requirement_id else None,
            "kind": cr.kind.value, "status": cr.status.value, "creator_email": email(cr.creator_id),
            "submitted_at": _j(cr.submitted_at), "decided_at": _j(cr.decided_at), "decided_by_email": email(cr.decided_by),
            "decision_note": cr.decision_note, "versions": cr_versions_json,
            bundle_record_links.LINK_KEY: bundle_record_links.link_key(CHANGE_REQUEST_ARTEFACT_TYPE, cr.id),
            "tags": record_tag_names(db, CHANGE_REQUEST_ARTEFACT_TYPE, cr.id),
            "placements": record_placements(db, CHANGE_REQUEST_ARTEFACT_TYPE, cr.id),
            "external_references": record_references(db, CHANGE_REQUEST_ARTEFACT_TYPE, cr.id),
            "tasks": [
                {
                    "description": t.description, "assignee": principal_to_bundle(db, t.assignee_type, t.assignee_id),
                    "due_date": _j(t.due_date),
                    "is_done": t.is_done, "completed_at": _j(t.completed_at), "created_by_email": email(t.created_by),
                }
                for t in cr_tasks_by_cr.get(cr.id, [])
            ],
            "votes": [
                {"user_email": email(v.user_id), "vote": v.vote.value, "comment": v.comment, "voted_at": _j(v.voted_at)}
                for v in cr_votes_by_cr.get(cr.id, [])
            ],
            "comments": [serialize_comment(c) for c in cr_comments_by_cr.get(cr.id, [])],
        })

    baselines_json = [
        {
            "kind": b.kind.value, "stage_name": stage_name_by_id.get(b.stage_id) if b.stage_id else None, "label": b.label,
            "created_by_email": email(b.created_by),
            "component": component_prefix_by_id.get(b.component_id) if b.component_id else None,
            "created_at": _j(b.created_at),
            "items": [
                {"unique_code": req_code_by_id.get(item.requirement_id), "version_number": next(
                    (v.version_number for v in versions_by_req.get(item.requirement_id, []) if v.id == item.requirement_version_id), None
                )}
                for item in baseline_items_by_baseline.get(b.id, [])
                if item.item_type == "requirement" and item.requirement_id in req_code_by_id
            ],
            # A module's records: the self-contained snapshot only. `item_id` is the live record's id, which means
            # nothing in another project, so it is not exported.
            "module_items": [
                {"item_type": item.item_type, "snapshot": item.snapshot}
                for item in baseline_items_by_baseline.get(b.id, []) if item.item_type != "requirement"
            ],
        }
        for b in baselines
    ]

    requirement_reviews_json = [
        {
            "unique_code": req_code_by_id.get(rr.requirement_id), "version_number": next(
                (v.version_number for v in versions_by_req.get(rr.requirement_id, []) if v.id == rr.requirement_version_id), None
            ),
            "reviewed_by_email": email(rr.reviewed_by), "reviewed_at": _j(rr.reviewed_at), "outcome": rr.outcome.value, "comment": rr.comment,
        }
        for rr in requirement_reviews if rr.requirement_id in req_code_by_id
    ]

    # A role a requirement granted is not carried: the organisation the bundle arrives in applies its own requirements.
    managed_rows = managed_grants.managed_role_rows(db, project.id)
    requirement_refs = managed_grants.export_references(db, project.id)
    groups_json = []
    for group in groups:
        members = db.scalars(
            select(ProjectGroupMember).where(ProjectGroupMember.project_group_id == group.id)
            .order_by(ProjectGroupMember.created_at, ProjectGroupMember.id)
        ).all()
        group_roles = db.scalars(
            select(ProjectGroupRole.role).where(ProjectGroupRole.project_group_id == group.id).order_by(ProjectGroupRole.role)
        ).all()
        module_roles = db.execute(
            select(ProjectGroupModuleRole.module_key, ProjectGroupModuleRole.role_key)
            .where(ProjectGroupModuleRole.project_group_id == group.id)
            .order_by(ProjectGroupModuleRole.module_key, ProjectGroupModuleRole.role_key)
        ).all()
        custom_roles = db.execute(
            select(CustomRoleDefinition.id, CustomRoleDefinition.name)
            .join(ProjectGroupCustomRoleGrant, ProjectGroupCustomRoleGrant.custom_role_id == CustomRoleDefinition.id)
            .where(ProjectGroupCustomRoleGrant.project_group_id == group.id)
            .order_by(CustomRoleDefinition.name)
        ).all()
        entry: dict[str, Any] = {
            "name": group.name,
            "roles": [r.value for r in group_roles if (group.id, "project", r.value) not in managed_rows],
            "module_roles": [
                {"module_key": m, "role_key": r} for m, r in module_roles
                if (group.id, "module", f"{m}:{r}") not in managed_rows
            ],
            "custom_roles": [name for role_id, name in custom_roles if (group.id, "custom", str(role_id)) not in managed_rows],
            "member_emails": [email(m.user_id) for m in members if m.user_id and email(m.user_id)],
        }
        entry["managers"] = _export_group_managers(db, group.id)
        if group.id in requirement_refs:
            entry["required_by"] = requirement_refs[group.id]
        groups_json.append(entry)

    module_bundle_json: dict[str, Any] = {
        **export_project_layouts(db, project, file_assets_by_id), **export_project_packs(db, project), **export_project_placements(db, project),
        **export_project_snippets(db, project, file_assets_by_id),
        **export_project_folders(db, project),
        **export_project_actions(db, project, file_assets_by_id),
    }
    for _module_key, hooks in get_all_module_project_bundle_hooks():
        module_json, module_file_assets = hooks.export(db, project)
        module_bundle_json.update(module_json)
        file_assets_by_id.update(module_file_assets)

    project_json = {
        "source_name": project.name, "summary": project.summary, "report_name": project.report_name,
        "allow_member_change_requests": project.allow_member_change_requests,
        "require_change_request_for_approved_links": project.require_change_request_for_approved_links,
        "exempt_from_org_link_lock": project.exempt_from_org_link_lock, "terminology": project.terminology,
        "requirement_aliases": project.requirement_aliases,
        **member_role_visibility.export_project(project),
        **role_links.export_project(db, project),
        "review_reminder_lead_days_default": project.review_reminder_lead_days_default,
        "tags": export_vocabulary(db, project),
        **export_project_scoring(db, project),
        **stale_policy_bundle.export_project(db, project),
        **nav_labels.export_names(project.nav_label_overrides),
        **overview_widgets.export_layout(project.overview_widgets),
        **export_project_stage_workflows(db, project),
        **export_component_phases(db, project, components, stages),
        **export_phase_schedule(db, project, components, stages),
        "stages": [{"name": s.name, "sort_order": s.sort_order, **stage_phases[s.id]} for s in stages],
        "components": [
            {
                "name": c.name, "prefix": c.prefix, "sort_order": c.sort_order,
                "categories": [
                    {"name": cat.name, "prefix": cat.prefix, "sort_order": cat.sort_order}
                    for cat in categories if cat.component_id == c.id
                ],
            }
            for c in components
        ],
        "code_prefixes": code_prefixes.export_overrides(db, project),
        "lifecycles": lifecycles.export_project(db, project),
        "lifecycle_skip": lifecycles.export_project_skip(db, project),
        "definition_withheld": project_definitions.export_project(db, project),
        "approval_separation": approval_separation.export_project(db, project),
        "external_systems": export_project_list(db, project, EXTERNAL_SYSTEMS),
        "requirement_types": export_project_list(db, project, REQUIREMENT_TYPES),
        "custom_field_definitions": [
            {
                "entity_kind": d.entity_kind.value, "name": d.name, "field_type": d.field_type.value,
                "options": d.options, "required": d.required, "sort_order": d.sort_order,
            }
            for d in definitions
        ],
        "groups": groups_json,
        "requirements": requirements_json,
        "requirement_links": requirement_links_json,
        "requirement_comments": requirement_comments_json,
        "change_requests": change_requests_json,
        "baselines": baselines_json,
        "requirement_reviews": requirement_reviews_json,
        "audit_events": [
            {
                "entity_type": ev.entity_type, "entity_id": ev.entity_id, "action": ev.action,
                "actor_email": email(ev.actor_id), "detail": project_detail(ev.detail), "created_at": _j(ev.created_at),
            }
            for ev in audit_events
        ],
        **module_bundle_json,
    }
    project_json["people"] = people_section(db, project_json)
    return project_json, file_assets_by_id


def count_cross_project_links(db: Session, project_id: UUID) -> int:
    """How many links join this project's artefacts to an ancestor's or descendant's.

    A bundle carries same-project links only, so these are left out of an export; the
    count goes in the manifest so the omission is never silent."""
    return db.scalar(
        select(func.count()).select_from(ArtefactLink).where(
            or_(ArtefactLink.source_project_id == project_id, ArtefactLink.target_project_id == project_id)
        )
    ) or 0


def build_project_bundle(db: Session, project: Project, exported_by: User) -> IO[bytes]:
    """Builds a project export bundle: a zip containing `manifest.json`
    (self-describing envelope), `project.json` (structure + full history),
    and `files/` (every requirement/comment attachment's raw bytes).

    Args:
        db: An active database session.
        project: The project to export.
        exported_by: The user performing the export (recorded in the manifest).

    Returns:
        The finished zip as a spooled file (`bundle_common.iter_bundle_file` sends and closes it); the caller owns it.
    """
    org = db.get(Organization, project.organization_id)
    project_json, file_assets_by_id = collect_project_data(db, project)

    manifest = {
        "kind": PROJECT_BUNDLE_KIND, "format_version": PROJECT_BUNDLE_FORMAT_VERSION,
        "exported_at": datetime.now(UTC).isoformat(), "exported_by_email": exported_by.email,
        "project_name": project.name, "organization_name": org.name if org else None,
        "excluded_cross_project_links": count_cross_project_links(db, project.id),
    }

    bundle = new_bundle_file()
    try:
        with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            write_json_entry(zf, "project.json", project_json)
            del project_json
            for asset in file_assets_by_id.values():
                zf.writestr(f"files/{asset.id}_{asset.filename}", read_file(asset))
    except BaseException:
        bundle.close()
        raise
    return bundle


def _read_bundle(zip_bytes: bytes, expected_kind: str) -> tuple[dict, dict, zipfile.ZipFile]:
    zf = open_bundle_zip(zip_bytes)
    manifest = read_bundle_json(zf, "manifest.json")
    data = read_bundle_json(zf, "project.json")
    if not isinstance(manifest, dict) or not isinstance(data, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a valid export bundle.")
    if manifest.get("kind") != expected_kind:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Expected a {expected_kind!r} bundle, got {manifest.get('kind')!r}.")
    if manifest.get("format_version", 0) > PROJECT_BUNDLE_FORMAT_VERSION:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This bundle was exported by a newer version of the application and can't be imported here.",
        )
    return manifest, data, zf


def new_project_from_bundle_data(
    db: Session, organization_id: UUID, name: str, summary: str | None, data: dict[str, Any],
) -> Project:
    """Builds the initial `Project` row (not yet added/flushed) for a
    bundle's `project.json` — the one piece of project creation that
    legitimately differs between callers (a standalone project import lets
    the caller override name/summary; an org import uses the bundle's own
    project name for every project it contains, unmodified).

    `status_id` always starts at `organization_id`'s default status (never
    read from the bundle) — a project's status is current lifecycle state,
    not portable structural configuration, matching `clone_project`'s same
    choice for template-based creation (see its module docstring)."""
    return Project(
        organization_id=organization_id, name=name, code=generate_project_code(db, organization_id, name),
        summary=summary if summary is not None else data.get("summary", ""),
        report_name=data.get("report_name") or None,
        allow_member_change_requests=data.get("allow_member_change_requests", True),
        require_change_request_for_approved_links=data.get("require_change_request_for_approved_links", False),
        exempt_from_org_link_lock=data.get("exempt_from_org_link_lock", False),
        terminology=data.get("terminology") or {},
        requirement_aliases=data.get("requirement_aliases") if data.get("requirement_aliases") in MODES else None,
        member_role_visibility=member_role_visibility.import_project_value(data),
        review_reminder_lead_days_default=data.get("review_reminder_lead_days_default", 7),
        status_id=get_default_project_status_id(db, organization_id),
    )


def apply_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes],
    current_user: User, users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """Reconstructs a project from a bundle and carries the pictures in its Markdown text and the links between its
    records over (`_apply_project_data` does the reconstruction; the pictures' file ids are rewritten and the links made
    once the records and their attachments exist). A blank or overlong name is made usable (`import_names`)."""
    with fitting_names(warnings), importing_images(file_bytes_by_ref) as pictures, bundle_record_links.restoring() as restored:
        _apply_project_data(db, project, data, file_bytes_by_ref, current_user, users, warnings)
        bundle_record_links.import_record_links(
            db, restored, data.get(bundle_record_links.PROJECT_SECTION), organization_id=project.organization_id,
            project=project, current_user=current_user, users=users, warnings=warnings,
        )
        bundle_outcomes.import_record_outcomes(
            db, restored, data.get(bundle_outcomes.PROJECT_SECTION), project=project,
            organization_id=project.organization_id, current_user=current_user, warnings=warnings,
        )
        pictures.finish(db)


def _apply_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes],
    current_user: User, users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """Reconstructs a project's structure and full history from a bundle's
    `project.json` dict onto an already-created `Project` row (`project.id`
    must already exist — i.e. added and flushed).

    Split out from `import_project_bundle` so `services.org_export` can
    reuse this exact per-project reconstruction when importing an org
    bundle's several nested projects, without re-deriving it. Does not
    commit — the caller owns the transaction (a standalone project import
    commits once per project; an org import commits once for the whole org).

    Args:
        db: An active database session.
        project: The target project, already added/flushed (so `project.id`
            is real) with its own name/summary/settings already set by the
            caller — see `new_project_from_bundle_data`.
        data: The bundle's parsed `project.json`.
        file_bytes_by_ref: Every embedded attachment's bytes, keyed by the
            `file_ref` used in `data`'s attachment entries.
        current_user: The user performing the import (audit trail + the
            guaranteed-project-manager fallback + unresolved-reference fallback).
        users: A `UserResolver` shared across the whole import (an org
            import shares one across all its projects, so a user only needs
            to be looked up once even if referenced from several projects).
        warnings: Accumulates human-readable import warnings.
    """
    organization = db.get(Organization, project.organization_id)
    if organization is not None and not organization.allow_imported_approval_state:
        strip_approval_state(data)
        warnings.add("This organisation does not keep imported approval state: imported records were returned to drafts.")
    approved_count = count_approval_state(data)
    organization_id = project.organization_id

    # The bundle's own action types; a bundle that lists none (one written before action types were carried)
    # starts with the defaults a brand-new project gets, as `routers/projects.py::create_project` does.
    import_project_action_types(db, project, data)
    role_links.import_project(db, project, data, actor_id=current_user.id)
    code_prefixes.import_overrides(db, project, data.get("code_prefixes"), current_user.id, warnings.add)
    lifecycles.import_project(db, project, data.get("lifecycles"), current_user.id, warnings.add)
    lifecycles.import_project_skip(db, project, data.get("lifecycle_skip"))
    project_definitions.import_project(db, project, data.get("definition_withheld"), warnings.add)
    approval_separation.import_project(db, project, data.get("approval_separation"), warnings.add)
    import_project_layouts(db, project, data, current_user, warnings, file_bytes_by_ref)
    import_project_packs(db, project, data, current_user, warnings)
    import_project_snippets(db, project, data, current_user, warnings, file_bytes_by_ref)
    import_project_placements(db, project, data, current_user, warnings)
    import_project_folders(db, project, data, current_user, warnings)
    if any(data.get(key) for key in LEGACY_REPORT_CONTENT_KEYS):
        warnings.add("Report introductions, chapters and appendices in this bundle were not imported: report content has been removed.")

    import_vocabulary(db, project, data.get("tags"), current_user.id)

    project.nav_label_overrides = nav_labels.import_names(data, warnings)
    project.overview_widgets = overview_widgets.import_layout(data, warnings)
    import_project_stage_workflows(db, project, data, warnings)
    stage_id_by_name: dict[str, UUID] = {}
    for i, s in enumerate(data.get("stages", []) or [{"name": "Scoping", "sort_order": 0}]):
        stage = import_stage(db, project, s["name"], s.get("sort_order", 0), i == 0, s, warnings)
        stage_id_by_name[s["name"]] = stage.id
    fallback_stage_id = next(iter(stage_id_by_name.values()))

    component_id_by_prefix: dict[str, UUID] = {}
    category_id_by_key: dict[tuple[str, str], UUID] = {}
    for c in data.get("components", []):
        component = ProjectComponent(project_id=project.id, name=c["name"], prefix=c["prefix"], sort_order=c.get("sort_order", 0))
        db.add(component)
        db.flush()
        component_id_by_prefix[c["prefix"]] = component.id
        for cat in c.get("categories", []):
            category = ProjectCategory(
                project_id=project.id, component_id=component.id, name=cat["name"], prefix=cat["prefix"], sort_order=cat.get("sort_order", 0)
            )
            db.add(category)
            db.flush()
            category_id_by_key[(c["prefix"], cat["prefix"])] = category.id

    cf_id_by_key: dict[tuple[str, str], UUID] = {}
    for d in data.get("custom_field_definitions", []):
        definition = CustomFieldDefinition(
            project_id=project.id, entity_kind=CustomFieldEntityKind(d["entity_kind"]), name=d["name"],
            field_type=CustomFieldType(d["field_type"]), options=d.get("options"), required=d.get("required", False),
            sort_order=d.get("sort_order", 0),
        )
        db.add(definition)
        db.flush()
        cf_id_by_key[(d["entity_kind"], d["name"])] = definition.id

    def remap_custom_fields(values_by_name: dict[str, Any] | None, entity_kind: str) -> dict[str, Any]:
        out = {}
        for field_name, value in (values_by_name or {}).items():
            definition_id = cf_id_by_key.get((entity_kind, field_name))
            if definition_id is not None:
                out[str(definition_id)] = value
        return out

    # Group structure (name, roles) is recreated but membership is NOT replayed from `member_emails`:
    # that would grant a real account project access purely because its email matches, including
    # an account with no relationship to the target organisation (privilege escalation via import).
    # `member_emails` stays in the export as a reference only. The importing user always ends up a
    # project manager (see the `get_effective_project_managers` fallback below), as in `create_project`.
    for g in data.get("groups", []):
        # `"roles"` is a list; the singular `"role"` key is also read so an export carrying it keeps its group's role.
        new_group = ProjectGroup(project_id=project.id, name=g["name"])
        db.add(new_group)
        db.flush()
        new_ref = GroupRef.of(db, new_group)
        record(
            db, new_ref, "created", actor_id=current_user.id, source=GroupSource.IMPORT, after={"name": new_group.name},
            name=new_group.name,
        )
        roles = g["roles"] if "roles" in g else ([g["role"]] if "role" in g else [])
        for role_value in roles:
            db.add(ProjectGroupRole(project_group_id=new_group.id, role=ProjectRole(role_value)))
            record_role(
                db, new_ref, "project", granted=True, actor_id=current_user.id, source=GroupSource.IMPORT,
                role=ProjectRole(role_value).value,
            )
        _import_group_roles(db, project, new_group, g, warnings, current_user.id)
        if g.get("required_by") and not managed_grants.import_reference(db, project, new_group, g["required_by"]):
            warnings.add(
                f"The group {new_group.name!r} was required by a policy this organisation does not have; "
                "it was imported without the roles that policy gave it."
            )

    _import_group_managers(db, project, data.get("groups", []), warnings, current_user.id)

    def import_file_ref(att: dict, uploaded_by_email_key: str) -> FileAsset | None:
        data_bytes = file_bytes_by_ref.get(att["file_ref"])
        if data_bytes is None:
            return None
        uploader_id = users.resolve(att.get(uploaded_by_email_key), required=False, context="Attachment uploader") or current_user.id
        return import_bundled_file(
            db, organization_id=organization_id, uploaded_by=uploader_id,
            filename=att["filename"], content_type=att.get("content_type") or "application/octet-stream", data=data_bytes,
            confidential=bool(att.get("confidential")),
        )

    requirement_id_by_code: dict[str, UUID] = {}
    # The project's external systems exist before any record that references one (a requirement, a change request or a
    # module's); the ones it hides are hidden afterwards, because a record may use a system the project hides.
    systems_data = data.get("external_systems") or {}
    systems = NameResolver(db, EXTERNAL_SYSTEMS, project.organization_id, project, warnings, "external system")
    systems.import_project_rows(systems_data.get("rows", []) if isinstance(systems_data, dict) else [])
    share_system_resolver(db, systems)
    # The project's requirement types exist before any requirement that has one; the ones it hides are hidden last.
    types_data = data.get("requirement_types") or {}
    requirement_types = NameResolver(db, REQUIREMENT_TYPES, project.organization_id, project, warnings, "requirement type")
    requirement_types.import_project_rows(types_data.get("rows", []) if isinstance(types_data, dict) else [])
    version_id_by_code_and_number: dict[tuple[str, int], UUID] = {}
    max_seq = 0
    for r in data.get("requirements", []):
        component_id = component_id_by_prefix.get(r["component_prefix"])
        category_id = category_id_by_key.get((r["component_prefix"], r["category_prefix"]))
        if component_id is None or category_id is None:
            warnings.add(f"Requirement {r['unique_code']}: unknown component/category prefix — skipped entirely.")
            continue
        requirement = Requirement(
            project_id=project.id, component_id=component_id, category_id=category_id, unique_code=r["unique_code"],
            creator_id=users.resolve(r.get("creator_email"), required=True, context=f"Requirement {r['unique_code']} creator"),
            is_completed=r.get("is_completed", False), completed_at=_dt(r.get("completed_at")),
            completed_by=users.resolve(r.get("completed_by_email"), required=False, context=f"Requirement {r['unique_code']} completer"),
        )
        db.add(requirement)
        db.flush()
        requirement_id_by_code[r["unique_code"]] = requirement.id
        bundle_record_links.restored_record(ArtefactType.REQUIREMENT.value, r, requirement.id)
        restore_record_references(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=current_user.id,
            artefact_type=ArtefactType.REQUIREMENT.value, artefact_id=requirement.id, entries=r.get("external_references"),
        )
        for code in (r["unique_code"], *(a.get("unique_code", "") for a in r.get("aliases", []))):
            tail = code.rsplit("-", 1)[-1]
            if tail.isdigit():
                max_seq = max(max_seq, int(tail))
        for alias_entry in r.get("aliases", []):
            alias_component = component_id_by_prefix.get(alias_entry.get("component_prefix") or "")
            alias_category = category_id_by_key.get((alias_entry.get("component_prefix"), alias_entry.get("category_prefix")))
            retired = bool(alias_entry.get("is_retired"))
            if not alias_entry.get("unique_code") or (not retired and (alias_component is None or alias_category is None)):
                warnings.add(f"Requirement {r['unique_code']}: an alias with an unknown component/category prefix was skipped.")
                continue
            db.add(RequirementAlias(
                project_id=project.id, requirement_id=requirement.id, unique_code=alias_entry["unique_code"],
                component_id=alias_component, category_id=alias_category, is_retired=retired,
                retired_at=_dt(alias_entry.get("retired_at")), created_by=current_user.id,
            ))

        legacy_archived = bool(r.get("is_archived"))
        for v in r.get("versions", []):
            status_value = RequirementStatus(v["status"])
            if legacy_archived and v.get("valid_to") is None and status_value not in END_REQUIREMENT_STATUSES:
                # A bundle that predates end states flagged an ended record; it now sits in the matching end state.
                status_value = (
                    RequirementStatus.WITHDRAWN if status_value == RequirementStatus.APPROVED else RequirementStatus.ABANDONED
                )
            version = RequirementVersion(
                requirement_id=requirement.id, version_number=v["version_number"],
                valid_from=_dt(v["valid_from"]) or datetime.now(UTC), valid_to=_dt(v.get("valid_to")),
                name=v["name"], reasoning=v.get("reasoning", ""), clarification=v.get("clarification", ""),
                description=v.get("description", ""), status=status_value,
                target_stage_id=stage_id_by_name.get(v.get("target_stage")) or fallback_stage_id,
                level=RequirementLevel(v["level"]), project_type_id=requirement_types.row_id(v.get("type")),
                **principal_columns_from_bundle(
                    db, v, "owner", organization_id=project.organization_id, project_id=project.id, users=users,
                    warnings=warnings, context=f"Requirement {r['unique_code']} v{v['version_number']} owner", required=True,
                ),
                approval_authority_id=users.resolve(
                    v.get("approval_authority_email"), required=False, context=f"Requirement {r['unique_code']} v{v['version_number']} approver"
                ),
                sort_order=v.get("sort_order", 0), custom_fields=remap_custom_fields(v.get("custom_fields"), "requirement"),
                change_note=v.get("change_note", ""), review_date=_date(v.get("review_date")), review_lead_days=v.get("review_lead_days"),
                **principal_columns_from_bundle(
                    db, v, "reviewer", organization_id=project.organization_id, project_id=project.id, users=users,
                    warnings=warnings, context=f"Requirement {r['unique_code']} v{v['version_number']} reviewer", required=False,
                ),
                created_by=users.resolve(
                    v.get("created_by_email"), required=True, context=f"Requirement {r['unique_code']} v{v['version_number']} author"
                ),
                created_at=_dt(v["created_at"]) or datetime.now(UTC),
            )
            db.add(version)
            db.flush()
            version_id_by_code_and_number[(r["unique_code"], v["version_number"])] = version.id
        if r.get("keywords"):
            set_keywords(db, requirement, r["keywords"], current_user.id, enforce_mode=False, new_record=True)
        for att in r.get("attachments", []):
            asset = import_file_ref(att, "linked_by_email")
            if asset:
                db.add(RequirementFile(
                    requirement_id=requirement.id, file_id=asset.id,
                    linked_by=users.resolve(att.get("linked_by_email"), required=False, context="Attachment linker") or current_user.id,
                ))
    project.next_requirement_seq = max(project.next_requirement_seq, max_seq + 1)

    # Link types are matched by forward_name among the types usable in the target project
    # (organisation-wide, or local to it or an ancestor; the winner of a duplicate name), so a name
    # never lands on a type the project cannot use. A link with no matching type is skipped with a
    # warning, because a fallback type would misstate the link's meaning.
    link_type_id_by_name = {
        scoped.link_type.forward_name: scoped.link_type.id
        for scoped in resolve_link_type_scope(db, project)
        if scoped.shadowed_by is None
    }
    for link in data.get("requirement_links", []):
        source_id = requirement_id_by_code.get(link["source_unique_code"])
        target_id = requirement_id_by_code.get(link["target_unique_code"])
        link_type_id = link_type_id_by_name.get(link.get("link_type_forward_name"))
        if source_id and target_id and link_type_id is not None:
            imported_link = create_artefact_link(
                db, source_type=ArtefactType.REQUIREMENT, source_id=source_id,
                target_type=ArtefactType.REQUIREMENT, target_id=target_id, link_type_id=link_type_id,
                created_by=users.resolve(link.get("created_by_email"), required=True, context="Requirement link creator"),
                enforce_rules=False,  # replaying existing data, not a new user-chosen link
            )
            imported_link.note = (link.get("note") or None) and str(link["note"])[:200]
            link_review.restore_mark(db, imported_link, link.get("review"))
        elif source_id and target_id:
            warnings.add(
                f"Requirement link {link.get('source_unique_code')} -> {link.get('target_unique_code')} "
                f"references a link type ({link.get('link_type_forward_name')!r}) that isn't available to the "
                "target project and was skipped."
            )

    def import_comment(c: dict, artefact_type: str, record_id: UUID, uploaded_by_key: str) -> None:
        comment = RecordComment(
            project_id=project.id, artefact_type=artefact_type, record_id=record_id,
            author_id=users.resolve(c.get("author_email"), required=False, context="Comment author"),
            body=c["body"], edited_at=_dt(c.get("edited_at")),
        )
        db.add(comment)
        db.flush()
        for att in c.get("attachments", []):
            asset = import_file_ref(att, uploaded_by_key)
            if asset:
                db.add(RecordCommentFile(
                    comment_id=comment.id, file_id=asset.id,
                    uploaded_by=users.resolve(att.get(uploaded_by_key), required=False, context="Comment attachment uploader") or current_user.id,
                ))

    for c in data.get("requirement_comments", []):
        req_id = requirement_id_by_code.get(c["requirement_unique_code"])
        if req_id:
            import_comment(c, ArtefactType.REQUIREMENT.value, req_id, "uploaded_by_email")

    import_project_actions(db, project, data, file_bytes_by_ref, current_user, users, warnings)

    cr_id_by_ref: dict[str, UUID] = {}
    for cr in data.get("change_requests", []):
        requirement_id = requirement_id_by_code.get(cr["requirement_unique_code"]) if cr.get("requirement_unique_code") else None
        change_request = ChangeRequest(
            project_id=project.id,
            unique_code=generate_unique_code(db, project, CHANGE_REQUEST_ARTEFACT_TYPE, CHANGE_REQUEST_CODE_PREFIX),
            requirement_id=requirement_id, kind=ChangeRequestKind(cr["kind"]),
            status=ChangeRequestStatus(cr["status"]),
            creator_id=users.resolve(cr.get("creator_email"), required=True, context=f"Change request {cr['ref']} creator"),
            submitted_at=_dt(cr.get("submitted_at")), decided_at=_dt(cr.get("decided_at")),
            decided_by=users.resolve(cr.get("decided_by_email"), required=False, context=f"Change request {cr['ref']} decider"),
            decision_note=cr.get("decision_note", ""),
        )
        db.add(change_request)
        db.flush()
        cr_id_by_ref[cr["ref"]] = change_request.id
        bundle_record_links.restored_record(CHANGE_REQUEST_ARTEFACT_TYPE, cr, change_request.id)
        restore_record_tags(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=current_user.id,
            artefact_type=CHANGE_REQUEST_ARTEFACT_TYPE, artefact_id=change_request.id, names=cr.get("tags"),
        )
        restore_record_placements(
            db, project_id=project.id, actor_id=current_user.id,
            artefact_type=CHANGE_REQUEST_ARTEFACT_TYPE, artefact_id=change_request.id, entries=cr.get("placements"),
        )
        restore_record_references(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=current_user.id,
            artefact_type=CHANGE_REQUEST_ARTEFACT_TYPE, artefact_id=change_request.id, entries=cr.get("external_references"),
        )

        for v in cr.get("versions", []):
            proposed_component_id = component_id_by_prefix.get(v["proposed_component_prefix"]) if v.get("proposed_component_prefix") else None
            proposed_category_id = (
                category_id_by_key.get((v["proposed_component_prefix"], v["proposed_category_prefix"]))
                if v.get("proposed_component_prefix") and v.get("proposed_category_prefix") else None
            )
            db.add(ChangeRequestVersion(
                change_request_id=change_request.id, version_number=v["version_number"],
                proposed_name=v.get("proposed_name"), proposed_reasoning=v.get("proposed_reasoning"),
                proposed_clarification=v.get("proposed_clarification"), proposed_description=v.get("proposed_description"),
                proposed_component_id=proposed_component_id, proposed_category_id=proposed_category_id,
                proposed_target_stage_id=stage_id_by_name.get(v["proposed_target_stage"]) if v.get("proposed_target_stage") else None,
                proposed_level=RequirementLevel(v["proposed_level"]) if v.get("proposed_level") else None,
                proposed_project_type_id=requirement_types.row_id(v.get("proposed_type")),
                proposed_review_date=_date(v.get("proposed_review_date")), proposed_review_lead_days=v.get("proposed_review_lead_days"),
                **principal_columns_from_bundle(
                    db, v, "proposed_reviewer", organization_id=project.organization_id, project_id=project.id, users=users,
                    warnings=warnings, context=f"Change request {cr['ref']} v{v['version_number']} proposed reviewer", required=False,
                ),
                proposed_attachment_file_ids=[], changed_fields=v.get("changed_fields", []) or [], reason=v.get("reason", ""),
                custom_fields=remap_custom_fields(v.get("custom_fields"), "change_request"),
                created_by=users.resolve(
                    v.get("created_by_email"), required=True, context=f"Change request {cr['ref']} v{v['version_number']} author"
                ),
                created_at=_dt(v["created_at"]) or datetime.now(UTC),
            ))
        for t in cr.get("tasks", []):
            db.add(ChangeRequestTask(
                change_request_id=change_request.id, description=t["description"],
                **principal_columns_from_bundle(
                    db, t, "assignee", organization_id=project.organization_id, project_id=project.id, users=users,
                    warnings=warnings, context=f"Change request {cr['ref']} task assignee", required=False,
                ),
                due_date=_date(t.get("due_date")), is_done=t.get("is_done", False), completed_at=_dt(t.get("completed_at")),
                created_by=users.resolve(t.get("created_by_email"), required=True, context=f"Change request {cr['ref']} task creator"),
            ))
        for v in cr.get("votes", []):
            db.add(ChangeRequestVote(
                change_request_id=change_request.id,
                user_id=users.resolve(v.get("user_email"), required=True, context=f"Change request {cr['ref']} vote"),
                vote=ChangeRequestVoteChoice(v["vote"]), comment=v.get("comment"), voted_at=_dt(v["voted_at"]) or datetime.now(UTC),
            ))
        for c in cr.get("comments", []):
            import_comment(c, ArtefactType.CHANGE_REQUEST.value, change_request.id, "uploaded_by_email")

    # Second pass: relink RequirementVersion.change_request_id now that
    # change requests exist (a version can reference a CR created later in
    # export order than the version itself, e.g. an approved CR's resulting
    # version).
    for r in data.get("requirements", []):
        for v in r.get("versions", []):
            cr_ref = v.get("change_request_ref")
            if not cr_ref:
                continue
            version_id = version_id_by_code_and_number.get((r["unique_code"], v["version_number"]))
            cr_id = cr_id_by_ref.get(cr_ref)
            if version_id and cr_id:
                get_or_404(db, RequirementVersion, version_id, "Requirement version").change_request_id = cr_id

    registered_item_types = get_all_registered_artefact_types()
    for b in data.get("baselines", []):
        kind = BaselineKind(b.get("kind") or BaselineKind.STAGE.value)
        stage_id = stage_id_by_name.get(b.get("stage_name"))
        if kind == BaselineKind.STAGE and stage_id is None:
            continue
        baseline = Baseline(
            project_id=project.id, kind=kind, stage_id=stage_id if kind == BaselineKind.STAGE else None, label=b["label"],
            component_id=component_id_by_prefix.get(b.get("component") or "") if kind == BaselineKind.STAGE else None,
            created_by=users.resolve(b.get("created_by_email"), required=True, context=f"Baseline '{b['label']}' creator"),
        )
        db.add(baseline)
        db.flush()
        for item in b.get("items", []):
            requirement_id = requirement_id_by_code.get(item["unique_code"])
            version_id = version_id_by_code_and_number.get((item["unique_code"], item["version_number"]))
            if requirement_id and version_id:
                db.add(BaselineItem(
                    baseline_id=baseline.id, item_type="requirement", item_id=requirement_id,
                    requirement_id=requirement_id, requirement_version_id=version_id,
                ))
        for item in b.get("module_items", []):
            item_type = item.get("item_type")
            snapshot = item.get("snapshot")
            # A type this installation does not register (or a malformed row) is dropped with a warning, never stored:
            # the snapshot would be unreadable here.
            if item_type not in registered_item_types or item_type == "requirement" or not isinstance(snapshot, dict):
                warnings.add(f"Baseline '{b['label']}': a captured record of type '{item_type}' was skipped.")
                continue
            db.add(BaselineItem(baseline_id=baseline.id, item_type=item_type, item_id=None, snapshot=snapshot))

    import_component_phases(db, project, data, component_id_by_prefix, stage_id_by_name, users, warnings)
    import_phase_schedule(db, project, data, component_id_by_prefix, stage_id_by_name, users, warnings)

    for rr in data.get("requirement_reviews", []):
        requirement_id = requirement_id_by_code.get(rr["unique_code"])
        version_id = version_id_by_code_and_number.get((rr["unique_code"], rr["version_number"]))
        if requirement_id and version_id:
            db.add(RequirementReview(
                requirement_id=requirement_id, requirement_version_id=version_id,
                reviewed_by=users.resolve(rr.get("reviewed_by_email"), required=True, context=f"Review of {rr['unique_code']}"),
                reviewed_at=_dt(rr["reviewed_at"]) or datetime.now(UTC), outcome=RequirementReviewOutcome(rr["outcome"]),
                comment=rr.get("comment"),
            ))

    for _module_key, hooks in get_all_module_project_bundle_hooks():
        hooks.import_(db, project, data, file_bytes_by_ref, current_user, users, warnings)
    for _module_key, hooks in get_all_module_project_bundle_hooks():
        if hooks.import_late is not None:
            hooks.import_late(db, project, data, file_bytes_by_ref, current_user, users, warnings)
    # Every module's own rows exist by now, so each kind the project may not define is reported once.
    db.flush()
    for message in project_definitions.inactive_warnings(db, project):
        warnings.add(message)
    systems.hide(systems_data.get("hidden", []) if isinstance(systems_data, dict) else [])
    requirement_types.hide(types_data.get("hidden", []) if isinstance(types_data, dict) else [])
    # After every module: the project's custom scoring models and axes exist by now, and the configuration names them.
    import_project_scoring(db, project, data, warnings)
    stale_policy_bundle.import_project(db, project, data, current_user.id, warnings)

    # Replays the source project's structural audit trail so its history is not lost on a move. A person who is not a
    # member of the organisation is recorded as the actor through an imported person, so the history still says who did
    # it; a member is never named as the actor of an entry a bundle claims (the importer is recorded and the detail
    # names the original person). Every entry is marked as imported, with the importer and time, so it is never read as
    # an action taken in this project. The original address is kept in the detail only when the importer chose to.
    imported_at = datetime.now(UTC).isoformat()
    for ev in data.get("audit_events", []):
        if not (
            isinstance(ev.get("entity_type"), str) and isinstance(ev.get("action"), str) and isinstance(ev.get("entity_id"), str)
            and len(ev["entity_type"]) <= 50 and len(ev["action"]) <= 50 and len(ev["entity_id"]) <= 64
        ):
            continue
        original = ev.get("detail")
        detail = dict(original) if isinstance(original, dict) else {}
        actor_email = ev.get("actor_email") if isinstance(ev.get("actor_email"), str) else None
        origin: dict[str, Any] = {
            "original_actor_name": users.display_name_for(actor_email), "original_created_at": ev.get("created_at"),
            "imported_by": str(current_user.id), "imported_at": imported_at,
        }
        if users.choices.keep_original_email:
            origin["original_actor_email"] = actor_email
        detail["imported_from_bundle"] = origin
        log_event(
            db, entity_type=ev["entity_type"], entity_id=ev["entity_id"], action=ev["action"],
            actor_id=users.actor_id(actor_email, "History"), organization_id=organization_id, project_id=project.id,
            detail=detail,
        )

    if not get_effective_project_managers(db, project.id):
        db.add(UserProjectRole(user_id=current_user.id, project_id=project.id, role=ProjectRole.PROJECT_MANAGER))

    log_event(
        db, entity_type="project", entity_id=project.id, action="imported_from_bundle", actor_id=current_user.id,
        organization_id=organization_id, project_id=project.id,
        detail={"warning_count": len(warnings.messages), "records_with_approval_state": approved_count},
    )


def preview_project_people(
    db: Session, *, organization_id: UUID, zip_bytes: bytes, choices: PeopleChoices,
) -> list[PersonPreview]:
    """How each person a project bundle names would be resolved on import, without writing anything.

    Args:
        db: An active database session (read only).
        organization_id: The organisation the bundle would be imported into.
        zip_bytes: The uploaded bundle.
        choices: The importer's decisions so far.

    Returns:
        One entry per person; see `imported_people.classify_people`.

    Raises:
        HTTPException: 400 when the bundle is not a valid project bundle.
    """
    _manifest, data, _zf = _read_bundle(zip_bytes, PROJECT_BUNDLE_KIND)
    return classify_people(db, organization_id, data, choices)


def _export_group_managers(db: Session, group_id: UUID) -> list[dict[str, Any]]:
    """A project group's manager entries by portable key: a user by email, an organisation group or a group of the
    project by name."""
    out: list[dict[str, Any]] = []
    for entry in db.scalars(
        select(GroupManager).where(GroupManager.project_group_id == group_id).order_by(GroupManager.created_at, GroupManager.id)
    ):
        if entry.manager_user_id is not None:
            email = db.scalar(select(User.email).where(User.id == entry.manager_user_id))
            if email is not None:
                out.append({"type": "user", "email": email, "may_appoint": entry.may_appoint})
        elif entry.manager_org_group_id is not None:
            name = db.scalar(select(OrgGroup.name).where(OrgGroup.id == entry.manager_org_group_id))
            if name is not None:
                out.append({"type": "org_group", "name": name, "may_appoint": entry.may_appoint})
        elif entry.manager_project_group_id is not None:
            name = db.scalar(select(ProjectGroup.name).where(ProjectGroup.id == entry.manager_project_group_id))
            if name is not None:
                out.append({"type": "project_group", "name": name, "may_appoint": entry.may_appoint})
    return out


def _import_group_managers(
    db: Session, project: Project, groups: list[dict[str, Any]], warnings: BundleImportWarnings, actor_id: UUID | None,
) -> None:
    """Names the imported groups' managers once every group exists: an organisation group of the target organisation
    by name and a group of the project by name. A person is not named: like a group's members, a person is never given
    a right inside a project merely because an email matches (privilege escalation through an import), so the entry is
    reported and the group's managers can be named afterwards."""
    by_name = {
        g.name: g for g in db.scalars(
            select(ProjectGroup).where(ProjectGroup.project_id == project.id).order_by(ProjectGroup.name, ProjectGroup.id)
        )
    }
    org_groups = {
        g.name.strip().lower(): g for g in db.scalars(
            select(OrgGroup).where(OrgGroup.organization_id == project.organization_id).order_by(OrgGroup.name, OrgGroup.id)
        )
    }
    for item in groups:
        group = by_name.get(item["name"])
        if group is None:
            continue
        for manager in item.get("managers", []):
            kind = manager.get("type")
            if kind == "user":
                warnings.add(
                    f"The manager '{manager.get('email', '')}' of group '{group.name}' was not imported: "
                    "people are not named from a bundle."
                )
                continue
            columns: dict[str, UUID]
            if kind == "org_group":
                org_group = org_groups.get(str(manager.get("name", "")).strip().lower())
                if org_group is None:
                    warnings.add(
                        f"The manager group '{manager.get('name', '')}' of group '{group.name}' was not imported: "
                        "the group does not exist here."
                    )
                    continue
                columns = {"manager_org_group_id": org_group.id}
            elif kind == "project_group":
                sibling = by_name.get(str(manager.get("name", "")))
                if sibling is None:
                    continue
                columns = {"manager_project_group_id": sibling.id}
            else:
                continue
            db.add(GroupManager(project_group_id=group.id, may_appoint=bool(manager.get("may_appoint")), **columns))
            named = (
                PrincipalRef(type=PrincipalType.ORG_GROUP, id=columns["manager_org_group_id"]) if "manager_org_group_id" in columns
                else PrincipalRef(type=PrincipalType.PROJECT_GROUP, id=columns["manager_project_group_id"])
            )
            record_manager(
                db, GroupRef.of(db, group), "manager_added", named, may_appoint=bool(manager.get("may_appoint")),
                actor_id=actor_id, source=GroupSource.IMPORT,
            )


def _import_group_roles(
    db: Session, project: Project, group: ProjectGroup, entry: dict[str, Any], warnings: BundleImportWarnings,
    actor_id: UUID | None,
) -> None:
    """Grants an imported project group the module and custom roles its bundle entry lists, reporting one this
    deployment or organisation does not offer."""
    for role in entry.get("module_roles") or []:
        module_key, role_key = str(role.get("module_key", "")), str(role.get("role_key", ""))
        definition = get_module(module_key)
        if definition is None or not any(r.role_key == role_key and r.scope == "project" for r in definition.roles):
            warnings.add(f"The module role {role_key!r} of the group {group.name!r} was not imported: it is not available here.")
            continue
        db.add(ProjectGroupModuleRole(project_group_id=group.id, module_key=module_key, role_key=role_key))
        record_role(
            db, GroupRef.of(db, group), "module", granted=True, actor_id=actor_id, source=GroupSource.IMPORT,
            module_key=module_key, role_key=role_key,
        )
    for name in entry.get("custom_roles") or []:
        custom = db.scalar(select(CustomRoleDefinition).where(
            CustomRoleDefinition.organization_id == project.organization_id, CustomRoleDefinition.name == str(name),
            CustomRoleDefinition.scope == "project",
        ))
        if custom is None:
            warnings.add(f"The custom role {name!r} of the group {group.name!r} was not imported: it does not exist here.")
            continue
        db.add(ProjectGroupCustomRoleGrant(project_group_id=group.id, custom_role_id=custom.id))
        record_role(
            db, GroupRef.of(db, group), "custom", granted=True, actor_id=actor_id, source=GroupSource.IMPORT,
            custom_role_id=str(custom.id),
        )


def import_project_bundle(
    db: Session, *, organization_id: UUID, name: str, summary: str | None, zip_bytes: bytes, current_user: User,
    skip_files: bool = False, choices: PeopleChoices | None = None, by_token: bool = False,
) -> tuple[Project, list[str]]:
    """Creates a brand-new project in `organization_id` from an exported
    project bundle. Never merges into an existing project — a fresh project
    keeps unique_code/prefix collisions and partial-import states impossible.

    Args:
        choices: The importer's decisions about the people the bundle names (`services.imported_people`).
        by_token: Whether the request used a personal access token; module import hooks then leave out what a token
            may not change (`bundle_common.IMPORT_BY_TOKEN_INFO_KEY`).
        skip_files: Import without the bundle's files; honoured only while files cannot be stored
            (`services.files.resolve_bundle_files`).

    Returns:
        The new Project and a list of human-readable import warnings (e.g.
        user references that fell back to `current_user`).

    Raises:
        HTTPException: 403 (`uploads_disabled`) when the bundle has files, they cannot be stored and `skip_files`
            is not set; nothing is written.
    """
    _manifest, data, zf = _read_bundle(zip_bytes, PROJECT_BUNDLE_KIND)
    file_bytes_by_ref = read_bundle_files(zf)

    warnings = BundleImportWarnings()
    file_bytes_by_ref = resolve_bundle_files(
        db, organization_id, file_bytes_by_ref, skip_files=skip_files, warn=warnings.add,
    )
    users = UserResolver(db, current_user, warnings, organization_id=organization_id, data=data, choices=choices)
    project = new_project_from_bundle_data(db, organization_id, name, summary, data)
    db.add(project)
    db.flush()

    db.info[IMPORT_BY_TOKEN_INFO_KEY] = by_token
    try:
        apply_project_data(db, project, data, file_bytes_by_ref, current_user, users, warnings)
    finally:
        db.info.pop(IMPORT_BY_TOKEN_INFO_KEY, None)
    managed_grants.reconcile_project(db, project, actor=current_user)
    configuration_enforcement.sync_project(db, project, actor=current_user)

    db.commit()
    db.refresh(project)
    return project, warnings.messages
