"""
Module: routers.system.modules

Module system administration: the deployment-wide default module entitlement policy, the module registry
listing, per-organisation module entitlement overrides and the module-contributed MCP tool manifest. The
entitlement-policy and registry/entitlement endpoints accept either `SERVER_ADMIN` or the narrower
`MODULE_ADMINISTRATOR` server role (the one place this router's gating is not uniformly
`require_server_admin`). The per-organisation entitlement endpoints also accept `SUBSCRIPTION_MANAGER`, who
bounds what an organisation may use; the deployment-wide policy and defaults stay with `MODULE_ADMINISTRATOR`.

Each change that can switch a module off has a `preview` route, gated like the change, which runs it in a rolled-back
savepoint and reports the organisations that actively use the module. It names organisations only, with a project count
solely for a caller who also administers the organisation, since a server role reads no organisation content.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, used_personal_access_token
from app.models.enums import ModuleEntitlementPolicy, ServerRole
from app.models.module import OrganizationModuleEntitlement
from app.models.organization import Organization
from app.models.user import User
from app.modules.registry import (
    build_mcp_family_manifest,
    build_mcp_record_type_manifest,
    build_mcp_tool_manifest,
    get_module_registry,
    is_module_enabled,
    is_module_entitled,
    point_to_generic_tools,
    resolve_default_project_enabled,
)
from app.schemas.org import ModuleUseLossesOut, ModuleUseLossOut
from app.services import managed_grants, module_use
from app.services.audit import log_event
from app.services.branding import get_server_settings
from app.services.mcp_core_tools import (
    build_core_mcp_family_manifest,
    build_core_mcp_record_type_manifest,
    build_core_mcp_tool_manifest,
)
from app.services.module_defaults import (
    apply_server_defaults_to_organizations,
    effective_enabled_source,
    list_server_module_defaults,
    set_server_module_default,
)
from app.services.project_access import administered_org_ids
from app.services.rbac import require_server_role, server_role_used

router = APIRouter(tags=["system-modules"])

# Roles that may read the registry and read or write one organisation's
# entitlements.
_ENTITLEMENT_ROLES = (ServerRole.MODULE_ADMINISTRATOR, ServerRole.SUBSCRIPTION_MANAGER)


class ModuleEntitlementPolicyOut(BaseModel):
    model_config = {"from_attributes": True}

    default_module_entitlement_policy: ModuleEntitlementPolicy


class ModuleEntitlementPolicyUpdate(BaseModel):
    default_module_entitlement_policy: ModuleEntitlementPolicy


class ModuleOut(BaseModel):
    """A registered module's static description —
    "what modules exist," with no per-organisation data. See
    `OrgModuleEntitlementOut` for the per-organisation entitlement view."""

    module_key: str
    name: str
    description: str
    version: str
    default_enabled: bool
    implemented: bool


class OrgModuleEntitlementOut(BaseModel):
    """One module's entitlement state for a specific organisation, as seen
    by a `MODULE_ADMINISTRATOR`/`SERVER_ADMIN`.

    Attributes:
        module_key: The module's registry key.
        name: The module's display name.
        entitled: The *effective* entitlement (an explicit override row's
            value, or the deployment's default policy if none exists).
        has_override: Whether an explicit `OrganizationModuleEntitlement`
            row exists for this organisation/module pair.
        default_policy_used: The inverse of `has_override` — `True` when
            `entitled` was derived from `ServerSettings.
            default_module_entitlement_policy` rather than an explicit row.
        enabled: The module's *effective* enabled state for the organisation
            (entitled AND enabled).
        default_project_enabled: Whether the organisation's projects get the
            module on by default.
        enabled_source: Which tier decides `enabled`: `"organization"` (its own
            row), `"server_default"` or `"registry"`.
    """

    module_key: str
    name: str
    entitled: bool
    has_override: bool
    default_policy_used: bool
    enabled: bool = False
    default_project_enabled: bool = False
    enabled_source: str = "registry"


class ServerModuleDefaultOut(BaseModel):
    """One module's server-wide default state; `has_override` is `False` when the
    registry's own `default_enabled` decides both values."""

    module_key: str
    name: str
    description: str
    org_enabled: bool
    project_default_enabled: bool
    has_override: bool


class ServerModuleDefaultUpdate(BaseModel):
    """Sets the server-wide default for one module."""

    org_enabled: bool
    project_default_enabled: bool


class ApplyServerModuleDefaultsRequest(BaseModel):
    """Optionally limits "apply to all organisations" to one module."""

    module_key: str | None = None


class ApplyServerModuleDefaultsOut(BaseModel):
    """How many organisations and enablement rows an apply action changed."""

    organizations_changed: int
    rows_written: int


def _org_entitlement_out(db: Session, organization_id: UUID, definition, has_override: bool) -> OrgModuleEntitlementOut:
    """Builds one organisation's module view: entitlement plus the effective enablement and the
    tier that decides it, so the Server Management page can show provenance."""
    return OrgModuleEntitlementOut(
        module_key=definition.key, name=definition.name,
        entitled=is_module_entitled(db, organization_id, definition.key),
        has_override=has_override, default_policy_used=not has_override,
        enabled=is_module_enabled(db, organization_id, definition.key),
        default_project_enabled=resolve_default_project_enabled(db, organization_id, definition.key),
        enabled_source=effective_enabled_source(db, organization_id, definition.key),
    )


class OrgModuleEntitlementUpdate(BaseModel):
    """Sets an explicit server-tier entitlement override for one
    organisation/module pair."""

    entitled: bool


class ModuleMcpToolOut(BaseModel):
    """One module-contributed `mcp-server/` tool: the wire shape of `app.modules.registry.ResolvedMcpTool`,
    already verified by `build_mcp_tool_manifest`. `params` is passed through as plain dicts (`{"name", "type",
    "required", "in", "description", "nullable"}` per entry) rather than a nested model, as `McpToolDefinition.params`:
    they are display/JSON-Schema hints for the calling AI assistant, not values this endpoint validates."""

    name: str
    description: str
    method: str
    path_template: str
    mutates: bool
    params: list[dict[str, Any]]
    merge_path: str = ""
    merge_fields: list[str] = []
    toolset: str = ""
    record_type: str = ""
    record_operation: str = ""
    listed: bool = True
    family: str = ""
    family_key: str = ""
    family_operation: str = ""
    kept_reason: str = ""


class ModuleMcpPartOut(BaseModel):
    """One kind of record part the generic part tools reach: the wire shape of `ResolvedMcpPart`."""

    record_type: str
    part: str
    module: str
    label: str
    summary: str
    parent_param: str
    id_param: str
    operations: dict[str, str]


class ModuleMcpSettingOut(BaseModel):
    """One setting group the generic setting tools reach: the wire shape of `ResolvedMcpSetting`."""

    setting: str
    module: str
    label: str
    summary: str
    scope: str
    id_param: str
    operations: dict[str, str]


class ModuleMcpVocabularyOut(BaseModel):
    """One vocabulary the generic vocabulary tools reach: the wire shape of `ResolvedMcpVocabulary`."""

    vocabulary: str
    module: str
    label: str
    summary: str
    scope: str
    owner_param: str
    id_param: str
    operations: dict[str, str]
    changes: dict[str, str]


class ModuleMcpReportOut(BaseModel):
    """One report the generic report tools run: the wire shape of `ResolvedMcpReport`."""

    report: str
    module: str
    title: str
    description: str
    tool: str
    params: list[dict[str, Any]]


class ModuleMcpFamiliesOut(BaseModel):
    """Every family beside the record types that the generic tools reach, each naming the tools of
    `GET /modules/mcp-tools` that serve it."""

    parts: list[ModuleMcpPartOut]
    settings: list[ModuleMcpSettingOut]
    vocabularies: list[ModuleMcpVocabularyOut]
    reports: list[ModuleMcpReportOut]


class ModuleMcpRecordTypeOut(BaseModel):
    """One record type the generic record tools reach: the wire shape of `ResolvedMcpRecordType`. `operations` and
    `moves` map to the published names of the tools in `GET /modules/mcp-tools`."""

    record_type: str
    module: str
    label: str
    summary: str
    id_param: str
    operations: dict[str, str]
    moves: dict[str, str]


def _losses(
    db: Session, current_user: User, organization_ids: Sequence[UUID], module_keys: Sequence[str], change: Callable[[], None],
) -> ModuleUseLossesOut:
    """The active use a server-level change would end, without making the change.

    A server role reads no organisation content, so each entry says only that the organisation uses the module; the
    number of projects is added for a caller who also administers that organisation and can therefore list them in the
    project list (`project_access.administered_org_ids`, the rule that list applies).
    """
    losses: list[ModuleUseLossOut] = []
    modules = get_module_registry()
    administered = administered_org_ids(db, current_user)
    for organization_id, module_key in module_use.organisations_losing(db, organization_ids, module_keys, change):
        using = module_use.projects_using(db, organization_id, module_key)
        org = db.get(Organization, organization_id)
        if not using or org is None:
            continue
        losses.append(ModuleUseLossOut(
            organization_id=organization_id, organization_name=org.name, module_key=module_key,
            module_name=modules[module_key].name,
            project_count=len(using) if organization_id in administered else None,
        ))
    return ModuleUseLossesOut(
        losses=sorted(losses, key=lambda loss: (loss.organization_name.casefold(), loss.module_name.casefold())),
    )


def _every_organization_id(db: Session) -> list[UUID]:
    return list(db.scalars(select(Organization.id).order_by(Organization.name)))


# --- Module entitlement policy --------------------


@router.get("/module-entitlement-policy", response_model=ModuleEntitlementPolicyOut)
def get_module_entitlement_policy(
    current_user: User = Depends(require_server_role(ServerRole.MODULE_ADMINISTRATOR)),
    db: Session = Depends(get_db),
):
    """Returns the deployment-wide default module entitlement policy
    (`ServerSettings.default_module_entitlement_policy`), the value entitlement resolution uses when an
    organisation has no explicit `organization_module_entitlements` override row.

    Gated as the PUT below (`SERVER_ADMIN` or `MODULE_ADMINISTRATOR`), unlike `/branding`'s unauthenticated
    GET: it has no unauthenticated consumer.
    """
    return get_server_settings(db)


@router.put("/module-entitlement-policy", response_model=ModuleEntitlementPolicyOut)
def update_module_entitlement_policy(
    payload: ModuleEntitlementPolicyUpdate,
    current_user: User = Depends(require_server_role(ServerRole.MODULE_ADMINISTRATOR)),
    by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
):
    """Sets the deployment-wide default module entitlement policy.
    `SERVER_ADMIN` or `MODULE_ADMINISTRATOR` may call this — the one
    genuinely per-deployment lever introduced alongside the new
    role itself."""
    server_settings = get_server_settings(db)
    server_settings.default_module_entitlement_policy = payload.default_module_entitlement_policy
    log_event(
        db, entity_type="system", entity_id="platform", action="module_entitlement_policy_updated",
        actor_id=current_user.id, detail={"default_module_entitlement_policy": payload.default_module_entitlement_policy.value},
    )
    managed_grants.sync_every_organization(db, actor=current_user, by_token=by_token)
    db.commit()
    db.refresh(server_settings)
    return server_settings


@router.post("/module-entitlement-policy/preview", response_model=ModuleUseLossesOut)
def preview_module_entitlement_policy(
    payload: ModuleEntitlementPolicyUpdate,
    current_user: User = Depends(require_server_role(ServerRole.MODULE_ADMINISTRATOR)),
    db: Session = Depends(get_db),
) -> ModuleUseLossesOut:
    """Which organisations actively use a module that the policy would withdraw from them, without changing it."""
    # Read before the savepoint: creating the settings row commits.
    server_settings = get_server_settings(db)

    def change() -> None:
        server_settings.default_module_entitlement_policy = payload.default_module_entitlement_policy

    return _losses(db, current_user, _every_organization_id(db), list(get_module_registry()), change)


# --- Module registry & entitlement ------------------


@router.get("/modules", response_model=list[ModuleOut])
def list_modules(
    current_user: User = Depends(require_server_role(*_ENTITLEMENT_ROLES)),
):
    """Returns every module in the registry — "what modules exist," with
    no per-organisation entitlement/enablement data (see
    `list_org_module_entitlements` below for that). Gated the same as the
    entitlement-policy endpoints above."""
    return [
        ModuleOut(
            module_key=definition.key, name=definition.name, description=definition.description,
            version=definition.version, default_enabled=definition.default_enabled,
            implemented=definition.implemented,
        )
        for definition in get_module_registry().values()
    ]


@router.get("/orgs/{organization_id}/module-entitlements", response_model=list[OrgModuleEntitlementOut])
def list_org_module_entitlements(
    organization_id: UUID,
    current_user: User = Depends(require_server_role(*_ENTITLEMENT_ROLES)),
    db: Session = Depends(get_db),
):
    """Lists every registered module combined with `organization_id`'s
    current effective and explicit entitlement state — the server-tier
    licensing/plan view."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")

    overrides = {
        row.module_key: row
        for row in db.scalars(
            select(OrganizationModuleEntitlement).where(
                OrganizationModuleEntitlement.organization_id == organization_id
            )
        )
    }
    return [
        _org_entitlement_out(db, organization_id, definition, definition.key in overrides)
        for definition in get_module_registry().values()
    ]


@router.put(
    "/orgs/{organization_id}/module-entitlements/{module_key}", response_model=OrgModuleEntitlementOut
)
def update_org_module_entitlement(
    organization_id: UUID, module_key: str, payload: OrgModuleEntitlementUpdate,
    current_user: User = Depends(require_server_role(*_ENTITLEMENT_ROLES)),
    by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
):
    """Sets an explicit server-tier entitlement override for one organisation/module pair.

    Turning entitlement off does not cascade-delete an existing `OrganizationModuleEnablement` row for this
    org/module: `is_module_enabled` ANDs entitlement with enablement, so a stale `enabled=True` row under a
    revoked entitlement is inert. Do not add a cascade delete.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    definition = get_module_registry().get(module_key)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")

    row = _write_entitlement(db, organization_id, module_key, payload.entitled, current_user.id)
    log_event(
        db, entity_type="organization_module", entity_id=f"{organization_id}:{module_key}",
        action="module.entitlement_updated", actor_id=current_user.id, organization_id=organization_id,
        detail={
            "module_key": module_key, "entitled": payload.entitled,
            "role_used": server_role_used(db, current_user, *_ENTITLEMENT_ROLES),
        },
    )
    managed_grants.sync_organization(db, organization_id, actor=current_user, by_token=by_token)
    db.commit()
    db.refresh(row)
    return _org_entitlement_out(db, organization_id, definition, True)


def _write_entitlement(
    db: Session, organization_id: UUID, module_key: str, entitled: bool, actor_id: UUID,
) -> OrganizationModuleEntitlement:
    """Sets the organisation's entitlement row for a module (not committed)."""
    row = db.scalar(
        select(OrganizationModuleEntitlement).where(
            OrganizationModuleEntitlement.organization_id == organization_id,
            OrganizationModuleEntitlement.module_key == module_key,
        )
    )
    if row is None:
        row = OrganizationModuleEntitlement(organization_id=organization_id, module_key=module_key)
        db.add(row)
    row.entitled = entitled
    row.updated_by = actor_id
    return row


@router.post("/orgs/{organization_id}/module-entitlements/{module_key}/preview", response_model=ModuleUseLossesOut)
def preview_org_module_entitlement(
    organization_id: UUID, module_key: str, payload: OrgModuleEntitlementUpdate,
    current_user: User = Depends(require_server_role(*_ENTITLEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> ModuleUseLossesOut:
    """Whether the organisation actively uses a module that the entitlement change would withdraw, without changing it."""
    if db.get(Organization, organization_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    if module_key not in get_module_registry():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")

    def change() -> None:
        _write_entitlement(db, organization_id, module_key, payload.entitled, current_user.id)

    return _losses(db, current_user, [organization_id], [module_key], change)


# --- Server-wide default module states -----------------


@router.get("/module-defaults", response_model=list[ServerModuleDefaultOut])
def list_server_module_default_states(
    current_user: User = Depends(require_server_role(ServerRole.MODULE_ADMINISTRATOR)),
    db: Session = Depends(get_db),
):
    """Lists every registered module with its server-wide default: whether an organisation with
    no row of its own has it enabled, and whether such an organisation's projects get it on by
    default. A fresh install has every module on/on; an upgraded deployment shows the registry's
    own defaults until an administrator changes one."""
    modules = get_module_registry()
    return [
        ServerModuleDefaultOut(
            module_key=state.module_key, name=modules[state.module_key].name,
            description=modules[state.module_key].description, org_enabled=state.org_enabled,
            project_default_enabled=state.project_default_enabled, has_override=state.has_override,
        )
        for state in list_server_module_defaults(db)
    ]


@router.put("/module-defaults/{module_key}", response_model=ServerModuleDefaultOut)
def update_server_module_default(
    module_key: str, payload: ServerModuleDefaultUpdate,
    current_user: User = Depends(require_server_role(ServerRole.MODULE_ADMINISTRATOR)),
    by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
):
    """Sets the server-wide default for one module. Organisations with their own choice keep it;
    the rest follow the new default, and their existing projects keep their current state (only
    projects created afterwards read the new project default)."""
    definition = get_module_registry().get(module_key)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")
    row = set_server_module_default(
        db, module_key, payload.org_enabled, payload.project_default_enabled, current_user.id,
    )
    log_event(
        db, entity_type="server_module_default", entity_id=module_key,
        action="module.server_default_updated", actor_id=current_user.id,
        detail={
            "module_key": module_key, "org_enabled": payload.org_enabled,
            "project_default_enabled": payload.project_default_enabled,
        },
    )
    managed_grants.sync_every_organization(db, actor=current_user, by_token=by_token)
    db.commit()
    return ServerModuleDefaultOut(
        module_key=module_key, name=definition.name, description=definition.description,
        org_enabled=row.org_enabled, project_default_enabled=row.project_default_enabled, has_override=True,
    )


@router.post("/module-defaults/apply/preview", response_model=ModuleUseLossesOut)
def preview_apply_server_module_defaults(
    payload: ApplyServerModuleDefaultsRequest,
    current_user: User = Depends(require_server_role(ServerRole.MODULE_ADMINISTRATOR)),
    db: Session = Depends(get_db),
) -> ModuleUseLossesOut:
    """Which organisations actively use a module that applying the server defaults would switch off, without applying
    them. Registered before the one-module preview, which would otherwise take `apply` for a module key."""
    if payload.module_key is not None and payload.module_key not in get_module_registry():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")

    def change() -> None:
        apply_server_defaults_to_organizations(db, current_user.id, payload.module_key)

    keys = [payload.module_key] if payload.module_key else list(get_module_registry())
    return _losses(db, current_user, _every_organization_id(db), keys, change)


@router.post("/module-defaults/{module_key}/preview", response_model=ModuleUseLossesOut)
def preview_server_module_default(
    module_key: str, payload: ServerModuleDefaultUpdate,
    current_user: User = Depends(require_server_role(ServerRole.MODULE_ADMINISTRATOR)),
    db: Session = Depends(get_db),
) -> ModuleUseLossesOut:
    """Which organisations actively use a module that the new server default would switch off, without changing it."""
    if module_key not in get_module_registry():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")

    def change() -> None:
        set_server_module_default(db, module_key, payload.org_enabled, payload.project_default_enabled, current_user.id)

    return _losses(db, current_user, _every_organization_id(db), [module_key], change)


@router.post("/module-defaults/apply", response_model=ApplyServerModuleDefaultsOut)
def apply_server_module_defaults(
    payload: ApplyServerModuleDefaultsRequest,
    current_user: User = Depends(require_server_role(ServerRole.MODULE_ADMINISTRATOR)),
    by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
):
    """Writes the server-wide defaults into every existing organisation, replacing each
    organisation's own choice for the modules it is entitled to (one module, or all). Existing
    projects keep their state. This is the explicit route for switching modules on in
    organisations that predate the default; nothing changes them automatically."""
    if payload.module_key is not None and payload.module_key not in get_module_registry():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")
    changed, written = apply_server_defaults_to_organizations(db, current_user.id, payload.module_key)
    log_event(
        db, entity_type="system", entity_id="platform", action="module.server_defaults_applied",
        actor_id=current_user.id,
        detail={"module_key": payload.module_key, "organizations_changed": changed, "rows_written": written},
    )
    managed_grants.sync_every_organization(db, actor=current_user, by_token=by_token)
    db.commit()
    return ApplyServerModuleDefaultsOut(organizations_changed=changed, rows_written=written)


# --- Module-contributed MCP tools -------------------


@router.get("/modules/mcp-tools", response_model=list[ModuleMcpToolOut])
def list_module_mcp_tools(current_user: User = Depends(get_current_user)):
    """Returns the manifest of every module-contributed `mcp-server/` tool across the live module registry,
    which `mcp-server` fetches (lazily, on a caller's own token, cached in-process for a refresh window) to
    register declarative tools that proxy to a module's REST endpoints.

    Gated by plain `get_current_user` (bearer-token authentication) with no exemption (the "SOC2 / Security
    Planning" section): this must never become an unauthenticated boot-time call, though the manifest carries
    no organisation-specific data. Per-call access to what a listed tool proxies to is enforced by that
    endpoint's `require_org_module_enabled`/`require_project_module_enabled`/`require_module_role` dependency;
    a listed tool does not imply a caller can use it, as `list_projects` in `mcp-server`.

    Every entry has passed `build_mcp_tool_manifest`'s verification: `mutates` is derived from the HTTP method,
    never module-declared, and a tool whose `path_template` falls outside its module's router or that resolves
    to an approval action is excluded. This endpoint does no further filtering.
    """
    return [
        ModuleMcpToolOut(
            name=tool.name, description=tool.description, method=tool.method,
            path_template=tool.path_template, mutates=tool.mutates, params=tool.params,
            merge_path=tool.merge_path, merge_fields=list(tool.merge_fields), toolset=tool.toolset,
            record_type=tool.record_type, record_operation=tool.record_operation, listed=tool.listed,
            family=tool.family, family_key=tool.family_key, family_operation=tool.family_operation,
            kept_reason=tool.kept_reason,
        )
        for tool in point_to_generic_tools([*build_core_mcp_tool_manifest(), *build_mcp_tool_manifest()])
    ]


@router.get("/modules/mcp-record-types", response_model=list[ModuleMcpRecordTypeOut])
def list_module_mcp_record_types(current_user: User = Depends(get_current_user)):
    """Returns the record types the generic record tools of `mcp-server` reach, each naming the tools of
    `GET /modules/mcp-tools` that serve it.

    Gated like `GET /modules/mcp-tools` (bearer-token authentication, no organisation data, per-call access enforced by
    the route each tool proxies to). Every entry has passed `build_mcp_record_type_manifest`'s verification.
    """
    return [
        ModuleMcpRecordTypeOut(
            record_type=item.record_type, module=item.module, label=item.label, summary=item.summary,
            id_param=item.id_param, operations=item.operations, moves=item.moves,
        )
        for item in [*build_core_mcp_record_type_manifest(), *build_mcp_record_type_manifest()]
    ]


@router.get("/modules/mcp-families", response_model=ModuleMcpFamiliesOut)
def list_module_mcp_families(current_user: User = Depends(get_current_user)):
    """Returns the parts, settings, vocabularies and reports the generic tools of `mcp-server` reach (core and every
    module), each naming the tools of `GET /modules/mcp-tools` that serve it.

    Gated like `GET /modules/mcp-tools` (bearer-token authentication, no organisation data, per-call access enforced by
    the route each tool proxies to). Every entry has passed the family verification of `registry.resolve_mcp_families`.
    """
    families = [build_core_mcp_family_manifest(), build_mcp_family_manifest()]
    return ModuleMcpFamiliesOut(
        parts=[ModuleMcpPartOut(**vars(item)) for family in families for item in family.parts],
        settings=[ModuleMcpSettingOut(**vars(item)) for family in families for item in family.settings],
        vocabularies=[ModuleMcpVocabularyOut(**vars(item)) for family in families for item in family.vocabularies],
        reports=[ModuleMcpReportOut(**vars(item)) for family in families for item in family.reports],
    )
