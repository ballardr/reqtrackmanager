"""
Module: schemas.org

Request/response models for organisations, organisation users and organisation groups (C-U-01, C-U-04,
C-U-05, C-U-08).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.code_rules import ABSOLUTE_MAX_CODE_LENGTH
from app.models.enums import ExternalUserPolicy, OrgRole, ProjectRole
from app.services.branding import FOOTER_POSITIONS
from app.services.report_colours import palette_problems


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1)
    # `None` means the caller did not specify and resolves to every module's `default_selected` org-creation
    # choice (`app.modules.registry.run_on_org_created_hooks`); an explicit list (including `[]`) is used
    # as given. See `GET /orgs/creation-choices` for the options.
    module_choice_keys: list[str] | None = None

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        """Rejects a whitespace-only name (`min_length` alone blocks only an empty string). A blank name would
        reduce `DELETE /orgs/{id}`'s "type the exact name to confirm" gate (`OrganizationDeleteConfirm`) to
        comparing two empty strings, removing the guard against a stray click."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Organisation name cannot be blank.")
        return stripped


class OrgCreationChoiceOut(BaseModel):
    """One `app.modules.registry.OrgCreationChoiceOption`, as returned by
    `GET /orgs/creation-choices` for the org-creation form to render
    generically — see that dataclass's own docstring for field meanings."""

    key: str
    group_label: str
    label: str
    description: str
    default_selected: bool


class OrganizationRename(BaseModel):
    """Renames an organisation (`PUT /orgs/{id}/name`) — the org's display
    name is otherwise only ever set once, at creation (`OrganizationCreate`)."""

    name: str = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        """Same non-blank guard as `OrganizationCreate.name` — see that
        validator's docstring for why a blank name specifically breaks the
        `DELETE /orgs/{id}` confirmation gate."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Organisation name cannot be blank.")
        return stripped


class OrganizationDeleteConfirm(BaseModel):
    """Safety gate for `DELETE /orgs/{id}`: the caller must type the
    organisation's exact current name, the same "type the name to confirm"
    pattern used by other tools for irreversible actions — this one
    permanently destroys every project/requirement/change request/file the
    organisation owns, with no archive or undo, so a stray click alone must
    never be enough."""

    confirm_name: str


class CodePolicyOut(BaseModel):
    """How the organisation's project codes are formed (`code_rules.CodePolicy`)."""

    kind: Literal["letters", "digits", "alphanumeric"]
    min_length: int
    max_length: int
    assignment: Literal["auto", "manual"]
    # Only an organisation administrator may change a code after creation.
    locked: bool = False


class OrgCodePolicyUpdate(CodePolicyOut):
    """Replaces the organisation's project-code policy and the enforce-everywhere switch.
    Existing project codes are never rewritten."""

    enforce_code_everywhere: bool = False


class OrgCodeUpdate(BaseModel):
    """Sets the organisation's own code (the qualifier of organisation-scoped record codes)."""

    code: str = Field(min_length=1, max_length=ABSOLUTE_MAX_CODE_LENGTH)


class CodedRecordOut(BaseModel):
    """The record a qualified code names (`GET /orgs/{id}/records/by-code/{code}`)."""

    artefact_type: str
    id: UUID
    project_id: UUID | None
    qualified_code: str
    label: str
    alias_state: str | None = None


class ReportColourOut(BaseModel):
    """One named colour of a report colour scheme."""

    name: str
    colour: str


