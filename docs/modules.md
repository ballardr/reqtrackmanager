# Modules

This document explains the modular feature system: what a "module" is in this
application, why it exists, and how to build one. It is written for someone
extending or integrating with the system — including a third-party developer
working outside this repository — who wants to understand the module contract
without first reading the full [solution architecture](solution-architecture.md)
document.

This document covers the module *mechanism* itself — the registry, gating,
RBAC, frontend integration, and MCP tool contribution — not any specific
module's own business logic. Compliance is the first real module built on top
of this system; see [docs/plans/completed/compliance-module-plan.md](plans/completed/compliance-module-plan.md)
for its own requirements and build history. It's used below only for small,
illustrative examples.

If you want the dense, line-referenced technical account (exact table/class
names, every edge case) rather than this readable version, see
[solution-architecture.md](solution-architecture.md)'s own "Modular Feature
System" section.

---

## Why modules exist

Some capabilities are large, optional, and not every organisation using this
application wants them — Compliance is the first, with more planned. Building
each one directly into the core application would mean:

- every optional feature area gets its own bespoke enable/disable switch,
  scattered across routers and settings pages
- every feature area that needs its own roles (e.g. a "Compliance Manager")
  either gets bolted onto the core `OrgRole`/`ProjectRole` enums — permanently
  growing them even for organisations that never use the feature — or gets a
  one-off role mechanism nobody else can reuse
- every feature area that wants its own UI ends up either crammed into the
  core frontend bundle regardless of whether it's enabled, or built as a
  second, inconsistent way of extending the UI

The module system solves this once, generically: a **module** is a
self-contained unit — backend endpoints, database tables, RBAC roles, frontend
pages, and (optionally) AI-assistant tools — that plugs into the application
through a small, fixed set of extension points, rather than requiring edits
scattered through core code. A module can be shipped in this repository
("first-party") or built and installed independently ("third-party"). Either
way, it's gated the same way, uses the same RBAC and UI conventions as the
core application, and can be turned on or off per deployment and per
organisation without any code changes.

```mermaid
flowchart TD
    INSTALLED["INSTALLED_MODULES (first-party, in-repo)"]
    ENTRY["Python entry points: reqtrackmanager.modules group"]
    PATH["EXTRA_MODULES_PATH directory scan"]
    REG["Module registry (one merged list, built at startup)"]
    GATE{"Effectively enabled for this org? (entitled AND enabled)"}
    LIVE["Router mounted, roles grantable, nav entry shown, MCP tools listed"]
    HIDDEN["404 / omitted — indistinguishable from not existing"]

    INSTALLED -->|always loads| REG
    ENTRY -->|only if ALLOW_EXTERNAL_MODULES=true| REG
    PATH -->|only if ALLOW_EXTERNAL_MODULES=true| REG
    REG --> GATE
    GATE -->|yes| LIVE
    GATE -->|no| HIDDEN
```

---

## Core concepts, at a glance

| Concept | What it is |
|---|---|
| `ModuleDefinition` | The single object a module registers to declare everything about itself — name, backend router, RBAC roles, frontend integration, MCP tools. |
| Registry | The merged list of every currently-known `ModuleDefinition`, built once at process startup from three discovery sources. |
| Entitlement | Server-tier: is this organisation *allowed* to use this module at all (the licensing/plan lever)? |
| Enablement | Org-tier: has this organisation's own admin actually *turned it on*? |
| Module-contributed role | An RBAC role a module defines for itself (e.g. "Compliance Manager"), without touching the core role enums. |
| Tier A / Tier B / Tier C | The three ways a module supplies frontend UI — compiled into the app (Tier A), rendered in a sandboxed iframe (Tier B), or dynamically loaded at runtime via Module Federation, with no rebuild and no sandbox (Tier C). |
| Module MCP tools | AI-assistant tools (`mcp-server/`) a module contributes, proxied declaratively to its own REST endpoints. |

---

## 1. The registry: how a module gets discovered

`backend/app/modules/registry.py` is the single source of truth for "which
modules exist." At process startup it merges three sources, in priority
order — an earlier source's `key` always wins if two collide:

1. **`INSTALLED_MODULES`** — a static Python list, in this repository,
   reviewed the same way any other code change here is. Always loads,
   regardless of configuration. This is how a first-party module (built in
   this repo, via a normal PR) is registered.
2. **Python entry points**, under the `reqtrackmanager.modules` group — the
   same plugin-discovery idiom pytest and Flask extensions use. Any package
   `pip install`-ed into the deployment's image that declares this entry
   point is picked up automatically at startup. This is how a third-party
   module, published as its own installable package, is registered. The
   published backend image ships without pip, so a derived image runs
   `python -m ensurepip` before `pip install`.
3. **`EXTRA_MODULES_PATH`** — an optional local directory. Each immediate
   subdirectory containing a `module.py` that exposes a module-level
   `MODULE_DEFINITION` attribute is loaded. This is for a self-hosted
   operator adding a custom module without publishing a package at all.

Sources 2 and 3 are gated behind `ALLOW_EXTERNAL_MODULES` (env var, default
`false`). When it's off, neither source is even scanned — not just filtered
afterward. A deployment that wants third-party modules has to opt in
explicitly; first-party modules in `INSTALLED_MODULES` are unaffected either
way. (This mirrors `MCP_WRITES_ENABLED`'s existing off-by-default precedent
in this codebase, and is a deliberate mitigation for a real risk: a
plugin-loading mechanism that can `pip install` and auto-run third-party code
is a new code-execution trust boundary — see [Security model](#security-model)
below.)

Every module the registry actually loads is logged at startup with its key,
version, and source — an operational record of what code entered the
deployment on a given run.

---

## 2. Gating: entitlement × enablement

A module is gated at two independent tiers, and **both** must pass for it to
be usable by a given organisation:

- **Entitlement** — the server-tier licensing/plan lever. Is this
  organisation allowed to use this module at all? Managed by a server admin
  or the narrower `MODULE_ADMINISTRATOR` server role. Stored as an explicit
  override row (`OrganizationModuleEntitlement`); no row means "use the
  deployment-wide default" (`ServerSettings.default_module_entitlement_policy`,
  `"open"` or `"closed"`) — not "denied."
- **Enablement** — the org-tier day-to-day switch. Among modules the
  organisation is entitled to, has *this organisation's own admin* actually
  turned it on? Stored as an explicit override row
  (`OrganizationModuleEnablement`); no row means "use the server-wide default"
  (`ServerModuleDefault`), and with none of those, the module's own registry
  default (`ModuleDefinition.default_enabled`).
- **Server default** — what an organisation with no row of its own gets
  (`ServerModuleDefault`: enabled for the organisation, and on by default for
  its projects). A fresh install is seeded with every module on; an upgrade is
  seeded with nothing, so it keeps its current effective states. Server
  administrators change it under Server Management → Modules, and can apply it
  to every existing organisation explicitly.

```mermaid
flowchart TD
    ENT{"Explicit entitlement override row exists?"}
    ENT -->|yes| ENTVAL["Use its 'entitled' value"]
    ENT -->|no| DEFPOLICY["Fall back to ServerSettings.default_module_entitlement_policy"]
    ENTVAL --> ISENTITLED{"Entitled?"}
    DEFPOLICY --> ISENTITLED
    ISENTITLED -->|no| DISABLED["Effectively disabled"]
    ISENTITLED -->|yes| ENAB{"Explicit enablement override row exists?"}
    ENAB -->|yes| ENABVAL["Use its 'enabled' value"]
    ENAB -->|no| SRVDEF{"ServerModuleDefault row exists?"}
    SRVDEF -->|yes| SRVVAL["Use its 'org_enabled' value"]
    SRVDEF -->|no| DEFENABLED["Fall back to ModuleDefinition.default_enabled"]
    SRVVAL --> RESULT
    ENABVAL --> RESULT["Effective enabled state"]
    DEFENABLED --> RESULT
```

**Hiding.** A module an administrator cannot use is not listed to them: the
organisation module list omits a module the organisation is not entitled to
(server administrators keep the full view); the project module list omits a
module, and its sub-components, the organisation has disabled. A project's own
row for a hidden module is kept, so it returns with its state when the module
is re-enabled.

Whichever backend dependency a module's endpoints use to check this
(`require_org_module_enabled(module_key)` / `require_project_module_enabled
(module_key)`, both in `app.services.rbac`) returns **404, not 403**, when the
module is disabled or non-entitled. A disabled module's endpoints must be
indistinguishable from endpoints that don't exist — not leak their existence
via a 403.

A module never enforces this gate on its own endpoints from the outside —
`app.main` mounts every registered module's router in a simple loop, with no
second gate at the mount-loop level. Each module wires
`require_org_module_enabled`/`require_project_module_enabled` (or
`require_module_role`, below, which composes the same check) onto its own
routes internally, the same way every other router in this codebase already
owns its own dependency wiring.

### 2a. Sub-component enablement: one tier finer than whole-module (Module 0 — Platform Foundations — Phase 4)

A module may be too coarse a unit to enable/disable as a whole — Context &
Strategy's organisation may want to keep Pain Point on while turning Strategy
and Guiding Principle off, not an all-or-nothing switch. `ModuleDefinition.
sub_components` declares a tuple of `ModuleSubComponentDefinition(key, name,
default_enabled=True)` entries (empty by default — every module before
Context & Strategy needs no change), and a **third, independent gating
tier** sits below whole-module enablement for each one:

- **Org default** — `OrganizationModuleSubComponentDefault`, an explicit-
  override-only row keyed on `(organization_id, module_key,
  subcomponent_key)`; absence means "use the registry's own
  `default_enabled`." Org-admin-managed, same endpoint family as whole-
  module enablement: `GET`/`PUT /orgs/{id}/modules/{module_key}/
  subcomponents[/{subcomponent_key}]`.
- **Project override** — `ProjectModuleSubComponentEnablement`, same
  explicit-override-only shape, keyed on `(project_id, module_key,
  subcomponent_key)`; absence means "use the org default above, or the
  registry default if the organisation has none either." This is a
  genuinely new capability at the project level — whole-module enablement
  itself has **no** project-level override at all, only this finer-grained
  layer gets one. Project-admin-managed: `GET`/`PUT /projects/{id}/
  modules/{module_key}/subcomponents[/{subcomponent_key}]` (`require_
  project_manage`-gated, same dependency every other project-settings
  endpoint uses).

Resolution (`app.modules.registry.is_module_subcomponent_enabled`, for a
project-scoped artefact): whole-module disabled always wins first, with no
further lookup; then project override; then org default; then the
registry's own `default_enabled`. `require_project_subcomponent_enabled
(module_key, subcomponent_key)` (`app.services.rbac`) is the RBAC dependency
a module's project-scoped router depends on instead of/in addition to
`require_project_module_enabled` — same 404-not-403 posture, same Tier B
`<ModuleFrame>` token acceptance.

**An org-scoped artefact has no project tier to speak of** — there is no
`project_id` for a project override to key against at all (Context &
Strategy's own org-scoped Strategy records are the first example). For this
case, `is_org_module_subcomponent_enabled`/`require_org_subcomponent_enabled`
resolve purely from the organisation's own default: that row *is* the
effective value, not a fallback beneath a tier that doesn't exist for this
artefact. This reuses the same org-default table/endpoint the project-scoped
resolution's own middle tier already uses, rather than inventing a second,
parallel org-scoped mechanism.

A module whose organisation tier needs a switch of its own, so an organisation
can turn it off without touching its projects, declares a **separate**
sub-component for that tier (Product Feedback's `organization_requests`, the
organisation's request inbox, beside `enhancement_request` for the projects'
lists). A shared key would not do: the organisation's `enabled` for it is also
the default every project inherits. Such a sub-component sets
`ModuleSubComponentDefinition.organization_only=True`: a project has no state for
it, so the project list omits it, the project `PUT` answers 404, creation and
template copies write no project row, and `is_module_subcomponent_enabled`
returns the organisation's state, ignoring any stored row. No core file names the key.

**Which artefact types a sub-component serves.** A sub-component whose key is an artefact type's own name serves that type.
One that serves several types, or types under other names, lists them in `ModuleSubComponentDefinition.artefact_types`
(System Architecture's `architecture_state_machine` serves the state machine diagram and the state). The core's per-type
gate (`artefact_type_enabled_for_project`, `registry.subcomponent_serving`) follows it, so a record route the module does
not own (link graph, tags, comments, History, search, record lists) answers "not found" for a switched-off type, as the
module's own routes do. A file or report that spans several types reads `service.enabled_record_types` and leaves the
switched-off ones out.

**A sub-component that needs another.** `ModuleSubComponentDefinition.requires` names sibling sub-components it cannot work without (Traceability exceptions require Traceability rules). A dependent is **not in effect** while any requirement is not (switched off at the organisation, off in the project, or itself waiting on one), at every tier: `is_module_subcomponent_enabled` and `is_org_module_subcomponent_enabled` return `False`, so every gate, nav entry and list that already asks them follows with no per-module code. Its own switch and its rows are never changed, so switching the requirement back on restores it with nothing lost. `ModuleDefinition` rejects an unknown key, a reference to itself and a cycle when it is built. Both sub-component list endpoints return `blocked_by`, the display names of the unmet requirements (`unmet_subcomponent_requirements`, `unmet_org_subcomponent_requirements`; the module-level switch is not counted, so a switched-off module lists none), and the shared `ModuleSettingsList` shows "Inactive until X is on." under the row. The dependent's own control stays usable.

```mermaid
flowchart TD
    WM{"Whole module enabled?"}
    WM -->|no| OFF["Effectively disabled — no further lookup"]
    WM -->|yes| PO{"Project override row exists? (project-scoped artefact only)"}
    PO -->|yes| POVAL["Use its 'enabled' value"]
    PO -->|no| OD{"Org default row exists?"}
    OD -->|yes| ODVAL["Use its 'enabled' value"]
    OD -->|no| REGDEF["Fall back to ModuleSubComponentDefinition.default_enabled"]
    POVAL --> RESULT["Effective enabled state"]
    ODVAL --> RESULT
    REGDEF --> RESULT
```

Both endpoint families return the effective state alongside the org
default/registry default and whether an override exists at that tier — not
just a flat boolean — so the frontend can render the UX style guide's
"platform-default override visibility" pattern ("using org default: X" vs.
"overridden to: Y"). **Frontend built** (2026-09-29, a later pass than
Context & Strategy's own Phase 7 artefact UI, once a real "toggle a
sub-component" need existed to build it against): the org admin's
**Modules** page (`OrgAdminPage.tsx`) renders one extra, indented row per
sub-component underneath its own module's row, each with a `ToggleSwitch`
bound to that sub-component's org default — entirely generic over
`ModuleSubComponentDefinition.name`/`default_enabled`, so a future module
declaring `sub_components` needs no frontend edit of its own to get this.
`GET .../subcomponents` is called for every registered module
unconditionally (it safely returns `[]` for one with none declared, e.g.
every module before Context & Strategy) rather than checked first. See
`docs/plans/completed/module-00-platform-foundations-plan.md`'s Phase 4 section.

### 2b. Project-level override of whole-module enablement (Module 0 — Platform Foundations — Phase 5)

Added immediately after Phase 4, at the user's request: whole-module
enablement itself (§2's `OrganizationModuleEnablement`) had no project-
level override at all — the org's own row was the one and only effective
value for every project in that org. This phase gives a project an
override lever over the organisation's own setting for that module —
**corrected 2026-09-29** (Decided by: User — see `docs/decisions.md`'s
dated entry) once the original design's first real consuming UI exposed a
gap: the original single `enabled` boolean conflated "is this module
available to the organisation at all" with "what does a project get by
default," which meant a project override could re-enable a module the
organisation had deliberately disabled outright — not what "disabled"
should mean.

The corrected model is four tiers, not two: `OrganizationModuleEnablement`
gains a second, independent column, `default_project_enabled` (migration
`0055`). `enabled` is now a genuine **hard floor** — `False` means no
project of this organisation may use the module at all, and no
`ProjectModuleEnablement` override can cross it in either direction (a
`PUT` attempting `enabled=True` from the project side is rejected 400 while
the organisation's own `enabled` is `False`). `default_project_enabled`,
only consulted once `enabled` is `True`, is the actual default a project
inherits absent its own override — and a project's own override remains
**symmetric** against *this* value, either direction (a specialist module
the organisation makes available but defaults off for most projects can
still be opted into by an individual project manager). `is_module_enabled_
for_project(db, project_id, module_key)` (`app.modules.registry`) resolves
it: entitlement and `enabled` first (both an absolute ceiling), then
`ProjectModuleEnablement` (project override, if any), then
`default_project_enabled`, then the registry's own `default_enabled` (for
an organisation with no explicit row at all). `require_project_module_
enabled`/`require_project_module_enabled_dynamic` (`app.services.rbac`)
resolve through this function now instead of calling the org-only
`is_module_enabled` directly — every existing module-gated project
endpoint keeps working unchanged, since day one has zero `ProjectModuleEnablement`
rows and the fallback is exactly the pre-Phase-5 org-only behaviour.

**Copy-on-create (2026-10-04, Decided by: User).** An org default only
affects projects that get the module afterwards; an org hard Off still
reaches every project. `snapshot_project_module_state` (called from
`routers.projects.create_project`, blank and template-cloned alike) writes
a `ProjectModuleEnablement`/`ProjectModuleSubComponentEnablement` row per
module/sub-component the org has hard-on; `freeze_projects_module_default`/
`freeze_projects_subcomponent_default` write the *old* default into any
row-less project just before an org default changes. Both skip anything
hard-off, so a project created while a module was Off picks up whatever
default applies when it's turned on (Decided by: Agent). The live-default
tier in the resolvers is therefore only reached by such projects or by a
module registered after the project was created.

**Sub-components have the same two org levers** (migration `0056`):
`OrganizationModuleSubComponentDefault.enabled` is a hard floor (also the
effective value for org-scoped artefacts) and `default_project_enabled` is
what gets copied. `resolve_org_subcomponent_state` returns both.

`GET`/`PUT /projects/{id}/modules/{module_key}/enablement` and
`GET`/`PUT .../subcomponents[/{subcomponent_key}]`
(`app.routers.projects.module_roles`) are the project surface; the former
`DELETE` "reset to org default" endpoints were removed — with copied
values there is no live default to reset to, so a reset is just a `PUT`.
`GET /projects/{id}/modules` (no `module_key`) lists every registered
module with this project's own effective state in one call — the bulk
discovery endpoint a Project Admin "Modules" tab needs to know which
modules exist to list at all, since `GET /orgs/{id}/modules` is org-admin-
gated and the per-module endpoint above requires already knowing every
`module_key` to iterate.

**Not purely additive — Phase 4's own resolution had to be repointed.**
`is_module_subcomponent_enabled`'s first (whole-module) check used to call
the org-only `is_module_enabled` directly; it now calls this phase's
`is_module_enabled_for_project` instead, so a project-level whole-module
override correctly cascades to disable/enable that module's every
sub-component too — not just the org-level disable case Phase 4 alone
could see. Org-scoped artefacts are unaffected by this phase either way:
`require_org_module_enabled`/`is_org_module_subcomponent_enabled` remain
untouched, the same "no project to hold an override against" reasoning
Phase 4 already applied to org-scoped sub-component gating. **Frontend
built** (2026-09-29, same later pass as Phase 4's own): the Project Admin
**Modules** tab (`ProjectAdminPage.tsx`, a new core nav entry — not a
`moduleAdminSections` module-contributed panel) renders every registered
module with an `OverridePill` (`custom={has_project_override}`) alongside
its `ToggleSwitch`, and the same shape one level down for each module's own
sub-components — generic over the registry, so no per-module frontend
work is needed here either.

---

### 2c. Holds: a module that stays switched on

A module that must be on in some projects declares `ModuleDefinition.hold_provider` (`ModuleHoldProvider`,
`modules/seams.py`). Traceability & Governance is the one user: an applying Enforced profile keeps the module and every
part on, and the control of project policy keeps the part of each kind a project may not define on (`modules/traceability/hold.py`). Core imports nothing from the module.

```mermaid
flowchart TD
    F{"Entitled and organisation On?"} -->|no| OFF["Off: a hold never crosses this floor"]
    F -->|yes| S{"Project's stored state on?"}
    S -->|yes| ON["On"]
    S -->|no| H{"Hold applies?"}
    H -->|yes| ON
    H -->|no| OFF2["Off"]
```

| Member | Answers |
|---|---|
| `source_label` | What one source is called in messages |
| `for_project(db, project_id)` | `ModuleHold(sources, sub_components, source_label)` or `None`; a hold's own `source_label` overrides the provider's |
| `for_organization(db, organization_id)` | Every held project, in a number of reads independent of the project count |

- **Resolution.** `is_module_enabled_for_project` and `is_module_subcomponent_enabled` apply the hold, so every gate,
  list and reconciliation agrees. Core adds whatever a named sub-component `requires`.
- **Cost.** `for_project` is asked only when a stored switch is off, so a project with the module on pays nothing. A
  provider returns after one read where it has nothing to hold, and never asks whether its own module is enabled.
- **Switches.** The project switch routes refuse to turn a held module or part off (409 naming the sources) and report
  `kept_on_by`. The stored switch is kept and decides again on release.
- **Use warnings.** `services/module_use.py` counts the active projects using a module. The organisation settings ask
  first when a hold applies (`GET .../modules/{key}/use-summary`); each server change has a `.../preview` route that runs
  the change in a rolled-back savepoint and reports the organisations that would lose a module they use. A server role is
  given an organisation's project count only if it also administers it. The project list filters by `module=key[:part]`.

## 3. `ModuleDefinition`: the contract

Everything a module declares about itself is one `ModuleDefinition` value
(a frozen dataclass, `app.modules.registry.ModuleDefinition`):

```python
@dataclass(frozen=True)
class ModuleDefinition:
    key: str                                    # stable, unique — e.g. "compliance"
    name: str                                   # display name
    description: str
    version: str                                # the module's own version string
    default_enabled: bool                       # default for an entitled org with no override row
    implemented: bool                           # False for a registered-but-not-yet-live placeholder
    get_router: Callable[[], APIRouter | None]   # called once; None if no HTTP endpoints
    roles: tuple[ModuleRoleDefinition, ...] = ()  # module-contributed RBAC roles
    sub_components: tuple[ModuleSubComponentDefinition, ...] = ()  # independently-toggleable pieces (§2a)
    administrative_permissions: tuple[ModuleAdministrativePermission, ...] = ()  # bare permission atoms the module adds (§4l16)
    record_subtypes: dict[str, RecordSubtypeResolver] = {}  # {artefact type: record -> sub-type key} (§4l16)
    review_adapters: dict[str, ReviewAdapter] = {}  # {artefact type: how the review engine reads its schedule and reminds} (§4l16, §4l17)
    no_lifecycle: dict[str, str] = {}  # {record type: reason} for a registered type with no status path; a test fails for a type with neither this nor `lifecycles` (§4l15)
    approval_gates: dict[str, ApprovalGateDefinition] = {}  # {record type: label and record context} for an approval gate with no lifecycle (§4l17)
    baseline_check_providers: tuple[BaselineCheckProvider, ...] = ()  # checks run before a baseline (§4l16)
    policy_resolvers: tuple[PolicyResolver, ...] = ()  # which policy applies at each core engine seam (§4l16)
    profile_contributors: tuple[ProfileContributor, ...] = ()  # policy tables a governance profile can own (§4l17)
    managed_group_providers: tuple[ManagedGroupProvider, ...] = ()  # groups your module requires projects to hold (§4l18)
    hold_provider: ModuleHoldProvider | None = None  # projects the module stays switched on in (§2c)
    definition_kinds: tuple[ProjectDefinitionKind, ...] = ()  # kinds of policy a project defines for itself, which the organisation may limit (§4l20)
    health_providers: tuple[HealthProvider, ...] = ()  # how your record types report progress to governance health (§4l17)
    record_list_filters: tuple[RecordListFilter, ...] = ()  # named filters every record list offers (§4l17)
    record_column_contributors: tuple[RecordColumnContributor, ...] = ()  # read-only columns on every record list, export and report (§4l17)
    stage_workflow_references: Callable[[Session, uuid.UUID], list[str]] | None = None  # names of what refers to an organisation stage workflow, so it cannot be deleted while referenced (§4l17)
    scoring_schemes: tuple[ScoringSchemeDefinition, ...] = ()  # configurable scoring matrices (§4d)
    scoring_target_providers: dict[str, Callable[[Session, UUID], list[ScoringTarget]]] = {}  # records others score against (§4e)
    demand_party_providers: dict[str, Callable[[Session, UUID, Sequence[UUID]], dict[UUID, list[DemandParty]]]] = {}  # who a record stands for (§4e2)
    artefact_summary_providers: dict[str, ArtefactSummaryProvider] = {}  # records others link to (§4f)
    default_code_prefixes: dict[str, str] = {}  # {artefact type: built-in PREFIX of its record codes} (§4l12)
    no_code_prefix: dict[str, str] = {}  # artefact types with no PREFIX-nnn code, with the reason (§4l12)
    search_providers: dict[str, ArtefactSearchProvider] = {}  # records the global search finds (§4j)
    not_searchable: dict[str, str] = {}  # artefact types deliberately outside the search, with the reason (§4j)
    activity_action_kinds: dict[str, str] = {}  # {audit action: kind} for the project History page's Change filter (§4l7)
    activity_link_ends: dict[str, ActivityLinkEndsReader] = {}  # {link event type: reader of its two records} (§4l7)
    activity_metadata_types: dict[str, str] = {}  # {event entity type: metadata group} for the History Type filter (§4l7)
    search_scopes: dict[str, SearchScope] = {}  # extra places the search can be scoped to (§4j)
    record_tables: dict[str, RecordTableProvider] = {}  # a type's list as an exportable, importable table (§4l)
    not_importable: dict[str, str] = {}  # artefact types whose records import cannot author, with the reason (§4l)
    scaling_probes: dict[str, ScalingProbe] = {}  # how the scaling-shape guard fills and reads a type through its API
    no_scaling_probe: dict[str, str] = {}  # artefact types the guard cannot fill through an API, with the reason
    report_fields: dict[str, ReportFieldProvider] = {}  # fields a custom report layout may use for a type (§4m)
    not_reportable: dict[str, str] = {}  # artefact types deliberately outside custom reports, with the reason (§4m)
    report_starter_sections: tuple[ReportStarterSection, ...] = ()  # your parts of the platform's starter report layouts (§4v)
    report_snippets: tuple[ReportSnippet, ...] = ()  # fragments of a report layout the designer can insert, about your records (§4aa)
    link_type_seeds: tuple[LinkTypeSeed, ...] = ()  # link types you ship; any artefact links to any by default (§4f-bis)
    not_linkable: dict[str, str] = {}  # artefact types that take no links at all, with the reason (§4f-bis)
    reports: tuple[ReportDefinition, ...] = ()  # reports core serves for you (§4g)
    notification_types: tuple[NotificationTypeDefinition, ...] = ()  # notification kinds you send (§4h)
    on_artefact_changed: Callable[[Session, ArtefactChange], None] | None = None  # react to another module's artefact changing (§4h)
    on_record_deleted: Callable[[Session, str, uuid.UUID, uuid.UUID], None] | None = None  # drop references to a record deleted for good (§4h)
    link_detail_providers: Mapping[str, LinkDetailProvider] = {}  # words shown beside the dedicated links you keep, by source type (§4h)
    scheduled_jobs: tuple[ModuleScheduledJob, ...] = ()  # sweeps core's scheduler runs for you: daily, or hourly with hour=None
    frontend_manifest: ModuleFrontendManifest | None = None
    mcp_tools: tuple[McpToolDefinition, ...] = ()
    mcp_guidance: str = ""  # agent usage guidance, required when mcp_tools is non-empty
    mcp_id_sources: Mapping[str, str] = {}  # {param or "tool.param": listing tool} for a required *_id that names none
    models_import_path: str | None = None       # dotted path to your ORM models module
    migrations_import_path: str | None = None   # dotted path to a module exposing run_migrations(connection)
    get_project_router: Callable[[], APIRouter | None] | None = None  # optional 2nd, project-scoped router
    get_global_router: Callable[[], APIRouter | None] | None = None  # optional 3rd, id-less router
    resolve_file_owner_project_id: Callable[[Session, UUID], UUID | None] | None = None  # file-download auth hook
```

**`get_router` vs. `get_project_router`**: `get_router()` mounts at
`/api/v1/orgs/{organization_id}/modules/<key>/...` — the org-scoped root
every module before Compliance's Phase 7 used exclusively. If your module
also has endpoints that should live at `/api/v1/projects/{project_id}/
modules/<key>/...` instead (no `organization_id` in the path at all),
declare a second router via `get_project_router`. The main reason to want
one: an MCP tool proxying to a project-scoped endpoint can only declare
`project_id` as its path parameter — mirroring hand-written tools like
`get_project(project_id)` — if the underlying route has no
`{organization_id}` placeholder to also require. `build_mcp_tool_manifest`
validates each tool's `path_template` against *either* of your two router
prefixes (whichever one actually has a matching route), so a tool
declaring a `path_template` under `get_project_router()`'s prefix is
checked against that router, not `get_router()`'s. `app.main`'s mount loop
mounts both the same way; leave this `None` if you have no project-scoped
endpoints of your own (most modules).

**`get_global_router` (plans/completed/compliance-module-plan.md Phase 18)** is a third,
optional router for the rarer case where an endpoint has *no* single org or
project id in its own path at all — Compliance's own example is `GET
/api/v1/compliance/nav-visibility`, which aggregates across every org the
caller belongs to, and `GET /api/v1/compliance/standards/{standard_id}`,
which resolves its owning org from the standard's own id rather than a path
parameter. `app.main`'s mount loop mounts it the same way as the other two,
with no second gate applied at the mount-loop level — a route here must do
its own org/project resolution and access check internally, using `app.
services.rbac.require_org_access_and_module_enabled(db, current_user,
organization_id, module_key)` once you've resolved the relevant org id from
wherever your endpoint's own identifier leads to it. Leave this `None`
unless you have a genuinely id-less endpoint (most modules never will).

`key` and every `role_key` a module declares are load-bearing identifiers —
they're used as plain string keys in database rows (entitlement, enablement,
role grants), not foreign keys into a "modules" table, since modules are
defined in code, not as rows. **Never change a module's `key` or an existing
role's `role_key` once a deployment has data keyed on it.**

**If your module has its own database tables**, set `models_import_path` to
the dotted path of the module that defines them (e.g.
`"app.modules.compliance.models"`) — `import_all_module_models()` imports it
for you at the right time, so `Base.metadata` includes your tables for
Alembic's own comparisons without you having to touch `alembic/env.py` or
`tests/conftest.py` at all. This is purely an in-process Python import; it
never touches a real database on its own.

Getting your tables to actually *exist* in a real database is a separate
step, and where it happens depends on how your module is loaded:

- **First-party** (shipped inside `backend/app/modules/`, added to
  `INSTALLED_MODULES`): ship a real Alembic migration and set
  `migrations_dir` to its directory, relative to `backend/` (e.g.
  `"app/modules/compliance/migrations"` — Compliance's own
  `migrations/0026_compliance_data_model.py` is a worked example) —
  reviewed in a normal PR, exactly like every other first-party migration.
  Colocating it with the rest of your module's own code (models/service/
  router/tests) rather than dropping it into the flat, shared
  `backend/alembic/versions/` directory is a plans/completed/compliance-module-plan.md
  Phase 11 follow-up: `app.modules.registry.configure_alembic_version_
  locations` adds every registered module's `migrations_dir` to Alembic's
  own multi-directory `version_locations`, so your migration still
  participates in the exact same single, linear, reviewed chain — this is
  a file-location convenience, not a second, less-reviewed path (see that
  function's own docstring for why this doesn't reopen the trust-boundary
  reasoning below). Number your revision file to continue the existing
  chain's own sequence regardless of which directory the previous head
  lives in (check `python scripts/db.py heads`, not just your own module's
  directory, before picking the next number) — Alembic resolves the chain
  by each file's own `down_revision` string, not by directory, but this
  repo's own numbering convention is still project-wide sequential, for a
  human skimming `python scripts/db.py history` to follow easily. Write
  and run your migration via `python scripts/db.py revision`/`upgrade`/
  `history`/etc. (from `backend/`), not bare `alembic <command>` — the
  wrapper is what actually wires `configure_alembic_version_locations` in
  before dispatching, so a bare `alembic` invocation using this repo's own
  `alembic.ini` directly would only ever see the core directory, missing
  every module's own migrations entirely; see `scripts/db.py`'s own module
  docstring. Leave `migrations_import_path` unset; it is ignored for a
  first-party module even if you do set it.
- **External** (loaded via `EXTRA_MODULES_PATH` or a `pip`-installed entry
  point, only when the deployment operator has set `ALLOW_EXTERNAL_MODULES`):
  set `migrations_import_path` to a module exposing
  `run_migrations(connection) -> None`. It's called automatically at every
  startup, each module in its own transaction — so it must be **idempotent**
  (`CREATE TABLE IF NOT EXISTS`, etc., the same style every migration in this
  repo already uses), since there's no per-module revision tracking. See
  "Adding an external module by mounting a directory" in
  [deployment.md](deployment.md) for the full operator-facing walkthrough.
  (An external module *could* alternatively set `migrations_dir` instead,
  since that mechanism is honoured for any registered module — but
  `migrations_import_path` remains the documented, recommended path for an
  external module specifically, since it needs no filesystem access to this
  repo's own `backend/` tree at all, only an importable Python module.)

**If your module lets users attach files** (reusing `services.files.
upload_file`, per the project's own "reuse existing attachment mechanisms"
principle — Compliance's evidence attachments, Phase 8, are the first
example), set `resolve_file_owner_project_id` so the single, generic,
module-agnostic `GET /api/v1/files/{id}` download endpoint
(`app.routers.files.download_file`) can authorize your attachments too,
without that core router importing anything from your module directly.
It takes `(db, file_id)` and returns the owning project's id if your
module's own file-link table (e.g. `ComplianceEvidenceFile`) references
that file, else `None` — `app.modules.registry.resolve_module_file_
project_id` tries every registered module's hook, in registry order,
until one matches. Leave this `None` if your module has no file
attachments of its own.

**If your module needs to seed its own org-scoped defaults**, set
`on_org_created: Callable[[Session, UUID], None]` — called once,
unconditionally, right after a brand-new `Organization` row is flushed
(`app.routers.orgs.create_organization`/`app.services.bootstrap.
run_bootstrap` both call `run_on_org_created_hooks`, never importing your
module directly). Add rows, don't commit — the caller commits once for the
whole org-creation transaction. This is for defaults every organisation
should simply have (Compliance's own default action types are the
existing example) — there is no "on module enabled" callback to hook into
instead, so org-creation time is the one deterministic point that can't
race or double-seed regardless of your module's own `default_enabled`
policy.

**If your module has *optional* seeding a human should choose, not
unconditional defaults** (Decision Management's three seeded ADR template
packs are the first example — plans/module-04-decision-management-plan.md
Phase 1), use `org_creation_choices`/`on_org_created_with_choices` instead
of `on_org_created`:

```python
org_creation_choices: tuple[OrgCreationChoiceOption, ...] = ()
on_org_created_with_choices: Callable[[Session, UUID, frozenset[str]], None] | None = None
```

Declare each option as an `OrgCreationChoiceOption` (`key`, `group_label`,
`label`, `description`, `default_selected`) — `key` should be namespaced
with your module's own key (e.g. `"decisions:adr_madr"`) so it can never
collide with another module's choice. `GET /orgs/creation-choices` returns
every registered module's options (via `get_org_creation_choices()`) for
the org-creation form to render generically, grouped by `group_label`;
`POST /orgs`'s `module_choice_keys` field carries back whichever keys the
caller checked. Your `on_org_created_with_choices` hook receives the full
resolved set of selected keys across *every* module, not just your own —
filter to your own prefix before acting. If the caller creates an
organisation without passing `module_choice_keys` at all (an API caller,
script, or `services.bootstrap.run_bootstrap` that predates your module),
the resolved set falls back to every option with `default_selected=True`
(`default_org_creation_choice_keys()`), so your module still gets sensible
defaults without that caller needing to know your choices exist. Leave
both fields at their defaults (empty tuple, `None`) if your module has
nothing optional to offer at org-creation time — most modules never will.

---

## 4. Module-contributed RBAC

A module can declare its own named roles without touching the core
`OrgRole`/`ProjectRole` enums:

```python
ModuleRoleDefinition(
    role_key="compliance_manager",
    name="Compliance Manager",
    description="Can create and publish compliance standards for this organisation.",
    scope="org",   # or "project"
)
```

Nothing stops a module from declaring **both** an org-scoped and a
project-scoped role that mean the same conceptual thing at two different
levels — Context & Strategy (`docs/plans/module-01-context-and-strategy-
plan.md`) is the first module whose own artefact (a Strategy) is itself
scoped at either level, so it registers `strategy_owner`/`strategy_approver`
(project) *and* `org_strategy_owner`/`org_strategy_approver` (org) side by
side, picking whichever pair applies per-row from the artefact's own
`scope` column. No mechanism change was needed for this — `scope` was
already a plain per-role string, not a fixed choice a module makes once for
its whole role set. Context & Strategy's own Phase 2 (Future State, since merged into Strategy as a type) repeated
this exact pattern a second time in the same module, for a second artefact
type — `future_state_owner`/`future_state_approver` (project) and
`org_future_state_owner`/`org_future_state_approver` (org) — bringing that
one module to eight roles total, confirming the mechanism scales to more
than one org/project-dual-scoped artefact per module without any further
change. Phase 3 (Pain Points) then adds two more roles that deliberately
*don't* follow this dual-scope pairing at all — `pain_point_manager` is
project-scoped only (Pain Point itself has no organisation-level record,
unlike Strategy/Future State, so there is no `org_pain_point_manager`
counterpart to pair it with), and `pain_point_type_admin` is org-scoped
only, gating a different table (`PainPointTypeDefinition`) than the one
`pain_point_manager` gates. Confirms `scope` was never actually a
per-artefact-type constraint — a module is free to mix single-scope roles
alongside dual-scope pairs in the same `roles` tuple as its own artefacts'
shapes actually require, not obligated to always declare both halves of a
pair. Phase 4 (Guiding Principles) goes back to the dual-scope pairing —
`guiding_principle_owner`/`guiding_principle_approver` (project) and
`org_guiding_principle_owner`/`org_guiding_principle_approver` (org) —
since Guiding Principle, like Strategy/Future State and unlike Pain Point,
is itself scoped at either level; this brings Context & Strategy to
fourteen roles total across four artefact types, three of which follow the
dual-scope pattern (four roles each) and one (Pain Point, two roles) which
doesn't. Phase 5 (Open Questions) adds a third shape neither of the first
two covers: `open_question_owner`/`open_question_resolver` — two roles,
like Pain Point (Open Question has no organisation scope either), but
*not* a single role the way Pain Point's own two-tier permission model
collapses to. Source overview §9.4 names three distinct tiers (broad
project members; "Question Owner / Project Manager"; a separate "Decision
Maker"), so this phase's two roles split "change status" from "resolve"
rather than one role covering every decide-tier action the way `pain_
point_manager` does — confirming a module's roles are free to mix all
three shapes (dual-scope pairs, a single project-only role, or two
project-only roles) as each artefact's own source text actually requires,
not obligated to reuse whichever shape a sibling artefact in the same
module already happened to need. This brings Context & Strategy to sixteen
roles total across five artefact types.

At every process startup, `sync_module_role_definitions` mirrors the live
registry's roles into a `module_role_definitions` table — deliberately
**append-only** (a role is never deleted from this table just because its
module was uninstalled), so a historical grant made while a module was
registered still resolves to a real display name later, even after the
module is removed. Actual grants live in `user_module_roles`, a direct-grant
table (`user_id`, `module_key`, `role_key`, `organization_id`, optional
`project_id`) — there is still no *project-hierarchy* inheritance for module
roles, unlike core `ProjectRole`s. **Group-based grants were added by module
system Phase 30**, reversing V1's original "direct grants only" scope
boundary: `group_module_roles` (`org_group_id` in place of `user_id`,
otherwise identical) lets a role be granted to an organisation group as a
whole, resolved for every transitive member of that group at check time
(`services/rbac.py::_has_module_role_grant`'s group-grant branch, via
`effective_org_group_member_ids`) — mirroring `OrgGroupProjectRole`'s own
already-shipped group-grant precedent for core `ProjectRole`s one tier up.
This was a deliberate, user-requested reversal (see `docs/compliance-
module-plan.md` Phase 30 and its `docs/decisions.md` entry), not a walk-back
of the *hierarchy*-inheritance boundary above, which module roles still
don't have.

A module gates an endpoint on one of its own roles with
`require_module_role(module_key, role_key)`. The check composes with the
core RBAC model rather than replacing it — a caller is authorized if **any**
of the following hold:

```mermaid
flowchart TD
    START["Request to a require_module_role-gated endpoint"]
    MODCHECK{"Module effectively enabled for this org?"}
    START --> MODCHECK
    MODCHECK -->|no| N404["404"]
    MODCHECK -->|yes| ADMIN{"Org-scoped role: caller is ORG_ADMIN? Project-scoped role: caller is PROJECT_MANAGER?"}
    ADMIN -->|yes| OK
    ADMIN -->|no| GRANT{"Caller holds the specific module role grant?"}
    GRANT -->|yes| OK
    GRANT -->|no| N403["403"]
```

In other words: a higher-tier admin never needs the narrower module role
explicitly granted too — the same principle already applied to core roles. The server administrator role is not such a
tier: it gives no access inside an organisation. A route that only grants or revokes a module's roles may pass
`role_grant=True` to `require_module_role` to admit it; a route that reads or writes content never does.

**UI convention:** a module's roles are never rendered as a bespoke
grant/revoke control. The existing `MultiSelectDropdown` roles column on the
org admin Users table and the project members table merges in whichever
module roles are currently offered (declared by a currently-*enabled*
module) alongside the fixed core-role options — same checkbox, same
accessible labelling, same component, for every role in the system.

**A role of one part of a module** names it in `sub_component`. While that sub-component is off for the organisation the role is not offered; while it is not in effect in a project the role gives no permission there. Grants are kept.

**A role that another role also carries** is a role link (§4l51).

### 4a. A module-owned entity scope (plans/completed/compliance-module-plan.md Phase 22)

`scope` isn't limited to the two core-recognised literals above. A module
may declare **any other string** as `scope` — a role tied to one specific
row of a first-class entity the module itself owns, narrower than "the
whole org" but with no core-role tier to reuse the way `"project"` reuses
`ProjectRole.PROJECT_MANAGER` one level up. Compliance's own `standards_
manager`/`standards_contributor` (one role per `ComplianceStandard` row)
are the first example:

```python
ModuleRoleDefinition(
    role_key="standards_manager",
    name="Standards Manager",
    description="Full management of one specific compliance standard.",
    scope="standard",
    # Compliance's own org-scoped role also satisfies a standard-scoped
    # check, with no per-standard grant needed — the same "a higher tier
    # already retains full access" principle core roles get for free one
    # level up, extended one tier further down since there's no core role
    # to reuse here.
    overridden_by=(("org", "compliance_manager"),),
    # Resolves a `standard_id` (read off the request's own path parameters,
    # at the key "standard_id" for scope="standard") to its owning
    # organisation — required for any scope other than "org"/"project".
    resolve_entity_organization_id=resolve_standard_organization_id,
)
```

`require_module_role(module_key, role_key)` handles this generically: for
a non-core `scope`, it reads the entity's id off the request's resolved
path parameters at `f"{scope}_id"` (e.g. `standard_id` for `scope=
"standard"`), calls `resolve_entity_organization_id` to learn which
organisation it belongs to (the same role `_project_organization_id` plays
for `"project"`-scoped roles), then applies the identical module-enabled /
2FA / frame-scope checks every other scope gets, before checking (in order)
`OrgRole.ORG_ADMIN` on that organisation, the caller's
own direct grant at this exact entity, and finally each role named in
`overridden_by`. Grant rows use the same `user_module_roles` table, with one
more nullable column: `scope_entity_id` (the generalised sibling of
`project_id`) — a bare `UUID`, not a foreign key, since (like `module_key`/
`role_key`) which table it points into is owned entirely by the declaring
module, not by this core table.

**Composing two of a module's own roles into one check:** `require_module_
role` only ever checks a single `(module_key, role_key)` pair. A module
that needs an "either of my own two roles" gate (Compliance's own
"`standards_manager` OR `standards_contributor` may edit a draft" check) —
composes the reusable predicate, `app.services.rbac.user_satisfies_module_
role`, directly: build two ordinary `require_module_role(...)` dependencies
(one per role) and try the first, falling back to the second on a 403 (never
on a 404 — a disabled module or absent entity should propagate immediately).
See `app.modules.compliance.router._require_standard_manage_or_contribute`
for the actual implementation — this is the pattern to copy, not a special
case to work around.

**A module-owned entity scope can also need its own "always at least one X"
floor**, the same way a project always needs at least one `PROJECT_MANAGER`.
There is no generic mechanism for this (it's inherently module-specific —
what "empty" means and how to detect it varies per entity), but the generic
hook a module needing one should reach for is `ModuleDefinition.validate_
org_group_member_removal` (Phase 22's own addition, alongside this scope
mechanism) — see §4b below.

### 4b. `validate_org_group_member_removal`: a module's own floor tied to an `OrgGroup`

Compliance's `standards_manager` floor has a second satisfaction path
besides a direct per-standard grant: an org can designate one `OrgGroup` as
its fallback compliance-managers group, whose every current member counts
as an effective `standards_manager` for any standard with no explicit grant
of its own (§3, "defaulting to a group of all compliance managers where
roles are SSO-managed" — the group may already be `idp_synced_group_name`-
mapped, reusing the existing SSO group-sync mechanism as-is, no new sync
plumbing needed). This raises a floor question `app.routers.orgs.remove_
org_group_member` has no way to answer on its own: removing this group's
last member could leave a standard with zero managers.

`ModuleDefinition.validate_org_group_member_removal: Callable[[Session,
UUID, UUID], str | None]` is the generic hook this needs — `remove_org_
group_member` calls every registered module's copy (via `app.modules.
registry.run_org_group_member_removal_hooks`) before removing a genuine
*user* member (never a nested-group member) from any `OrgGroup`, stopping
at the first one that returns a non-`None` block message (400'd verbatim).
A module with no group-based floor concept of its own (every module before
Compliance's Phase 22) simply returns `None` (the default) and is skipped —
core code never needs to know which modules, if any, care about a given
group being removed from.

This mechanism is distinct from, and predates, module roles' own group-*grant*
capability (§4's `group_module_roles`, added later by Phase 30): it only
ever answers "would this removal break a floor" for the fallback-group path,
it never grants a role on its own — a `group_module_roles` row is a real,
standard-specific grant like any other, just held by a group instead of a
user, and coexists with this floor mechanism rather than replacing it. See
`app.modules.compliance.service.validate_fallback_group_member_removal` for
the reference implementation.

Its whole-group counterpart, `ModuleDefinition.validate_org_group_deletion:
Callable[[Session, UUID], str | None]` (2026-10-05, when org groups became
deletable), is called by `delete_org_group` through `run_org_group_deletion_
hooks` in the same way. Compliance uses it to block deleting the fallback
group while a standard relies on it, since its setting is
`ON DELETE SET NULL` and the floor would otherwise vanish silently (see
`validate_fallback_group_deletion`). `ModuleDefinition.validate_project_group_deletion` is the same for a project group (the endpoint answers 409).

`ModuleDefinition.artefact_ids_in_organization: Callable[[Session, UUID],
set[UUID]]` (2026-10-05) returns the ids of a module's own artefacts (of its
`artefact_types`) belonging to an organisation, org-scoped or in its
projects. Org deletion uses it to remove `ArtefactLink` rows, comments and
subscriptions on those artefacts, which have no foreign key core could
cascade through. Any module declaring `artefact_types` should implement it.

### 4c. Fine-Grained Access Control: `ModuleRoleDefinition.permissions`, `subtype_providers`, and `entity_scopes`

Fine-Grained Access Control (`docs/plans/core-fine-grained-access-control-
plan.md`, reclassified from an optional module to a **core** platform
capability, 2026-09-23 — it has no `ModuleDefinition` of its own, unlike
every other module this document describes) adds three small, additive
extension points to the module contract this section already documents,
rather than a new module:

- `ModuleRoleDefinition.permissions: tuple[str, ...] = ()` — the set of
  Fine-Grained Access Control permission-atom strings
  (`app.services.permissions.encode_permission`, e.g.
  `"decision:approve_baseline:"`, or a bare administrative key like
  `"grant_roles"`) a holder of this module-contributed role additionally
  gets, folded into the effective-permission resolution alongside direct
  custom-role grants. Optional and defaulted empty — a module that never
  sets this (every module as of this phase) keeps working exactly as
  before.
- `ModuleDefinition.subtype_providers: dict[str, Callable[[Session, UUID],
  list[str]]] = {}` — maps one of the module's own `artefact_types` values
  to a callable returning that organisation's currently valid sub-type
  values for it, e.g. Decision Management registers `{"decision":
  <a callable returning that org's current Decision Type names>}`. This
  lets a permission atom's optional third dimension (`subtype`) validate
  against a *dynamic, per-organisation* vocabulary a module owns (Decision
  Types are `DecisionTypeDefinition` rows, not a fixed code-level set),
  the same reason `artefact_types` itself exists one layer up — see
  `app.modules.registry.get_subtype_providers`/`get_subtypes`. A module
  with no dynamic sub-type vocabulary of its own simply leaves this empty;
  `subtype=None` (the wildcard, matching every sub-type) remains the only
  option for its artefact types.
- `ModuleDefinition.entity_scopes: dict[str, EntityScopeDefinition] = {}`
  (Phase 5) — registers one of this module's own `ModuleRoleDefinition.
  scope` values (§4a's module-owned entity scope, e.g. compliance's
  `"standard"`) so code *outside* `require_module_role` can resolve/
  enumerate it too: `CustomRoleDefinition.scope` accepts any key present
  here (an org can now define a custom role scoped to one specific
  standard, not just the two core `"org"`/`"project"` values), and `app.
  services.rbac.get_effective_permissions`/`require_permission` gained
  matching optional `entity_scope`/`entity_id` parameters that compose a
  module-role's or custom role's `permissions` against that exact entity —
  see `app.modules.registry.get_all_registered_entity_scopes`. `Entity
  ScopeDefinition` carries `resolve_organization_id` (same contract as
  `ModuleRoleDefinition.resolve_entity_organization_id` — deliberately a
  second, parallel declaration, not a refactor of that field, so `require_
  module_role`'s own entity-scope branch is untouched), `label` (for the
  Role Management UI's scope/entity pickers), and `list_entities` (that
  organisation's current rows of this scope, as `(id, name)` pairs, so the
  frontend never hardcodes a specific module's entities). A module with no
  entity-scoped role of its own (every module before Compliance) simply
  leaves this empty.

Full design and phase-by-phase detail lives in that plan, not here — this
entry exists only so a module author extending either the core `Module
RoleDefinition`/`ModuleDefinition` contract or their own module's roles
knows these fields exist.

### 4d. Scoring schemes: configurable scoring matrices (Module 1 Phase 10)

A module that scores something (Pain Points, Stakeholders and Risks today)
registers a `ScoringSchemeDefinition` on `ModuleDefinition.scoring_schemes`
instead of building its own matrix tables. Core owns storage, resolution,
maths, API and UI; the module only declares keys and defaults.

```mermaid
flowchart LR
    MOD["Module: ScoringSchemeDefinition<br/>axes · models · default bands"] --> REG["registry.get_all_registered_scoring_schemes()"]
    REG --> SVC["services/scoring.py<br/>seed · resolve · compute"]
    SVC --> T1[("scoring_levels<br/>org only")]
    SVC --> T2[("scoring_model_defaults<br/>org + project")]
    SVC --> T3[("scoring_bands<br/>org + project")]
    SVC --> T4[("scoring_cell_ratings<br/>org + project, two-axis models")]
    SVC --> API["/orgs/{id}/scoring-schemes/{key}<br/>/projects/{id}/scoring-schemes/{key}"]
    API --> UI["ScoringSchemeEditor · ProjectScoringSettings<br/>embedded in the module's admin sections"]
```

- **Axes** have ordered, weighted levels (≥2, unique names and weights,
  ordered by weight; the highest is the top level). Seeded per org on
  creation/import and at every startup (`sync_scoring_levels`), so a module
  installed later still gets levels. Org-only: module rows reference levels
  by id.
- **Models** combine axes; score = product of the chosen levels' weights,
  "not scored" if any input is missing. **Bands** use the normalised score
  (score ÷ maximum), so they survive re-weighting.
- **Divisor axes (Module 14 Phase 3).** A model may also name
  `divisor_axis_keys` (an axis where a higher weight is worse, such as
  Effort): score = product of `axis_keys` ÷ product of the divisors, and the
  maximum is every multiplied axis at its top weight with every divisor at its
  *lowest* (`services.scoring.min_axis_weights`, passed to `compute_score` as
  `min_weights`), so the normalised score stays in (0, 1]. A divisor model has
  no cell ratings (`ScoringModelDefinition.supports_cell_ratings`). RICE is
  Reach × Impact × Confidence ÷ Effort. A `weighted_sum` model may name
  divisors too: the importance-weighted sum is divided by the divisors' weights
  and the best case divides by their lowest (Weighted Shortest Job First:
  Cost of Delay ÷ Job size); exponents stay product-only.
- **Scoring targets and axis scope.** A scheme with `target_label` (`persona`)
  scores a record for individual targets as well as for the whole record, and
  each axis says which with `ScoringAxisDefinition.per_target` (a custom axis
  chooses at creation, `scoring_custom_axes.per_target`, and cannot change it,
  because stored scores depend on it; a scheme without a target refuses it).
  The scheme config carries both (`target_label`, `axes[].per_target`) so a
  screen needs no module knowledge. What a record stores for a target is the
  module's own: Context & Strategy holds a General row (every criterion, and
  the default for the per-persona ones) and a row per persona that differs
  (per-persona criteria only), one `pain_point_score_axes` row per criterion.
- **Derived axes (Module 14 Phase 3b).** An axis with
  `ScoringAxisDefinition.derived_source` is read from a number the module
  computes (a weighted demand) instead of being chosen: each of its levels
  carries a `threshold` (`ScoringLevel.threshold`, unique per axis, required
  on a derived axis and refused on an ordinary one, editable like a weight),
  and `services.scoring.derived_level(levels, value)` returns the level with
  the highest threshold not above the value (the lowest level takes anything
  below every threshold). Bucketing, not the raw number, keeps the best case
  defined so bands still normalise. The module decides which source it feeds
  and whether a level chosen manually overrides it; core only stores the name.
- **Custom criteria (Module 14 Phase 3c).** A scheme with
  `allow_custom_criteria` lets an organisation, and each project, define its
  own axes (`scoring_custom_axes` + ordinary `scoring_levels`) and models
  (`scoring_custom_models`: a *product* with divisors and importance
  exponents, or a *weighted sum* with importance percentages totalling 100
  and an optional "lower is better" per axis). The registered criteria can
  only be hidden (the organisation: `scoring_hidden_criteria`; a project: a
  `ProjectDefinitionSuppression` tombstone). The layer is additive and
  inherited down the project chain. A module must read
  `services.scoring_custom.effective_scheme(db, org_id, scheme, project_id)`
  rather than its registered scheme, which returns a plain
  `ScoringSchemeDefinition`, so every other `services.scoring` function works
  on it unchanged. Custom keys are `c_…` (axes) and `m_…` (models), unique per
  organisation and scheme. Endpoints on both tiers: `POST/PATCH/DELETE
  …/axes[/{key}]`, `POST/PATCH/DELETE …/models[/{key}]`, `POST/DELETE
  …/hidden-criteria`. A module carries a tier's definitions in its bundle with
  `export_definitions` / `import_definitions`.
- **Pairwise importances.** A weighted-sum model takes its importances directly
  or from `pairwise_judgements` (`[{preferred, other, strength}]`, strength 1 to
  9), which are stored in the model's `definition["pairwise"]` beside the
  percentages they give, so scoring reads the percentages only. The server
  calculates them (`services.scoring_custom`) and refuses a sent importance that
  differs; an import recalculates them. A `PATCH` with `axes` and no judgements
  enters the importances directly and discards the stored judgements. Every
  scheme with `allow_custom_criteria` has this with no code of its own.
- **Enabled models (Module 14 Phase 3b).** A scheme can show several models
  at once. `scoring_enabled_models` holds the set per organisation or
  project (all-or-nothing like bands); `resolve_enabled_models` resolves
  project → nearest ancestor → org → every registered model, always includes
  the effective default and puts it first; `PUT .../scoring-schemes/{key}/enabled-models`
  on both tiers writes it (`null` inherits). A scheme config carries
  `enabled_model_keys` and `enabled_models_source`. Nothing is stored per
  model: a module derives every enabled model's score on read. A scheme
  that does this sets `side_by_side_models`; the shared scoring screens show
  the "Models shown" setting only then, because no other module reads it. A
  module that shows one model at a time still sets it when its picker offers
  only the enabled models (Pain Points).
- **Scoring screens (Module 14 Phase 5b).** `ScoringSchemeEditor` and
  `ProjectScoringSettings` also hold the threshold field of a derived axis,
  "Models shown" (`side_by_side_models`), and `ScoringCriteria` (a scheme with
  `allow_custom_criteria`): axes and models with their origin, add, edit and
  delete for what the tier defined, hide for anything else, and a Hidden list
  to restore from. A project edits the levels of an axis it defined; every
  other axis's levels stay the organisation's. A module embeds the two
  editors with its scheme key and nothing else.
- **Default model and bands** resolve project → nearest ancestor → org →
  module default (the nested-projects fallback rule). No rows = inherit.
- **Cell ratings (Module 3 Phase 1a).** Thresholds on a product can't
  reproduce a non-monotonic matrix (a 5 × 1 cell rated differently from its
  score), so a **two-axis** model may also carry explicit
  `(first-axis level, second-axis level) → band label` rows
  (`scoring_cell_ratings`, `PUT .../models/{model}/cell-ratings`, same
  org/project endpoints and gating as bands). The label must exist in the
  scope's effective bands (bands a scope's own cells still use can't be
  removed or renamed); a set is all-or-nothing and resolves project →
  ancestor → org with no system default; a deleted level takes its cells
  with it. In `services.scoring.compute_score`, pass `level_ids` and
  `cell_ratings` (from `resolve_effective_cell_ratings`/`to_cell_ratings`) and
  a pinned cell wins over the thresholds for that cell only. A *blend* of
  several cells (an average across personas, say) is not a cell, so it keeps
  the threshold bands; a single scored entry keeps its cell band.
- **Gating:** reads need org membership (org endpoints) or project
  view-or-manage (project endpoints); org writes need org admin or the
  scheme's `admin_role_key` module role; project writes need
  `require_project_manage`. All 404 when the module is disabled. Writes are
  audit-logged.
- **Level references:** set `count_level_usage`/`reassign_level_usage`
  once your own rows reference levels, so core can block a delete or
  reassign references to another level on the same axis. Stakeholders
  (Module 2) is the first to do so: its versioned rows hold
  `influence_level_id`/`interest_level_id`, the hooks count and move only
  *current* versions, and a historic version's reference is cleared by the
  foreign key's `ON DELETE SET NULL` instead of rewriting history.
  Risk Management (Module 3) follows the same pattern with six level columns (inherent and residual
  Likelihood, Consequence and Detectability) and derives each risk's rating at read time
  (`modules/risk_management/ratings.py`), so nothing about a rating is stored.
- **Delegates.** An `orgAdminSections` entry that someone other than an organisation administrator may use declares
  `delegates: { permission }` or `delegates: { moduleRole }`; the page reads `GET /orgs/{id}/my-access` and offers a
  non-administrator only those sections. The section's reads must work for that delegate: use
  `GET /orgs/{id}/enabled-modules`, not the administrator-only module lists.
- **UI:** embed `ScoringSchemeEditor` (org) and `ProjectScoringSettings`
  (project) in your own `orgAdminSections`/`projectAdminSections`, passing
  your scheme key. `ScoringLevelPicker`, `ScoringModelSwitcher` and
  `ScoringMatrixChart` are the shared scoring/viewing components;
  `ScoringCellRatingsEditor` (inside `ScoringModelBands`) edits cell ratings.

#### Pairwise comparison (the Analytic Hierarchy Process)

Core turns answers to "which of these two matters more" into weights for any
set of items; a module calls it and stores the judgements in its own rows.

```mermaid
flowchart LR
    UI["PairwiseJudgements<br/>(controlled component)"] -->|"judgements"| M["Module's own row"]
    M --> PY["services/pairwise.py<br/>evaluate()"]
    PY --> R["weights · missing · conflicts<br/>close · consistency · next question"]
    TS["utils/pairwise.ts<br/>evaluatePairwise()"] --> UI
    G["scripts/generate_pairwise_cases.py"] -->|"shared cases"| TS
    PY --> G
```

- **Judgement:** `{preferred, other, strength}`, one per pair, strength 1
  (equal) to 9 (extremely more).
- **Result:** `evaluate(items, judgements, max_items=)` returns weights by
  logarithmic least squares, which works on a partial set; `None` and the
  `missing` items until the judgements connect every item. The consistency
  ratio is given for a complete set of 3 to 15 items. Nothing in it blocks a
  save.
- **Percentages:** `to_percentages` rounds to one decimal place and totals
  exactly 100.
- **Limit:** pass `settings.pairwise_max_items` (`PAIRWISE_MAX_ITEMS`); a larger
  set raises `PairwiseError`.
- **Two implementations, one set of cases.** The browser calculates what it
  shows and the server what is stored. A change to either runs
  `python scripts/generate_pairwise_cases.py` in `backend/`;
  `tests/test_pairwise.py` and `utils/pairwise.stories.tsx` fail when they
  differ.
- **UI:** `PairwiseJudgements` takes `items`, `judgements`, `onChange` and
  optionally the `question` it asks.

---

### 4h. Notification types and change hooks (Module 3 Phase 4)

Two generic extension points let a module send its own notifications and react
to changes elsewhere, without editing a core file.

```mermaid
flowchart LR
    ED["Edit of any registered record<br/>(content_changes)"] --> N["notify_artefact_changed"]
    AR["Archive or withdraw<br/>(core service)"] --> N
    N -- "ArtefactChange" --> H["each module's on_artefact_changed"]
    H --> V["flag dependents<br/>(a Risk verdict, a comparison's scores)"]
    H --> NO["notifications.notify(type=module key)"]
    SJ["scheduled_jobs<br/>(daily sweep)"] --> NO
    NO --> P["preferences list<br/>core + registered types"]
```

- **`notification_types`** declares `NotificationTypeDefinition(key, label)`
  kinds (prefix the key with the module key, e.g. `risk_review_due`).
  `Notification.type` and `NotificationPreference.type` are plain strings
  validated against core's `NotificationType` plus every registered module's
  declarations (`get_all_notification_types`), so a module never adds a member
  to core's closed enum. `services.notifications.notify` accepts either form and
  raises `ValueError` for an unregistered key. The preferences API returns
  `label` for module types; core types are labelled by the frontend string table.
  To make a notification open something, declare **target kinds** for the type
  (`NotificationTypeDefinition.target_kinds`, ordered) and send the record's
  registered artefact type as `entity_type` and its id as `entity_id`. The bell,
  the notification list and the email all open `/notifications/:id`, which calls
  the one browser resolver (`modules/notificationTargets.ts`): it tries the
  type's kinds in order and opens the first whose data the notification carries
  (the `record` kind opens the record through the owning module's
  `artefactPaths`), else shows the full message. `GET /notifications/{id}`
  returns `subject_available` (false for a project the person can no longer open,
  by `link_nesting.can_open_project`, or an organisation they have left), and the
  detail page then states that access ended instead of ending on an error. A kind only the module can
  open goes in `ModuleDefinition.notification_target_kinds` with a resolver on
  `TierAModuleDefinition.notificationTargets`; kinds for a type that core's enum
  defines but the module owns (Compliance's) go in
  `ModuleDefinition.notification_targets`. `test_notification_targets.py` fails
  for a type with no kind or a kind outside the vocabulary,
  `notificationTargetKinds.json` must equal the backend vocabulary, and
  `notificationTargets.stories.tsx` fails for a kind with no resolver or one that
  opens no mounted route.
- **`on_artefact_changed`** is called with an `ArtefactChange` (`artefact_type`,
  `artefact_id`, `project_id`, `kind` of `content_changed` or `archived`,
  `summary`, `actor_id`) by `services.artefact_changes.notify_artefact_changed`,
  inside the changing request's transaction (never commit). An edit of the title or a
  descriptive text field of any registered type is announced by
  `services.content_changes`, which reads the fields from the type's search provider and
  the edits from the session, so an owning module calls nothing. A requirement's content
  edits come from its own version path. Archival, withdrawal and reinstatement are
  announced too; a status, owner or date is not.
  A hook that raises is logged and rolled back to a savepoint, so a dependent's
  bookkeeping can never fail the edit. Risk uses it to detect that the artefact
  behind an effective treatment verdict changed; it flags, it does not rewrite.
- **`artefact_dependents(db, refs)`**, declared beside `on_artefact_changed`, returns which
  of the changed records the module has something resting on. It is asked once for all the
  records a transaction edited, and the hook runs for those records only.
- **`on_record_deleted(db, artefact_type, record_id, actor_id)`** is for a module that
  holds another module's record id in a column. The owner of a record that is deleted for
  good calls `services.artefact_changes.notify_record_deleted` in the same transaction;
  each hook clears its references and audits that, and never commits. **Every deletion for
  good makes this call**, also for a record removed with its parent. The deletion may be the
  erasure of a person, so a module that keeps a record's title beside its id removes the title.
- **`link_detail_providers`** is for a module that keeps a link through an action of its
  own (a link type with `dedicated_endpoint`). Given those links in one batch, the provider
  returns a short line for each, which the link graph sends as `detail` and the Links panel
  shows beside the record. Workflow Capture names the lanes an actor stands in.

### 4i. Principal references: a field that names a user or a group (Users and groups parity, Phase 1)

A module field that names an owner, assignee or reviewer is built as a **principal**: a `<name>_type` / `<name>_id` column pair (`models/principal.py` helpers) holding a user, an organisation group or a project group, written through `services/principals.py` (`validate_principal`, `is_principal_member`, `principal_filter_clause`, `principal_recipients`, `principal_labels`, `principal_to_bundle` / `principal_from_bundle`; a bundle importer calls `principal_columns_from_bundle`, which also reads an older bundle's `<field>_email`). Declare each pair so core can find what still names a group without importing the module:

```python
PrincipalReference(model=Decision, field="owner", label="decision owners",
                   audit_entity_type="decision", mandatory=True)
```

```mermaid
flowchart LR
    M["ModuleDefinition.principal_references"] --> S["services.principals"]
    C["CORE_PRINCIPAL_REFERENCES"] --> S
    S --> U["GET groups/{id}/usage"]
    S --> D["DELETE groups/{id} (replace or clear)"]
```

Deleting a group is blocked (409) while a declared field names it, until every row is handed to a replacement or an optional field is cleared; a `mandatory` field always needs a replacement. Set `live_filter` on a versioned table so only current rows count; older versions keep the recorded id and show as a deleted group; on a version table also set `record_id_field` (`"persona_id"`) so the audit event names the record, not the version row (Stakeholders & Personas does both). Actor fields (`created_by`, `decided_by`) are not principals. A group confers no right of its own: use membership only as one more way to satisfy an "is the owner" check.

## 5. Frontend integration: Tier A and Tier B

A module's UI is registered one of two ways, chosen per module:

```mermaid
flowchart TD
    subgraph TierA["Tier A: installed"]
        TAROUTES["Module's own route components"]
        TAIMPORT["Direct import of the real Toast, Modal, ConfirmDialog, DirectoryTable, form inputs, etc."]
        TAROUTES --> TAIMPORT
    end
    subgraph TierB["Tier B: remote"]
        IFRAME["Sandboxed iframe, module's own origin"]
        BRIDGE["Host UI Bridge (ModuleFrame.tsx)"]
        HOSTCOMP["Real host Toast / ConfirmDialog, rendered by the host itself"]
        IFRAME <-->|postMessage| BRIDGE
        BRIDGE --> HOSTCOMP
    end
    NAV["Nav rail entry / routed page"] --> TierA
    NAV --> TierB
```


### 4e. Scoring targets: records another module scores against (Module 2 Phase 1.1)

A module that scores *per something another module owns* (Pain Points per
Persona) can't import that module. The owner declares
`scoring_target_providers[artefact_type] = (db, project_id) -> [ScoringTarget]`
and the scorer calls `registry.get_scoring_targets(db, project_id, type)`.

```mermaid
flowchart LR
    SC["Scoring module"] -->|"get_scoring_targets(db, project, 'persona')"| REG[registry]
    REG -->|"module disabled for project"| EMPTY["[]  → score against everything"]
    REG -->|"enabled"| PROV["owner's provider<br/>id · label · weight · is_active"]
```

- `ScoringTarget(id, label, weight, is_active)`: `weight` is the resolved
  importance for that project (`None` = equal weighting); `is_active` is
  false for records that shouldn't be scored (Personas: anything but
  Active).
- The scorer stores `target_id` as a plain id, never a foreign key, and must
  tolerate a target disappearing or the owner being disabled.
- The provider does its own sub-component and tenancy checks; the caller has
  already authorised the project.
### 4e2. Demand parties: who a record stands for (Product Feedback Phase 2)

A module that counts *who asked* (Product Feedback's enhancement requests) can't import the module that owns the
people. The owner declares
`demand_party_providers[artefact_type] = (db, project_id, ids) -> {id: [DemandParty]}` and the counter calls
`registry.resolve_demand_parties(db, project_id, type, ids)`.

```mermaid
flowchart LR
    REQ["Request 'Requested by' links"] --> DP["resolve_demand_parties"]
    DP -->|stakeholder| S["itself, weighted by Influence level"]
    DP -->|persona| P["itself, weighted by effective persona weight"]
    DP -->|engagement| E["its participants + covered personas"]
    S --> U["de-duplicated by (type, id)"]
    P --> U
    E --> U
    U --> D["count + weighted demand"]
```

- `DemandParty(artefact_type, id, label, weight)`: `weight` is `None` when unset; the counter treats that as 1.
- The provider does its own sub-component and tenancy checks and omits an id the project cannot see, so a count
  never discloses a hidden record. `resolve_demand_parties` returns `{}` when the owning module is off.
- Reads in a fixed number of statements however many ids it is given (a list asks for a whole page at once).
- The counter de-duplicates by `(artefact_type, id)`, so a party reached twice counts once.

### 4f. Link targets: records another module relates to (Module 2 Phase 3)

A module that relates its records to another module's (a Stakeholder
"experiences" a Pain Point, is "consulted on" a Decision) can't import that
module, but must still validate the target belongs to the same project, label it
and offer a picker. The owner declares
`artefact_summary_providers[artefact_type] = ArtefactSummaryProvider(get, list_for_project, get_many_in_project, browse_levels, filter)`
(the batch lookup and `filter` are optional; `browse_levels` is required, see below; `list_for_organization(db, organization_id)` is optional too and lists the records the *organisation* owns, so core can resolve an organisation-qualified code such as `ACME-PER-001` through `registry.list_organization_artefact_summaries` without naming the module) and a display name in
`artefact_type_labels[artefact_type]`. A type whose organisation records are not open to every member (an architecture element) also gives `organization_records_for_user`, so a core or module reader at organisation level sees only what that person may (`registry.organization_summaries_for_user`); callers use `registry.get_artefact_summary` /
`list_artefact_summaries` / `has_artefact_summary_provider` /
`get_artefact_summaries_in_project` / `get_artefact_type_label`. On the frontend the owner's
`TierAModuleDefinition.artefactPaths[artefact_type] = (projectId, id) => route`
lets `modules/artefactPaths.ts` link to the record's page, and
`TierAModuleDefinition.artefactStatusLabels[artefact_type][status]` gives the
display label of its status, so the shared Links panel can show a linked
record's status through a label map (`getArtefactStatusLabel`; a status with no
label shows no badge, never the raw value). Core owns only `requirement` and
`requirement_action`. `TierAModuleDefinition.artefactInactiveStatuses[artefact_type]` lists the
statuses that mean a record is no longer live (superseded, retired, rejected…), which the
link trace's "Hide inactive records" skips (`isArtefactInactive`; an archived record always counts).

**Every type declares at least one browse level** (`browse_levels=(BrowseLevel(key, label), ...)`), the
steps of the "Add a link" finder that narrow the search for a record of that type
("Standard" > "Version" > "Requirement", "Status"). A level with no `list_options`
reads the facet of the same `key` from the `ArtefactSummary.facets` your provider
sets (`{key: (option_id, label)}`), so a status or type needs only that one line
per level plus the facet; give `list_options(db, project_id, selected, query)` and
an SQL `filter(db, project_id, selected, query, limit)` (return at most
`limit + 2`) only for a type too large to load whole (an organisation's compliance
clauses). `selected` is `{level key: option id}` for the earlier levels; the core
validates it against what each level offered, so compute options from it alone and
scope them to the project's organisation. A test fails if a registered type has no
level. An organisation-owned type (`project_id=None`) is offered only from the
request project. Core owns only `requirement`, `requirement_action` and `change_request` (its levels
live in `services/link_browse.py`). `services.summary_facets` has helpers for status
and two-tier type facets, and `relationships.delete_links_for_artefacts` removes
links when a type hard-deletes records.

```mermaid
flowchart LR
    REL["Relating module<br/>(stakeholders)"] -->|"get_artefact_summary(db, 'pain_point', id)"| REG[registry]
    REG -->|"no provider, or owner disabled for the record's project"| NONE["None → treated as not found"]
    REG -->|"enabled"| PROV["owner's provider<br/>id · project_id · label · status · is_archived"]
```

- `ArtefactSummary` carries the target's `project_id` (`None` for an org-owned
  record, with `organization_id` set), so the caller enforces "same project as
  the request" without knowing the owner's tables.
- `get_many_in_project(db, project_id, ids)` returns only what that project may
  see — its own records and, for a type with an org form, the org's records the
  project has not hidden — in one query. The owner applies its own visibility
  rules there; without it the registry falls back to `get` per id filtered to the
  project. `get_artefact_summaries_in_project` adds the module/sub-component
  enablement check (a sub-component whose `key` equals the artefact type) and
  returns `None` when no module provides the type, so a caller can tell "cannot
  show this kind" from "none visible".
- The link graph also reaches the request project's parent and child projects the
  caller can open (links across nesting), so it calls `get_many_in_project` once per
  such project. A summary returned for a related project is accepted only if its
  `project_id` is that project: an org-owned record (`project_id` `None`) is taken
  from the request project alone, so a related project can never be used to reach one
  the request project hides. Return only what the *given* project may see.
- Every first-party artefact type has a provider, enforced by
  `tests/test_link_graph.py`: the core link graph (`services/link_graph.py`,
  `GET /projects/{id}/artefacts/{type}/{id}/link-graph`) shows only types it can
  resolve. A new module declaring `artefact_types` must also declare a provider
  and a label.
- A relationship kind whose target type has no provider (Design / System
  Element, until Module 6) is *declared but unavailable*: listed, never
  creatable. It goes live when the owner registers a provider.
- The caller stores `target_id` in `ArtefactLink` as a plain id; the provider
  does not authorise, so the caller still checks the `(type, view)` permission.

### 4f-bis. Link types: any artefact can link to any artefact (Platform enhancements Phase 5b)

Any two registered artefact types in a project can be linked, so a module needs
nothing to make its types linkable the day they register. A type whose records
must take no links says so with `ModuleDefinition.not_linkable = {type: reason}`:
no link can be created to or from one (`create_link` refuses), the finder, link
type restrictions and traceability rules never offer it, its link graph and link
endpoints are not found and the Links panel's "Create new" omits it. Its code,
search, export, tags and placements are unaffected, and its page draws no Links
panel. Link types (the org's
vocabulary of phrases) can restrict which artefact types they join, and an
artefact type can restrict which link types it uses; both are enforced when a
link is created (`services.relationships.create_link`), never retroactively. A
module that wants meaningful vocabulary declares **seeds**. Seeds that share a
forward name merge their source and target lists separately, so every source may
join every target: a module sharing a name adds no target the other owners'
sources must not reach, and no source that must not reach their targets.

```python
ModuleDefinition(
    ...,
    link_type_seeds=(
        LinkTypeSeed("Addresses", "Is addressed by", LinkFlow.FORWARD_IS_UPSTREAM,
                     nesting_scope=LinkNestingScope.UPSTREAM_IN_ANCESTOR,
                     allowed_source_types=("decision",), allowed_target_types=("pain_point",)),
        LinkTypeSeed("Supersedes", "Is superseded by", dedicated_endpoint=True,
                     allowed_source_types=("decision",), allowed_target_types=("decision",)),
    ),
)
```

- A seed is created for an organisation only when it has no link type with that
  forward name, and only for modules enabled in it (on first use, when the org's
  link types are listed, or when link types are requested for an artefact), so an
  admin's edits are never overwritten. A type an admin deletes is recreated by the
  next use; restrict a type rather than deleting it.
- `nesting_scope` says whether the type may join a project and its parent or child
  project (default `ANCESTOR_EITHER_WAY`; `SAME_PROJECT` turns it off;
  `UPSTREAM_IN_ANCESTOR` requires the upstream end, per `flow`, to be in the same or a
  parent project, so it needs a `flow` other than `NONE`). Like the rest of the seed
  it applies only when the type is created.
- Seeds sharing a forward name across modules merge: restriction lists are unioned,
  the first non-`none` flow wins, and a conflicting reverse phrase is dropped with a
  warning. Core defaults (`services.definitions.DEFAULT_LINK_TYPES`) are unrestricted.
- Use `services.link_types.ensure_org_link_type(db, org_id, forward_name, reverse_name)`
  to fetch-or-create a type in your own code, never your own copy of the query. It
  returns the organisation-wide type; a project's own link types never replace it.
- A project can also own link types (inherited by nested projects), hide
  organisation-wide ones, and set its own artefact-type rules; an organisation can
  switch that off. A module creating links should pass its project to
  `relationships.create_link(..., project_id=...)` so the type is checked as usable
  there and the project's rules apply; a type it picks for the user should also pass
  `enforce_offered=True` (a hidden type is then refused). Never query link types
  directly for a picker: use `services.link_type_scope.resolve_effective_link_types`.
- `dedicated_endpoint=True` marks a type with a fixed meaning and its own action
  (supersession flips a status): the generic link endpoints neither offer, create nor
  delete it, and your own action passes `enforce_rules=False` to `create_link`.
- A seed can extend another module's link type without importing it: seeds
  sharing a `forward_name` merge, so Risk Management declares `"Addresses"` with
  `allowed_source_types=("decision",)`, `allowed_target_types=("risk",)` and the
  type accepts Risk targets as well as Decision Management's Pain Point. Seeds
  never touch a type an organisation already has, so a module widening an
  existing restricted type ships a data migration for existing organisations
  too (Risk Management's `0074`).
- A module declaring `artefact_types` also needs `artefact_summary_providers`,
  `artefact_type_labels` (§4f) and, on the frontend, `artefactPaths`, so the type can
  be shown and followed from a link; `tests/test_artefact_type_routes.py` and
  `frontend/src/modules/registeredArtefactTypes.json` guard the last. It also needs a
  `search_providers` entry, or a `not_searchable` reason (§4j).

### 4j. Global search: providers and scopes (Platform review, Phase 23)

Every artefact type is findable by the header search with no search code of your own: you describe the
SQL, core does scoping, authorisation, matching, ranking and paging.

```mermaid
flowchart LR
    S["POST /search"] --> A["Authorise: projects the caller can open,<br/>module on, view permission, per project"]
    A --> P["Each type's ArtefactSearchProvider<br/>(your columns and fields)"]
    P --> M["Merge, rank, page<br/>(omit, never redact)"]
    M --> R["Hits: code, title, status,<br/>snippet, record to open"]
```

- `search_providers[artefact_type] = ArtefactSearchProvider(from_clause, columns, fields, where, status_labels, organization_owned, open_owner_type)`.
  `columns` (`SearchColumns`) says which SQL expression is the id, owning project, code, title, status,
  archived flag and last change; `fields` (`SearchField(key, label, column, markdown=False)`) are the **extra** text columns
  the search may match. **Fields are opt-in:** a column you do not list is never matched, so a personal-data or
  consent-sensitive column is excluded by leaving it out. Reuse a `key` and `label` another type uses
  (`description`, `rationale`) so the field picker lists it once; `id`, `title` and `tags` are built by core
  (every taggable type is searched on tags with no provider work). `markdown=True` marks a column that holds Markdown: a result's snippet then shows its plain text (diagram source included) instead of the marks. A versioned record is read through its
  current version: `services.search_core.versioned_provider` builds the provider for you.
- `organization_owned=True` for a type that can belong to the organisation (`project_id` NULL) and is shown
  through projects: such a record is found only through a project allowed to see it, using the same visibility
  your `get_many_in_project` applies (per-project hiding), and its count is taken after that check.
- `organization_subcomponent="<key>"` instead, for a type whose organisation-owned records have an organisation-level
  surface and no project shows them (a Strategy): they are searched, in the all-projects scope, for every member
  of an organisation where that sub-component is on (and, in a one-project search, where the module has it on for
  that project, unless the person left organisation records out), and open at the organisation page you register in
  `TierAModuleDefinition.orgArtefactPaths`.
- `comments=SearchComments(model, record_id, body, created_at, where)` makes the opt-in `comments` field available
  for a type that has comments (`services.search_core.record_comments_of(type)` builds it over the shared table). Comments are never searched
  by default and cannot be a stored default: one `EXISTS` per type is much dearer than the record's own columns.
- `open_owner_type` names the type whose page opens when yours has none of its own (a finding opens its
  engagement); `columns.owner_id` is that record's id.
- **Frontend.** A list page passes `records={{ projectId, recordType, filters, onImported }}` to `ListPageLayout` and gets the Export menu and the Import wizard (`ListActions`, `CsvImportWizard`) from the columns above; `filters` is the page's own filter query string (the names its list request sends, minus paging and sort), so the file matches the screen. A module writes no export or import UI.
- **The overview's total records.** The same provider feeds the project overview's *Total records* chart (`services/record_counts.py`, in `GET /projects/{id}/metrics` as `records_by_type` and `record_total`): give a cheap `count(db, user, project_id)` where a query is easy, else the rows of `list_records` with no filters are counted. Only the project's own, authored records count: organisation-owned rows are not any project's, and a type derived from an assigned standard sets `in_overview=False`. Declare the type's list page in `TierAModuleDefinition.artefactListPaths` so a legend row can open it (`artefactPaths.stories.tsx` fails for a counted type with none). A type the caller cannot read, or whose module is off, is omitted.
- **Registration is required.** A type with neither a provider nor an entry in `not_searchable` (`{type: reason}`)
  fails `tests/test_search.py`, and the frontend must resolve a page for it (`artefactPaths`) or its result would
  be a dead row (`artefactPaths.stories.tsx`).
- `search_scopes[key] = SearchScope(label, resolve, narrowness)` adds a place to the page's **Scope** filter
  (Compliance: `standard`). `resolve(db, user_id, ref_id)` returns a `ScopeResolution(project_ids, restrictions)`:
  the projects the unit spans (core keeps only those the caller can open) and, per type, an extra SQL condition
  (a standard's clauses only). A type absent from `restrictions` is not searched in the scope. Return `None` for
  "not found or not allowed" and answer the two identically. On the frontend register the matching
  `TierAModuleDefinition.searchScopes` (`key`, `label`, `narrowness`, `match(pathname) -> ref id | null`); core
  names no module's scope.
- Never log, audit or trace the query text; core already does not.

### 4k. Project and organisation bundles: hooks every module provides

Everything a module stores for a project travels in the project bundle (`services/project_export.py`), and everything it stores for an organisation travels in the organisation bundle (`services/org_export.py`). A module does this through `ModuleDefinition.project_bundle_hooks` and `org_bundle_hooks`, never a per-module edit to a core export file. A module with nothing to carry at a level says why in `no_project_bundle` / `no_org_bundle`; `backend/tests/test_module_bundle_hooks.py` fails for a module with neither, and for sections whose JSON keys collide with another module's or a core section (the sections are merged into one object, so a collision would overwrite data silently).

```mermaid
flowchart LR
    Core["Core sections\n(requirements, groups, ...)"] --> M1["Each module: import_ hooks\n(registration order)"]
    M1 --> M2["Each module: import_late hooks"]
    M2 --> Audit["Audit trail replay"]
```

Read left to right: core sections import first, then every module's `import_` in registry order, then every `import_late`. Use `import_late` only for content that refers to another module's records, which may not exist yet (Pain Point scores refer to Personas).

Rules for a hook (reference implementations: `modules/risk_management/export.py`, `modules/context_strategy/export.py`):

- Cross-references use portable keys (type names, level axis and name, codes, labels, emails), never database ids. People and groups go through `principal_to_bundle` / `principal_columns_from_bundle`; a reference the target cannot match becomes an *imported person* (`services/imported_people.py`) through `UserResolver` / `principal_from_bundle(users=...)`, with a warning; never resolve an email yourself.
- The bundle's `people` section (names for the addresses it contains) is added by the core export for every module by scanning for `email` / `*_email` keys, so a hook needs no code for it. A new column holding a person's email in a bundle should be named `*_email` so it is covered.
- A record travels as its current content and status; history and comments do not. An import numbers records afresh with `generate_unique_code` and keeps the exported code only as a bundle `ref`.
- **Links need two calls per record** (`services/bundle_record_links.py`): the exporter writes `"link_key": link_key(artefact_type, record.id)` on each record's entry, and the importer calls `restored_record(artefact_type, entry, new.id)` where it creates the record. Core then carries every link between stamped records, whichever modules own the two ends, in project bundles, organisation bundles and template copies; a module writes no link code of its own for this. A bundle is untrusted: a key resolves only to a record this import created, or to a record the target organisation owns. Links between projects are not carried. `backend/tests/test_bundle_record_links.py` fails for a linkable type that does not stamp its entries.
- **A column that names another module's record** (a lane's actor) is exported with `reference_to(artefact_type, record_id, organization=...)` and set on import with `when_restored(reference, apply)`, which runs once every module's records exist and after the links; a reference that does not resolve is left out with a warning.
- Links between the module's own records and Requirements may also use `services.bundle_links.export_artefact_links` / `import_artefact_links` (a link both mechanisms hold is created once); attachments use `bundle_common.export_file_links` / `import_file_links`; tags use `record_tag_names` / `restore_record_tags`.
- A type vocabulary carries its project overrides, project-only types and the organisation defaults the project has hidden (`ProjectDefinitionSuppression`).
- An imported status is never an approval by someone else: no approver identity is carried, and project import is limited to organisation admins and project creators.
- **Names need no code in a hook.** While a bundle is imported, `services.import_names.fitting_names` checks every row at the flush: a blank name or title is stored as "Untitled", one longer than its column is shortened, a number is added where the name must be unique, and each change is an import warning. Two cases need a call: a name used to find a row before the flush is `fit_name(raw, Model.name)`, and a lookup by name that later entries use is wrapped in `with_bundle_names(rows, Model)`, so an entry that refers to the bundle's spelling still resolves. A column whose name may be empty (a connection, a flow) is declared with `info=OPTIONAL_NAME` (`models/column_info.py`).
- Add the export and import for a new table or column in the same change, with a round-trip test (export, import into a fresh project or organisation, compare).
- Classify every key the project export returns for **template projects**: `template_configuration_keys` (vocabularies, hidden defaults, scoring definitions, settings), `template_record_keys` (starter records and the links among them) or `template_excluded` with a reason (the template's own lifecycle state or people). A project created from a template (`services/template_content.py`) exports through these hooks, keeps the configuration and record keys, calls `template_reset` (`services.template_reset.fresh_drafts` plus the module's initial status; no approval, review, vote or score state) and imports the result, so a module needs no clone code. `backend/tests/test_template_content.py` fails for an unclassified key, a key in two classes, record keys with no reset and an exclusion with no reason.
- An organisation-level section that embeds files (the Architecture symbol library) sets the optional `ModuleOrgBundleHooks.export_files` (returns more `org.json` sections and adds each `FileAsset` to the bundle) and `import_files` (runs just before `import_`, receives the embedded bytes). A project hook already receives them. A file read from a bundle is untrusted input: check and sanitise it as an upload is, accept no database id from the bundle, and name another record (a type's symbol) by tier and name so the target resolves it.
- Organisation-owned **records** that carry attachments are written by `export_files` (each entry's `attachments` from `bundle_common.export_file_links`) and created by `ModuleOrgBundleHooks.import_records`, which runs just after `import_` with the embedded bytes. Their files are imported with `import_file_links(is_org_resource=True)`, so every member of the organisation reads them. Pictures in their Markdown text are rewritten to the new files once every module has run, as in a project import.
- An organisation-level section that names projects (a governance profile's targets and exemptions) sets the optional `ModuleOrgBundleHooks.export_with_projects` (receives each project's portable reference, `P-1`, and returns more `org.json` sections) and `import_with_projects` (runs after every project of the bundle has been imported, receives the new project id of each reference and, as `resolutions`, `None` for a fresh organisation or the conflict map for a merge). `import_` still runs first, so a project's own bundle can already name what `import_` created.
- A project's own scoring configuration (default model, offered models, bands, level thresholds, cell ratings, for every registered scheme) is core, not a module hook: `services/scoring_config.py` exports it as the project bundle's `scoring_configuration` key and imports it after every module (a custom model or axis is created afresh with a new key, so the bundle carries its label and the import matches by label). A template copies it the same way. A level is matched by scheme, axis and name; one the target organisation lacks is skipped with a warning.

```mermaid
flowchart LR
    T["Template project"] --> E["Hook export"]
    E --> F["Keep configuration\nand record keys"]
    F --> R["template_reset:\nfresh drafts"]
    R --> I["Hook import_ and import_late"]
    I --> N["New project"]
```

Read left to right: the template's own bundle export is filtered to its declared keys, the records are returned to drafts, and the module's ordinary import writes them into the new project.

### 4l. Record tables: export and import of every list (List data and form UX, Phase 8)

Every artefact type's list exports as CSV and, for a type people author, imports from the same file. You declare the table; core owns authorisation, the file, the preview and the audit.

```mermaid
flowchart LR
    L["List filters + project scope"] --> E["GET records/{type}/export"]
    E --> P["RecordTableProvider:\ncolumns + list_records"]
    P --> F["CSV (code first)"]
    F -->|"edit in a spreadsheet"| I["POST records/{type}/import\n(dry_run=true: preview)"]
    I --> A["dry_run=false: apply"]
    A --> U["the type's own create / update\n(version lock, validation, audit)"]
```

Read left to right: the same provider defines the columns of the file out and the file in, and the apply step runs the type's **own** create or update, never a raw write. A preview is that same run rolled back.

- `record_tables[artefact_type] = RecordTableProvider(label, columns, list_records, find, prepare, create, update, filter_params, gate, can_create, can_update, approval_gated, organization_owned, organization)` (core types in `services/record_tables_core.py`).
  - `columns(db, project)` returns `RecordColumn(key, label, get, parse, kind, editable, required, sensitivity, choices, cell_lock, tones)`. `get(prepared, record)` is the cell text (and the "before" an import compares against); `parse(ctx, text)` makes the value `create`/`update` receive and raises `RecordCellError` with a message the person can act on. **No `parse` means export-only** (a status behind an approval gate, a derived value, an instant). `prepare(db, project, records)` does the batch lookups once.
  - `list_records(db, user, project_id, filters)` **must share its query with the type's list endpoint** (extract a function both call, as `services.requirements.filter_requirements` does), so a filter added to the page reaches the file. `filter_params` names the filters it understands; core refuses any other query parameter rather than ignore it. Tags and the nested-project scope are applied by core (`gate` is the list's own module gate).
  - `gate` is the list's own `(module, sub-component)` gate. Core uses it for the nested-project scope **and** refuses the table (404, like an unknown type) while the project has that sub-component switched off, so a table never outlives the page it exports.
  - `find(db, project, code)` searches **that project only**. `create(ctx, values)` and `update(ctx, record, values)` call the same service functions the type's endpoints call and **never commit** (core owns the transaction: a savepoint per row, one commit on apply). `update` receives only the cells that changed. Write the type's per-record audit event there as the endpoint does.
  - `can_create` / `can_update` are the same check the type's endpoints make; when omitted the fine-grained `propose_create` / `manage` permission applies.
  - `choices` is the closed list of cell texts a column accepts (enum labels, the project's stage names); the import wizard offers it as a pick list for "same value for every row". Leave it `None` for free text. `GET .../columns` also says whether the caller `can_import`, so a person who could not apply the file is not offered Import.
- **The organisation's own lists.** A type the organisation can own also gives its provider `organization=OrganizationRecordTable(subcomponent, columns, list_records, find, prepare, create, update, filter_params, can_create, can_update)`: the same shape with the `Organization` where the project tier takes a project (`ctx.project` is `None`; use `ctx.organization`), gated by the sub-component the organisation list endpoint requires. Core serves it at `/api/v1/orgs/{id}/records/{type}/columns|export|import` and `/api/v1/orgs/{id}/reports/record-list` (`routers/org_record_tables.py`) through the same import body as the project tier, so the columns, the policy, the formula guard, the preview and the audit are shared. The tier matches only the organisation's own records (a project's code, or another organisation's, is an unknown-code row), writes codes qualified by the organisation code and uses the organisation-level `export_personal_data` grant. Share the list query and the create/edit function with the organisation endpoint, as for the project tier (`edits.create_strategy_record(db, RecordOwner(...))`). `backend/tests/test_org_record_tables.py` fails when a type with `organization_owned` has no organisation tier.
- **Export-only tiers and types without a code.** A tier with no `create`/`update` is a read-only table; the type then gives its reason in `not_importable`. A module that declares no sub-components passes `subcomponent=None` (the module being enabled for the organisation is the whole gate). A type with no `PREFIX-nnn` code (the compliance requirement and its two project-level children, a recorded gap) returns a lightweight row object from `list_records` carrying the record and what its columns read, with `id`, `project_id` and `unique_code` (its clause reference, or blank) and gives `find` that always answers `None`; Compliance's `record_tables.py` is the reference.
- **Organisation-owned rows.** A type the organisation can own (a Persona shared by every project) lists those rows in the project's table too. Give the provider `organization_owned(record) -> bool`: core then writes such a row with the organisation-qualified code (`ACME-PER-001`, always qualified, since its bare code could equal a project record's), and, because `find` searches the project's own records only, an import never changes one from a project (the row is reported as an unknown code). An organisation's own records are exported and imported at the organisation level.
- **A write path the import can share.** A module's create/update that commits (a `*_from_payload` the endpoint calls) is split into a `stage_*` function that validates, writes and audits without committing, and a thin wrapper that commits and returns the API shape; the endpoint calls the wrapper and the provider the `stage_*` (see `modules/stakeholders/_*_shared.py`, `modules/context_strategy/edits.py`). Build the endpoint's own request payload (`PersonaCreate`, `StakeholderUpdate`) from the cells and turn a refusal into the row's error, so its length limits and tenancy checks apply unchanged.
- **Format.** First column `code` (core writes it, qualified by the project code outside the request project or where the organisation enforces it). A person is one cell: an email, or `Name (Organisation group)` (`parse_principal_cell`, `PrincipalCells` for export). Enums by label, dates `YYYY-MM-DD`, instants UTC and export-only. Core adds the `'` formula guard on write and strips it on read; a provider never does.
- **Sorting.** Every list of a registered type offers the keys `code`, `title`, `created` and `modified` and its own columns, ascending or descending, with **code ascending** as the default (`services/list_sort.py`, the Export, grid and record-list report receive `sort` and `order`). The engine derives them: `code` from `code_of`, `created` and `modified` from the record's `created_at` and `updated_at`, `title` from the column named by `RecordTableProvider.title_column` (default `"title"`; `"name"`, `"question"` where that is the column), and any other key from a column's cell text. A type whose rows are not plain records (a row assembled from several tables) supplies `created` and `modified` in `RecordTableProvider.sort_keys`. A key of the screen that is not a column is declared in one of three ways: `sort_aliases` names the column that holds its value (`review` for `review_date`), `sort_keys` reads it from what `prepare` loaded (a priority by rank), and `sort_lookups` reads it for the whole list at once, only when the list is ordered by it (a score, a count). A number column is ordered by its value. "Modified" is the record row's own `updated_at`, so a versioned type's `apply_*_new_version` must set it (`record.updated_at = now`). A key a type does not offer is ignored, never an error; a column the personal-data policy leaves out cannot be sorted by. `backend/tests/test_list_sort.py` fails for a provider whose title column does not exist, and reads the sort keys of each type's page and fails for one its provider cannot honour.
- **Approval gates.** A type with an approval gate sets `approval_gated=True` and gives its `status` no `parse`: a file creates drafts and edits content, it never approves (`tests/test_record_tables.py` fails otherwise).
- **Personal data.** Classify a column with `sensitivity` (`personal`, `contact`, `free_text_people`); core leaves a tagged column out of every export and import unless the organisation's policy (its override, else the server default, else excluded) allows the tag **and** the person holds `export_personal_data` (`services/record_policy.py`). Never add a per-module check; the tag is the whole contract. Never expose a Restricted-classified value as a column.
- **PDF and Word: the Record list report.** A provider's table is also a report (`GET /projects/{id}/reports/record-list?record_type=<type>&format=json|pdf|docx|csv`, `services/record_list_report.py`), listed in the report catalogue under the platform (`module_key` `platform`), not a module, with one `record_type` parameter holding exactly the types the caller may list. It adds no code per type: it renders `build_table`, so it shows the columns and rows the CSV export would. `format=csv` is the export's file byte for byte; a file (not the on-screen run) is audited as `records_exported`. A column colours its cells in PDF and Word with `RecordColumn.tones` (`{cell text: tone}`, tones as `report_model.TONE_FILL`); the text still names the value. The same MCP tool (`get_record_list_report`) serves every type.
- **The bulk edit grid.** The same provider feeds the grid of a list (`GET /projects/{id}/records/{type}/grid`, `PATCH .../records/{type}/rows/{code}`; `build_grid` / `update_row` in `services/record_tables.py`, `components/RecordGrid.tsx`). A column is a grid cell when it is `editable`, importable and a closed-value kind (`enum`, `number`, `date`, `bool`); free text stays in the form. A save changes only the cells that differ from the value the grid loaded (`expected`; a cell changed since is refused with 409 and its current value), calls the provider's `update` in a savepoint and commits per row, so the type's own lock, validation and audit event apply and no second audit event is written. Two optional hooks say why something cannot be edited, as a courtesy to the person (the save is refused with the type's own message either way): `RecordTableProvider.read_only_reason(prepared, record)` for a whole row (a Requirement that is approved, a Pain Point at a terminal outcome) and `RecordColumn.cell_lock(prepared, record)` for one cell (none is used by Pain Points now that a General level can be edited beside persona rows). Rows of a related project (widened scope) and organisation-owned rows are read-only here. A list page offers the grid with `ViewToggle showGridOption` and `<RecordGrid projectId recordType filters contextKeys recordHref />`; the grid exists for the project tier only. The answer's `title_column` names the column that holds the record's title, which is how `RecordPickerDialog` (`components/RecordPickerDialog.tsx`: choose records of any type by its own filters) lists every registered type with no code per type.
- **Registration is required.** A type with no provider is listed in `PENDING_RECORD_TABLES` in `backend/tests/test_record_tables.py` (the list only shrinks). A type whose records import cannot author (produced by a workflow) still registers a provider for export (no `create`/`update`) and gives a reason in `not_importable`; a core type's reason is in `CORE_NOT_IMPORTABLE` (`services/record_tables_core.py`, change requests). Do not add per-type export or import code to a core file.

### 4l1. Names a request stores

A request field that stores a record's name or title is declared with `name_of` (`schemas/names.py`), which trims it, refuses a blank one and takes the maximum from the column:

```python
title: Annotated[str, name_of(Decision.title)]                  # create
title: Annotated[str, name_of(Decision.title)] | None = None    # update; None leaves it unchanged
```

- `Field(min_length=1)` alone accepts a value of spaces. `backend/tests/test_name_fields.py` reads the request bodies of every route and fails for a name with no rule, unless it is listed there with the reason.
- Never put the rule on a response model: a record stored with a blank name must stay readable. It needs a name at its next edit.
- A refused request answers `message`, sentences that name the field (`services/validation_messages.py`), beside FastAPI's `detail` list. The browser, the MCP server and the row errors of a CSV import show the same sentences.
- For any other column, a value longer than it allows answers 422 with a general message (`app/main.py`). It is a safety net, not a reason to leave out a maximum.

### 4l2. Creating and linking a record from the Links panel

The shared Links panel's **Add link** menu offers **Create a new record** on every record page: a first step chooses the record type and relationship, then the owning module's own dialog creates the record and the panel links it, in one flow. Every registered artefact type a person can author has a creator (a module declares its own on `TierAModuleDefinition`; the three core types are listed in `modules/coreLinkedRecordCreators.tsx`); core never imports a module's form. Whether the caller may create a type is answered by the server, not by the module's frontend code.

```mermaid
flowchart LR
    P["Links panel<br/>(page record)"] -- "link options" --> S["Server: link types reaching<br/>types of enabled modules"]
    S --> C["linkedRecordCreators[type]<br/>(owning module's dialog)"]
    C -- "onCreated(id)" --> L["Panel links the new record<br/>(preferredLinkPhrases)"]
```

| Field | Declared by | Purpose |
| --- | --- | --- |
| `linkedRecordCreators[type] = { label, render({ projectId, pageRecord, onCreated, onCancel }) }` | The module that owns the *created* type | Its own create dialog (the type's form modal, so every edit field, the quick-link field and the tag field are present); it creates the record itself and reports the id. `pageRecord` is the record whose panel opened it, for a form that pre-fills from it. `hooks/useLinkedRecordSave` is the shared save step (create, quick links, tags, error). |
| `ModuleDefinition.not_creatable_from_links[type] = reason` (backend) | The module that owns a type nobody authors | A type derived from an assigned standard (the three Compliance assessment types). Every other registered type needs a creator. |
| `preferredLinkPhrases[type][otherType]` | The module that owns the *page* record | The relationship that carries meaning, e.g. a request's Pain Points are the ones it "Addresses". Other relationships stay selectable. |

- The engagement outcome form (`EngagementOutcomesPanel`) uses the same registry for its "Create new": outcome links are dedicated, so `link-types` does not carry them, and `GET .../engagement-outcome-target-types` returns each outcome target type with its own `can_create`.
- The panel offers only types that a link type from the page record reaches; the server's link options already leave out types of a module or sub-component that is off, so no separate gate is needed.
- Each record type in a `link-types` option carries `can_create`, computed by `services.record_tables.creatable_record_types`: the type's `RecordTableProvider.can_create` (else the fine-grained `propose_create` permission), the same check an import of the type makes. A type with no record table is `false`. A module declares no creation check of its own; changing who may create a type changes its provider, and the Links panel, list import and the create endpoint then agree.
- **Completeness is guarded.** `frontend/src/modules/creatableRecordTypes.json` lists the creatable and the not-creatable types; `backend/tests/test_creatable_record_types.py` keeps it equal to the registry, and `linkedRecordCreators.stories.tsx` fails for a creatable type with no creator and checks each creator opens a form with the quick-link and tag fields. A new artefact type therefore ships its creator (or a stated reason) in the same change.
- **The flag cannot drift from the endpoint.** The same backend test replays each type's create request (its scaling probe's) as a plain member, a project manager, a stakeholder and the holder of each module role, and fails when `can_create` differs from whether the endpoint accepts. A gate added to an endpoint without its record-table check fails it. A provider's `can_create` and its endpoint share one function where the rule is more than a role list (`services.change_request_list.may_submit_change_request`).
- Not offered where links go through a change request, or where the caller cannot link; then "Add link" is the plain button that opens the finder.
- The server's own create endpoint still enforces permission and shows any refusal in the dialog.

### 4l4. Navigation names: a module's entry is renameable with no code

A project or organisation can rename any project navigation entry (`services/nav_labels.py`, `routers/nav_labels.py`, `NavLabelsPanel`). A module does nothing to take part: each entry of its frontend manifest (`ModuleFrontendManifest.all_nav_entries()`) gets the stable key `<module key>:<path below the module root>` (`decisions:`, `risk_management:risks`), so the key never holds a project id. The browser looks a name up by the route the entry opens, so the navigation rail, a `ListPageLayout` title and a `RecordHeader` back link whose `to` is that route show the name with no per-page code; a page that draws its own `h1` calls `useCurrentNavLabelOverride()`. Renaming a module's path changes its key, and a name stored under the old key is then ignored.

### 4l5. Overview widgets and metrics

The project overview is a configurable layout of widgets (`services/overview_widgets.py`, `services/overview_metrics.py`, `routers/overview_widgets.py`, `components/overview/`). A module takes part through two declarations, never an edit to a core file:

- `ModuleDefinition.overview_metrics[key] = OverviewMetric(label, unit, evaluate, params, breakdown, scalar, gate)` adds a figure to the bounded catalogue as `<module key>:<key>`. `evaluate(ctx, params)` is read-only and returns an `OverviewMetricValue` (a `value`, a `breakdown`, or both); `ctx` is a `MetricContext` (session, caller, project, the reference's project scope). It is offered and evaluated only where the module is enabled for the project, and a figure the caller may not read raises `MetricUnavailable` so it shows as unavailable, never as zero. The metric must not add a statement per record (a `ScalingProbe` guards the lists it reads).
- `ModuleDefinition.overview_widgets[key] = OverviewWidgetType(label, description, width, height, in_default_layout)` plus `TierAModuleDefinition.overviewWidgets[{key, render}]` on the frontend adds a whole widget type (`<module key>:<key>`), for example Compliance's per-standard status tiles (its `standards_status`, the first first-party consumer) or a heat map. The backend declaration lets the server validate a stored layout and offer the type only where the module is enabled; the frontend renders it through the registry with the widget's resolved `projectScope`. A module's widget is an ordinary widget, never a special group: it is placed, sized, hidden or removed like any other, and can sit anywhere in the layout. `width` and `height` are the size a new one starts with, and `in_default_layout` puts one in the built-in layout (after the key tiles) while the module is enabled; a layout a person has saved never changes when a module is enabled later. The widget's `config` is opaque to the core (a JSON object of at most 4 KiB). A widget that has nothing to show (a module with no tile yet) renders empty, and the page hides it until the layout is edited.

A layout is `{scope, widgets}`: the overview's project scope (`this`, `parents`, `children`, `both`) and an ordered list of widgets, each with a width in columns of a 12-column grid, a height in rows (a minimum; a row grows with its content), an optional `scope` that overrides the overview's (not for the stage progress, activity and text widgets, which always read this project), a `visible` flag and a type-specific `config`. The grid is a flow with spans, so it collapses to six columns on a medium screen and two on a phone with no second layout. The layout is stored on `Project.overview_widgets` and `Organization.overview_widgets` (SQL NULL means none): own, else the nearest ancestor's, else the organisation's, else the built-in layout.

Every widget's figure comes from one batched `POST /projects/{id}/overview-metrics`: each reference carries its own scope, references are validated against the catalogue (a metric key, its declared `params`, and for a record count the record type's own `filter_params` plus the shared tag, component and category filters), identical references (same metric, params and scope) are evaluated once, a batch holds at most 24, and a time budget turns the remainder into `timeout` results. Components and categories in a filter are named by prefix (`SW`, `SW/PERF`), so a layout needs no id remapping in a bundle, a template clone or a child project that inherits it.

### 4l6. Organisation dashboards

The organisation overview is a set of dashboard pages built from the same widget grid, editor and settings as the project overview (`services/org_dashboards.py`, `services/org_dashboard_metrics.py`, `routers/org_dashboards.py`, `components/overview/OrgDashboardView.tsx`). A module takes part through one declaration, never an edit to a core file: `ModuleDefinition.org_overview_widgets[key] = OverviewWidgetType(label, description, width, height, in_default_layout)` plus `TierAModuleDefinition.orgOverviewWidgets[{key, render({orgId, title, config})}]` on the frontend. The widget reads the module's own organisation endpoints and is offered only while the organisation has the module enabled; `in_default_layout` places it on the built-in Overview page (a layout an administrator has saved is never changed when a module is enabled later). Compliance contributes `summary` and `attention`, which replace its former separate dashboard page.

The core types an organisation dashboard offers are the metric tile, gauge, chart and text widgets; the project-only types (stage progress, record totals, activity) are refused. The core organisation metrics are `org_project_count`, `org_requirement_count`, `org_member_count`, `org_file_storage`, `org_projects_by_status` and `org_record_count` (a registered record type counted across the projects the caller may read, each by the type's own rules); an organisation administrator sees the organisation's real totals and anyone else what their own roles let them open (`services/org_overview_stats.py`, shared with the stats endpoint). A figure the caller may not read is `unavailable`, never zero. A module adds organisation figures as metrics (`ModuleDefinition.org_overview_metrics[key] = OverviewMetric(...)`, served as `<module key>:<key>`, evaluated with an `OrgMetricContext`, offered only while the organisation has the module enabled) or as a whole widget of its own. The organisation record count takes the type's own list filters and tags (the same validation and filter building as a project's record count; components and categories are named by prefix and resolve per project). A page can be copied with its viewers.

Pages are `organization_dashboards` rows with their viewers in `organization_dashboard_viewers`. The built-in Overview page exists before it is stored and is stored on its first edit; it cannot be renamed, moved or deleted. A page with no viewers is shown to every member, otherwise to the viewers (a user, or an organisation group by effective membership) and to organisation administrators, who always see and change every page. One predicate (`org_dashboards.can_view`) decides the list, the page read and the figures request, and a page the caller may not see is a 404 on every route. The viewer reference is a mandatory principal reference, so deleting a group that restricts a page needs a replacement and never widens who may see it. An import never widens a page either: a viewer that cannot be matched stands as the importing user. Pages travel in the organisation bundle (`organization_dashboards`, viewers by email or group name). A page is organisation-scoped with no project analogue, so there is no nested-project fallback; the route segment `dashboard-<id>` is reserved for pages, so a module section key never starts with it.

### 4l11. Org Resources sections

Org Resources (`/orgs/:orgId/resources/:group?/:section?`, `pages/OrgResourcesPage.tsx`) is where an organisation keeps what it owns and shares with its projects, as opposed to Organisation Settings (configuration) and the Organisation Overview (computed figures). A module adds a section through one declaration, never an edit to a core file: `TierAModuleDefinition.orgResourceSections[{key, label, subComponent?, group?, render({orgId})}]`, the shape of `orgAdminSections`.

- The page offers a section only while the organisation has the module enabled and, when the section names a `subComponent`, that sub-component on. It reads `GET /orgs/{id}/enabled-modules`, which every organisation member may call (module keys and the sub-components that are off, nothing else), so a person who is not an administrator sees the same sections; the administrator-only `GET /orgs/{id}/modules` is never needed. The page decides nothing about access: each section's endpoints enforce their permission.
- **What belongs here.** Resources holds what the organisation owns and shares, including libraries that grow (record lists, templates, the architecture symbol library: an uploaded-asset library of hundreds, with its own filter panel and folders); Settings holds small vocabularies, scoring and defaults. A module's library page is one panel that Resources and the project's settings both render, so the project gets the same filters.
- Core owns two sections, **Reports** (`components/OrgReportsResources.tsx`: layouts and packs, snippets and the report configuration, the last offered only where the administrator-only settings can be read) and **Tags**; they follow the modules' sections. Everything else is a module's: a module's organisation record list or library (Strategy, Personas, the Feedback inbox, architecture elements and collections and the symbol library, decision templates) is an `orgResourceSections` entry; a status view over projects belongs with the entity it reports on (Compliance's are tabs of the Standards page, below); its vocabularies, scoring and defaults stay in `orgAdminSections` (Organisation Settings).
- Keys are unique across modules and distinct from the page's own core sections (`CORE_ORG_RESOURCE_GROUP_KEYS`: `reports`, `tags`) and from every `orgAdminSections` key; a colliding section is dropped with a console error rather than shadowing another. Sections sharing a `group` become one expandable entry (`modules/adminMenu.ts`).
- A record opened from a section links back to it with `orgResourcesPath(orgId, sectionKey)`, keeping the section keys in a small module file (`orgResourceKeys.ts`) so a detail page does not import the module definition.
- The earlier addresses of what moved here (`/orgs/:orgId/overview/<section key>`, `/orgs/:orgId/admin/reports`, `/admin/tags` and a module's Settings section) do not redirect: they existed only on the branch that introduced this page or were retired with it (`docs/decisions.md`). Settings and Resources keys stay disjoint, and a story guards it.

#### Compliance's status views

The organisation-wide Compliance views (By standard, Outstanding) are tabs of the Standards page (`/standards`, `/standards/by-standard`, `/standards/outstanding`; `modules/compliance/ComplianceStatusPage.tsx`, `StandardsTabs.tsx`), not Org Resources sections: standards are an entity of their own beside projects, and these are cross-project views of them. Each tab is a `ListPageLayout` with an Organisation filter (shown only for a person who may read the status of more than one organisation, `?org=`; no choice reads every organisation, and Export needs one chosen) and every other filter in the address, so the summary widget's tiles open the tab already narrowed. `GET /api/v1/compliance/nav-visibility` returns `status_organization_ids`, the organisations where the caller holds the Compliance Manager gate those endpoints enforce; the tab strip and the filter list only those.

```mermaid
flowchart LR
    SW["Overview: Compliance summary tiles"] -->|"?org=&category=…"| OT["Outstanding tab"]
    SW -->|"?org=&groupBy=…"| BS["By standard tab"]
    L["Standards tab (list)"] --- BS --- OT
```

### 4l12. Record code prefixes

An organisation, or one project, can choose the prefix new records of a type are numbered with (`ADR-006` for `DEC-006`). A module adds a type with no per-module code in core: it declares the built-in prefix on `ModuleDefinition.default_code_prefixes[type]` (2 to 5 capital letters), or gives the reason the type has no `PREFIX-nnn` code in `no_code_prefix`; `backend/tests/test_code_prefixes.py` fails for a registered type with neither, and for two types sharing a built-in prefix. Core types are in `services/code_prefixes.py`; the requirement is outside the mechanism (its code is built from the component and category prefixes).

```mermaid
flowchart LR
    G["generate_unique_code(db, owner, type, default)"] --> E{"effective_prefix"}
    E -->|"owner project sets one"| P["project"]
    E -->|"else nearest parent project that does"| PP["parent project"]
    E -->|"else the organisation sets one"| O["organisation"]
    E -->|"else"| D["built-in default"]
```

- **No call site changes.** `generate_unique_code` resolves the prefix itself (the argument is the default), so every create path, import and the Actions generator follow an override. The counter is per type, not per prefix, so a change never reuses a number; a stored code never changes. An organisation-owned record resolves from the organisation's overrides only. One read per owner is memoised on the session and dropped at commit or rollback.
- **Tables.** `organization_code_prefixes` and `project_code_prefixes`, a sparse `(owner, artefact_type, prefix)` map: no row follows the next tier. Resolution is per type (a child project inherits instead of silently reverting).
- **Rules** (`code_rules.record_prefix_error`, `services/code_prefixes.set_override`): 2 to 5 letters A-Z, so a qualified code still splits on its first hyphen and a code is always letters, a hyphen and a number; not the organisation's code or a project's code; the effective prefixes of all types in a scope are unique. A write is checked in every scope it changes (the organisation and every project for an organisation change; the project and its descendants for a project change), for the type being changed only, so a collision that predates the write cannot block an unrelated edit.
- **One reading of a code.** A code is `PREFIX-nnn` with at least three digits (`code_rules.RECORD_CODE_PATTERN`; `split_record_label` for a summary label). The frontend twin (`components/artefactCode.ts`) is held to it by shared vectors (`artefactCodeCases.json`, read by both a story and a backend test). A compliance clause label (`ISO-27001 v2.0 · A.5.15 ...`) is never split. A parser must not assume a fixed prefix: use these, never a per-type literal.
- **API.** `GET/PUT/DELETE /api/v1/orgs/{id}/code-prefixes[/{type}]` (read by any member, written by an organisation administrator) and `/api/v1/projects/{id}/code-prefixes[/{type}]` (read by a project member, written through `require_project_manage`). A row carries the effective prefix, the tier that decided it (a parent project by tier only, never by name), and what clearing returns to. The list leaves out the types of a module the scope cannot use. Every change is audited (`code_prefix_set`, `code_prefix_cleared`: type and prefixes only).
- **Bundles and templates.** The project bundle carries `code_prefixes` (the project's own), the organisation bundle the organisation's own (a merge adds only types the target has not set). An entry that no longer fits (a type not registered, a prefix now taken) is skipped with a warning; a project made from a template copies the template's own.
- **UI.** `RecordCodePrefixPanel` in Organisation Settings (Projects group) and in Project Admin overview; the record types are grouped into Core and one foldable section per module (the API returns each row's `module_key` and `module_name`), the inherited value is the placeholder with its tier, and a restore control returns to it.

### 4l15. Lifecycle states: configuration and enforcement

A module gives a record type a state path with `ModuleDefinition.lifecycles[type] = LifecycleDefinition(label, path, transitions, labels, optional, gated, entry_guard)` (`app/modules/registry.py`). `transitions` is built from the table the type's own transition function enforces (`services.lifecycles.table_from_enum`), so there is one source. `optional` lists the states a project may turn off (default none, so a type opts in; never the first or last of `path`, an off-path state or a gated one, except a closing approval whose preceding step is itself of kind `approved`: `optional_closing_approval`, `validate_definition`, checked for every registered type by `backend/tests/test_lifecycles.py`); `gated` lists states whose move needs a permission or a second person's decision of its own; `entry_guard(db, user, project, record_id, state)` raises a 403 when the person may not move the record into `state` (the type's own move endpoints' checks, called through their helpers), which lets a skip of steps check every step it passes over. A type without one cannot have steps skipped, and `backend/tests/test_lifecycle_skip.py` requires one for every registered type. `unskippable` lists states a skip may reach but never pass over, because entering one stores what a later state is built on (an options comparison is approved on the version its conclusion stored); a move that names the state it starts from asks `services.lifecycles.skip_requested`. A core file never names a module's states.

```mermaid
flowchart LR
    M["transition function"] --> C["services.lifecycles.check_move"]
    C --> R["resolve_project_lifecycles"]
    R --> P["project choice (own, else nearest ancestor)"]
    R --> O["organisation required states (minus exempt projects)"]
    C --> E["effective_moves: turned-off states stepped over"]
    E -->|"legal"| S["skipped states returned for their checks"]
    E -->|"illegal"| X["ValueError naming the allowed states"]
```

- **Enforcement.** A type's `_transition` calls `check_move(db, project_id, type, current, target)` in place of its own table lookup. It returns the turned-off states the move passes over, so a type can still apply their checks (a Risk applies the guards of every passed-over state). A record the organisation owns (`project_id` is `None`) keeps the full path.
- **Resolution** (`resolve_project_lifecycles`, four queries per call): the project's own row for the type, else the nearest ancestor's (the `resolve_effective_action_types` shape; an empty list is an explicit choice), else every state on; then the organisation's required states are added back unless the project is exempt (the exemption row names the project and may cover its nested children), and the states the governance profiles that apply to the project require are added whatever that exemption says (§4l17). A stored choice is kept when a requirement overrides it, so removing the requirement gives it back.
- **A list response** that carries legal next states (`RiskOut`, `RequestOut.allowed_next_statuses`) resolves the lifecycle once per request and project (`lifecycle_for`, `next_states`), never per record; `backend/tests/test_scaling_shapes.py` guards it.
- **Tables.** `project_lifecycle_settings` (one row per project and type, `disabled_states`), `organization_lifecycle_requirements` (one row per type and state) and `organization_lifecycle_exemptions` (one row per type and project, `include_children`).
- **API.** `GET /api/v1/projects/{id}/lifecycles` (any project member; the effective path, legal moves and the caller's right to change them, for the modules enabled in the project), `PUT .../lifecycles/{type}` (`manage_project_lifecycles`, no server-administrator bypass; a required state is refused with 409), and under `/api/v1/orgs/{id}/lifecycles` the organisation's read, `PUT /{type}` for the required states and `POST`/`DELETE /{type}/exemptions` (`manage_org_lifecycles`). Every change is one `lifecycle_settings` audit event (type and state keys only).
- **Bundles and templates.** The project bundle carries `lifecycles` (the project's own rows); an import stores the choice as written, since a required state beats it when the path is resolved, and skips an unknown type or a state that cannot be turned off with a warning. The organisation bundle carries `lifecycle_requirements` and `lifecycle_exemptions` (a project by its bundle reference; a merge keeps the target's own requirement of a type). A project made from a template copies the template's own rows.
- **Frontend.** `hooks/useProjectLifecycle` reads the project's lifecycle once per record page: `visibleSteps`, `nextOnPath` (Promote goes to the next step that is on), `lastOnPath` and `canMove(from, to, base)` (an actions-menu row appears where the server accepts the move; `base` is the answer while the configuration is unknown). Settings are `ProjectLifecyclesPanel` (Project administration) and `OrgLifecyclesPanel` (Organisation administration); a module's page passes its own path and type key and imports nothing from another module.
- **Skipping steps on one record.** A person may move a record to a later step of its path with a reason (`check_move(..., record_id=)`, `skip_moves`). The request carries the percent-encoded reason in `X-Lifecycle-Skip-Reason`; `deps.capture_lifecycle_skip` (mounted on every module router in `main.py`) authenticates the caller and stores a `SkipRequest` on the session, so each type's move endpoint runs unchanged. The move is accepted when the project allows skipping (`resolve_skip_policy`: its own choice, else the nearest ancestor's, else off, unless the organisation forbids it and the project is not exempt), the target is a later main-path step the path does not already allow, no gated, `unskippable` or organisation-required step is passed over, and the type's `entry_guard` accepts the person for every enabled step passed over. It writes one `steps_skipped` audit event (from, to, skipped keys and labels, reason) and returns the steps passed over, so a Risk still applies their checks. Tables `project_lifecycle_skip_settings`, `organization_lifecycle_skip_policies` and `organization_lifecycle_skip_exemptions`; API `PUT /projects/{id}/lifecycles/skip` and `GET`/`PUT /orgs/{id}/lifecycles/skip` with `POST`/`DELETE .../skip/exemptions` (the same two permissions as the rest); the project bundle and the organisation bundle carry `lifecycle_skip`. The frontend reads `skip_transitions` from the one project read (`useProjectLifecycle().skipTargets`) and draws the **Skip steps…** row through `useSkipSteps`; the page's `move` makes the target's own request inside `withLifecycleSkip`, which sets the header.

- **Approval separation.** Whether the person who created a record may approve it is a setting per record type with an approval step (`services/approval_separation.py`). The types are read from the registry (`approval_gates`: every `LifecycleDefinition` with a gated state, whose `record_model` names the model holding `creator_id`, plus the core `requirement` and `change_request`), so a module that registers a gated lifecycle is covered with no core edit. `resolve_separation` gives a project's rule (its own choice, else the nearest ancestor's, else the default "creator may approve"; an organisation requirement beats the choice unless the project is exempt). A module's approval endpoint or approve function calls `enforce_record_approval(db, user=, artefact_type=, record=, comment=)` after its permission check: another person approving clears the record's mark, the creator is refused (403) when a separate approver is required, and otherwise the record is marked (`record_self_approvals`, shown as **Self-approved** by `RecordHeader`'s `approval` prop from `useApprovalStatus`) with one `self_approved` audit event, a comment being required when the permission was set on purpose (`ResolvedSeparation.deliberate`). A lifecycle with `self_approval_org_admins_only` limits this to organisation administrators, who always comment; a type that counts more people than the creator as having submitted a record passes `submitter=True`. A module that returns a record to an unapproved state without a new approval calls `forget_approval_mark`. Tables `project_approval_separation_settings`, `organization_approval_separation_requirements` and `organization_approval_separation_exemptions`; API `GET`/`PUT /projects/{id}/approval-separation[/{type}]`, `GET /projects/{id}/approval-separation/status/{type}/{record}`, `GET`/`PUT /orgs/{id}/approval-separation[/{type}]` with `POST`/`DELETE .../{type}/exemptions` and `GET /orgs/{id}/approval-separation/status/{type}/{record}` (an organisation-owned record), under the lifecycle permissions; the project bundle carries `approval_separation` and the organisation bundle `approval_separation_requirements` and `approval_separation_exemptions`; the mark is not bundled (a history fact). A new type with an approval step registers a gated lifecycle (with `record_model`), calls the check at its approval and shows `approval` on its record header; `backend/tests/test_approval_separation.py` fails for a gated type whose model has no `creator_id`.
- **State kinds.** `LifecycleDefinition.state_kinds` maps a type's own state names to a closed vocabulary of kinds that carry behaviour (`STATE_KINDS`, today `approved`: the record has passed its approval gate and is in force). Read through `registry.approved_states(type)`; a type with a gated state must map its approved states (`backend/tests/test_lifecycle_state_kinds.py`) and a type without one is not judged. A person-defined state name never carries behaviour directly.
- **In force before approval.** A type may map an ungated state and a gated one to `approved` (an options comparison is in force once Concluded, and may then be Approved). `registry.in_force_unapproved` names the ungated ones. They can be withdrawn like any in-force state, and `registry.approved_states` leaves them out. A type that lets a project choose declares `unapproved_counts(db, project_id)`; a rule or guard that asks for an approved record therefore reads `services.lifecycles.approved_states_in(db, project_id, type)`, never `approved_states` alone. Each move of such a type also checks the state it starts from, because one target can be reached by moves with different rights (`comparisons/service.py`, `_require_from`).
- **Adding a type:** declare its `LifecycleDefinition` (with an `entry_guard`), call `check_move(..., record_id=record.id)` in its transition function, use `lifecycle_for` for any list that returns legal next states, and read `useProjectLifecycle` in its detail page. The core types declare theirs in `services/lifecycles_core.py` (module key `""`, merged by `get_lifecycles`): a requirement (Reviewed optional, Approved gated) and a change request (no optional state, Approved gated); their endpoints do not call `check_move` yet, so a setting for them is stored and has no effect until they do.

### 4l16. Engine seams, module permission atoms and record sub-types (Traceability & Governance Phase 1)

Four core engines (lifecycle move, approval check, review, baseline check) are extended by modules without core importing one. Each seam lives in core `services/` with the record type's own behaviour as its default; a module registers what applies on top. `app/modules/seams.py` holds the contracts, `app/services/governance_seams.py` resolves them for one project.

```mermaid
flowchart LR
    T["record type's own behaviour (default)"] --> S["core seam"]
    S -->|"module and sub-component in effect"| R["registered resolver, check or adapter"]
    S -->|"none registered, none answers, or module off"| T
```

| Field on `ModuleDefinition` | Contract | Read through |
|---|---|---|
| `policy_resolvers` | `PolicyResolver(seam, resolve(db, project_id, type, subtype) or resolve_project(db, project_id), sub_component)` (exactly one of the two); `seam` is a `GovernanceSeam` (`lifecycle`, `approval`, `review`, `baseline`, `stage_workflow`) | `governance_seams.resolve_policy` (a type at a time) and `resolve_project_policy` (the whole project, for a seam that reads every type at once): first active resolver with a non-`None` answer, else `None` (the built-in default applies) |
| `baseline_check_providers` | `BaselineCheckProvider(key, name, artefact_types, check(db, context, ids_by_type) -> failures, sub_component)`; empty `artefact_types` means every type the baseline holds | `governance_seams.baseline_checks_for_project`, keyed `<module>:<key>`, chosen by the project's `BaselinePolicy`; one failing check refuses the whole baseline (§4l17) |
| `review_adapters` | `ReviewAdapter(schedule, due_reviews(db, project_id, as_of), pending_reminders, mark_reminded(db, marks, when), notification_type, overdue_notification_type, message, fallback_recipients, also_notify, default_lead_days, project_lead_days, reminder_day, sub_component)`; `schedule` is `review_record` (a review row clears the due list) or `next_review_date` (a review writes the next date); the three reminder parts are given together or not at all, and the overdue type, message, fallback recipients and the lead and day options only beside them (§4l17) | `governance_seams.review_adapter_for_project`, `services.review_engine` |
| `approval_gates` | `ApprovalGateDefinition(label, record_context(db, record_id) -> (creator id, project id, organisation id) or None)` for a record type that has an approval gate but no lifecycle with a gated state (its approval state is its own column); the type then takes part in approval separation and approval policy, and its endpoints call `services.approval_policy` and `services.approval_separation` themselves (§4l17) | `registry.get_module_approval_gates`, `approval_separation.approval_gates` |
| `record_subtypes` | `resolver(db, project_id, ids) -> {id: sub-type key}`, in bulk | `registry.resolve_record_subtypes`; core registers the requirement action's type and the requirement's type (`services/requirement_types.py`) in `services/record_subtypes_core.py` |
| `validate_subtype_removal` | `hook(db, artefact_type, organization_id, project_id, name) -> message or None`: a message when an approval policy still names the type, which a type vocabulary's rename, delete and hide then refuse with 409 | `registry.run_subtype_removal_hooks`, called by `TypeVocabulary(subtype_of=...)` and by a module's own type routes |
| `rule_condition_fields` | `RuleConditionField(key, label, value_kind, values(db, project_id, type, ids) -> {id: [values]}, options, options_per_type, artefact_types, sub_component)`: a record property a traceability rule's "applies when" condition may test (§4l17); `values` reads in bulk; `options(db, project_id or None, type)` returns the closed set the editor offers, each choice a string or a `RuleConditionChoice(value, label)` (the rule stores the value, the editor shows the label), and `options_per_type` has it read once per record type (the status states, from the type's lifecycle), served as `options_by_type` | `registry.get_rule_condition_fields` (a key claimed twice keeps the first); the module registers sub-type, requirement type rank, component, category, tag and status (`modules/traceability/rule_fields.py`), and another module adds its own with no edit to the rule code |
| `shell_reads`, `record_page_reads` | `PageRead(path, query, live, artefact_types)`: a GET route the module's part of the navigation, or of every record page, always requests (§4l48). It is answered inside the page's combined read, under its own permission check | `registry.get_shell_reads`, `get_record_page_reads` (`services/combined_reads.py`) |
| `rule_target_conditions` | `RuleTargetCondition(key, label, help, phrase, unmet, artefact_types, matches, references, names_principals)`: a condition a traceability rule may put on the record at the other end of a link (§4l17), such as an Engagement that covers a persona. `matches` reads in bulk and returns the ids that meet it. What a condition names is stored by id: records through `references` (`RuleReferenceSource(artefact_type, offered, named)`, which lists what an owner may name and resolves names), or users and groups with `names_principals`. The engine names no record type | `registry.get_rule_target_conditions`; a key repeated within a module is an error |
| `record_expectation_providers` | `RecordExpectationProvider(key, expectations(db, project, type, record id or None, viewer) -> RecordExpectations, sub_component)`: the links and fields the module asks of a project's records, every one the type may meet or, for one record, those it does not satisfy (§4l50) | `services.record_expectations.expectations_of`; a key repeated within a module, or an unknown sub-component, is an error |
| `administrative_permissions` | `ModuleAdministrativePermission(key, label, org_roles, project_roles)` | `get_all_permissions` (vocabulary) and `get_effective_permissions` (holders) |

- **A registration applies to a project only while its module is on and, when it names a `sub_component`, that one is in effect** (`governance_seams.registration_active`), so switching a part off removes its contribution. `ModuleDefinition` rejects a registration that names a sub-component the module does not declare, and a duplicate check or atom key.
- **Administrative atoms** are bare lower-case keys (no `:`), unique across core's `ADMINISTRATIVE_PERMISSIONS` and every module (`get_module_administrative_permissions` skips a duplicate with a warning, so a module can never widen who holds a core atom). The roles a `ModuleAdministrativePermission` names hold it in their organisation (`org_roles`, organisation administrators by default, in every project) or their own project (`project_roles`); a module role or custom role can list it in `permissions` as for any atom. Core's list never names a module's atom.
- **A contract holds only what every registrant needs now.** The phase that builds a seam extends its contract and the policy object it returns.

**Memoised reads.** A read that judges many records (rule status, link columns, matrices, coverage, baseline checks, Governance Health) asks the same questions once per type, rule and column. Inside `registry.memoize_module_state()` these are each answered once:

| Kept for the block | Read through |
|---|---|
| Module and sub-component availability, a project's ancestor chain, its applicable profiles and project-wide policies | `registry`, `project_hierarchy.get_project_chain_ids`, `governance_seams.resolve_project_policy` |
| Record summaries, so a module's summary provider is asked about a record once | `record_summaries`, `registry.get_artefact_summaries_in_project` |
| Each record's links, as plain rows | `relationships.link_rows_by_record` |

- `services.request_memo.memoized_reads` opens the block (with `memoize_user_lookups`) for a GET; the Traceability and Governance routers and the record list extensions use it. A core check runner or a read-only part of a write opens the block itself.
- **Nothing inside a block may change** module settings, records or links and then read them again.
- **A new read that loops over types or rules** reads links and summaries through these helpers, not through ORM queries of its own.
- `modules/traceability/tests/test_traceability_statement_counts.py` fails when a Traceability or Governance read grows with the records or loses the memo.

### 4l16b. Write paths: lookups and outbound work

What a module gets on its create and write steps without code, and what it must do to keep it. The same reuse applies to every read request (`LookupReuseMiddleware` opens it around each HTTP request), so a screen that asks a module-state question once per module reads each answer once; `backend/tests/test_read_request_lookups.py` fails a read that goes back to one statement per module.

| A write path | How |
| --- | --- |
| Reads its type vocabulary, settings and rules once per request | Mark each configuration, module-state, membership or role model `RequestCached` (`app.lookup_cache`): `class RiskTypeDefinition(UUIDPKMixin, TimestampMixin, RequestCached, Base)`. Never mark a record table, or a table a request polls |
| Asks a lookup question from several places | Decorate the function `@lookup_memo` (`modules.registry`) when it reads marked tables only; `@scoped_memo` stays for read-only blocks |
| Locks a counter | `lock_project_for_update(db, id, for_counter=True)`: any other lock drops every kept lookup, so what it guards is read afresh |
| Tells someone | `services.notifications.notify`: the email leaves after the commit and the response |
| Calls a remote service after a change | `services.after_commit.defer(db, work, record_id)`: never inside the request, which holds row locks until it commits |

- **Module state is read in bulk.** `is_module_enabled` and the sub-component checks read all of an organisation's or a project's rows once (`_organization_module_rows`, `_project_module_rows` and their siblings in `registry`), so a question about every module costs one statement per table. A new module-level setting is read the same way, never one key at a time.
- **Roles of many people are read in bulk.** Resolve them inside `services.rbac.memoize_user_lookups()`; the effective-member list primes every person's direct roles, groups and organisation roles at once. `backend/tests/test_access_lookups_scale.py` fails a member read whose statements grow with the members.
- A change made through any session or Core statement invalidates; a database trigger or an `ON UPDATE` foreign key that wrote a marked table would not be seen, and `backend/tests/test_lookup_cache.py` fails for either.
- A foreign key that cascades or clears must be declared on the model as in the migration (the same test).

#### Statement ceilings

Each type declares, on its `ScalingProbe`, the most SQL statements its write requests may run:

```python
ScalingProbe(
    list_path=_BASE, create=_create,
    writes=WriteCeilings(create=31, tags=43, steps=(
        WriteStep("propose", 36), WriteStep("approve", 65, {"comment": "Write guard"}),
    )),
)
```

| Field | Meaning |
| --- | --- |
| `create` | The probe's `post` to `list_path`, otherwise its last `post` |
| `tags` | Setting the record's tags |
| `steps` | The other writes, walked in order on one new record; `action` is the path under the record (`""` for the record itself), `body` a mapping or `body(api, record_path)`, `method` defaults to `POST` |

`backend/tests/test_write_ceilings.py` fails a probed type with no `writes`, a type with a state path and no step, a
request over its ceiling, and a ceiling more than three above what runs. To set the figures, declare `0` and read them
from the failure. A create runs about 30 to 40 statements for a plain record and 55 to 100 for one that also writes
links, places or ports; a state move 20 to 65, and more where it notifies several people or applies a change. A type far
outside these is reading something once per row or from an unmarked table. Counts say nothing about a slow statement:
that is what the `write_steps` performance scenario measures.

### 4l17. Governance profiles (Traceability & Governance Phase 1b)

An organisation sets governance policy for its projects through **profiles**: named sets of policy that bind, default or are offered to the projects they reach. `modules/traceability/` owns the tables (`governance_profiles`, `governance_profile_targets`, `governance_profile_exemptions`, `governance_profile_choices`); a profile holds no policy itself, each later policy table carries a `profile_id` and registers a `ProfileContributor`.

| Mode | Applies to a reached project | A project may |
|---|---|---|
| Enforced | always, unless the project is exempt | nothing; only the organisation exempts (a named exemption, optionally with nested children, with a reason) |
| Default | unless the project opts out | opt out |
| Opt-in | only where the project opts in | opt in |

A profile reaches **all projects** or **selected projects**, each optionally with its nested children (so "a project with its children" is one selected target). A project's own choice never covers its children: reach down the tree is the organisation's decision, so a manager of a parent project cannot decide for children they may not manage.

```mermaid
flowchart TD
    P["profile and project"] --> R{"reaches the project?"}
    R -->|no| N["not_targeted"]
    R -->|yes| M{"mode"}
    M -->|enforced| E{"exempt?"}
    E -->|yes| X["exempt"]
    E -->|no| F["enforced"]
    M -->|default| D{"opted out?"}
    D -->|yes| O["opted_out"]
    D -->|no| DF["default"]
    M -->|opt_in| I{"opted in?"}
    I -->|yes| OI["opted_in"]
    I -->|no| A["available"]
```

`enforced`, `default` and `opted_in` mean the profile's policy applies. `profile_resolution.outcome_for` is the one rule behind the project view, the organisation's impact view and `applicable_profiles(db, project_id)`, which returns the applying profiles Enforced first, then Default, then Opt-in, each by name. A policy kind's resolver reads that list, then the project's own rows, then the nearest ancestor project's, then the built-in default, and states its own merge rule where two profiles set the same policy. A choice or exemption left from an earlier mode is ignored and kept.

- **`ProfileContributor(key, name, count_rows, export_rows, import_rows, sub_component, audit_rows)`** (`modules/seams.py`, `ModuleDefinition.profile_contributors`, read through `registry.get_profile_contributors`): a policy table with a `profile_id` foreign key (`ON DELETE CASCADE`). The profile screens, row counts and bundles call it, so a policy table needs no per-table profile code. A kind whose sub-component is off for the organisation is not listed, its rows are kept and still travel in bundles.
- **API.** Organisation, `/api/v1/orgs/{organization_id}/modules/traceability/profiles` (list, create, read, rename and change mode, delete, `PUT .../targets`, `POST` and `DELETE .../exemptions`): the module on and `manage_org_governance`, with no server-administrator bypass. Project, `/api/v1/projects/{project_id}/modules/traceability/profiles` (the profiles reaching the project and what each does; `PUT .../{profile_id}/choice`): reading for any member, choosing needs `manage_project_governance`. A project is told only about profiles that reach it.
- **Audit.** One `governance_profile` event per change (`created`, `updated`, `targets_set`, `deleted`, `exemption_added`, `exemption_removed`, `choice_set`, `choice_cleared`) carrying keys, modes and counts, never a description, reason or policy content.
- **Bundles.** The organisation bundle carries profiles, targets and exemptions (by project reference) and every contributor's rows; the project bundle carries the project's choices by profile name (template configuration). An import never relaxes an Enforced profile: a project bundle holds no exemption, a choice for an Enforced profile is refused, and a merge keeps the organisation's own profile of the same name. A profile a merge adds keeps its mode, and an Enforced one is reported in the warnings.
- **Lifecycle policy (Phase 2).** The first policy table. `governance_lifecycle_requirements` (profile, type, state: one row each, as `organization_lifecycle_requirements`) and `governance_lifecycle_skip_policies` (one row per profile) register as the `lifecycle` contributor and answer `GovernanceSeam.LIFECYCLE` through `PolicyResolver.resolve_project`, which returns a `LifecyclePolicy` (`required`: type, state, then the names of the profiles requiring it; `skip_forbidden_by`). `services.lifecycles.resolve_project_lifecycles` adds those states to the ones that bind the project (`ResolvedLifecycle.profile_required`, `enforced`) and `resolve_skip_policy` adds the ban (`SkipPolicy.profile_forbidden_by`); the project lifecycle response names the sources (`required_by_profiles`, `skip.forbidden_by_profiles`). Merge: required states unite across the organisation and every applicable profile and any one profile may forbid skipping, so no source relaxes another; a profile's exemption or a project's opt-out removes only that profile, and an organisation exemption never lifts a profile. Only an optional state of a registered type can be required (`validated_states`), so no profile can turn off a gated step. API (organisation, `manage_org_governance`, the `lifecycle_policies` part on): `GET /profiles/{id}/lifecycle`, `PUT /profiles/{id}/lifecycle/{type}` (`{"required": [...]}`), `PUT /profiles/{id}/lifecycle/skip` (`{"forbidden": bool}`); one `lifecycle_updated` or `lifecycle_skip_updated` event each. Rows travel in the organisation bundle as the profile's contributions (`kind` `required_states` or `skip`).

```mermaid
flowchart LR
    ORG["organisation requirement<br/>(minus its exemptions)"] --> U["union"]
    PRF["applicable profiles' required states<br/>(Enforced, Default not opted out, opted in)"] --> U
    U --> EN["ResolvedLifecycle.enforced<br/>cannot be turned off"]
    OWN["project's own turned-off states"] --> D["disabled = own minus enforced"]
    EN --> D
```

- **Approval policy.** One core check, `services/approval_policy.require_approver`, which every approval path calls: the Requirement (`approve`, the edit with status Approved), the Change Request decision, a Decision, a Strategy, Guiding Principle or Pain Point acceptance, a Risk acceptance, a traceability exception and a Compliance assessment. The caller passes its own default (so each type keeps its own rule and 403 message); `GovernanceSeam.APPROVAL` answers `ApprovalPolicy(roles, groups, only, change_requests)`:

```mermaid
flowchart TD
    C["require_approver"] --> O{"policy.only?"}
    O -->|yes| N{"role held or<br/>group member?"}
    N -->|yes| A["admitted"]
    N -->|no| R["403 naming who may"]
    O -->|no| D{"default, approve_baseline<br/>atom, or named?"}
    D -->|yes| A
    D -->|no| X["403 with the type's message"]
```

  - **Restriction.** `only` binds the paths that do not pass through `require_approver` too: `stage_workflows.may_lock_phases`, the stage and track lifecycle entry guards, `component_stages.may_move_locked`, the review deadline sweep (`services/stages.py`, which then approves nothing and notifies the managers), a change request that changes requirements (`require_change_request_approver`, off with `change_requests`) and an exception to an Enforced rule. A server administrator is admitted by nothing.
  - **Merge (`modules/traceability/approval_policy.py`).** Sources are the applicable profiles, then the project's own row or else the nearest ancestor's. With any `only` source the approvers are the union of the `only` sources; otherwise of all.
  - **Limited to one type of record.** A row may carry a `subtype` (a requirement type, decision type or workflow type, from `record_subtype_options`; `null` is the whole type). Within one source the row for the record's own type wins and the whole-type row applies to the rest; sources then merge as above, so a type row never relaxes another source. A check that has a record (approval, the edit path, a change request, the status route, the baseline check) passes the record's type (`record_subtypes`); a check with no record (stage locking, capability checks) reads the whole-type row only. A change request is judged under the type of the requirement it changes. Uniqueness is two partial indexes per owner (`subtype IS NULL` and `IS NOT NULL`). A type a row names cannot be renamed, deleted or hidden while it does (`TypeVocabulary(subtype_of=...)` and `ModuleDefinition.validate_subtype_removal`, which each module with a named type vocabulary calls from its own rename and delete routes); disabling keeps the name and is allowed. The loosening guard keys on owner, type and sub-type.
  - **Tables** (migrations `0210`, `0221`): `governance_approval_policies` (owner, type and optional `subtype`; `only_approvers`, `covers_change_requests`), `governance_approval_policy_roles`, `governance_approval_policy_groups` (one of `org_group_id`, `project_group_id`, `required_group_id`; a required group stands for the group it puts in each project, through `managed_project_groups`).
  - **Roles.** A role is **held, never composed**: `rbac.user_holds_module_role` is a direct or group grant (or a role the module declares as overriding it), so a server, organisation or project administrator is not admitted by a role they merely compose with elsewhere; a role of a module that is off for the project, or unknown, admits nobody. Roles are held through groups by effective membership (`get_effective_project_roles`, `held_custom_role_ids`).
  - **Groups** count by effective membership; a policy names no individual. A named group cannot be deleted (`ModuleDefinition.validate_org_group_deletion`, `validate_project_group_deletion`), nor a required group removed while its profile's policy names it.
  - **Loosening.** `loosening_guard` refuses a personal access token a change that removes a restriction, admits someone new to one or stops it covering change requests, across profile and project routes.
  - **API** (module and `approval_policies` part on): organisation `GET /profiles/{id}/approval`, `PUT /profiles/{id}/approval/{type}` (`manage_org_governance`); project `GET /approval-policies` (any member; effective approvers with sources, `only_these_may_approve`, `no_approver`), `PUT /approval-policies/{type}` (`manage_project_governance`; `roles: null` follows the ancestor; `subtype` limits the row to one type of record, and each type entry lists its `subtypes` and `subtype_options`). The record status route (`GET .../approval-separation/status/{type}/{id}`) tells a page whether approval is restricted and why the caller may not. Governance health lists `approval_warnings`.
  - **Bundles.** A project's rows (`governance_approval_policies`; template configuration) and a profile's (`traceability:approval`) carry custom roles and groups by name. A restriction whose approvers cannot be found is kept, with a warning.
  - **Stage locking:** a holder of a role the policy names for `requirement` may also enter or leave a locked status of a stage or a component track (`stage_workflows.may_lock_phases`), and only those moves; completing the stage's requirements during one (`cascade_to_requirements`) still needs project management. The permission atom alone does not admit them. A stage response carries `can_lock` and `can_manage` so a screen offers each person only the moves they may make.

```mermaid
flowchart TD
    A["person approves a record"] --> D{"type's own default admits?"}
    D -->|yes| OK["admitted"]
    D -->|no| T{"holds the type's approve_baseline atom?"}
    T -->|yes| OK
    T -->|no| P{"holds a role the project's policy names?<br/>(profiles + own row or nearest ancestor's)"}
    P -->|yes| OK
    P -->|no| NO["403 with the type's own message"]
    OK --> S["then: approval separation, MCP gate, row lock"]
```

- **Review policy (Phase 4).** One core engine, `services/review_engine.py`, reads a type's schedule through its `ReviewAdapter` and applies the project's `ReviewPolicy` (`modules/seams.py`): an `interval_days` (the longest gap between reviews), a `lead_days` (how early the reminder is sent) and a `default_owner` (a user or group). Core registers the requirement's adapter (`services/reviews.py`, module key `""`, `schedule="review_record"`); a module registers its own in `ModuleDefinition.review_adapters`, and a type with an adapter is configurable with no further code. The daily sweep (`review_engine.send_review_reminders`, the scheduler's one review job) asks every adapter that hands over `pending_reminders`: a record whose reminder window has opened (`reminder_open`: today is `lead` days before the due date or later) is reminded once per due date, and the recipients are the record's own reviewer (every active member of a group), else the policy's default owner, else the project managers. The lead is the record's own, else the policy's, else the project's default, else 7 days. A project where the adapter's module is off is skipped. Dates: a due date is a calendar date; lists compare with the caller's day (`effective_today()`), the sweep with the UTC date; a review clears a due date once it falls on or after the moment that date begins anywhere on Earth (UTC+14). The engine also offers `next_due_date` and `check_next_review_date` (the interval caps a review date, applied by Risk and the requirement, see Phase 7 below), `may_review_as_default_owner` (the default owner may record the review of a record with no reviewer of its own and nothing else) and `due_reviews(db, project, as_of)` for the Health view. An adapter may also name a separate overdue notification (`overdue_notification_type`, one "due" and one "overdue" reminder per due date, stamped by `mark_reminded(db, marks, when)` with the date and kind of each), its own notification wording (`message`), its own fallback recipients before the project managers (`fallback_recipients`), people always told in addition (`also_notify`), its own default lead in place of the project's (`default_lead_days`) and the sub-component that must also be in effect (`sub_component`). A `ReviewReminder` with no `project_id` names its organisation (a standard's review): no review policy and no project default lead apply, the module must be on for the organisation, and `entity` names what its notice opens. Tables (migration `0210`): `governance_review_policies` (one row per owner and type, a profile or a project by a check constraint, with the default owner as a `PrincipalReference` so deleting the group clears it). The `review` contributor and the `GovernanceSeam.REVIEW` resolver return a `ReviewPolicy`: **only tightening** across sources, the shortest interval, the longest lead and the first default owner in precedence order (profiles, then the project's own row, else the nearest ancestor's; an empty own row is a choice and removes no profile setting). A profile may name a user or an organisation group as default owner; only a project's own row may name a project group. API (module on, `review_policies` part on): organisation `GET /profiles/{id}/review`, `PUT /profiles/{id}/review/{type}` (`manage_org_governance`); project `GET /review-policies` (any member; each setting names its source) and `PUT /review-policies/{type}` (`manage_project_governance`; `settings: null` follows the ancestor). One `review_updated` (profile) or `governance_review_policy` `updated` (project) event per change, with the values and the owner's type only. A project's own rows travel in its bundle (`governance_review_policies`, template configuration); a profile's as the `traceability:review` contribution.
- **Existing types on the engine (Phase 7).** *Risk (7a)* registers `RISK_REVIEW_ADAPTER` (`modules/risk_management/reviews.py`, `schedule="next_review_date"`): the core sweep now sends its "due soon" and "overdue" reminders, once per review date each (the module's own 03:00 job is gone), the lead is the record's own (none), else the policy's, else the project's default; recipients are the owner, else the policy's default owner, else Risk Managers and project managers. `record_review` applies the policy's interval to the next review date and compares the future-date rule with the caller's day. The default owner may review a risk that has no owner. *Decisions and Context & Strategy (7b, 7c)* already ran their approval through `services.approval_policy.require_approver` and their moves through `check_move` (Phases 2 and 3); `tests/test_governed_types_parity.py` pins that a policy role, and only that role, admits a person to approve or reject. *Requirements and Change Requests (7d):* `services.requirements.check_status_move` and the change request workflow call `check_move`, so a state a project turned off is stepped over by an approval, a stage baseline and an edit, and refused as a direct target; the Requirement table lets a draft be approved directly, so a required Reviewed state only stops a project turning it off. A requirement created through an approved change request is born Approved by that decision and does not pass the requirement lifecycle. The requirement review route admits the policy's default owner when the requirement has no reviewer. A review date a person sets or changes on a requirement (create, edit, change request) may be no later than the policy's interval from the caller's day (422); an unchanged date, no date and an approved requirement's change request are not capped. *Compliance (7e)* declares `approval_gates` for the assessment (`modules/compliance/approval.py`): the approve and reject routes take any member and check `require_assessment_approver` (a Compliance Officer or higher by default, plus a policy role or the type's `approve_baseline` permission); approval separation applies to approving (the assessor is the creator) and not to rejecting, and a self-approval is recorded as for every gated type. *Compliance reviews (7h)* register `COMPLIANCE_REVIEW_ADAPTER` under `compliance_review` (`modules/compliance/review_adapter.py`): the module's own review sweep and job are gone; the lead is the module's own 14 days (`default_lead_days`) unless a policy sets one, the owner and the Compliance Officers (a standard's review: the organisation's Compliance Managers) are told (`also_notify`), and a review of a standard has no project policy. *Stakeholders (7g)* register Persona, Stakeholder and Stakeholder Need lifecycles (`modules/stakeholders/lifecycles.py`) from their transition maps, with no optional state, and their `transition_*` functions call `check_move`. *Project stages and component tracks (7i, 7j)* are lifecycles (`project_stage`, `component_stage`; `services/lifecycles_core.py`) whose states are the types of status a workflow defines (Open, Review, Locked, Closed on the path, On hold off it): moves are free between any two types, Review is the one optional state, Locked is not a gated state because entering it is governed by the requirement approval policy and the baseline checks, and `stage_workflows.apply_phase_move` calls `check_move` for both (a move between two statuses of one type is not a lifecycle move). *Pain Point acceptance (7k)* makes `accepted` a gated state: the accept route asks `require_pain_point_acceptor` (the decide-tier right, or a role the approval policy names) and applies approval separation with the submitter as the creator. *Architecture (7f)* registers a lifecycle for the element, connection, diagram and state machine diagram (`modules/architecture/lifecycles.py`) built from `transitions.STATUS_MOVES`, with Proposed optional; each status endpoint calls `check_move` and the offered moves (`allowed_status_moves`) are resolved once per project through `ProjectMoves`.
- **Stage governance (Phase 7.5).** *Allowed statuses:* the stage and component track responses list `unavailable_phases` (`phase`, reason, `turned_off`): the types the project's lifecycle (`project_stage`, `component_stage`) does not let the holder move to, resolved once per request (`stage_workflows.PhaseMoves`) from the lifecycle `apply_phase_move` checks, independent of `can_lock`; the pickers show them unavailable (`utils/phaseOptions`). *Status schedules on the review engine:* `STAGE_PHASE_REVIEW_ADAPTER` (type `stage_phase`, `services/stage_phase_plans.py`) replaces the module's own daily status sweep and job: an "upcoming" reminder against a status's expected start (a status ahead of the current one) and an "overdue" reminder against its expected end (the current status, not closed), each once per date, with the recipients the track's owner, else the stage's owner, else the review policy's default owner, else the project managers. The contract gained `ReviewReminder.kind` (`due` or `overdue`, so a row with two dates yields two reminders and the engine infers nothing from one date), `ReviewReminder.detail`, `ReviewAdapter.reminder_day(now, kind)` (the latest day anywhere, UTC+14, for "upcoming" and the earliest, UTC-12, for "overdue") and `ReviewAdapter.project_lead_days` (the project's status lead time, which a review policy's lead overrides). *Review deadline:* `STAGE_REVIEW_ADAPTER` (type `stage_review`, `services/stages.py`) sends `stage_review_deadline` once per deadline (the deadline's UTC date; `project_stages.review_deadline_reminded_for`, cleared whenever a deadline is set) to the project's stakeholders who have not responded and, through the engine's fallback, the managers; a deadline already passed is not reminded and is approved by `auto_approve_overdue_stage_reviews` as before. *A required stage workflow:* the `stage_workflow` profile contributor (`governance_stage_workflow_policies`, one row per profile: an organisation workflow and a `default` or `restrict` mode, in the `lifecycle_policies` part) answers `GovernanceSeam.STAGE_WORKFLOW` with a `StageWorkflowPolicy`; core `stage_workflows.effective_workflows` and `default_workflow` read it: the first profile by precedence supplies the workflow new stages start in, every named workflow stays available and cannot be hidden (409), one restricting profile limits the project to the named workflows, existing stages are never moved and an organisation workflow a profile requires cannot be deleted (`stage_workflow_references`). API: `GET/PUT/DELETE /profiles/{id}/stage-workflow`; MCP `get_profile_stage_workflow_policy` and `set_profile_stage_workflow_policy`. *Compliance approval (7.5g):* the assessment's approval state is the `project_compliance_requirement` lifecycle (`modules/compliance/lifecycles.py`; path not assessed, assessed, pending approval, approved; Pending approval optional, Approved gated; rejected and requires reassessment off the path); submit, approve and reject call `check_move`, so a project that turns the submit step off approves or rejects an assessed requirement directly, still behind the approver and approval separation, and the automatic resets (a reassessment, a material change) stay unconditional.

```mermaid
flowchart TD
    S["daily sweep"] --> A["each registered adapter with reminders"]
    A --> P["pending reminders: records not yet reminded for their due date"]
    P --> L{"window open?<br/>today >= due - lead<br/>(record, policy, project, 7 days)"}
    L -->|no| W["wait"]
    L -->|yes| O{"recipients"}
    O -->|"record's reviewer"| N["notify, mark reminded"]
    O -->|"none: policy default owner"| N
    O -->|"none: project managers"| N
```

- **Baseline policy (Phase 5).** Core `services/baseline.py` runs the checks a project's policy enables before a stage baseline (a stage entering a locked status) or a manual one, over the records the baseline would hold, and before an approval over the record approved. `GovernanceSeam.BASELINE` answers a `BaselinePolicy(stage_checks, manual_checks, manual_approval_checks, automated_approval_checks)` of namespaced check keys; `BaselineCheckContext.kind` is `stage`, `manual`, `approval` or `move`, and `automated` marks the review deadline approving a stage. A `move` is a record moving forward along its lifecycle `path` (`services.lifecycles.check_move` calls `services.baseline.check_record_move`; a draft save, a backward move and a move to a state off the path are never checked, and `lifecycles.moves_checked` lets a caller that has already judged a batch skip the per-record check). `BaselinePolicy.move_checks` names the checks for it, a `BaselineCheckProvider` takes part with `at_moves=True`, and `PolicyResolver.may_apply(db, project_id, scope)` is an optional conservative test (one statement per request) that lets a type's move skip policy resolution when nothing could apply; required fields may be limited to one record sub-type. `services.approval_separation.enforce_approval` runs the approval checks (`services.baseline.check_record_approval`), so a new gated type needs no call; a path that changes the record as it approves it passes `check_record=False` and calls the check after the change. a `BaselineCheckProvider` (`key`, `name`, `artefact_types`, `check(db, context, ids_by_type) -> failures`) is the check itself, registered by any module, so Traceability's "Required" level and Compliance plug in with no core edit. An empty `artefact_types` means every type the baseline holds. One failing check refuses the **whole** baseline with every failure listed (`BaselineRefused`, a 409 whose `detail` is `{message, failures[]}`): nothing is approved, locked or stored. With no policy no check runs. When a check is enabled the module records are captured once and the same capture is stored if the baseline is written.

```mermaid
flowchart TD
    B["stage enters a locked status, or a manual baseline"] --> P{"policy enables checks for this kind?<br/>(profiles + own row or nearest ancestor's)"}
    P -->|no| W["write the baseline as before"]
    P -->|yes| C["capture module records once"]
    C --> K["run each enabled check over the records the baseline would hold"]
    K --> F{"any failure?"}
    F -->|no| W
    F -->|yes| R["refuse the whole baseline: 409 with every failure<br/>nothing approved, locked or stored"]
```

  The module's policy (`governance_baseline_policies`, `_checks`, `_required_fields`; profile or project owned) holds `applies_to_stage` (default), `applies_to_manual`, `approval_checks` (`off`, the default, `manual`, `automated`, `manual_and_automated`) and `notify_managers` (managers are told when the review-deadline sweep is refused; default on, on when any applying policy asks) per owner; each source keeps its own kinds when merged by union. Two built-in checks: **required fields** (a field is one of the type's list columns, so every baseline type and a project's custom fields are covered; a project accepts only its own columns, a profile any key and offers `GET /profiles/{id}/baseline/fields?project_id=`) and **required approvals** (a stage baseline needs a person who may approve requirements and whom approval separation lets approve each draft they created, because the stage baseline is itself the approval; a manual baseline needs requirements already approved). Routes: organisation `/profiles/{id}/baseline`, project `/baseline-policy`, and `GET /baseline-checks?kind=` which previews the failures and writes nothing. A stage the review-deadline sweep cannot approve because a check fails stays in review, is retried daily and its managers are notified once per distinct set of failures (`stage_baseline_refused`).
- **Governance health (Phase 6).** What the project has achieved against its own configuration, in three parts, served live or from a stored snapshot (`modules/traceability/health.py`, `health_router.py`; the `governance_health` part).

```mermaid
flowchart TD
    V["viewer opens health"] --> M{"mode (project, else organisation, else on demand)"}
    M -->|on_demand| L["compute now: categories, reviews due, checks run as the viewer"]
    M -->|snapshot_on_change| S{"audit event of a governed type after computed_at?"}
    S -->|yes| R["recompute under the project's advisory lock"]
    S -->|no| T["serve the stored snapshot"]
    M -->|snapshot_interval| T
    J["hourly job (ModuleScheduledJob hour=None)"] -->|"interval elapsed"| R
    R --> T
    L --> F["restrict to the types the viewer may read"]
    T --> F
```

  - **Categories** come from `HealthProvider`s (`modules/seams.py`, `ModuleDefinition.health_providers`, read through `registry.get_health_providers`): `measure(db, project_id) -> HealthMeasure(total, done)`, one grouped statement per type, the project's own live records only. `kind` is `completion` (a share done, rounded down so it never shows 100 before the last record) or `outstanding` (a count still open). Core registers the Requirement (approved share), the Change Request (decisions outstanding), the project's stages and, with component statuses on, the components' tracks (share in a Closed status; On hold left out; `open_to_members` shows them to every member, as the stages themselves are) in `services/health_core.py` with module key `""`; a `measure` returning `None` reports no figure for the project; Decisions, Risk and Context & Strategy (strategy, future state, guiding principle, open question) register their own in `<module>/health.py`. A new record type adds a provider and nothing else. **Reviews due** read `review_engine.due_reviews` per type with a review schedule (a calendar date compared with the caller's day, or the UTC date when stored). **Checks** run the project's enabled baseline checks through `services.baseline.evaluate_checks`, which reads them as baseline readiness: each check runs as the kind of baseline it is enabled for, over every record the person could baseline now, and the result is records checked and records failing per check and type.
  - **Counts only.** A snapshot holds numbers and keys, never a code or a title, so one stored row serves every viewer. `restrict_to_viewer` then drops every category, review row and check type the viewer lacks `view` on (`record_counts.readable_provider`), so a number never reveals records they cannot open. The failing records come from the baseline preview, which needs `manage_project_governance`.
  - **Who runs the checks.** A check lists a type through a person's own view, so it never runs as nobody. On demand: the viewer. In a snapshot: the project's configured **check runner** (an active user holding a role in the project; checked at every refresh), else only a person who presses Refresh now. Any other refresh carries the last results forward with `checks.status` `carried_forward` and who ran them and when; `not_run` and `runner_unavailable` say why there are none. A group cannot be a runner: it is an acting identity, not an assignee.
  - **Modes.** `governance_health_defaults` (organisation) and `governance_health_settings` (project; a null mode or interval follows the organisation) hold the choice; `governance_health_snapshots` holds one row per project. `snapshot_on_change` finds a change from the audit trail (an event of a provider's type or a governance policy change newer than `computed_at`, which is taken before reading) and recomputes lazily on the next read; `snapshot_interval` is refreshed by the hourly `health_snapshots` job when `interval_hours` (1, 6, 12, 24, 48, 72, 120, 168, 240 or 336) has elapsed. A refresh takes `pg_try_advisory_xact_lock` for the project, and a reader that cannot take it serves the stored snapshot flagged `stale`. The system's own refresh writes no audit event (derived data); a person's Refresh now and every settings change do.
  - **API** (module on, `governance_health` on): organisation `GET`/`PUT /health-defaults` (`manage_org_governance`); project `GET /health` (any member), `POST /health/refresh` (`manage_project_governance`; 409 on demand or while another refresh runs), `GET`/`PUT /health/settings` (`PUT` replaces every field; `manage_project_governance`). The settings read carries `on_demand_record_limit` (4000) and `checks_enabled`: with every baseline check enabled, on demand crosses the 1 s list budget at about 4,000 records (0.4 s at 800, 9 s at 38,000), while the figures alone stay interactive, so a snapshot mode is advised for a larger project with checks (`health.ON_DEMAND_GUIDANCE_RECORDS`; the `governance_health_checks` perf scenario re-measures it). Project bundle keys `governance_health_settings` (template configuration) and `governance_health_runner` (the person's email; excluded from templates; applied on import only to a member of the project), organisation bundle key `governance_health_default` (a merge keeps the organisation's own).
  - **MCP.** `modules/traceability/mcp_tools.py` declares 29 tools (health, project policy, the organisation's profiles and policy) with `mcp_guidance.md`. Deleting a profile and adding or removing an exemption have no tool (they lift an enforced control and stay a person's act); no tool approves or finalises a baseline.
- **Traceability rules (Phase 11).** A rule says which links a record of one type must carry (`modules/traceability/rules.py`, `rule_tree.py`, `rule_evaluation.py`, `rules_router.py`; the `traceability_rules` part). It has a source (record type and optional sub-type), an `applies_when` tree, a `requires` tree and one enforcement level (`informational`, `warning`, `required`). Both trees are Boolean expressions stored as validated JSON on `governance_traceability_rules` (owned by a profile or a project, never both): `applies_when` nests `all`, `any` and `not` over conditions (a `RuleConditionField`, an operator, a value); `requires` nests `all` and `any` over link leaves (a link type set, a direction, a set of target types counted together, and a minimum and maximum). A link leaf may also limit where the other record is (`projects`: `this_project`, `parent_project`, `child_project`; omitted for no limit). A leaf's `Target` may also condition the record at the other end: `owner_scope` (`any`, `organisation`, `project`: the far record's `project_id` is empty for an organisation-owned record) and `approval` (`any`, `approved`, `not_approved`: the far record's status against `registry.approved_states(type)`, read from `LifecycleDefinition.state_kinds`; a type with no `approved` mapping is not judged and never matches either value). A matrix column takes neither. A rule has a nullable `enforce_at` (a list of `EnforcementPoint`; empty means every point the baseline policy enables) and the `traceability_rules` check runs a rule only at the points of its context (`status.points_of`). A baseline or approval passes the records it approves as `assume_approved`, so they count as approved while it judges the others. The limits are depth 4 and 25 parts. A rule that names something no longer available is kept and shown with a problem; it is never evaluated.

```mermaid
flowchart TD
    R["rule: source type + sub-type, level"] --> S["applies_when tree<br/>(all / any / not over conditions)"]
    R --> Q["requires tree<br/>(all / any over link leaves)"]
    S -->|"records in scope"| E["evaluate_rule"]
    Q --> E
    E --> L["one links query per leaf for every in-scope record"]
    L --> O["per record: count per leaf, satisfied or not"]
```

  - **What applies to a project** (`effective_rules`): the rules of the profiles that apply (Enforced, Default not opted out, Opt-in chosen), then the project's own rules or, when it has none, the nearest ancestor's (the nested fallback). Rules accumulate and each is evaluated alone. A project hides a rule of a Default or Opt-in profile (`ProjectDefinitionSuppression`, kind `traceability_rule`) and restores it; a rule of an Enforced profile cannot be hidden. A profile's rule names only organisation-wide link types.
  - **Conditions on the linked record** (`rule_target_conditions`, `rule_references.py`): a target may carry up to 5 registered conditions, each naming up to 25 records or principals; a record counts when it meets every condition, and any one name of a condition is enough. One level deep: a condition cannot carry another. They are stored by id and shown with the current name (`label`, `exists`), so a rename has no effect on the rule; files and bundles carry names, resolved again on import. A profile's rule names only organisation-owned records and groups. A deleted name is a rule problem and matches nothing; an organisation or project group a rule names cannot be deleted. A matrix column takes none. Each condition is read once per rule for all linked records (`test_traceability_target_conditions.py`).
  - **Evaluation** counts distinct records at the other end of each leaf's links, reading the links once per leaf and the far records once per type and project, so the statement count follows the rule and not the records (`test_traceability_rules.py` pins it). An archived or invisible record is not counted. Links into a parent or child project are counted through a `CrossProjectView` (see **Cross-project traceability** below). The API returns counts only and needs `view` on the source type.
  - **Hierarchy** (`GET /rules/hierarchy`): derived from the active rules, never stored. An edge runs from the record that links (the child, the link's source) to the record linked to (the parent), so an incoming leaf reverses it; a node carries the rank of a requirement type of that name, and an edge is flagged when the child outranks its parent.
  - **API.** Project, `/api/v1/projects/{id}/modules/traceability/rules` (`GET` any member; `POST`, `PATCH`/`DELETE /{id}`, `POST /{id}/hide`, `POST /restore`, `GET /options`: `manage_project_traceability`; `GET /{id}/evaluation`, `GET /hierarchy`); organisation, `.../orgs/{id}/modules/traceability/profiles/{profile}/rules` (and `/rules/options`): `manage_org_traceability`. No server-administrator bypass. The options mark each record type `available` (`registry.artefact_type_enabled_for_project` / `_for_org`); the built-in rule and matrix templates are built from the options in the browser (`frontend/src/modules/traceability/templates.ts`), so they have no API.
- **Traceability status and enforcement.** Computed by `modules/traceability/status.py`, never stored. A record is `incomplete` when an applying rule is unmet, `inherited` when one is met only through carried-over links (any link with a `note`), `excepted` when one is covered only by an approved exception, else `complete`, or `not_applicable` with no rule. `GET .../status/{type}[?record_id=]` and `.../status/{type}/{id}` need `view` on the type. The `traceability:traceability_rules` baseline check (part `traceability_rules`) fails a record for each Blocking rule it does not meet, inherited included and excepted not, wherever the project's baseline policy enables it; a Blocking rule reports `enforced_at` or `not_enforced_reason`. A person clears a carried-over mark with the core **Confirm link** route (`link_authoring.confirm_link_for_artefact`).

```mermaid
flowchart LR
    R["rule + record's links"] --> S{"state"}
    S -->|"holds with confirmed links"| M["met"]
    S -->|"holds only with carried-over links"| I["inherited"]
    S -->|"does not hold"| U["unmet"]
    I -->|"Confirm link"| M
    I & U -->|"approved exception"| E["excepted"]
    I & U -->|"Required, check enabled"| X["baseline or approval refused"]
```
- **Cross-project traceability** (part `cross_project_traceability`, which requires `traceability_rules`; `modules/traceability/cross_project.py`). Links between a project and its parents or children are core and exist whether or not the part is on; the part only decides whether rules count them. A link counts while its two projects are still in one nesting chain. Siblings are never linked.

```mermaid
flowchart TD
    L["link into another project"] --> P{"part on for the<br/>evaluated project?"}
    P -->|no| N["not counted"]
    P -->|yes| C{"projects still in<br/>one nesting chain?"}
    C -->|no| N
    C -->|yes| W{"baseline or approval check,<br/>or organisation counts everyone?"}
    W -->|yes| R{"leaf allows a parent<br/>or child project?"}
    W -->|no| O{"viewer can open the project<br/>and view the record type?"}
    O -->|no| N
    O -->|yes| R
    R -->|no| N
    R -->|yes| Y["counted"]
```

  - **Who sees what.** A check names no viewer and counts every live link, so a baseline or an approval, an automatic one included, has one answer. A status screen counts what the viewer can open; `governance_cross_project_settings` (`GET`/`PUT /orgs/{id}/modules/traceability/cross-project-settings`, `manage_org_traceability`) may switch an organisation to counting everyone. The two can therefore differ under the default: a record can read `incomplete` to a person and still pass a check, or read `complete` and fail one with a `maximum`. Responses carry `cross_project_counting` (`viewer`, `everyone` or null with the part off); no response names a far record. `links_left_out` is true when a link a rule asks for was not counted because this viewer may not open its other end: a yes or no, never a number or a project, and the only case in which the screens show a notice (`CountingNotice`); the rule itself is help on the figures.
  - **A rule that needs another project** (`rule_tree.needs_cross_project`: no branch holds without a link outside the project) cannot be evaluated while the part is off. It is reported in `problems` and `unevaluated_rules`, fails nothing, and a Blocking rule reports `not_enforced_reason: cross_project_off`.
  - **Parent's view.** `GET .../status/{type}` and `GET .../rules/{id}/evaluation` take `?project_scope=` (`services.project_scope`): another project is included only if the caller can open it, its rules part is on and they may view the record type there. Each project is judged by its own rules; status rows carry `from_project_*`, and the counts add a `projects` breakdown over the projects that hold the rule.
  - **Health.** With the part on, a snapshot is also stale after a governed change in a project linked across, or a project moved in the chain.
- **Traceability exceptions** (part `traceability_exceptions`, which requires `traceability_rules`). A `traceability_exception` (`TEX-nnn`) excepts one record from one rule: reason, requester (user or group), a nominated approver (told, no right), expiry date, review date, evidence and comments (`modules/traceability/exceptions.py`, `exception_cover.py`). It is a registered record type (search, export and import, tags, placements, bundles, report fields, review reminders, a health figure) that takes no links (`not_linkable`): its record and rule are its own fields.

```mermaid
stateDiagram-v2
    [*] --> requested
    requested --> approved: approve
    requested --> rejected: reject (comment)
    requested --> withdrawn: withdraw
    approved --> revoked: revoke (comment)
    rejected --> requested: resubmit
    withdrawn --> requested: resubmit
    revoked --> requested: resubmit
```

  - **Who.** Anyone who may read the record's type may request. Approve and reject need `approve_traceability_exceptions`, the type's `approve_baseline` atom or being named by an approval policy (only the last where the policy restricts); a rule of an Enforced profile needs an organisation-level grant (`approve_traceability_exceptions` or `manage_org_traceability` held for the organisation). Of the person who raised it, the requester and the members of a requester group, only an organisation administrator may approve, with a comment and a self-approval mark, and not where approval separation requires another person (`LifecycleDefinition.self_approval_org_admins_only`). Approve, reject and revoke are marked `APPROVAL_ACTION_ROUTE_EXTRA`.
  - **Cover.** Computed on read: approved, not archived, not past its expiry date on the caller's day, the rule in effect and, for an enforced rule, approved at organisation level. An edit to the rule's logic keeps the cover and reports `rule_changed`; deleting the rule ends it. A covered rule reads `excepted`, never `met`, on record statuses, rule evaluation counts and baseline checks.
  - **Locks.** An approved exception changes only its nominated approver and review date; its evidence cannot be removed; one in force cannot be archived.
  - **Import and bundles.** An import raises requests and never approves. The project bundle carries exceptions (`traceability_exceptions`, template records); the record is matched by type, code and title and the rule by profile and name. The organisation-level approval mark is kept only when the importing person holds that right.
  - **API.** `/api/v1/projects/{id}/modules/traceability/exceptions` (`GET`, `POST`), `/{id}` (`GET`, `PATCH`), `/{id}/{approve|reject|revoke|withdraw|resubmit|reviews|archive|unarchive}`, `/{id}/comments` and `/{id}/files`. `GET /{id}` returns `actions`, which is what the record page offers.
  - **Audit and bundles.** One `governance_traceability_rule` event per change (`created`, `updated`, `deleted`, `hidden`, `restored`) with the name, type, level and changed field names. The project bundle carries the project's own rules and the profile rules it hides (`governance_traceability_rules`, `governance_traceability_hidden_rules`; both template configuration) and a profile's rules travel as the `traceability_rules` contribution; a link type travels by name, and a rule naming one the target organisation lacks is reported and not imported (the organisation bundle carries only the default link types).
- **Screens (`frontend/src/modules/traceability/`, registered in its `module.ts`).** The organisation's Governance group holds Profiles (a profile opens in place with Overview, Lifecycle, Approval, Review and Baseline tabs; a tab for a part that is off is left out), Cross-project traceability and Health (the default mode). A project's Governance group holds Profiles (the choice per Opt-in or Default profile), Approval policy, Review policy, Baseline policy (with a preview of the checks), Traceability rules and Health (mode, interval, check runner); each section shows only while its part is in effect. The module has no other admin menu group. Governance health is a tab of the core Project status page (`TierAModuleDefinition.projectPageTabs`, tied to `governance_health`), so the module's one project navigation entry is Traceability. A per-record-type policy is one `PolicyTable` (docs/ux-style-guide.md, "Pattern: policy table"); a project's lifecycle policy stays in the core Lifecycles group, which names the profiles that require a state.

```mermaid
flowchart LR
    subgraph ORG["Organisation administration: Governance"]
        OP["Profiles"] --> OT["Profile tabs: Overview, Lifecycle, Approval, Review, Baseline"]
        OH["Health default"]
    end
    subgraph PRJ["Project administration: Governance"]
        PP["Profiles (choices)"]
        PA["Approval policy"]
        PR["Review policy"]
        PB["Baseline policy and preview"]
        PH["Health settings"]
    end
    PG["Governance health tab of Project status"]
    OT -->|"policy reaches the project"| PA
    OT --> PR
    OT --> PB
    OH -->|"default for"| PH
    PH -->|"mode"| PG
```

- **Traceability screens.** All in `frontend/src/modules/traceability/`, registered in `module.ts`.

```mermaid
flowchart LR
    NAV["Project: Traceability"] --> COV["Coverage tab<br/>record types, record status, matrices"]
    NAV --> MAT["Matrices tab<br/>saved, unsaved, chain or grid, files"]
    NAV --> RTAB["Rules tab<br/>table, tree, diagram"]
    NAV --> EXC["Exceptions tab<br/>record list, export, import, request"]
    EXC --> ONE["Exception page"]
    ADM["Project Administration: Governance"] --> RUL["Traceability rules<br/>rules in effect, editor, presets"]
    OADM["Organisation Administration: Governance"] --> CP["Cross-project traceability"]
    PROF["Organisation profile tabs"] --> PR["Rules and Matrices"]
    REC["every record page"] --> CARDS["Traceability and Exceptions cards"]
    LIST["every record list"] --> COL["Traceability column, link columns, Orphans only"]
```

#### Traceability matrices, coverage and what they add to every list

`modules/traceability/` part `traceability_matrices`, independent of rules. A matrix is a question about the links, generated on each read; only its definition is stored (`governance_traceability_matrices`).

```mermaid
flowchart LR
    DEF["Definition<br/>built-in, profile or project"] --> ROWS["First column<br/>project's records, list filter, project scope"]
    ROWS --> WALK["Walk: one links read<br/>per column and record type"]
    WALK -->|"naming scope: viewer may open"| VIEW["Chain table or grid<br/>and files"]
    WALK -->|"counting scope: as rule status counts"| COV["Coverage"]
    ORPH["Orphans"] --> COV
    RULES["Rule status<br/>(rules part)"] --> COV
```

- **Definition** (`matrix_definition.py`): `rows` (record type, sub-type, a rule's `applies_when` tree) and one to five `levels`, each a target set, a link-type set, a direction (`outgoing`, `incoming`, `either`) and an optional project limit. Ownership follows the rules: profiles accumulate (contribution `traceability_matrices`), a project's own replace the nearest ancestor's, hide and restore (`traceability_matrix` tombstones), never an Enforced profile's. The built-in **Requirements to actions** has a fixed id and can be hidden.
- **Widened scope.** Each project's records are walked and judged from that project's position; the walks share the request project's naming scope, and a record whose expansion cannot differ between walks is expanded once (`matrix_view.Expanded`).
- **Two scopes.** Naming (`NamingScope`) is the Links panel's rule: only records the viewer may open are named, others are counted per cell. Counting (`CountingScope`) is rule status's rule: same-project links all count, links into related projects follow `cross_project.view_for`. Related projects are reached only while `cross_project_traceability` is on.
- **API** (`/api/v1/projects/{id}/modules/traceability`): `matrices` (CRUD, `restore`, `{id}/hide`, `options`), `matrices/{id}/view` and `matrix-view` (ad hoc), `matrices/{id}/export` and `matrix-export` (`csv`, `pdf`, `docx`, `html`, `odt`, `xlsx`, `ods`; `layout=chain|grid`), `status/{type}` (`status`, `sort`, `order`, `limit`, `offset`, `project_scope`; a page ordered by code or title judges only its own records), `coverage` (`include=types|matrices` reads one part: each is computed from every link, so the screen asks for them separately). Views and files take the list filter on the first column and `?project_scope=`. A profile's matrices are under `/api/v1/orgs/{id}/modules/traceability/profiles/{profile_id}/matrices`. Files drop a title the personal-data policy withholds and are audited as `traceability_matrix_exported` (counts and keys).
- **Record list filters** (`RecordListFilter`, `ModuleDefinition.record_list_filters`): `?record_filter=<key>` on every list that takes `services.tags.TagFilter`, the requirements list, record exports, grid and record-list report, with no per-type code. A filter the request project's list does not offer is refused (422). `orphans` is the first: no link to a record that exists and is not archived.
- **Record columns** (`RecordColumnContributor`, `ModuleDefinition.record_column_contributors`): export-only columns on every record table, the record-list report and the requirements report, added when a listed record uses them (`services/record_extensions.py`). An import recognises them and writes nothing; the bulk edit grid omits them. The link columns are one per link phrase (`links_derives_from`).
- **For screens:** `GET /api/v1/projects/{id}/records/{type}/extensions?record_id=…` returns the filters the list offers, the contributed columns with their cells, and which filters each record matches. Core reads it for every list, filter panel and record header, so a module needs no frontend code for a filter or a link column.

#### What a module adds to every record list and page (frontend)

| Field of `TierAModuleDefinition` | What it does | Drawn by |
|---|---|---|
| `recordListColumns` | `load(projectId, type, ids) -> {id: content}`: a column shown by default where a row has a value | `useOptionalColumns(key, columns, records)`, `useContributedColumns` |
| `recordDetailCards` | `render({projectId, artefactType, artefactId})` at a card `rank`; the card returns nothing where it does not apply | `DetailLayout record={…}` |

A module can also add a tab to a core project page instead of a navigation entry of its own:

| Field of `TierAModuleDefinition` | What it does | Drawn by |
|---|---|---|
| `projectPageTabs` | `{page, key, label, summary, subComponent?, render({projectId})}`: a tab beside the page's own. `key` is the `view` value in the address, unique across modules; `summary` is listed in the navigation entry's tooltip | `ProjectStatusPage` (`page: "project_status"`), `Layout` |

```mermaid
flowchart LR
    T["module.ts<br/>projectPageTabs"] --> S["modules/projectPageTabs<br/>module on, part on"]
    S --> P["ProjectStatusPage: tab strip"]
    S --> L["Layout: entry shown, tooltip"]
    U["GET stage-usage<br/>(needs a project role)"] --> P
    U --> L
```

A tab is offered while the module is enabled, its sub-component is in effect and the person has a role in the project (the stage usage read refuses anyone without one). A tab is a presentation choice only: the endpoints it reads keep their own gates. Only the selected tab is mounted.

```mermaid
flowchart LR
    M["module.ts"] -->|recordListColumns| H["useContributedColumns"]
    M -->|recordDetailCards| D["DetailLayout"]
    E["records/{type}/extensions"] --> H
    E --> F["RecordFilterFields<br/>(in TagFilterField)"]
    E --> B["RecordTags badge"]
```

A record list passes `records` to `useOptionalColumns` and `artefactType` to `TagFilterField`; a record page passes `record` to `DetailLayout`. A view computed from links or approvals reads again when `api/recordChanges` signals.

### 4l18. Groups a module requires of projects

A module that requires projects to hold groups registers a `ManagedGroupProvider` (`ModuleDefinition.managed_group_providers`,
`modules/seams.py`); core `services/managed_grants.py` does the rest and imports no module. Traceability & Governance's
required groups (`modules/traceability/required_groups.py`, sub-component `required_groups`) are the one user.

```mermaid
flowchart LR
    P["Provider: required_groups(project)"] --> R["services/managed_grants<br/>reconcile"]
    R --> G["Defined project group<br/>(created, renamed)"]
    R --> W["Role tables<br/>project, module, custom"]
    R --> M["managed_grants<br/>who owns each row"]
    W --> B["services/rbac<br/>unchanged resolution"]
    M --> L["Locks on group and role routes"]
```

| Provider member | Answers |
|---|---|
| `required_groups(db, project)` | The organisation groups and defined project groups the project must hold now, with their roles; empty while the part is off |
| `has_requirements(db, organization_id)` | Whether reconciliation has anything to do |
| `portable_ref` / `resolve_ref` | The requirement behind a defined group, in project bundles |
| `names_requiring_org_group` / `_custom_role` | What blocks deleting an organisation group or custom role |
| `reach(db, organization_id)` | Where each requirement gives roles: the existing projects, and the open-ended part that brings in later ones (`RequirementReach`) |
| `authority_checked(db, organization_id)` | Whether the organisation has a person widen a requirement only where they may grant its roles |

**The right to grant.** A route that can widen a requirement, and its preview, run the change inside
`with managed_grants.grant_authority(db, organization_id, actor):`. Core compares `reach` before and after, ignoring
what is switched off, and refuses (403) naming the roles and projects the actor may not grant:
`rbac.may_grant_project_role`, the rule of the project role routes. A change that newly reaches projects created later
needs `rbac.may_grant_organization_roles`. Narrowing is never checked.

**Why someone has access.** The group routes and the effective-members list say where a requirement is behind access,
from `locks_for`: `required_by` names the sources, and `added_directly` is false when the access exists only because of
them (`groups_added_directly` for a group row, `access_requirements` for a person's group-sourced entry). The frontend
words both as the Source column's phrase (`utils/accessSource`: Direct, Group, By policy or a combination).

```mermaid
flowchart LR
    B["reach before"] --> C["the change"] --> A["reach after"]
    A --> W{"Roles gained?"}
    B --> W
    W -->|no| OK["Saved"]
    W -->|yes| R{"Actor may grant<br/>each of them?"}
    R -->|yes| OK
    R -->|no| X["403, nothing changed"]
```

- **A module reconciles after its own changes.** Call `sync_organization` or `sync_project` before committing, passing
  whether a personal access token made the request: a token's change is refused when it would alter access. `preview`
  runs a change in a rolled-back savepoint and returns what it would do. Core reconciles on project creation, import and
  move, on every module and sub-component switch, and hourly.
- **Locks.** A defined group cannot be deleted or have its roles changed; a required organisation group cannot lose a
  required role. Members of a defined group stay the project's.
- **Withdrawal** keeps a role granted before the requirement, keeps a defined group and its members, and never leaves a
  project without a project manager.
- **Project groups hold module and custom roles** (`project_group_module_roles`, `project_group_custom_role_grants`),
  resolved by `services/rbac.py`. To list the holders of a project-scoped module role (a notification's recipients), use
  `rbac.module_role_holder_ids`, which includes both kinds of group; reading `UserModuleRole` alone misses them.
- **Bundles and template copies** carry a defined group with its requirement and its own roles, never a granted one.

### 4l19. Configuration audit and the organisation audit log

A configuration change writes one audit event whose `detail` holds the values before and after
(`services.audit.change_detail(before, after, **context)`), so what a control required at a past time can be read from
the trail alone.

- **Organisation audit log** (`services/org_audit_log.py`, `GET /api/v1/orgs/{id}/audit-log`, permission
  `view_org_audit_log`): every event of the organisation with no project, plus every event written with
  `log_event(..., organization_control=True)`. Core names no module.
- **A module marks an organisation control that names a project** with `organization_control=True`: an exemption, a
  project's choice, a hidden or restored default, access a requirement gives. Pass `organization_id` too.
- **A value only the organisation may read** goes under `detail[ORGANIZATION_ONLY_KEY]`; project-level readers strip it
  (`services.audit.project_detail`).
- **Never personal data in `detail`** beyond opaque ids. A `ProfileContributor` whose bundle rows carry an address
  registers `audit_rows` for the deletion event.

### 4l20. Kinds of policy a project defines for itself

An organisation can decide, per kind of policy, whether its projects define their own. Core owns the question
(`services/project_definitions.py`); a module answers it through `GovernanceSeam.PROJECT_DEFINITION` and names its kinds.
Traceability & Governance is the one answerer (`modules/traceability/definition_control.py`).

```mermaid
flowchart TD
    R["Resolver of a kind<br/>(lifecycle, approval, rules, workflows ...)"] --> E["project_definitions.effective_chain(db, project, kind)"]
    E --> S["Seam: DefinitionPolicy<br/>restricted, excluded"]
    S --> C["Organisation control:<br/>setting + exemptions"]
    E --> W["project_definition_withheld<br/>(a parent's mark)"]
    E --> O["Owners whose rows take effect"]
```

| Member | Role |
|---|---|
| `ProjectDefinitionKind(key, label, share_permission, owned, item_label, inheritable)` | One kind; `owned(db, project_ids)` returns `{project: item keys}` of the rows a project holds, in a fixed number of reads |
| `ModuleDefinition.definition_kinds` | A module's kinds (core registers lifecycle settings and stage workflows) |
| `DefinitionPolicy(restricted, excluded)` | What the seam returns for one project: the kinds it may not define, with whether it inherits, and which members of its chain may not |
| `effective_chain` | The projects whose own rows take effect, nearest first |
| `require_may_define` | A write path of a project's own policy calls it first (409); removing a row is never refused |

- **A new kind** registers a `ProjectDefinitionKind`, reads its project rows only along `effective_chain`, calls
  `require_may_define` in every write path of the project's own rows (API, MCP, import) and decides whether its screen
  lists a refused project's kept rows as not in effect.
- **The general rule.** The control holds one rule for every kind (`definition_control.GENERAL_KIND`, `*`) and a row only for a kind set on purpose, which replaces it. A new kind therefore follows the organisation's general rule with no change here. The general rule decides kinds of both halves of the module, so changing it needs the right to manage governance and the right to manage traceability.
- **Rows are kept.** Nothing deletes a refused project's rows. A refused project inherits a parent's rows only where the
  organisation's setting or exemption says so (`inherit`) and the parent has not withheld them
  (`project_definition_withheld`, on by default).
- **The hold.** `ModuleHold.source_label` lets a hold name its sources; the control keeps the part of each refused kind on.
- **Bundles.** The project bundle carries each project's withheld kinds (`definition_withheld`), copied to a project
  made from a template; the organisation bundle carries the general rule, each kind's own row and the exemptions by project reference.

### 4l21. Governance profiles a project owns

A governance profile (§4l17) is owned by the organisation or by a project (`governance_profiles.project_id`). A project's
profile has the modes, targets, exemptions, choices and policy kinds of an organisation's, reaches only its owner and the
projects nested in it, and is subject to the organisation's control over what projects define (§4l20), where it is the kind
`governance_profile`.

```mermaid
flowchart LR
    O["Organisation profile<br/>(project_id null)"] --> RES["profile_resolution"]
    PP["Project profile<br/>(project_id = owner)"] --> RES
    RES --> A["applicable_profiles(project):<br/>Enforced, Default, Opt-in;<br/>organisation first, then outermost owner"]
    CTRL["definition_control:<br/>owners that may not define profiles"] --> RES
    A --> POL["Every policy kind's resolver"]
    A --> H["Module hold"]
    A --> RG["Required groups reach"]
```

| Member | Role |
|---|---|
| `GovernanceProfile.project_id` | The owner; null for the organisation. Names are unique per owner (partial unique indexes) |
| `profile_resolution.outcome_for(..., blocked)` | A project's profile reaches a project only when its owner is that project or an ancestor and not in `blocked` |
| `profile_resolution.blocked_owners_of`, `blocked_owners_by_project` | The owners that may not define profiles, for one project or the organisation, from `project_definitions.excluded_owners` and `definition_control.blocked_profile_owners` |
| `ProjectDefinitionKind.inheritable` | `False` for a kind that reaches children by its own targets: neither `inherit` nor a parent's sharing applies |
| `profile_access.profile_manager` | The guard of the organisation-prefixed profile routes: the owning project's permission for a project's profile, the organisation's otherwise |
| `profile_access.require_may_write`, `authority`, `announce` | The kind check, the right-to-grant check (`grant_authority(always=True)` for a project's profile) and the notice every profile write makes |
| `profiles.notify_reached` | Notifies the project managers of the other projects reached (`governance_profile_changed`) |
| `GET/POST /projects/{id}/modules/traceability/own-profiles` | A project lists and creates its profiles; every other action uses `/orgs/{org}/modules/traceability/profiles/{id}/...` |

- **Reach.** `all_projects` of a project's profile is the owner and every project nested in it; selected targets and
  exemptions must lie in that subtree. A moved project stops, or begins, being reached with no write.
- **Order and naming.** Within a tier the organisation's profiles come first, then projects' with the outermost owner
  first, then by name; `AppliedProfile.name` and every named source read `Name (Project)` for a project's profile.
- **Refusal.** While an organisation does not let the owner define profiles, a write to its profile, or of a kind it may not
  define in it, is a 409; its profiles are kept and never apply; deleting is allowed.
- **Required groups.** Not carried by a project bundle. Adding one needs the right to grant its roles in every project reached;
  a profile that reaches projects created later needs it organisation-wide.
- **Bundles.** A project's own profiles are the project bundle's `governance_own_profiles` (copied to a project made from a
  template); the organisation bundle's profile list, its targets and exemptions and every project's hidden defaults name
  organisation profiles only.

### 4l22. Policy files

A governance policy file is the one portable form of an organisation's profiles, or of a project's own profiles and own policy
(`modules/traceability/policy_file.py`, routes in `policy_file_router.py`). It is JSON because a policy is a tree.

```mermaid
flowchart LR
    X["export<br/>GET policy-files/export"] --> FILE["{ format, version, source,<br/>profiles[], own_policies }"]
    FILE --> PV["preview<br/>POST policy-files/preview"]
    PV --> PLAN["plan + digest"]
    PLAN --> AP["apply<br/>POST policy-files/apply<br/>(preview_digest)"]
    PV -.->|savepoint rolled back| DB[(profiles and rows)]
    AP -->|savepoint kept| DB
```

| Member | Role |
|---|---|
| `policy_file.export_file` | The file: each profile's name, description, mode, target kind, targets and exemptions by project code, and every contributor's rows by `module:kind` key; a project's file adds `own_policies` |
| `policy_file.run(..., apply)` | One function for preview and apply: writes through the screens' functions in a savepoint, diffs `export_rows` before and after, returns the `Plan` with its `digest` |
| `ProfileContributor.row_key` | The identity of a row within a profile, so a changed row is told from a new one |
| `ProfileContributor.definition_kind` | The organisation's control of what a project defines, checked before a project's profile or own policy takes the kind |
| `ProfileContributor.org_permission`, `project_permission` | The right a kind needs beside the right to manage the profile; a kind the importer lacks is skipped |
| `ProfileContributor.export_project`, `import_project` | A project's own rows of the kind, in the profile row shape |
| `policy_file_schemas.PolicyFile` | The file as untrusted input: format name, version, list and size limits |

- **States.** Each profile, field, target, exemption and row is `create`, `change`, `unchanged`, `refused` or `skipped`
  (a target or exemption may also be `unmatched`); a changed row carries its values before and after.
- **Never applied.** On a profile that is Enforced before the import: a changed existing row, a mode change, an exemption.
  For every profile: a narrower reach (`all_projects` to `selected_projects`) and anything that removes. A row the file lacks
  is untouched and targets only grow.
- **Matching.** A file profile goes to the owner's profile of the same name, a profile the person names, or a new one. A
  project is matched by its code in the organisation (inside the project and its nested projects for a project's import); an
  unmatched project is listed and left out, so a file never widens a profile. The source project's code in a project's file
  stands for the destination project.
- **Rights.** The route needs `manage_org_governance` or `manage_project_governance`. Per kind: the kind's own permission
  (rules and matrices: the traceability right), the part being switched on, and for a project the organisation's control of
  what it defines. Required groups are skipped for a project's profile. The right-to-grant check wraps the run and access is
  reconciled after an apply. A token may export and preview, never apply.
- **Audit.** `policy_imported` per profile changed (row keys, no values), `own_policy_imported`, and one `imported` and one
  `exported` event with counts under entity `governance_policy_file`.
- **A new kind** joins by registering a `ProfileContributor` with `row_key`; a test in `test_governance_policy_files.py` fails for a contributor without one
  and the file engine names no kind.
- **Tables and kinds.** `ProfileContributor.tables` names the tables a contributor writes and `describe_row` words one row for the
  summary. A table with a `profile_id` key that no contributor claims and no `ModuleDefinition.profile_tables_not_in_file` reason
  covers fails `test_governance_policy_file_coverage.py`, which also round-trips every column of every profile table.
- **Narrowing the export.** The routes take a repeatable `kind` and, for a project, `scope=own|in_effect`. `in_effect` writes every
  row in effect for the project (organisation, ancestor, own profiles and the project's own policy) with each profile's
  `owner_project_code`; a hidden organisation row is still written whole. Each list's Export row
  (`frontend/src/modules/traceability/policyExport.ts`) is one `ActionMenuItem` over this route; a profile tab sends its profile
  alone, a project list sends `in_effect`.
- **Summary.** Report `t4` (`policy_summary.py`, `policy_wording.py`) is built from `export_file`, so it never differs from the
  file: sections Policy, Profiles and Exemptions, formal wording per kind, CSV through `csv_safe`. It is offered in the Reports
  dialog and by an "Export policy summary…" row on both Profiles lists, with the same rights as the file.

### 4l23. Setup files

A module's **setup file** is its configuration as one versioned JSON file made of named sections, exported and imported at the
organisation and the project level with a preview (`services/setup_files.py`, routes in `routers/setup_files.py`). It carries
no records (exceptions and other records stay in the bundles) and no secrets. A module opts in with
`ModuleDefinition.setup_file = SetupFileDefinition(...)` (`modules/seams.py`); core imports nothing from the module.

```mermaid
flowchart LR
    X["export<br/>GET setup-files/export"] --> FILE["{ format, version, module, source,<br/>sections{ key: data } }"]
    FILE --> PV["preview<br/>POST setup-files/preview"]
    PV --> PLAN["per section: rows by state + digest"]
    PLAN --> AP["apply<br/>POST setup-files/apply<br/>(preview_digest)"]
    PV -.->|savepoints rolled back| DB[(configuration)]
    AP -->|savepoints kept| DB
```

| Member | Role |
|---|---|
| `SetupFileDefinition` | The module's file: the permission atoms that export and import it at each level, its own `sections` in write order, and the `core_sections` it also carries |
| `SetupSection` | One part: `export(scope)` (portable keys), `apply(scope, data)` (writes through the screens' functions, honours `scope.replace`), `bundle_keys`, `org_permission`/`project_permission`, `allowed`, `sub_component`, `works_when_module_off` |
| `services.setup_files.run` | One function for preview and apply: per section, checks the right and that the part is on, writes inside a savepoint and classifies each row |
| `rows_section` / `diff_rows` | A section of keyed rows needs only a reader, a writer, an optional remover and a row key |
| `services.setup_sections_core` | Sections core registers (`requirement_types`, `lifecycle`, `stage_workflows`) and `vocabulary_section` for any `TypeVocabulary` |
| `services.setup_module_switches` | The switches section of a module (module and sub-component state, both levels) over `services.module_switches` |
| `routers.setup_files.routers_for` | The organisation and project routers a module includes in its own routers (so its MCP tools can name them) |

- **File keys.** A section is `<module key>:<key>` or `core:<key>`. A row names projects by code, profiles and types by name and
  people by email address (a health check runner), never by id.
- **Merge and replace.** Merge writes what the file names and keeps the rest. Replace also removes, from each imported section,
  what the file lacks, through the section's own remover; a row the screens would refuse to remove (a type in use, a held
  switch, an Enforced profile, a workflow a stage follows) is listed as refused and kept. Single-value settings (health,
  cross-project, group authority, switches) are never reset by replace.
- **States.** Each section is `update`, `unchanged`, `skipped` (a right the importer lacks, the module or part not switched
  on), `refused` (the section raised; its writes are rolled back, the others are kept) or `left_out` (the person unticked it).
  Each row is `create`, `change`, `unchanged`, `remove`, `keep`, `refused` or `skipped`.
- **Switches.** The module's own switches section works while the module is off (it is what switches it on) and may switch the
  module and its parts on or off within the organisation's entitlement and floor, with holds and requirements enforced by the
  same functions as the settings screens (`services.module_switches`). Only a value that differs is written.
- **Rights.** The route needs the definition's permission; each section also needs its own (`allowed`, `org_permission`,
  `project_permission`) and its part switched on. A token may export and preview, never apply. A section the importer may not
  change is left out of an export and named in `omitted`.
- **Policy.** The Traceability section `policy` is the policy file (§4l22) as one section, with its own plan as `detail` and its
  per-profile choices in `options["traceability:policy"]`.
- **Coverage.** `backend/tests/test_governance_setup_files.py` fails when a key in a module's `template_configuration_keys` is
  named by no section's `bundle_keys`.
- **Audit.** One `exported` and one `imported` event (`setup_file`) with section keys, states and counts, never values; each
  write is audited by the function it calls.

### 4l24. Readable project configuration

A project's effective settings are one read, `GET /projects/{id}/configuration?sections=a,b` (`routers/project_configuration.py`,
`services/project_configuration.py`), also the MCP tool `get_project_configuration`. It answers with the values of each
requested section, the sections withheld from the caller (with the reason) and the list of every section of the project.

```mermaid
flowchart LR
    R["GET /projects/id/configuration"] --> G["project gate (a role or the right to manage settings)"]
    G --> E["available_sections"]
    E --> C["core sections (routers/project_configuration_sections.py)"]
    E --> M["module sections (ModuleDefinition.configuration_sections)"]
    C --> A{"caller holds the section's access?"}
    M --> A
    A -->|"yes"| V["values"]
    A -->|"no"| W["withheld + reason"]
```

- **A section** is a `ConfigurationSection` (`modules/seams.py`): `key`, `name`, `description`, `access` (`view`, `view_or_manage`
  or `manage`, the permission of the existing read it repeats), `read(scope)` and an optional `sub_component`. A module's is
  addressed `<module key>.<key>` and appears only while the module and its sub-component are in effect.
- **Declaring.** A module sets `ModuleDefinition.configuration_sections`, or `no_configuration` with a reason;
  `backend/tests/test_project_configuration.py` fails for a module with neither or both. Core never names a module's table.
- **Values.** Effective ones: inheritance resolved, hidden organisation defaults left out, read through the function behind the
  matching screen route. A section lists named fields (a typed list carries name, enabled, source and order only; a link
  template is integration configuration) and never a settings row, a secret or a credential.
- **Permission.** The route admits a project role or the right to manage settings; each section then applies its own access, and
  a test compares every core section with the route it repeats for a caller with no project role.
- **Read only.** Changing a setting stays with the screens.

### 4l25. Record ratings shown by another module

A report or screen in one module can show the score or rating a second module gives its records, without importing that module. The owning module sets `ModuleDefinition.record_ratings[artefact_type] = provider`, a `RecordRatingProvider(db, project, record_ids) -> {record id: text}`; a reader calls `services.record_ratings.rating_texts(db, project, type, ids)`.

- **Degrades to nothing.** A type with no provider, a module that is off, or a record with no rating yields no entry; the reader adds a column only when at least one record has a rating, so the report never prints a zero for "not scored".
- **Visibility is the caller's.** The caller names only records the viewer may already open; the provider adds no visibility rule and reads in bulk (one scoring pass for all ids).
- **First use.** Context & Strategy rates a Pain Point as `Band (score)` under the project's default scoring model with the weighted-average roll-up (`context_strategy/record_ratings.py`); Workflow Capture's Current vs proposed report shows it in the pain-point matrix.

### 4l26. Module file ownership, seed hooks and read-only routes

A file whose subject is one module lives in that module's directories, so the module can be read, tested, moved or removed with its directory. `scripts/check_module_ownership.py` (pre-commit, CI `docs` job, `backend/tests/test_check_module_ownership.py`) fails a tracked file outside the module locations that is dominated by one module, and writes the generated inventory [module-file-ownership.md](module-file-ownership.md).

```mermaid
flowchart LR
    F[Tracked file outside a module's directories] --> S{Scored by imports, module addresses and file name}
    S -->|"one module at least 5 times any other"| M{Has a module-ownership-ok line?}
    S -->|"several modules, or none"| C[Core: stays where it is]
    M -->|no| X[Fails: move it into the module]
    M -->|yes| K[Core fixture file: listed in the inventory]
```

| Kind of file | Where it lives | Registration |
| --- | --- | --- |
| Backend test | `backend/app/modules/<key>/tests/` | none; `backend/conftest.py` supplies the fixtures |
| Playwright specification | `tests/playwright/tests/modules/<key>/` | picked up by the project glob and `scripts/check_playwright_shards.py` |
| Seed data | `backend/app/modules/<key>/seed_demo.py` and `seed_e2e.py` | `ModuleDefinition.seed_hooks` (or `no_seed` with a reason) |
| A mutating route that only reads | the module | `ModuleDefinition.read_only_routes` |
| A fixture file that uses one module as an example | stays core | `module-ownership-ok: <reason>` line in the file |

**Seed hooks.** The seed scripts (`scripts/seed_demo_data.py`, `scripts/seed_e2e_dataset.py`, `scripts/seed_repo_demo.py`) create the organisations, people, projects and requirements, then call `app.seeding.context.run_phase(ctx, target, phase)`, which imports and calls each module's `SeedHook` for that target and phase in ascending `order`. A hook is `function(ctx: SeedContext) -> None`; the context holds the records earlier steps created by name (`ctx.drone`, `ctx.h_pm`) and a hook publishes what a later one needs (`ctx.risk_single_controller = ...`). Hooks are imported only when a phase runs, so the application never loads seed code. A module adding sample data adds a function and a `SeedHook`; no seed script changes.

| Phase | Runs |
| --- | --- |
| `prepare` | before a project is created: switch a module on for the organisation |
| `records` | each module's own records |
| `links` | links between records of several modules |
| `template_projects` | module settings on the template projects, before a project is created from one |
| `template_children` | module settings on a project created from a template |
| `decorations` | tags, external references and placements on module records |
| `late_records` | records of a module switched on only after the projects and templates exist |
| `finish` | records that must be created last |
| `summary` | the lines the script prints about each module |

Targets are `demo`, `e2e` and `repo_demo`. The HTTP helpers the script and several modules share are in `app/seeding/demo_api.py` and `app/seeding/e2e_api.py`; every call goes through the one client `app.seeding.http.web`, which a test points at the application's test client (`tests/seed_routing.route_seed_httpx`). `scripts/seed_template_projects.py` builds each example template's module starter records through `app.seeding.context.module_seed(<key>)`, which loads a module's seed helpers by key.

**Read-only routes.** A template project refuses mutating methods on modules' routes (`services/template_guard.py`). A route that uses `POST` only to read (a score preview) is declared in `ModuleDefinition.read_only_routes` as `(method, path template)`, and `backend/tests/test_template_read_only.py` fails for a declared route that does not exist.

### 4l13. External references on every record

A record can point to the same work in an outside tool (a Jira epic, a ServiceNow ticket, a customer's register), and be found from either side. One core table, `external_references`, serves every registered artefact type, keyed by the type string like tags and placements, so a module adds a type with no per-module code. A module declares nothing for it; the only optional hook is a sub-component keyed `external_references` (`services.external_references.EXTERNAL_REFERENCES_SUBCOMPONENT_KEY`), which lets an administrator switch the feature off for that module's types (the endpoints then answer 404 and stored references are kept; Product Feedback declares it).

```mermaid
flowchart LR
    R["record (any type)"] -->|"artefact_type + artefact_id"| X["external_references"]
    X -->|"org_system_id (organisation-owned record)"| O["external_system_definitions"]
    X -->|"project_system_id (project record)"| P["project_external_systems"]
    P -->|"org_type_id"| O
    O -->|"url_template with {key}"| L["link"]
    X -->|"url, else template + key"| L
```

- **Systems are one list for every type.** The organisation's `external_system_definitions` (name, order, active flag, optional `url_template`); a project's `project_external_systems` overrides, adds, and hides entries (a `ProjectDefinitionSuppression` tombstone), exactly as every `TypeVocabulary`, with the nested-project fallback (a child with no configuration of its own shows its nearest ancestor's list). `TypeVocabulary(extra_columns=("url_template",))` carries the template through effective lists, inherited copies and bundles; an override of null follows the organisation's template. Seeded for a new organisation by `run_on_org_created_hooks` (generic, not a module hook).
- **The reference.** `artefact_type`, `artefact_id` (no foreign key; the owner calls `forget_record_references` when it deletes a record for good, and the owning project and organisation cascade), the system (organisation entry for an organisation-owned record, the project's row for a project record, a CHECK ties the tier to the owner), `key`, optional `url`, `note` and `role` (`origin` or `delivery`). At most 50 per record; a key or a URL is required.
- **Links.** `url` and a template are http or https only, checked at every entry (API, bundle, record-table import) and again by `link_for`, which also URL-encodes the key into the template, so a `javascript:` or `data:` value can never become a link.
- **API.** `GET/POST/PATCH/DELETE /api/v1/projects/{id}/artefacts/{type}/{id}/external-references[/{reference}]` (read follows the record, a record the caller cannot open is a 404; changes need the authority for tagging, `services.tags.can_tag`; each writes `reference_added`, `reference_updated` or `reference_removed`, never the key or link). `/api/v1/orgs/{id}/external-systems` (read by members, written by an organisation administrator) and `/api/v1/projects/{id}/external-systems` (read by members, written with project settings authority), both from the shared `services.vocabulary_endpoints` registrars, which take the gates and the schemas of the list.
- **Bundles and templates.** The organisation bundle carries `external_systems` (the list with templates); the project bundle carries the project's own rows and hidden defaults, imported before any module imports a record and hidden afterwards. A template project copies its systems (`copy_project_systems`). Records carry their references by system name, never id (`record_references` / `restore_record_references`, with `prime_record_references` for an export's one read), beside tags and places wherever a bundle row is written or read; a system the target lacks becomes an entry of the target project's own, with a warning. The project import creates the systems before the first record is imported.
- **Surfaces (nothing per type).** Every registered type takes part with no code; `services/external_reference_surfaces.py` holds them.

```mermaid
flowchart TB
    T["external_references"] --> F["List filter: external_system, external_key<br/>(TagFilter, requirement list)"]
    T --> C["Shared column external_refs<br/>(export, import, both tiers)"]
    T --> S["Search field external_refs (opt-in)"]
    T --> RP["Report field external_refs"]
    T --> PG["Page read for a list column"]
    T --> LK["Look-up by outside key"]
    T --> B["Project bundle: external_references"]
    T --> M["MCP: get, add, update, remove, find"]
```

  - *Filter.* `external_system` (repeatable, a system's display name, case-insensitive; an organisation entry and a project's own entry of that name both match) and `external_key` (a fragment). Either alone is enough; both must hold for the same reference. `TagFilter` carries them, so every list that takes it, its export and a record-list report narrow the same rows; the requirement list has its own parameters of the same names. The condition is one SQL `EXISTS` on an alias of the table.
  - *Column.* `external_refs` is `SYSTEM:KEY; SYSTEM:KEY`, added by the record-table engine beside the placements column on both tiers, never by a provider. An import makes the record carry exactly the keys in the cell: a reference already there with the same system and key is untouched (its link, note and role stay), the others are removed or added bare, each with its audit event. A system name is read by its longest offered name, a `;` or `\` in a key is escaped with a backslash, and a changed cell needs the authority for tagging (at the organisation tier, the right to create or update the type's records).
  - *Search and reports.* The search field `external_refs` matches a key or a system's name (never a note or link) and is opt-in like the placements field; the report field of the same key is free text and groups one group per reference.
  - *Page read and look-up.* `GET /projects/{id}/external-references/{type}?id=` returns a page's references in a few statements, leaving out a record the caller cannot open; `GET /projects/{id}/records/by-external-reference?key=&system=&artefact_type=` finds the records carrying a key exactly, through the caller's visibility rules like the tag look-up, for an integration or an agent.
  - *MCP.* `get_artefact_external_references`, `find_artefacts_by_external_reference` and, in write mode, `add_`, `update_` and `remove_artefact_external_reference`; `list_requirements` takes the filter.
  - *Scale.* The perf generator writes references for every type (`ratios.references_per_record`, through `add_tags` and the requirement generator), and the statements behind a list, its export, the page read and the bundle stay flat as records gain references.
- **Product Feedback.** Its requests' references are rows of this table (`references.py` adapts a request to it; the request API shape is unchanged and gains `link`); its own tables for systems and references are gone (the data migration moves the rows and is reversible).

### 4l14. Markdown text and diagrams

A long text field can be written in Markdown, including Mermaid diagrams. One reader and one view are shared, so a field adopts it with a prop, not new code.

```mermaid
flowchart LR
    S["stored value: Markdown source"] --> V["MarkdownView (screen)"]
    S --> T["services.markdown_text (server)"]
    V -->|"fenced mermaid block"| D["MermaidDiagram (lazy)"]
    D --> R["utils/mermaidRender"]
    T --> L["limits: size, depth, diagrams"]
    T --> P["plain text: lists, search, notifications"]
```

- **The stored value is the author's Markdown source**, never rewritten and never HTML. The screen reads it with markdown-it (`utils/markdownIt.ts`: raw HTML off, links limited to https, http and mailto, a single line break kept, nesting capped) and builds React elements (`MarkdownView`); nothing is inserted as markup.
- **Editing.** `TextAreaField` takes `markdown` and renders `MarkdownEditor`: Write (the source, a formatting toolbar from `ToolbarButton`, growing with the text) and Preview (the same view readers see). The toolbar's edits are pure functions in `utils/markdownEdit.ts`.
- **Diagrams.** A fenced block whose info string starts with `mermaid` is drawn by `MermaidDiagram`: the library loads on first use only (`scripts/check_mermaid_lazy.py` fails the build if it joins the start-up files), runs in strict mode with SVG text labels, and the result is shown as an `<img>` of a data URI so a diagram can never run script. The DejaVu Sans font is registered on the page (so Mermaid measures with it) and embedded in the drawing (an image cannot use page fonts). The drawing carries a text alternative (the diagram type) and the source in an expandable block; a diagram that fails shows its source and the reason.
- **One contract with the server.** `frontend/src/utils/mermaidRenderConfig.json` holds the engine version (equal to the exact `mermaid` pin; a story checks it), the font and the limits (source size, edges, drawn elements, time). `services/markdown_text.py` applies the same source limit and `backend/tests/test_markdown_text.py` fails if they differ, so the screen and the server refuse the same diagrams.
- **Server.** `services.markdown_text`: `validate_markdown` / `markdown_limit(max_chars)` (a pydantic validator: size, control characters, depth below the reader's own cut-off, at most 20 diagrams of at most 20,000 characters), `plain_text` (for list cells, search snippets and notifications, which never show raw Markdown; diagrams as nothing, a label or their source) and `mermaid_sources` (for the report renderer).

- **Every long-text column is declared.** A module lists the long free-text columns of its tables on `ModuleDefinition.markdown_fields` (`markdown_columns(Model, "a", "b", limit=...)`) or names them in `plain_text_fields` with a reason; core tables are in `services/long_text_core.py`. `backend/tests/test_long_text_inventory.py` fails for a `Text` column (or a string of 1,000 characters or more) that is neither, for a `SearchField` over a Markdown column without `markdown=True`. `backend/scripts/generate_long_text_inventory.py` prints the table of decisions on demand. A new table therefore cannot add a long-text column that is silently plain.
- **The declaration is the write limit.** `services.markdown_fields` installs a session `before_flush` hook: a new or changed declared attribute is checked with `validate_markdown` (size, control characters, depth, diagrams) and refused with a 422, so an endpoint, a file import, a bundle import and an MCP tool store what each other would. Only a changed attribute is checked, so an older, longer value is refused only when that field is edited.
- **Plain text for one line.** A cell, card or subtitle shows `markdownPlainText` (`utils/markdownPlain`), a notification body and a search snippet `plain_text`, and the record-list report's screen, PDF and Word cell of a `RecordColumn(markdown=True)` its plain text; the CSV keeps the source, since it is the import file.
- **Equations.** A `MarkdownField(math=True)` field (the requirement's description, reasoning and clarification and a change request's proposed copies) is read with an extra markdown-it rule (`utils/markdownMath`: `\( x \)` inline, `$$ x $$` display, the delimiters `splitMath` and the report engine use; an opener with no closer stays text) and drawn by `MathEquation` (KaTeX, loaded on first use). Such a field has every view: Visual draws each equation as an indivisible node (stored as the raw delimited TeX, so nothing inside it is escaped), Write edits the source and Preview draws the result.
- **Comments and notes.** A comment, a review or decision note, a justification or a reason is Markdown with the lower note limit and the Write and Preview editor (`markdown="simple"`). A version's one-line change note stays plain text.
- **Pictures.** A picture in a record's text is `![alt](attachment:<file id> "caption")`, an attachment of the same record and never an outside address (so opening a record requests nothing from another site, and the file's own access rules and confidential mark still decide who sees it). A field accepts pictures when its declaration carries `images=MarkdownImages(artefact_type, Model.record_id_column)` (or `resolve=`, a function from the row to the record id, for a row that reaches the record through another: a change request's proposed text is the requirement's own); the type must have a `RecordAttachmentProvider`, and a comment or configuration field simply omits it. `services.markdown_fields` refuses a picture in a field without the declaration, more than 20 pictures, a caption over 200 characters, an address that is not a lower-case file id, and (`services.markdown_images.require_attached`) a file that is not attached to the record that holds the text; only a picture new to an edit is checked, so removing an attachment never blocks an edit of the rest. A record that does not exist yet has no attachments, so a create form has no Picture button. **Screen:** `MarkdownView` draws the picture through `MarkdownPicture` (the authenticated file endpoint, lazily, a figure with its caption when alone on a line, the alternative text when the file cannot be loaded); `DetailLayout`'s `pictures` prop (the page's attachment list and upload) gives every Markdown field in the page, the edit form included, a Picture button (`PicturePicker`: choose an attachment, or upload one that is attached and chosen at once, then optional alternative text and caption) and, in Visual, paste and drop of a picture file. **Plain text** shows the alternative text. **Reports:** `record_markdown_blocks(pictures=)` prints a picture alone on a line as an `Image` through the run's own record-attachment rules (`report_layout_eval.record_pictures`: the record's non-confidential attachments only, counted against the run's picture caps); a confidential, foreign or non-picture file prints its alternative text. The CSV keeps the source. **Bundles:** the text carries the source file id; `apply_project_data` runs inside `services.markdown_images.importing_images`, which defers the ownership check, notes every file the import creates (by name and bytes) and, once the records and their attachments exist, rewrites each reference to the new attachment of the same record (a file that did not arrive leaves the alternative text). No attachment import path needs to know about pictures. A module that writes back an earlier copy of a text (a restore) passes it through `carried_pictures`, which leaves the alternative text for a picture the record no longer holds.

### 4l3. Components on every record

Any registered artefact type can sit in the project's component/category tree through one shared table, `artefact_placements`, with no per-module code (`services/placements.py`, `routers/placements.py`). A module adds nothing except declaring a type that cannot be placed.

```mermaid
flowchart LR
    R["Record (any type)"] --> T["artefact_placements<br/>(type, id, component, category?)"]
    T --> F["List filter<br/>(TagFilter: component_id, category_id)"]
    T --> E["Shared export/import column<br/>placements"]
    T --> S["Search field, report field"]
    T --> B["Bundle: record_placements<br/>beside tags"]
```

| Piece | Where | Rule |
| --- | --- | --- |
| Table | `models/placement.py` | A plain registry-validated type string like `artefact_tags`, project-scoped, cascading with the project; unique per record, component and category. |
| Requirement | `COLUMN_PLACED_TYPES` | Keeps its own `component_id`/`category_id` (the prefix forms its code) as its primary place. Its further places are **aliases** (`requirement_aliases`, below), each with a code of its own; `pairs_for_records` gives one resolved view for every type, the primary place first and then the active aliases, and `placed_ids`, the count helpers and `reassign_category` treat an alias as a place. |
| `ModuleDefinition.not_placeable[type] = reason` | The module that owns the type | A type that exists only inside a structure of its own (the three Compliance assessment types). The API answers 422; no column, filter, search field or bundle entry is offered. |
| Organisation-owned records | | Cannot be placed: a component belongs to one project. |
| Authority | `placements.can_place` | The authority to tag the type; an approved requirement's lock does not apply. |
| List filter | `TagFilter` | `component_id` and `category_id`, repeatable, matching any, composed into the tag filter so every list, its export and the record-list report take one dependency. |
| Export and import | `services/record_tables.py` | The engine adds a shared `placements` column (prefixes, `;`-separated) to every type's table except the requirement's, and applies an import through `set_record_placements` after the type's own create or update. A module adds no column. |
| Bundles | `record_placements` / `restore_record_placements` | Carried by prefix in each bundle row beside the tags; a test fails when a file bundles tags without placements. |
| Search and reports | `placements` field | Reserved in search (opt-in); a normal text field in `field_catalogue` for every placeable type. |
| Frontend | `TagField`, `RecordTags`, `TagFilterField`, `DirectoryTable` | `ComponentField` and `ComponentFilterField` are rendered by the tag components, and `RecordTags` draws the record's places in its one chip row,, so every form, record page and list with tags has them; a list passes `placements` to `DirectoryTable` for the Components column. A page with its own component filter (the requirements list) passes `components={false}` to `TagFilterField`. |
| Scaling | | Placements are read for a page at once (`placements_for_records`, `GET .../placements/{type}`); `perf_dataset.records.add_tags` also places each batch, so generators need no extra call. |

The taxonomy endpoints keep the tree consistent: deleting a category moves its placements to the replacement, and deleting a component that records sit in is refused.

**Requirement aliases.** A requirement sits in one primary place and, optionally, further places (`models/requirement_alias.py`, `services/requirement_aliases.py`, `routers/requirement_aliases.py`). Each further place is a component and a category and gets an **alias code** (`HW-IF-017`) from that pair's prefixes, numbered from the project's one requirement counter, so a code is never reused and never collides with a primary code. An alias names the same record: one set of content, versions, approval, comments, links and attachments.

```mermaid
flowchart LR
    Q["Requirement<br/>own place + own code"] --> A["requirement_aliases<br/>pair + alias code"]
    A --> R["Any code finds the one record:<br/>by-code look-up, link finder, search, CSV import, MCP"]
    A --> M["Make independent:<br/>a new draft takes the alias code"]
    S["Setting: allowed or disabled<br/>project, ancestor project, organisation"] -. "new aliases only" .-> A
```

| Piece | Rule |
| --- | --- |
| Setting | `Organization.requirement_aliases` (default `allowed`) and `Project.requirement_aliases` (`NULL` follows the nearest ancestor project that sets one, then the organisation). Not tied to any module. Disabled stops new aliases only; existing ones keep resolving, stay listed and can be made independent one by one or in bulk. |
| Authority | Adding or retiring a place is placement, so it needs the authority to tag a requirement and ignores an approved requirement's lock. Promoting moves the primary place and follows the lock; make independent needs the editing roles. |
| Retiring | Taking a requirement out of a place retires the alias: the code is never reused and still resolves, with a notice (`alias_state` of the by-code look-up). Deleting a category with a replacement moves an alias or, when the requirement already sits in the target, retires it; a component or category still holding an alias cannot be deleted without one. |
| Promoting | Swaps the primary and alias places and their codes, so each code still matches the prefixes of the place it names and no code is lost. |
| Make independent | Creates a new requirement (a draft, owned by the person who acted) that takes the alias code and the current content; copies tags, comments (keeping their author and time, with a "Copied from" marker), attachments (a direct upload is stored again, so removing it from one requirement never removes it from the other) and links, each made through `create_link_for_artefact` so the approved-link lock and the organisation's change-request setting apply to the other end. A link refused is reported in `skipped`, never forced. The copy is joined to the original by a symmetric type without a direction ("Related to"); an organisation with none is asked to choose. Each copied link carries a `note` ("Copied from SW-PERF-001") shown in the Links panel. |
| Surfaces | Create form (`RequirementAliasField`, `additional_places`), record page (`RequirementPlaces`), list filter and search (match an alias place or code), CSV export and import (`additional_places` by prefix, `alias_codes`; a row named by an alias code updates the one record), project and organisation bundles and templates (aliases and the setting), the Requirements report (a requirement is listed under each place with that place's code and a "Same as" reference; `primary_places_only` lists it once), the `alias_codes` report field, the MCP tools, the scaling probe and the dataset generator (`aliases_per_requirement`). |

### 4l8. Record comments and pinned threads

Every record type's comments (Requirements, Change Requests and Actions included) live in one set of core tables, `record_comments`, `record_comment_files`, `record_comment_reactions` and `record_comment_pins`, keyed by the registered artefact type and the record id, as tags and placements are; a module never declares a comment table of its own (`backend/tests/test_one_comment_system.py` fails for one). A module gives its records comments, and optionally pinned threads on a drawing, in one of two ways: declare `ModuleDefinition.record_comments[type] = RecordCommentProvider(anchor_kinds, validate_anchor)` and take the generic `/projects/{id}/artefacts/{type}/{id}/comments` routes with no route code, or keep its own routes with the shared `AttachmentKit` (`services.module_attachments`: `add_comment`, `list_comments`, `edit_comment`, `delete_comment`, `react_to_comment`, `attach_to_comment`, `remove_comment_attachment`; the delete rule is the kit's `moderator`, `manage` on the type by default), which stores the same rows and keeps a per-type response shape (`*CommentOut` with the record's own id field). A comment with no `pin_id` is an ordinary comment on the record; comments sharing a `pin_id` are one pinned thread, and resolving belongs to the pin.

```mermaid
flowchart LR
    P["RecordCommentProvider<br/>anchor kinds, validate_anchor"] --> S["services.record_comments<br/>rules, audit"]
    S --> R["/projects/id/artefacts/type/id/comments<br/>comment-pins, anchored-comments"]
    R --> H["useRecordComments"]
    H --> L["useCanvasComments + GraphCanvas pins"]
    H --> C["RecordCommentsCards"]
```

- **Read and write rule.** Reading and commenting follow the record's own visibility (`ArtefactResolver`, so a hidden record answers 404 and a module that is off answers 404) and the project view right; a provider cannot loosen it. Editing and attaching a file are the author only; deleting a comment (with its files) is the author or a person with `manage` on the type, and moving another person's pin needs `manage`. A comment is Markdown (up to 20,000 characters) and takes files: a comment file is read under the same rule as the record (`routers/files.py` authorises it through `RecordCommentFile`), and one on an organisation-owned record is an organisation resource. Every change is audited by id and count, never text, and comment text is searchable only when a person asks (`SearchComments` over the shared table with a `where` on the type).
- **Reactions and notification hook.** A comment carries a heart per person (`reaction_count`, `reacted_by_me`; one row per person and comment in `record_comment_reactions`). A kit-based type adds `PUT`/`DELETE .../comments/{id}/reaction` with one call to `services.comment_reaction_routes.add_reaction_routes` (the type's own view gate and record lookup); the generic path serves them itself. A frontend record API sends the request through `api/commentReaction.setCommentReaction(url, reacted)`, where `reacted` is whether the viewer had already reacted (`PUT` adds, `DELETE` removes), and never chooses the direction itself. A comment's notice and the subscription a first comment gives its author are the shared sender's (`services.record_notices`, §4l28), so no kit has a notification hook. Reactions are not carried in a bundle (a derived social signal tied to accounts, not record content).
- **Anchors.** A pin is anchored to a record key (`node`, `edge`: for the architecture diagram an element id placed on it and a connection id), never a canvas id, validated by `validate_anchor`. A pin keeps its last position, so one whose anchor leaves the drawing stays where it was and is flagged.
- **What the module still does.** Opt each type in; if its list endpoint is probed, serve `GET`/`POST <kind>/{id}/comments` under its own path (the architecture module's `comments.add_comment_routes` does); call `record_comments.forget_record_comments` where a record is hard-deleted (project and organisation deletion cascade on their own); carry `comments` and `comment_pins` in its bundle rows with `services.bundle_comments` (`export_comments`, `import_comments`) and remove them in its template reset (`strip_comments`); add the shared comment table to the type's `SearchComments`; and generate threads in its perf generator. A type whose search provider has comments must be commentable; `backend/tests/test_search.py` fails otherwise.
- **Notifications.** A new comment on any record tells the record's owners and subscribers (§4l28, §4l29); unread markers, mentions and a live channel are not built.

### 4l9. Baselines: records in a snapshot

A baseline (`baselines`, `baseline_items`) holds more than requirements. `Baseline.kind` is `stage` (written when a stage enters a locked status; names the stage and, for a component's own track, the component) or `manual` (taken on request, names no stage, approves and locks nothing). A `BaselineItem` has an `item_type`: `requirement` keeps its requirement and version columns, and any other type is a module's registered artefact type carrying a JSON `snapshot`. A module opts a type in with `ModuleDefinition.baseline_snapshots[type] = BaselineSnapshotProvider(snapshot, ids, permission)`; it writes no table, route or core code. `snapshot` builds each record's content; `ids` returns the same records as ids only, which is all a baseline check, its preview and Governance Health read, so checks never pay for content and only the records they covered are stored.

```mermaid
flowchart LR
    ST["Stage enters a locked status"] --> B["services.baseline"]
    MN["POST projects/id/baselines"] --> B
    B --> RQ["Requirements: version rows"]
    B --> P["BaselineSnapshotProvider.snapshot<br/>per enabled module type"]
    RQ --> I["baseline_items"]
    P --> I
    I --> E["Project bundle<br/>module_items: snapshot only"]
```

- **When a provider runs.** For every baseline of a project where its module is on (`is_module_enabled_for_project`), inside the caller's transaction, so a failure stores no baseline. It receives a `BaselineSnapshotContext` (`kind`, `stage_id`, `component_id`, `actor_id`); a type whose records do not belong to a component returns nothing when `component_id` is set, so the project-wide baseline is the only one that holds them.
- **Manual baselines.** `POST /projects/{id}/baselines` takes a `label` and optionally `item_types`; the default is every type the person may snapshot (`services.baseline.manual_baseline_types`): `requirement` for someone who manages the project, and each module type whose `permission` atom they hold (a server administrator gets no extra). `GET` lists baselines with per-type counts only; the content is read through the owning module's own routes, because its visibility is that module's rule.
- **What a snapshot may hold.** A self-contained JSON copy, so the baseline survives the record changing or being deleted. A provider reads through its module's visibility rules and never stores a Restricted-classified or personal-data value, since the snapshot travels in the project bundle and outlives the record.
- **Bundle.** The project bundle carries `kind` and, per baseline, `module_items` (`item_type` and `snapshot`). `item_id` is not exported and is NULL after an import, because the live record has another id there; an item of a type the importing installation does not register is skipped with a warning. Baselines are excluded from templates as before.
- **Reference provider.** The Architecture module registers four (`modules/architecture/baseline_snapshot.py`): each record's project bundle entry, scrubbed of comments, creators and owners, with a reference to another owner's element written only when the project can read it. It reads and compares them through its own routes (`baseline_routes.py`, `baseline_compare.py`).
- **Constraints.** `ck_baselines_kind_stage` (a `stage` baseline has a stage; a `manual` one has neither stage nor component), `ck_baseline_items_shape` (requirement columns for `requirement`, a snapshot for anything else) and one item per `(baseline, type, record)`.

### 4l10. The shared graph canvas

A module that draws nodes and connections (a diagram, a workflow, a term graph) uses `frontend/src/components/GraphCanvas.tsx`, never `@xyflow/react`: only `GraphCanvasView.tsx` may import the library (`scripts/check_graph_canvas_imports.py`), so the library is lazy-loaded, labels are always text, and every consumer shares one accessibility and theming rule set. The Architecture module's block and state machine editors are the reference consumers.

- **What it provides, generically.** Selectable nodes and lines, eight attach points per box, bend points, line shapes (Straight, Curved, Spline), line hops, self loops, multi-line labels, containers (`container` / `parentId`: a pool holds lanes, a composite state holds states; the title on the top or left with an optional rule), per-node `movable`, `resizable` and `connectable` (no attach points), line dash patterns, end decorations and exact end points (`sourceAt` / `targetAt`), marker nodes, node badges, leaders, comment pins and a comment mode, snap to grid, page-level Delete and Undo/Redo keys, and a list view that is the accessible and failed-load fallback.
- **The consumer owns the data.** Positions, sizes and routes come in as props and go out as events on release. A rule the browser and the server must both apply (line anchors, hops, line paths, box fit, label measure) is written twice, once in `components/graph*.ts` and once in the module's Python, and pinned by one shared JSON cases file that the Python test regenerates (`UPDATE_SHAPE_CASES=1`); change both together.
- **A missing capability is added to `GraphCanvas` for every consumer**, never as a module-specific branch, the same rule as the registration extension points above.

### 4l7. Activity kinds and the History Type list

The project History page filters events by **kind** (`created`, `edited`, `status`, `links`, `tags`, `access`, `comments`, `deleted`, `other`), a fixed vocabulary over the open-ended `AuditEvent.action` strings (`services/activity_kinds.py`). Core actions are classified there once; a module classifies the actions **it** writes through `ModuleDefinition.activity_action_kinds = {"superseded": "status"}`, never an edit to the core map. An action nobody classified is `other`, so a filter by kind never hides an event. A test fails for a module value that is not a kind. The **kind of an event is decided by its entity type first**: every event of a link, tag, role or group entity has that group's kind (*Links and files*, *Tags and places*, *Access*) whatever its action, so a generic link's `created` is never *Created*; the action decides only for a record's own events and for structure and settings. The filter panel offers only the four record-change kinds as **Change**; the others are reached through the **Type** list, which is two levels (`activity_kinds.entity_groups`): **Records** (a registered artefact type under its owning module, `Core` for a core type, so a new module's types appear under its own heading) and **Metadata** (`links`, `tags`, `access`, `structure`, `other`). A non-record event entity type takes its metadata group from the core map, from `ModuleDefinition.activity_metadata_types = {"project_pain_point_type": "structure"}`, or from its name (`*_link`, `*_definition`); one in none of them is listed under Other. `backend/tests/test_history_filters.py` fails for a logged `entity_type="..."` that lands in Other and for a classified action with no wording in the frontend label map. The API takes `entity_type` (repeatable) and `group` (`records:<module key>`, `records:core`, `metadata:<group>`; an unknown value is ignored). A record of a module's type is named on the page by its `artefact_summary_providers` label and linked through `TierAModuleDefinition.artefactPaths`, with no further registration. The wording of a module's own action is `TierAModuleDefinition.activityActionLabels`, registered by `modules/registry.ts`; `backend/tests/test_history_filters.py` fails for a classified action with no wording.

A **link** event also names the two records it joins (`services/activity_link_ends.py`): `ChangeEntryOut.linked_records` (source then target, each with its type label and, only when the viewer may open it, its id, label and project) and `link_type_label`. The core event types (`artefact_link`, `requirement_link`, `requirement_action_link`) are read there; a module that logs its own `*_link` event type registers a reader with `ModuleDefinition.activity_link_ends = {"decision_link": reader}` returning an `ActivityLinkEnds` from the event's `detail`, never a case in a core file. `backend/tests/test_history_link_ends.py` fails for a logged `*_link` event type with no reader. Ends are labelled by one `ArtefactResolver` lookup per record type for the returned page.

### 4m. Custom reports: report fields and traversal (Module 10 Phase 1)

A custom report layout (a tree a person authors) reads records through two core pieces, so a layout never
hand-queries a table and a module adds no report code to a core file.

```mermaid
flowchart LR
    R["root_records(type)"] --> V["ArtefactResolver<br/>(the link graph's authorisation)"]
    L["linked_records(parents, type)"] --> V
    V -->|"visible ids only"| F["load_records(type, ids, fields)<br/>one query per type"]
    V -->|"not visible"| C["counted per parent,<br/>never named or traversed"]
    P["ReportFieldProvider<br/>(your fields)"] --> F
```

- `report_fields[artefact_type] = ReportFieldProvider(from_clause, columns, fields, where, status_labels)`. Build
  it with `services.report_fields.from_search(SEARCH_PROVIDERS[type], *typed_fields)`: the joins, current-version
  filter, identity columns and status labels come from the type's search declaration, and its vetted text fields
  come across. Add typed fields with `date_field`, `enum_field`, `bool_field`, `number_field`, `instant_field`,
  `principal_field` (a user or group, shown by name) and `name_lookup_field` (a foreign key as the row's name).
- Fields are **opt-in**. A column that is not declared cannot be reached from a layout, so a Restricted or
  consent-sensitive column (an email address, a participant, a consent record) is excluded by omission. `code`,
  `title`, `status` and `tags` are reserved: the engine builds them.
- A type that cannot be reported gives a reason in `not_reportable`. `backend/tests/test_report_fields.py` fails
  for a registered type with neither, for a reserved or repeated key, and for one key with two labels.
- `load_records` does **not** authorise. It is given only ids that `root_records` or `linked_records` returned;
  both run every candidate through `ArtefactResolver`, the same rule as the link graph (project membership, module
  enabled, `view` on the type in the record's own project, nesting). A record that fails is counted per parent, never
  named, and never a stepping stone to the next hop; a type no module can display is counted apart (`unavailable`).
- Work is bounded: `MAX_ROOTS` and `MAX_LINKED` set `truncated` rather than fail, and the number of queries does not
  grow with the number of records.
- Time: an `instant` field is a past UTC `datetime`, a `date` field is a plain calendar date; neither is converted
  on the server.

### 4n. Custom reports: layouts, the tree and the evaluator (Module 10 Phase 2)

A layout is a versioned JSON tree a person authors; the evaluator turns it into the neutral report model for one
caller. A layout is configuration, not an artefact type: no `PREFIX-nnn` code, not linkable, not searched.

```mermaid
flowchart LR
    T["Layout tree<br/>(report_layout_versions.tree)"] --> V["validate_tree<br/>shape · caps · fields · aliases"]
    V -->|"refs per block"| E["evaluate_layout"]
    R["root_records / linked_records<br/>(ArtefactResolver)"] --> E
    F["load_records<br/>(report fields)"] --> E
    E --> D["ReportDocument<br/>(document family)"]
    E --> S["Sheet list<br/>(table family)"]
    E --> W["warnings · stats"]
```

- **Storage.** `report_layouts` (owner: organisation, or a project when `project_id` is set; `family` `document` or
  `table`; `current_version`) and `report_layout_versions` (immutable tree, SHA-256 `tree_hash`, comment). Saving appends a
  version through `services.report_layouts.save_version`, which refuses a save based on a stale version
  (`LayoutConflictError`) and stores nothing for an identical tree. An ORM guard refuses to update a saved version.
- **Drafts.** `report_layout_drafts` holds at most one mutable, shared working copy per layout (unique `layout_id`, removed with the
  layout): the tree only, its hash, the `base_version` it started from, a `revision` that rises with every write, and who and when.
  It may be invalid (it is checked when published, as a save is; `GET .../{id}/draft` returns the `problems`), a tree equal to the
  saved version is not kept, and only its size is bounded (`MAX_TREE_BYTES`). `PUT .../{id}/draft` `{tree, base_version, revision}`
  autosaves (409 `draft_conflict` naming who, when `revision` is stale; 409 when a new draft is based on an old version),
  `DELETE .../{id}/draft` discards (audited), and `PUT .../{id}/tree` with `from_draft` (and optionally `draft_revision`) publishes the
  draft as the next version and removes it in one transaction; a failed publish keeps the draft. The layout detail carries a
  `draft` summary (who, when, `base_version`, `revision`, never the tree), also for MCP `get_report_layout`. A project reaches only its
  own layouts' drafts. No run, list, pack, copy, duplicate or bundle reads a draft; autosaves are not audited event by event.
  The designer (`useLayoutDraft`) opens on the draft, writes the active view's tree a few seconds after editing pauses (a per-person
  `report_designer_autosave` preference; off: Save draft), numbers its writes by `revision`, and publishes with `from_draft` after
  writing what is pending. The text view, untouched, is never written back, so opening a layout cannot create a draft.
- **Tree.** `{schema_version, family, orientation?, page_size?, margins?, mirror_margins?, page_styles?, header?, footer?, variables?, nodes}`. Blocks: `heading`, `text` (restricted Markdown: paragraphs, `#` headings, bullet and numbered lists, `**bold**`, `*italic*`, `` `code` ``; see §4w),
  `table`, `grid`, `each`, `group`, `if`, `page_break`, `contents` (a table of contents, one per layout), `spacer`, `bottom`, `section`, `image`, `record_images`, `equation` (document); `sheet` (table). Unknown keys are errors. There is no
  expression language and no raw HTML block.
- **Images.** An `image` block names a library file by id (`services/report_images.py`): a project layout may use its
  own project's pictures (`file_assets.project_id`) and the organisation's shared resources, an organisation layout the
  organisation's only (`usable_by_layout`, checked at save, validate and run). Pictures are judged by their bytes, embedded
  without metadata and within byte and pixel caps; size is one rule for every renderer (`services/report_image_layout.py`);
  they travel with their layouts in the project and organisation bundles (`report_layout_images`). Size limits are
  settings (`REPORT_IMAGE_MAX_BYTES`, `REPORT_IMAGE_MAX_PIXELS`, `REPORT_IMAGE_MAX_TOTAL_BYTES`); widths and heights may be
  cm, mm or (widths) a percentage; caption numbering is `auto`, `always` or `never`. API: `/orgs/{id}/report-images`,
  `/projects/{id}/report-images` (list with the size limit, upload, delete). A picture's size and EXIF come from the general
  `GET /files/{id}/details` (same read rule as the download), shown by `FileDetailsToggle` wherever files are listed.
- **Custom tables.** A `grid` block is an author-written table (`columns`, `rows` of `cells`; `header_rows`, `borders`,
  `border_color` and the style keys `align`, `valign`, `fill`, `color`, `bold`, which cascade grid, column, row, cell). A merged
  cell carries `colspan` / `rowspan` and the covered positions are left out of their rows; `services/report_grid.py` is the one
  span check (`place_spans`, called by the tree validator and by `place_grid` for the renderers). The evaluator resolves the
  cascade and the colour words to `#rrggbb` and reads each cell's text as Markdown into paragraphs (`Grid`, `GridRow`,
  `GridCell` in `report_model`); `services/report_grid_render.py` draws it in PDF, Word, OpenDocument and HTML, taking each
  renderer's own inline-text writer so a cell's styles, links and equations are drawn by the same code as a paragraph's. Document
  layouts only. Text view `@grid` / `@col` / `@row` and `| a | b |` lines. The designer edits it in a dialog
  (`components/ReportGridField.tsx`, `ReportGridEditor.tsx`, the pure matrix in `utils/reportGrid.ts`): the schema's
  `grid_columns` field kind draws the summary and button and saves `columns`, `rows` and `header_rows` together; `grid_rows`
  draws nothing of its own.
- **Record images.** A `record_images` block (inside an `each`) prints the pictures attached to that block's record. A module
  lets its types take part with `ModuleDefinition.record_attachments[type] = RecordAttachmentProvider(link table, record
  column)` (core types: `services/record_attachments_core.py`), or gives a reason in `no_record_attachments`
  (`backend/tests/test_report_record_images.py` fails for a reportable type with neither); a type whose attachments may
  concern identifiable people gives that reason and is not offered. `services/report_record_images.py` lists a batch of
  records' files in one query, never one a person marked `FileAsset.confidential`, narrows them by the block's rules
  (`names` with `*` and `?` and no regular expressions, `types`, `max_size_mb`, `order`, `max_count`), then reads only the
  survivors and decides what is a picture from the bytes. A `{{placeholder}}` in a pattern is filled into the literal
  stretches only, so a value never becomes a wildcard. The files are reached through the record's own link table, so a
  picture prints when the caller could open it from the record's page; pictures share the library pictures' caps and are
  recorded in the run's stats as a count and a digest. `PATCH /files/{id}/confidential` (uploader, project manager, or an
  organisation admin for an organisation resource; audited) sets the mark, which changes nothing but reports.
- **Image columns (Phase 46).** A table or sheet column `{"images": {...rules}, "label"?, "from"?}` shows the pictures attached to each
  row's record. It uses the record-images rules through the one `_validate_picture_rules` and the same `candidate_files` and one-batch
  file query (a name pattern may read the row as `{{row.field}}`), plus a size (`width` with `width_unit` `percent` of the column by
  default 90, or cm or mm; `height`) and `arrange` (`stacked` or `side_by_side`). A document table's cell is a
  `report_model.ImageCell` and every renderer draws it through `report_image_layout.place_cell_pictures` (sized against the cell, shrunk
  only to the physical page limit); a sheet's cell is the file names as text. The layout root's `repeat_table_header` (default true)
  reaches `Table.repeat_header` (PDF `repeatRows`, Word `w:tblHeader`, ODT header rows, HTML `thead`). The designer draws the column's
  settings from `BlockCatalogue.image_column_fields`.
- **Which projects a layout runs for.** The layout root's `run_scope` (`any` by default; `one`; `one_and_children`; text words
  `anyprojects`, `oneproject`, `projecttree`; constants in `models.report_layout`). `custom_report_run.check_run_scope` refuses (422
  `RunScopeError`) an organisation run that does not name exactly one distinct project in `project_ids` when the scope is `one` or
  `one_and_children`, `include_children` when the scope is `one`, and `include_children` on an `any` fan-out; it is called by
  `run_project_layout`, `run_organization_layout` and `report_run_jobs.enqueue`, so every route, the preview, queued runs, "generate
  again" and MCP are held to it. A `one` or `one_and_children` organisation run is handed to `run_project_layout` for the chosen
  project (no merge heading or Project column; provenance scope is the project), and with `include_children` its readable child
  projects are merged into the one report. A pack lists such an entry `not_available` unless one project is named; an organisation
  pack runs a `one_and_children` entry for the project alone. The catalogue entry carries `run_scope`.
- **Sheet links and the Contents sheet.** A sheet column `{"field", "from"?, "label"?, "link": {"sheet": "<name>"}}` makes the
  cell open the row its record has on the named sheet. `TreeValidator.sheet_links` checks, once every sheet is known, that the
  sheet exists and its own source is the column's record type (the same sheet is allowed). The evaluator keeps
  `{(type, id): first row}` per sheet and the cells waiting for a link, and `_Run.resolve_sheet_links` turns each into a
  `report_model.CellLink(sheet position, row)` (a `LinkedText`, or a `DataCell` with `link`); a record that is not on the target
  sheet stays plain text and one warning counts them. The target is a position, so XLSX (`'Name'!A12` hyperlink location) and
  ODS (`text:a` with `#'Name'.A12`) write the name the tab really got after cleaning and de-duplication, with an apostrophe in a
  name doubled; CSV drops the link. The root `contents_sheet` adds a first sheet (`report_model.contents_sheet`: each sheet's name
  as a link, and its row count). A fan-out run (`custom_report_run._merge_sheets`) moves each link to the same record's row in
  the merged target sheet and rebuilds the Contents sheet. A cell holding several records is not produced by any column today
  (a column reads one record); a join gives one row per linked record. Number, date and time-of-day fields are `DataCell`s
  (`typed_cell`), a time as naive UTC with a literal `Z` in its number format.
- **Sources.** A block reads records from `{record_type}` (all of a type in the report's projects),
  `{record_type, linked_from: alias, link_types?, direction?}` (records linked to a surrounding record; link types are
  named, forward or reverse, so a layout moves between projects) or `{group: alias}` (a group's members), plus
  `where`, `sort` and `include_archived`. `group` buckets records by a field; `{{group.value}}` (also written `{{group.name}}`) and `{{group.count}}`
  are its values, and a nested group is reached by its own `as` name (`{{comp.value}} - {{cat.value}}`). A record
  falls into one group, except when grouping by `tags`, where it falls into one group per tag (an untagged record
  into `(none)`), so counts can add up to more than the records. The designer's [+ Field] menu and Fields tab list
  the group's entries as "Group: <field grouped by>" and "Group: count".
- **Sheets (table family).** A `sheet` is a root source plus up to five left `joins` along links
  (`{as, source: {record_type, linked_from}}`); a column names the record it reads with `from`. One row per
  combination, blank cells where nothing is linked, so nothing drops out of an export.
- **Placeholders.** `{{alias.field}}` and the global `{{project_name}}`, `{{project_report_name}}`
  (the project's optional short Project report name, else `{{project_name}}`'s value), `{{report_title}}`, `{{generated_on}}`,
  `{{organisation}}`. They are validated at save time against the field registry and the aliases in scope, and
  substituted into already-parsed blocks at run time, so a record value can never become Markdown or a placeholder.
- **Names and labels.** An alias is lower-case letters, digits, underscores and single hyphens (never trailing),
  starting with a letter, up to 128 characters (`report_layout_tree.MAX_NAME_CHARS`); a field name never holds a hyphen.
  Any block may carry a `label` (1 to 128 characters, no control characters): a designer-only name that no renderer,
  placeholder or file name reads. The validator accepts the key on every block (`TreeValidator._labelled`), the block
  catalogue appends the Label field to every described block, and the text view writes it as a `@label "…"` line
  before the block.
- **Tiers and visibility.** A layout is owned by an organisation or a project (`routers/report_layouts.py`:
  `/orgs/{id}/report-layouts`, `/projects/{id}/report-layouts`). A project sees its own, its ancestors' (nearest
  first) and the organisation's, de-duplicated by name with the nearest winning (`services/report_layout_scope.py`):
  additive, not the Action Types "own rows, else the ancestor's" rule, which would hide every inherited layout as soon
  as a project made one. A project hides an inherited layout with a `ProjectDefinitionSuppression` tombstone (kind
  `report_layout`, per project, not inherited downwards; a hidden layout still holds its name) and restores it;
  deleting the layout drops every tombstone. Platform starter layouts join as a read-only tier below the
  organisation when they exist.
- **Permissions.** Two administrative atoms, `manage_org_report_layouts` and `manage_project_report_layouts`
  (`services/permissions.py`), grantable to users and groups through custom roles. Organisation admins hold both;
  project administrators (and so managers) hold the project one in their project. Listing needs only membership;
  reading a tree, versions or writing needs the atom, and an inherited layout is read-only where it is inherited.
  Running a layout needs neither.
- **Bundles.** `services/report_layout_bundle.py` adds `report_layouts` (every version) and `report_layouts_hidden`
  (by name) to `project.json` and `report_layouts` to `org.json`; an import validates every tree again, drops a
  version that is not valid here, renumbers 1..n, makes the importer the author, and never overwrites a layout in a
  merge (a taken name imports as "<name> (imported)").
- **Authorisation.** None of its own: every record comes from `root_records`/`linked_records`, so the caller's link
  graph decides. Unseen records are counted in a note ("2 records not shown ...") and never named; a block with a
  `where` says "Up to N" because the count precedes the filter.
- **Limits.** Authoring caps in `report_layout_tree` (`MAX_DEPTH`, `MAX_NODES`, `MAX_COLUMNS`, text and size caps);
  run caps in `report_layout_eval` (`MAX_WORK`, `MAX_OUTPUT`, a wall-clock timeout) raise `LayoutLimitError`; a read that
  hit a traversal cap adds a warning instead.
- **Text view.** `services/report_layout_text.py` reads and writes the tree as lines a person can type
  (`parse_text`, `format_tree`); `POST .../report-layouts/text/parse` and `.../text/format` expose it at both tiers for
  the designer (manage permission, nothing stored, the text never logged). `parse_text(format_tree(t))` returns `t`
  exactly for every valid tree, so editing as text and saving unchanged makes no new version. A syntax error gives a
  line and column and no tree; otherwise the validator runs and each of its errors is reported at its block's line.
- **Column widths.** A table or sheet column may carry `width` (`30%`, `4 cm`, `40 mm`; absent is automatic), resolved by
  `services/report_column_width.py` for every renderer: `Table.widths` (fixed layout in PDF `colWidths`, Word `tblLayout fixed` and
  grid, ODT column styles, HTML `<colgroup>` with `table-layout: fixed`) and `Sheet.widths_cm` (XLSX/ODS; CSV ignores it).
  Auto columns share what the fixed ones leave; no column is laid out narrower than 8 mm. The text view writes `width 12%` after
  a `@column` heading (`colwidth` on `@images`). Starter tables take their usual widths from `USUAL_WIDTHS`
  (`services/report_starter_blocks.py`).

```mermaid
flowchart LR
    X["Text view<br/>@each … @end"] -->|"parse_text"| T["Layout tree"]
    T -->|"format_tree"| X
    T --> V["validate_tree"]
    V -->|"errors mapped to lines"| X
```

  Grammar: first line `@layout document [portrait|landscape]` or `@layout table`; a block is `@name …` and
  `each`, `group`, `if` (with `@else`), `table`, `sheet` and `@text` close with `@end`. A source is a record type or
  `in <group>` then any of `from <name>`, `via "<link type>", …`, `direction <d>`, `archived true|false`,
  `where <condition>`, `sort <field> [asc|desc]`, plus the block's `as`, `by`, `empty "<text>"`
  (`none` after `via`, `where`, `sort` is an empty list). Table and sheet columns and joins are `@column
  [name.]field "label"` and `@join <source> as <name>` lines. A line that is not a directive is text; a text line
  starting `@` is written `@@`. A widget is the one block written as a line of its own, `[[widget.<module>.<report>.<part>
  name=value]]` (§4p).

  **Conditions.** A `where` clause (and an `@if`) holds a condition: a test of one field, `<field> <op> [value, …]`, or
  tests combined with `and`, `or`, `not` and brackets. `not` binds tightest, then `and`, then `or`; several `where`
  clauses must all hold. Operators by kind of field: text and person `eq ne contains in not_in empty not_empty`; enum
  the same without `contains`; number and date `eq ne gt gte lt lte in not_in empty not_empty`; instant the
  comparisons and `empty`; yes/no `eq ne`. `in` and `not_in` take a comma-separated list (`where category in
  Safety, Security`), of any kind that has an `eq`. An empty value matches only `empty`, `ne` and `not_in`, so "everything
  except General" keeps records with no category. The tree stores a test as `{field, op, value}` and a combination as
  `{"all": [...]}`, `{"any": [...]}` (two or more) or `{"not": ...}`; a `where` list is an implicit `all`, so trees
  saved before combinations existed are unchanged. At most `MAX_CONDITIONS` tests per `where` and
  `MAX_CONDITION_DEPTH` levels of nesting. The writer brackets only what keeps the tree reading back identically (a
  nested `all` or `any` is bracketed, an `all` inside an `any` is not), and quotes a value that is `and`, `or`, `not`,
  `true`, `false` or holds a bracket; a bare `and` / `or` / `not` as a value is a syntax error that says so.

```
@group requirement by category as cat where category not_in General, Legacy and (status eq approved or owner not_empty)
  @heading {{cat.value}}
  @table in cat sort title
    @column title
  @end
@end
```

```
@layout document
@group requirement by component as comp
  @heading {{comp.value}}
  @each in comp sort title as req
    @heading level=3 {{req.code}} {{req.title}}
    @table stakeholder from req empty "No stakeholders."
      @column title "Stakeholder"
    @end
  @end
@end
```
- **Extending.** A later block type (equation) calls `report_layout_tree.register_block_spec` (its
  validator), `report_layout_eval.register_evaluator` (its evaluation) and `report_layout_text.register_text_form`
  (its text form); `backend/tests/test_report_layout_eval.py` and `test_report_layout_text.py` fail when one exists
  without the others. No core file is edited per block type.
- **Time.** A layout stores no schedule. Run times are UTC instants; `instant` conditions compare as UTC whatever zone
  the literal is written in; `date` conditions compare plain dates.

### 4o. Custom reports: running a layout (Module 10 Phase 5)

A layout appears in the report catalogue beside the module reports (`module_key` `custom_reports`) and runs through
its own routes, as the Record list report does: it is core, not a module, so no module declares it.

```mermaid
flowchart LR
    C["Report catalogue<br/>(project / organisation)"] --> R["GET .../custom-reports/{id}/run"]
    R --> P["Project run<br/>one resolver"]
    R --> O["Organisation run<br/>one resolver per project"]
    P --> E["evaluate_layout"]
    O --> E
    E --> M["merge (organisation run)"]
    M --> F["json · pdf · docx · csv"]
    E --> F
    F --> G["generated_reports row<br/>(after rendering succeeds)"]
```

- **Routes** (`routers/custom_reports.py`, `services/custom_report_run.py`).
  `GET /projects/{id}/custom-reports/{layout}/run?format=&include_children=` runs a layout the
  project can reach (its own, an ancestor's or the organisation's) unless the project hid it (404).
  `GET /orgs/{id}/custom-reports/{layout}/run?format=&project_ids=a,b` runs an organisation layout
  once **per project** the caller holds a role in and merges the results; `project_ids` can only narrow that set (404
  for a project outside it), a project that hid the layout is left out (and the report says so), at most
  `MAX_FANOUT_PROJECTS` are evaluated, and a document gets one heading per project with a page break between them
  (authored headings move one level down) while a table layout's sheets of one name are concatenated with a leading
  `Project` column. Running needs only access to the project or organisation: neither manage permission.
- **Authorisation** is unchanged: each project is evaluated with `ArtefactResolver(project, caller)`, so a record the
  caller cannot see is counted and never named. The wall-clock limit and the output cap are shared by the whole run.
- **Formats** come from the renderer registry (`services/report_render.py`; `available_formats` is `json` plus
  `formats_for(family)`): a document layout gives `pdf`, `docx`, `html` and `odt`; a table layout `csv` (one CSV, or a zip
  with one CSV per sheet when there are several), `xlsx` and `ods`. Table formats are for the table family only. A
  new format is one `register_renderer(Renderer(key, families, render))` (ODT and ODS were); a renderer sees only the neutral
  model (`RenderInput`: a `ReportDocument` or `Sheet`s). The `json` form is the Reports dialog's on-screen view: each
  table of the document becomes a section titled by the headings above it ("Alpha / Requirements"), the text between
  tables is its note. The catalogue entry lists the formats and, for an organisation layout,
  `supports_project_multi_filter` and the `projects` the caller may choose among; the Reports dialog offers them as a
  **Projects** selector.
- **Cells and pages are safe by construction.** Every CSV, XLSX and ODS text cell goes through `csv_safe` and is written
  as text (an XLSX cell is typed `s` and an ODS cell is a `string` value with no formula attribute, never a formula,
  and both are cut at 32,767 characters). A sheet cell is `str | report_model.DataCell`: a `number`, `date` or
  `instant` field becomes a `DataCell` through `typed_cell` (finite, under 10^15, an instant as naive UTC), which XLSX
  and ODS store as a number or date (`yyyy-mm-dd`, `yyyy-mm-dd hh:mm:ss"Z"`) and CSV writes as its own text, so a typed
  value is never taken for a formula and user text is never typed; sheet and zip member names are
  cleaned and made unique. The HTML page escapes every string, carries no script and a
  `Content-Security-Policy` of `default-src 'none'; img-src data:; style-src 'unsafe-inline'`, inlines a raster image
  only as a `data:` URI of a type sniffed from its bytes and an SVG only after sanitising. ODT and ODS
  (`services/report_odf.py`, `report_odt.py`, `report_ods.py`) are written as XML text, not through an object
  library (which cost 1.1 GB for 100,000 rows): every string passes `xml_text`/`xml_attr`, an image's type is sniffed,
  and the package holds no macro, link, script or field code but the page number. ODT headings, tables, lists and
  the footer page number are real ODF structures; equations are pictures (then the source), not formula objects.
- **SVG figures.** `Image(svg=...)` holds markup that is untrusted until `report_svg.sanitize_svg` allow-lists it
  (no entity or DOCTYPE with its own declarations — the plain `<!DOCTYPE svg PUBLIC ...>` a vector editor writes is accepted — no script, `foreignObject`, `style` element, event handler or external reference;
  `href` only to `#id`; an `image` survives only as a base64 `data:` PNG, JPEG, GIF or WebP, re-encoded without metadata and held to the pixel and count limits, `report_raster`); every renderer sanitises again. The PDF draws it as vector through `svglib` (a `resvg-py` PNG
  if `svglib` cannot), Word embeds a PNG (`python-docx` cannot take SVG), HTML inlines it. Text in an SVG is drawn
  with the bundled DejaVu font; a module producing a diagram wraps its own labels. A figure that cannot be drawn is
  skipped, never an error.
- **No separate introduction, chapters or appendices.** A layout's own text blocks carry them; report content as a
  stored tier (template, project, organisation) was removed, so the PDF, Word and OpenDocument renderers add nothing
  around the evaluated blocks but the scope line and notes. The "Requirements by Component" starter shows the pattern.
- **Provenance** (`models/generated_report.py`). Every run writes one `generated_reports` row after rendering succeeds
  (so a refused or failed run leaves none): layout id, name, version and tree hash, caller, UTC time, engine version,
  format, parameters, the projects covered, the widgets that ran (§4p), records read per type, block/row/hidden counts, the
  version number of every versioned record in the report (`record_versions`, from `SearchColumns.version`, which
  `versioned_provider` sets; bounded at `MAX_RECORDED_VERSIONS`, `record_versions_truncated` when cut) and a
  SHA-256 `source_digest` over all the records in the report (type, id, last-change time). It holds identifiers, counts and keys only, no layout text or cell value, and survives the
  layout's deletion. Layout runs are recorded here rather than in `audit_events`, as a report read is for the module
  reports.
- **Limits.** `LayoutLimitError` answers 413 and a timeout 408 for the on-screen (`json`) form; for a file format it
  answers 409 `{"detail": {"code": "async_required"}}` (§4s). Both write nothing.
- **MCP.** `list_report_layouts`, `get_report_layout`, `run_custom_report`, `parse_report_layout_text`,
  `format_report_layout_text`, `list_report_widgets` and, in write mode, `create_report_layout`, `save_report_layout_version`,
  `update_report_layout`, `delete_report_layout` (`mcp-server/server.py`, skill `reqtrack-mcp`). `run_custom_report`
  always returns the `json` form.

### 4p. Custom reports: widgets (Module 10 Phase 6)

A `widget` block embeds one **component** of a module report (§4g) in a document layout: one of its tables, its
headline figures, or its caveat notes. A widget is only the component. It never adds a heading or a sentence, so the
layout owns every word around it and the same table can sit under different explanations in different reports.

```mermaid
flowchart LR
    D["ReportDefinition.parts<br/>(table keys the module declares)<br/>+ figures · notes on every report"] --> C["report_widgets.list_widgets<br/>key = module . slug . part"]
    C --> V["validator: key + the report's parameters"]
    C --> L["GET …/report-layouts/widgets<br/>designer picker · MCP"]
    V --> E["_eval_widget"]
    G["widget_available<br/>module / sub-component enabled<br/>for this project"] --> E
    E --> R["report's own collector<br/>(run once per report + settings)"]
    R --> B["part_blocks:<br/>one table · figures · notes"]
    B --> O["layout document<br/>(headings and prose are the layout's)"]
    E --> P["provenance:<br/>widget keys + output digest"]
```

- **Declaring components.** A module lists the tables of a report it wants embeddable in
  `ReportDefinition.parts` (`ReportPartDefinition(key, title)`, `key` being the `ReportSection.key` the collector
  gives the table). Every report also offers `figures` (a `Measure | Value` table, with a `Group` column when the
  report groups them) and `notes` without declaring them. A table whose key depends on the data (the summary pack's
  re-listed gap tables, the risk matrices) is not embeddable. A registry test fails when a collector produces a table
  that is not declared, or a declaration names a table the collector does not produce.
- **Key.** `<module key>.<report slug>.<part>` (`risk_management.risk-register.register`). A slug is unique only within
  its module, so a bare slug could turn ambiguous and change what a stored layout means; all three segments are stable.
- **Text.** `[[widget.context_strategy.summary.figures stale_months=12]]` on a line of its own, optionally with
  `sort <column> [asc|desc]` (up to three, most significant first) and ending `empty "No risks recorded."`. A value is a bare word, number, `true` or `false`, or quoted text; anything that would
  read back differently (`"1"`, `"true"`, a date with a space) is quoted. A line starting `[[widget` is always a widget,
  and a syntax error when malformed, so prose that needs such a line writes it inside `@text`. `@widget` is not accepted.
- **Sorting.** `sort` orders a table or the figures by the heading of one of its columns (`"sort": [{"column": "Next
  review", "descending": true}]`), reading each cell as a person would: numbers as numbers, ISO dates as dates, anything
  else as text ignoring case, empty cells last either way. A report's ratings are text, so "High" sorts alphabetically
  and not by severity; use the report's own order when severity matters. A heading the table does not have is a
  run-time warning and is skipped (a table's columns are only known when the report runs). Without `sort`, the order is
  the report's own. For a plain list of records, prefer a `table` block, which sorts and filters by the record's fields.
- **Tree.** `{"type": "widget", "key": "...", "params": {"name": value}, "sort": [...], "empty_text": "..."}`; `params`,
  `sort` and `empty_text` are left out when unused. Parameters belong to the report, so every component of a report takes the same
  ones; values are JSON literals of the declared type (date and id as text) checked against its
  `ReportParamDefinition`s, with bounds and choices. There are no placeholders or expressions in a parameter; `empty_text`
  may use the global placeholders (`{{project_name}}`). Document family only.
- **Running.** The report's own collector runs with a `ReportContext` over the same organisation and projects as the
  layout run, for the project being evaluated (an organisation-wide run runs it once per project), **once per report
  and set of parameters** however many of its components the layout embeds. At most `MAX_WIDGET_REPORTS` (20) such runs
  per layout. A component with nothing in it shows `empty_text`, or nothing. The widget runs only where the report's
  module, and its sub-component if it declares one, is enabled for that project (`widget_available`, the gate the
  report's own project route applies); elsewhere the layout says so in a note and a warning and carries on. A report that
  rejects its parameters (4xx) is shown the same way, never as a failed layout; any other error is a bug and propagates.
- **Provenance.** `generated_reports.widgets` lists the widget keys that ran. Their data is not read through the field
  registry, so no record versions are recorded for it; instead a SHA-256 of each report's output is folded into
  `source_digest`, so a change in what a widget reports changes the digest.
- **Designer and agents.** `GET .../report-layouts/widgets` (organisation and project tier, manage permission) and the
  `list_report_widgets` MCP tool list the components whose module the organisation or project can use, with the report's
  parameters. Saving does not check availability (an organisation layout runs in many projects); each run does.

**Tables with the same headings line up.** `services/report_table_alignment.align_tables` runs on the evaluated document (and again on an organisation-wide run once the projects' documents are joined). Tables whose headings are identical and whose page style gives the same usable width form a group; each column takes the largest `column_needs` of any table in the group (the measure the PDF also uses for a lone table), resolved by `resolve_table_widths_cm` and written to each `Table.weights` with `aligned=True`, which every renderer already honours (the preview adds `table-layout: fixed`). A table with `widths`, `col_widths_cm` or its own `weights` (an image column) is never regrouped; an empty, one-column or lone table is left alone. The PDF adds `TABLE_GAP_CM` after a table that is followed by a table. The on-screen run carries the same weights in `ReportSection.weights` (aligned tables only), which `ReportSectionTable` turns into a `<colgroup>`. The layout root's `align_tables` (default true; text words `align`/`noalign`; document layouts only) is carried to `ReportDocument.align_tables`; off, `align_tables` returns the document unchanged. A report may declare `ReportDefinition.usual_widths` (column heading to `30%`/`4 cm`/`40 mm`, in every table of the report, like `cell_tones`): `collect_widget` copies them onto each section (`apply_usual_widths`) and then onto the widget's `Table.usual_widths`, and the rule fixes those columns at the width while the rest share what is left by content, for a group and for a lone table. Only widgets use them (a module report's own PDF is unchanged); a module's tests check every declared heading with `report_framework.unknown_usual_widths`.

### 4q. Custom reports: the designer (Module 10 Phase 8)

The designer is core UI over the layout API, with no per-module code: modules reach it through the field registry (§4m)
and widget list (§4p), which it only reads.

```mermaid
flowchart LR
    ED["ReportLayoutDesigner<br/>text editor"] -->|"POST …/text/parse (debounced)"| P["parse + validate<br/>positioned errors"]
    ED -->|"POST …/preview"| V["report_layout_designer.preview_*<br/>transient layout, caller's access,<br/>run caps, nothing stored"]
    V --> H["document: standalone HTML<br/>table: capped sheets"]
    ED -->|"PUT …/tree + base_version"| S["report_layouts.save_version<br/>409 if the layout moved on"]
    F["GET …/fields"] --> FP["field picker"]
    W["GET …/widgets"] --> WP["widget picker"]
    FP --> ED
    WP --> ED
```

- **Endpoints** (both tiers, manage permission, server administrators excluded as for every layout route):
  `GET .../report-layouts/fields` returns the record types the scope can use (module and sub-component enabled, the same
  gate as the widget list) with their fields from `report_fields.field_catalogue`, the global `{{placeholders}}` and the
  fields of a group; `POST .../report-layouts/preview` takes `text` or `tree` (exactly one) and answers
  `{ok, errors}` for text with problems (200, nothing run), else a document as one standalone HTML page
  (`report_html`, script-free, CSP meta) or a table as sheets capped at `PREVIEW_MAX_ROWS` with their real row counts.
- **A preview is a run that leaves nothing behind.** It goes through `custom_report_run` with an unsaved `ReportLayout`
  and version that are never added to the session, so the caller's own read access, the work/output/time caps and the
  fan-out rules apply unchanged; it writes no `generated_reports` row and no audit event (nothing was produced to keep)
  and never logs the text. Refusals (413, 408, 404, 422) are the run route's (`routers.custom_reports.guard_run`).
- **Frontend.** `api/reportLayouts.ts` (`ReportLayoutApi`, one injectable interface per scope), `ReportSetupPanel` (the
  one folder list of layouts, packs and module reports in Project Admin's Reports and Org Admin's Reports), `ReportLayoutFormModal` (create and edit share
  `ReportLayoutFields`), `ReportLayoutDesigner` (page `/projects/:id/report-layouts/:layoutId`, `/orgs/:id/report-layouts/:layoutId`),
  `ReportLayoutFieldPicker`, `ReportLayoutWidgetPicker` (reuses `ReportParamsForm`), `ReportLayoutPreviewPanel` (a
  sandboxed frame with an empty `sandbox` attribute for the HTML) and `ReportLayoutHistory` (a line diff of two
  versions' text views, computed in the browser). `utils/reportLayoutText.ts` only helps a person write (names in scope
  at the caret, insertion, snippets, the widget line); the server stays the only parser and validator, so the client
  holds no block model that could drift from the tree.
- **Block editor.** The designer's second view edits the same tree on a Blockly workspace (`ReportLayoutBlocks`, loaded lazily so
  the library stays out of the main bundle). Block types are generated from the block catalogue (`GET .../blocks`) in
  `utils/reportLayoutBlocklyBlocks.ts`: a label, the short fields (`text`, `alias`, `tex`, `integer`, `boolean`, `choice`; an
  optional text is not short) inline with a small label each, a read-only summary of what only the inspector edits, and a
  statement input per child list. A small integer range or a choice is a dropdown. A module's block type therefore needs no
  frontend code. `utils/reportLayoutBlockly.ts` converts tree and workspace state both ways without importing Blockly; a block's
  `data` keeps the whole node minus its child blocks, so a key the editor does not draw survives and opening a layout never
  rewrites it (a round-trip story pins this). The inspector beside the workspace shows every field of the selected block with the
  shared field components (`ReportLayoutBlockField`, `ReportLayoutSourceEditor`, `ReportLayoutConditionEditor`,
  `ReportLayoutColumnsEditor` (also joins), `ReportLayoutWidgetEditor`, `ReportLayoutVariablesField`, and `ReportLayoutJsonField`
  for a kind or block type it does not know) and "Add to <list>" menus. There is no Blockly toolbox: "Add block" above the canvas
  (`paletteEntries`: Heading by level, Text and Table first, then the rest by name) adds at the place a select beside it states
  (after the selected block, inside it, or the end of the layout), creating the block in the workspace so one Ctrl/Cmd+Z undoes
  it. The canvas has the page's width; the inspector goes under it by container query when the editor is narrow. An inspector
  edit that changes only values is patched into the blocks in place; a change of shape redraws the workspace. Blockly deselects
  when focus leaves the workspace, so the inspector keeps showing the last block chosen. The designer holds the tree while the
  blocks are shown, checks it with `POST .../validate` after each pause, keeps the text view's text in step through `text/format`
  for the preview and for switching back, and saves the tree itself. A block dropped outside the layout is not part of it and is
  counted in the inspector. `utils/reportLayoutTree.ts` holds the pure tree reads and inserts, the names in scope (from each
  block's `provides`) and the path reading that puts a server problem on its block.
- **Two views.** The designer's `Tabs` are **Text** and **Blocks**. The blocks edit the one tree the designer holds; from the
  text the designer parses the text as it stands (an immediate `text/parse`, not the pause-and-check result) and refuses with the
  reason if it has problems; to the text it formats the tree only if the tree changed since it was entered. Dirty, Save, the
  preview and the validate check read the tree in either view. (A rich-text document view existed briefly and was removed; so was
  the card outline the block editor replaced.)
- **Text view tools.** `ReportLayoutBlockToolbar` is an icon button per block (headings by level) with tooltips;
  `ReportLayoutPageSetup` opens the Page setup dialog (paper, orientation, margins, mirrored margins, page styles) and writes
  them into the `@layout document [landscape] [size] [mirror] [margins …]` line and one `@pagestyle` line per style (§4g, "Page styles"); `ReportLayoutFieldPicker` is one searchable list of the report and project
  placeholders (`PLACEHOLDER_NAMES`: `project_name`, `project_report_name`, `project_code`, `project_description`, `report_title`, `generated_on`,
  `organisation`) and the fields of every name in scope; `SaveVersionButton` asks for the note in a popover. The page size
  reaches `ReportDocument.page_size` and every renderer through `report_model.page_dimensions_cm`.
- **Page styles.** A document layout's own pages are `page_size` (A4 when absent), `orientation` and `margins`
  (`{top, bottom, left, right, gutter}` in cm; 1.5 cm on every side and no gutter when absent; 1 to 10, gutter 0 to 5). `page_styles` is
  a list of named styles (`{name, page_size?, orientation?, margins?}`, at most 10, unique names) that leave out what they share with the
  layout. The `section` block (`page_style`, `children`) lays its contents out in one style: a new page in that style, the contents, then a
  new page back in the layout's own style; a section with no output leaves no page, and a section cannot contain another. `mirror_margins`
  is one switch for the whole layout (Word keeps it per document): `left` and the gutter are the inner edge and `right` the outer. Every
  style must leave 5 cm of text width and height. The evaluator emits `PageStyleChange` blocks (`services/report_model.py`; flat, so a
  renderer only switches style where one falls) and `services/report_page_styles.py` owns the vocabulary, the checks and the resolution.
  Per format: PDF has one ReportLab page template per style (two when mirrored, picked by the parity of the page the style starts on),
  Word a section per change with its own size, margins and gutter and `w:mirrorMargins`, ODT a page layout and master page per style
  (`style:page-usage="mirrored"`; the gutter joins the inner margin), HTML a labelled `<section>` as wide as the page and CSS named pages
  (`@page psN`) for printing. A table-family layout has no pages and refuses the keys.
- **Headers and footers.** The root and each page style may carry `header` and `footer`: `{left?, centre?, right?, logo?: {file, height, slot?},
  first_page?: "same"|"none", left_width?/centre_width?/right_width?: "25%"|"4 cm", valign?/left_valign?/centre_valign?/right_valign?: "top"|"middle"|"bottom"}`
  (`services.report_band_cells.resolve_band_cells` decides the widths and alignments every renderer uses: unset cells fit their text, the centre takes the
  spare room, default alignment top, so a document starter, which writes no band, prints the default centred page number in every format; a cell is text of up to 300 characters on three lines; `{}` prints nothing; a style that writes none prints the
  document's, and the document's, where it writes none, a page number; the organisation's footer text and logo are read as `{{org.footer_text}}` and the `org_logo` picture, §4ab).
  Cells take the report-wide placeholders, `{{layout_version}}`, `{{page}}`, `{{pages}}` and `{{var.name}}`, never a record field; the
  evaluator fills them (`generated_on` is the caller's own day) and leaves the two page fields to the renderer (`RunningBand`,
  `report_model`). A band must fit inside its margin (0.5 cm to the page edge + its tallest cell, `report_page_styles.band_height_cm`), checked
  at save for each style with the margin it will print in. A logo is a library picture and goes through `report_images.image_nodes`, so the
  tier rule, "used by" and the bundles treat it like an image block. Per format (three-column table in each): PDF draws the bands after
  the body on a canvas that keeps pages open until the end so `{{pages}}` is known (`report_pdf_running`); Word writes a borderless table in
  each section's header, first-page and (mirrored) even-page parts with `PAGE` and `NUMPAGES` fields; ODT writes header, left-hand and first-page
  headers on each master page, a continuation master page for the return to the document's style, and trims the layout's margins so the body
  starts where the margin says (`report_odt_running`); HTML shows bands on screen and prints through `@page` margin boxes (no logo).
  `report_running.apply_template_defaults` is the one place the template's defaults are applied.
- **Kind is fixed.** The server parses text without knowing the layout, so the designer compares the text's `@layout`
  kind with the layout's and reports a mismatch as a problem before saving.
- **Block schemas for the visual designer.** A `BlockSpec` carries a `schema` (`services/report_layout_block_schema.py`):
  label, description, the block's `fields` (key, label, `kind`, required, help, bounds, choices, `depends_on`), its child
  lists (`containers`: `children`, an `if`'s `else_children`), the name it brings into scope (`provides`, for example
  `as`) and a `template` node. `GET .../report-layouts/blocks` (both tiers, manage permission) lists them with the
  layout-level fields and the field `kind`s the designer can draw; `POST .../report-layouts/validate` takes a tree and
  answers `{ok, errors: [{path, message}], node_count}` (200 either way, nothing stored, the tree never logged). A schema
  describes; `BlockSpec.validate` still decides. A type with no schema is offered as raw JSON; a test fails for a
  registered type without one.
- **Extending.** A new block type needs its server pieces (§4n), a `schema` (the visual designer draws its form from
  it) and, to be offered as a shortcut in the text editor, an entry in `BLOCK_SNIPPETS`; the editor, pickers and
  preview need no change. Build its form from the existing field kinds; a new kind needs a control in the designer.

### 4r. Custom reports: math (Module 10 Phase 9)

Equations are TeX in the layout and the neutral model; each renderer asks `services/report_math.py` for the form it
needs, and shows the author's own text when it cannot draw one.

```mermaid
flowchart LR
    A["@equation block, or inline and display math<br/>in a text block or a math-capable field"] --> V["tex_problem<br/>command allow-list"]
    V -->|"refused"| S["source shown as written<br/>+ one warning"]
    V --> T["typeset<br/>ziamath → SVG (paths only)"]
    T --> H["HTML: inline SVG in em"]
    T --> P["PDF: vector (display), PNG (inline)"]
    V --> O["omml<br/>latex2mathml → mathml2omml"]
    O -->|"in the tested subset"| W["Word: native equation"]
    O -->|"outside it"| I["Word: PNG of the SVG"]
```

- **Where math is recognised.** `\( x \)` is inline and `$$ x $$` is display. Both are found in the **author's own text**
  and in the value of a record field its provider marks **math-capable** (`ReportField.math`, `from_search(...,
  math_fields=...)`; today the requirement's description, reasoning and clarification). A delimiter inside any other
  substituted value stays text (the evaluator keeps a per-character mask of where a delimiter counts), so a title cannot
  become an equation; an author may still write `\( k = {{record.title}} \)`. A bare `$` is never a delimiter, and an
  opener with no closer is ordinary text. Scanned: the paragraphs, headings and list items of a text block, and the
  cells of a document table whose field is math-capable. A `$$ $$` where there is no room for a block (a heading, an
  item, a cell) is drawn inline, and a display equation cannot hold a blank line (Markdown ends the paragraph). Sheets
  of the table family (CSV, XLSX, ODS) keep the TeX as text.
- **The `equation` block** is `{type: "equation", tex}` (a display equation; text view `@equation <TeX>` on one line, no
  spaces at either end). The neutral model has `Equation(tex, display)` for a block and `MathText`, a `str` subclass whose
  value is the text as written and whose `parts` are its runs and inline equations, so a heading, paragraph, list item or
  cell needs no new field and every string-only consumer (CSV, the on-screen result) sees the source; only the
  evaluator makes either, so a module report's ordinary text is never scanned.
- **Allow-list, not block-list.** `tex_problem` admits named commands (Greek letters, operators, relations, arrows,
  fractions, roots, delimiters, `\mathbb`-style fonts, `\text`, a few environments such as `matrix`, `cases`, `aligned`),
  at most 2,000 characters and ten levels of braces, `&` only inside an environment, plain characters inside `\text{}`,
  and none of `% # $ ~ "`. `\href`, `\input`, `\includegraphics`, `\def` and the rest are refused, because `latex2mathml` is
  lenient and would pass some of them through. A save refuses an `equation` block, or an authored equation in a text
  block, that fails; TeX that arrives at run time (a field value, a placeholder) is checked then.
- **Drawing.** `ziamath` (plain SVG 1, glyphs as paths, so no font is needed and nothing in the output can fetch) gives the
  SVG, which still passes `report_svg.sanitize_svg`. HTML sizes it in `em` and lowers it by its descent; the PDF embeds a
  display equation as vector (`svglib`) and an inline one as a PNG placed with an `<img>` tag, because ReportLab reads an
  inline image only from a file path (a temporary directory per render, removed afterwards). TeX that fails to parse is
  shown as its source with the warning "An equation could not be drawn and is shown as written." (never the TeX itself).
- **Word.** The converter's markup is unwrapped from its empty `m:box` wrappers, a square root gets the hidden degree Word
  requires, and any element outside `OMML_ELEMENTS` (accents, limit operators, aligned equations) sends the equation to a
  PNG instead. `tests/test_report_math.py` pins the markup for the supported subset. Checked in LibreOffice (Phase 0);
  **a person must open a sample in Word before release.**
- **On screen.** `components/MathText.tsx` draws the same fields on the requirement page (when locked or read-only) and a
  change request's proposed text with **KaTeX** (`trust: false`, DOMPurify, MathML kept for screen readers). It first applies
  `utils/mathTex.ts`, a port of the allow-list that reads `utils/mathAllowList.json`, generated by
  `backend/scripts/generate_math_allowlist.py`; `tests/test_report_math_allowlist.py` fails when the file is stale and both
  sides run the vectors in `utils/mathTexCases.json`, so the screen and the report accept the same equations and show the
  rest as written. A new math-capable field is shown with `<MathText text={...} />`.
- **Bounds.** A run draws at most `MAX_EQUATIONS` (1,000) equations, then shows the rest as written; results are cached per
  TeX, so the same equation per record is typeset once.
- **Extending.** A new renderer (ODT) calls `typeset`, `omml`, `png_of`, `source_of` and `report_model.text_runs`; nothing
  else in the layout needs to change. A provider marks a field math-capable with `text_field(..., math=True)` or `from_search(..., math_fields=)`.

### 4r2. Custom reports: Markdown and diagrams

A record's Markdown field, and the Markdown a layout's author writes, print formatted in every format: headings, emphasis, links, nested lists, quotations, code, tables and Mermaid diagrams.

```mermaid
flowchart LR
    T["Markdown text<br/>(record field or layout text)"] --> R{"which reader"}
    R -->|"author text"| A["narrow inline reading<br/>(existing layouts print as before)"]
    R -->|"record field"| S["the screen's reading<br/>(CommonMark, tables, HTML as text)"]
    A --> W["report_markdown walk"]
    S --> W
    W --> B["blocks: Heading, Paragraph, lists,<br/>Quote, CodeBlock, Grid, Image"]
    W -->|"mermaid fence"| D["DiagramBudget → converter /diagram"]
    D -->|"SVG"| F["svg_styles flatten → sanitise"]
    F --> B
    D -.->|"cannot be drawn"| C["CodeBlock of the source + warning"]
    C --> B
    B --> O["PDF · Word · OpenDocument · HTML"]
```

- **Where a field prints formatted.** A text-block paragraph that is only `{{alias.field}}`, where the field is declared Markdown (`ReportField.markdown`; `from_search` takes it from the search declaration, which `test_long_text_inventory.py` ties to the column declaration, so a new Markdown column needs nothing here). Headings in the value are shifted two levels. A value is read as the screen reads it and is never filled in or scanned for placeholders. In a sentence or a table cell the field shows its words (`markdown_text.plain_text`); a spreadsheet keeps the source; a math-capable field keeps its text as written in those places.
- **Blocks.** `CodeBlock` (text, language, optional label), `Quote`, and `levels` and `ordered` on `BulletList` and `NumberedList` (read through `report_model.list_entries`; flat lists are unchanged). A Markdown table is a `Grid`. A renderer that handles a list, a code block or a quotation handles it for every format; `tests/test_report_markdown_formats.py` asserts each from the written file.
- **Diagrams.** `report_diagram.DiagramBudget.draw` asks the converter (`POST /diagram`, internal network only) for the SVG of the text, with the Mermaid version, font and limits of the screen (`converter/diagram_config.json`, held equal to `frontend/src/utils/mermaidRenderConfig.json` by `tests/test_diagram_config.py`). The reply is untrusted: `svg_styles.flatten_styles` turns the drawing's style sheet into attributes (the sanitiser removes style elements), then `report_svg.sanitize_svg` allow-lists it. The drawing is sized from its `viewBox`, given its own identifiers and cached by the hash of the Mermaid version, theme and text. PDF, Word and OpenDocument print it as a picture at print resolution (`Image.raster`); HTML keeps the vector inline.
- **Bounds and failure.** At most 40 diagrams and 150 seconds of drawing per run; after the converter itself fails, the rest of the run does not try again. A diagram that cannot be drawn (no converter, a refused diagram, a timeout, an exhausted budget) prints as a labelled block of its source and adds one warning; the run never fails for it.
- **Extending.** A module report that prints long text calls `record_markdown_blocks(text, diagrams=..., warn=...)`; nothing else changes. A new diagram type needs nothing: add one to `converter/tests/diagram_corpus.json` and regenerate the reference (`frontend/scripts/generate-diagram-reference.mjs`). Raising the Mermaid version is one change in five places, each checked: the `mermaid` pin in `frontend/package.json`, `mermaidRenderConfig.json`, `converter/diagram_config.json`, `converter/requirements.txt` (the `mermaidx` release that bundles it) and `report_diagram.MERMAID_VERSION`.

### 4s. Custom reports: background runs (Module 10 Phase 10)

A file run that passes the synchronous limits is produced in the background, stored for a limited time and announced
with a notification. The job is the run's own provenance row (`GeneratedReport`), so there is one table and one history.

```mermaid
flowchart LR
    R["GET .../run?format=pdf"] -->|"over the limits"| X["409 async_required"]
    X --> Q["POST .../runs<br/>(queued row)"]
    Q --> L["job process: run_next<br/>FOR UPDATE SKIP LOCKED"]
    L --> J["run_job: as the requester,<br/>background limits x5, 10 min"]
    J --> S["object store<br/>report-runs/ORG/RUN.ext"]
    J --> N["notification<br/>report_run_finished"]
    S --> D["GET /report-runs/ID/download<br/>(requester only)"]
    E["expiry pass (15 min)"] --> S
```

- **Hand-off.** There is no cost estimate: the synchronous run is attempted with its normal limits and the `LayoutLimitError`
  it raises for a file format becomes a 409 `async_required` (the on-screen `json` form keeps 413/408, there being no file
  to queue). `ReportRunner` answers it with `POST .../custom-reports/{layout}/runs` (project and organisation; body
  `format`, `include_children` or `project_ids`), which pins the layout's current version and the
  request on a `queued` row (202). At most `MAX_ACTIVE_PER_USER` (5) rows per requester are queued or running (429).
- **Job state** is `GeneratedReport.status`: `completed` (a synchronous run), `queued`, `running`, `ready`, `failed`,
  `expired`; with `started_at`, `finished_at`, `expires_at`, `output_key`, `output_filename`, `output_size` and a fixed-sentence
  `error` (never an exception message).
- **The queue** is worked outside the web workers by `python -m app.job_worker`, which `services/job_supervisor.py` (in the
  leading worker) starts while work is waiting. It is shared with every other background file; see §4l49.
- **Limits.** A background run uses `ASYNC_LIMIT_SCALE` (5) times the work and output limits and `ASYNC_TIMEOUT_SECONDS`
  (600 s) (`evaluate_layout(limit_scale=)`, `run_*_layout(background=True)`); a stored file over `MAX_OUTPUT_BYTES`
  (200 MB) fails.
- **Authorisation.** The job runs with the requester's resolver, after re-checking that the account is active, the
  organisation is active, they still hold a role in the project or organisation and the layout is still reachable and not
  hidden. Only the requester lists (`GET /api/v1/report-runs[?organization_id=]`), reads, downloads or deletes a run; another
  person's run is a 404. Download re-checks the same access and the expiry. `?active=true` narrows the list to runs
  that are queued or running (the top-bar indicator).
- **Generate again.** `POST /api/v1/report-runs/{id}/again` (`report_run_jobs.requeue`) queues a fresh run of an
  `expired` or `failed` run's stored request (format, scope, variable values, pack set): the requester,
  the layout or pack's reach and its *current* version are checked again, the old file is never reused, the queue limit
  applies and the response says whether the definition changed since (`definition_changed`). 404 not the caller's or the
  report is gone or unreachable; 409 the run is waiting, running or still downloadable; 422 the stored values no longer fit;
  429 too many queued.
- **Where the person meets a run.** There is no list page. The `report_run_finished` notification links to
  `/report-runs/:id` (`ReportRunDialog`: Download, or the expired/failed explanation with Generate again) and a clock with
  a count in the top bar (`ReportRunsIndicator`, polling `?active=true`) shows runs still in progress.
- **Retention.** `effective_retention_days`: `Organization.report_output_retention_days` (Org Admin > Reports >
  Background reports), else `report_output_default_retention_days` (7), never above `report_output_max_retention_days` (30).
  The expiry pass (every 15 minutes) deletes the object of a `ready` row past `expires_at` and marks it `expired` (file
  columns cleared, provenance kept), and deletes provenance rows older than `report_run_record_retention_days` (400) that are
  not queued, running or ready. Deleting an organisation deletes its stored objects (`org_deletion`).
- **Notification** type `report_run_finished` (core `NotificationType`): title "Report ready: <layout>" or "Report could not
  be produced: <layout>", body the expiry time or the failure sentence; no report content.
- **Not in MCP.** `run_custom_report` returns the on-screen JSON; a file has no MCP form, so there are no MCP tools for
  background runs.


### 4t. Custom reports: run-time variables (Module 10 Phase 10b)

A layout declares typed variables the person supplies when running it, so one layout serves any selection (for example
the categories to show) without a copy per scope. Variables narrow a report; they never widen what the caller may read.

```mermaid
flowchart LR
    L["Layout tree<br/>variables + {var: name}"] --> V["resolve_values<br/>supplied, else default"]
    U["Run form<br/>GET .../variables"] --> S["values"]
    S --> V
    V --> B["bind_variables<br/>copy with literals"]
    B --> C["validate again"]
    C --> E["evaluate<br/>(unchanged)"]
    D["ReportField.domain<br/>(db, project ids)"] --> U
    V --> P["GeneratedReport.params.variables"]
```

- **Declaration.** Root `variables`: `name`, `type` (`text`, `number`, `date`, `bool`, `enum`), `label`, `multiple`, `default`
  (a date may default to `today`), and for an enum either `options` or a `source {record_type, field}`. The text view writes
  them as `@var` lines and references as `$name`.
- **References** are `{"var": name}` in a condition `value` (kind and list-ness checked at save), a widget parameter (one value
  of a fitting parameter type) and `{{var.name}}` in text. Substitution happens before evaluation, so no evaluator, operator
  or widget has a variable case.
- **Value domain hook.** `ReportField.domain(db, project_ids) -> list[str]` offers a closed list a project defines; an enum's
  labels and the status labels need none; `services.report_fields.field_domain` is the single read path. A module whose field names a
  project-defined row passes the lookup table's `project_id` column to `name_lookup_field`. A field with no domain takes free input.
- **Runs.** `variables` is accepted by both run routes, `.../runs`, the draft preview and the MCP `run_custom_report`; 422
  `variable_values` lists each problem by variable. The values used are stored on `GeneratedReport.params` and echoed by the
  run form (`GET .../custom-reports/{id}/variables`, and `POST .../report-layouts/variables` for a draft). The catalogue entry
  carries the run form as `variables`.

### 4u. Custom reports: report packs (Module 10 Phase 10c)

A report pack lists several reports (custom layouts and module reports), each with its own format, and is run with
one set of variables into a zip with a `manifest.json`. A pack is configuration like a layout: organisation or project
level, immutable versions, additive project visibility with hide and restore, the same manage permissions.

```mermaid
flowchart LR
    F["Run form<br/>GET .../report-packs/{id}/form"] --> V["pack variables"]
    V --> P["POST .../preview<br/>records per entry, nothing stored"]
    V --> R["POST .../run"]
    R --> E1["layout entry<br/>custom_report_run + renderer"]
    R --> E2["module report entry<br/>report_module_run + framework renderer"]
    E1 --> Z["zip: manifest.json + NN-name.ext"]
    E2 --> Z
    E1 --> G["GeneratedReport per entry<br/>shared pack_run_id"]
    E2 --> G
```

- **Definition** (`services/report_pack_definition.py`): `variables` (declared as a layout's), optional `template`, and up to
  25 `entries`: `{"kind": "layout", "name", "tier"?, "format", "filename"?, "variables"?}` or
  `{"kind": "report", "module_key", "report", "format", "filename"?, "params"?}`. A layout is named, never identified by id.
- **Variables** reach a layout entry by name, type and list-ness; a value the entry fixes wins; else the layout's default.
- **Every entry runs as the caller** through the report's own path and gates, so a pack never widens access. An entry that
  cannot run (not found, hidden, module off, no role, format not offered, variables not settable) is listed in the manifest
  as `not_available` with a reason; no runnable entry is a 409 `nothing_to_run`.
- **Files** are flat, `NN-<stem>.<ext>`; the stem is the entry's `filename` (or name) cleaned to letters, digits and `._- `.
- **Bounds:** 25 entries, 100 MB, 120 seconds for the pack, plus each layout's own caps. A file run over a bound answers 409 `async_required`
  and is queued with `POST .../report-packs/{id}/runs` (a preview over a bound is a 413); the background job stores the zip like any
  background output, with larger bounds (200 MB, 15 minutes) and the requester's access re-checked.
- **Saved variable sets** (`services/report_pack_sets.py`): a set is a name and values for some of the pack's variables, saved
  with the pack or added by a project. A project overrides a pack-defined set per variable (nearest ancestor's override wins,
  then the set's value) and resets it by deleting the override. A run takes `variable_set_id`; what is typed wins. In an
  organisation run every project's entries use that project's effective values and the manifest lists them per project.
- **Bundles.** `services/report_pack_bundle.py` adds `report_packs` (every version, with its sets), `report_packs_hidden`,
  `report_pack_sets_added` and `report_pack_set_overrides` (by pack and set name) to `project.json` and `report_packs` to `org.json`;
  an import validates everything again, drops what is not valid here with a warning and never overwrites a pack in a merge.
- **MCP.** `list_report_packs`, `get_report_pack_form`, `preview_report_pack`, `get_report_run` (read) and `run_report_pack` (write mode,
  queues the zip; the file is downloaded in the app).
- A module adds nothing for its reports to appear in a pack: they are found through the registry.

### 4v. Custom reports: starter layouts (Module 10 Phase 11)

Every organisation is created with four ready-made document layouts (and a table layout, the Project Workbook, §4ad): **Business Requirements Document**, **Engineering
Specification**, **Review Package** and **Requirements by Component** (the requirements report grouped by component and category,
with an Introduction and Appendices to write). They are ordinary organisation layouts once written (editable, versioned, hideable, shared
with projects), so an organisation adapts one rather than cloning it first.

```mermaid
flowchart LR
    C["Core parts<br/>requirements, change requests,<br/>the document's own words"] --> A["StarterLayout.tree<br/>merge by order"]
    M["Module parts<br/>ModuleDefinition.report_starter_sections"] --> W["wrapped in<br/>if module &lt;key&gt;"] --> A
    A --> L["organisation layout<br/>(create_layout)"]
    L --> R["run in a project:<br/>a part whose module is off is left out"]
```

- **A module contributes its own parts.** `ModuleDefinition.report_starter_sections` holds `ReportStarterSection(starter, order, nodes)`:
  blocks over the module's own record types and report widgets. `services/report_starters.py` holds only the parts about core records
  and the document's words, merges every module's parts by `order` and wraps each in `{"type": "if", "when": {"module": key}}`, so core
  names no module. A part opens with its own heading. Build blocks with `services/report_starter_blocks.py`.
- **`if` on a module.** An `if` test can be `{"module": key}` (text view: `@if module risk_management`): true where that module is
  available in the project being run. The part, heading included, is left out otherwise, rather than printed with a false "none recorded".
- **Adding them.** New organisations get them at creation (`routers/orgs/core.py`, `services/bootstrap.py`); an existing organisation
  asks with `POST /orgs/{id}/report-layouts/starters` (New → Add missing starters on the Reports list, manage-layouts permission); `GET` on the same path names the starters still missing, and the menu item is offered only when one is. A starter whose name is
  already used is skipped, so it is safe to repeat and never overwrites an edit. An upgrade seeds nothing by itself.
- A new module with something to say in a starter adds a section; a new starter adds a `StarterLayout` and a key in
  `services/report_starter_blocks.py`. `backend/tests/test_report_starters.py` validates every starter as assembled.

### 4w. Report text: bold, italic, code and numbered lists (Module 10 Phase 13, text formatting)

The Markdown reader (`report_model.markdown_to_blocks`) is shared by a layout's text block and by the resource-file sections the
requirements report appends, so both get the same formatting in every document format.

```mermaid
flowchart LR
    A["Author's Markdown"] --> B["Set equations aside<br/>(inline and display)"]
    B --> C["markdown-it<br/>link, image, html, entity rules off"]
    C --> D["Runs: str and Styled<br/>(bold, italic, code)"]
    D --> E["Put equations back as written"]
    E --> F["Fill placeholders per run<br/>(a value is never parsed)"]
    F --> G["Paragraph / list item as MathText"]
    G --> H["HTML · DOCX · ODT · PDF<br/>one style each, same words"]
```

- **Model.** `Styled(text, bold, italic, code)` is a third kind of part in a `MathText` (beside plain strings and `Equation`), and
  `NumberedList(items)` joins `BulletList`. A `MathText` reads as its words without the markers, so CSV, the on-screen result and every
  string-only consumer see plain text; text with no style is the plain `str` it always was.
- **What is a style.** `**x**` bold, `*x*` / `_x_` italic, `***x***` both, `` `x` `` code; `\*`, `\_`, `` \` ``, `\[`, `\]` and `\\` make a marker
  literal. Everything else stays as written: bare addresses and autolinks, reference-style links, images inside a sentence (an image alone on its line is still a
  picture), raw HTML, entities, strikethrough. No hyperlink path exists in any renderer.
- **Links.** `[words](address)` is a `Styled` run with an `href`. `link_problem` allows an absolute `http` or `https` address with a host,
  `mailto:` with one address, or `#anchor` (a heading of the same document), and refuses whitespace, control characters, quotes,
  angle brackets, backslashes and anything over 2000 characters. markdown-it's own link normalising and validation are replaced (an
  address stays exactly as written, so `{{record.url}}` survives to be filled), the autolink, reference and image rules stay off, and a
  link with an address that is not allowed is kept as written text. In a layout the evaluator fills the address and checks it again on
  the final text (`checked_link`: a failure drops the link with one warning that never repeats the address); a record value can
  therefore reach an address (accepted by the User, 2026-10-28) but never produce anything other than an allowed link.
  `finalize_links` runs first in every renderer: each `Heading` gets an anchor (`heading_anchor`, unique in reading order:
  `overview`, `overview-2`) and a link to a heading that is not there becomes plain words. HTML writes `<a href>` (outside addresses
  `rel="noopener noreferrer nofollow" target="_blank"`) and heading ids; Word a relationship target or a bookmark (`sec_` plus a hash
  of the anchor) with `w:hyperlink`; OpenDocument `text:a` and `text:bookmark`; PDF `<a href>` and `<a name>`. The designer's
  sandboxed preview shows links but does not follow outside ones.
- **Safety order.** Equations are set aside before the reader runs and put back unread (a `_` or `*` in TeX is never emphasis);
  placeholders and record values are filled run by run after the Markdown is read, and a value takes the style of the run it is
  inside but is never read for styles. The layout evaluator keeps a run's style through placeholder filling and equation finding
  (`_restyled`); an equation inside a styled run is drawn unstyled.
- **Renderers.** HTML `<strong>`/`<em>`/`<code>` and `<ol>`; Word run bold/italic, a Courier New code font and the `List Number`
  style; OpenDocument `text:span` with named character styles (`T_Bold`, `T_Italic`, `T_BoldItalic`, `T_Code`, …) and the `L_Number`
  list style; PDF `<b>`, `<i>` and `<font face="Courier">` around the escaped words, and a numbered `ListFlowable`. A heading is bold
  already and reads as plain words.
- **Behaviour change.** Existing text containing a matched `*…*`, `**…**`, `_…_` or a backtick pair now prints styled, and a line
  starting `1. ` becomes a numbered list; an unmatched marker, `5 * 3`, `snake_case` and a lone `_` are unchanged. This applies to
  layouts and appended resource files.

### 4x. Reports picker: folders, placements and the sub-component gate (Module 10 Phase 16)

Every entry of the report catalogue has a **folder** and a **kind** (`report`, `sheet` for a table layout, `pack`).
The folder is a path of up to three levels (`Handover/Quarterly`, `services/report_folders.py`), decided in layers:

```mermaid
flowchart LR
    D["Default<br/>module name · Platform ·<br/>Custom reports · Report packs"] --> A["Author's folder<br/>ReportLayout.folder · ReportPack.folder"]
    A --> O["Organisation placement"] --> P["Parent project placement"] --> C["Project placement"]
    C --> E["ReportCatalogueEntryOut.folder<br/>and the picker's tree"]
```

- **`ReportPlacement`** (`models/report_placement.py`, `services/report_placements.py`) is one row per (organisation or
  project, report key) holding an optional `folder` and, for a module or platform report, an optional `hidden`. Each
  is `NULL` for "no override here"; the nearest tier with a value wins per attribute (the way action types fall
  back to the nearest ancestor). A report is named by a stable key: `report:<module>.<report key>`, `layout:<id>`,
  `pack:<id>`; deleting a layout or pack deletes its placements.
- A shared layout or pack is hidden through its own definition-suppression tombstone, so a placement may only *move*
  it. A hide of a module report is a tidy-up, not access control: the report route still answers and runs its own gate.
- `GET/PUT /api/v1/{orgs|projects}/{id}/report-placements` lists everything a scope can place (hidden included, so it can
  be restored) and sets one override; `GET .../report-placements/resolved` is the read for any member. The permission
  is the existing manage-report-layouts one at each tier. Changes are audited (`report_placement`).
- **`ReportFolder`** (`models/report_folder.py`, `services/report_folder_store.py`) keeps a folder nothing is filed in yet, one row per
  (organisation or project, path). The listing is those rows plus every folder a visible layout, pack or placement uses (a project
  also sees its ancestors' and the organisation's); `GET/POST/PATCH/DELETE /api/v1/{orgs|projects}/{id}/report-folders` lists,
  adds, renames and deletes (path in the body or query string). Rename and delete change only what the scope owns; a delete moves
  what was filed in it up one level and deletes no report. Same permission as layouts; audited (`report_folder`); both bundles carry
  the rows (`services/report_folder_bundle.py`).
- Placements travel in both bundles (`services/report_placement_bundle.py`): a module report by key, a layout or pack by name,
  resolved after the layouts and packs are imported; a name with nothing to apply to is a warning.
- **Sub-components.** A `ReportDefinition` names the sub-component it needs (`subcomponent`) or, for a report spanning
  several, the ones it spans (`any_subcomponents`, offered while at least one is enabled). `report_enabled_for_project` and
  `report_enabled_for_organization` (`modules/registry.py`) are the one check the catalogue, the report route, the
  widget list and the module run all use.
- Favourites are not a table: they are a list of report keys in the person's `ui_preferences` (`report_favourites`). The folders left open are kept the same way (`report_picker_folders`: folder ids by picker; each host names its picker with `pickerId`), and a picker opens fully collapsed the first time.
- Frontend: `ReportPicker` (dialog over the shared `FolderTreeList`), `ReportSetupPanel` (Org Admin and
  Project Admin: layouts, packs and module reports as one folder list, merged client-side in `utils/reportSetupRows` from the layout, pack, placement and folder lists) `ReportFolderChooser` and `ReportFolderField` (the form field that opens the chooser in a popover).

### 4y. Custom reports: default file names (Module 10 Phase 40)

A downloaded or stored report is named by a `{{placeholder}}` template (`services/report_file_names.py`). The same
placeholder syntax, run facts and resolver the document's text uses fill it, so a name cannot disagree with the report.

```mermaid
flowchart TD
    E["Pack entry filename"] --> S
    L["Layout tree file_name"] --> S
    O["organizations.report_file_name"] --> S
    S["render_stem: fill, clean each value,<br/>clean the whole, cap"] --> R{usable?}
    R -->|yes| N["stem + extension chosen by the renderer"]
    R -->|no| B["next source, else the built-in scope-report name"]
    N --> D["file_response -> content_disposition<br/>(RFC 5987 for anything not printable ASCII)"]
```

- **Where a template lives.** `file_name` on the layout tree root (`@filename "..."` in the text view, a `file_name` field
  kind in `LAYOUT_FIELDS`), `file_name` on a pack definition (the zip) and `filename` on a pack entry (all part of the
  versioned JSON, so they travel in bundles unchanged), and `organizations.report_file_name` (the default for a report
  that sets none, including the built-in reports: framework module reports, the requirements report, the compliance
  reports and the record-list report; in the organisation bundle).
- **Order.** Layout: its `file_name`, else the organisation's, else `<scope>-<layout>`. Pack zip: its `file_name`, else the
  organisation's, else `<scope>-<pack>`. Pack entry: its `filename`, else the layout's `file_name`, else the layout name.
- **Placeholders.** `report_title`, `project_name`, `project_report_name`, `project_code`, `organisation`, `generated_on` (the caller's own day: the
  run records `LayoutRun.today` from `effective_today()`), `layout_version`, `format` and `var.<name>`. The organisation
  default has no `layout_version` and no variables. A record field is refused at save: a file has no current record (the
  record-image name rule, which has one, shares the syntax).
- **Safety.** `clean_filename` folds accents, replaces anything outside `A-Za-z0-9 ._-`, collapses `..` and repeated dashes,
  strips leading and trailing dots, spaces and dashes, prefixes a Windows device name and caps the length; each value is
  cleaned and cut to 40 characters before it is joined. `file_response` builds the header through `content_disposition`.
  An empty or unusable result falls back; a run never fails because of a name.
- **Live example.** `POST /api/v1/report-file-names/example` (any signed-in person; stateless, data-free) answers the
  example, the problems and the placeholders valid for the place; the shared `FileNameField` shows them.

### 4z. Custom reports: copying between projects (Module 10 Phase 41)

`services/report_copy.py` copies layouts, packs, folders and module-report settings from one project to another of the
same organisation (`POST /projects/{target}/report-copy`, `dry_run` to preview; `GET /projects/{source}/report-copy/targets`).
It adds no table and needs nothing from a module: a layout or pack is serialised by the project bundle's own entry builders
(`report_layout_bundle.layout_entry`, `report_pack_bundle.pack_entry`, both with `latest_only`) and created by the bundle's
importers (`import_layout_entry`, `import_pack_entry`), so a field a module's blocks or a later change adds to the bundle
reaches a copy with no edit here.

```mermaid
flowchart TD
    Q[Request: source, ticked items, name rule] --> G{Gates}
    G -->|no access / other organisation| N404[404]
    G -->|no manage right| N403[403]
    G -->|archived| N409[409]
    G -->|ok| PL[plan_copy: reads only]
    PL -->|dry_run| OUT[Plan returned]
    PL -->|apply| AP[apply_copy: folders, layouts + pictures, packs, settings, favourites]
    AP --> AU[One audit event: counts and ids]
```

- **Gates.** `manage_project_report_layouts` in the target (dependency) and in the source (checked in the route; a source the
  caller cannot see at all is 404), no server-administrator bypass; both projects unarchived and in one organisation.
- **Names.** A taken name is renamed `Name (copy)`, `(copy 2)`, ... or skipped; nothing is replaced. A pack entry naming a
  copied layout is re-pointed at the copy's name.
- **Pictures.** An organisation picture stays a reference; a project (or ancestor) picture is copied once into the target
  project's library, read through `files.read_file` and re-uploaded by the bundle's picture importer.
- **Selection UI.** `FolderTreeList` takes optional `checks` (tick boxes, a folder covering its items, a mixed state);
  `ReportSetupPanel` uses them for its copy mode and `ReportCopyDialog` previews and applies.

### 4aa. Custom reports: snippets (Module 10 Phase 43)

A **snippet** is a named fragment of a layout (a cover page, a logo at the top right, record images, document details, document review
and control, approvals (these three are custom tables, `grid` blocks) and a landscape table section) that an author inserts into the layout they are editing. Inserting **copies** the blocks in: nothing
links back, so changing a snippet never alters a layout. A snippet adds no block type, no data access (its blocks run with the
runner's permissions) and the built-in and module snippets store nothing: the designer holds the draft and the server only builds
and validates the result. Authors can also keep their own (see "Saved snippets" below).

```mermaid
flowchart LR
    C["Core set<br/>services/report_snippets_core.py"] --> R["get_report_snippets()"]
    M["Module set<br/>ModuleDefinition.report_snippets"] --> R
    R --> V["visible_snippets:<br/>module on for the scope,<br/>record-type choices"]
    V --> L["GET .../report-layouts/snippets"]
    V --> A["apply_snippet<br/>draft tree + values + container/index"]
    A --> P["POST .../snippets/{key}/apply:<br/>new tree, changes, or the reasons"]
```

- **A module contributes its own.** `ModuleDefinition.report_snippets` holds `ReportSnippet(key, name, description, category, blocks,
  family, root, parameters, formats)`; a snippet about a module's own records is offered only where that module is on (the
  organisation, or the project). Core names no module. `backend/tests/test_report_snippets.py` applies every built-in to an empty
  layout and to one that already has what it adds.
- **Parameters fill declared paths.** A `ReportSnippetParameter` (`image`, `record_type` or `text`) names the paths in the fragment that
  receive its value (`nodes[0].children[1].source.record_type`), never a token parsed out of text, so the fragment is a valid tree
  from the start. A picture is checked against the layout owner's library (an organisation layout cannot take a project's picture), a
  record type against what the scope can report; a picture and a record type are never defaulted.
- **Root additions** (`root`: `page_styles`, `variables`) are reused when identical, a page style with a clashing name is renamed
  (`Cover 2`) and the inserted sections follow, a clashing variable is refused; nothing is overwritten.
- **Only the snippet's own problems refuse it.** A draft is often mid-edit, so a problem elsewhere in the layout is counted
  (`problems_elsewhere`), not a reason to refuse; a problem inside what was inserted, or caused by it (the block or page-style limit,
  a section inside a section), refuses it with the reason and path.
- **`layout_aware`** (built-in snippets only) adjusts a fragment to the layout: the logo is sized to the page's top margin and placed
  from the page corner so its right edge meets the right margin. The position is fixed at insert time.
- **Formats.** `formats` lists where the result is true; the logo is an image in front of the text anchored to the page, printed by
  PDF, Word and OpenDocument text but only approximated in the browser preview.
- **MCP.** `list_report_snippets` and `apply_report_snippet` (read-and-compute, nothing stored) in the core server and skill.

**Saved snippets (Phase 45).** An author keeps a selection of a layout (a block with everything inside it, or a run of top-level
blocks) as a snippet of a project or the organisation (`report_snippets`, `SavedReportSnippet`; core configuration, not an artefact
type, so no code, tags or search). It is stored as the blocks and the `root` they need (the page styles their sections use, the
variables they read), has no parameters or versions, and is offered by `visible_snippets` under the key `saved-<id>` after the
built-in and module snippets, so the insert dialog, the apply service and MCP treat it like any other.

```mermaid
flowchart LR
    D["Draft tree + selection"] --> F["fragment_from_selection:<br/>blocks + page styles + variables"]
    F --> K["validate_fragment:<br/>tree validator + picture rule at the tier"]
    K --> T[("report_snippets<br/>org or project")]
    T --> S["report_snippet_scope:<br/>own, ancestors, organisation,<br/>less those the project hides"]
    S --> V["visible_snippets"]
    T --> B["Bundles: report_snippets,<br/>report_snippets_hidden,<br/>report_snippet_images"]
```

- **One check on every way in.** `report_snippet_store.validate_fragment` runs on save, copy, bundle import and MCP create: the tree
  validator over a minimal wrapping tree (no unknown block, no raw HTML, nothing that refers to something outside the selection) and
  the picture rule at the snippet's tier (a project picture is refused at organisation level and on a copy up, and named). Apply
  still re-checks the whole result.
- **Visibility is additive** like layouts and packs (own, ancestors', organisation's, de-duplicated by name, nearest wins); a project
  hides an inherited snippet through a `ProjectDefinitionSuppression` tombstone (kind `report_snippet`) and restores it.
- **Routes** `/orgs/{id}/report-snippets` and `/projects/{id}/report-snippets` (list, read, `check`, save, rename, delete, copy; at
  project level `visibility`, `restore`, `check-organization` and `organization`), gated by the layout-management permissions.
- **Bundles.** `services/report_snippet_bundle.py` adds `report_snippets`, `report_snippets_hidden` (by name) and
  `report_snippet_images` to `project.json`, and `report_snippets` and `report_snippet_images` to `org.json`; an import revalidates
  every fragment, skips one that is not valid here with a warning, and never overwrites a name in a merge.
- **MCP.** `list_saved_report_snippets`, `get_saved_report_snippet`, `check_report_snippet` (read) and `save_report_snippet`,
  `update_saved_report_snippet`, `delete_saved_report_snippet`, `set_saved_report_snippet_visibility`,
  `copy_saved_report_snippet` (write mode).

### 4ab. The organisation's report look (Module 10 Phase 49)

An organisation has **one report look**, not a list of templates: `Organization.report_accent_color_hex` (`NULL` follows the UI
accent, then the platform's), `report_include_logo`, `report_footer_text`, `report_include_cover_page` and
`report_chapters_per_component`. The accent and logo are set on the Branding page, the others under Reports →
Configuration (`PUT /orgs/{id}/branding`, `PUT /orgs/{id}/advanced-settings`; a client that does not send a field leaves it).

```mermaid
flowchart LR
    Org["Organization report look"] --> Built["Built-in report<br/>(requirements, module, record-list)"]
    Org --> Reader["report_org_values"]
    Reader --> Text["{{org.footer_text}} in text, header, footer"]
    Reader --> Cond["if org.include_cover_page"]
    Reader --> Logo["org_logo image / header logo"]
    Text --> Layout["Custom layout"]
    Cond --> Layout
    Logo --> Layout
    Org -. accent only .-> Layout
```

- **A built-in report applies the look**, always: `report_document.resolve_branding(db, organization)` (accent, cover page, logo,
  footer, and `report_chapters_per_component`, which a request's `chapters_per_component` overrides).
- **A custom layout is never forced.** It prints the footer text, the cover page and the logo only where it reads them; the
  renderers are given the accent colour alone (`report_document.layout_branding`) and the only default a layout gets is a page
  number (`report_running.apply_default_bands`).
- **The `org` scope** is a closed set owned by core (`services/report_org_values.py`: `footer_text`, `include_cover_page`,
  `include_logo`, `chapters_per_component`, `report_accent`), not a registry. It reads as `{{org.key}}` in text, headings, captions
  and header/footer cells, and as `org.key` in an `if` (a bool takes `eq`/`ne` with `true`/`false`; the text view writes
  `@if org.include_cover_page eq true`). An unknown key is a checked problem at save time; `org` is a reserved block name, like
  `var`. A value is text or a boolean and never becomes markup.
- **The logo is an image source**: an `image` block's or a header/footer logo's `file` may be `org_logo` (no library file; the
  run warns once and leaves it out when the organisation has no logo). It is not a library picture, so image visibility,
  "used by" and bundles skip it.
- **Migration 0125** folded the old `report_templates` into the organisation (the default template, else the only one; extras are
  dropped and counted in the log) and saved a **new version** of each document layout whose effective template had a footer,
  a cover page or a logo, so it reads the values where the old output printed them. The cover is an `if` block of the
  organisation's logo, the title and a page break; the engine's plain title still prints above it, which the old cover page replaced.
- **Bundles.** `org.json` carries `report_look`; an older bundle's `report_templates` becomes the look on a new organisation (the
  default one, else the only one) with a notice for each extra, and is ignored by a merge (the target's look is never touched). A
  layout entry's `report_template` and a pack definition's `template` are ignored with a notice.

### 4ac. Custom reports: the shape block (Module 10 Phase 57)

A `shape` block is a coloured rectangle, rounded rectangle, ellipse, triangle, line or arrow, or the author's own SVG, that sits
in line with the text, beside it, or behind or in front of it. It is **a generated picture**: `_eval_shape` builds an SVG
(`services/report_shapes.py`) and emits an `Image`, so a shape takes every placement, anchor, offset and layering rule the image
block has (in line, wrap, behind, in front; paragraph, margin or page anchors) with no new path in the four renderers.

```mermaid
flowchart LR
    Node["shape node<br/>(tree)"] --> Eval["_eval_shape"]
    Org["org report_accent"] --> Eval
    Eval -->|preset| Draw["shape_svg<br/>(numbers + colour only)"]
    Eval -->|custom| San["sanitize_svg"]
    Draw --> Img["Image(svg=...)"]
    San --> Img
    Img --> PDF["PDF: vector"]
    Img --> HTML["HTML: inline SVG"]
    Img --> Word["Word: transparent PNG"]
    Img --> ODT["ODT: transparent PNG"]
```

- **Tree** keys: `shape` (`rectangle`, `rounded`, `ellipse`, `triangle`, `line`, `arrow`, `custom`), `fill`, `outline`,
  `outline_width` (mm), `width` and `height` (cm or mm), `svg` (custom only), `alt`, `align`, `placement`, `anchor`, `offset_x`,
  `offset_y`. A colour is `#rgb`/`#rrggbb` or `accent` (the organisation's report accent, `{{org.report_accent}}`), `white`,
  `black`, `none`. A preset needs both sizes; a custom shape keeps its own when they are empty. A line or arrow is coloured by
  `outline` (black unless set) and takes no fill; an arrow's height is its head. Placement is validated by the image block's own
  rule (`_validate_image_placement`); a caption is not a shape key.
- **Safety.** Nothing the author types becomes markup: a preset is built from validated numbers and a validated colour; a custom
  SVG is checked at save time by `report_shapes.svg_problem` (the `report_svg.sanitize_svg` allow-list, a 50,000 character limit,
  and a `viewBox` or width and height on the root) and sanitised again by each renderer.
- **Sizes** are exact, in cm or mm; a percentage is not offered (the text width is unknown when the drawing is made, so an outline
  or corner would stretch). A shape wider than the text is scaled down with its proportions.
- **Word and OpenDocument** get a PNG at 300 dpi of the printed size with a **transparent** background
  (`report_image_layout.svg_block_png`; this now applies to every SVG picture block, which used to have a white one), not a native
  shape object: a flat colour does not justify a second drawing path per format. Layers are drawn in document order, so a shape
  placed behind and then an image placed behind at the same spot shows the image on the shape.
- A document layout only (`FAMILY_DOCUMENT`); a table layout refuses it at save. A shape is part of the tree, so bundles carry it
  with no new table.

### 4ae. Custom reports: colour words and colour schemes (Module 10 Phase 72)

A colour setting in a layout holds a **colour word**, never markup: a hex colour (`#rgb`/`#rrggbb`), a reserved word (`accent`, the
organisation's report accent, and `accent_light` and `accent_dark`, a fixed tint (85% to white) and shade (25% to black) of it; `white`,
`black`, `none`) or the **name** of a colour in a scheme. A name is kept as a name, so changing the scheme re-colours every block
that uses it. One resolver, `services/report_colours.resolve_colour`, turns a word into `#rrggbb`; every renderer and the HTML preview
write a colour only from what it returns.

```mermaid
flowchart LR
    L["layout palette<br/>(tree.palette, up to 8)"] --> E["effective_scheme"]
    O["organisation scheme<br/>(Organization.report_colour_scheme)"] --> E
    S["standard four<br/>primary secondary tint neutral"] --> E
    E --> R["resolve_colour(word, accent, scheme)"]
    A["org report accent"] --> R
    R --> X["#rrggbb<br/>shape SVG, and later every colour setting"]
```

- **Resolution order:** the layout's own scheme, then the organisation's, then the standard four (`primary` = the accent, `secondary` =
  `accent_dark`, `tint` = `accent_light`, `neutral` = a fixed grey), which always resolve. A layout with no `palette` follows the
  organisation's, live (the run's provenance row, `stats.colours`, records the names a run used and what each resolved to).
- **A scheme entry** is `{name, colour}`: a name is 1 to 24 lower-case letters, digits or underscores starting with a letter and is not a
  reserved word; the colour is a hex colour or a reserved word except `none`, never another name, so resolution is one step.
- **Checks.** `validate_tree(tree, organization_colours=...)` refuses a name no scheme defines (path of the block field) when the
  organisation's names are given: the layout save routes, the validate endpoint and every run pass them, so deleting an organisation
  colour a layout names turns that layout's next run into a 422 naming the block. Where the organisation is not at hand (the text
  parser, snippets, bundle import) a well-formed name is accepted unchecked. Removing a scheme name a block still uses is refused in
  the editor and is the same checked problem on a hand edit.
- **A new colour setting** declares its block field with `kind="colour"` (`BlockField`), validates it with
  `colour_word_problem(value, v.colour_names)` and resolves it with `resolve_colour(word, run.org_values["report_accent"], run.scheme)`,
  calling `run.note_colours(word)` so the provenance row names it. The designer draws the field with `ColourChoiceField` with no
  per-block case; `colourNamesUsed` (frontend) finds the names in use through the same schema kind.
- **Text view:** `@palette primary=#1f3a5f warn=#b45309` (before the first block, once) and `@palette follow` (no scheme of its own, written
  as no line). **Bundles:** the layout's palette is part of its tree; the organisation's scheme is `report_look.colour_scheme` in `org.json`
  (an invalid one is dropped with a warning). **API:** `PUT /orgs/{id}/branding` takes `report_colour_scheme` (`[]` clears it);
  `GET .../report-layouts/colours` (organisation and project scope) answers the branding colour and scheme the designer offers.
- Document layouts only; a table layout refuses a `palette`.

### 4ad. Custom reports: the Project Workbook starter (Module 10 Phase 58)

Every organisation is also created with a table layout, **Project Workbook**: one sheet per reportable record type holding its core
detail, with a Contents sheet. It is generated from the report field registry when starters are written, so a module adds its sheet by
declaring its record type's report fields, with no edit to a core file.

```mermaid
flowchart LR
    P["get_report_field_providers()<br/>core types, then each module's"] --> T["workbook_tree()<br/>a sheet per type"]
    F["core_field_keys(type)<br/>code, title, status, tags<br/>+ ReportField.core"] --> T
    T --> W["module sheets wrapped in<br/>if module &lt;key&gt;"] --> L["organisation table layout"]
    L --> R["run in a project: a sheet whose module is off is left out"]
```

- **Declare a core field.** Pass `core_fields=("description", "owner")` to `services.report_fields.from_search` (or set `core=True` on a
  `ReportField`): the person responsible and the main descriptive text. Code, title, status and tags are always core. A test fails for a
  type with no core field of its own.
- **`if` in a table layout.** The `if` block is allowed in the table family so a sheet can be conditional; the only usable test there is
  `{"module": key}` (`@if module <key>`).
- **Width.** Sheet columns carry absolute widths so any number of core fields fits.

### 4af. Custom reports: document fonts (Module 10 Phase 74)

A document layout's tree has two optional root keys: `styles` (`{"body": {"font", "size"}, "headings": {"font", "bold", "italic", "colour"}}`, every key optional, no empty object) and `embed_fonts` (boolean). Table layouts refuse both.

```mermaid
flowchart LR
    T["tree: styles, embed_fonts"] --> V["document_styles_problems<br/>(save, validate, run)"]
    T --> R["resolve_styles<br/>(font keys -> families, colour word -> #rrggbb)"]
    CAT["report_font_catalogue<br/>family_or_fallback"] --> R
    R --> D["ReportDocument.styles<br/>(DocumentStyles)"]
    D --> PDF["report_pdf: _Look + using_family"]
    D --> DOCX["report_docx: docDefaults + heading styles"]
    D --> ODT["report_odt: default + heading styles, font-face"]
    D --> HTML["report_html: validated CSS"]
    DOCX --> EMB["embed_in_docx / embed_in_odt<br/>(extra families, when embed_fonts)"]
    ODT --> EMB
```

- **Keys.** A font key is `sans`, `serif`, `mono`, `unicode` or `x-<slug>`; its *form* is checked at save, not that the server has it, so a layout moved between servers keeps its key. A size is 6 to 72 in half points. `headings.colour` is a colour word (`none` is refused), checked like any colour field.
- **Resolution.** `report_styles.resolve_styles` turns keys into `FontFamily` objects (`family_or_fallback`: an unavailable family becomes the bundled one of the same generic kind with a run note), and the colour word into `#rrggbb`; a scheme name used is added to the run's `stats.colours`. A heading with no font of its own follows the body font.
- **Renderers read only `ReportDocument.styles`.** PDF: `_Look` derives the paragraph styles once per distinct setting, `report_fonts.using_family` makes the fallback and `text_width` family-aware for the whole render, and headings scale with the body size from ReportLab's 10 pt. Word: `w:docDefaults` and the Title and Heading 1 to 4 styles (headings scale from Word's 11 pt body), not a run per paragraph. ODT: the default style, `Title` and `Heading`, and `style:font-face` declarations. HTML: a `body` and a heading rule built from validated names, numbers and `#rrggbb` only. With nothing set every renderer keeps its own look.
- **Embedding.** After a Word or ODT file is built, `embed_in_docx` / `embed_in_odt` run with `used_extra_families(document)` (administrator-provided families only, and the faces the document uses; `embed=embed_fonts`). The bundled families are never embedded.
- **Warnings.** `GET .../report-layouts/{id}` and `POST .../validate` carry `warnings` for a font key the server lacks.
- **Text view.** `@style body font=serif size=11`, `@style headings font=sans colour=primary bold italic` (`nobold`, `noitalic`), and `embedfonts` / `noembedfonts` on the `@layout` line.
- **Table heading colours.** Root keys `table_header_fill` and `table_header_text` (a colour word; document layouts only) resolve into `DocumentStyles.table_header_fill/text`; `DocumentStyles.table_head_colours(accent)` gives the fill (else the accent) and the text (else black or white by contrast) every renderer draws a document table's heading row in, and the evaluator applies them to a custom table's header rows that set no fill of their own. Text view: `@tableheadings fill=primary text=white`.
- **Designer.** The `document_styles` field kind (`ReportDocumentStylesField`) draws the Fonts group from `GET /system/report-fonts/choices`; `embed_fonts` is an ordinary boolean field.
- **A block's own look.** A `text` block takes optional `font` and `size`, a `heading` block `font`, `size` and `colour` (the same rules as `styles`: a font key's form, 6 to 72 in half points, a colour word with `none` refused). The evaluator resolves them (`_Run.block_look`, one family lookup per key per run, a missing family a run note) onto `Heading.font/size/colour` and `Paragraph`/`BulletList`/`NumberedList` `font/size`; a Markdown heading inside a text block keeps the heading style. Renderers: PDF derives a style per distinct look (`_Look.body_for` / `heading_for`); Word writes the run properties on that block's runs only; ODT writes one automatic paragraph style per look over the block's parent style (`P_Own<n>`, so the heading keeps its outline level) and declares the font; HTML adds an inline `style` built from the validated family, number and `#rrggbb`. `used_extra_families` includes block fonts, so `embed_fonts` embeds them. `font_keys` walks the tree for the save warning.
- **Marks in headings.** A heading's text is read for `*italic*`, `**bold**` and `` `code` `` by `report_model.inline_markdown` (the Markdown reader's inline half: equations set aside and put back, placeholders filled afterwards run by run), so a heading and a text block read marks identically. The anchor and contents words are the text without the marks.
- **Text view.** `@heading level=2 font=sans size=18 colour=primary …`, `@text font=serif size=11` … `@end` or `@text font=serif "…"`; a text block with no font or size is still plain prose. The block editor draws the new `font` field kind with the shared `FontChoiceField` (also used by the Fonts group).

### 4g. Reports: one collector, everything else from core (Module 1 Phase 12b)

A module that reports on its records declares a `ReportDefinition` per report on
`ModuleDefinition.reports` and writes one `collect_*` function for each. Core
(`services/report_framework.py`) supplies the rest: routes, `?format=json|pdf|docx|html|odt|csv|xlsx|ods`,
access gating, typed parameters, MCP tools, the catalogue and the branded document output. One function,
`report_framework.render_result`, decides a module report's file formats: the documents (`pdf`, `docx`, `html`, `odt`)
render the neutral `ReportDocument` of the result and the spreadsheets (`xlsx`, `ods`) one tab per section through the
`report_render` registry; `csv` is the first section only. The record-list routes use the same function, so a new
format is one registration there and every report gains it.

```mermaid
flowchart LR
    MOD["Module: ReportDefinition<br/>+ collect_* function"] --> BR["build_report_routers()<br/>project + org routers"]
    MOD --> MCP["report_mcp_tools()"]
    MOD --> REG["registry.get_module_reports()"]
    BR -->|"module includes them<br/>under its own prefixes"| API["…/reports/{slug}"]
    REG --> CAT["GET /projects/{id}/report-catalogue<br/>GET /orgs/{id}/report-catalogue"]
    API --> CTX["ReportContext<br/>readable projects · validated params"]
    CTX --> COL["collector → ReportResult"]
    COL --> OUT["JSON · CSV (first section) · PDF and DOCX (all sections,<br/>one ReportDocument, template branding)"]
```

```python
# reports.py
def collect_overdue(db: Session, ctx: ReportContext) -> ReportResult:
    projects = ctx.eligible(db, "tasks")          # in-scope projects with the sub-component on
    tasks = load_overdue(db, projects, ctx.params["days"], ctx.today)
    tags = ctx.tag_text(db, "task", [t.id for t in tasks])          # one query for the Tags column
    rows = [[ctx.code(t.unique_code, t.project_id), t.title, t.project_name, tags.get(t.id, "")] for t in tasks]
    return ReportResult(
        key="t1", title="Overdue tasks", scope_label=ctx.scope_label, generated_at=datetime.now(UTC),
        notes=[ctx.scope_note],
        sections=[ReportSection("overdue", "Overdue", ["Code", "Task", "Project", "Tags"], rows, gap=True)],
        eligible_projects=len(projects),
    )

REPORT_DEFINITIONS = (
    ReportDefinition(
        "t1", "overdue-tasks", "Overdue tasks", "Tasks past their due date.", collect_overdue,
        subcomponent="tasks", org_level=True, org_role_key="tasks_reports_viewer",
        params=(ReportParamDefinition("days", "integer", default=0, minimum=0, maximum=365),),
        record_types=("task",),
    ),
)
REPORT_ROUTERS = build_report_routers("tasks", REPORT_DEFINITIONS)
# project_router.include_router(REPORT_ROUTERS.project); org_router.include_router(REPORT_ROUTERS.org)
# ModuleDefinition(reports=REPORT_DEFINITIONS, mcp_tools=(*other_tools, *report_mcp_tools(REPORT_DEFINITIONS, project_router_prefix=PREFIX)))
```

A parameter whose allowed values differ by project or organisation (the scoring models a project offers, including those it or its organisation defined) declares `choices_for=(db, organization_id, project_id) -> [(value, label), ...]` instead of fixed `choices`. The catalogue calls it for the project (or, for an organisation-wide catalogue, the organisation) and returns the result as the select's options and labels, so the person picks a named value rather than typing a key. It is display only: the value is not checked against the list (the collector checks it against each project reported on, so an API caller may still pass any valid key), a parameter cannot declare both `choices` and `choices_for`, and a provider that raises leaves the control a text box instead of failing the catalogue. The layout designer's widget list has no project, so there such a parameter stays a text box.


- **Access (generic, fail-closed).** A project route needs project membership
  and the module (and declared `subcomponent`) enabled, else 404. An
  organisation route also needs `org_role_key`, an org-scoped role of your
  module (403); org admins hold module roles by default.
- **Scope.** `ctx.projects` is the whole set a collector may cover and it never
  widens it. Project runs and org runs default to `readable_projects` (only
  projects the caller holds a role on; `include_children` adds readable
  descendants). A role whose purpose is cross-project oversight may declare
  `org_scope="all_org_projects"` explicitly, as Compliance's manager view would.
- **Mounting.** Include `REPORT_ROUTERS.project` (and `.org`) in the module's project (and
  org) router. The catalogue reads each report's real mounted path from the route, so a module
  whose router is a composite of several prefixed routers (Stakeholders & Personas) works as
  well as one with a single prefix: include it with `prefix=<the module's project prefix>`.
- **Parameters** are declared, not hand-written: core validates types and bounds
  (422), checks `choices` (400), applies defaults, and derives the OpenAPI and
  MCP parameters from the same declaration. `format` and `include_children`
  are framework-level; unknown query parameters (an older client's `report_template_id` among them) are
  ignored.
- **Branding.** The organisation's one report look (§4ab) is applied to the PDF and DOCX
  automatically: there is no template to choose. A report prints its own scope line, notes and sections;
  authored text around a report is written in a layout that embeds its widgets
  (§4p), so declaring a report is all a module does.
- **Validation.** A definition with a duplicate key/slug, malformed parameter,
  `org_level` without an `org_role_key`, an unknown sub-component, or an
  `org_role_key` that is not an org-scoped role is excluded and logged: no
  catalogue entry, no MCP tool, 404 on its route.
- **Records are named by code, with their tags.** A row that names a record leads with
  its code and ends with its tags, through the context's helpers, never a hand-formatted
  string: `ctx.code(unique_code, project_id)` for a project-scoped record, `ctx.org_code(unique_code)`
  for one the organisation owns, `ctx.tag_text(db, artefact_type, ids)` for the Tags column (one query
  per type). The rule mirrors the screen's (`frontend/src/utils/recordCode.ts`): a record in the
  reported project is bare (`REQ-001`) unless the organisation shows the project code everywhere; a
  record from another project, any record of an organisation-wide run, and an organisation-owned
  record are qualified (`ACME-REQ-001`). The viewer's `show_project_code` preference is **not**
  applied, so a saved or scheduled run reads the same for everyone. `record_types` lists the
  registered artefact types the report names (`backend/tests/test_report_record_codes.py` fails for a
  report that declares none, or an unregistered type). A custom view renders the server's `code`
  string and does not format it again.
- **Ordering records: ask `ctx.order_records`.** A report orders the records it lists **by code or by title, ascending**, never by
  the order a list on screen was sorted to. `ReportDefinition.record_order` (`"code"`, the default, or `"title"`) says which and
  `ReportContext.order_records(records, code=, title=, group=)` applies it in one place (digit runs by value, `REQ-2` before
  `REQ-10`; `group` is a grouping the report owns, such as the project's name in an organisation-wide run). A collector does not
  call `sorted`, `.sort` or `order_by` on a record's code, title or name itself. A table that is a ranking on purpose (highest
  score first, longest overdue first, a log oldest first) orders itself and marks that line `# ranked: <why>`; an ordering inside
  one cell or a fixed structure carries `# not-a-list: <why>`. `backend/tests/test_report_record_order.py` reads every report
  collector and fails for a record ordering with neither the shared call nor a marker.
- **Naming another record: ask `ctx.can_view`.** `ReportContext.viewer_id` is the person the report is run for (set by every
  route, layout and widget run). A collector that names a record of another type, which a project member may lack `view`
  on (a Pain Point in Product Feedback's problem-demand report), checks `ctx.can_view(db, artefact_type, project_id)`
  first and counts what it withholds in a note; it returns `False` without a viewer, so a new caller fails closed.
- **Read-only reports.** `ReportDefinition.view_only=True` marks a report meant to be read on screen (a summary pack). The catalogue entry carries `view_only`; a record list's "Download report" leaves it out, the Reports dialog still shows it, and its `parts` remain widgets. Nothing in core names a report.
- **Packs on a record list.** `ReportPackOut.record_types` is the sorted union of the types its entries read (a module report's `ReportDefinition.record_types`, a layout tree's `record_types_of`), resolved for the asking scope (`report_pack_run.pack_record_types`); a record list's "Download report" offers a pack when its types include the list's.
- **Cells are untrusted.** CSV cells go through `csv_safe`, PDF cells through
  `report_document.safe` and DOCX cells through `report_docx.clean_text`. Do not put Restricted data (secrets, file content) in
  a result: report reads are not audit-logged, on the basis that every field is
  already returned to the same caller elsewhere.
- **A cell the screen colours keeps its colour in PDF and Word.** `ReportSection.tones` is a grid shaped
  like `rows` (`None` = no tone) naming a tone (`muted`, `info`, `accent`, `warning`, `danger`: the screen's
  `BadgeTone`, so a rating band's `tone` goes straight in). A section whose `tones` are the wrong shape or
  name an unknown tone raises when it is built. `report_model.TONE_FILL` is the one print colour per tone
  (pinned to the stylesheet's `.scoring-cell--<tone>` tints by `backend/tests/test_report_tones.py`); CSV and
  JSON carry the text only, so a toned cell's text also names the band ("2 (High ×2) · Critical"), which keeps
  a greyscale print readable. A matrix is an ordinary table whose cells are toned (Pain Point R1's
  Severity × Frequency, Risk RK2's Likelihood × Consequence).
- **Embeddable tables: declare `parts`.** `ReportDefinition.parts` lists the tables of the report a custom report layout can embed on its own (§4p), by the `ReportSection.key` the collector gives them. A test fails when a collector produces a table that is not declared; a table whose key depends on the data cannot be.
- **Status badges: declare, don't loop.** `ReportDefinition.cell_tones` maps a column heading to
  `{label: tone}` (`{"Status": tones_by_label((RISK_STATUS_LABEL, RISK_STATUS_TONE))}`), and the framework tones
  every matching cell in every section of the report, so a collector needs no change. Keep a `*_TONE` map beside
  the `*_LABEL` map in the module's `labels.py`, the hand-kept twin of the frontend's (`test_report_tones.py`
  fails when they drift); `tones_by_label` rejects a label that two enums tone differently. A collector's own
  `tones` (a rating) wins over a declared one.
- **Text colour is chosen by contrast, never fixed.** `report_model.text_on(fill)` returns black or white by the
  WCAG rule the screen uses for the accent colour (`branding.contrast_text_hex`). Tone cells, and the table
  header on an organisation's accent colour, use it, so a dark fill gets white text and a light one black. A
  new renderer or a module's own PDF table must use `report_document.toned_paragraph` / `header_text_color`,
  not a literal `colors.white`. The accent used *as text* on white paper (the cover title) goes through
  `branding.readable_on_white`, which darkens a light accent until it reads.
- **Not built yet:** rich cells (Compliance's multi-line narrative) and row caps; add them when a second
  consumer needs them.
- **On-screen UI is core too (Phase 13).** The Reports dialog (`ReportsDialog`, opened from the "Reports" menu
  on the project and organisation overviews) lists whatever the catalogue returns and run it with
  the shared `ReportRunner` (parameter form from the declaration, `ReportViewer`,
  PDF/Word/CSV). A module needs no UI for a report whose table form is enough. To draw
  something richer, register a view on the frontend
  `TierAModuleDefinition.reportViews`:

```ts
reportViews: {
  r1: { component: PainPointPrioritisationReportView, ownedParams: ["model_key", "rollup"] },
}
```

  Organisation-level reports also accept a framework-level `project_id` query
  (shown as a "Project" picker, flagged by `supports_project_filter`; the
  entry's `projects` lists exactly the projects it accepts for that caller) that narrows the run to one project already in the report's scope;
  a project outside it is a 404, so it can never widen access.

  `component` receives `{entry, result, scope, values, onValueChange}`;
  `ownedParams` are parameters the view draws its own controls for, hidden from
  the generic form. Compose `ReportSummary`/`ReportSectionTable` from
  `components/ReportViewer` for the parts a table already serves.

### Tier A — installed (the primary path)

A first-party module ships its route components and registers
them in its own `frontend/src/modules/<key>/module.ts` — **not** a hand-edit
to a shared registry file. `frontend/src/modules/registry.ts` auto-discovers
every such file at build time (`import.meta.glob('./*/module.ts', { eager:
true })`, works identically under the real Vite build, Vitest, and
Storybook's Vitest-based runner) and assembles `installedModules` from the
results — dropping in a new `module.ts` is the entire registration step; see
that file's own docstring for the mechanism (module system follow-up,
2026-09-07; `docs/decisions.md`'s "Module system follow-up: frontend module
auto-discovery" entry has the full account). This only covers first-party
modules physically under `frontend/src/modules/*` — a third-party
(npm-installed) Tier A module isn't discovered this way and would need its
own registration mechanism, not built yet (no third-party Tier A module
exists).

A `module.ts` is part of the first page load, so it loads each page, panel and
dialog with `lazyComponent` (`frontend/src/utils/lazyComponent.ts`) and never
imports one statically. Only what is on screen before any page is, such as a
nav rail entry, is imported directly.

```ts
// frontend/src/modules/compliance/module.ts
const ComplianceHomePage = lazyComponent(() => import("./ComplianceHomePage"), "ComplianceHomePage");
const ComplianceAdminPanel = lazyComponent(() => import("./ComplianceAdminPanel"), "ComplianceAdminPanel");

export const moduleDefinition: TierAModuleDefinition = {
  key: "compliance",             // must match the backend ModuleDefinition.key
  routes: [
    { path: "/compliance", element: <ComplianceHomePage /> },
  ],
  // Optional — see "Org-admin sections" below.
  orgAdminSections: [
    { key: "compliance", label: "Compliance", render: ({ orgId }) => <ComplianceAdminPanel orgId={orgId} /> },
  ],
};
```

Because this is compiled directly into the same frontend bundle, the
module's own components can import and use every real shared component —
`Toast` via `useToast()`, `ConfirmDialog`, `Modal`, `SidePanel`,
`DirectoryTable`, `FilterPanel`, form inputs — genuinely part of the app, not
a lookalike. The trust model matches the backend's `INSTALLED_MODULES` tier:
"an operator deliberately included this at build time." This is the tier
recommended for any module — first- or third-party — that can be compiled in.

The backend's `ModuleDefinition.frontend_manifest` still carries a
`ModuleFrontendManifest(tier="installed", nav_label=..., nav_path=...)` —
only the nav-entry metadata (a Python value can't reference a React
component), used by the nav rail and route-splicing to know a module has a
frontend surface and where it lives. `nav_path` must match the path used in
the Tier A route registration above.

A nav entry that leads to one sub-component sets `sub_component` (the primary
entry: `ModuleFrontendManifest.nav_sub_component`) to that sub-component's key.
`GET /projects/{id}/enabled-modules` returns each module's
`disabled_sub_components`, and the nav rail hides the entries listed there — the
same state that makes the sub-component's API routes 404, so a link never leads
to a page that cannot load. A page that serves several sub-components (a combined
list) sets `sub_components_any` (primary entry: `nav_sub_components_any`) instead:
the entry goes only when every listed sub-component is off. `Layout.tsx` filters
generically on both fields; it names no module. A module-admin toggle calls `refreshProjectEnabledModules`
(`hooks/useProjectEnabledModules.ts`) so the rail follows without a reload.

For a **project-scoped** route, `nav_path` may contain a literal
`"{project_id}"` placeholder (e.g.
`"/projects/{project_id}/modules/compliance"`) — `GET /projects/{id}/enabled-
modules` (`routers/projects.py::list_project_enabled_modules`) substitutes
the real project id into it before returning it to the frontend, and the
matching Tier A route registration should use React Router's own `:projectId`
param syntax at the same position (`"/projects/:projectId/modules/..."`).
`GET /orgs/{id}/modules` (the org-admin bookkeeping view) has no single
project in scope and leaves the placeholder as literal text — don't rely on
it being interpolated there. Compliance (Phase 13) is the first module to use
this; see `docs/decisions.md`'s "Compliance module plan, Phase 13" entry if
you need the full story of why this substitution exists.

### Org-admin sections

The routing/nav-discovery mechanism above is project-scoped end to end — a
module with an org-level (not project-level) admin surface, like
Compliance's own standards-management and cross-project-dashboard panels,
declares it via `TierAModuleDefinition.orgAdminSections` instead (module
system follow-up, 2026-09-07): a list of `{ key, label, render({ orgId }) }`
entries. `OrgAdminPage.tsx` merges every *enabled* installed module's own
`orgAdminSections` onto its ten fixed core `ResourceMenu` groups (Overview,
Users, Groups, ...), builds the matching `/orgs/:orgId/admin/<key>` route
segment automatically, and renders whichever section's `key` matches the
active group by calling its `render({ orgId })` — no per-module edit to
`OrgAdminPage.tsx` itself. A section's `key` must be unique across every
installed module (and distinct from the ten core group keys); a colliding
key is dropped, logged, rather than silently shadowing a core group. A section
that configures one sub-component names it in the optional `subComponent` field
(on `OrgAdminSectionDef` and `ProjectAdminSectionDef`); the page leaves the
section out while that sub-component is off for the organisation or project, so
no one is offered settings for a feature they cannot use (Product Feedback's
External Systems is the first).

A module with several sections groups them with the optional `group`
(`{ key, label }`, on both definitions). Sections that declare the same group are
one expandable entry in the menu with the sections as its sub-pages, at
`/…/admin/:group/:section`; a section with no group, or the only visible section of
its group, stays one entry at `/…/admin/:section`. The menu has two levels at most.
A group key must differ from every core group key and every section key, and one
group key carries one label (a story guards the installed modules).
`frontend/src/modules/adminMenu.ts` builds the entries and resolves the address for
both admin pages, so neither names a module. The address used before grouping
(`/…/admin/<section>`) and a bare group address (`/…/admin/<group>`) redirect to the
grouped page, so bookmarks keep working. See
`frontend/src/modules/compliance/module.ts` for a real example
(`OrgCompliancePanel`, the org-wide compliance dashboard — Compliance's own
former second section, `ComplianceAdminPanel`, was retired in Phase 18, see
below) and `docs/decisions.md`'s "Module system follow-up: dynamic org-admin
panel registration" entry for why this replaced Phase 12/14's original
hardcoded approach.

### Global nav links, global routes, and standalone workspaces

Three more optional `TierAModuleDefinition` fields (plans/completed/compliance-module-plan.md
Phase 18), mirroring `orgAdminSections`' own "module hands the parent a
render function" shape, for a module that needs a presence in `Layout.tsx`/
`App.tsx` themselves rather than inside Org Admin or a specific project:

```ts
export const moduleDefinition: TierAModuleDefinition = {
  key: "compliance",
  // Always-mounted, top-level page routes — the same {path, element} shape
  // as `routes` above, but spliced into App.tsx's <Routes> unconditionally
  // for every installed module (like /projects, /orgs), not gated on any
  // one project's/org's own currently-enabled-modules list the way `routes`
  // is. For a cross-org, always-present surface with no single project/org
  // to check enablement against (Compliance's own /standards and friends).
  globalRoutes: [
    { path: "/standards", element: <StandardListPage /> },
    { path: "/standards/settings/:orgId/:group?", element: <ComplianceSettingsPage /> },
    { path: "/standards/:standardId/:section?", element: <StandardWorkspacePage /> },
  ],
  // A top-level nav-rail link in Layout.tsx's Global section (sibling to
  // Projects). Each item owns its own visibility and may render `null` —
  // Layout.tsx invites every installed module's items to render and never
  // itself decides whether a given one applies.
  globalNavItems: [
    { key: "compliance-standards", render: ({ railCollapsed }) => <ComplianceGlobalNavLink railCollapsed={railCollapsed} /> },
  ],
  // A left-nav section rendered as a sibling to Layout.tsx's own "Project"
  // section, active whenever `matchPath` matches the current URL — for a
  // project-like entity that isn't a Project (Compliance's own Standard:
  // Overview/Versions/History). `matchPath`'s first capture group is
  // passed to `render` as `entityId`.
  standaloneWorkspaces: [
    {
      key: "standard",
      matchPath: /^\/standards\/(?!settings\/)([^/]+)/,
      render: ({ entityId, railCollapsed }) => <StandardNavSection entityId={entityId} railCollapsed={railCollapsed} />,
    },
  ],
};
```

**Page components registered via `globalRoutes` (or `routes`) live inside
your own module's directory (`frontend/src/modules/<key>/`), never under
`frontend/src/pages/`** — `StandardListPage.tsx`/`StandardWorkspacePage.tsx`/
`ComplianceSettingsPage.tsx` all live in `frontend/src/modules/compliance/`,
the same place `ProjectCompliancePage.tsx` (registered via `routes`) always
has. `NavRailLink` (`components/Layout.tsx`) is exported so your own render
functions can build visually-consistent links. Use these three fields, not a
direct edit to `Layout.tsx`/`App.tsx`, for anything that needs a
Global-section link, an always-mounted top-level route, or a Project-like
left-nav section — an earlier Phase 18 implementation pass hardcoded the nav
link/section directly into `Layout.tsx`, and — caught in a *second* review
pass after that first fix — then repeated the identical mistake for the
routes, importing the three page components straight into `App.tsx` and
hardcoding their paths there. Both were corrected before the phase was
accepted (see `docs/decisions.md`'s "Phase 18 complete" entry for the full
account of both); the module system's own "Design history" already rejected
this shape twice during its original design, before either of these. If
your nav contribution needs its own gating logic (Compliance's link is
hidden unless `GET /api/v1/compliance/nav-visibility` says otherwise), keep
that logic self-contained inside your own module — a small hook backed by a
module-level `useSyncExternalStore` store, not a React Context/Provider
`Layout.tsx` would have to mount, is `useComplianceNavVisibility.ts`'s own
pattern (`frontend/src/modules/compliance/`) if you need the same shape.

### Tier B — remote (for a module that can't be compiled in)

For a module genuinely not installed into the deployment — an org admin
pointing at an external tool's URL at runtime, no build step — the backend
declares `ModuleFrontendManifest(tier="remote", nav_label=..., nav_path=...,
frame_url=...)`. The host renders it inside `<ModuleFrame>`, a sandboxed
`<iframe sandbox="allow-scripts allow-same-origin allow-forms">` — but with a
**Host UI Bridge**: the iframe's own page body is isolated, but shared chrome
is requested over `postMessage` and rendered by the real host components, so
it still feels native for what matters most.

```mermaid
sequenceDiagram
    participant Host as Host app (ModuleFrame)
    participant Backend as Backend API
    participant Iframe as Module iframe (its own origin)

    Host->>Backend: POST /modules/{key}/frame-token
    Backend-->>Host: short-lived JWT scoped to (module, org/project, user)
    Host->>Iframe: postMessage "init" (context, token, cssTokens, theme)
    Iframe->>Backend: its own API calls, using the scoped token
    Iframe->>Host: postMessage "toast" (message, variant)
    Host->>Host: real useToast().showToast()
    Iframe->>Host: postMessage "confirm" (id, title, message)
    Host->>Host: render real ConfirmDialog
    Host->>Iframe: postMessage "confirm_result" (id, confirmed)
```

A few details that make this safe, not just convenient:

- **The token is never the user's real session token.** It's a short-lived
  (~15 minute) JWT minted server-side, scoped to exactly one
  `(module_key, organization_id or project_id, user_id)` tuple. A request
  presenting it is checked by the same `require_org_module_enabled` /
  `require_project_module_enabled` / `require_module_role` dependencies as
  any other request; a helper (`_enforce_module_frame_scope`) rejects it
  with 403 if its scope doesn't match the specific resource being requested
  — checked *before* any admin-override bypass, so a mis-scoped token can't
  reach further just because the underlying user happens to hold a higher
  role.
- **A module-frame token can't mint another one.** The frame-token minting
  endpoints require a normal session, not a module-frame token — so a Tier B
  iframe can't use its own already-scoped token to get itself a broader one.
- **Every `postMessage` is origin-checked, both directions**, against the
  module's own declared `frame_url` origin — never a wildcard.
- **`frame_url` must resolve to an allowlisted origin**
  (`MODULE_FRAME_ALLOWED_ORIGINS`, comma-separated, empty by default). A
  module whose origin isn't allowlisted is excluded from the frontend
  manifest entirely (logged, not trusted from the module's own declaration);
  the same allowlist drives the `Content-Security-Policy: frame-src` header
  as an independent, browser-enforced backstop.

### Tier C — federated (a genuinely third-party module, no rebuild required)

Module system follow-up, 2026-09-07 — requested directly by the repo owner,
not part of a numbered `plans/completed/compliance-module-plan.md` phase. Tier A requires a
rebuild of this frontend image (Vite bundles are static build artifacts —
there is nothing to rescan once the image exists). Tier B can run without a
build step, but only by giving up native component reuse for iframe
isolation. **Tier C is for a self-hosted operator who wants to add a
genuinely third-party frontend module — one never compiled into this
image — the same way the backend has always supported for a Python module**
(`Settings.allow_external_modules` + `Settings.extra_modules_path`,
`ALLOW_EXTERNAL_MODULES=true`/`EXTRA_MODULES_PATH`, [§1](#1-the-registry-how-a-module-gets-discovered)
above): the module author builds their own remote bundle, on their own
schedule, with their own tooling, entirely outside this repository; the
operator drops the built artifact somewhere this frontend can reach at
runtime; the host dynamically `import()`s it, sharing its own React/
component-library instances rather than an isolated iframe.

```mermaid
flowchart TD
    AUTHOR["Module author's own build (Module Federation, outside this repo)"]
    ARTIFACT["remoteEntry.js + module.py, no rebuild of this image"]
    MOUNT["Operator mounts both: nginx /external-modules/, backend EXTRA_MODULES_PATH"]
    DISCOVER{"ALLOW_EXTERNAL_MODULES=true?"}
    MANIFEST["Backend registers module.py, serves federated frontend_manifest"]
    LOAD["Host dynamically import()s remote_entry_url, merges into installedModules"]
    NONE["Manifest never discovered/served — same as any other third-party module"]

    AUTHOR --> ARTIFACT --> MOUNT --> DISCOVER
    DISCOVER -->|yes| MANIFEST --> LOAD
    DISCOVER -->|no| NONE
```

**A `federated` `ModuleFrontendManifest` is only ever legitimate for a
module discovered through the existing third-party pipeline (entry points /
`EXTRA_MODULES_PATH`) — never `INSTALLED_MODULES`.** A first-party module
has no reason to use Tier C at all: it can use Tier A directly, with full
build-time review. `get_frontend_manifest` enforces this mechanically (logs
an `ERROR` and excludes the manifest) rather than trusting a module not to
misdeclare it — the same "verify, don't trust a self-declared field"
principle already applied to Tier B's `frame_url`. This is also why Tier C
needed **no second, independently-configured frontend flag**: a `federated`
manifest can only ever reach the frontend at all for a module that already
came from the `ALLOW_EXTERNAL_MODULES`-gated discovery pipeline, so that
existing gate — not a new one — is the whole gate. There is deliberately no
`MODULE_FRAME_ALLOWED_ORIGINS`-equivalent allowlist for `remote_entry_url`
either, for the same reason: unlike Tier B (which a first-party module can
also legitimately use, and therefore does need its own separate origin
check), a Tier C manifest reaching the frontend at all already implies the
gated pipeline produced it.

**The trust model — stated as plainly as the repo owner stated it when
this was designed**: *"the trust falls to the server admin to review and
vet any plugins they add to their deployment that isn't first party."*
This is a materially **bigger** trust concession than either Tier A or Tier
B — not a restatement of the same risk one level up:

| | Tier A (installed) | Tier B (remote/iframe) | Tier C (federated) |
|---|---|---|---|
| Code review | This repo's own PR review, before the image is built | The module's own origin's own process — but sandboxed | **None at all** — code the operator never compiled or reviewed |
| Isolation | N/A — genuinely part of the app | Sandboxed `<iframe>`, no DOM/cookie access to the host | **None** — same origin, same DOM, same cookies, same live component tree as the host |
| Rebuild required | Yes | No | No |
| Native component reuse | Full | Only via the Host UI Bridge's `postMessage` RPC | Full — shares the host's own React/component instances |

A Tier C module's code runs with everything the current page's own script
already has access to — the user's session (via whatever the page's own
fetch/cookie context provides), the live DOM, every other component's
state. There is no sandbox standing between "this manifest was served" and
"this code runs with full page access." The mitigation is exactly the same
shape as the backend's own third-party discovery gate
(`ALLOW_EXTERNAL_MODULES`, off by default) — an explicit, logged, opt-in
decision by the deployment operator — but the *consequence* of that
decision is larger for Tier C than for a router-only third-party backend
module, since a backend module's blast radius is still bounded by whatever
the rest of the backend's own authorization checks allow it to do, while a
Tier C frontend module's blast radius is "whatever the current user's
browser session can do." See [soc2/policies/vendor-and-subprocessor-management-policy.md](soc2/policies/vendor-and-subprocessor-management-policy.md)
point 8 for the SOC 2 framing in full, and do not understate this when
advising an operator whether to enable it.

**Runtime mechanism.** `ModuleFrontendManifest` gained a third `tier`,
`"federated"`, plus two fields only meaningful for it:

```python
ModuleFrontendManifest(
    tier="federated",
    nav_label="My Third-Party Module",
    nav_path="/projects/{project_id}/modules/my-module",
    remote_entry_url="/external-modules/my-module/remoteEntry.js",  # same-origin, or any absolute URL
    exposed_module="./Module",  # the Module Federation "exposed module" name
)
```

`frontend/src/modules/federatedLoader.ts` is the frontend half: given a
currently-enabled module's manifest, it dynamically `import()`s
`remote_entry_url`, calls the loaded container's `init(sharedScope)` (handing
it the host's own already-loaded `react`/`react-dom` instances) then
`get(exposed_module)`, and merges the resulting `TierAModuleDefinition`
straight into the **same** `installedModules` array Tier A's build-time
`import.meta.glob` discovery populates (`registry.ts`) — so `getInstalledModule`,
`buildModuleRoutes.tsx`, and `OrgAdminPage.tsx`'s `moduleAdminSections` all
treat a Tier C module identically to one discovered at build time, with no
second, parallel merge path to keep in sync. `useFederatedModules`
(`frontend/src/hooks/useFederatedModules.ts`) is what `App.tsx` and
`OrgAdminPage.tsx` each call, independently, with their own project-/
org-scoped enabled-modules list — mirroring `useProjectEnabledModules`'s own
"each concern fetches/derives its own data" convention — to trigger these
loads and re-render once one settles.

```mermaid
sequenceDiagram
    participant Host as Host frontend (federatedLoader.ts)
    participant Nginx as nginx /external-modules/ (or an external host)
    participant Remote as Module's own remoteEntry.js

    Host->>Nginx: dynamic import(remote_entry_url)
    Nginx-->>Host: remoteEntry.js (a plain ES module)
    Host->>Remote: init(sharedScope) — hands it host's own react/react-dom
    Host->>Remote: get(exposed_module)
    Remote-->>Host: factory() -> { moduleDefinition }
    Host->>Host: installedModules.push(moduleDefinition) if not already present
    Host->>Host: buildModuleRoutes / moduleAdminSections now find it, same as any Tier A module
```

**A documented deviation from the plugin this mechanism was designed
around, disclosed rather than silently substituted.** The design calls for
a real Module Federation build plugin — `@originjs/vite-plugin-federation`
(or an equivalent) — on both the host and a real module author's own build,
configured for *dynamic* remotes (a Tier C remote's URL isn't known at
host build time). **This repository's own sandboxed build/test environment
had no network access to the npm registry** when Tier C was built
(`npm view`/`npm install` both timed out against `registry.npmjs.org`), so
that dependency could not be installed, built, or verified here — and
shipping a `vite.config.ts` that imports a package not actually present in
`node_modules` would break every frontend typecheck/lint/build/test run,
not just this feature. `federatedLoader.ts` instead implements, by hand,
the same minimal container contract a real Module Federation remote build
produces (`init(sharedScope)` / `get(exposedModuleName) -> Promise<() =>
Module>`), using only native dynamic `import()` — no new dependency. See
that file's own docstring for the full account, including its explicitly
named limitation (no real shared-dependency *version* negotiation — a Tier
C remote must be built against a React version compatible with the host's
own, with nothing automated standing behind that expectation) and the
concrete, narrow upgrade path (swap this one file's own remote-loading
calls for the real plugin's dynamic-remote runtime APIs — e.g.
`__federation_method_setRemote`/`__federation_method_getRemote` for
`@originjs/vite-plugin-federation` — once a deployment building this repo
has normal registry access). `docs/decisions.md`'s "Module system
follow-up: Tier C (Module Federation)" entries have the full account of
what was verified for real (a genuinely separate, hand-authored fixture
remote, dynamically `import()`-ed in a real browser via Storybook/Vitest —
see `frontend/src/modules/federatedLoader.stories.tsx`) versus documented
as a known limitation.

#### Tier C: module-author guide

A Tier C module author never touches this repository. Their own build
produces two artifacts:

1. **A `remoteEntry.js`** (or equivalent bundle name) exporting the
   container contract above: `init(sharedScope)` and `get(exposedModuleName)`.
   `get("./Module")` (or whatever name you choose — the backend's
   `exposed_module` field must match exactly) must resolve to a **factory
   function** (not the module object directly — call it once to get the
   real module), whose return value has a `moduleDefinition` property
   shaped exactly like a Tier A `TierAModuleDefinition`
   (`frontend/src/modules/types.ts`): `{ key, routes?, orgAdminSections? }`.
   `key` **must** match the `module_key` your backend `ModuleDefinition`
   registers — a mismatch is rejected by the host loader (logged, and the
   module simply doesn't appear), not silently accepted under a different
   key.
2. **Use the host's own shared dependencies, don't bundle your own.**
   `sharedScope.react`/`sharedScope["react-dom"]` are the *host's own*
   already-loaded instances, handed to your `init(sharedScope)` — building
   your components against these (rather than your own bundled copy of
   React) is what makes your module render through the same live component
   tree as the host, avoiding the classic Module Federation footgun of two
   different React instances fighting over one page (hooks silently
   breaking, context providers not being seen by consumers in the "wrong"
   copy). Once this repository has normal npm registry access and swaps in
   a real Module Federation plugin (see the deviation note above), the
   equivalent, more familiar way to express this on your own end is your
   own `vite.config.ts` declaring `shared: ["react", "react-dom"]` in that
   plugin's own `federation({...})` config — the host will accept either,
   since the container contract itself is what matters, not how your own
   build produced it.
3. **What you may import directly, versus what you must receive via
   `sharedScope`**: only `react`/`react-dom` need to come from the shared
   scope (they're stateful singletons — the classic footgun above). This
   repo's own shared component library (`Toast`, `Modal`, `SidePanel`,
   `DirectoryTable`, form inputs, etc.) is **not** exposed to a Tier C
   module the way it is to a Tier A module compiled into this bundle — a
   Tier C module builds its own UI (using the host's shared React instance,
   so at least hooks/context work correctly), styled to visually match
   using this app's own CSS custom properties (the same design tokens Tier
   B's `<ModuleFrame>` hands an iframe via its `init` message's `cssTokens`
   — inspect `document.documentElement`'s computed style for the same
   `--color-*` custom properties at runtime) rather than importing this
   repo's own component source, which it has no access to.
4. **Your backend counterpart** is a router-less `module.py` — see the
   operator guide below for the exact shape; you'll typically supply both
   the frontend bundle and this file to the operator together, as one
   package.

Nothing about your own build tooling, bundler choice, or repository
structure is dictated beyond "produces a `remoteEntry.js` implementing this
container contract" — you are not required to use Vite, or even Module
Federation's own tooling by name, provided the contract is honoured.

#### Tier C: operator guide

None of this requires rebuilding either the backend or frontend Docker
image.

1. **Get the module's two artifacts from its author**: a frontend bundle
   (`remoteEntry.js` + whatever else it references) and a backend
   `module.py`. A router-less module needs no database migration of its
   own either, but may have one (`migrations_import_path`) exactly like any
   other externally-discovered module — see [§3](#3-moduledefinition-the-contract)
   above.
2. **Write (or receive from the author) the backend `module.py`**:

   ```python
   # my-modules/my_module/module.py
   from app.modules.registry import ModuleDefinition, ModuleFrontendManifest

   MODULE_DEFINITION = ModuleDefinition(
       key="my_module",
       name="My Third-Party Module",
       description="What it does.",
       version="1.0.0",
       default_enabled=False,
       implemented=True,
       get_router=lambda: None,  # router-less — Tier C modules built purely
                                 # for frontend UI need no backend endpoints
                                 # of their own; add a real router the same
                                 # way any other module does if yours needs one.
       frontend_manifest=ModuleFrontendManifest(
           tier="federated",
           nav_label="My Third-Party Module",
           nav_path="/projects/{project_id}/modules/my-module",
           remote_entry_url="/external-modules/my-module/remoteEntry.js",
           exposed_module="./Module",
       ),
   )
   ```

   This is the entire registration — it reuses 100% of the existing
   third-party discovery pipeline (entitlement, org enablement, audit
   logging, the Modules admin toggle) with **zero new backend discovery
   code**: `get_router() -> None` is already an `Optional` field per this
   system's own original Phase 1 design, so a frontend-only module is not a
   special case the registry needed to learn about.
3. **Place it under `EXTRA_MODULES_PATH`** (a directory the backend
   container can see — see [Adding an external module by mounting a
   directory](deployment.md#adding-an-external-module-by-mounting-a-directory)
   above for the exact bind-mount pattern) **and set
   `ALLOW_EXTERNAL_MODULES=true`** — the same two settings any other
   third-party module needs; nothing Tier-C-specific about either.
4. **Mount the frontend bundle into the frontend container's
   `/external-modules/` directory** (nginx serves it same-origin — see
   [deployment.md](deployment.md#adding-a-tier-c-federated-frontend-module)
   for the exact bind-mount and the alternative of hosting it
   externally instead and pointing `remote_entry_url` at an absolute URL).
5. **Restart both containers** (or `docker compose up -d backend
   frontend`) — no rebuild.
6. **Enable it for an organisation** via the existing Modules admin UI
   (`/orgs/:orgId/admin/modules`), exactly like any other module — an org
   admin (or server admin, for entitlement) turns it on the same way they
   would Compliance or any other module. Its nav entry/route (or org-admin
   section) appears the next time an enabled project/org page loads it,
   once the frontend's own dynamic import resolves.

**Before enabling `ALLOW_EXTERNAL_MODULES` and mounting a Tier C module in
particular** (more so than a router-only backend module — see the trust
model above), review the module's own code, reputation, and maintenance
posture the way [soc2/policies/vendor-and-subprocessor-management-policy.md](soc2/policies/vendor-and-subprocessor-management-policy.md)
point 8 asks — its code will run with full access to whatever the current
page's own session/DOM already has, with no sandbox.

---

## 6. Module-contributed MCP tools

Every module tool belongs to the toolset named by its module key, set by the manifest and never declared, so a connection
can ask for a module's tools by name (`X-Reqtrack-Toolsets: decisions`, see [docs/mcp-server.md](mcp-server.md#toolsets)).
`McpToolDefinition.toolset` is for core tools only and names a core toolset.

A module can also register its own tools for `mcp-server/` — the same
server AI assistants (Claude Code, Copilot, etc.) already use to read and
(in write mode) author requirement content, described in full in
[docs/mcp-server.md](mcp-server.md). A module declares each tool
declaratively; nothing here is a second implementation of `mcp-server`'s own
patterns:

```python
McpToolDefinition(
    name="list_standards",        # local name — not a full global name
    description="Lists compliance standards for an organisation.",
    method="GET",
    path_template="/api/v1/orgs/{organization_id}/modules/compliance/standards",
    params=[
        {"name": "organization_id", "type": "uuid", "required": True, "in": "path"},
    ],
)
```

A body parameter whose value may be an explicit JSON `null` (it clears a field or follows an ancestor)
declares `"nullable": True`; `mcp-server` then offers `null` in its schema and sends it. Any other
parameter given `null` is treated as left out. A `uuid`, `date` or `datetime` type is offered to clients as
a formatted `string`. `type` is one of `MCP_PARAM_TYPES` (`modules/mcp_param_schema.py`); a tool declaring another
type is excluded. A parameter's `enum` (closed vocabulary), an array's `items` and whether a body value accepts `null`
are read from the route's own request models, never declared a second time, so the schema a client sees follows the
model. `mcp-server` closes each tool's schema (`additionalProperties: false`) and refuses an argument it does not name.
`backend/tests/test_module_mcp_tool_params.py` fails a scalar parameter described as taking `null` that is not
`nullable`, a declared tool missing from the manifest and an array without `items`.

A `PUT` or `PATCH` tool says what an argument left out does, because an AI client leaves one out to mean "no
change". A route that already treats an omitted field as unchanged (every request-model field defaults to `None`)
declares nothing. A route that resets omitted fields to defaults declares one of two things:

| Declaration | Behaviour | Test |
| --- | --- | --- |
| `merge=True` (and `merge_path` when the record is read from another path) | `mcp-server` reads the record, carries over every request field the record also holds, applies the caller's arguments and sends the whole body. The manifest lists the carried fields as `merge_fields`, makes them optional (not `version`, the caller's lock) and appends `MERGE_DESCRIPTION`. An explicit `null` on a `nullable` parameter clears the field. | The fields have the same shape in the request and the record; the route accepts the merged body (`context_strategy/tests/test_context_strategy_mcp_merge.py`). |
| `replaces=True` | The route sets every stored value from the arguments. The manifest appends `REPLACE_DESCRIPTION`. | `backend/tests/test_mcp_update_tools.py` fails a tool with an optional body parameter that is neither. |

A merge declaration with no `GET` route on the module's router, or one that uses a path parameter the tool lacks, is
excluded.

### 6a. Record types for the generic record tools

A module with typed list, read, create, edit and move tools for a record type also declares the type to the generic
record tools (`list_records`, `get_record`, `create_record`, `update_record`, `transition_record`, `list_record_comments`,
`add_record_comment`; [docs/mcp-server.md](mcp-server.md#generic-record-tools)), so an AI client learns one set of verbs
and a new type needs no tool code of its own. The declaration names tools the module already declares; it adds no route:

```python
mcp_record_types={
    "risk": McpRecordType(
        label="Risk", summary="A risk with its assessment, treatment and reviews.",
        list_tool="list_risks", get_tool="get_risk", create_tool="create_risk", update_tool="update_risk",
        moves={"transition": "transition_risk"},
        list_comments_tool="list_risk_comments", add_comment_tool="add_risk_comment",
    ),
}
```

| Rule | Reason |
| --- | --- |
| Each named tool must resolve (its route exists, is not an approval-marked route) and use the HTTP method its operation needs; `list` and `create` take no record identifier, every other operation takes exactly one, and one identifier serves the whole type | A generic call must reach only a route a typed tool already reaches, with the right path shape; one identifier lets the generic `record_id` map onto it |
| `build_mcp_record_type_manifest` verifies this and publishes the result at `GET /api/v1/system/modules/mcp-record-types`; a declaration that fails is left out and logged | The server trusts the manifest as it trusts the tool manifest |
| Every artefact type has an `mcp_record_types` entry or a reason in `no_mcp_record_type` (`backend/tests/test_mcp_record_types.py`) | A new type is reachable through the generic tools, or says why not (a part of a record the typed tools address through two or three identifiers) |
| `retire_typed_tools=True` marks the type's tools `listed: false`: the server does not register them, and the generic tools still call them | The count falls without a second implementation; turned on for a type only after a fresh AI session matches the typed tools with the generic ones |

The generic call runs the typed tool's route, parameters and merge rule (an `update_record` that leaves a field out keeps
its value because the typed tool declares `merge`), so a role, a lock, approval separation, the AI-approval gate and the
"via MCP" mark apply as for the typed tool; no permission is added or widened. The `records` core toolset holds the
generic tools and is included whenever a module toolset is selected.

### 6b. Parts, settings, vocabularies and reports for the generic family tools

The same declaration idea covers four more shapes ([docs/mcp-server.md](mcp-server.md#generic-family-tools)); each names tools the module already declares and adds no route:

| Shape | Declared on | Generic tools |
| --- | --- | --- |
| Part of a record (rows a record owns) | `McpRecordType.parts[name] = McpPart(...)`; `with_mcp_parts(MCP_RECORD_TYPES, MCP_PARTS)` adds a type that has only parts | `list_record_parts`, `get_record_part`, `create_record_part`, `update_record_part`, `delete_record_part` |
| Setting | `ModuleDefinition.mcp_settings[key] = McpSetting(...)` | `list_settings`, `get_setting`, `update_setting` |
| Vocabulary | `ModuleDefinition.mcp_vocabularies[key] = McpVocabulary(...)` | `list_vocabularies`, `list_vocabulary_entries`, `create_vocabulary_entry`, `update_vocabulary_entry`, `delete_vocabulary_entry` |
| Report | A `ReportDefinition` (no declaration; its tool is `<module>_get_<report>_report`) | `list_reports`, `run_report` |

| Rule | Reason |
| --- | --- |
| Every tool a module declares is served by a family or listed in `ModuleDefinition.mcp_kept_typed[reason]`; `backend/tests/test_mcp_families.py` fails otherwise and caps the kept-typed count | A new tool is reachable through a generic verb, or says why it is a tool of its own (two or more record identifiers, a computation, an import) |
| A part has a parent identifier shared by list and create (at most one) and one identifier of its own on read, edit and delete; a setting shares at most one identifier (`target`) and its other path values are fields; a vocabulary has an owner identifier on list and create and an entry identifier on the rest | The generic `record_id`, `part_id`, `target`, `owner_id` and `entry_id` arguments map onto exactly one path value each |
| `build_mcp_family_manifest` verifies each declaration against the tool manifest (method, identifiers, scope) and publishes it at `GET /api/v1/system/modules/mcp-families`; a failing declaration is left out and logged | The server trusts the manifest as it trusts the tool manifest |
| `retire_typed_tools` (per part, setting, vocabulary; `mcp_retire_report_tools` per module) marks the covered tools `listed: false` | The count falls without a second implementation; turned on only after a fresh AI session matches the typed tools |
| Core tools declare theirs in `services/mcp_core_tools.py` (`CORE_MCP_FAMILIES`, key `core`, no name prefix) | Core and modules share one resolver (`resolve_mcp_families`) |

A generic call runs the typed tool's route with the caller's own token, so rights, locks, the AI-approval gate and the "via MCP" mark are unchanged. Each module's declarations are in `backend/app/modules/<key>/mcp_families.py`.

The manifest builder (`GET /api/v1/system/modules/mcp-tools`, normal
bearer-token authentication, no exemption) turns this into a real tool
`mcp-server` can register — but derives the security-relevant parts
**mechanically**, never from what the module itself claims, the same
"verify, don't trust a self-declared field" principle applied to Tier B's
`frame_url` above:

- The registered tool name is always **prefixed with the module's own key**
  (`compliance_list_standards`) — a module can never claim or collide with
  another module's or core's tool name, whatever local `name` it declares.
- **`mutates` is derived from the HTTP method** (`GET` → `False`, anything
  else → `True`) — nothing for a module to misdeclare.
- **`path_template` must fall inside the declaring module's own router
  prefix.** An entry pointing outside it — e.g. a compliance-module tool
  secretly wired to an unrelated, more sensitive endpoint — is excluded and
  logged, regardless of what the module's own manifest entry claims.
- **`is_approval_action` is read from the real backend route's own
  metadata** (a marker that endpoint's own author sets, reviewed the same
  way the endpoint itself is), not from the module's declaration. Any tool
  resolving to an approval-type action is excluded from the manifest
  entirely — approval must stay attributably human, the same principle
  `mcp-server`'s hand-written tools already enforce by simply never
  exposing that capability as a tool at all.

```mermaid
sequenceDiagram
    participant Module as ModuleDefinition.mcp_tools
    participant Backend as Manifest builder
    participant MCP as mcp-server
    participant AI as AI client

    Module->>Backend: declares name, method, path_template, params
    Backend->>Backend: prefix tool name with module key
    Backend->>Backend: reject path_template outside module's own router prefix
    Backend->>Backend: derive mutates from HTTP method
    Backend->>Backend: read is_approval_action from the route's own metadata
    Backend->>Backend: drop any tool where is_approval_action is true
    MCP->>Backend: GET /api/v1/system/modules/mcp-tools (authenticated, cached ~10 min)
    Backend-->>MCP: manifest of safe, scoped tools
    MCP->>MCP: register each via _register_declarative_tool -> _call_backend
    AI->>MCP: calls the module-prefixed tool
    MCP->>Backend: proxies to path_template, forwarding the caller's own token
```

Every module tool's `path_template` names an explicit `{organization_id}` or
`{project_id}` placeholder — there is no implicit "current org" and no
cross-org aggregation inside a tool. This mirrors the app's own REST
convention and means multi-org, mixed-enablement callers work correctly with
zero special-casing: the same per-call `require_org_module_enabled` check
that gates the real endpoint gates the tool, so a caller can successfully
call a module tool against one org and get a clean, ordinary access error
against another. An AI wanting to enumerate across a caller's orgs calls the
existing `list_organizations()` tool first, then chooses which org(s) to
call module tools against — normal MCP client-side composition, not
something the manifest mechanism does for it.

`mcp-server` fetches this manifest **lazily and authenticated** — never at
an unauthenticated boot-time call. Whichever session's own bearer token
first triggers a refresh within the cache window is used; the result is
cached in-process and reused across sessions until the next refresh. A
mutating (`mutates: True`) tool is only registered when `MCP_WRITES_ENABLED`
is set, the same gate `mcp-server`'s own hand-written write tools already
use. No packaging changes are needed in `mcp-server`'s own image — every
declarative tool is a plain HTTP proxy call through the same
`_call_backend` helper every hand-written tool already uses, so a module's
Python package never needs to be installed there.

**Scope boundary:** this only supports declarative, single-REST-call tool
mappings. A tool needing genuinely custom logic (multiple backend calls,
non-trivial response shaping) would mean shipping real code into the
`mcp-server` process — a different, larger trust question this mechanism
deliberately doesn't take on.

---

**Finding identifiers.** A tool's required `*_id` parameter (other than `organization_id` and `project_id`) must name a tool that lists it. Declare it with `mcp_id_sources` (`{"standard_version_id": "list_standard_versions"}`, or `{"get_c.link_id": "list_b"}` for one tool), or name the lister `list_<records>` and the manifest finds it; the manifest appends "Find it with `<tool>`." and writes a local tool name in a description in full. `backend/tests/test_mcp_id_discovery.py` fails for a required identifier with no lister.

**Agent guidance (required).** A module that contributes MCP tools must also set `mcp_guidance`, Markdown telling an AI agent how to use them: the data model and lifecycle order, the read and write workflows, which tools are approvals, and gotchas. Keep it in a `mcp_guidance.md` file next to `module.py` and load it, as the first-party modules do. It is embedded in the MCP agent skill's generated `module-tools.md` (see [mcp-server.md](mcp-server.md#agent-skill)); do not repeat parameter lists there, the generator adds them. `backend/tests/test_mcp_skill_reference.py` fails if a module with tools has no guidance, or if the generated reference is stale (run `python scripts/generate_mcp_module_tools_reference.py` from `backend/`).

## 7. Building a new module: a checklist

**Decide how it will be discovered.** All three options below are gated and
mounted identically once loaded — this only decides how a `ModuleDefinition`
reaches the registry:

| Path | Where the module lives | Requires `ALLOW_EXTERNAL_MODULES` |
|---|---|---|
| First-party | This repository, added to `INSTALLED_MODULES`, via a normal PR | No |
| Installable package | Your own pip package, exposing a `reqtrackmanager.modules` entry point | Yes |
| Local directory | A folder with a `module.py` exposing `MODULE_DEFINITION`, pointed at by `EXTRA_MODULES_PATH` | Yes |

**Backend:**
1. Define your models and set `models_import_path` on your
   `ModuleDefinition` so `Base.metadata` includes them automatically —
   no core-file edit needed for this part, regardless of discovery path.
   Getting a real database to match that shape differs by discovery path:
   a first-party module ships a real, reviewed Alembic migration in its own
   `migrations_dir` (e.g. `app/modules/<key>/migrations/`, colocated with
   the rest of your module's code — see above for the full worked
   convention), authored/applied via `python scripts/db.py`, not bare
   `alembic`; an external module instead sets `migrations_import_path` to
   an idempotent `run_migrations(connection)`, applied automatically — but
   only when the deployment operator has set `ALLOW_EXTERNAL_MODULES` (see
   [Security model](#security-model)).
2. Build an `APIRouter` for your endpoints. Gate each mutating/sensitive
   endpoint with `require_org_module_enabled(your_key)` /
   `require_project_module_enabled(your_key)`, or `require_module_role
   (your_key, your_role_key)` if it needs one of your own roles.
3. Log every mutation through `app.services.audit.log_event` — the same
   audit trail every core mutation already goes through.
4. Assemble your `ModuleDefinition` (key, name, description, version,
   `default_enabled`, `get_router`, `roles`, `frontend_manifest`,
   `mcp_tools` plus the required `mcp_guidance` if you declare tools,
   `models_import_path`, `migrations_import_path`) and
   register it via whichever discovery path you chose above.

**Frontend (if you have a UI):**
- Prefer **Tier A**: build your route components against the real shared
  components, add a first-party `frontend/src/modules/<key>/module.ts`
  exporting `moduleDefinition` (auto-discovered — no `registry.ts` edit
  needed), and set `frontend_manifest=ModuleFrontendManifest(tier=
  "installed", ...)` on your backend definition with a matching `nav_path`.
  If your module needs an org-level (not project-level) admin surface,
  declare it via that same `moduleDefinition`'s `orgAdminSections` instead
  of a project-scoped route — see "Org-admin sections" above.
- Use **Tier B** if your module genuinely can't be compiled into the
  frontend bundle but you're comfortable with an iframe boundary: host it
  yourself, set
  `frontend_manifest=ModuleFrontendManifest(tier="remote", frame_url=...)`,
  get your origin added to `MODULE_FRAME_ALLOWED_ORIGINS`, and implement the
  iframe side of the `init` / `toast` / `confirm` / `confirm_result` message
  contract described above.
- Use **Tier C** if your module is genuinely third-party (not installed
  into this repo's own image at all) and an iframe boundary isn't
  acceptable — e.g. it needs to render through the host's own live
  component tree, not a sandboxed message contract. Requires `ALLOW_
  EXTERNAL_MODULES=true` (your `ModuleDefinition` must be discovered via
  entry points or `EXTRA_MODULES_PATH`, never `INSTALLED_MODULES`); set
  `frontend_manifest=ModuleFrontendManifest(tier="federated",
  remote_entry_url=..., exposed_module=...)`. See "Tier C" above for the
  full module-author/operator split — **this is a materially bigger trust
  concession than Tier A or Tier B, with no sandbox at all**, so weigh that
  before choosing it over Tier B for a module that could tolerate an
  iframe.

**MCP tools (optional):** declare `McpToolDefinition` entries for whichever
of your endpoints are safe to expose to an AI assistant. Mark any endpoint
that approves/decides something with your route's own approval-action
metadata — don't rely on the manifest builder's exclusion as your only
defence; design the endpoint itself so an AI-driven caller can't reach an
approval action even if the tool mechanism changes later.

**Tags.** Every type you list in `artefact_types` is taggable with no tag code in your module: tags are keyed by the registered type string (`ArtefactTag.artefact_type`, validated against `get_all_registered_artefact_types()`), and the generic endpoint `/projects/{id}/artefacts/{type}/{id}/tags` authorises through the same `ArtefactResolver` and `manage` permission your type already has. What your module does add: take `TagFilter` (`app/services/tags.py`) as a dependency on each project list endpoint and narrow the rows with `tag_filter.keep(db, project_id, YOUR_TYPE, rows)`; pass `<RecordTags>` to `RecordHeader` on the detail page, `TagField` + `useCommitTags` in the create form and `TagFilterField` + `useTagFilter` in the list; and call `forget_record_tags` where a record is erased for good. A bundle export that carries your records adds `"tags": record_tag_names(...)` to each row and `restore_record_tags(...)` on import.

**Every record type's shared obligations.** Each type in `artefact_types` also ships, in the same change:
a human-readable `unique_code` from `services.sequences.generate_unique_code` shown through `<RecordCode>`;
a search provider (§4j) or a `not_searchable` reason, plus a frontend `artefactPaths` entry so a result opens a page;
a list that takes `ProjectScope` (nested-project filter) and `TagFilter`; and `QuickLinkField`, `TagField` and the
`help` text on its create form. A vocabulary a project can define and an organisation can default is a
`TypeVocabulary`, so a project can hide and restore an organisation default. A lifecycle that goes draft to active
offers Save and activate only when activating needs nothing beyond permission to create. A nav entry that serves
several sub-components sets `ModuleNavEntry.sub_components_any`. Each of these is a registration or a shared
component, never an edit to a core file.

**Scaling probe.** Each type also registers a `ScalingProbe` (`ModuleDefinition.scaling_probes`, or a `no_scaling_probe`
reason): its list path and a `create(api, project_id, start, count)` that makes records through the real create
endpoint. `backend/tests/test_scaling_shapes.py` fills a project with a few and then more records and fails if the
statements behind the type's list, detail, comments, link graph or project bundle export grow with them (a lookup per row). A module's export reads its records' tags, attachments, versions and links in bulk first (`prime_record_tag_names`, `prime_file_links`, `prime_current_versions`, `prime_links`) so its per-record code stays cheap. The `api` a probe receives offers `post`, `put` and `get` (JSON in and out, a failure raises); a probe's last `post` must be the request that creates the record under test, because `test_creatable_record_types.py` runs that one as another person, so any `put` that shapes the data comes before it. Growth that is
known and tracked is listed in that test's `KNOWN_GROWING`, strict both ways, so the list shrinks as fixes land.

**Perf generator.** Each type also registers a `PerfDatasetGenerator` in `ModuleDefinition.perf_generators` (or a `no_perf_generator` reason), so the performance tooling's dataset tiers scale it. Build it from `services/perf_dataset/records.py` (`RecordBatch`, `add_record_comments`, `add_tags`, `link_to_earlier`) and add its ratio to `perf/datasets/profiles.yaml`; `backend/tests/test_perf_dataset.py` fails for a type with none, and its parity test compares the generated rows with an API-created one.

**Perf policy.** A module that governs records registers a `PerfPolicy` in `ModuleDefinition.perf_policy`, so runs are measured with its rules in force as well as without. `prepare(api)` creates what the rules name (types, named records) in each generated organisation before its projects exist; `apply(api, request)` puts the rules in force through the module's own API after a snapshot is restored, for the number of rules and the projects asked for. Both get an `OrgApi` (`services/perf_dataset/policies.py`). Traceability's is `modules/traceability/perf_policy.py`; its test fails when a rule finds no record that meets it or none that does not, so a change to the rules changes the generators with it.

**Reports.** If your module reports on its records, declare `ReportDefinition`s
(§4g) rather than building routes, PDF/CSV code or a catalogue of your own. Name each
record through the context's code and tag helpers and list its type in `record_types`.

**Test it** the way every other change in this codebase is tested: a
backend test pinning your endpoints' behaviour (including the disabled/
non-entitled 404 case and, if you declared roles, the grant/composition
behaviour), and — if you have Tier A frontend — Storybook coverage plus a
Playwright end-to-end test, per this repository's standing testing
requirements. Put your module's own backend tests in `app/modules/<key>/
tests/`, colocated with the rest of your module's code (Compliance's own
`app/modules/compliance/tests/` is the worked example — a compliance-
module-plan.md Phase 11 follow-up moved its tests there from the flat,
shared `backend/tests/` directory) rather than the flat directory every
core (non-module) test lives in. This needs no `conftest.py`/`pytest.ini`
change on your part: `backend/conftest.py` (this project's pytest rootdir)
already registers `tests/conftest.py` as a plugin
(`pytest_plugins = ["tests.conftest"]`), so its fixtures (`client`,
`admin_token`, `org_id`, etc.) apply to your module's own test directory
automatically, the same as they do inside `tests/` itself — pytest's own
directory-based fixture cascade wouldn't otherwise reach a sibling
subtree like `app/modules/<key>/tests/` on its own, which is exactly why
that one small top-level file exists. If your tests need to exercise your
own migration's up/down behaviour directly (rather than just relying on
`test_schema_migrations_match_models.py`'s drift check), build your
`alembic.config.Config` via `tests.conftest.build_alembic_config()`, not a
bare `Config(...)` — it's the one that already calls `configure_alembic_
version_locations` for you, without which Alembic can't resolve `"head"`
(or any revision id) at all once more than one module's migrations exist
outside the core directory.

**Keep the module's files in the module.** Its Playwright specifications go in `tests/playwright/tests/modules/<key>/` and its sample data in `seed_demo.py` and `seed_e2e.py` behind `ModuleDefinition.seed_hooks` (or `no_seed` with a reason); `scripts/check_module_ownership.py` fails a file left outside (§4l26).

---

## Security model

This system opens a real, new trust boundary — code loading — and is treated
that way, not glossed over:

- **The trust boundary is "was deliberately installed."** First-party
  modules go through this project's own PR review. Third-party modules
  require a deployment operator to explicitly set `ALLOW_EXTERNAL_MODULES=
  true` and either `pip install` the package or point `EXTRA_MODULES_PATH`
  at it — an active, logged choice, not a default-on surface.
- **Sandboxing arbitrary untrusted code execution is explicitly out of
  scope.** The mitigation is the opt-in gate above, not a sandbox — the same
  boundary any Python plugin ecosystem (pytest, Flask) relies on.
- **That same opt-in also covers applying an external module's own database
  migration**, via `migrations_import_path` (§3 above) — not a second,
  separate trust decision, just the same "was deliberately installed" gate
  extended to schema changes rather than only request-time behaviour. A
  first-party module is exempt from this mechanism regardless of the flag:
  its schema changes always ship as a reviewed migration in the core image.
- **Path-scoping and approval-exclusion for MCP tools are mechanically
  enforced**, not trusted from a module's own manifest — see
  [§6](#6-module-contributed-mcp-tools) above. This gives a real guarantee
  for tools pointing at first-party endpoints; for a third-party module's
  *own* endpoints, the guarantee still ultimately rests on "was deliberately
  installed," the same boundary as everything else here.
- **Tier B tokens are narrowly scoped and can't escalate themselves** — see
  [§5](#5-frontend-integration-tier-a-and-tier-b) above.
- **Tier C is a materially bigger trust concession than either Tier A or
  Tier B, stated plainly rather than glossed over**: there is no build-time
  review (the code was never in this repo, unlike Tier A) and no sandbox at
  all (unlike Tier B's iframe) — a federated module shares the same origin,
  DOM, cookies, and live component tree as the host the instant it loads.
  The trust falls entirely to the deployment operator to review and vet any
  such plugin before enabling it. A `"federated"` manifest is mechanically
  restricted to modules discovered through the existing gated third-party
  pipeline — never a first-party one — but that pipeline's own gate
  (`ALLOW_EXTERNAL_MODULES`) is the *only* gate; there is deliberately no
  second, Tier-C-specific allowlist the way Tier B has one for `frame_url`.
  See "Tier C" [above](#tier-c--federated-a-genuinely-third-party-module-no-rebuild-required)
  for the full account.

For the full SOC 2 framing (which control-matrix gap this raises the stakes
of, and the specific policy-document changes this system committed to), see
[docs/plans/completed/compliance-module-plan.md](plans/completed/compliance-module-plan.md)'s "SOC2 /
Security Planning" section and
[docs/soc2/policies/](soc2/policies/access-control-policy.md).

### 4l27. Names a module registers

A module's names are read by people on every screen, so they follow one rule, stated in [docs/ux-style-guide.md](ux-style-guide.md) ("Pattern: names and labels") and checked by `backend/tests/test_module_names.py` (the registry) and `scripts/check_label_case.py` (the frontend registrations, run in pre-commit and the CI `docs` job).

| Name | Form | Example |
| --- | --- | --- |
| Navigation entry (`nav_label`) | Plural for a list of records, sentence case; a module's own name stands for the whole module | Pain points, Enhancement requests, Risk Management |
| Sub-component (`ModuleSubComponentDefinition.name`) | Plural for a list of records, sentence case | Stakeholder needs |
| Configuration and administration section, settings group, organisation resource section | Sentence case | Pain point types, Workflow settings |
| Role display name (`ModuleRoleDefinition.name`) | Subject then function, `Organisation` first for an organisation role, no abbreviation | Organisation Strategy Approver, Architecture Organisation Admin |
| Lifecycle state label | Sentence case; one wording per idea across record types | Under review, Rejected, Ready for decision, Requires reassessment |

A role's `role_key` follows `[org_]<subject>_<function>` and never changes once granted. A role whose subject is a group of reports names the module that owns them (Organisation Context & Strategy Reports Viewer), because a generic subject reads as a platform role. The record type's singular name (Pain Point) keeps its capitals in running text; only the labels above are sentence case.

### 4l28. Approval and comment notices

Every record type gets three notices without writing a sender, from one core service, `services/record_notices.py`. A type with its own notices names the reason in `LifecycleDefinition.notifies_itself` (change request, compliance assessment, traceability exception) and gets none of the generic ones; a registry test (`backend/tests/test_record_notices.py`) fails for a gated lifecycle that has neither.

```mermaid
flowchart LR
    M["check_move<br/>a forward move"] --> C{"classify_move"}
    C -->|"step before a gated state"| Q["after commit:<br/>approvers"]
    C -->|"gated or refusal state"| D["after commit:<br/>author and owners"]
    W["add_comment<br/>both comment services"] --> O["after commit:<br/>owners and subscribers"]
    Q --> N["notify()"]
    D --> N
    O --> N
```

| Notice | Type key | Sent when | Recipients |
| --- | --- | --- | --- |
| Approval requested | `record_approval_requested` | A move enters the step whose next step is a gated state on the path (Under review before Approved; the earlier step when a project turned the review off) | People for whom the type's own `entry_guard` accepts a move into the gated state, among the project's members and the organisation's administrators, except the actor and a creator whom approval separation bars |
| Decided | `record_decided` | A move enters a gated state on the path (approved) or one of `LifecycleDefinition.refusal_states` (rejected) | The record's creator and owners (users, and the members of groups), except the actor |
| Link change requested | `link_change_requested` | A person who may not change a link asks for it to be removed or confirmed (§4l45) | People who hold the Link permission on the page record's type and may open it, else the project's managers, except the requester |
| New comment | `comment_added` | A comment is added | The record's owners and its subscribers (users, and the members of watching groups; §4l29), except the author |

- **Who is told.** Only a person who may already open the record: the link graph's visibility rule (`ArtefactResolver`) for a project record, membership of the organisation (with the module on) for an organisation-owned one, which `services.record_notices` reads through `get_organization_artefact_summary`. The person who acted is never told. Owners come from the `owner` and `assignee` fields the module already declares as `PrincipalReference`s, so a group owner reaches every member (users and groups on parity); a type with no such field notifies only the creator and commenters.
- **When.** After the commit (`services.after_commit.defer`), in the job's own session: finding approvers asks the type's guard of each candidate, which costs statements in proportion to the project's people, and a write request does not pay it (the write ceilings count only the request). A move that rolls back sends nothing. Delivery is at most once, as for email. A baseline that moves many records (`services.lifecycles.moves_checked`) sends no per-record notice.
- **What a type declares.** Nothing for the generic notices, beyond what it already has: an `entry_guard` and `record_model` on its gated lifecycle, `PrincipalReference`s for its owner fields and a summary provider. Optional: `refusal_states` (off-path states that mean a refusal), `organization_entry_guard` (the guard for an organisation-owned record; without it nobody is asked to approve one) and `notifies_itself`.
- **An organisation-owned record** has no project, so the notification carries `Notification.organization_id`; the `record` target kind opens it at the module's `orgArtefactPaths` page, and a scoped token (which sees only project notifications) never lists it.
- **Not covered.** A record that goes from its first state straight to the gated state (every optional step off) has no request step, so nobody is asked. Risk acceptance is a gated state off the main path and is not a request.

### 4l29. Subscribers on every record

One `subscriptions` table and one set of routes serve every registered record type, core and module, with no per-module code.

```mermaid
flowchart LR
    T["Watching tab<br/>(DetailLayout, record passed)"] --> R["/projects/id/artefacts/type/id<br/>subscription, watchers"]
    R --> S["services.engagement<br/>subscribe, add_watching"]
    C["first comment by a person"] --> F["record_notices.<br/>subscribe_first_time_commenter"]
    F --> S
    S --> DB["subscriptions<br/>entity_type, entity_id, project_id or organization_id"]
    DB --> N["send_comment_notice<br/>owners + get_subscriber_ids"]
```

- **Routes.** Under `/projects/{id}/artefacts/{type}/{id}`: `GET /subscription` (the caller's state: `subscribed`, `can_manage_watchers`, `organization_id`), `PUT` and `DELETE /subscription` (any person who can open the record), `GET /watchers`, and `POST` and `DELETE /watchers` (project-settings management). A record the caller cannot open, or an unregistered type, answers 404. The requirement and change request routes keep their addresses over the same service.
- **Ownership.** `Subscription.project_id` or `organization_id` (exactly one) names the record's owner, with a cascade foreign key, so deleting a project or organisation removes its subscriptions and `remove_subscriptions_and_favorites_for_projects` removes a person's when they lose access (also by organisation, for records the organisation owns). `forget_record_comments` clears a deleted record's subscriptions. `entity_type` is a plain string validated against the registry, as `ArtefactTag.artefact_type` is.
- **First comment.** `queue_comment_notice` subscribes the author when they have no earlier comment on the record, in the comment's own transaction; a later comment never subscribes again, so an unsubscribe holds. A record the organisation owns is served the same way under `/orgs/{organization_id}/artefacts/{type}/{id}` (any organisation member follows and unfollows; an organisation administrator manages the watchers), and its organisation page passes `organizationRecord` to `DetailLayout`.
- **Recipients.** `engagement.get_subscriber_ids`: each subscribed user, and each member of a watching group who holds a role on the record's project, as they are when the notice is sent; the sender then keeps only people who may open the record. Existing commenters were not subscribed by the migration.
- **The tab.** `DetailLayout` draws it for every page that passes `record` and an aside (`useRecordWatching`); it reloads when the thread posts a comment (`utils/commentEvents`) because a first comment subscribes.

### 4l30. Decision Types are an organisation list a project can hide

The Decision Type list is a `TypeVocabulary` (`DECISION_TYPES`, kind `decision_type`), the same two-tier list Risk, Persona and Pain Point types use.

```mermaid
flowchart LR
    O["decision_type_definitions<br/>(organisation list)"] --> E["effective list<br/>(DECISION_TYPES.resolve_effective)"]
    P["project_decision_types<br/>override or project-only row"] --> E
    S["project_definition_suppressions<br/>(hidden defaults)"] --> E
    A["nearest ancestor's list<br/>(when the project has no rows)"] --> E
    E --> D["Decision.decision_type_id<br/>(a project_decision_types row)"]
```

- **Tiers.** The organisation's list is seeded for every organisation (`on_org_created`) and edited by an organisation administrator (`/orgs/{id}/modules/decisions/decision-types`, `register_org_vocabulary`). A project's rows rename, reorder or disable an organisation type (a passthrough row with `org_type_id`) or add a project-only type; deleting an organisation-backed row hides it (a `decision_type` tombstone) and `POST .../restore` shows it again. Both sets of routes are the shared registrars in `services/vocabulary_endpoints.py`.
- **Stored reference.** A Decision keeps a `project_decision_types` row id, so choosing an organisation type creates its passthrough row on first use (`resolve_decision_type`). The response carries `decision_type_name`; names are read in one statement (`decision_type_names`). A Decision keeps a type that is later disabled or hidden; only choosing a type re-validates it.
- **Nested projects.** `inherit_from_ancestors=True`: a child project with no rows of its own uses its nearest ancestor's effective list (**Decided by: Agent**, matching Action Types and the other vocabularies). Seeding is per organisation, so a project seeds nothing.
- **Approval policies.** The list is the record sub-type source (`subtype_of`): a type an approval policy names cannot be renamed, deleted or hidden.
- **Bundles and templates.** The project bundle's `decision_types` carries the project's rows and its hidden defaults, the organisation bundle carries the organisation list, and a list-shaped `decision_types` from an older bundle is imported as project-only types. A template project classifies `decision_types` as configuration, so a project created from it copies them.

### 4l31. Review dates on approved records

A record type that is reviewed on a schedule declares `ModuleDefinition.review_dates[type] = ReviewDateSchedule(closed_statuses=...)` and gets the date, the reviewer, reminders and the Review policy tab with no per-type column or code. Decisions, Strategies, Future States, Guiding Principles and Workflows declare it.

```mermaid
flowchart LR
    D["record_reviews<br/>type, id, review_date, reviewer, reminder stamps"] --> A["adapter_for(type, schedule)<br/>(ReviewAdapter)"]
    A --> E["services.review_engine<br/>daily sweep, due lists"]
    A --> P["Review policy tab<br/>(get_review_adapters)"]
    E --> N["record_review_due and<br/>record_review_overdue notices"]
    D --> X["record table column, project and<br/>organisation bundle, report field"]
```

- **Table.** One `record_reviews` row per record, keyed by type string and record id (the pattern of tags and placements); the owner is exactly one of `project_id` or `organization_id`; the reviewer is a principal (user or group); `due_notified_for` and `overdue_notified_for` hold the date each reminder was sent for, so a reschedule re-arms both.
- **Routes.** `GET`, `PUT` and `POST .../record` under `/projects/{id}/artefacts/{type}/{id}/review`, and the same under `/orgs/{id}/artefacts/{type}/{id}/review` for a record the organisation owns; `GET /projects/{id}/review-types` lists the types a project can give a date. A type without a review date answers `supported: false` to a read and 404 to a write.
- **Who may.** Changing the date and reviewer needs the authority to tag the type (`services.tags.can_tag`; an organisation administrator on an organisation page). Recording a review also admits the record's reviewer (a user, or a member of a reviewer group) and, for a record with no reviewer, the review policy's default owner. Each change is one audit event (`review_scheduled`, `review_cleared`, `review_recorded`) with the dates and reviewer kind and never the note.
- **Time shape.** The date is a calendar date, the person's own day: it is stored as a `date`, judged against `effective_today()` (the `X-Client-Date` header) when set or recorded, and the sweep compares it with the UTC date. A review policy's interval limits how far ahead the date may be. A recorded review stores when and by whom (a UTC instant) and a note of up to 500 characters.
- **Reminders.** `record_reviews.adapter_for` builds the `ReviewAdapter`; `services.review_engine` sends one "due" and one "overdue" notice per date to the reviewer, or, with none, the review policy's default owner, then the project managers (the organisation administrators for an organisation-owned record). A record in a `closed_statuses` state, or archived, is not reminded and is not on the due list. The notices name the record by its qualified code.
- **Surfaces.** The record header's tag row shows `RecordReviewChip` (date, Overdue badge, Record review, Change); an organisation page uses `RecordReviewControl`; a create form shows `ReviewField` inside `TagField` and `useCommitTags` sets the date once the record exists. The shared `review_date` column of `RecordTableProvider` exports and imports the date (a person or group reviewer travels in the project and organisation bundles, `record_review_entry` and `restore_record_review`), and the shared `review_date` report field prints and groups it.
- **Search.** The date is not a searchable text field, so no `SearchField` is declared. A deleted record removes its row (`forget_record_review`) and deleting a reviewer group clears the reviewer (`PrincipalReference` "record reviewers").

### 4l32. Compliance and Traceability reports

Compliance (`modules/compliance/reports_definitions.py`) and Traceability (`modules/traceability/reports_definitions.py`) declare `ReportDefinition`s like every other module (section 4g), so each report has a saved run, a layout widget, a report pack entry and a generated MCP tool.

```mermaid
flowchart LR
    D["Data layer<br/>reports.py, matrix_output, coverage, exception_views"] --> F["Download files<br/>PDF, Word, CSV: the Export on the screens"]
    D --> C["Collectors<br/>reports_definitions.py"]
    C --> R["ReportResult sections"]
    R --> S["Reports page, saved runs, layouts, packs, MCP tools"]
```

| Report | Slug | Scope | Tables (`parts`) |
| --- | --- | --- | --- |
| C1 Compliance assessment | `compliance-assessment` | project | `assessments`, `evidence`, `reviews`, `mappings` |
| C2 Compliance roll-up | `compliance-roll-up` | project and organisation (`compliance_manager`, every project) | `assignments`, `non_compliant`, `pending_approvals`, `expiring_evidence` |
| T1 Traceability matrices | `traceability-matrices` | project (`traceability_matrices` part) | one table per matrix, `matrix_<n>` (data-dependent, not embeddable) |
| T2 Traceability coverage | `traceability-coverage` | project (`traceability_matrices` part) | `types`, `rules`, `matrices` |
| T3 Traceability exceptions | `traceability-exceptions` | project (`traceability_exceptions` part) | `exceptions` |
| T4 Governance policy summary | `governance-policy` | project and organisation (`governance_org_manager`, every project) | `policy`, `profiles`, `exemptions` |

- **One data layer.** A collector calls the code the screens and downloads use (`collect_project_compliance_report`, `collect_org_compliance_report`, `matrix_output.export_result`, `coverage.type_coverage` and `matrix_coverage`, `exception_views.rows_out`), so a figure is computed once. The downloadable files keep their own writers (the compliance PDF's requirement cell is a multi-line narrative), and the screens' Export is unchanged.
- **Access follows the viewer.** Traceability collectors need `ReportContext.viewer_id` and return no rows without it. A matrix whose first column type the viewer may not read is left out and named in a note; coverage counts and exceptions cover only types the viewer may view.
- **Codes.** Evidence and exception codes go through `ReportContext.code`; the evidence row carries `unique_code` and `project_id` for it.
- **Documents.** A matrix is laid out with the document limits (5,000 rows, 40 columns); a larger one is left out with a note, not truncated.
- **Parameters.** A parameter that takes its choices from a provider (`matrix_id`) is a string, not a `uuid`, because the registry rejects both together.

### 4l33. Every module screen is opened by a specification

A module registers screens through `TierAModuleDefinition`: `routes` and `globalRoutes`, and the sections of the administration and organisation resource pages (`orgAdminSections`, `projectAdminSections`, `orgResourceSections`). `scripts/check_route_specs.py` (pre-commit, the CI `docs` job, `backend/tests/test_route_specs.py`) fails a registered screen that no specification under `tests/playwright/tests/` opens, so a screen cannot be added or moved without end-to-end coverage.

```mermaid
flowchart LR
    M["module.ts<br/>routes, sections"] --> A["Screen addresses"]
    S["Specifications<br/>goto, toHaveURL, expectScreenOpens"] --> V["Visited addresses"]
    A --> C{"Every screen<br/>visited?"}
    V --> C
    C -- "no" --> F["Fail: names the screen"]
    C -- "yes" --> P["Pass"]
```

- **Matching.** An address matches a screen segment by segment: a static segment must be equal and a screen parameter takes any interpolated segment, so a visit of `.../items/${id}` opens the detail screen and never `.../items/compare`. Optional trailing parameters may be absent. A literal that starts with an interpolation the file cannot resolve matches the tail of a route, and only for a specification inside the same module's directory.
- **A click-through.** A screen reached only by a click carries `route-spec: <address>` in its specification; an address no module registers is a finding.
- **A settings screen.** `expectScreenOpens(page, address, label)` (`tests/playwright/tests/modules/moduleScreens.ts`) opens a section, requires its menu entry to be the current page and fails on an API error status or an uncaught page error while it loads. A new section is added to the module's `settings-screens.spec.ts`.
- **Limits.** The check proves an address is opened, not what the specification asserts; a tab or `?view=` of a screen is not an address of its own.

### 4l34. Editors save through shared pieces

An editor that holds unsaved changes (the System Architecture diagram and state machine diagram editors, the Workflow Capture views, the overview editor) stores them through `hooks/useEditorAutoSave`, shows them through `components/AutoSaveStatus` and `utils/editorStatus`, reports a newer stored version through `components/EditorConflictNotice` and answers the Save key through `hooks/useSaveShortcut`. A module wraps the first in its own hook (`modules/architecture/useDrawingSaving.ts`); no module adds its own timer, draft store or notice. An editor whose save must be the person's own act (the report pack editor, the record grid) keeps its draft with `hooks/useEditorDraft` and takes the other pieces that fit. Every editor warns before a tab closes through `hooks/useUnsavedWarning` only. See the style guide's "Pattern: editor saving".

```mermaid
flowchart LR
    E["Editor hook<br/>signature, version, draftKey, save"] --> W["Module saving hook"]
    W --> A["useEditorAutoSave<br/>Auto-save choice, pause, save"]
    A --> R["useEditorDraft<br/>draft, kept or not"]
    P["Pack editor, record grid"] --> R
    R --> D["utils/editorDrafts"]
    R --> U["useUnsavedWarning"]
    W --> S["AutoSaveStatus + saveStatusLine"]
    W --> C["EditorConflictNotice"]
    K["useSaveShortcut"] --> W
```

### 4l35. Copy a record

A record is copied through one route per owner (`POST /projects/{id}/records/{type}/rows/{code}/copy`, and `/orgs/{id}/records/{type}/rows/{code}/copy`) and the MCP tool `copy_record`; a module adds no route. `services/record_copy.py` runs the copy inside one savepoint: the right to create the type, the source lookup, the copy, then tags and places (`carry_shared_parts`) and one `record_copied` audit event.

The engine makes the new record, copies what it owns, then carries tags and places, audits and commits. A copier supplies only what the engine cannot derive (`RecordCopier`):

| Declared | Effect |
| --- | --- |
| nothing, and a `RecordTableProvider.create` | The source's cells are read through the table's columns and passed to its `create`, so validation, numbering, the approval gate and audit are the type's own. |
| `RecordCopier.create(ctx, source, title, overrides)` | Makes the root record when the table has no `create` (a diagram, a change request) or the type's own create is the better path (a workflow). |
| `RecordCopier.copy_parts(ctx, source, copy)` | Copies the rows the record owns (a diagram's boxes and notes, a workflow's steps). |
| `RecordCopier.target` | The column a copy can be pointed at another record through (a change request's `requirement`, an exception's `record`); the request's `overrides` carry its value and the Copy row opens a dialog for it. |
| `ModuleDefinition.not_copyable[type] = reason` (core: `CORE_NOT_COPYABLE`) | Refused with the reason (HTTP 422); the columns response sets `can_copy` false. A reason is for a structural or safety limit, never for convenience. |

A type whose `create` adds starting content (a comparison's template) leaves it out when `RecordImportContext.is_copy` is true, because the copy takes that content from its source.

A registered type with none of a table `create`, a copier `create` or a reason fails `backend/tests/test_record_copy.py`. A copy never carries comments, links, subscribers, external references, review dates, approval or status, versions or attachments; it is a draft with a new code. The project bundle needs no change.

### 4l36. Standard end states: withdraw, abandon, reinstate, restart

Every record type that moves through states declares which of its own states are which standard kind (`LifecycleDefinition.state_kinds`, kinds from `STATE_KINDS`: `draft`, `under_review`, `approved`, `completed`, `withdrawn`, `abandoned`, `rejected`), and how an approved record changes (`ModuleDefinition.approved_change`, from `APPROVED_CHANGE_KINDS`). A state with no kind is in progress. A type with no end states declares nothing; a type that cannot be abandoned gives the reason in `ModuleDefinition.not_abandonable[type]`. `registry.end_states`, `state_kind`, `approved_states` and `get_approved_change` read the declarations; the governance engine (§4l15 to §4l17) and every list, badge, report and health reader use them instead of a state name, and lists open on the records whose state is not an end kind (completed, withdrawn, abandoned or rejected).

```mermaid
flowchart LR
    W["Working: draft, under_review, in progress"] -->|"abandon(reason)"| X["Abandoned"]
    A["Approved"] -->|"withdraw(reason)"| D["Withdrawn"]
    D -->|"reinstate (window)"| A
    D -->|"restart: a new draft copy with the links"| N["New draft"]
    X -->|"restart: the same record"| W
    R["Rejected"] -->|"restart: the same record"| W
    C["Completed"] -->|"reopen"| P["a state the type allows"]
```

| Part | Where | What it does |
| --- | --- | --- |
| Service | `services/withdrawal.py` | `withdraw`, `abandon`, `reinstate`, `restart`, `reopen`, `archive_record`: check the type's entry guard and `check_move`, call the type's own move through `StateAccess.move` (a type whose table has no `project_id` or `organization_id` names its project with `StateAccess.project_id`), write the `record_outcomes` overlay, announce the change to the modules and audit it once. A Restart of a Withdrawn project record makes a copy through `services/record_copy.py` and carries its links (`services/restart_links.py`), and names the copy as the Withdrawn record's successor. |
| Overlay | `record_outcomes` (`models/record_outcome.py`) | One row per record that is Withdrawn or Abandoned (`end_kind`): the reason (name and kind), the note, the successor, who and when. A named successor is also linked with the typed Supersedes link (`services/supersession_links.py`) for a pair a module seeds that link type for, once and in the same transaction; any other type keeps the successor here only. Read only while the record's state is an ending kind; erased with the record (`delete_outcomes`). |
| Routes | `routers/withdrawal.py` | `/artefacts/{type}/{id}/end-state`, `withdraw`, `abandon`, `reinstate`, `restart`, `reopen`; `/end-reasons` and `/reinstate-window` at both tiers. The released `archive` route keeps working: it abandons a working record (reason Other) and withdraws a record in force (reason Retired). A type adds no route. |
| Reasons | `EndReasonDefinition` (`services/end_reasons.py`) | A name over a closed kind (Withdrawn: `superseded`, `retired`, `revoked`; Abandoned: `not_needed`, `replaced`, `inactive`; `other` serves both), organisation default and project override through `TypeVocabulary`; a name never carries behaviour. A Revoked withdrawal needs a note. |
| Window | `services/withdrawal.py` | Days after a withdrawal in which Reinstate is offered, kept in `services/withdrawal.py` (`reinstate_window`): the shortest finite value of the organisation's, the nearest project's and a governance profile's applies (`0` never, no value no limit), else the default of 7 days. |
| Bundles | `services/bundle_outcomes.py` | `record_outcomes` travels in the project bundle on the link keys the other sections use; a template copy leaves it out. |
| Migration | one per module, `services/end_state_migration.py` | Old values to the normalised states and reasons, with a downgrade; a record carrying the archive flag becomes Withdrawn when it was ever approved and Abandoned when it never was. Legacy spellings stay accepted on input. |
| Frontend | `useEndStateActions`, `EndDialog`, `RecordHeader endState`, `RecordOutcomeNote` | The Withdraw, Abandon, Reinstate, Restart and Reopen rows of the actions menu, shown only where the server's end-state read allows them; a refusal appears in the dialog. |

A type that moves through the end-state service gives the person's right as its entry guard for the Withdrawn state, so a withdrawal is an approval act; an abandon asks the right the type's entry guard asks for the Abandoned state and has no approval gate, because nothing was in force. It never crosses an organisation, and an organisation reason name carries no behaviour. A type's own state function accepts `via_withdrawal` so the overlay and audit event are written once, by the service. A Workflow in a revision draft cannot be abandoned; Discard revision is that move.

No module declares an archive, unarchive or comment route of its own: the shared end-state routes and `routers/record_comments.py` serve every registered type. A rule a module applies when a record ends or returns (an element with live children cannot be withdrawn, a connection returns only when both ends are in use, a called workflow cannot be withdrawn) sits in the type's move function, so it holds on every path, and a side effect elsewhere sits in `on_artefact_changed` (Compliance evidence invalidates the approvals resting on it when withdrawn).

### 4l36b. Approving and withdrawing a record with its parts

A record made of other records (an Architecture diagram and the elements and connections it draws) can approve and withdraw its parts in the same action. A module declares `ModuleDefinition.lifecycle_parts[type] = LifecycleParts(parts, move)`: `parts(db, project, record_id)` returns the records that move with the record (`LifecyclePart`: type, id, code, title, state and the codes of the other live records that use it) and `move(db, user, project, part, state)` moves one part through the part type's own state function. No core file names a module; `services/lifecycle_parts.py` is the one engine.

```mermaid
flowchart LR
    A["Approve (cascade_parts)"] --> P["plan: parts in Draft or Under review"]
    P --> G{"every part allowed?"}
    G -->|no| X["403 or 409 naming the part; nothing changes"]
    G -->|yes| M["each part: entry guard, own move, version, audit event"]
    M --> S["record moves; one parts_moved event on the record"]
    W["Withdraw (parts)"] --> O["offered: approved parts no other live record uses"]
    O --> V["each chosen part withdrawn with the same reason and note, no successor"]
```

| Part | Where | What it does |
| --- | --- | --- |
| Engine | `services/lifecycle_parts.py` | `plan` (the preview), `approve_with_record` (parts reach the approved state, routed through intermediate states the type's path needs), `withdraw_parts`. Every step runs the part type's entry guard for the caller, so a part the person may not move blocks the whole action with a message naming it; the request is one transaction. |
| Route | `routers/lifecycle_parts.py` | `GET /projects/{id}/artefacts/{type}/{record}/lifecycle-parts?action=approve\|withdraw`; a record with no declaration has an empty list. The end-state read carries `has_parts`. |
| Requests | the type's status route (`cascade_parts`), `POST .../withdraw` (`parts`) | Both are opt-in; a client that sends neither behaves as before. Only the move to an approved state cascades. |
| Frontend | `useApprovalWithParts`, `ApproveWithPartsDialog`, `WithdrawalPartsList` (in `EndDialog`) | One confirmation lists the parts and offers "Approve with N parts" or "Approve ... only"; the Withdraw dialog ticks the offered parts and lists those kept in force. |

A part of another project or an organisation-owned part is never listed. A part another live record uses is approved with the record (it is the same record) but is never withdrawn with it; a request that names one is refused (409). The audit trail holds each part's own event and one `parts_moved` event on the record with the count and codes. Architecture: a block diagram's parts are the elements it places and the connections it draws; a state machine diagram's parts are its described element and that element's connections.

### 4l36c. Stale records: reminders and automatic abandon

A draft or a record under review that has had no activity for a number of days is reminded about once and, optionally, abandoned automatically. A policy row sets whole days before the reminder and, later, before the abandon, for one record type or for `*` (every type with a working state). It is set by the organisation (`OrganizationStalePolicy`), a project (`ProjectStalePolicy`, the nearest ancestor's rows when a project has none) and a governance profile (the Traceability module's `GovernanceStalePolicy`, handed to core through `LifecyclePolicy.stale`). The shortest value of each threshold wins, a project cannot lengthen a profile's, and with no row the policy is off. No core file names a record type: the sweep reads each registered lifecycle (`working_states`) and its search provider.

```mermaid
flowchart LR
    S["daily review sweep"] --> C["candidates: records in a working state past the reminder threshold"]
    C --> A["last activity: edits, versions, comments, links by a person; Still needed"]
    A --> Q{"idle for the reminder threshold?"}
    Q -->|no| N["nothing"]
    Q -->|yes, not yet reminded for this activity| R["reminder: notification to owners and approvers, optional System comment, reminder row"]
    Q -->|reminded at least one day ago and idle for the abandon threshold| B["abandon(system): Inactive, audit actor System, owner notified"]
    P["any person's activity"] --> A
    B --> X["Restart returns the record to a draft"]
```

| Part | Where | What it does |
| --- | --- | --- |
| Policy | `services/stale_policy.py`, `models/stale_policy.py` | Rows, validation (a type with a working state, the abandon later than the reminder, a type that can be abandoned, an organisation reason of the Abandoned kind), the merge of the three sources and the audited writers. |
| Sweep | `services/record_staleness.py` | `run_sweep` runs from `services.reviews.send_due_review_reminders` (the daily review sweep, no job of its own). Reads are bulk (a statement count independent of the records); a reminder row (`RecordStaleReminder`) holds the activity instant it answered, so any later activity re-arms the reminder, and an abandon needs a reminder for the same activity sent at least a day before. |
| Activity | `record_staleness.last_activity` | The record's own change instant, the audit events about it and its comments by a person, and the link events that name it. The System user's events, events with no actor and opening a record are not activity. |
| System user | `services/system_actor.py` | One reserved service user per organisation (`ServiceUserProfile.is_system`) created on first use: no password, token, sign-in or organisation role, hidden from member lists and the service user list; it acts for the reminder comment and the abandon. |
| Abandon | `services/withdrawal.abandon(system=True)` | The type's own move and audit event run; only its rights guard is skipped, since the policy is the authority. The audit event names the policy source, thresholds and idle days. A type that refuses is counted as skipped. |
| Still needed | `POST .../artefacts/{type}/{id}/still-needed`, `confirm_still_needed` | A row of the actions menu for the right to abandon the record, its creator or an owner; counts as activity. The end-state read carries the record's `stale` standing. |
| Routes | `routers/stale_policy.py` | `GET`/`POST`/`DELETE` `.../stale-policy` for an organisation and a project, and a profile's `POST`/`DELETE .../lifecycle-stale`. |
| Bundles | `services/stale_policy_bundle.py` | The organisation and project bundles, a template copy and profile export and import carry the rows; reasons travel by name. |
| Health | `traceability/health.py` | `StaleFigure` per record type: records past the reminder threshold and past the abandon threshold, shown only for types the viewer may read. |
| MCP | `services/mcp_core_stale_tools.py` | The vocabularies `stale_policy` and `organization_stale_policy` (and the Traceability `profile_stale_policy`) and the tool `confirm_still_needed`. |

Time shape: every instant is a past instant in UTC and a threshold is a whole number of days added to one, so no calendar date, timezone or `effective_today()` is involved. A reminder or an abandon notification is never audited with a person as actor. The decisions are in `docs/decisions.md`.

### 4l37. Links to records that left force

When a record enters a Withdrawn, Rejected or Abandoned state, every typed link that points at it is **marked for review**: the link carries a nullable mark (the end that left force, why, the state entered, when). One path marks: `services.lifecycles.check_move` calls `services.link_review.after_move` for every state move, and `services.withdrawal.archive_record` calls `after_archive_change`. A Completed record does not mark. A link whose type has a dedicated endpoint (Supersedes) and an untyped structural link is never marked. A link made to a record that has already ended is marked at creation (`mark_new_link`); a record that returns to force (Reinstate, Restart, unarchive) clears its marks, and a link whose other end is still out of force keeps the mark for that end. A named successor of a Superseded record is exempt from the mark of that withdrawal.

```mermaid
flowchart LR
    M["Record leaves force"] -->|"check_move or archive"| K["Links marked"]
    K --> N["Owner and project managers told"]
    K --> P["Policy row for the dependant"]
    P -->|"review_required"| B["Approval, baseline and forward move refused"]
    P -->|"not_valid"| R["Rule sets the link aside"]
    K -->|"Confirm, Replace or Remove"| C["Mark cleared, audited"]
    M -->|"Reinstate or Restart"| C
```

| Part | Where | What it does |
| --- | --- | --- |
| Mark | `artefact_links.review_end/review_kind/review_state/review_marked_at` | Four nullable columns with a constraint that they are all set or all empty; a partial index lists the marked links. |
| Service | `services/link_review.py` | Marks and clears in one statement per end, defers the notice through `after_commit`, reads the policy (`policy_for`, `effect_for`) and serves the bundle mark (`mark_to_bundle`, `restore_mark`). |
| Policy seam | `GovernanceSeam.LINK_REVIEW`, `LinkReviewPolicy` (`modules/seams.py`) | A resolver contributes rows of `(record type, link type) -> review_required, not_valid, notify`; with no row the link is marked and the owner and project managers are told, and nothing is refused. |
| Policy tables | `governance_link_review_policies` (traceability) | Profile rows and project rows, replaced as a whole list; a project with no rows follows its nearest ancestor; an organisation controls whether a project defines its own (`link_review` definition kind). |
| Check | `traceability:links_reviewed` | A baseline and approval check that refuses a record with a marked link a `review_required` row names; added to every check set when any row requires review. |
| Rules | `rule_evaluation._leaf_counts` | A marked link a `not_valid` row names is set aside (`LeafResult.set_aside`); an archived far record counts unless the policy sets it aside. |
| Graph | `services/link_graph.py` | Each edge carries `review` (kind, state, ended side, the visible successor); `review_count` includes marked links to records the viewer cannot open and `hidden_review_count` counts them without naming them. |
| Actions | `services/link_authoring.py`, `routers/artefact_links.py` | Confirm (clears the mark), Replace (a same-type, same-direction link to another record, the old one removed) and Remove, each audited. |
| Health | `link_review_health.PROVIDER` | The count of links still to review. |
| Frontend | `ArtefactLinksPanel`, `LinkReviewNote`, `ProfileLinkReviewTab`, `ProjectLinkReviewPanel` | The "Review required" pill and the row menu, the header note, and the profile and project policy screens. |

A type needs nothing to take part: the mark is on the polymorphic link, keyed by the registered type strings, and the state kinds the type already declares decide when it marks.

### 4l38. Required modules and configuration checks

A governance profile (or a project) can say that a project must have a **module** on or must pass a **configuration check**, each at a level (Note, Warning, Blocking; stored as `informational`, `warning`, `required`). Two generic extension points carry it, so no core file names a module:

- `ModuleDefinition.module_demands` (`ModuleDemandProvider`): a module contributes the modules and parts a project's policy asks to be on. The registry merges every module's demands into the hold it already applies (`project_module_hold`). A demand is **binding** or not: a module row of an Enforced profile, a `lock` row and a Blocking rule are binding, so only those keep the module on and lock its switch; every other source is reported ("module not enabled") and, at Required, refuses a baseline.
- **What a rule needs is a demand too.** `rule_needs.demands_of` works out, from the rules in effect, the modules and sub-types a Blocking rule cannot be met without (binding, as a `lock` row) and what a rule only recommends (listed as `rule_demands` for a person to add). It is never stored, and a provider of demands asks for module state through `registry.is_on_with_hold`, never `is_module_enabled`-with-holds, which would ask it again.
- **A row of kind `type`** requires a record type to offer a sub-type by name (`key` the record type, `sub_component` the name). `services/record_subtypes.py` finds the list by record type (every `TypeVocabulary` with a `subtype_of` registers itself) and `ensure` enables, restores or adds the entry. A list's rename, removal, hiding and disabling ask `validate_subtype_removal` and `ModuleDefinition.validate_subtype_disabling`, so a sub-type a policy keeps stays.
- `ModuleDefinition.configuration_checks` (`ProjectConfigurationCheck`): a check on a project's configuration (`check(db, project)` returns failures), with a formal name, an optional sub-component and the audit entity types that make a stored health snapshot stale. It is separate from `BaselineCheckProvider` and `HealthProvider`, which stay record-shaped. The registry names a check `module:key`.

```mermaid
flowchart LR
    ROWS["governance_configuration_requirements (profile or project)"] --> RES["PolicyResolver: strictest level, sources named"]
    RES --> EV["configuration_requirements.evaluate"]
    CH["configuration_checks of each module"] --> EV
    EV --> ST["met / not_met / module_off / unavailable"]
    ST --> HP["HealthProvider figure"]
    ST --> BL["baseline.configuration_failures (Required): stage and manual baseline refused"]
    ROWS --> DM["module_demands: Enforced profile = binding hold, others = warn"]
```

| Part | Where | What it does |
| --- | --- | --- |
| Rows | `governance_configuration_requirements` (traceability) | A row names a kind (module, check, setting or type), a key, an optional part and a level; owned by a profile or a project, replaced as a whole list; a child project with no rows follows its nearest ancestor; an organisation controls project rows through the `configuration_requirements` definition kind. |
| Evaluation | `services/configuration_requirements.py` | Resolves each row to a state; a module that is off is `module_off`, never skipped; a check no module provides is `unavailable` and neither counts nor refuses; failures name records by code and are returned only to a caller who manages the project's governance. |
| Baseline | `services/baseline.py` (`configuration_failures`) | Required rows that are not met or whose module is off refuse a stage or manual baseline, with the check key `configuration:<kind>:<key>`; preview lists them. |
| Module switches | `services/module_use.py` | `kept_on_by` includes binding demands; `required_by` names the other sources, shown on the project's switches and in the organisation's switch-off warning. |
| Registered checks | `compliance:standard_assigned`, `workflow_capture:diagram_present` | One file in each owning module (`configuration_checks.py`). |

A module adds a check by registering `configuration_checks`; it needs no edit to Traceability. Because a registered check can be asked for in a project where its module is off, its message is the module's name and "is not enabled in this project".

### 4l39. Profiles force and set project configuration

A requirement row can also **apply** a value to the project or **lock** it. A third kind, `setting`, names a project setting a module registers through a generic extension point: `ModuleDefinition.configuration_settings` (`ProjectConfigurationSetting`: key, name, value type, `read`, `write`, choices, an `ordered` flag, an optional sub-component and an optional `check_only_reason`). The settings of core (terminology, default scoring model, AI approvals) are listed in `services/configuration_settings_core.py`, and the registry merges both lists, so no core file names a module.

| Row field | Meaning |
| --- | --- |
| `enforcement` | `check` reports a mismatch; `apply` writes the value once; `lock` writes it and keeps it (the project's own edit that falls short is refused). A check row is always `check`. |
| `value` | For a setting: text (a choice), a sorted list (a set) or a mapping of text. |

```mermaid
flowchart LR
    ROWS["Rows: profile (settings, modules, checks)"] --> MG["Merge per setting"]
    MG --> RC["configuration_enforcement.reconcile_project"]
    TR["Profile save, project create, move, attach, import, scheduled reconcile, Apply now"] --> RC
    RC --> WR["setting.write (audited)"]
    WR --> MK["configuration_applications marker"]
    PR["Project's edit route"] --> LK["require_locked_values_held"]
    LK -->|"below the lock"| ER["409 naming the profile"]
```

- **Merge.** No source relaxes another: an ordered choice takes the stricter value, a set the union, an unordered choice and each mapping entry the first source (Enforced profiles first, then by name). A project that holds a stricter value than the lock keeps it.
- **Turn on once / Set once** (`apply`). The marker holds the last value written; a later change by the project is kept and the status reports the difference. A changed required value, or Apply now, writes again.
- **Lock.** Each editing route of a registered setting calls `require_locked_values_held(db, project, "<module>:<key>")` after the write and before the commit; the screen reads `GET /projects/{id}/configuration-locks` and shows the field unavailable with the profile as the reason (`SettingLockNote`).
- **Rights.** Only a profile owns setting rows. An actor without the right to change the setting applies nothing; a module is switched on only with a person as the actor. A setting that decides who may approve is check only.

### 4l40. Refusing a link when it is made

A generic link is refused when it would break a Required traceability rule. The core seam is `GovernanceSeam.LINK`: a module registers a `PolicyResolver(seam=LINK, resolve_project=...)` that returns a `LinkGuard(before, refusal)` (`modules/seams.py`), with an optional `may_apply` that answers from one statement whether any rule of the organisation could refuse a link. `services/link_gate.begin` asks each project that holds an end of the link (`ProposedLink`), `create_link_for_artefact` makes the link inside a savepoint, and `LinkGate.assert_allowed` raises 409 with the guard's `LinkRefusal` (a message and the keys and counts for the log). Core names no module.

```mermaid
flowchart LR
    CL["create_link_for_artefact"] --> B["link_gate.begin: guard.before (counts without the link)"]
    B --> S["Savepoint: create_link (flushed)"]
    S --> A["assert_allowed: guard.refusal (counts with the link)"]
    A -->|"refusal"| R["409, savepoint rolled back, one log line"]
    A -->|"none"| K["Link kept, review mark, audit event"]
```

- **The Traceability guard** (`link_guard.py`) judges the records at the two ends through `status.record_statuses(only=...)`, so a rule's scope, exceptions, link review policy and cross-project counting are the status views' own. It refuses when a rule is enabled, not hidden, Required and has `refuse_link` on; the rule is unmet with the link; a requirement with a maximum counts more records with the link than without it; and no approved exception covers the record.
- **Per-rule option.** `governance_traceability_rules.refuse_link` (migration `0248`) is `false` for every row that existed, `true` for a rule created through the API or the MCP tools without the field, and `false` for a rule imported from a file that has no such field (a file written before the option existed). Policy files, setup files, bundles and the Traceability MCP tools carry it.
- **Which writers.** Every writer that calls `create_link_for_artefact` (the Links panel, the API, bulk add, MCP, Make independent, the Architecture allocation and Workflow related-records writers). A writer that calls `relationships.create_link` directly (dedicated links, change request approval, bundle, project and template import) replays or restores links already accepted and is not refused.
- **Record.** A refusal changes nothing, so it has no audit event; one application log line (project, link type, record types, rule id, count and maximum) is written unless `LINK_REFUSAL_LOG_ENABLED=false`.

**Refusing a change of status.** A rule with `refuse_move` also refuses a forward move of a record that does not meet it, into the states of `refuse_move_states` or into any. The traceability check is a `BaselineCheckProvider` with `at_moves` and `runs_at_moves`: the second lets a check ask to run at a move by its own settings, whatever the baseline policy. `BaselineCheckContext.target_state` carries the state being entered, and the record is judged as if it already held it. `services.lifecycles.check_move` is the one caller, so every type is covered; a backward or ending move does not call it.

### 4l41. Choosing a project's modules when it is created

`POST /projects` accepts `modules` (`{module key: {enabled, sub_components: {part key: bool}}}`, `ProjectCreateModuleChoice`). The route copies the template's switches and the organisation's defaults as before, then `module_switches.apply_creation_choices` applies the choices through `set_project_module` and `set_project_subcomponent`, in the create transaction, so the floor of the organisation (400), a hold (409), an unknown key (404) and the audit event per switch are those of the Modules administration screen, and a refusal rolls the whole create back. A choice equal to the starting state is skipped. The creator must pass `can_manage_project_settings` on the new project (403 otherwise).

`POST /projects/creation-modules` (`services/project_module_listing.creation_modules`) gives the New project dialog its rows without a project: it builds a stand-in project (organisation, parent, the template's switches, the organisation's defaults) inside a savepoint, reads it through the same builders as an existing project (`project_module_out`, `project_subcomponent_out`, so holds, requirements and blocked parts are the real ones) and rolls the savepoint back. It returns `can_choose` (an organisation administrator, a blank project's creator, or the creator of a template that has no manager or that they manage) and the modules the organisation has on.

```mermaid
flowchart LR
    UI["New project: Modules step"] -->|"organisation, template, parent"| PV["creation-modules"]
    PV --> SP["Savepoint: stand-in project + template switches + defaults"]
    SP --> RD["Rows as for a project"]
    RD --> RB["Rollback"]
    UI -->|"modules: only what changed"| CR["create_project"]
    CR --> AP["apply_creation_choices"]
    AP -->|"refused"| X["Create rolled back"]
```

- **Not shown.** A module the organisation has off or is not entitled to is omitted, as on the project's Modules screen. A hold that only the template's own records would create is not in the stand-in, so the create request is the authority: it refuses the switch and the dialog shows the message.

### 4l42. Page groups: one rail entry and one tab strip for related lists

A navigation entry (`ModuleFrontendManifest.nav_group`, `ModuleNavEntry.group`) may name a `NavGroup(key, label, order)`. Entries that share a key, from one module or from several, are one rail entry named `label`; the members' list pages share a tab strip in `order`. Each member keeps its own route, list, detail page, code and links, so a group changes only how its lists are reached. A core file names no module: the rail and the strips are built from the enabled-modules list (`frontend/src/modules/navGroups.ts`).

```mermaid
flowchart LR
    M1["Module A: entry, group Decisions order 0"] --> G["Group Decisions"]
    M2["Module B: entry, group Decisions order 1"] --> G
    G --> R["One rail entry: opens the first member in effect"]
    G --> T["Tab strip on each member's list page"]
```

- **In effect.** A member counts while its module is on for the project and its sub-component is not off. With two or more members in effect the rail draws one entry and each list page draws the strip (`useNavGroupTabs`, passed to `ListPageLayout` as `tabs` and `contentProps`). With one, that member is an ordinary entry under its own name, with no strip.
- **Keys.** The rail entry keeps the item key of the group's first declared member, so a saved rail layout that placed that member still places the group; a layout entry of another member is dropped. The group is named `group:<key>` in the navigation names (`services/nav_labels.py`), listed only while two or more members are in effect; a member is named by its route and the name titles its tab and page.
- **Declarations agree.** `registry.nav_group_problems` fails (`backend/tests/test_nav_groups.py`) a key with two labels or two members in one `order`.
- **Groups declared.** Decisions (Decisions, Open questions: two modules) and Strategy (Strategies, Guiding principles). Pain points are not grouped.
- **No All tab.** A mixed list over several record types would need a cross-module list extension with the paging, sort, filter, export and import every list has; none exists, so no group has one (`docs/decisions.md`, page groups).

### 4l43. Merging one record type into another, and Strategy types

A module that folds a record type into another keeps one record table and one registered type: the old type becomes a **type** of the surviving one, held on the record's version (a Strategy of the type Future state). Four pieces make it generic.

```mermaid
flowchart LR
    M["Migration"] --> C["Copy rows with their ids"]
    C --> R["services/record_type_merge: retype shared tables"]
    R --> K["config_merges: never-looser configuration"]
    K --> A["Audit event per organisation or project"]
    D["ModuleDefinition.retired_artefact_types"] --> I["Input resolves the old name: links, filters, rules, bundles"]
```

- **Retyping shared tables.** `services/record_type_merge.py` lists every table keyed by a type and a record id (`ID_RETYPES`) or by a type name alone (`NAME_RETYPES`, each with a conflict rule) and changes the type string; ids are kept, so no row is remapped. `tests/test_record_type_merge.py` fails for a column that holds a type name and is not listed.
- **Configuration never loosens.** Where both types had a setting, the merged row is the stricter one: a union of required fields, an intersection of exemptions and of allowed link types, an OR of separation and link-review flags, an intersection of disabled states, the shorter review interval and longer lead. Each tightening is one audit event for its organisation or project.
- **Retired names.** `ModuleDefinition.retired_artefact_types[old] = RetiredArtefactType(into, subtype)` makes every place that reads a type name from input (a link, a rule, a filter, a baseline, a bundle) resolve the old name through `registry.resolve_retired_type`; the name is never produced on output.
- **A type list as a vocabulary.** The Strategy type list is a `TypeVocabulary` (`services/type_vocabulary.py`): an organisation list a project can hide from and add to, inherited by child projects, with a `code_prefix` extra column. A record's code uses the prefix of its type when it is created (counter `strategy:PREFIX`) and never changes when the type does. A report or list filter compares a type by `strategy_types.type_key(name)`, so a renamed type keeps its filter value.
- **A type's own column.** A `TypeVocabulary` extra column that the shared name, prefix and text fields cannot edit gets a column in the panel: `OrgTypeVocabularyPanel` and `ProjectTypeVocabularyPanel` take `columns(reload)`, for example a button that opens a dialog. A project's entry lists in `own_extras` the extra columns it holds a value of its own for, so the dialog can tell an inherited value from an equal one. Options comparison types use both for their template.
- **A project's own value that the organisation still constrains.** `combine_extra(column, own, organization_value)` on a `TypeVocabulary` gives the value in effect where a project has one of its own; without it the project's value replaces the organisation's. It runs on read, so a later change of the organisation's value reaches the project, and nothing is written to the project's row. A comparison type uses it to keep the criteria the organisation enforces in a project's own template.

### 4l44. Interface coverage: every operation has a screen or a stated reason

`scripts/interface_coverage.py` compares the backend with the frontend and writes `docs/interface-coverage.md` (and `.json`, the screens the report names). A module declares what has no screen where its code is, never in the script.

```mermaid
flowchart LR
    API["OpenAPI operations, owner module from the endpoint package"] --> V["Verdict per operation"]
    FE["interface_scan: API calls of files reachable from main.tsx"] --> V
    D["ModuleDefinition.no_screen / interface_gaps; core table"] --> V
    V --> R["Reachable | Not for people | Known gap | Gap"]
    R --> G["test_interface_coverage: Gap and stale declaration fail"]
    R --> W["Playwright walk opens each named screen"]
```

- **Declarations.** `ModuleDefinition.no_screen[key]` gives the reason an operation is Not for people (a probe, a callback, a machine route); `interface_gaps[key]` names a Known gap and its owner. The key is `METHOD /path` (glob allowed), `LIFECYCLE <type>` for a state path with no record-page move, or `FIELD <operation>#<field>` for a settings field no screen sends. Core entries are in `services/interface_declarations_core.py`; a module's are in its own `interface_declarations.py`.
- **Tiers.** A match is `exact`, `literal` (a path literal in a file with calls), `catalogue` (a route the server lists and the screen follows, such as reports), `dynamic` or `suffix` (a base path held in a value the scan cannot resolve, accepted only inside the owning module). The scan is static and heuristic: a client built by a factory (`buildRecordApi(base, segment)`) resolves to the path of every base its callers pass, however many factories are chained, but it cannot follow a URL held in an object property or built from server data, so an undeclared Gap is `unreferenced` (no frontend text names the route) or `unresolved` (named, no call resolved) and is confirmed in the running application.
- **Checks.** `--check` fails an undeclared Gap, a declaration that matches nothing and a declaration a screen has since overtaken. The browser walk `tests/playwright/tests/interface-coverage-walk.spec.ts` opens each screen the report names for the role it gives and fails on a server error, and on a request for a read that a `no_screen` entry says only API and agent clients make (`READS_FOR_CLIENTS`), so such a declaration is confirmed in the running application. A Known gap is a missing control with an owner; a route whose reachability is merely unconfirmed is not a valid state, it is confirmed and then declared Not for people, retired or built. Run `python scripts/interface_coverage.py --write` after a change to routes or screens.

### 4l45. Asking the Link holders to remove or confirm a link

A person who may not change a link (a default role on an approved requirement, or no Link permission on the record's type) asks the people who can, through `POST /projects/{id}/artefacts/{type}/{id}/links/{link_id}/request` (`services/link_requests.py`).

```mermaid
flowchart LR
    G["link-graph: can_link, link_blocked_by"] --> M["Row menu: Request removal, Request confirmation"]
    M --> Q["request_link_change"]
    Q -->|"change_requested"| A["Audit event in each project the link touches"]
    Q --> D["after commit: send_link_request_notice"]
    D --> H["Holders of the Link permission, else project managers"]
```

- **Checks.** The record and the link are visible to the person; a removal names a typed link whose type has no dedicated endpoint; a confirmation names a link with a note or a review mark; the reason is 1 to 500 characters. A person who may change the link directly (the Link or Manage permission, or a default role on a record whose ends are not approved requirements) is refused with 409, so a request never replaces an available action. No other right is needed: a person who can see a wrong link can say so.
- **What is stored.** Nothing but the audit event (`action: change_requested`, `requested`, `reason`) and the notifications. The request is not tracked as pending; a Link holder acts through the ordinary remove and confirm routes.
- **Recipients** are found after the commit: project members and organisation administrators who hold `link` or `manage` on the type and may open the record; when none do, the project's managers who may open it. A far end a recipient may not open is not named.
- **The graph** tells the panel why direct change is unavailable (`link_blocked_by`: `approved` or `permission`), which it shows in the menu beside the request rows.
- **Change requests.** A `remove_link` change request names any same-project typed link that touches the requirement, not only a link to another requirement; a link with a dedicated action is refused. The change request carries `proposed_link_label`, the link as its reader sees it. Confirmation is never part of a change request.
- No MCP tool is added: a request is addressed to people, and `confirm` and `replace` have none either.

### 4l46. Refusals that name the blocking records

Every governance refusal (an approval, a status move, a baseline, a link) has one 409 body built by `services/refusal_detail.refusal_body`.

```mermaid
flowchart LR
    R["Rule evaluation: LeafResult.blocking"] --> F["BaselineCheckFailure.blockers / LinkRefusal.blockers"]
    F --> B["refusal_body (RecordNamer: records the person may open)"]
    B --> C["ApiClient publishes the refusal"]
    C --> N["RefusalNoticeHost: RefusalNotice with BlockingRecords"]
    R --> S["Record status view: blocking, hidden_blocking"]
```

- **Body:** `{message, headline, kind, failures: [{check_key, check_name, artefact_type, artefact_id, code, message, record, blockers[], hidden_blockers}]}`. `message` keeps the plain text for clients that print it (`message_of`, `prefixed`).
- **Seams:** a module reports blockers through `BlockingRecord` on `BaselineCheckFailure` and `LinkRefusal` (`modules/seams.py`); core never names a module's record type.
- **Readable records only:** `RecordNamer` resolves names through `ArtefactResolver` for the acting user; others are counted in `hidden_blockers`. At most 10 blockers per rule (`MAX_BLOCKING`) and 200 named per refusal.
- **Cost:** names are read once for all blockers, so the statements of a refusal do not grow with the blockers.

### 4l47. The governance overview

The first page of a project's Governance group lists every governance setting with its source, lock and the people who can change it (`modules/traceability/governance_overview.py`, `GovernanceOverviewPanel`).

```mermaid
flowchart LR
    S["Each setting's own resolver (policy, rules, lifecycles, end reasons)"] --> B["build_overview: one row per setting"]
    H["services/permission_holders.find_holders"] --> B
    B --> A["GET governance-overview"]
    A --> P["GovernanceOverviewPanel: rows open the setting"]
    V["GET profiles/{id}/in-project"] --> PP["ProfilePolicyPanel: read-only profile view"]
    P --> PP
```

- **Rows come from the same resolvers as the screens,** so the overview cannot disagree with a setting's own page. A row is a `_Spec` (key, name, area, sub-component, reader); a row whose sub-component is off is omitted.
- **Sources** use one vocabulary: a profile's name, `project`, `ancestor`, `organisation`, `default`. A profile contributor kind maps to its row through `PROFILE_KIND_ROW`; a registry test fails a contributor with no row.
- **People who can change a setting** are found by `find_holders(db, candidates, holds)`: active users in display-name order, ten names then a count, over at most 300 candidates (`complete=false` means "at least"). Only display names leave the server, and only to a caller who may see member roles in the project whose holders are named (`may_see_holders`, over `services/member_role_visibility`); anyone else receives the right with `names_hidden` and no search is run.
- **The profile view** is available to any member of a project the profile reaches, shows what it does for that project and nothing about its targets or exemptions elsewhere; a profile that does not reach the project is 404.

### 4l48. Combined page reads

A page asks the server for its shell, its project and its shared record panels in three combined reads, and its components
still request each part by its own address.

```mermaid
flowchart LR
    P["Page opens"] --> S["GET me/page-shell"]
    P --> J["GET projects/{id}/page-shell"]
    P --> R["GET projects/{id}/artefacts/{type}/{record}/page-panels"]
    S --> K["api/primedReads: parts by address"]
    J --> K
    R --> K
    C["Component: api.get(its own address)"] --> K
    K -->|"held"| A["Answered without a request"]
    K -->|"missing"| O["Ordinary request"]
```

- **Server:** `services/combined_reads.py` holds the parts, a fixed list. Each part runs through its own route with the caller's credential, so its permission check, gate and response are those of the separate request. A part that does not answer 200 is left out. The parts share one database session and the per-request lookups.
- **Client:** `api/primedReads.ts` answers a component's request from the part. Any write and any change of session drops every part; a part marked `live` (notifications, record status) answers only the requests that waited for it.
- **A module's part:** declare `ModuleDefinition.shell_reads` or `record_page_reads` (`PageRead(path, query, live, artefact_types)`) and the same address in `TierAModuleDefinition.shellReads` or `recordPageReads`. Do this for a read every page or every record page makes, never for one that only the module's own page needs.
- **Guards:** `tests/playwright/tests/page-requests.spec.ts` holds the number of requests of each record page and fails when a combined part is requested again on its own; `backend/tests/test_combined_reads.py` compares each part with its own route and its statements.

### 4l49. Background files and heavy work

Two mechanisms keep large work from slowing pages: a queue for files too large to wait for, and a limit on how many heavy
operations one organisation runs at once.

```mermaid
flowchart TD
    A["Route, after its permission check"] --> B{"A file too large<br/>to wait for?"}
    B -->|yes| Q["Queue: a generated_reports row<br/>of a BackgroundJobKind"]
    B -->|no| H["heavy_work.begin(organisation, kind)"]
    H -->|"a place is free, or none is limited"| R["Work, then the response"]
    H -->|"none within 5 s"| X["429 with Retry-After"]
    Q --> C{"Does the organisation<br/>have a place?"}
    C -->|yes| J["app.job_worker runs the job"]
    C -->|"no: wait"| C
```

- **A background file.** Declare `ModuleDefinition.job_kinds` with a `BackgroundJobKind` (`modules/seams.py`; core kinds in
  `services/export_jobs.py` and `report_run_jobs.py`): `run` produces the file as the requester, `may_access` is asked when the
  job runs and again at each download, `again` repeats an expired or failed request. The queue supplies the account and
  organisation checks, turn-taking between organisations, the deadline, the organisation's storage limit, storage, retention, the notification, the page at
  `/report-runs/:id` and, for an `audited` kind, the audit events. Never add a second queue or loop.
- **A process that dies.** A job reports that it is alive; one that has stopped reporting is marked failed and the person is
  told. A process asked to stop puts its job back in the queue.
- **Heavy work.** A route that exports, imports, builds a report or judges every record of a project calls
  `services.heavy_work.begin(organization_id, "<kind>")` on the line after its permission check. A handler that does such work is
  a plain `def`, so it runs in a thread and does not hold the event loop. `backend/tests/test_heavy_work.py` fails for a route of
  that shape with neither the call nor a reason.
- **The unit** is one operation at work, about one processor core. The limit is the organisation's own, "no limit", or the
  server default, read when the work starts.

---

### 4l50. What a project expects of a record, and creating a record with its links

Two core routes serve every record type, so a type adds no code for either.

```mermaid
flowchart LR
    E["GET .../artefacts/{type}/expectations"] --> S["services/record_expectations"]
    S --> P["ModuleDefinition.record_expectation_providers<br/>of each module in effect"]
    C["POST .../artefacts/{type}<br/>{fields, links}"] --> R["services/record_create"]
    R --> T["The type's own create route"]
    R --> L["services/link_authoring,<br/>once per link"]
    T --> X["One commit, or none"]
    L --> X
```

- **Expectations** are merged Blocking first. The caller needs `view` on the type and must be able to read the record. A provider only reads, and never names a record the viewer may not open. Traceability & Governance registers two: its rules, and the baseline policy's required fields (`modules/traceability/record_expectations.py`).
- **Creating with links** runs the type's own create route through `services/route_call.py` with the caller's credential, then makes each link through `services/link_authoring.py`, the path of a link made on its own. Both run inside `database.hold_commits`: a commit becomes a flush, and one commit stores the record and every link. A refusal rolls everything back, names the link and its reason, and drops the notifications queued for the commit.
- **The route is never chosen by the client.** `create_routes()` is built from the declared create tools; an unknown type is 404. Permission checks, gates, validation and audit events are those of the separate requests.
- A create route must therefore open no session of its own and must send outbound work through `services.after_commit.defer`.

---

### 4l51. A role that another module's role also carries

A module may let the holders of another role also hold one of its own, under a setting. It declares a `ModuleRoleLinkDefinition` in `ModuleDefinition.role_links`: a key, the wording of the setting, the source module by key, what the source roles are called together, and `(role, source role)` pairs. Decision Management links `comparison_lead` to `decision_owner` and `comparison_approver` to `decision_approver`.

```mermaid
flowchart LR
    G["Grant of the source role<br/>(person or group)"] --> S["services/role_links"]
    P["Setting in effect:<br/>project, nearest ancestor,<br/>organisation, default"] --> S
    M["Both roles in effect<br/>in the project"] --> S
    S --> R["services/rbac:<br/>holds the linked role"]
```

- **Every role check answers alike.** `user_satisfies_module_role`, `user_holds_module_role`, `module_role_holder_ids` and the permission atoms all read the link, so a module checks its role as usual and writes no code for the link.
- **Resolved on each request.** Nothing is copied into the grant tables, so switching the setting off, or either part of a module, takes effect at once and leaves nothing behind.
- **One direction and one step.** A role held through a link carries nothing further, and the linked role gives nothing on the source module. Both roles are project-scoped.
- **Shown where roles are listed.** A carried role has `through` set in the member and group lists, and is ticked and unavailable with its source.
- **Settings:** `GET` and `PUT /api/v1/orgs/{id}/module-role-links` and `/api/v1/projects/{id}/module-role-links`. A project's `null` follows its nearest ancestor, then the organisation. Changes are audited, are refused to a personal access token, and travel in both bundles and from a template project.
- **Screen:** `ModuleRoleLinkSettings` (`components/`) draws every link of one module for a project or an organisation. The module places it in a settings section of its own.

### 4l52. Shared parts of a structured assessment

A module that scores items against criteria builds its own tables from core parts and calculates with the core service, so two modules agree on what a total, a rank or a sealed score is.

| Part | Where |
|---|---|
| Settings, criterion, score, pairwise judgement, evaluator, record reference: column mixins, value sets and check constraints | `models/assessment.py` |
| Weight shares, rank-order weights, totals, states and ranks, spread, the basis of a value and when a proposal is refused | `services/assessment.py` |
| Weights from pairwise judgements | `services/pairwise.py` |
| How far a weight can move before the leading items change | `services/sensitivity.py` |
| Links that follow a field naming other records | `services/reference_links.py` |
| Results the server and the browser must both reproduce | `frontend/src/utils/assessmentCases.json`, written by `backend/scripts/generate_assessment_cases.py` |

- The module declares the keys to its record, items, criteria and evaluators; the mixins name none of them.
- A cell is unique for each evaluator, with nulls treated as equal; no evaluator means the agreed score.
- **Every read of scores or option judgements applies `readable_scores`.** While scores are sealed it matches only the reader's own evaluators, so a sealed score never leaves the database. Once they are open, `reads_others` says whether the reader gets individual evaluators' scores or only the agreed ones and what is calculated from them.
- **A sealed assessment says the same thing whether or not anyone has scored.** A refusal, notice, version number, audit event or link that differs once a score exists discloses it. A write by an evaluator leaves the record's version alone, its event names the evaluator only, and evidence they name makes no link.
- **A value an AI client proposes is provisional.** `ValueBasisMixin` stores whether a value was entered, answered through an AI client or proposed by it; `basis_of` decides it from the channel, `proposal_refusal` refuses a proposal with no rationale or over a person's judgement, and `unconfirmed` is the query condition for what still needs a person. A confirmed proposal keeps its basis beside who confirmed it. Confirming is refused to an AI client, and a proposal never counts as an evaluator's score.
- **A question put to a person is chosen from people's answers only**, and says neither that a proposal exists nor how the items stand.
- `ReassessmentMixin` holds the mark set by `on_artefact_changed` when a record a value rests on changes.
- `add_links` leaves out a link that a rule refuses and reports it; the record stays named. `remove_links` removes only links the caller made.
- `ASSESSMENT_MAX_ITEMS`, `ASSESSMENT_MAX_CRITERIA` and `ASSESSMENT_MAX_EVALUATORS` are read at each change and each import; the message names the setting.
- Files of a part share the record's file table: pass `only=` to `export_file_links` and `prime_file_links`, and `columns=` to `import_file_links`.
- An item with a missing value is incomplete and has no rank; a failed mandatory criterion rules it out whatever its total.
- **Each criterion has one scale**, its own (`scale_min`, `scale_max`) or the record's. A score enters the total by its place on that scale, and the total is on the record's scale. Read a minimum, a spread and a stored score on the criterion's scale.
- **A number becomes a score through `NumberScoring`** (`schemas/assessment.py`): by ranges, in proportion between two numbers, or by order among all items. Order depends on every item, so a module that pages or filters its items calculates it over all of them, ruled-out ones included.
- **A change of scale under stored scores is the person's choice** (`existing_scores`: `keep` or `convert`). The server answers 409 with the field that decides it and never assumes an answer.

### 4l53. Telling an approver something before they approve

A module can tell the approver of a record, of its own or of another module, something they should know, such as that the evidence behind it is unfinished. It registers an `ApprovalAdvisoryProvider` (`modules/seams.py`) in `ModuleDefinition.approval_advisories`; the approval path names no module.

```mermaid
sequenceDiagram
    participant A as Approver
    participant D as Approval dialog
    participant S as services/approval_advisories
    participant P as Each provider for the type
    A->>D: Promote to Approved
    D->>S: GET .../approval-advisories
    S->>P: advisories(record, viewer)
    P-->>S: code, text, record it is about
    S-->>D: list (empty for most records)
    A->>D: Approve (always available)
    D->>S: approve: the codes go into the audit event
```

| Field of the provider | Meaning |
| --- | --- |
| `key` | Identifies the provider within the module |
| `artefact_types` | The record types it has something to say about |
| `advisories` | `(db, project, artefact_type, record_id, viewer)` to a list of `ApprovalAdvisory(code, text, record_type, record_id, project_id)` |
| `subcomponent` | The sub-component that must be on for the provider to be asked |

- **An advisory never stops an approval** and removes no check. Something that must stop one is an approval check or a policy.
- **A provider leaves out a record the viewer may not open**, without saying so.
- On screen, `<ApprovalAdvisories>` (`components/ApprovalAdvisories.tsx`) is passed as `notice` to `CommentConfirmDialog` or `useSkipSteps`. An approve route that adopts the hook calls `advisories_of` and stores the codes in its audit event.
- Adopted by the Decision. First provider: options comparisons, for a Decision they support.

### 4l54. What a reader may do to a record

A record page offers only what its reader may do. The type states the rights on the server, and the page asks for them once.

```mermaid
flowchart LR
    R["ModuleDefinition.record_rights<br/>type: RecordRightsProvider"] --> G["GET /projects/{id}/artefacts/{type}/{id}/rights<br/>GET /orgs/{id}/artefacts/{type}/{id}/rights"]
    C["The check a route makes"] --> R
    C --> W["The route itself"]
    G --> H["useRecordRights"]
    H -->|"held"| A["Control, or Promote"]
    H -->|"not held"| P["No control; a padlock<br/>with the reason on the next step"]
```

- **Each right calls the check its routes call**, never a second statement of the rule (`modules/decisions/rights.py` is the example). A test compares the answer with what each route then allows.
- `RecordRightsProvider(rights, held, held_in_organization=None)`: `rights` names every right of the type, `held(db, user, project, record_id)` returns those the person holds. `services.record_rights` has `is_allowed(check, ...)` (a check that raises, as a yes or no) and `names(edit=..., approve=...)`.
- **A record the organisation owns** is asked about at the organisation's address, answered by `held_in_organization(db, user, organization_id, record_id)`. Opened from a project it is changed only in the organisation, so its provider states no `edit` there.
- **Every registered type declares a provider or a reason** (`ModuleDefinition.no_record_rights`: it has no page of its own, or its response already states what the reader may do); core types are in `services/record_rights_core.py`. `tests/test_record_rights_core.py` fails for a type with neither. A type with a reason answers 404, as does a record the reader may not open.
- **On the page:** `useRecordRights({ projectId } | { organizationId }, type, recordId, version)` gives `may(right)` and `promote(right, label, move)`; `useSkipSteps` takes `mayEnter`. A list offers "New ..." where `useMayCreateRecord` answers true. The answer travels in the combined page read (4l48).
- **An editor whose whole drawing depends on a right waits for it** (`known`, and `useCreateAccess` for the right to create), so that it never opens read-only for a moment. It passes the record id of the address, so the rights load beside the record.
- **Creating is a question of its own.** Any member may propose some records (a Strategy, a Risk) that only a role holder may edit, so "New ..." and Copy follow `useMayCreateRecord`, never `edit`.
- **It authorises nothing.** The route checks again when the action is made.
- **Stories and browser tests** use one statement of what a reader sees: `testing/readerView.ts` (`expectReaderPage`, `expectReaderList`) and `tests/playwright/tests/modules/recordRights.ts` (`expectReadOnlyRecord`).

## Where to go next

- [solution-architecture.md](solution-architecture.md)'s "Modular Feature
  System" section — the precise, line-referenced technical account of every
  table, class, and dependency mentioned here.
- [plans/completed/compliance-module-plan.md](plans/completed/compliance-module-plan.md) — the phased build
  plan this system was built under, its design history (including the
  corrections that shaped Tier A/B and module-contributed RBAC), and current
  phase status.
- [mcp-server.md](mcp-server.md) — the full `mcp-server` documentation
  module tools are proxied through.
- [soc2/policies/](soc2/policies/access-control-policy.md) — the adopted
  policy set this system's authorization and vendor/third-party sections
  extend.
