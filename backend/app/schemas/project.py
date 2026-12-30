"""
Module: schemas.project

Request/response models for projects, stages, components, categories,
project groups, and project role assignments (C-G-04, C-G-07, C-G-08,
C-U-03, C-U-11).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.models.enums import (
    ProjectRole,
    ProjectRoleInheritanceMode,
    ProjectVisibility,
    StagePhaseKind,
    StageReviewResponseChoice,
)
from app.models.project import MAX_REPORT_NAME_LENGTH, Project, ProjectGroup, ProjectStage
from app.schemas.names import name_of

# The module-role grant-marker shape is defined in `schemas.org` (see `ModuleRoleGrantOut`) and imported
# here, as `orgs.py` imports `OrderMove` from this module.
from app.schemas.org import ModuleRoleGrantOut, ProjectModuleEnablementOut, ProjectModuleSubComponentOut
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.stage_workflow import UnavailablePhaseOut
from app.services.taxonomy import clean_name, clean_prefix

# Fixed, documented set of overridable terminology keys (C-C-03). Not a
# freeform key-value store — terminology only covers these nouns.
TERMINOLOGY_KEYS = {"project", "stage", "component", "category", "requirement", "change_request"}

# MIRROR_ROLE's companion role_inheritance_filter_role must be one of these; MEMBER is excluded because
# "any parent role -> MEMBER" is covered, more broadly, by MEMBER_ONLY mode (see ProjectRoleInheritanceMode).
_MIRROR_ROLE_ALLOWED_FILTERS = {ProjectRole.STAKEHOLDER, ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.PROJECT_MANAGER}


def _validate_role_inheritance_filter(mode: ProjectRoleInheritanceMode | None, filter_role: ProjectRole | None) -> None:
    """Shared MIRROR_ROLE/role_inheritance_filter_role invariant (see
    `Project.role_inheritance_filter_role`'s docstring) for both
    `ProjectCreate` and `ProjectUpdate`."""
    if mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
        if filter_role not in _MIRROR_ROLE_ALLOWED_FILTERS:
            raise ValueError(
                "role_inheritance_filter_role must be one of stakeholder, project_administrator, "
                "project_manager when role_inheritance_mode is mirror_role."
            )
    elif filter_role is not None:
        raise ValueError("role_inheritance_filter_role must not be set unless role_inheritance_mode is mirror_role.")


def _clean_report_name(value: str | None) -> str | None:
    """Normalises a Project report name: trimmed, blank stored as None.

    Args:
        value: The submitted name, or None.

    Returns:
        The trimmed name, or None when blank.

    Raises:
        ValueError: If it is longer than `MAX_REPORT_NAME_LENGTH` or holds a control character.
    """
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if len(value) > MAX_REPORT_NAME_LENGTH:
        raise ValueError(f"The report name must be at most {MAX_REPORT_NAME_LENGTH} characters.")
    if any(not ch.isprintable() for ch in value):
        raise ValueError("The report name must be plain text without control characters.")
    return value


class ProjectCreateModuleChoice(BaseModel):
    """What a new project's creator chose for one module: `enabled` (`None` leaves the module as it starts) and the
    parts to switch, by part key. Only a choice that differs from the starting state is sent."""

    enabled: bool | None = None
    sub_components: dict[str, bool] = {}


class ProjectCreationModulesRequest(BaseModel):
    """The project the Modules step of New project is shown for: the same template and parent choices as `ProjectCreate`."""

    organization_id: UUID
    template_project_id: UUID | None = None
    use_template: bool = True
    parent_project_id: UUID | None = None


class ProjectCreationModuleOut(ProjectModuleEnablementOut):
    """One module as a new project would start, with its parts (as `ProjectModuleSubComponentOut`)."""

    sub_components: list[ProjectModuleSubComponentOut] = []


class ProjectCreationModulesOut(BaseModel):
    """The Modules step of New project: `can_choose` is whether the creator will be allowed to switch modules in the
    project (without it the step is not offered and `modules` is empty); `modules` are the modules the organisation has on."""

    can_choose: bool
    modules: list[ProjectCreationModuleOut]


class ProjectCreate(BaseModel):
    organization_id: UUID
    name: Annotated[str, name_of(Project.name)]
    summary: str = ""
    #: Short display name for reports (`{{project_report_name}}`); blank means "use the project name".
    report_name: str | None = None
    template_project_id: UUID | None = None  # C-E-05: create from an existing template project
    #: With no `template_project_id`: `True` falls back to the organisation's default template (C-E-04), `False`
    #: creates a blank project even when a default exists ("None" in the New project form).
    use_template: bool = True
    #: With a template whose files cannot be stored (uploads disabled): create the project without them. Ignored
    #: while files can be stored, so the default is always to copy them.
    skip_files: bool = False
    # The project's short code. Required when the organisation's policy is manual assignment,
    # rejected when it is automatic (`services.codes.assign_project_code`).
    code: str | None = None
    terminology: dict[str, str] = {}
    is_template: bool = False
    # Always explicit, never inherited from a cloned template (see routers/projects.py::create_project): a
    # template that is org-wide visible must not make every project cloned from it org-wide too.
    visibility: ProjectVisibility = ProjectVisibility.ONLY_SPECIFIED
    # Hierarchical projects: see Project.parent_project_id/role_inheritance_mode's
    # docstrings and routers/projects.py::create_project for the two
    # authorization paths (org-level vs. parent-manage-only) this field enables.
    parent_project_id: UUID | None = None
    role_inheritance_mode: ProjectRoleInheritanceMode = ProjectRoleInheritanceMode.NONE
    role_inheritance_filter_role: ProjectRole | None = None
    # Whether this new project is itself eligible to be selected as a parent later (see
    # Project.can_be_parent). Not in the standard "New project" form (a settings-tab decision); present for
    # API/scripted use, e.g. seeding a project meant to gain children.
    can_be_parent: bool = False
    #: Module and part switches, by module key, applied after the template copy and the organisation defaults with the
    #: rules of the project's Modules administration screen (`services.module_switches`); an unknown key is a 404 and a
    #: switch the organisation or a hold refuses fails the whole create.
    modules: dict[str, ProjectCreateModuleChoice] = {}

    @field_validator("report_name")
    @classmethod
    def _validate_report_name(cls, value: str | None) -> str | None:
        """Trims the report name, storing blank as None, and rejects an over-long or control-character value."""
        return _clean_report_name(value)

    @field_validator("terminology")
    @classmethod
    def _validate_terminology_keys(cls, value: dict[str, str]) -> dict[str, str]:
        """Rejects any terminology key outside the fixed `TERMINOLOGY_KEYS` set (C-C-03)."""
        unknown = set(value) - TERMINOLOGY_KEYS
        if unknown:
            raise ValueError(f"Unknown terminology keys: {sorted(unknown)}. Allowed: {sorted(TERMINOLOGY_KEYS)}")
        return value

    @model_validator(mode="after")
    def _validate_role_inheritance_filter(self) -> ProjectCreate:
        _validate_role_inheritance_filter(self.role_inheritance_mode, self.role_inheritance_filter_role)
        return self


class ProjectOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    organization_id: UUID
    name: str
    code: str
    summary: str
    report_name: str | None = None
    created_at: datetime
    updated_at: datetime
    is_archived: bool = False
    is_template: bool = False
    allow_member_change_requests: bool = True
    # See `Project.
    # require_change_request_for_approved_links`/`exempt_from_org_link_lock`
    # model docstrings.
    require_change_request_for_approved_links: bool = False
    exempt_from_org_link_lock: bool = False
    # AI approval via MCP (docs/decisions.md) — project half of the
    # two-level opt-in gate. See `Project.allow_ai_approvals`'s model
    # docstring; both this and the organisation's own flag must be true.
    allow_ai_approvals: bool = False
    visibility: ProjectVisibility = ProjectVisibility.ONLY_SPECIFIED
    terminology: dict[str, str] = {}
    status_id: UUID
    # Both None unless the caller has effective view access to the parent: the visibility-boundary rule of
    # ProjectListItemOut's parent_project_id/parent_project_name (see routers/projects.py's _redact_parent).
    # This endpoint is require_project_view-gated, not manage-gated, so a viewer must not learn a hidden
    # parent's identity by fetching this project directly.
    parent_project_id: UUID | None = None
    parent_project_name: str | None = None
    role_inheritance_mode: ProjectRoleInheritanceMode = ProjectRoleInheritanceMode.NONE
    role_inheritance_filter_role: ProjectRole | None = None
    # Whether this project may be selected as a parent for other projects (see Project.can_be_parent). Never
    # redacted, unlike parent_project_id/parent_project_name: it says nothing about another project's identity.
    can_be_parent: bool = False
    # True when the organisation has locked project codes and the caller is not an organisation administrator, so the
    # code is shown read-only. Computed for the caller; the server enforces the lock regardless (`services.codes`).
    code_change_locked: bool = False


class ImportedPersonOut(BaseModel):
    """One person an import bundle names and how the import would resolve them (`POST /projects/import/preview`).

    `resolution` is `member` (matched by email), `reassigned` (the importer chose a member), `me` (the importer) or
    `stand_in` (an imported person is created or reused). `member_id` / `member_name` are set for the first two.
    """

    email: str
    display_name: str
    resolution: str
    member_id: UUID | None = None
    member_name: str | None = None


class ProjectImportPreview(BaseModel):
    """The people step of a project import: nothing has been written."""

    people: list[ImportedPersonOut]


class ProjectImportResult(BaseModel):
    """Outcome of importing a project bundle (`POST /projects/import`) —
    the new project plus any human-readable warnings about references
    (typically users) that couldn't be matched in the target deployment
    and were remapped/dropped instead, so data loss during import is
    visible rather than silent."""

    project: ProjectOut
    warnings: list[str] = []


class ProjectUpdate(BaseModel):
    """Project settings update (name/summary, C-U-13 toggle, C-E-05 template flag).

    `parent_project_id` uses Pydantic's `model_fields_set` to distinguish "not sent, leave unchanged" from
    "explicitly sent": `parent_project_id: None` is a legal value (detach from parent), so the router checks
    `"parent_project_id" in payload.model_fields_set` rather than `payload.parent_project_id is not None`.
    `role_inheritance_filter_role` needs no such handling: the router forces it to `None` whenever the
    resulting `role_inheritance_mode` is not `MIRROR_ROLE`, so a client never needs to clear it explicitly.
    """

    name: Annotated[str, name_of(Project.name)] | None = None
    # Changing the code is allowed only under manual assignment; references pasted elsewhere stop matching
    # once the code changes (`services.codes.change_project_code`).
    code: str | None = None
    summary: str | None = None
    #: Sent (even as null or blank) to set or clear the Project report name; absent leaves it unchanged
    #: (`model_fields_set`, as `parent_project_id`).
    report_name: str | None = None
    allow_member_change_requests: bool | None = None
    require_change_request_for_approved_links: bool | None = None
    exempt_from_org_link_lock: bool | None = None
    allow_ai_approvals: bool | None = None
    is_template: bool | None = None
    visibility: ProjectVisibility | None = None
    # Must belong to the project's own organisation (400 otherwise) — see
    # `routers/projects.py::update_project`.
    status_id: UUID | None = None
    parent_project_id: UUID | None = None
    role_inheritance_mode: ProjectRoleInheritanceMode | None = None
    role_inheritance_filter_role: ProjectRole | None = None
    can_be_parent: bool | None = None


    @field_validator("report_name")
    @classmethod
    def _validate_report_name(cls, value: str | None) -> str | None:
        """Trims the report name, storing blank as None, and rejects an over-long or control-character value."""
        return _clean_report_name(value)


class TerminologyUpdate(BaseModel):
    """Per-project terminology overrides (C-C-03)."""

    terminology: dict[str, str]

    @field_validator("terminology")
    @classmethod
    def _validate_keys(cls, value: dict[str, str]) -> dict[str, str]:
        """Rejects any terminology key outside the fixed `TERMINOLOGY_KEYS` set (C-C-03)."""
        unknown = set(value) - TERMINOLOGY_KEYS
        if unknown:
            raise ValueError(f"Unknown terminology keys: {sorted(unknown)}. Allowed: {sorted(TERMINOLOGY_KEYS)}")
        return value


class ProjectAncestorOut(BaseModel):
    """One entry in a project's ancestor chain (`GET /{id}/ancestors`) or a
    project's list of direct children — just enough to render a link/label,
    never more. See `list_projects`'s `parent_project_name`/`children`
    population for the visibility-boundary rule both of these share: never
    includes a project the caller can't view."""

    id: UUID
    name: str


class ProjectTreeNodeOut(BaseModel):
    """One node of `GET /projects/tree` — a project plus its accessible
    children, recursively. A node whose real parent isn't in the caller's
    accessible set is rendered as a root here rather than omitted or
    hinting at a hidden parent (see `routers/projects.py::project_tree`)."""

    id: UUID
    name: str
    organization_id: UUID
    is_archived: bool
    children: list[ProjectTreeNodeOut] = []


class ProjectMemberSourceAdd(BaseModel):
    source_project_id: UUID
    mirror_mode: ProjectRoleInheritanceMode = ProjectRoleInheritanceMode.MEMBER_ONLY
    mirror_filter_role: ProjectRole | None = None

    @model_validator(mode="after")
    def _validate_mirror_filter(self) -> ProjectMemberSourceAdd:
        # Unlike Project.role_inheritance_mode (where NONE is a meaningful choice for an ordinary project),
        # NONE makes no sense here: a member-source row's existence already means "grant something from this
        # source", and a no-op grant is just "don't create the row".
        if self.mirror_mode == ProjectRoleInheritanceMode.NONE:
            raise ValueError("mirror_mode must not be 'none' — remove the member source entirely instead.")
        _validate_role_inheritance_filter(self.mirror_mode, self.mirror_filter_role)
        return self


class ProjectMemberSourceOut(BaseModel):
    """One entry in a project's member-source list (`GET/POST/DELETE
    /{id}/member-sources`) — the other project this project consumes
    members from. See `models.project.ProjectMemberSource`'s docstring for
    why this is a receiving-side-owned list rather than a flag on the
    source, and for what `mirror_mode`/`mirror_filter_role` control."""

    source_project_id: UUID
    source_project_name: str
    mirror_mode: ProjectRoleInheritanceMode
    mirror_filter_role: ProjectRole | None = None


class MemberSourceProvenanceOut(BaseModel):
    """One reason a user has a given effective role — see
    `services.rbac.get_effective_project_members_with_provenance`'s
    docstring for exactly what `kind`/`via_project_id`/`via_mode` mean.

    `via_group_id`/`via_group_name` are populated for the `"direct_group"`/
    `"direct_org_group"`/`"direct_org_group_role"`/`"direct_project_ref"` kinds — the `ProjectGroup`
    (for `direct_group` and `direct_project_ref`) or `OrgGroup` (for `direct_org_group`/
    `direct_org_group_role`) that actually granted the role, so the UI can
    name it instead of only saying "via group".

    `required_by` names what requires the role of that group (`services.managed_grants`, for example a governance
    profile); `added_directly` is false when the group holds the role only because of it."""

    kind: str
    role: ProjectRole
    via_project_id: UUID | None = None
    via_project_name: str | None = None
    via_mode: ProjectRoleInheritanceMode | None = None
    via_group_id: UUID | None = None
    via_group_name: str | None = None
    required_by: list[str] = []
    added_directly: bool = True


class EffectiveMemberOut(BaseModel):
    """One user's effective access to a project, with full provenance
    (`GET /{id}/effective-members`, decision 10) — a user can have more
    than one source simultaneously (e.g. a direct grant plus an inherited
    one), so `sources` lists all of them rather than collapsing to one."""

    user_id: UUID
    display_name: str
    #: The person's handle in the project's organisation, without the `@`; null while the organisation hides handles.
    handle: str | None = None
    email: str
    effective_role: ProjectRole
    is_service_account: bool = False
    sources: list[MemberSourceProvenanceOut]
    # This user's project-scoped module-contributed role grants, filtered to currently enabled modules (a
    # disabled module's grant is filtered, not deleted), as `OrgUserOut.module_roles`.
    module_roles: list[ModuleRoleGrantOut] = []


class MaterializeResultOut(BaseModel):
    """Outcome of `POST /{id}/materialize-inherited-access` (decision 9) —
    which users/roles were newly created as direct grants, and which were
    skipped because they already held an equal-or-higher direct role."""

    created: list[dict[str, str]]
    skipped: list[dict[str, str]]


class ProjectMyRolesOut(BaseModel):
    """The caller's effective roles on one project (`GET /{project_id}/my-roles`)."""

    roles: list[ProjectRole]


class ProjectListItemOut(ProjectOut):
    """Project list view row (U-E-03): includes stage and role context."""

    current_stage_name: str | None = None
    current_stage_phase_name: str | None = None
    current_stage_phase_kind: StagePhaseKind | None = None
    my_roles: list[ProjectRole] = []
    is_favorite: bool = False
    organization_name: str = ""
    requirement_count: int = 0
    is_member: Literal[True] = True
    # Both None unless the caller has effective view access to the parent —
    # deliberately redacted for casual list/tile browsing, never a hint that
    # a hidden parent exists. See `list_projects`'s population logic.
    parent_project_name: str | None = None
    # Direct children only, filtered to ones the caller can view — no count
    # of hidden ones either, for the same reason.
    children: list[ProjectAncestorOut] = []


class UnjoinedProjectListItemOut(BaseModel):
    """Project list row for a project the caller administers the organisation of but holds no role in
    (`GET /projects?include_unjoined=true`). Identity only: no summary, counts, stage, status, dates of work or
    owners, so a wider list never carries project content (an organisation administrator may manage who has access
    but not read the project)."""

    id: UUID
    organization_id: UUID
    organization_name: str = ""
    name: str
    code: str
    is_archived: bool = False
    is_template: bool = False
    # The organisation administrator sees the true hierarchy of every project in their organisation.
    parent_project_id: UUID | None = None
    parent_project_name: str | None = None
    is_member: Literal[False] = False


class ModuleFilterOptionOut(BaseModel):
    """One choice of the project list's module filter: `value` is a module key, or `module:part` for one of its parts."""

    value: str
    label: str


class ProjectStageCreate(BaseModel):
    name: Annotated[str, name_of(ProjectStage.name)]
    workflow_id: UUID | None = None  # default: the project's default workflow


class ProjectStageUpdate(BaseModel):
    name: Annotated[str, name_of(ProjectStage.name)] | None = None  # absent keeps the name
    workflow_id: UUID | None = None  # moves the stage to the start of another workflow while it is still open
    #: Sent (even as null) to set or clear the owner reminded about the stage's phase schedule; absent leaves it unchanged.
    owner: PrincipalRef | None = None


class ProjectStageOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    project_id: UUID
    name: str
    workflow_id: UUID
    workflow_name: str = ""
    phase_id: UUID
    phase_name: str = ""
    phase_kind: StagePhaseKind
    sort_order: int
    is_current: bool
    approved_at: datetime | None = None
    completed_at: datetime | None = None
    completed_by: UUID | None = None
    review_deadline: datetime | None = None
    owner: PrincipalOut | None = None
    # Whether the caller may move the stage into or out of a locked phase (a project manager), so a picker can show
    # the locked phases as unavailable instead of failing after the choice; the server enforces it regardless.
    can_lock: bool = False
    # Whether the caller manages the project: may make every other move, set dates and complete the stage's requirements.
    # A caller with `can_lock` but not this may make only the moves into or out of a locked phase.
    can_manage: bool = False
    # Whether the caller may respond to the stage's open review (the stage is in a review status with a deadline and the
    # caller holds the stakeholder role), so the Project status page offers the response; the server enforces it regardless.
    can_respond_review: bool = False
    # The phases of the stage's workflow it cannot move to under the project's lifecycle (a kind the project turned off),
    # each with its reason; independent of `can_lock`.
    unavailable_phases: list[UnavailablePhaseOut] = []


class StageReviewDeadlineSet(BaseModel):
    review_deadline: datetime | None = None


class StageReviewResponseCreate(BaseModel):
    response: StageReviewResponseChoice
    comment: str | None = None


class StageReviewResponseOut(BaseModel):
    id: UUID
    stage_id: UUID
    user_id: UUID
    response: StageReviewResponseChoice
    comment: str | None = None
    responded_at: datetime


class _StructureNode(BaseModel):
    """The name and prefix a component or category is saved with, checked by one rule (`services.taxonomy`)."""

    name: str
    prefix: str | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return clean_name(value)

    @field_validator("prefix")
    @classmethod
    def _clean_prefix(cls, value: str | None) -> str | None:
        return None if value is None else clean_prefix(value)


class ComponentCreate(_StructureNode):
    """`prefix` omitted: the server suggests one from the name (`services.taxonomy.suggest_prefix`)."""


class ComponentUpdate(_StructureNode):
    """`prefix` omitted keeps the current one."""


class ComponentOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    project_id: UUID
    name: str
    prefix: str
    sort_order: int


class CategoryCreate(_StructureNode):
    """`prefix` omitted: the server suggests one from the name among the component's categories."""

    component_id: UUID


class CategoryUpdate(_StructureNode):
    """`prefix` omitted keeps the current one."""


class CategoryOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    project_id: UUID
    component_id: UUID
    name: str
    prefix: str
    sort_order: int


class CategoryMoveTo(BaseModel):
    """Moves a category under another component of the project."""

    component_id: UUID


class PrefixSuggestion(BaseModel):
    """A suggested prefix; empty when the name has no letter or digit."""

    prefix: str


class StructureComponentCounts(BaseModel):
    """What one component holds: its categories and the active requirements whose own component it is."""

    categories: int
    requirements: int


class StructureCountsOut(BaseModel):
    """What sits in each component and category of a project (see `services.taxonomy.structure_counts`).

    `categories` maps a category id to the active requirements whose own category it is."""

    components: dict[UUID, StructureComponentCounts]
    categories: dict[UUID, int]


class OrderMove(BaseModel):
    """Moves one item of a person-ordered list: one place `up` or `down`, or to a 1-based `position` among its siblings.

    Exactly one of the two is sent. A `position` is idempotent (a retried request leaves the same order), a direction is
    relative to the order at the time of the request. The schema cannot state the rule by itself, so it carries examples.
    """

    model_config = {"json_schema_extra": {"examples": [{"position": 1}, {"direction": "up"}]}}

    direction: Literal["up", "down"] | None = None
    position: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _exactly_one(self) -> OrderMove:
        if (self.direction is None) == (self.position is None):
            raise ValueError("Send either direction or position.")
        return self


class ProjectGroupCreate(BaseModel):
    """Creates a bare project group with no role at all (docs/decisions.md) — a group used
    to require a `role` up front (fixed for its whole lifetime, until it
    was made editable); it's now created empty and a role is a separate,
    explicit, independently-revocable grant added afterward via `POST
    /{project_id}/groups/{group_id}/roles`, symmetric with how `OrgGroup`
    (org groups) is already created bare."""

    name: Annotated[str, name_of(ProjectGroup.name)]


class ProjectGroupMemberAdd(BaseModel):
    user_id: UUID | None = None
    org_group_id: UUID | None = None
    # "This group's members = that project's own direct members" (see
    # `models.project.ProjectGroupMember.source_project_id`). Exactly one of the three fields must be set,
    # enforced by the DB check constraint and re-validated at the router, as the user_id/org_group_id pair.
    source_project_id: UUID | None = None


class HeldCustomRoleOut(BaseModel):
    """A custom role a group holds in a project."""

    id: UUID
    name: str


class ProjectGroupOut(BaseModel):
    id: UUID
    name: str
    # `roles` is computed from `ProjectGroupRole`, may be empty (a group with no grant yet) and is not
    # ordered or ranked; the frontend renders it as a `MultiSelectDropdown`, as `ProjectMembersTable`'s Role
    # column does for a user's roles.
    roles: list[ProjectRole]
    member_user_ids: list[UUID]
    member_org_group_ids: list[UUID]
    member_source_project_ids: list[UUID]
    module_roles: list[ModuleRoleGrantOut] = []
    custom_roles: list[HeldCustomRoleOut] = []
    # The names of what requires this group (`services.managed_grants`). While non-empty the group cannot be deleted
    # and its roles cannot be changed in the project; its members can.
    required_by: list[str] = []
    # False when the group's access in the project comes only from what requires it.
    added_directly: bool = True
    # How many managers (`services.group_managers`) the group has, so a screen that grants it a role can say so.
    manager_count: int = 0


class UserProjectRoleAssign(BaseModel):
    user_id: UUID
    role: ProjectRole


class OrgGroupProjectRoleAssign(BaseModel):
    """Body for `POST /{project_id}/group-roles` — the group-level
    counterpart to `UserProjectRoleAssign`, granting an organisation group a
    project role directly (`OrgGroupProjectRole`) rather than nesting it
    inside a `ProjectGroup`."""

    org_group_id: UUID
    role: ProjectRole


class OrgGroupProjectRoleSummaryOut(BaseModel):
    """One organisation group holding at least one direct `OrgGroupProjectRole`
    grant on this project (`GET /{project_id}/group-roles`) — the read
    counterpart `assign_group_project_role`/`revoke_group_project_role`
 never got, added in so a group granted a role via the Members section's add-
    control is actually visible and manageable afterward, not just
    grantable blind. `roles` aggregates every role this one group holds
    directly on this project into a single row, mirroring how
    `ProjectGroupOut.roles` already aggregates a project group's own
    `ProjectGroupRole` rows."""

    org_group_id: UUID
    org_group_name: str
    roles: list[ProjectRole]
    # Held here through a requirement (`services.managed_grants`): shown beside a locked group.
    module_roles: list[ModuleRoleGrantOut] = []
    custom_roles: list[HeldCustomRoleOut] = []
    required_by: list[str] = []
    # False when the group's access in the project comes only from what requires it.
    added_directly: bool = True
    locked_roles: list[ProjectRole] = []


class ProjectGroupRoleAssign(BaseModel):
    """Body for `POST /{project_id}/groups/{group_id}/roles` — grants
    a project group one more role, directly, as its own independently-
    revocable `ProjectGroupRole` row. No `org_group_id`/`project_group_id`
    field needed here unlike `OrgGroupProjectRoleAssign`: the target group
    is already named by the URL's own `{group_id}` path segment, and (unlike
    an org group, which could belong to any project's organisation) a
    `ProjectGroup` already belongs to exactly one project by construction —
    no cross-tenant check is needed for this endpoint the way `assign_group_
    project_role` needs one for `org_group_id`."""

    role: ProjectRole


class GroupRoleOptionOut(BaseModel):
    """A module or custom role that a project group can be given."""

    kind: Literal["module", "custom"]
    key: str
    label: str


class GroupRoleOptionsOut(BaseModel):
    """The module and custom roles offered for the project's groups, and whether the caller may grant custom roles."""

    options: list[GroupRoleOptionOut]
    may_grant_custom_roles: bool


class UserProjectRoleAssignByEmail(BaseModel):
    """Adds a project member by email — may resolve to an existing account
    (in or outside the project's organisation) or, if
    `Organization.external_user_policy` permits, a brand-new invited
    account. See `routers/projects.py::assign_project_role_by_email`."""

    email: EmailStr
    role: ProjectRole


class AssignByEmailOut(BaseModel):
    """Outcome of `assign_project_role_by_email` — the frontend shows a
    different message for each:
      - "added": an existing account was granted the role immediately.
      - "invited": a new account has no account yet; an email with a
        signup link was sent, and the role is granted once they sign up.
      - "sso_provisioned": the target org is SSO-only, so the account and
        role were both created immediately; the invitee just needs to sign
        in via SSO to start using it.
    """

    outcome: str


class PendingInviteOut(BaseModel):
    """A project's outstanding (not-yet-accepted) `PendingInvite`: the list shape of the "resend a stalled
    invite" feature (docs/decisions.md). Standard (non-SSO) `PendingInvite` flow only; an `sso_only` org's
    invitees are provisioned immediately by `services.invites.provision_sso_invite` and get no row here.

    `status` is computed at read time (`expires_at` vs now), not stored: an expired invite is still listed
    and resendable, since resending an expired one is the purpose of the endpoint.
    """

    id: UUID
    email: str
    role: ProjectRole
    status: Literal["pending", "expired"]
    created_at: datetime
    expires_at: datetime


class StageProgressOut(BaseModel):
    """A single project stage's requirement-completion progress, for the
    dashboard's per-stage progress bars."""

    stage_id: UUID
    name: str
    phase_name: str
    phase_kind: StagePhaseKind
    requirement_count: int
    completed_percent: float


class RecordTypeCountOut(BaseModel):
    """One record type's share of the overview's total (`services.record_counts`)."""

    type: str
    label: str
    count: int


class ProjectMetricsOut(BaseModel):
    """Project overview dashboard metrics (U-P-05).

    `requirements_by_status`/`stage_progress` back the dashboard's chart views; they group by the project's
    status/stage model rather than a "release version" concept, since ReqTrackManager tracks requirement
    lifecycle status and project stages, not parallel release versions (see docs/decisions.md).

    `file_count` is the requirement's listed metric ("number of files in project, if files are implemented"):
    distinct `FileAsset` rows attached to a requirement in this project, not organisation-wide shared
    resources (which are not scoped to a single project).
    """

    requirement_count: int
    requirement_completed_percent: float
    change_requests_proposed: int
    change_requests_approved: int
    change_requests_rejected: int
    file_count: int = 0
    requirements_by_status: dict[str, int] = {}
    stage_progress: list[StageProgressOut] = []
    # How many projects the counts cover (1 unless the request widened the scope; stage progress is always the project's own).
    scope_project_count: int = 1
    # Every readable record type's count (largest first) and their sum; types the caller cannot read are absent.
    records_by_type: list[RecordTypeCountOut] = []
    record_total: int = 0
