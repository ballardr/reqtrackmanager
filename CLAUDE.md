# Project Instructions

## Validation

- User inputs may be written casually and can include imprecise terminology
- Agents must not only validate their own outputs but also challenge assumptions made by other agents where relevent.

## Documentation Requirements

- Prefer diagrams in documentation wherever they will improve clarity
- Be consise, and to the point.
- User Mermaid diagrams by default where possible
- Validate Mermaid diagrams before finalising to ensure they render correctly (no broken fences, no malformed syntax, no dangling nodes)
- Exception: screenshots/images in README.md do not need explanatory text immediately before or after them. The diagram rule above is about Mermaid diagrams conveying structure/flow that needs a reading key; README screenshots are illustrative product shots and a short caption (e.g. a table cell above each image) is sufficient — they must not be padded with "what this shows / why it matters" prose to satisfy the diagram rule.

When writing requirements:
- every requirement must include explicit reasoning
- Reasoning must state:
    - Why the requirement exists
    - What risk, defect class or constraint it addresses
    - The expected outcome if implemented

Any documentation output must maintain logical coherence, hierarchical consistancy and technology alignment.

All source files must include file-level documentation describing:
- The purpose of the module
- The responsibilities of the module
- Any important design decisions
- External dependencies or integrations

Example:

```python
"""
Module: user_service

Provides user account management functionality including:
- User creation
- User lookup
- User lifecycle management

This module is used by the API layer and should not directly access
HTTP request objects.
"""
```

When adding in documentation, be short and consise. Don't duplicate information that is only a few lines away in code.

Documentation should be about the latest state, not old states as this:
- dilutes the usefulness of the documentation
- causes more tokens to be used
- less readable to humans

## Formal Wording

- Everything a user reads — UI labels, buttons, headings, tooltips, empty states, error messages, toasts, documentation, docs website pages, report text and API descriptions — uses formal, standard terms, never colloquial or idiomatic ones. Write "Manual" and "Automatic", not "by hand" or "worked out"; "manually", not "by hand"; "remove", not "get rid of"; "requesters", not "who asked"; "unavailable", not "greyed out".
- Prefer the established term of the field over a figure of speech (a "threshold", a "scoring level", an "override"), and use one term for one thing everywhere: check the neighbouring screens and the glossary (`docs/website/docs/reference/glossary.md`) before choosing a word, and reuse the term already there.
- This applies to code comments and docstrings too, so wording copied from one into the UI is already formal. The user's own casual phrasing in a request is not wording to copy into the product.
- Reason: informal phrasing reads inconsistently across screens, translates badly, and sounds unprofessional in a tool used for compliance and audit. A reviewer found "By hand" on the scoring panel where "Manual" was meant; this rule is the standing form of that correction (**Decided by: User**).

## Function Documentation

Every function, method, and class must have documentation explaining:
- What it does
- Parameters and their types
- Return values
- Exceptions that may be raised
- Important side effects

Example:
```python
def calculate_total(items: list[Item]) -> Decimal:
    """
    Calculates the total cost of a collection of items.

    Args:
        items: List of items to calculate.

    Returns:
        The total monetary value of all items.

    Raises:
        ValueError: If an item has an invalid price.
    """
```

## Architecture and Environment Requirements

- The project must include a Docker Compose stack for testing, and this stack may also be used for general local running.
- The project must include documentation that:
  - describes what the project is
  - explains how to set up the development environment
  - explains how to run the project in both development and production environments
- The architecture should be designed with future scaling in mind, while starting with a single frontend container and a single backend container.
- The project should use PostgreSQL as its backend data store.
- The project must provide a method for monitoring service health, including container health checks and a Prometheus-compatible metrics endpoint that can be scraped for monitoring.
- The project should support Loki-based log aggregation and Tempo-based tracing, and the documentation should include setup instructions for both, including how to configure and use Grafana Alloy for shipping logs, traces, and metrics to these systems.
- As some requirements may be sensitive, designs must keep security at the forefront of architectural decisions.

## Compliance: SOC 2 Policy Adherence

- `docs/soc2/policies/` contains this project's adopted SOC 2 policy set (information security, access control, change management/secure development, system operations/monitoring/logging, incident response, vendor management, data classification/confidentiality, encryption/key management, data retention/disposal, risk assessment, security awareness training) and `docs/soc2/trust-services-criteria-mapping.md` maps them to the Security and Confidentiality Trust Services Criteria. These are binding on agent work in this repository, not just descriptive.
- Before making a change that touches authentication, authorization/RBAC, secrets or credentials, logging/audit trails, data retention or deletion, multi-tenant data isolation, or third-party/vendor integrations, consult the relevant policy in `docs/soc2/policies/` and follow it.
- Do not introduce a change that regresses a control described in these policies (e.g. weakening org/project-scoped authorization checks, logging or returning a Restricted-classified value such as a password hash or secret, storing a new secret in plaintext without noting it as a gap, bypassing the audit-logging pattern in `backend/app/services/audit.py` for a mutating action) without first flagging it explicitly to the user — do not silently ship a regression against an adopted policy.
- Follow [change-management-and-secure-development-policy.md](docs/soc2/policies/change-management-and-secure-development-policy.md)'s practice for security-sensitive changes specifically: run the existing test suites, and for anything touching the areas above, perform the same identify → verify → remediate review this codebase's own hardening passes use (see `docs/decisions.md`), recording the outcome there.
- These policies document existing gaps candidly (e.g. no CI gate, no account lockout, plaintext OIDC client secret) rather than hiding them — do not treat a documented gap as license to introduce further, unrelated ones. If new work closes one of these gaps, update the corresponding policy's "Known Gaps / Exceptions" section and the control matrix's Status column to reflect it.
- This section does not change the authority of [docs/requirements.md](docs/requirements.md), which remains the product requirements source of truth; the SOC 2 policies govern *how* changes are made, not *what* the product does.

## Frontend UI and UX

- [docs/ux-style-guide.md](docs/ux-style-guide.md) is binding and is always used for UI and UX work. Before adding or changing frontend UI, use the `frontend-ui` skill (`.claude/skills/frontend-ui/SKILL.md`): read the style guide's "Checklist for new and changed UI" and each "Pattern: ..." section it names for what is being changed.
- **Consistency across the UI is mandatory. Do not create a new UX pattern; use the existing one.** Before building a screen, control, dialog, state or wording, find how the style guide and the other screens of the same kind do it, and do the same. Compare several record types, never only the nearest page: one page may itself be the exception.
- Where the style guide and the existing screens disagree, or the screens disagree with each other, do not choose silently or copy the nearest one. Follow the style guide, name each screen that differs, and raise it with the user.
- **A new pattern needs the user's approval before it is built.** Ask with a specific proposal: what the person sees and does, every state, the existing patterns considered and why none fits, and which other screens would change to match. Show it for review (a mock-up or story) and wait for the answer. An approved pattern goes into the style guide in the same change, with **Decided by: User**.
- Reason: a control that behaves differently from one screen to the next makes people relearn the product and doubt what they are permitted to do, and each copied exception makes the next one look like the rule (**Decided by: User**).
- A new UI or UX rule goes into the style guide (its pattern, and a line in that checklist), not into this file.
- The style guide governs UI pattern and structure, not product scope: [docs/requirements.md](docs/requirements.md) remains authoritative.

## Governed Records Use the Governance Engine