class ReportColourIn(BaseModel):
    """One named colour of a report colour scheme, as sent (checked as a whole by `palette_problems`)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=24)
    colour: str = Field(max_length=12)


class OrganizationOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    name: str
    # Readable by every org member: the project form and the record-code display rule need
    # them (`services.codes`, `Organization.project_code_policy`).
    code: str = ""
    project_code_policy: CodePolicyOut | None = None
    enforce_code_everywhere: bool = False
    created_at: datetime
    logo_file_id: UUID | None = None
    default_template_project_id: UUID | None = None
    login_background_file_id: UUID | None = None
    slug: str | None = None
    is_active: bool = True
    disabled_at: datetime | None = None
    accent_color_hex: str | None = None
    #: The organisation's logo band colour (`None` = follow the platform value).
    logo_band_color_hex: str | None = None
    #: The organisation's title colour on the band (`None` = follow the platform value, then automatic).
    logo_band_text_color_hex: str | None = None
    #: Where the footer of this organisation's sign-in page sits (`None` = follow the platform value).
    footer_position: str | None = None
    #: The organisation's report accent colour (`None` = follow the UI accent) and whether its logo is on reports.
    report_accent_color_hex: str | None = None
    report_include_logo: bool = True
    #: The organisation's named report colours (`None` = none set); see `services.report_colours`.
    report_colour_scheme: list[ReportColourOut] | None = None
    header_title: str | None = None
    email_footer_company_name: str | None = None
    email_footer_website: str | None = None
    email_footer_address: str | None = None
    # Readable by any org member (other org policy toggles are `ORG_ADMIN`-only in `OrgAdvancedSettingsOut`)
    # because a project manager who is not an org admin needs it to render their project's settings. See
    # `Organization.force_require_change_request_for_approved_links`.
    force_require_change_request_for_approved_links: bool = False
    # Readable by any org member for the same reason: a project manager configuring a project's
    # `allow_ai_approvals` needs to know whether the org side of the gate is on, or the toggle would be a
    # no-op. See `Organization.allow_ai_approvals`.
    allow_ai_approvals: bool = False
    #: Whether the organisation may store new files (the operator's switch for this tenant; the deployment-wide switch
    #: is `GET /system/branding`). Readable by every member so upload controls can explain themselves.
    file_uploads_enabled: bool = True


class OrgStorageOut(BaseModel):
    """An organisation's storage rules and usage (`GET /orgs/{id}/storage`).

    Attributes:
        file_uploads_enabled: The organisation's own switch.
        deployment_uploads_enabled: The deployment-wide switch, which takes precedence.
        storage_quota_bytes: The organisation's own limit; None means it follows the server default.
        storage_quota_unlimited: The organisation has no limit, whatever the server default.
        default_storage_quota_bytes: The server default limit; None means none.
        effective_quota_bytes: The limit that applies (own, else default), or None.
        quota_source: "organization", "server" or None.
        used_bytes: Stored files plus stored report-run outputs.
        file_count: The number of stored files.
        warning: True when usage is at or above the warning level of the effective limit.
        can_edit: Whether the caller may change the rules (server administrator or Platform subscription manager).
    """

    file_uploads_enabled: bool
    deployment_uploads_enabled: bool
    storage_quota_bytes: int | None
    storage_quota_unlimited: bool
    default_storage_quota_bytes: int | None
    effective_quota_bytes: int | None
    quota_source: str | None
    used_bytes: int
    file_count: int
    warning: bool
    can_edit: bool


class OrgStorageUpdate(BaseModel):
    """The storage rules a Platform subscription manager or server administrator sets for an organisation.

    Attributes:
        file_uploads_enabled: Whether the organisation may store new files.
        storage_quota_bytes: The organisation's own limit in bytes; None follows the server default.
        storage_quota_unlimited: No limit, whatever the server default; `storage_quota_bytes` is then ignored.
    """

    file_uploads_enabled: bool
    storage_quota_bytes: int | None = Field(default=None, ge=0)
    storage_quota_unlimited: bool = False


class OrgWorkLimitOut(BaseModel):
    """An organisation's limit on heavy work and what it is running (`GET /orgs/{id}/work-limit`).

    Attributes:
        work_limit: The organisation's own limit; None means it follows the server default.
        work_limit_unlimited: The organisation has no limit, whatever the server default.
        default_work_limit: The server default; None means none.
        effective_limit: The limit that applies, or None.
        limit_source: "organization", "server" or None.
        running: Heavy operations at work now, in requests and in the background.
        waiting: Background files waiting for their turn.
        refused_last_day: Requests refused in the last 24 hours because the organisation was at its limit.
        can_edit: Whether the caller may change the limit (server administrator or Platform subscription manager).
    """

    work_limit: int | None
    work_limit_unlimited: bool
    default_work_limit: int | None
    effective_limit: int | None
    limit_source: str | None
    running: int
    waiting: int
    refused_last_day: int
    can_edit: bool


class OrgWorkLimitUpdate(BaseModel):
    """The limit on heavy work a Platform subscription manager or server administrator sets for an organisation.

    Attributes:
        work_limit: Heavy operations it may run at once; None follows the server default.
        work_limit_unlimited: No limit, whatever the server default; `work_limit` is then ignored.
    """

    work_limit: int | None = Field(default=None, ge=1, le=1000)
    work_limit_unlimited: bool = False


class OrgImportResult(BaseModel):
    """Outcome of importing an organisation bundle (`POST /orgs/import`) —
    the new organisation plus any human-readable warnings (unmatched user
    references remapped/invited instead, an sso_only source config that
    wasn't carried over, etc.), so nothing lost during import is silent."""

    organization: OrganizationOut
    warnings: list[str] = []


class MergeConflictOut(BaseModel):
    """One project or report template in an org bundle whose name collides
    with something the target organisation already has
    (`services.org_export.detect_merge_conflicts`). `id` is the exact key
    `OrgMergeRequest.resolutions` must supply a resolution for."""

    id: str
    kind: str
    name: str
    existing_id: UUID


class OrgMergePreviewResult(BaseModel):
    """Response of `POST /orgs/{id}/import/preview`: every conflict this
    bundle has against this organisation. An empty list means the bundle
    can be merged in with no resolutions needed."""

    conflicts: list[MergeConflictOut] = []


class OrgMergeResult(BaseModel):
    """Outcome of `POST /orgs/{id}/import/merge`: human-readable warnings (as `OrgImportResult`) plus counts of
    what happened to each conflicting and non-conflicting project and report template.

    `extra="allow"` is required: the `summary` dict from `services.org_export.merge_org_bundle` carries
    "whatever each registered module's own `ModuleOrgBundleHooks.summarize_merge` contributes" (e.g.
    Compliance's `compliance_standards_imported`/`compliance_standards_skipped`), and the router builds this
    model via `OrgMergeResult(warnings=warnings, **summary)`. Without it Pydantic silently drops any key not
    declared below, so a module's merge counts would never reach the API response."""

    model_config = ConfigDict(extra="allow")

    warnings: list[str] = []
    projects_imported: int
    projects_skipped: int


_HEX_COLOR_PATTERN = r"^#[0-9a-fA-F]{6}$"


class OrgBrandingUpdate(BaseModel):
    """Sets (or clears, with a null value) this organisation's UI accent
    colour, header wordmark override, and outgoing-email footer identity
    (`email_footer_*`). All fall back to the platform default
    (`ServerSettings`) when null. A partial update: a field not sent is left
    as it is, a field sent as null is cleared."""

    accent_color_hex: str | None = Field(default=None, pattern=_HEX_COLOR_PATTERN)
    logo_band_color_hex: str | None = Field(default=None, pattern=_HEX_COLOR_PATTERN)
    logo_band_text_color_hex: str | None = Field(default=None, pattern=_HEX_COLOR_PATTERN)
    footer_position: str | None = None
    header_title: str | None = Field(default=None, max_length=100)
    email_footer_company_name: str | None = Field(default=None, max_length=255)
    email_footer_website: str | None = Field(default=None, max_length=500)
    email_footer_address: str | None = Field(default=None, max_length=2000)
    #: Sent only when set: a client that does not know these leaves the report look as it is.
    report_accent_color_hex: str | None = Field(default=None, pattern=_HEX_COLOR_PATTERN)
    report_include_logo: bool | None = None
    #: Sent only when set: the organisation's named report colours (`[]` clears them).
    report_colour_scheme: list[ReportColourIn] | None = None

    @field_validator("report_colour_scheme")
    @classmethod
    def _valid_scheme(cls, value: list[ReportColourIn] | None) -> list[ReportColourIn] | None:
        if value is not None:
            problems = palette_problems([e.model_dump() for e in value], "report_colour_scheme")
            if problems:
                raise ValueError(problems[0][1])
        return value

    @field_validator("footer_position")
    @classmethod
    def _known_footer_position(cls, value: str | None) -> str | None:
        if value is not None and value not in FOOTER_POSITIONS:
            raise ValueError("Unknown footer position.")
        return value

    @field_validator("header_title", "email_footer_company_name", "email_footer_website", "email_footer_address")
    @classmethod
    def _blank_means_unset(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            return None
        return value


class DefaultTemplateUpdate(BaseModel):
    """Sets or clears the organisation's default template project (C-E-04)."""

    project_id: UUID | None


class OrgAdvancedSettingsOut(BaseModel):
    """Per-organisation SMTP override, Personal Access Token lifetime-cap,
    self-signup, and external-user settings — see `Organization` model
    docstring and docs/decisions.md. SSO group→role mapping used to live
    here too (`sso_group_mappings`); it's now a per-`OrgGroup` property
    (`OrgGroup.granted_org_role`, alongside `idp_synced_group_name`) —
    managed via the org groups
    endpoints, not this one."""

    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_username: str | None = None
    smtp_use_tls: bool = True
    pat_max_lifetime_days: int | None = None
    report_output_retention_days: int | None = None
    #: Age in days after which an unused imported person is offered for removal; `None` never offers one.
    imported_person_retention_days: int | None = None
    report_file_name: str | None = None
    #: The report look the Configuration section sets (the accent and logo are on the Branding page).
    report_footer_text: str | None = None
    report_include_cover_page: bool = False
    report_chapters_per_component: bool = True
    #: Read-only: the platform default and ceiling the organisation's own value sits between.
    report_output_default_retention_days: int = 7
    report_output_max_retention_days: int = 30
    require_2fa: bool = False
    allow_self_signup: bool = False
    auto_accept_email_domain: str | None = None
    external_user_policy: ExternalUserPolicy = ExternalUserPolicy.DISABLED
    allow_relaxed_child_project_creation: bool = True
    force_require_change_request_for_approved_links: bool = False
    allow_ai_approvals: bool = False
    allow_imported_approval_state: bool = True


class OrgAdvancedSettingsUpdate(BaseModel):
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    pat_max_lifetime_days: int | None = Field(default=None, ge=1, le=3650)
    report_output_retention_days: int | None = Field(default=None, ge=1, le=3650)
    imported_person_retention_days: int | None = Field(default=None, ge=1, le=3650)
    report_file_name: str | None = Field(default=None, max_length=200)
    #: Sent only when set: a client that does not know these leaves the report look as it is.
    report_footer_text: str | None = Field(default=None, max_length=500)
    report_include_cover_page: bool | None = None
    report_chapters_per_component: bool | None = None
    require_2fa: bool = False
    allow_self_signup: bool = False
    auto_accept_email_domain: str | None = Field(default=None, max_length=255)
    external_user_policy: ExternalUserPolicy = ExternalUserPolicy.DISABLED
    allow_relaxed_child_project_creation: bool = True
    force_require_change_request_for_approved_links: bool = False
    allow_ai_approvals: bool = False
    allow_imported_approval_state: bool = True


class NavGroupOut(BaseModel):
    """Wire shape of `app.modules.registry.NavGroup`: the page group a navigation entry belongs to."""

    model_config = {"from_attributes": True}

    key: str
    label: str
    order: int = 0


class ManifestNavEntryOut(BaseModel):
    """Wire shape of one `app.modules.registry.ModuleNavEntry` — one of a
    Tier A module's `additional_nav_entries` (Context & Strategy
). `model_config`'s `from_attributes=True` lets
    `ModuleFrontendManifestOut(**vars(manifest))` (below) construct this
    list directly from the dataclass's own tuple of `ModuleNavEntry`
    instances, without every call site needing to convert them by hand."""

    model_config = {"from_attributes": True}

    nav_label: str
    nav_path: str
    nav_icon: str = "puzzle"
    sub_component: str | None = None
    sub_components_any: list[str] = []
    group: NavGroupOut | None = None


class ModuleFrontendManifestOut(BaseModel):
    """Wire shape of `app.modules.registry.ModuleFrontendManifest` (including Tier C/`"federated"`) — see that dataclass's docstring for what
    each field means.
    Only ever constructed from `app.modules.registry.get_frontend_manifest`'s
    return value, never a raw `ModuleDefinition.frontend_manifest`, so a
    Tier B entry whose `frame_url` origin isn't allowlisted, or a Tier C
    entry declared by a first-party module, never reaches the frontend at
    all (that function returns `None` for either, and the containing
    `OrgModuleOut.frontend_manifest`/`ModuleNavEntryOut.frontend_manifest` is
    simply omitted)."""

    tier: str
    nav_label: str
    nav_path: str
    frame_url: str | None = None
    remote_entry_url: str | None = None
    exposed_module: str | None = None
    additional_nav_entries: list[ManifestNavEntryOut] = []
    nav_icon: str = "puzzle"
    nav_sub_component: str | None = None
    nav_sub_components_any: list[str] = []
    nav_group: NavGroupOut | None = None


class OrgModuleOut(BaseModel):
    """A single module's state as seen by an org admin: the registry's static description combined with this
    organisation's effective entitlement/enablement (`app.modules.registry.is_module_entitled`/
    `is_module_enabled`).

    Non-entitled modules are included, not filtered out: the org admin's Modules UI shows them unavailable
    with an explanatory note (the frontend does this, not this schema or endpoint).

    `enabled` is the hard floor: `False` means no project of this organisation may use the module.
    `default_project_enabled` is a separate tier, meaningful only when `enabled` is `True`: whether a project
    gets the module on or off by default absent its own override; a project's `ProjectModuleEnablement` may
    diverge in either direction. See `app.models.module.OrganizationModuleEnablement`.
    """

    module_key: str
    name: str
    description: str
    version: str
    implemented: bool
    entitled: bool
    enabled: bool
    default_project_enabled: bool
    default_enabled: bool
    frontend_manifest: ModuleFrontendManifestOut | None = None


class OrgModuleRoleKey(BaseModel):
    """An organisation-level module role, by module and role key."""

    module_key: str
    role_key: str


class OrgAccessOut(BaseModel):
    """What the caller may manage in an organisation (`GET /orgs/{id}/my-access`), so organisation administration can
    offer a person who is not an administrator the sections their delegated rights reach.

    Attributes:
        is_org_admin: Whether the caller is an organisation administrator.
        permissions: The administrative permissions the caller holds at organisation scope.
        module_roles: The organisation-level module roles the caller holds or satisfies.
    """

    is_org_admin: bool
    permissions: list[str]
    module_roles: list[OrgModuleRoleKey]


class OrgEnabledModuleOut(BaseModel):
    """One module the organisation can currently use (`GET /orgs/{id}/enabled-modules`): the lean, read-only shape any
    organisation member uses to decide which module sections to offer, as `ModuleNavEntryOut` does for a project.

    Unlike `OrgModuleOut` (the administrator's bookkeeping view) it lists only modules the organisation is entitled
    to and has enabled, and carries no description, version or manifest.
    """

    module_key: str
    # Keys of this module's sub-components that are off for the organisation; a section tied to one is not offered.
    disabled_sub_components: list[str] = []


class ModuleNavEntryOut(BaseModel):
    """One currently-*enabled* module's nav-facing summary (`GET /projects/{id}/enabled-modules`) — unlike `OrgModuleOut`
    (an org-admin bookkeeping view that deliberately includes non-entitled/
    disabled modules, greyed out), this is the lean, read-only shape any
    project member uses to render module nav entries/routes, so a
    disabled/non-entitled module is simply absent rather than included in
    some disabled state a plain nav rail has no use for."""

    module_key: str
    name: str
    frontend_manifest: ModuleFrontendManifestOut | None = None
    # Keys of this module's sub-components that are off for the project; the nav rail hides every entry whose
    # `sub_component` is listed here.
    disabled_sub_components: list[str] = []


class ModuleFrameTokenOut(BaseModel):
    """A freshly-minted Tier B `<ModuleFrame>` token (`POST /orgs/{id}/modules/{module_key}/frame-token` / `POST
    /projects/{id}/modules/{module_key}/frame-token`) — see `app.security.
    create_module_frame_token`'s docstring for what it's scoped to and why."""

    token: str
    expires_in_minutes: int


class OrgModuleEnablementUpdate(BaseModel):
    """Sets an organisation's own explicit choices for one module: the hard floor (`enabled`) and,
    independently, the default a project of this organisation gets absent its own override
    (`default_project_enabled`). Rejected (403) by the endpoint if the organisation is not entitled to the
    module (see `routers.orgs.update_org_module_enablement`).

    `default_project_enabled` is optional: `None` leaves it untouched on an existing row, or defaults it to
    `enabled` on a new one. One combined endpoint serves both of the module's org-tier settings because they
    belong to the same "this org's settings for this module" row and a UI plausibly sets both from one form."""

    enabled: bool
    default_project_enabled: bool | None = None


class ProjectModuleEnablementOut(BaseModel):
    """One module's state as seen by one project: `GET`/`PUT /projects/{id}/modules/{module_key}`, the
    project-tier sibling of `OrgModuleOut`, in the same `registry default -> org default -> project override`
    stack `ProjectModuleSubComponentOut` uses for sub-components.

    Returns the effective state alongside the organisation's default and whether this project has its own
    override, not a flat boolean, so the frontend can render "using org default: X" vs "overridden to: Y"
    (`docs/ux-style-guide.md`'s "platform-default override visibility" principle).

    `org_default_enabled` is `OrganizationModuleEnablement.default_project_enabled` ("what would this project
    get absent its own override"), not the hard `enabled` floor. `org_hard_enabled` is that floor
    (`app.modules.registry.is_module_enabled`: entitlement AND the organisation's `enabled`), surfaced
    separately so the frontend can tell "off because the organisation defaults it off, a project may still opt
    in" from "off because the organisation hard-disabled it, no override helps", and disable the "turn on"
    direction of its toggle only in the latter case, with an explanatory hint (as the org admin Modules page's
    `moduleNotEntitledHint`/`moduleNotImplementedHint`).

    `kept_on_by` names what keeps the module on in this project (`kept_on_label` says what those are), so its
    switch cannot be turned off; empty when the project's own switch decides. `required_by` names what asks for the
    module to be on without keeping it on (`required_by_label` says what those are), so switching it off is allowed and
    leaves a requirement unmet.
    """

    module_key: str
    name: str
    effective_enabled: bool
    org_default_enabled: bool
    org_hard_enabled: bool
    has_project_override: bool
    project_override_enabled: bool | None = None
    kept_on_by: list[str] = []
    kept_on_label: str | None = None
    required_by: list[str] = []
    required_by_label: str | None = None


class ProjectModuleEnablementUpdate(BaseModel):
    """Sets a project's own explicit override of whole-module enablement —
    see `routers.projects.module_roles.update_project_module_enablement`.
    Symmetric *against the organisation's `default_project_enabled` value*
    (Decided by: User): a project admin's own choice always wins over that
    default in either direction, but only within the organisation's own
    `enabled=True` floor — the endpoint rejects `enabled=True` here outright
    (400) when the organisation has hard-disabled the module."""

    enabled: bool


class ModuleSubComponentOut(BaseModel):
    """One sub-component `module_key` declares, with this organisation's state for it:
    `GET`/`PUT /orgs/{id}/modules/{module_key}/subcomponents[/{subcomponent_key}]`, mirroring `OrgModuleOut`'s
    two levers one level down.

    `default_enabled` is the registry's default; `enabled` is the org's hard floor (and the effective state for
    org-scoped artefacts); `default_project_enabled` is the value copied into new projects. `has_org_override`
    is whether the org has its own row at all. `blocked_by` names the sub-components it requires that are not in
    effect for the organisation, so it has no effect until they are; empty when nothing blocks it.
    """

    module_key: str
    subcomponent_key: str
    name: str
    default_enabled: bool
    enabled: bool
    default_project_enabled: bool
    has_org_override: bool
    blocked_by: list[str] = []


class ModuleSubComponentDefaultUpdate(BaseModel):
    """Sets an organisation's own levers for one sub-component — see
    `routers.orgs.update_org_module_subcomponent_default`.
    `default_project_enabled` of `None` leaves an existing row's value
    untouched, or matches `enabled` on a new row (same rule as
    `OrgModuleEnablementUpdate`)."""

    enabled: bool
    default_project_enabled: bool | None = None


class ProjectModuleSubComponentOut(BaseModel):
    """One sub-component `module_key` declares, as seen from one project
    (Platform Foundations) — `GET`/`PUT /projects/
    {id}/modules/{module_key}/subcomponents[/{subcomponent_key}]`.

    `org_default_enabled` is the org's `default_project_enabled` (what a
    new project gets); `org_hard_enabled` is the org's hard floor (whole
    module and this sub-component both on) — `False` means no project
    value can turn it on. Mirrors `ProjectModuleEnablementOut`. `blocked_by` names the sub-components it requires
    that are not in effect in the project, so it has no effect until they are; empty when nothing blocks it.
    `kept_on_by` and `kept_on_label` are as on `ProjectModuleEnablementOut`.
    """

    module_key: str
    subcomponent_key: str
    name: str
    effective_enabled: bool
    org_default_enabled: bool
    org_hard_enabled: bool
    has_project_override: bool
    project_override_enabled: bool | None = None
    blocked_by: list[str] = []
    kept_on_by: list[str] = []
    kept_on_label: str | None = None
    required_by: list[str] = []
    required_by_label: str | None = None


class ProjectModuleSubComponentEnablementUpdate(BaseModel):
    """Sets a project's own explicit override for one sub-component of a
    module — see `routers.projects.module_roles.
    update_project_module_subcomponent_enablement`."""

    enabled: bool


class ModuleUseOut(BaseModel):
    """Who actively uses a module, or one of its parts, in an organisation
    (`GET /orgs/{id}/modules/{module_key}/use-summary`): the number of active projects it is in effect in, and the
    names of what keeps it on in some of them (`kept_on_label` says what those are) and of what asks for it to be on
    without keeping it on (`required_by_label` says what those are)."""

    project_count: int
    kept_on_by: list[str] = []
    kept_on_label: str | None = None
    required_by: list[str] = []
    required_by_label: str | None = None


class ModuleUseLossOut(BaseModel):
    """One organisation that actively uses a module a server-level change would switch off for it.
    `project_count` is given only to a caller who administers that organisation."""

    organization_id: UUID
    organization_name: str
    module_key: str
    module_name: str
    project_count: int | None = None


class ModuleUseLossesOut(BaseModel):
    """The active use a server-level change would end, by organisation and module name."""

    losses: list[ModuleUseLossOut]


class ModuleRoleDefinitionOut(BaseModel):
    """One available module-contributed role (`GET /orgs/{id}/module-roles` / `GET /projects/{id}/module-roles`).
    Only roles of an effectively enabled module are returned (`app.modules.registry.list_enabled_module_roles`),
    so a disabled or non-entitled module's role is absent, as the frontend renders what is returned; unlike the
    modules list there is no disabled state for a role option, only present or absent.

    Defined once here, not in `schemas/project.py`, because more than one router needs it (as `MoveDirection`).
    """

    module_key: str
    role_key: str
    name: str
    description: str


class ModuleRoleGrantOut(BaseModel):
    """One `UserModuleRole` grant, as surfaced on `OrgUserOut.module_roles`/`EffectiveMemberOut.module_roles`:
    minimal (enough to match a `ModuleRoleDefinitionOut` option's `module_key`/`role_key`), unlike
    `ModuleRoleDefinitionOut`, whose display `name`/`description` a held-grant marker does not need because the
    frontend already has the matching definition loaded. See `ModuleRoleDefinitionOut` for why this lives here.
    """

    module_key: str
    role_key: str


class ModuleRoleAssign(BaseModel):
    """Body for `POST /orgs/{organization_id}/users/{user_id}/module-roles`
    and `POST /projects/{project_id}/members/{user_id}/module-roles` — the
    affected user is always the `{user_id}` path parameter (mirroring
    `assign_org_role`'s own "URL, not body, is authoritative" convention),
    so unlike `OrgRoleAssign`/`UserProjectRoleAssign` this body carries no
    `user_id` field at all."""

    module_key: str
    role_key: str


class CustomRolePresetOut(BaseModel):
    """A ready-made custom role (`app.services.custom_role_presets.PRESETS`) the Role
    Management form can start from (`GET /orgs/{id}/custom-role-presets`)."""

    key: str
    name: str
    description: str
    scope: str
    permissions: list[str]


class PermissionOut(BaseModel):
    """One permission atom in this organisation's currently-valid vocabulary
    (Fine-Grained Access Control, `GET /orgs/{id}/permissions`) — mirrors
    `app.services.permissions.Permission`'s own fields exactly, so the
    frontend's permission-atom picker never hardcodes the vocabulary
    itself (the same "derived, not hand-maintained" principle
    `ModuleRoleDefinitionOut` already gives module-role options)."""

    key: str
    label: str
    artefact_type: str | None
    level: str | None
    subtype: str | None


class EntityScopeEntityOut(BaseModel):
    """One entity of a registered module-owned entity scope (`GET /orgs/{id}/entity-scopes`) —
    e.g. one `ComplianceStandard` row for the `"standard"` scope."""

    id: UUID
    name: str


class EntityScopeOut(BaseModel):
    """One registered module-owned entity scope (`app.modules.registry.
    get_all_registered_entity_scopes()`), with this organisation's current
    entities — backs the Role Management UI's scope/entity pickers so the
    frontend never hardcodes a specific module's scope kind, mirroring `GET
    /orgs/{id}/permissions`'s identical "derived, not hand-maintained"
    principle one tier up."""

    key: str
    label: str
    entities: list[EntityScopeEntityOut]


class CustomRoleDefinitionOut(BaseModel):
    """One organisation-defined `CustomRoleDefinition` with its full permission-atom set (`GET /orgs/{id}/
    custom-roles` / `GET /orgs/{id}/custom-roles/{role_id}`).

    `permissions` is the encoded `CustomRolePermission.permission` keys
    (`app.services.permissions.encode_permission`'s output, or a bare administrative key), not the richer
    `PermissionOut` shape: a role's held set is compared and edited against the vocabulary `GET .../permissions`
    returns, so each atom's label/artefact_type/level/subtype breakdown need not repeat here.
    """

    model_config = {"from_attributes": True}

    id: UUID
    organization_id: UUID
    name: str
    description: str
    scope: str
    created_by: UUID | None = None
    created_at: datetime
    permissions: list[str] = []


class CustomRoleDefinitionCreate(BaseModel):
    """Body for `POST /orgs/{id}/custom-roles` — `ORG_ADMIN`-only, never
    delegable via `grant_roles` (no "manage custom roles"
    permission atom exists or should be invented). `scope` must be `"org"`,
    `"project"`, or a key currently present in `app.modules.registry.
    get_all_registered_entity_scopes()` (e.g. `"standard"`) — and
    every entry of `permissions` must be a currently-valid key for this
    organisation (`app.services.permissions.validate_permission_key`) —
    both checked server-side, not just implied by this schema's typing.
    """

    name: str = Field(min_length=1, max_length=100)
    description: str = ""
    scope: str
    permissions: list[str] = []


class CustomRoleDefinitionUpdate(BaseModel):
    """Partial update for `PATCH /orgs/{id}/custom-roles/{role_id}` —
    mirrors `schemas.project.ProjectUpdate`'s partial-update convention:
    every field is optional and omitting one (`None`, the default) leaves
    it unchanged. `permissions`, when given, replaces the role's entire
    permission set rather than merging with it — there is no separate
    add/remove-one-permission endpoint, so a full replacement is the only
    meaningful semantics for this field. Same `ORG_ADMIN`-only gate and
    server-side `scope`/`permissions` validation as `CustomRoleDefinitionCreate`.
    """

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    scope: str | None = None
    permissions: list[str] | None = None


class CustomRoleGrantOut(BaseModel):
    """One held, org-scoped `UserCustomRoleGrant`, as surfaced on `OrgUserOut.custom_roles` (the Role
    Management UI): minimal as `ModuleRoleGrantOut`, for a custom role instead of a module-contributed one,
    just enough for the Users table's role dropdown to render a checked state and a label without a second
    round trip (the caller has the matching `CustomRoleDefinitionOut` from `GET .../custom-roles`).

    Limited to org-scoped (`project_id IS NULL`) grants, as `OrgUserOut.module_roles` (project-scoped module
    roles are on `EffectiveMemberOut`). A project-scoped `CustomRoleDefinition`'s grants have no single-row
    home on the org-wide Users table (which project?) and are managed from the Role Management page.
    """

    custom_role_id: UUID
    name: str


class CustomRoleGrantTarget(BaseModel):
    """Body for granting a `CustomRoleDefinition` to a user or org group (`POST /orgs/{id}/custom-roles/{role_id}/
    users/{user_id}` and its `/groups/{org_group_id}` sibling). The affected user or group is always the URL
    path parameter, never a body field, as `assign_org_role`: the caller is authorised against, and the audit
    trail records, the URL target, never a value a mismatched body could smuggle in.

    `project_id` is required if and only if the target role's `scope == "project"`, validated server-side
    against the actual role (not only by this schema's typing): a `scope="org"` role never accepts a
    `project_id` and a `scope="project"` role always requires one. `scope_entity_id` is the entity-scope
    analogue, required if and only if the role's `scope` is a registered module-owned entity scope (e.g.
    `"standard"`); the two are mutually exclusive, as on `UserModuleRole`/`GroupModuleRole`.
    """

    project_id: UUID | None = None
    scope_entity_id: UUID | None = None


class OrgUserCreate(BaseModel):
    """Creates a brand-new user directly within an organisation."""

    email: EmailStr
    display_name: str
    password: str
    role: OrgRole = OrgRole.MEMBER


class OrgUserOut(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    #: The person's handle in this organisation (`@jsmith` without the `@`); null while the organisation has turned
    #: handles off, or before one exists.
    handle: str | None = None
    is_active: bool
    is_archived: bool
    roles: list[OrgRole]
    display_name_locked: bool = False
    last_login_at: datetime | None = None
    is_2fa_enabled: bool = False
    #: A service user (`services.service_users`): shown with a badge, and never a person to expect a sign-in from.
    is_service_account: bool = False
    #: False for the generated `.invalid` address of a service user with none of its own, which a list must not show.
    has_deliverable_email: bool = True
    #: What the access review flags on a service user (`services.service_users.access_flags`); organisation
    #: administrators only, empty for everyone else and for a person.
    service_flags: list[Literal["no_responsible", "administrator"]] = []
    # This user's org-scoped module-contributed role grants, filtered to currently enabled modules (see
    # `ModuleRoleGrantOut` and `routers.orgs.list_org_users`); a grant for a disabled module is omitted, not
    # deleted from `user_module_roles`.
    module_roles: list[ModuleRoleGrantOut] = []
    # For the Role Management UI: this user's org-scoped (`project_id IS NULL`) `CustomRoleDefinition`
    # grants (see `CustomRoleGrantOut` for why only org-scoped), as `module_roles`.
    custom_roles: list[CustomRoleGrantOut] = []


class OrgPendingInviteCreate(BaseModel):
    """Creates an org-only invite (docs/decisions.md): a `PendingInvite` with no `project_id`/
    `project_role`, granting only organisation membership on redemption.
    See `routers/orgs.py::create_org_pending_invite`."""

    email: EmailStr


class OrgPendingInviteOut(BaseModel):
    """An organisation's outstanding (not-yet-accepted) org-only `PendingInvite`, the org-level counterpart to
    `schemas.project.PendingInviteOut`; `GET .../pending-invites` here returns only `project_id IS NULL` rows
    (project-scoped invites stay with the project-level endpoint).

    Unlike the project-level shape it carries `invited_by_display_name` (who sent it), shown in Org Admin's
    merged Users table beside email, sent date and status. `status` is computed at read time (`expires_at` vs
    now), not stored, as the project-level endpoint.
    """

    id: UUID
    email: str
    status: Literal["pending", "expired"]
    created_at: datetime
    expires_at: datetime
    invited_by_display_name: str


class ExternalUserMatch(BaseModel):
    """A search result for an email that isn't (yet) a member of the
    searched organisation — surfaced only when `Organization.
    external_user_policy` allows it (`routers/orgs.py::search_org_users`).
    """

    email: str
    exists: bool = Field(description="Whether a User account with this email already exists anywhere in the system.")


class OrgUserSearchResult(BaseModel):
    """Response for the project user picker's org-scoped-by-default search
    (`routers/orgs.py::search_org_users`)."""

    members: list[OrgUserOut] = []
    external: ExternalUserMatch | None = None


class OutsideDomainUserOut(BaseModel):
    """A user matching the organisation's configured `auto_accept_email_domain`
    who is not currently a member (`routers/orgs.py::list_outside_domain_users`)."""

    user_id: UUID
    email: str
    display_name: str


class OrgSsoConfigUpdate(BaseModel):
    """Per-organisation SSO/OIDC configuration (E-U-01, E-P-03)."""

    slug: str | None = None
    sso_enabled: bool = False
    sso_only: bool = False
    oidc_issuer_url: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None
    oidc_required_group: str | None = None
    oidc_allow_account_creation: bool = True


class OrgSsoConfigOut(BaseModel):
    slug: str | None = None
    sso_enabled: bool
    sso_only: bool
    oidc_issuer_url: str | None = None
    oidc_client_id: str | None = None
    oidc_required_group: str | None = None
    oidc_allow_account_creation: bool = True


class ScimTokenStatusOut(BaseModel):
    """Whether SCIM provisioning is enabled for this org, and (if so) the
    non-secret prefix of its current token — never the token itself."""

    enabled: bool
    token_prefix: str | None = None


class ScimTokenCreatedOut(BaseModel):
    """Returned exactly once, immediately after (re)generating a SCIM
    token — the raw secret is never retrievable again afterward."""

    token: str
    token_prefix: str


class OrgLoginInfoOut(BaseModel):
    """Public, unauthenticated org-branded login page info (E-P-03) — no
    secrets, just enough to render the page and offer an SSO button."""

    name: str
    slug: str
    logo_file_id: UUID | None = None
    #: The resolved band behind the logo (the organisation's, else the platform's, else the top bar colour).
    logo_band_color_hex: str
    #: The resolved title colour on the band.
    logo_band_text_color_hex: str
    #: The resolved footer position (the organisation's, else the platform's).
    footer_position: str
    login_background_file_id: UUID | None = None
    sso_enabled: bool
    sso_only: bool


class OrgProjectSummaryOut(BaseModel):
    """A minimal, name-only view of a project for the org-admin project
    directory (`GET /orgs/{id}/projects`) — deliberately excludes anything
    that would count as project *content* (summary, requirement counts,
    stage status, ...), since this endpoint exists to let an org admin
    reach a project's user/role management without content access."""

    id: UUID
    name: str
    is_archived: bool
    #: Whether the project is a template (a flag, not content), so an organisation administrator can choose the
    #: default template among every template in the organisation, including ones they hold no role in.
    is_template: bool = False


class OrgOverviewStatsOut(BaseModel):
    """The "Organisation Overview" page's stats header: project/requirement/member counts and total uploaded
    file size.

    `is_full_org_total` tells the frontend which meaning the numbers have: an org admin gets
    the organisation's real unfiltered totals; anyone else gets counts scoped to what they can see
    (`_accessible_project_ids`, the visibility `GET /projects` uses; docs/decisions.md's "Compliance module,
    human review follow-ups" entry: "a user can't see the number of all projects if they themselves can't see
    them all"). Member count is never scoped: any caller who reaches this endpoint can browse the full member
    directory (`GET /{organization_id}/users`).

    Known gap (see `get_org_overview_stats`): a scoped (non-admin) caller's `total_file_size_bytes` excludes
    discussion-comment attachments (`RecordCommentFile`), an undercount, never an over-exposure. For the full total
    the figure is `services.storage_usage.used_bytes` (stored files plus stored report-run outputs), the one
    measure a storage limit applies to.
    """

    project_count: int
    archived_project_count: int
    requirement_count: int
    member_count: int
    total_file_size_bytes: int
    is_full_org_total: bool
    #: The effective storage limit (the organisation's own, else the server default); None means none.
    storage_quota_bytes: int | None = None
    #: False when the deployment-wide or the organisation's switch stops new files.
    uploads_enabled: bool = True
    #: True when stored bytes are at or above the warning level of the limit (only meaningful for the full total).
    storage_warning: bool = False


class DisplayNameLockUpdate(BaseModel):
    """Locks or unlocks a user's ability to change their own display name (C-U-16)."""

    display_name_locked: bool


class OrgRoleAssign(BaseModel):
    user_id: UUID
    role: OrgRole


class OrgGroupCreate(BaseModel):
    name: str
    idp_synced_group_name: str | None = None
    # Meaningful only alongside `idp_synced_group_name` (see `OrgGroup.granted_org_role`). Validated together
    # at the router layer: a create payload may set `idp_synced_group_name` without `granted_org_role` (sync
    # membership only), not the reverse.
    granted_org_role: OrgRole | None = None


class OrgGroupUpdate(BaseModel):
    """Currently only the IdP-sync target and its granted role can be
    changed after creation — renaming isn't supported (matching this
    codebase's existing scope for `OrgGroup`/`ProjectGroup`, neither of
    which have a rename endpoint)."""

    idp_synced_group_name: str | None = None
    granted_org_role: OrgRole | None = None


class OrgGroupMemberAdd(BaseModel):
    """Exactly one of `user_id` / `member_org_group_id` must be set — mirrors
    `ProjectGroupMemberAdd`'s user-or-org-group shape one level up; the
    router checks this explicitly (same convention as
    `add_project_group_member`), not a pydantic validator."""

    user_id: UUID | None = None
    member_org_group_id: UUID | None = None


class OrgGroupOut(BaseModel):
    id: UUID
    name: str
    member_user_ids: list[UUID]
    member_org_group_ids: list[UUID] = []
    idp_synced_group_name: str | None = None
    granted_org_role: OrgRole | None = None
    manager_count: int = 0


class UserAccessGroupRef(BaseModel):
    """A group name/id pair, used by `UserAccessOut` for both org groups
    and (nested inside each project entry) project groups — deliberately
    minimal, since this is a read-only summary, not the full `OrgGroupOut`/
    `ProjectGroupOut` shape a management screen needs."""

    id: UUID
    name: str


class UserAccessProject(BaseModel):
    project_id: UUID
    project_name: str
    roles: list[ProjectRole]
    project_groups: list[UserAccessGroupRef]


class UserAccessOut(BaseModel):
    """One user's access within a single organisation: every project in the org where the user holds an
    effective role (direct assignment, direct/nested project-group membership or org-wide project visibility,
    see `rbac.get_effective_project_roles`), each with that role set and which of the project's own groups the
    user is a direct member of, plus the org groups the user directly belongs to.

    Projects where the user has no access are omitted: this is "what can they reach", not a roster of every
    project that exists."""

    org_groups: list[UserAccessGroupRef]
    projects: list[UserAccessProject]


class ImportedPersonRowOut(BaseModel):
    """One imported person of an organisation (a stand-in for someone named in an import bundle).

    Attributes:
        id: The stand-in's user id.
        display_name: The name recorded at import ("Former person" once anonymised).
        created_at: When the first import named them (UTC).
        in_use: Whether any record, history entry or field still refers to them.
        due_for_removal: Whether the organisation's retention age has passed and nothing refers to them.
    """

    id: UUID
    display_name: str
    created_at: datetime
    in_use: bool
    due_for_removal: bool


class ImportedPeopleOut(BaseModel):
    """The organisation's imported people and its retention age in days (`None` never offers removal)."""

    retention_days: int | None
    people: list[ImportedPersonRowOut]


class HandleSettingsOut(BaseModel):
    """The organisation's handle settings (`GET /orgs/{id}/handles/settings`).

    Attributes:
        enabled: Whether handles are shown and searchable.
        self_service: Whether members may change their own handle; when off only administrators can.
        rule: The template new handles are generated from.
        presets: Rules offered as presets.
        reserved: Words no handle may be.
    """

    enabled: bool
    self_service: bool = True
    rule: str
    presets: list[str]
    reserved: list[str]


class HandleSettingsUpdate(BaseModel):
    """Changes the handle settings; a changed rule applies to handles generated from now on."""

    enabled: bool
    self_service: bool = True
    rule: str = Field(min_length=1, max_length=100)


class HandleRulePreviewRequest(BaseModel):
    """A rule to try, not saved."""

    rule: str = Field(min_length=1, max_length=100)


class HandlePreviewRowOut(BaseModel):
    """One line of a rule preview or a regeneration plan.

    Attributes:
        user_id: The member; null for the fixed example name.
        display_name: The member's shown name.
        current: The member's current handle, if any.
        proposed: The handle the rule gives.
        manual: Whether the current handle was set manually.
    """

    user_id: UUID | None
    display_name: str
    current: str | None
    proposed: str
    manual: bool


class HandleRegenerateRequest(BaseModel):
    """People to regenerate handles for; null means everyone whose handle was not set manually."""

    user_ids: list[UUID] | None = None


class HandleRegenerateResult(BaseModel):
    """How many handles a regeneration changed."""

    changed: int


class HandleSet(BaseModel):
    """A handle set for a member (`PUT /orgs/{id}/users/{user_id}/handle`)."""

    handle: str = Field(min_length=1, max_length=33)


class HandleOut(BaseModel):
    """A member's handle after a change."""

    handle: str


class DuplicateGroupNameOut(BaseModel):
    """Organisation groups that share one name (`GET /orgs/{id}/groups/duplicate-names`).

    Attributes:
        name: The shared name.
        group_ids: The groups that carry it.
    """

    name: str
    group_ids: list[UUID]