- Every registered record type (core and module) that moves through states, needs an approval, has a review date or reports progress uses the one governance engine (`docs/modules.md` §4l15 to §4l17), never a private copy of it. A new type ships all that apply in the same change:
  - **A status path** is a `LifecycleDefinition` (`ModuleDefinition.lifecycles`; core types in `services/lifecycles_core.py`) built from the type's one transition map, with the optional states a project may turn off, its entry guard, and its labels. The type's one transition function calls `services.lifecycles.check_move`, so a state a project turned off, an organisation requirement and a skip of steps are enforced in one place; the record's offered moves come from the same resolution (`lifecycle_for`, once per project for a list).
  - **An approval step** (a state needing a permission or a second person) calls `services.approval_policy.require_approver` (default = the type's own right) and `services.approval_separation.enforce_approval` (the creator is the person who made the record). A type whose approval is its own column declares `ModuleDefinition.approval_gates`.
  - **A review date or schedule** registers a `ReviewAdapter` (`ModuleDefinition.review_adapters`) and leaves its reminders to `services.review_engine`; it never adds its own sweep or scheduled job for reminders.
  - **Progress** registers a `HealthProvider`; **a baseline snapshot** a `BaselineSnapshotProvider`.
- A type that has no status path (or whose path belongs to another record) gives the reason in `ModuleDefinition.no_lifecycle`. `backend/scripts/check_governed_records.py` fails for a registered type with neither; it runs in the backend test suite and, with `--staged`, in `.githooks/pre-commit`, where it checks only the modules a commit touches.
- A state set is organisation-defined only through the pattern the stage workflow uses: free names over a closed vocabulary of kinds that carries the behaviour. A new type never lets a person-defined state name carry behaviour (a guard, a lock, an approval) directly.
- Reason: a type with a private status map cannot be configured, required or governed, and its checks drift from every other type's. Architecture, Stakeholders, Compliance reviews, project stages and Pain Point acceptance each shipped with their own copy and had to be moved afterwards (`docs/decisions.md`, "Module 7 Phase 7").

## Modular Feature System Boundary

- This project's modular feature system (`docs/plans/completed/compliance-module-plan.md` phases 0-4, `docs/modules.md`) exists specifically so core files never need per-module edits — see that plan's own "Design history" section for the repeated correction that got it there. A **core file** (anything outside `frontend/src/modules/<key>/` or `backend/app/modules/<key>/` — e.g. `frontend/src/App.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/pages/OrgAdminPage.tsx`/`ProjectAdminPage.tsx`, `backend/app/main.py`) must never `import` a symbol from a specific module's own directory. The only files allowed to import from `modules/<key>/` are that module's own files, plus the generic module-loading infrastructure (`frontend/src/modules/registry.ts`, `backend/app/modules/registry.py`).
- If a core file needs to render or call something a module contributes — a nav-rail entry, a settings panel, a router, an RBAC role, an MCP tool, a bundle-export hook, a shared context/provider — extend the module's declarative registration schema instead of importing directly: `TierAModuleDefinition` (`frontend/src/modules/types.ts`) on the frontend, `ModuleDefinition` (`backend/app/modules/registry.py`) on the backend. Follow the render-prop/callback convention those types already use (`orgAdminSections[].render`, `routes`, `get_router()`, `get_project_router()`, `get_global_router()`, `resolve_file_owner_project_id`) rather than inventing a one-off import as a shortcut.
- If the existing schema has no field for what you need (a new nav-rail item, a new kind of workspace section, a new provider), add a new generic field to `TierAModuleDefinition`/`ModuleDefinition` and have the core file consume it generically for every module — do not special-case the one module you're currently working on inside the core file.
- This has already happened once (docs/plans/completed/compliance-module-plan.md Phase 18: `Layout.tsx` imported a compliance-specific context directly and hardcoded a compliance-only URL pattern/nav label instead of going through the registration mechanism) — treat this as a known, specific failure mode to check for on every module-touching change, not just a one-time reminder.
- The boundary is not only about `import` statements — it also covers core *data* a module's own rows need registered. A core column/table bound to a fixed, non-extensible type (e.g. a Python `enum.Enum`, or any closed vocabulary) that a module would need a new value added to is the same failure mode as a direct import, even though adding an enum member isn't literally an `import`: it's still a per-module hand-edit to a core file. The only correct fix is to make the core column/type itself generically module-registrable — a plain validated value checked against a registry-merged set (`backend/app/models/relationship.py`'s `ArtefactLink.source_type`/`target_type`, validated against `backend/app/modules/registry.py`'s `get_all_registered_artefact_types()`, is the reference implementation) — never a static per-module addition to the core enum/column, and never a new bespoke mechanism reinvented per module either. Rule of thumb the user has stated directly: **a core change to support a module must be a generic extension point — "functionality to allow modules to perform their behaviour" — never the module's own behaviour or data hand-edited into the core file.**
- This has also already happened once at the data layer, not just the import layer: Module 0 (Platform Foundations) Phase 2's `ProjectSequenceCounter.artefact_type` was bound to the fixed `ArtefactType` enum instead of getting the same dynamic treatment `ArtefactLink.source_type`/`target_type` got one phase earlier in the very same module — found and corrected when Module 4 (Decision Management) Phase 1 hit it, 2026-09-21 (see `docs/decisions.md`'s "Module 4 (Decision Management) Phase 1" entry). Treat "does this core table/enum need a per-module value added?" as its own explicit check on every module-touching change, alongside the import check above — it's easy to satisfy the import rule while still violating its underlying principle this way.
- The same failure mode also shows up as a **plain frontend constant or stylesheet**, not just a backend enum/column — a closed `Record<Kind, ...>` map in a core `.ts` file (or a CSS custom property in a core stylesheet) that a module needs its own entry added to is exactly the same violation, just outside the database. `frontend/src/api/types.ts`'s `ENTITY_ACCENT_COLOR`/`EntityAccentKind` map (the left-border accent colour a list row renders with per entity kind) briefly grew a `"compliance"` entry, and a matching `--color-entity-compliance` variable was added to the core `frontend/src/styles/theme.css`, before being caught and corrected during Module 4 (Decision Management) Phase 5, 2026-09-21 (a second attempted entry, `"decision"`, made the pattern visible) — see `frontend/src/modules/entityAccentColor.ts`'s own docstring for the corrected mechanism: a module registers its own colour as a literal `{ light, dark }` hex pair on its own `TierAModuleDefinition.entityAccentColor` (`frontend/src/modules/types.ts`), resolved client-side via `useEntityAccentColor()`, never as a new case in a core map or a new variable in a core stylesheet. When adding any module-facing "kind"-keyed display concern — an accent colour, an icon, a badge tone, a CSS class — check whether it's a closed core `Record`/enum/stylesheet a module would need its own entry in, and if so build (or reuse) a registry-backed extension point instead, the same way `artefact_types`/`org_creation_choices`/`entityAccentColor` already do.

## MCP Agent Skill

- A new or changed MCP tool updates the agent skill in the same change. Core tools (`mcp-server/server.py`): update `mcp-server/skill/reqtrack-mcp/SKILL.md` and run `python scripts/generate_skill_reference.py` in `mcp-server/`. Module tools (a `mcp_tools` entry or a `ReportDefinition`, which becomes a tool without touching `mcp-server/`): update the module's `mcp_guidance.md` if the workflow changes and run `python scripts/generate_mcp_module_tools_reference.py` in `backend/`.
- `mcp-server/tests/test_skill.py` and `backend/tests/test_mcp_skill_reference.py` fail when this is skipped. Fix the skill, never the test. A module that declares MCP tools must set `ModuleDefinition.mcp_guidance` (see `docs/mcp-server.md`'s "Agent skill").

## MCP Tools Are Verified With an AI Client

- Every plan that adds or changes an MCP tool (core or module) has a phase, before its security review phase, that starts the local stack and the local MCP server and has an AI exercise each new or changed tool.
- The tester is a fresh AI session with no repository context, given tasks in plain language, so it relies only on tool names, descriptions and schemas. Running this phase is the instruction to start that session.
- Use locally seeded data and a temporary access token only, never a shared or production deployment, and revoke the token afterwards.
- Fix each failure within the phase and run it again; record the outcome per tool (tool, task, result) in `docs/decisions.md`.
- A plan without this phase, where it applies, is not complete, and its Status table counts it.
- Reason: tool tests can pass while a client rejects every tool or an AI cannot work out how to call one.

## Human-Readable Codes on Every Item Type

- Every item type a user can create, link to or refer to (every registered artefact type: core and module) must have a project-scoped, human-readable code in the `PREFIX-nnn` shape (`REQ-001`, `DEC-003`, `RSK-002`, `FND-001`, `ENG-001`), so it can be named in conversation, found from the other side of a link, and cited in a report. A new item type ships with its code in the same change.
- Generate it with the shared `services.sequences.generate_unique_code(db, project, artefact_type, prefix)` (per-project counter, never reused, race-safe), stored as a `unique_code` column that is unique per project. Do not invent a per-module counter. Put the code in the type's artefact summary label (`"FND-001 title"`) so the link finder, trace and reports show it, and give a migration for an existing type a backfill that numbers existing rows in the order they were created and moves the counter past them.
- Show the code where a record is identified; a project import numbers its records afresh.
- A report, export or notification names a record by its code, through the server-side twin of that rule, never a hand-formatted `f"{unique_code} {title}"`: in a report collector `ReportContext.code(unique_code, project_id)` (or `.org_code(unique_code)` for an organisation-owned record) and, for the Tags column, `ReportContext.tag_text(db, artefact_type, ids)`; elsewhere `services.codes.display_code` / `qualify`. A report applies the project-code rule (bare in the reported project unless the organisation enforces it, qualified elsewhere) and never the viewer's preference, so a saved run reads the same for everyone; a notification is read out of any project's context and always carries the qualified code. A new `ReportDefinition` lists the artefact types it names in `record_types` (`backend/tests/test_report_record_codes.py` fails otherwise), and a small reference schema embedded in another record's response carries `unique_code` (and `organization_id` for a type the organisation can own) and is shown through `<ScopedRecordCode>`. A bundle carries a code as information only. See `docs/modules.md` §4g.
- On screen a code is never the raw `unique_code` (style guide, "Pattern: record codes"). Server-side, a qualified code is `services.codes.qualify`; look one up with `find_record_by_qualified_code`.
- A type that can be owned by the organisation (not a project) numbers from the organisation's counter: pass the `Organization` to `generate_unique_code`, and show the code qualified by the organisation code through `<ScopedRecordCode>`/`useRecordOwnerCode`. A type with no code yet (the only exemptions are the compliance requirement and its 1:1 children) is a gap recorded in `docs/decisions.md`; do not add a new type without one.

## Every Item Type Is Searchable

- Every registered artefact type (core and module) is findable by the global search ([docs/modules.md](docs/modules.md) §4j): a module declares `ModuleDefinition.search_providers[type] = ArtefactSearchProvider(...)` (core types in `backend/app/services/search_core.py`), or gives a reason in `ModuleDefinition.not_searchable`. `backend/tests/test_search.py` fails for a type with neither; a new type ships its provider in the same change as its code and its summary provider.
- Searchable text fields are opt-in (`SearchField`). Never list a personal-data, consent-sensitive or Restricted-classified column; leaving it out is what keeps it unsearchable. Reuse the key and label another type already uses (`description`, `rationale`) so the field picker lists it once.
- The type must resolve a page on the frontend (`TierAModuleDefinition.artefactPaths`, guarded by `artefactPaths.stories.tsx`), or a result would be a dead row; a type with no page of its own names the record to open (`open_owner_type`).
- A type with a comment table declares it (`SearchComments`, `search_core.comments_of`) so its comments are searchable on request; comments are never a default field and never a stored default. An organisation-owned type with an organisation-level surface declares `organization_subcomponent` and an `orgArtefactPaths` page.
- A unit a person searches inside (a Compliance standard) is a `search_scopes` entry on both the backend module and `TierAModuleDefinition.searchScopes`, never a case in a core file.
- The text searched for is never logged, audited or traced, and never put in a URL the server logs (the search API is a POST); a new log line or metric label in the search path carries counts and keys only.
- Reason: a type nobody can find is a type whose records get duplicated and lost, and a per-module search UI is the inconsistency this one mechanism replaces.

## Every Item Type Is Copyable

- Every registered artefact type (core and module) is copied through the one route and the `copy_record` MCP tool, with no per-type route: a type whose content is its record-table columns needs nothing (its `create` is the copier); a type that needs more declares `ModuleDefinition.record_copiers[type] = RecordCopier(create, copy_parts, target)` (a root the table cannot make, the rows the record owns, the column a copy may be pointed at another record through), never a copier that repeats the title, numbering, tags, audit or commit the engine does; a type that cannot be copied (a part of another record, a record derived from a standard) declares `ModuleDefinition.not_copyable[type]` with a structural or safety reason, never one of convenience. `backend/tests/test_record_copy.py` fails for a type with none of them. A copy is a new draft that carries content, tags and places and never comments, links, status, approval or versions.
- A record page passes `copy` to `RecordHeader` (the Copy row of its actions menu) or its file is named, with the reason, in `scripts/check_record_copy.py`'s `EXEMPT`. See the style guide's "Pattern: copy a record" and `docs/modules.md` section 4l35.
- Reason: a record that cannot be copied is retyped, and a per-type copy route drifts from the others in what it carries.

## Every Item Type Is Placeable

- Every registered artefact type (core and module) can sit in the project's component/category tree through the one shared `artefact_placements` table (`services/placements.py`, `docs/modules.md` §4l3), with no per-module code. A new type needs nothing for the table, the API, the list filter (`TagFilter`'s `component_id`/`category_id`), the shared `placements` export/import column, the search field or the report field; they come with its registration. Do not add a component or category column to a new type, and do not write a per-type placement endpoint.
- A new type does need two things, each checked by a test: **its bundle rows carry places** (call `record_placements`/`prime_record_placements` where the row is written and `restore_record_placements` where it is read, beside `record_tag_names`/`restore_record_tags`; `backend/tests/test_placements.py` fails when a file bundles tags and not placements), and **its create form includes `TagField`** (which renders `ComponentField`) and applies the choice with `useCommitTags`, its record page passes `<RecordTags>` (which renders `RecordPlacements`), and its list adds `TagFilterField` (which renders `ComponentFilterField`) and passes `placements` to `DirectoryTable`. A type that cannot be placed (a record that exists only inside a structure of its own, such as a compliance assessment) declares it in `ModuleDefinition.not_placeable` with the reason; a type whose component is part of its identity (the requirement) is `COLUMN_PLACED_TYPES`.
- A record owned by the organisation is never placed (a component belongs to one project). A list page that has its own component filter passes `components={false}` to `TagFilterField` rather than showing two.
- Reason: records of every kind need slicing by the same component tree, and a per-type column or screen is the inconsistency one shared table removes; a type that skips its bundle entry silently loses its places on a project move.

## Time and Dates

- Store and transmit every point in time that has already happened (a created, edited or logged time, an audit event) in UTC: timezone-aware `datetime`s, ISO 8601 with a `Z` or offset on the wire. The backend never stores or formats a server-local time and never converts a past instant to a person's timezone; browsers do every conversion to and from local time (display, date and time pickers, "today").
- A date and time in the future that a person schedules (a review at 09:00, a meeting, a reminder, a deadline) is stored as the local wall-clock time plus the IANA timezone name it was meant in (`Australia/Sydney`, never a bare offset such as `+10:00` and never only the local time), so it still means 09:00 there after a daylight-saving change. The browser supplies the zone from the person's picker or setting. Resolving it to a UTC instant is done only where something must act at that moment (a scheduler, a due check, an export), with `zoneinfo`, at that moment, and the result is not stored back over the wall-clock value. Once it has happened, the recorded time (when it was done) is UTC as above.
- A calendar date a person chooses with no time of day (a due date, an engagement date) is stored as a plain `date` and means that person's own day. A rule that asks whether such a date has passed uses the caller's day: the browser sends it as `X-Client-Date` (`frontend/src/utils/localDate.ts`, read on the backend through `services.client_date.effective_today()`), never the server's UTC date on its own.
- Reason: a time fixed in the future as a UTC instant drifts by an hour against the wall clock when daylight saving changes; the UTC day lags the local day for part of every day east of Greenwich (before 10:00 in Sydney), so mixing a locally entered date with the server's UTC "today" made a contact logged that morning read as future-dated ("Never engaged"); and a server that converts times to a timezone has to guess the right one. Keeping storage in UTC and conversion in the browser removes both defects.
- When adding a field, comparison, report or export that involves time, say in the change which of the three shapes it is (a past instant in UTC, a future scheduled wall-clock time with its IANA zone, or a person's calendar date) and test the boundary hours (for example 09:00 at UTC+10 and 23:00 at UTC-8) and, for a scheduled time, a daylight-saving change (the same wall-clock time a week either side of it). Existing code that compares dates against the UTC day (risk and compliance review dates, the overdue reports) is to move to `effective_today()` when touched; do not add new ones.

## Nested (Hierarchical) Projects

- This project supports parent/child project nesting (`Project.parent_project_id`, `docs/decisions.md`'s "Hierarchical (parent/child) projects" entry). Whenever a change adds a new **project-scoped config/definition table** — a closed, per-project vocabulary a project can define its own rows of (the shape `ActionTypeDefinition`/`DecisionTypeDefinition`/`CustomFieldDefinition` already share) — explicitly decide, at design time, whether a child project with none of its own rows should fall back to its nearest ancestor's, the same way `resolve_effective_action_types` (`backend/app/services/project_hierarchy.py`) already does for Action Types. Record the decision (`Decided by: User`/`Decided by: Agent`) in `docs/decisions.md` and the relevant plan doc **before or during implementation**, not as a follow-up once someone notices the table doesn't nest.
- This has already been missed twice: Decision Types (Module 4 Phase 4, shipped with no fallback, corrected 2026-09-22 after explicit user review — see that entry in `docs/decisions.md`) and `ProjectSequenceCounter.artefact_type` (Module 0 Phase 2, corrected when Module 4 Phase 1 hit it, 2026-09-21). Treat "does this new project-scoped table need the same fallback Action Types already have?" as its own explicit checklist item on every change that adds one — alongside the Modular Feature System Boundary checks above, not instead of them.
- The reference implementation is `resolve_effective_action_types`: own rows if any exist, else the nearest ancestor's (walking `Project.parent_project_id`, cycle-safe, capped), else empty at an unconfigured root — always on, independent of `role_inheritance_mode`/RBAC. A definition table's own delete/rename endpoints stay scoped to rows it actually owns; only the *list*/*effective-set-membership* read paths resolve the fallback. A root-only seeding hook is the other half of making the fallback real in practice — if new rows are seeded automatically on project creation, seed only a root project (`parent_project_id is None`), the same way `routers.projects.create_project`'s own `seed_action_types` call is gated; seeding every project unconditionally (including children) means the fallback path never actually triggers. If a new table's shape doesn't fit this exactly (e.g. it's org-scoped, or has no natural "empty means inherit" reading), say why in the decision log rather than silently skipping the check.

## Organisation Defaults a Project Can Hide

- Any project-scoped list that inherits organisation-level rows (a `*TypeDefinition` with an organisation tier and a project view of it) must let the project **hide** a default and **restore** it. Delete on an organisation-backed row hides it in that project; a delete that only shows an explanatory message is a defect.
- Mechanism: a tombstone in `ProjectDefinitionSuppression` (`services/definition_suppression.py`: register a `definition_kind`, subtract `get_suppressed_ids` in the effective-list resolver, call `forget_definition` when the organisation row is deleted). For a typed vocabulary use `TypeVocabulary` (`services/type_vocabulary.py`) and the shared endpoint bodies in `services/type_vocabulary_routes.py`; on the frontend `ProjectTypeVocabularyPanel` already provides the hide confirm and `RestoreOrgDefaultsButton`. Hidden defaults must also travel in the project bundle (export/import).
- Reason: otherwise a project is stuck with every default or invents its own workaround per table. See [docs/ux-style-guide.md](docs/ux-style-guide.md)'s "Pattern: organisation defaults in a project" and `docs/decisions.md`'s Phase 15 entry.

## Module Availability and Visibility

- A module is checked at three levels from the server down (server entitlement, organisation enabled, project state; `docs/modules.md`'s gating section). Whoever cannot use a module must not be shown it: an API that lists modules or sub-components for an organisation or project admin omits the ones their organisation has no entitlement for or has disabled, and the matching UI renders only what the API returns. Server administrators keep the full view with each module's state and the tier that decided it.
- A new default for module state goes in the server default table (`ServerModuleDefault`, consulted by `is_module_enabled` and `resolve_default_project_enabled`), never by flipping `ModuleDefinition.default_enabled`, which would switch a module on in every existing deployment on upgrade. A migration seeds nothing; only a fresh install is seeded.
- Reason: an admin offered a switch they cannot meaningfully use, or a default flipped under a live organisation, are both defects users report as the product being wrong. See `docs/decisions.md`'s "Phase 13: module availability" entry.

## Every Module Travels in the Project and Organisation Bundles

- Everything a module stores for a project travels in the project bundle (`services/project_export.py`), and everything it stores for an organisation travels in the organisation bundle (`services/org_export.py`): its records, its type vocabularies (with the organisation defaults a project has hidden), and the fields on them. A module does this through `ModuleDefinition.project_bundle_hooks` and `org_bundle_hooks` (`ModuleProjectBundleHooks`, `ModuleOrgBundleHooks`), never a per-module edit to a core export file. A module with nothing at one level gives a stated reason there (`ModuleDefinition.no_project_bundle` / `no_org_bundle`); a test fails for a registered module with hooks or a reason missing at either level, and for sections whose keys collide. Content that refers to another module's records (which import later) goes in `ModuleProjectBundleHooks.import_late`. Shared helpers: `services/bundle_links.py`, `bundle_common.export_file_links` / `import_file_links`; see `docs/modules.md` §4k.
- A new project-scoped or organisation-scoped table, and a new column on an existing one, ships with its export and import in the same change, with a round-trip test (export, import into a fresh project or organisation, compare). A field left out of the bundle needs a stated reason in `docs/decisions.md` (a derived value, a secret, a Restricted-classified column).
- A module's `ModuleProjectBundleHooks` also classify every key its project export returns for template projects: `template_configuration_keys`, `template_record_keys` (with a `template_reset` returning the records to fresh drafts, never carrying approval state) or `template_excluded` with a reason (an exclusion needs a security or integrity reason, per Prefer the Flexible Reading). A project created from a template copies exactly those keys, so a module needs no clone code; `backend/tests/test_template_content.py` fails for an unclassified key. See `docs/modules.md` §4k.
- Follow the bundle rules already in force: cross-references by portable key, people and groups through `principal_to_bundle`/`UserResolver`, attachments through the bundle file mechanism, a human code carried as information only (an import numbers afresh), tags and links as the other modules carry them, and an imported approval state never bypassing an approval gate.
- Reason: a project or organisation export that silently omits a module's data looks complete and loses data on a move or restore, and the gap repeats with every new module unless the extension point is mandatory. Context & Strategy and Decisions shipped without hooks and were corrected afterwards (see `docs/decisions.md`'s Phase 7b entry); this rule is the standing form of that fix.

## Save and Activate

- A create form for a type with a draft-to-active lifecycle offers **Save and activate** (`FormActions` `onSaveAndActivate`, an `activate: bool = false` field on the create payload) only where activating needs nothing beyond permission to create and no second person's approval is skipped. A type with an approval gate (requirements, change requests, decisions, strategies, future states, guiding principles) never gets it; segregation of duties must not be bypassed by a convenience button.
- The create endpoint runs the type's own manage gate and then its own `transition_*` before a single commit, so one request records both audit events and a failed activation stores neither. No new endpoint and no new permission.
- A new lifecycle type adds a row to the review table in `docs/decisions.md`'s "Phase 16: one People page and Save and activate" entry stating whether it applies and why.

## Every Record List Exports and Imports

- Every list of a registered artefact type (core and module) offers **Export** (CSV, PDF and Word) and **Import** from the list itself, through the shared list actions on `ListPageLayout`, without a visit to the Reports page. Export has no exemptions. A type with no import gives a reason in `ModuleDefinition.not_importable` (a record produced by a workflow rather than authored); a test fails for a type with neither a provider nor a reason. A type declares its columns once, as `ModuleDefinition.record_tables[type] = RecordTableProvider(...)` (core types in `services/record_tables_core.py`); a module never adds per-type export or import code to a core file.
- **One file format both ways.** The exported CSV is the import file: first column `code` (`PREFIX-nnn`), a row with a code updates that record, a blank code creates one, an unknown or other-project code is a row error. People are an email (user) or a name (group); dates are plain `YYYY-MM-DD`; instants are UTC ISO 8601 and export-only; enum values use the label the user sees.
- **Export respects the page's filters** (including nested-project scope and "Open only"), never the full set.
- **Import goes through the type's own create/update path** (version lock, audit event, validation, the approval gate): a type with an approval gate imports drafts and content only, never status. Import is a preview (creates, updates with before/after, row errors) and then apply; valid rows apply, invalid rows come back as an error CSV.
- **Spreadsheet safety.** An exported cell starting with `=`, `+`, `-`, `@`, tab or CR is prefixed with `'`; import strips that one prefix. Restricted-classified fields are never a column. A personal-data column is governed by the organisation policy and the explicit export permission; one resolver (`resolve_export_columns`) serves every route, so the rule cannot be bypassed on one. Export and import are audited as one event each with counts and filter keys, never cell values.
- **Organisation-owned types** (those with `RecordTableProvider.organization_owned`) also give the provider an `organization=OrganizationRecordTable(...)` so the organisation's own list offers the same Export and Import through `ListActions organizationId` (`docs/modules.md` §4l); `backend/tests/test_org_record_tables.py` fails otherwise.
- **Status:** built for every registered type (extension point, shared list actions, per-type providers; account in [docs/plans/completed/list-data-and-form-ux-2026-10-plan.md](docs/plans/completed/list-data-and-form-ux-2026-10-plan.md)). A new type ships with its provider; a test fails otherwise.
- Reason: a list that cannot be exported forces a screenshot or a re-key, an update-capable import without a preview changes the wrong records silently, and a per-type export drifts from its import. See [docs/ux-style-guide.md](docs/ux-style-guide.md) "Pattern: list actions (export and import)".

## Every Item Type and Module Is Profilable

- The performance work (`docs/performance.md`, `perf/README.md`) only keeps covering the product if each new module and artefact type plugs into it in the same change. A new registered artefact type ships all of the following through `ModuleDefinition`, never as an edit to a core file; a test fails for a type missing any of them:
  - **A scaling probe** (`ModuleDefinition.scaling_probes[type] = ScalingProbe(list_path, create, ...)`, or a reason in `no_scaling_probe`; core types in `services/scaling_probes_core.py`). `backend/tests/test_scaling_shapes.py` creates the type's records through the real create endpoint at two sizes and fails if the statements behind its list, detail, comments, link graph or project bundle export grow with them. `KNOWN_GROWING` in that test is for a tracked, owned finding only (strict both ways); it is empty today, so a new type is expected to be flat from the start.
  - **A dataset generator** (`ModuleDefinition.perf_generators[type] = PerfDatasetGenerator(generate, order)`, or a reason in `no_perf_generator`), built from `services/perf_dataset/records.py` (`RecordBatch`, `add_comments`, `add_tags`, `link_to_earlier`, `project_type_ids`), populating every column the create path populates, with its ratio per requirement in `perf/datasets/profiles.yaml` (bump `version`). It links only to types generated earlier (`order`). `backend/tests/test_perf_dataset.py` fails for a type with neither a generator nor a reason, compares the generated rows with an API-created one, and has the application read every generated type. A type whose records belong to an organisation, not a project, says in `docs/decisions.md` that the generator does not cover them.
  - **Scenarios need no edit.** The dataset manifest's `record_types` comes from the probes, so `lists_by_type`, `links_mixed`, `search_all_types`, the per-type export and import scenarios and `capacity_mixed` address a new type automatically. Add a scenario only for behaviour specific to the module (a heavy report, a workflow), in `perf/loadgen/scenarios.py` and `perf/lib/catalog.py`, with its budget rule in `perf/budgets.yaml`.
- A type's `RecordTableProvider` sets `count` (`services.record_tables_core.count_rows` for a project-owned table). Without it the project overview builds the type's whole default list to count it on every dashboard view; `test_every_overview_type_has_a_count_hook` fails otherwise and `test_every_overview_count_equals_the_rows_of_the_types_default_list` checks the hook against the list, archived records included.
- Write the code so the probe stays flat: a list reads each page's versions, owners, counts, tags and links in bulk (`services/current_versions.current_versions`, `module_attachments.comments_out`, `engagement.get_comment_counts` and the like), never one call per row; a comment thread uses `comments_out`; an export reads its records' tags, attachments, current versions and links once at its top (`prime_record_tag_names`, `prime_file_links`, `prime_current_versions`, `prime_links`) and caches vocabulary lookups (`scoped_memo`), inside the read-only `memoize_module_state()` block the project and organisation export routes already open.
- A change to a list, report, export, search or link path, a migration touching a large table, or a new module is a reason to re-run the affected scenario at T2 and T3 (`perf/README.md`, "Re-measure when"); anything found goes in the findings register with a guard, per the fix-don't-defer rule above.
- **Core changes must keep the perf tooling working, and never break it.** The tooling reads the product through its public API and models, and CI runs only its tests, not the load scenarios, so a core change can break a scenario silently:
  - A new or renamed column, required field, enum value or create endpoint on any type must leave the type's probe (`create`) and generator populating a valid record; the parity test in `test_perf_dataset.py` and `test_scaling_shapes.py` fail when it does not. Fix the probe and generator in the same change, never by loosening the test.
  - An endpoint, payload or response shape that `perf/loadgen/scenarios.py` calls (project and record lists, record detail and comments, `link-graph`, `link-candidates`, `link-browse`, `link-types`, `activity`, `records/{type}/export` and `import`, `/search`, the project and organisation `export`, `projects/import`, `metrics`, reports, attachment upload) is changed together with the scenario, and `perf/lib/catalog.py` and `perf/budgets.yaml` if a request name changes. Search `perf/` for the path before changing it.
  - A change to the module registry hooks (`ScalingProbe`, `PerfDatasetGenerator`, the record-table, search and bundle hooks), to `services/perf_dataset/`, the skeleton (organisation and project creation through the API) or the bulk-insert helpers keeps `backend/tests/test_perf_dataset.py`, `test_scaling_shapes.py` and `test_perf_runner.py` passing and the generated dataset readable through the application.
  - The tooling's safety stays intact: the generator refuses to run without `PERF_STACK=1`, the runner takes no target URL or database, only anonymised results leave a host (`perf/scrub_check.py`), and nothing in the product depends on perf code. A core feature must not need a perf-only branch; if profiling needs a hook, add it to `ModuleDefinition` generically.
- **Write paths pay for each lookup once and wait on nothing outside the database** (`docs/modules.md` §4l16b). On every create, edit, tag, transition and import path:
  - A configuration, module-state, membership or role model is marked `RequestCached` (`app.lookup_cache`) when it is added, so a write request reads it once. Never mark a record table, a counter read without a lock or a table a request polls.
  - A lookup function that reads only marked tables is decorated `@lookup_memo` (`modules.registry`); do not add a private per-request cache.
  - A row lock drops every kept lookup, so a lock that guards only a sequence counter passes `for_counter=True`; a guard never does.
  - Nothing inside the request sends email or calls another server: notify through `services.notifications.notify`, and hand other outbound work to `services.after_commit.defer`.
  - A write step reads its vocabulary, rules and settings in bulk or through the marked tables, never once per row of an import.
  - A type's scaling probe declares `writes=WriteCeilings(create=, tags=, steps=)`: the most statements its create, its tags and each move along its state path may run, set to what they run. `backend/tests/test_write_ceilings.py` fails a probed type with none, a state path with no move, a request over its ceiling and a ceiling more than three above what runs. Compare a new type's figures with the types of the same shape before declaring them, and raise one only for a statement the request needs.
  - A new write step of a type is added to the `write_steps` performance scenario (`perf/loadgen/scenarios.py`) when it is a workflow a client repeats many times, and re-measured at T2 and T3.
- Reason: a type with no probe or generator is invisible to every measurement, so its per-row lookups, whole-project reads and slow exports surface as a user's slow screen instead of a failing test. Eighteen types had none until the 2026-10 profiling work found nine list shapes, eleven comment shapes and a 215-second organisation export in them. See `docs/modules.md` and `perf/README.md`.

## Long Text Is Markdown or Says Why

- Every long free-text column (a `Text` column, or a string of 1,000 characters or more) is declared Markdown (`ModuleDefinition.markdown_fields`, `markdown_columns(Model, ...)`; core tables in `services/long_text_core.py`) or plain text with a reason (`plain_text_fields`, `"table.column": reason`). `backend/tests/test_long_text_inventory.py` fails for a column that is neither, for a `SearchField` over a Markdown column without `markdown=True`. `PYTHONPATH=. python scripts/generate_long_text_inventory.py` in `backend/` prints the table. A module's declarations are its own (`modules/<key>/long_text.py`); core never names a module's table.
- On screen, a Markdown value is shown rendered or as its plain text, never as raw marks (the screen rules are in the style guide's "Pattern: Markdown fields"). On the server a notification, search snippet or report cell uses `services.markdown_text.plain_text`, and a `RecordColumn` over a Markdown column sets `markdown=True` (the record-list report shows words; the CSV keeps the source).
- A type that has attachments puts pictures in its Markdown text as the record's own attachments (`![alt](attachment:<file id>)`, never an outside address): declare `images=MarkdownImages(artefact_type, Model.record_id)` on its descriptive Markdown columns (a comment or configuration field omits it) and pass `pictures={ files, upload }` from its detail page to `DetailLayout`. A report prints the picture through `record_markdown_blocks(pictures=)`, a project import rewrites it (`services/markdown_images.py`), and a create form has no Picture button because the record has no attachments yet. See the style guide's "Pattern: Markdown fields".
- Plain text is for text drawn in a shape or fixed layout, configuration text shown in a picker or tooltip, a version's one-line change note and system-generated messages; anything else authored as prose is Markdown. See the style guide's "Pattern: Markdown fields".
- Reason: a field left plain beside formatted ones is an inconsistent product, a field added later with neither decision reads as raw marks in lists, and a value with no declared limit is stored by whichever path validates least.

## Users and Groups on Parity

- Users and groups are treated on parity across the product: anything that can be applied to a user (an owner, assignee, decision maker, reviewer, role or permission grant, notification recipient, filter, report column) should also be applicable to a group, and anything that can be applied to a group should be applicable to a user. "Group" means both organisation groups and project groups unless a design says otherwise.
- Reason: a team is often the accountable party, and a user-only field forces a nominee who then leaves, leaving the record unowned; one-off group support added field by field produces several inconsistent mechanisms.
- When adding or changing a field, picker, gate, filter, notification or report that refers to a person, check whether a group can be used there too. If it cannot, either build the group case in the same change or raise it explicitly with the user and record the gap and the reason in `docs/decisions.md`; do not silently ship a user-only version.
- Prefer one shared mechanism (a principal reference type and a shared picker) over per-module group columns, and follow the Modular Feature System Boundary rules when a module needs it: a generic extension point, never a per-module hand-edit of a core file.
- Group membership gates (such as "the owner may propose") use effective membership: org groups transitively, project groups with their nested org groups, exactly as `services/rbac.py` already resolves them. A group never confers more than its members would hold individually, and a group from another organisation is always rejected.

## Documentation and Decision Governance

- The requirements document at [docs/requirements.md](docs/requirements.md) is fully authoritative and must not be changed by the agent. All decisions should be made in compliance with the requirements laid out in this document.
- The architecture document at [docs/solution-architecture.md](docs/solution-architecture.md) should be updated when there are architectural changes.
- The decisions log at [docs/decisions.md](docs/decisions.md) should be used to record architectural and implementation decisions.
- Every new decision recorded from now on — in `docs/decisions.md`, in `docs/plans/completed/compliance-module-plan.md`'s "Open decisions" list and individual phase specs, or in any comparable plan/decisions doc added later — must say who made it: **Decided by: User** (an explicit instruction, or the user's answer to a clarifying question) or **Decided by: Agent** (the implementing session's own judgment call, absent explicit direction). This exists because a "settled" decision an agent made on its own is not the same weight as one the user actually gave, and a later session needs to know which is which before treating either as fixed — an agent decision can be revisited on its own judgment where a user decision needs the user's sign-off to change. This applies going forward only; do not spend effort retroactively re-tagging existing entries.

## Code Comments Describe the Code

- A comment or docstring states what the code implements and why it is written that way, in the present tense. It does not tell the story of how the code got there.
- Never refer in a source comment to a conversation, a chat, a request, a review, a bug report, a date it was raised or the person who asked ("the user wanted", "as discussed", "found in review", "raised 2026-11-23"). The same applies to commit-style history ("previously", "used to", "no longer", "now", "was changed from", "the fix for"). History belongs in `docs/decisions.md` and git.
- Never name a vulnerability identifier (`CVE-…`, `GHSA-…`) in a source comment, docstring or test description. An identifier goes stale as soon as the dependency is patched or replaced, and the advisory database already holds it. State the standing reason instead ("named so the patched release replaces the base image's copy"); the finding and its identifier belong in `docs/decisions.md` and the commit message. `scripts/check_comment_style.py` fails an identifier in a comment.
- Do not restate what the next line says, and keep a block as short as the reason requires: one line for a simple why, more only for a non-obvious constraint (a workaround, an ordering requirement, a security reason, a measured number the code depends on). Remove a comment that adds nothing instead of adding a longer one.
- The file-level and function documentation required above stays, written as purpose, responsibilities, design decisions, dependencies, parameters, returns and errors, not as a narrative.
- **Agents write comments to this rule too.** A prompt that hands a subagent code to write or edit repeats the rule (present tense, no conversation, review, date or history wording, no restating the code) and tells it to run `python3 scripts/check_comment_style.py` on its files before reporting. The same check runs in `.githooks/pre-commit`, the CI `docs` job and `backend/tests/test_comment_style.py`, so a narrating comment fails there even when nobody reads it. A comment that must keep a flagged word in its domain meaning carries `comment-style-ok: <reason>`. Review an agent's diff for comments that narrate the change it just made ("now uses", "fixed", "added for") as well as for code.
- Reason: a story comment goes stale when the story ends, misleads the next reader about today's behaviour, and means nothing to someone who was not in the conversation; short present-tense comments stay true as long as the code does.

## Plan Lifecycle

- `docs/plans/` holds live plans; closed ones live in `docs/plans/completed/` so a reader can tell what is still in progress. See [docs/plans/README.md](docs/plans/README.md).
- When the last phase of a plan is done and its Status table reads N/N, `git mv` it to `docs/plans/completed/`, rewrite every reference to the old path (including code comments), run `python scripts/check_doc_links.py` until it passes, and update the memory index. A plan that is only paused or has an open phase stays put.
- **Source files never reference plans.** Code, comments, docstrings, tests, migrations, stories and config must not name a plan document, a plan's phase, question number or "the plan" — plans are working papers that get archived and rewritten. Write the rationale itself in the comment (the why, in the present tense); for a decision with a longer account, cite `docs/decisions.md` or a durable doc (`docs/modules.md`, `docs/solution-architecture.md`, a policy). Plan references belong only in `docs/`, and not in the SOC 2 package either (`docs/soc2/`): audit evidence states the control and its rationale, and cites `docs/decisions.md` or code, never a plan or one of its phases (an entry of the decisions log is cited by its topic, not by "Phase N"). `scripts/check_doc_links.py` (and `backend/tests/test_doc_links.py`) fails on a source file or a `docs/soc2/` file naming a plan document or citing a "Phase N".
- Reason: a stale plan that reads as current misleads the next session, and an unchecked move leaves hundreds of dangling references. The checker also runs in CI's `docs` job, from `.githooks/pre-commit` and as `backend/tests/test_doc_links.py`.
- **Every plan ends with a security review phase.** The last phase of every new plan is a sweep of the repository's security issues and vulnerabilities, done before the plan is closed: open Dependabot alerts, code-scanning (CodeQL) alerts, and dependency and image scan findings (`pip-audit`, `npm audit`, Bandit, Semgrep, Gitleaks, the image scan), plus the identify → verify → remediate review the change-management policy requires for any area the plan touched. Upgrade each vulnerable dependency to a supported version (never pin an older one), fix each finding in code, and record the outcome in `docs/decisions.md`.
- Dependabot opens no pull requests (`open-pull-requests-limit: 0` in `.github/dependabot.yml`), so this phase is how dependency and GitHub Action updates, including pinned action SHAs, are made. A plan without the phase is not complete, and its Status table counts it.
- Reason: with automatic update pull requests off, nothing else moves a vulnerable dependency, and a fix made as part of a reviewed change keeps code, lockfile and tests in step instead of merging a bare version bump.
- **Every plan's final phase is a local CI test review, run before the pull request is created.** After the security review phase, the plan's last phase runs every check the pipeline defines (every job in `.github/workflows/`: backend, frontend, Storybook, Playwright, lint, type-check, docs, security scans) locally against the plan's branch, never by pushing and reading GitHub runs. Run the jobs with `act` where it works (`docs/development.md`, "Testing the pipeline locally with `act`"); for a job `act` cannot run, read the workflow and run the same commands directly (the project scripts, `pytest`, `vitest`, Playwright, `scripts/check_*.py`, linters, `mypy`, the scanners). Skip only what cannot run locally (for example Dependabot, registry pushes, the `docker-publish` job) and list each skipped job with its reason in the phase's close-out note. Each failure is fixed within that phase, without asking for further approval, until every runnable check passes; a flake is diagnosed to its root cause (never a timeout bump or a re-run as the fix), and a failure unrelated to the plan is fixed too, per the fix-don't-defer rule. Run backend `pytest` invocations one at a time. A plan without the phase is not complete, and its Status table counts it.
- Reason: a plan closed without running the whole pipeline has repeatedly left CI red for the next session to find; running every runnable check locally before the pull request exists means the pipeline is expected to be green on its first run.

## Docs Website Maintenance

- After developing a new feature or making a change to existing behaviour, review the documentation site under `docs/website/` to determine whether it needs updating as a result. This is a distinct check from the README/decisions-log/architecture-doc requirements elsewhere in this file — the docs website is a separate, published artifact (see `docs/plans/completed/docs-website-plan.md`) and does not get updated automatically just because those other docs were.
- Changes that move a measured number (a new module or record type, a change to a list, report, export or search path, a migration on a large table, worker or pool settings, a Python, PostgreSQL or uvicorn major bump) also prompt a review of the two performance pages: `docs/website/docs/installation-deployment/sizing-and-performance.mdx` and `docs/website/docs/reference/performance-testing-method.md`. Their numbers come from `docs/performance.md` (one set of numbers: change that first), their figures from `python3 perf/plot_results.py`, and `perf/run_baseline.sh` is the refresh.
- Make the judgement call on necessity explicitly: does the change add/remove/rename a user-facing feature, workflow, screen, API, config option, or concept the site documents or should document? If yes, update the relevant page(s) as part of the same change, following the site's existing structure, tone, and Mermaid-diagram conventions (see the Documentation Requirements section above). If no, no action is needed — do not pad the site with updates for purely internal/backend-only changes that have no user-visible surface.
- Treat this the same as the other "fix/update now, don't defer" rules in this file: if an update is deemed necessary, perform it in the same change rather than noting it for later.

## README Requirements

The README.md must always reflect the current state of the project.

When making significant changes, update the README to include:
- Project purpose
- Installation instructions
- Configuration requirements
- Usage examples
- Architecture overview
- Development workflow (a short section is sufficient — a pointer/summary linking to `docs/development.md` for the full local-setup/testing/linting/CI instructions satisfies this; the detailed how-to-hack-on-this-repo content belongs there, not duplicated inline)
- Known limitations
- Code Quality Rules
- Prefer clear, maintainable code over clever solutions.
- Do not introduce undocumented behaviour.
- Do not remove existing documentation unless it is incorrect.
- Update documentation when changing functionality.
- Add tests for new functionality.
- Code warnings (compiler/type-checker, linter, build-tool, and library deprecation warnings) must be fixed, not ignored, suppressed, or left in place. Do not silence a warning with an inline disable/ignore comment as a substitute for fixing it, unless the warning is a documented false positive.
- Fix `mypy` findings; never baseline, ignore or cast them away. Run `python scripts/check_mypy.py` (from `backend/`, with the project virtualenv) before finishing any backend change and leave it at zero findings. Narrow the type or correct the annotation (`services.lookups` and `tests/db_helpers.py` hold the shared helpers for an optional row). Never add a `# type: ignore` or loosen `pyproject.toml`'s mypy settings.
- Do not edit linting configs (e.g. eslint/ruff/flake8/tsconfig rule sets and similar) to disable, downgrade, or narrow a rule as a way to make a warning go away. Fix the underlying code instead. A rule change is only acceptable when the rule itself is wrong for the project, and that must be raised with the user explicitly rather than done silently.
- When a dependency's current version is flagged as deprecated (by the library itself, its registry, or a warning it emits), upgrade it to a supported version or replacement. Never downgrade or pin to an older version to make a deprecation warning go away.
- When you find an issue or bug — including one unrelated to the current task, discovered incidentally during a review, hardening pass, or test run — fix it as part of the same piece of work. Never classify it as "out of scope to fix"; document-and-defer is not an acceptable substitute for fixing it. A test that fails in any run is such an issue, even once, only under load, or in a file the change did not touch: "passes alone", "load-sensitive", "unrelated" and "already recorded in `docs/decisions.md`" are not reasons to leave it. Reproduce it (for example by running copies of the story or spec file in parallel), record what the page or state looked like at the failure, fix the cause (never a longer timeout or a re-run), and record it in `docs/decisions.md`.
- **A failure that appears only under load or concurrency is a scaling defect, never an environment excuse.** A test that fails with several workers, on a busy host or only in a full run (a timeout, a screen still "Loading…", a missing element, a slow request) means the product needs more time than it should when other work is running, and a real deployment with many users is that condition. Do not accept "the host was busy", "it passes serially" or "load flake" as the finding, and never raise a timeout, lower the worker count or re-run as the fix. Reproduce it deliberately (several copies of the spec in parallel, `--repeat-each` with `--workers`, a concurrent request loop against the endpoint), then read the evidence for what is slow: the trace's request timings, `pg_stat_statements` and the slowest statements, the statement count of the slow endpoints, lock waits, connection-pool waits and the number of requests a screen makes on load. Fix the cause in the product (a slow or repeated query, a request a screen makes that it does not need, a lock, an uncached lookup, a missing index, a chatty page) and prove it with a measurement before and after in `docs/decisions.md`, and a guard (a scaling-shape or write-ceiling test, a request-count assertion in the spec) so it cannot return. A test whose own expectation is unreasonably tight is fixed only after the measurement shows the product is fast and the expectation is the defect, with that measurement recorded.

## Testing Requirements

- Every new UI feature must come with a Playwright end-to-end test covering it — no UI feature is considered done until it has e2e coverage.
- Every new piece of frontend UI (component or page) must also have Storybook coverage set up as part of the same change — no new frontend development is considered done without accompanying Storybook stories, in addition to the Playwright e2e requirement above.
- Every backend change must come with a test that verifies the behaviour matches the request and pins it against future deviation/regression.
- `backend/scripts/seed_demo_data.py` (a small, realistic manual-demo dataset) and `backend/scripts/seed_e2e_dataset.py` (the fixed persona/org/project dataset the Playwright suite is written against) must be kept in sync with the current schema and feature set. Whenever a change adds/renames/removes a model field, table, enum value, or a whole feature area, check whether either script needs a corresponding update — new fields should be populated with a sensible demo value rather than left at a default that hides the feature, and a removed/renamed field or relationship must not be left referencing something that no longer exists. Treat a script that fails to run, or that no longer demonstrates a feature it used to, as a bug the same as a failing test.
- Tests (Playwright specs and backend pytest alike) must not depend on state left behind by another test, or by an earlier run of themselves, having already run — each test must pass whether it runs alone, first, last, or repeated back-to-back against the same database, not only as part of one specific full-suite ordering starting from a freshly seeded database. A spec that deletes/renames a named seed fixture (e.g. an action type called "Review") and then asserts that exact seeded name exists on a later run is non-idempotent — prefer creating and cleaning up the spec's own dynamically-named fixtures over mutating shared named seed data, or otherwise make the spec tolerant of already-mutated state. If you find a non-idempotent test while working on anything in this repo, fix it so it can be run standalone or out of order, per the general fix-don't-defer rule above — do not just note it and move on.
- **Every SQL query that returns more than one row has an explicit `ORDER BY`**, in application code and in tests alike (`select(...).order_by(...)`, `ORDER BY` in raw SQL). Postgres returns rows in no defined order without it, so a list that happens to come back in insertion order locally can come back in another order in CI, which has already caused a flaky failure (an audit-event list asserted in order). Order by the column that carries the meaning (`created_at` for events and history, the code or name for a list), and add a unique column (`id`) as a final tie-breaker whenever the first column can repeat. A query whose result is a single row, an aggregate, an existence check or a set compared without regard to order (`set(...)`, `sorted(...)` applied by the test) does not need one. When fixing a flaky test, look for an unordered query before looking at timing.
- Never run more than one `pytest` invocation against this repo's backend at the same time (including one left running in the background while you start another in the foreground, or two agents/sessions each running their own). All backend tests share one on-host/container test database, and two concurrent runs reliably wedge each other — spurious `ERROR`s and failures across unrelated test files, not a real regression — costing a full re-run to even tell the difference. Run pytest invocations strictly one at a time, and wait for one to fully finish (check backgrounded output, don't just fire another) before starting the next.

## IPv6 Support

- Every network listener this project ships (nginx, uvicorn, the MCP server, the docs server, any new service) must accept IPv6 as well as IPv4. IPv6 is never excluded intentionally: not to dodge a probe, a DNS quirk, a CI runner or an "IPv4 is enough" assumption.
- Reason: IPv6-only and IPv6-first hosts exist, and an IPv4-only listener fails there in ways that look like app faults (a container reported unhealthy while it works, a client that resolves `localhost` to `::1` and is refused).
- How: nginx gets both `listen PORT;` and `listen [::]:PORT;`; Python servers bind `::` (dual-stack on Linux) rather than `0.0.0.0`. Container health probes address `127.0.0.1` (`scripts/check_health_probes.py` enforces it) because that works on every host; that is a probe choice, not a licence to drop the IPv6 listener.
- If IPv6 genuinely breaks something, fix the cause or raise it with the user; do not remove IPv6 support to make it go away.

## Frontend Dependency Changes

- CI (`ci.yml`) and `frontend/Dockerfile` both install with Node 26; `frontend/.nvmrc` pins the same major version for local use (`nvm use` in `frontend/`). Keep all three in lockstep when bumping Node in future — a mismatched local Node major version bundles a different npm major version, which can resolve transitive optional dependencies differently and write a `package-lock.json` that passes locally but fails CI's `npm ci` with "Missing: `<pkg>` from lock file". This has happened repeatedly.
- After adding, removing, or bumping a package in `frontend/package.json`, run `frontend/scripts/sync-lockfile.sh` (extra arguments pass through to `npm install`, e.g. a package name to add) rather than a bare `npm install` — it refuses to run under the wrong Node major version and re-verifies with `npm ci` before you commit.
- A tracked pre-commit hook (`.githooks/pre-commit`, wired up automatically via `frontend`'s `postinstall` script) also runs `npm ci --dry-run` whenever `frontend/package.json` or `package-lock.json` is staged, and blocks the commit if they're out of sync — this doesn't replace the step above, it's the backstop for when it's skipped.

## Playwright MCP Usage

- Use the Playwright MCP browser tools (`mcp__playwright__*`) sparingly — driving a live browser through MCP consumes tokens much faster than reading code or running the Playwright test suite directly.
- Prefer running the existing Playwright spec suite (via the CLI/Docker Compose stack) for verification. Reserve the MCP browser tools for targeted, one-off investigation of something the spec suite and static code reading can't resolve (e.g. confirming an actual rendered UI state or chasing a hard-to-reproduce bug).

## Agent Tool Isolation

- Do not default to `isolation: "worktree"` when spawning implementation agents in this repo. Edit the working tree directly.
- Only use `isolation: "worktree"` when there's a concrete reason: multiple agents genuinely running in parallel over the same files, or the user explicitly wants an easy-rollback branch for a risky change.
- Run at most four background agents at the same time. Eighteen in parallel exhausted the account's usage limit within minutes, stopped every one of them mid-task and cost a resume round; split a large sweep into waves of four, each over its own files, and resume a stopped agent with SendMessage rather than starting a new one.
- Sequential background agents (one implementation pass after another, even across separate `Agent` calls) do not need isolation — nothing else is touching the repo concurrently, so a worktree adds `git merge`/`git worktree remove` bookkeeping and more complex resume prompts (exact worktree paths) for no benefit.

## Git Commits

- Never run `git commit` in this repo as the agent, even when a fix is small, already verified, or clearly needed to unblock CI/a PR. Staging and diffing (`git add` to inspect, `git diff`, `git status`) is fine; creating the commit itself is not.
- Finish the work, verify it, and hand it back described and ready to commit — the user commits it themselves. If the work is urgent (e.g. a failing PR check), say so and let them decide the timing, rather than committing to save a round trip.
- This applies regardless of how confident the fix is or how many times committing has been fine before in this session — each commit is the user's call, every time, not something a prior "yes" in the conversation extends to.

## Unreleased Work Is Not Legacy

- Treat anything introduced earlier on the current branch, and not yet on `main` or in a release, as a draft you may still reshape, not as an existing contract. Decide what is released by checking `main` (`git show main:<path>`, `git diff main --stat`), never by assuming that a thing in the working tree has shipped.
- For unreleased work, change the thing itself instead of layering compatibility on top of it: no redirect from an address, no alias, no accepted-but-deprecated field or parameter, no "earlier name still works", no data migration of rows that only exist on this branch, and no extension point whose only purpose is to carry such a shim. Rename, move or delete outright, and update every reference.
- Database migrations follow the same rule. A new module, table or column that has not been released gets one migration that creates it in its final shape: edit the branch's own migration (or fold a chain of them into one) rather than adding a follow-up that alters or backfills what the previous one just created. A migration that is already on `main` or in a release is never edited; it gets a new one. Say in the change when a local database must be reset because an unreleased migration was edited.
- Compatibility is owed only to what has shipped: an address, API shape, stored value or migration that is on `main` keeps working (or is deliberately retired with a stated reason in `docs/decisions.md`).
- Reason: compatibility code for something nobody ever used is dead weight that readers must understand, tests must cover and reviewers must question; it also makes a plan's own intermediate steps look like released behaviour. The user corrected this when a redirect mechanism was built for addresses that only existed earlier on the same branch (**Decided by: User**).

## Prefer the Flexible Reading

- When a request or a rule can be read narrowly or broadly, take the more flexible reading and build the capability, rather than restricting it on the agent's own judgment of what is sensible. Do not exclude, hide, limit or forbid a use because the agent cannot see why anyone would want it; a legitimate workflow the agent did not foresee is the likely reason it will be wanted. Examples: a template project copies everything (Stakeholders, Compliance assessments, links, the AI approvals setting), because a person who does not want something copied does not put it in the template; the Links panel offers to create a Change Request, since some workflows raise one from a finding.
- A restriction is added only for a stated safety, security, integrity or policy reason (an approval gate, tenant isolation, a Restricted-classified value), and the reason is written in `docs/decisions.md`. "It seemed unnecessary" and "it keeps the first version small" are not reasons. Where a restriction is genuinely warranted, raise it with the user as a question instead of shipping it as a default.
- This does not override the security and compliance rules above: flexibility means permitting more legitimate uses, never weakening an authorization check or an approval gate.

## Critical Thinking & Challenge

Do not blindly agree with the user. Treat their assumptions, proposals, and conclusions as hypotheses to evaluate. Actively look for flaws, risks, trade-offs, failure modes, missing information, and better alternatives.

If you disagree, say so clearly and near the top of the response. Give uncomfortable truths when they are relevant. Explain your reasoning and distinguish facts, assumptions, uncertainty, and judgement.

When the user pushes back, reconsider your reasoning but do not capitulate without genuinely new information or a valid flaw in your position. If you change your mind, explain why.

Think beyond the immediate request. Consider the underlying problem, future requirements, adjacent use cases, maintainability, and opportunities for simple, reusable designs. For example, when adding configuration, consider whether a general key/value or structured configuration is more appropriate than a single-purpose setting.

Think outside the box and suggest materially better approaches when you see them, but do not over-engineer for hypothetical needs. Keep future-proofing proportional to likely value.

Optimise for truth, correctness, robustness, and good decisions—not agreement or simply satisfying the literal request.