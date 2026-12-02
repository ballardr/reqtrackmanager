# Module 7 — Traceability & Governance — Implementation Plan

See [future-modules-2026-09-index.md](../future-modules-2026-09-index.md) for the
cross-cutting architecture referenced throughout, especially the
relationship-vs-traceability-vs-governance distinction table. The relationship
model comes from [Module 0 — Platform Foundations](module-00-platform-foundations-plan.md);
this module is its heaviest *consumer*.

**Source:** [future-modules-2026-09-overview.md](future-modules-2026-09-overview.md)
§17–28 (Traceability) and §29–36 (Governance), plus §14/11.1 (Requirement Types),
moved here from Module 5 Phase 1, and the requests in
[issue #41](https://github.com/ballardr/reqtrackmanager/issues/41) (Q18). This plan replaces the former separate Module 7
and Module 8 plans; Module 8 is no longer a separate number.

**Status:** Proposed, 2026-11-09. Phase 0 done 2026-11-25. Phases 1, 1b, 2, 3, 4, 5 and 6 done 2026-11-26; Phase 7 (steps 7a to 7k), Phase 7.5 (steps a to g), Phases 8, 9, 10 and 11 done 2026-11-26. Phases 12, 13 and 14 done 2026-11-28; Phases 15 and 16 done 2026-11-29; Phases 17 to 22 done 2026-11-30; Phases 23, 24, 24b, 24c, 25, 26 and 27 done 2026-12-01; Phases 28, 29, 30, 31, 32 and 33 done 2026-12-02. Phases 20 to 28 added 2026-11-30 from a review of the built screens (Q32 to Q36); the local CI test review moved from Phase 20 to Phase 29. Phases 26 to 29 (project policy control, project-owned profiles, policy and setup files) added 2026-12-01 from a further review (Q37 to Q40); the UI review, MCP verification, security review and local CI test review moved to Phases 30 to 33. **Decision tags:** every
decision says `Decided by: User` or `Decided by: Agent`.

## Status / Resume Here

38 / 38 phases complete. The plan is closed and ready for its pull request.

| # | Phase | Half | Status |
|---|-------|------|--------|
| 0 | Exploratory: audit of existing approval, review and lifecycle code; remaining decisions | both | [x] Done 2026-11-25 |
| 1 | Module skeleton, sub-components, `requires`, engine registration points | shared | [x] Done 2026-11-26 |
| 1b | Governance profiles: organisation policy sets that enforce, default or opt in per project | Governance | [x] Done 2026-11-26 |
| 2 | Lifecycle policies (extend the shipped lifecycle engine) | Governance | [x] Done 2026-11-26 |
| 3 | Approval policies (one check seam plus approver roles) | Governance | [x] Done 2026-11-26 |
| 4 | Review policies (engine extracted from Requirement and Risk reviews) | Governance | [x] Done 2026-11-26 |
| 5 | Baseline policies and the check-provider extension point | Governance | [x] Done 2026-11-26 |
| 6 | Governance Health (on demand and two snapshot modes) + Governance MCP tools | Governance | [x] Done 2026-11-26 |
| 7 | Move existing types onto the engine: 7a Risk reviews, 7b Decisions, 7c Context & Strategy, 7d Requirements, 7e Compliance approval, 7f Architecture lifecycles, 7g Stakeholders lifecycles, 7h Compliance reviews, 7i Project stages and phases, 7j Component tracks, 7k Pain Point acceptance | Governance | [x] Done 2026-11-26 (7a to 7k) |
| 7.5 | Stage governance follow-ups and flexible states (stage Health, allowed phases, phase and deadline reminders on the review engine, a profile-required workflow, custom states for other types, Compliance approval path) | Governance | [x] Done 2026-11-26 (a to g) |
| 8 | Governance frontend UI | Governance | [x] Done 2026-11-26 |
| 9 | Governance docs website coverage | Governance | [x] Done 2026-11-26 |
| 10 | Requirement types (moved from Module 5 Phase 1) | Traceability | [x] Done 2026-11-26 |
| 11 | Traceability rule configuration, including the requirement hierarchy | Traceability | [x] Done 2026-11-26 |
| 12 | Enforcement levels, status and baseline hand-off | Traceability | [x] Done 2026-11-28 |
| 13 | Traceability exceptions | Traceability | [x] Done 2026-11-28 |
| 14 | Cross-project traceability | Traceability | [x] Done 2026-11-28 |
| 15 | Matrices, coverage + Traceability MCP tools | Traceability | [x] Done 2026-11-29 |
| 16 | Traceability frontend UI | Traceability | [x] Done 2026-11-29 |
| 17 | Performance testing, review and fixes (both halves) | both | [x] Done 2026-11-30 |
| 18 | Traceability docs website coverage | Traceability | [x] Done 2026-11-30 |
| 19 | Security review | both | [x] Done 2026-11-30 |
| 20 | Demo data shows baseline checks in action | Governance | [x] Done 2026-11-30 |
| 21 | Exceptions as a Traceability tab; traceability settings under Governance | Traceability | [x] Done 2026-11-30 |
| 22 | Delivery status and Governance health as tabs of one page, named Project status | Governance | [x] Done 2026-11-30 |
| 23 | New rule and new matrix from template | Traceability | [x] Done 2026-12-01 |
| 24 | Required groups in governance profiles (membership and access) | Governance | [x] Done 2026-12-01 |
| 24b | Enforced profiles keep the module switched on | Governance | [x] Done 2026-12-01 |
| 24c | Auditable governance changes and authority over required groups | both | [x] Done 2026-12-01 |
| 25 | Groups as approvers, with an "only these may approve" option | Governance | [x] Done 2026-12-01 |
| 26 | Organisation control over project-defined policies | both | [x] Done 2026-12-01 |
| 27 | Project-owned governance profiles | Governance | [x] Done 2026-12-01 |
| 28 | Export and import of policies | both | [x] Done 2026-12-02 |
| 29 | Export and import of the full module setup | both | [x] Done 2026-12-02 |
| 30 | UI review of the configuration pages and forms | both | [x] Done 2026-12-02 |
| 31 | MCP tools verified with an AI client | both | [x] Done 2026-12-02 |
| 32 | Security review of Phases 20 to 31 | both | [x] Done 2026-12-02 |
| 33 | Local CI test review (last; before the pull request) | both | [x] Done 2026-12-02 |

The Governance half comes first because the baseline policy's check-provider
extension point (Phase 5) is what Traceability's "Required" level plugs into
(overview §3.1). Each half ships on its own.

## Why one module, and what it costs

Merging the two modules is **Decided by: User** (2026-11-09: combine, "use
sub-modules to allow only using some parts"). The existing sub-component tier
([docs/modules.md](../../modules.md) §2a) gives "use only some parts" without a second
module. The two halves share a vocabulary (enforcement level, baseline, exception
approval), one registry of governable types, one settings area and one docs section.

The merge costs, and the plan answers:

- **The old hard edge narrows.** Only Traceability's "Required" level needs Baseline
  policies. Rules, status, matrices and coverage work alone.
- **Sub-components had no dependency declaration.** Fixed by a generic `requires` field (Phase 1).
- **One entitlement and one role set.** Fixed by permission atoms per sub-component.
- **Bigger blast radius per migration and hardening pass.** Mitigated by shipping the
  halves separately, and by moving existing types onto the engine one at a time.

## Decisions (all answered 2026-11-09)

| # | Decision | Decided by |
|---|----------|-----------|
| Q1 | Module key `traceability`, display name "Traceability & Governance" | User |
| Q2 | All sub-components on when the module is switched on; admins opt parts out. The module itself is switched on only through the server default table (`ServerModuleDefault`), never by flipping `ModuleDefinition.default_enabled` | User (the table rule: Agent, from `CLAUDE.md`) |
| Q3 | A generic `requires` field on `ModuleSubComponentDefinition`, resolved in `is_module_subcomponent_enabled`; the toggle UI shows why a part is unavailable | User |
| Q4 | Permission atoms per sub-component, with module roles Traceability Manager and Governance Manager composed from them | User |
| Q5 | The generic engine is **extracted from existing code** (see "Existing implementations"), with an extensible registry of governable types | User |
| Q6 | Full review of what exists, then expand it: Requirements move onto the engine in a planned, verified step (Phase 7d), not left beside it | User ("Do a full review and expand on what exists") |
| Q7 | One review engine generalised from `RequirementReview` and the Risk review logic, then both migrated (7a, 7d) | User |
| Q8 | Governance Health supports on-demand **and** snapshot. A per-project setting picks the mode; on-demand is the default; a perf scenario measures where on-demand becomes slow and the result is shown as guidance in settings. Nothing is forced | User |
| Q9 | ~~Rule schema: one row per AND, a target-type list per OR, plus one optional condition per rule~~ **Superseded by Q19** | User (condition: Agent) |
| Q10 | **Rules are the only hierarchy (the type rank, Q31, is an input they read).** Requirement types are an ordered vocabulary; every "X must trace to Y" relationship, including multi-level chains, is a rule; the hierarchy screen is a tree derived from rules. No separate hierarchy model | User |
| Q10b | Requirement types become their own sub-component `requirement_types`; Module 5 Phase 1 moves here whole. **Narrowed 2026-11-26 (User):** the vocabulary and the type column are core (as Action Types), so no `requirement_types` sub-component exists; Module 5 Phase 1 still moves here whole | User |
| Q31 | **Requirement types carry a rank (priority)** separate from the list order: lower is higher, equal ranks are peers, null is unranked. It orders lists, exports and report layouts and is an input rules can read (for example a derivation link should not run from a lower-ranked type to a higher-ranked one); rules stay the one enforcement mechanism. Supersedes the part of Q10 that says the order carries no hierarchy meaning. Traceability Manager roles do not manage types (admin gates) | User (2026-11-26) |
| Q11 | An exception is approved through the Governance approval policy for its type when `approval_policies` is enabled, otherwise through a dedicated approve permission. The requester does not approve their own exception, except an organisation administrator where a separate approver is not required (revised 2026-11-28). The route stays `APPROVAL_ACTION_ROUTE_EXTRA` (human-only) | User |
| Q12 | Matrices: saved `TraceabilityMatrixDefinition` plus ad hoc views, always generated live | User |
| Q13 | "Required" with `baseline_policies` off is allowed and labelled "not enforced" everywhere; nothing silently pretends to block | User |
| Q14 | Nested-project fallback (the `resolve_effective_action_types` pattern) **and** organisation-level defaults that a project can hide and restore, for policies, rules, matrix definitions and requirement types. **Refined by Q24:** the organisation tier is chosen per table | User |
| Q15 | A traceability exception is a registered artefact type (`TEX-nnn`). It takes no links (added 2026-11-28) | User |
| Q16 | Users and groups on parity: review owners and exception requesters/approvers use the shared principal picker; approval policies name roles, satisfied by a user or a group holding the role | User |
| Q17 | MCP: write-enabled configuration for both halves (needs `MCP_WRITES_ENABLED` and the caller's RBAC); no tool can execute an approval or finalise a blocked transition | User |
| Q18 | [Issue #41](https://github.com/ballardr/reqtrackmanager/issues/41) (a requirement traceability matrix, "derived from" / "source of" columns in the requirements report, and orphan detection in the requirements list) is covered explicitly in Phases 15 and 16. These need no rules: they belong to `traceability_matrices` and work with `traceability_rules` off. "Orphan" means a record with no links of any kind; "no required link" is a separate rule-based status (Phase 12). The list filter and the link columns reach the core Requirements list and export through a generic extension point, never a Requirements-specific edit | Agent (scope from the issue) |
| Q19 | **A rule is a Boolean expression, not a flat row.** "Applies when" and "requires" are each a tree of any number of AND and OR groups, nested up to a depth limit; a condition leaf may be negated. The flat shape of Q9 is the one-leaf case, and the three §19 presets are ready-made trees. Details in Phase 11. | User (2026-11-25: "why can't rules be built up out of logic, using any number of and's and or's"); limits, storage and leaf fields: Agent |
| Q20 | The engine seams (lifecycle move, approval check, review engine, baseline check) live in **core `services/`**, each with the type's current behaviour as the built-in default. The module contributes policy through registered resolvers, so a project with Governance off behaves as today, and no core file imports from `modules/traceability/` | Agent (the Modular Feature System Boundary rule and the `services/lifecycles.py` precedent) |
| Q21 | Phase 2 **extends the shipped lifecycle engine** (`LifecycleDefinition`, `services/lifecycles.py`): registers Requirement and Change Request, surfaces lifecycle settings in Governance. No second transition table. *"No custom user-defined states" was the agent's addition to the user's instruction and is narrowed on 2026-11-26: a stage's phases, which are user-defined, register by phase kind (7i, 7j)* | User (2026-11-25); narrowed by User (2026-11-26) |
| Q22 | Phase 3 is **one approval check seam plus approver roles**: every approval path calls it, the default per type reproduces today's check, a policy names further roles that also satisfy it (another way to grant the same atom). No minimum-approvals (quorum) in this module | User (2026-11-25); consulting the `approve_baseline` atom for Requirements and Change Requests: Agent |
| Q23 | A baseline check that fails **refuses the whole baseline**, listing every failing record and check; nothing is approved or captured | User (2026-11-25) |
| Q24 | The organisation tier is chosen **per table**. Configuration rows (policies, rules, matrix definitions, requirement types) take Q14's hide/restore; settings that are not rows (lifecycle states, approval separation, snapshot mode) keep the requirement-plus-exemption pattern. Each table's phase states which. A configuration row's organisation tier is a profile (Q30) | User (2026-11-25, "both, per table"); the assignment: Agent |
| Q25 | Compliance approval stays with the Compliance module; it moves onto the engine only as the last, optional step 7e | User (2026-11-25) |
| Q26 | Governance Health mode is chosen **per project** from on-demand, snapshot at an interval, and snapshot on change; the organisation sets the default; a manual "Refresh now" exists in both snapshot modes. The interval refresh runs as a `ModuleScheduledJob` on the leader | User (modes, org default: 2026-11-25); job mechanism: Agent |
| Q27 | Phase 7 order: Risk, Decisions, Context & Strategy, Requirements, then 7e | User (2026-11-25) |
| Q28 | `requires`: a dependent sub-component is ineffective, never deleted, when its requirement is off, and the toggle says why | User (2026-11-25) |
| Q29 | Permission atoms: see Phase 0 result 6 | Agent |
| Q30 | **Governance profiles** are how an organisation sets policy for projects. A profile is a named set of policy rows (lifecycle, approval, review, baseline, traceability) with a mode and a target. Modes: **Enforced** (binds every targeted project; only a named exemption lifts it), **Default** (applies unless the project opts out), **Opt-in** (applies only where the project chooses it). Targets: all projects, an explicit project list, or a project with its nested children. A project may hold several profiles. This is the organisation tier that Q14 and Q24 refer to for configuration rows | User (2026-11-25: org policies for projects, enforceable on all, different policies for different kinds of project, some exempt, some opt-in; profiles chosen from three options); merge rules and exemption shape: Agent |
| Q32 | **Required groups.** A governance profile can require a group in every project it reaches: an existing organisation group, or a project group the profile defines and project managers populate. Members get project access with the roles the profile sets (Phase 24) | User (2026-11-30) |
| Q33 | An approval policy that names a group or role chooses, per record type, **may also approve** (today's behaviour) or **only these may approve** (Phase 25). Revises Q22's "another way to grant the same atom, never a competing path" for the second choice only; there is still no quorum | User (2026-11-30) |
| Q34 | A holder of `manage_org_governance` may define required groups, not only an organisation administrator. Such a holder can therefore give themselves access to a project; this is accepted and recorded in the access-control policy's Known Gaps | User (2026-11-30) |
| Q35 | Delivery status and Governance health are **tabs of one page**, with tooltips telling people where each is found (Phase 22) | User (2026-11-30) |
| Q36 | Organisation "Cross-project traceability" and project "Traceability rules" move into the Governance admin group; the one-item Traceability groups are removed. Traceability exceptions become a tab of the Traceability page (Phase 21) | User (2026-11-30) |
| Q37 | **The organisation controls whether projects define their own policies**, per policy kind (lifecycle, approval, review, baseline, traceability rules, matrices), with named project exemptions. Allowed unless the organisation says otherwise. The organisation can instead disallow a kind for most projects and allow it for named ones (Phase 26) | User (2026-12-01); the allowed default: User (option as asked); exemptions in both directions: Agent |
| Q38 | A project's policy of a disallowed kind is **kept but inactive**: stored, shown read-only as not in effect, in effect again when allowed (Phase 26) | User (2026-12-01) |
| Q39 | **Projects can own named governance profiles** and apply them to child projects, where the organisation allows it (Phase 27) | User (2026-12-01) |
| Q40 | Policies export and import as files at both levels (organisation profiles; a project's own policies), and a file from either level can be imported at either, with a preview (Phase 28). A full module setup file carries **all configuration**, including related core settings (requirement types, lifecycle settings, stage workflows), and no records (Phase 29) | User (2026-12-01) |
| Q41 | **An Enforced profile keeps the module on.** While one applies to a project, the module cannot be switched off there; it can once no Enforced profile applies. The organisation module settings warn before switching off. Replaces the Phase 24 answer that the project switch withdraws required groups (Phase 24b) | User (2026-12-01) |
| Q42 | **Adding or widening a required group needs the right to grant the roles it gives**, in the projects it reaches. This is an organisation setting, **off by default** (revised at the start of Phase 24c); only an organisation administrator can switch it. Off, the Q34 rule applies (`manage_org_governance` alone). Revises Q34 (Phase 24c) | User (2026-12-01) |
| Q43 | **Governance configuration changes are auditable**: audit events hold the values before and after, a project's hiding of a profile rule or matrix appears in its change log, and organisation-level audit events can be read and exported in the product. No version tables for rules or profiles (Phase 24c) | User (2026-12-01, recommendation accepted) |

## Sub-components

| Key | Half | Contains | Needs (`requires`) |
|-----|------|----------|-------|
| `lifecycle_policies` | Governance | Transition rules per artefact type | — |
| `approval_policies` | Governance | Role-based approval per artefact type | — |
| `review_policies` | Governance | Scheduled reassessment | — |
| `baseline_policies` | Governance | Pre-baseline checks, check-provider registry | — |
| `governance_health` | Governance | Live and snapshot aggregate view | — (shows what is enabled) |
| `traceability_rules` | Traceability | Rules, requirement hierarchy view, status, enforcement levels | — |
| `traceability_exceptions` | Traceability | Exceptions with approval | `traceability_rules` |
| `traceability_matrices` | Traceability | Matrix definitions, coverage | — (coverage by rule needs `traceability_rules`) |
| `cross_project_traceability` | Traceability | Links and rules across nested projects | `traceability_rules` |

```mermaid
flowchart TD
    BP["baseline_policies"]
    TR["traceability_rules"]
    TE["traceability_exceptions"]
    TM["traceability_matrices"]
    XP["cross_project_traceability"]
    GH["governance_health"]
    TE -->|requires| TR
    XP -->|requires| TR
    TR -. "Required level enforced only when" .-> BP
    TM -. "rule coverage needs" .-> TR
    GH -. "includes results of" .-> BP
    GH -. "includes results of" .-> TR
```

Solid: the sub-component cannot be effective without the other (its data is kept
when the requirement is switched off). Dotted: works alone; richer together, and the
UI says what is not enforced or not shown.

### Responsibility boundary (unchanged by the merge)

```mermaid
flowchart LR
    REL["Relationship model (Module 0)<br/>which links exist"]
    RULE["traceability_rules<br/>which links are expected, computes status"]
    BASE["baseline_policies<br/>what a missing link blocks"]
    REL --> RULE -->|"status per rule per record"| BASE
```

Traceability computes and exposes status and never blocks anything. Baseline
policy is the only place that blocks. Traceability code never calls a transition, and
Governance code never reads a rule table directly: it consults registered check providers.

## Existing implementations (audit, 2026-11-25)

Read in full for Phase 0 (`backend/app`). "Atom" is a permission atom (`services/permissions.py`).

| Type | Who may approve | State path | Review | Registered lifecycle |
|---|---|---|---|---|
| Requirement | Project Manager role through `get_effective_project_roles`; the `requirement:approve_baseline` atom is **not** consulted; MCP needs `require_ai_approvals_enabled` | Draft, Reviewed, Approved (locks edits; change through a change request), Archived; completion is an overlay flag | `RequirementVersion.review_date`, `reviewer_*`, `review_lead_days`; `RequirementReview` rows (Met, Failed) | None |
| Change Request | Project Manager role (`_require_project_manager`), MCP gate, row lock, separation | Submitted, In review, Approved, Rejected | None | None |
| Decision | Atom `(decision, approve_baseline, <Decision Type>)`, server admin bypass, MCP gate, row lock, separation; Reject needs a comment | Draft, Proposed, Under review, Approved (+ later states) | None | Yes (`modules/decisions/lifecycles.py`) |
| Context & Strategy (Strategy, Future State, Guiding Principle; org and project scope) | Module `*_approver` role **or** the type's atom, server admin bypass, separation; send-back needs a comment | Draft, Proposed, Under review, Approved, Active, Superseded, Retired | None | Yes |
| Risk | Accepted is gated by the `risk_acceptor` role; separation applies | Identified to Closed with optional treatment steps | `RiskVersion.review_date`; `RiskReview` rows with a rating snapshot | Yes |
| Compliance requirement assessment | Compliance officer role, MCP gate | `PENDING_APPROVAL`, `APPROVED`, `REJECTED` (`approval_state`) | Own reviews | No |

Shared today: `require_ai_approvals_enabled` (MCP channel), `APPROVAL_ACTION_ROUTE_EXTRA`, `services/approval_separation.py`
(creator may or may not approve, org requirement, exemptions), `services/lifecycles.py` (`check_move`, optional states,
organisation requirements, exemptions, skip steps), `services/audit.py`, atoms `manage_org_lifecycles` and
`manage_project_lifecycles`.

Principle for every migration (Phase 7): **the default policy for each type is today's behaviour**, so a project that
configures nothing behaves identically, and the existing test suite is the regression bar. The suites that pin it:
`tests/test_requirement_lifecycle.py`, `test_review_scheduling.py`, `test_stage_review_and_completion.py`,
`test_stage_workflows.py`, `test_approval_separation.py`, `test_ai_approvals_via_mcp.py`, `test_lifecycles.py`,
`test_api_lifecycles.py`, `test_lifecycle_skip.py`, `test_change_request_*`; per module `test_decisions_workflow.py`,
`test_decisions_ai_approvals_via_mcp.py`, `test_risk_lifecycle.py`, `test_risk_reviews.py` and the Context & Strategy API
suites.

## Phase 0 — Exploratory: audit and remaining decisions (done 2026-11-25)

**Why this phase exists:** the Governance engine is extracted from live, SOC 2 relevant code, so it had to be read in full
before any design was fixed. Approval is an access control, so `docs/soc2/policies/access-control-policy.md` and the
change-management policy bind it. Phase 0 changed no code.

### Result 1: behaviours the engine must reproduce exactly

1. **Requirement approval has four paths**, all ending in `RequirementStatus.APPROVED`: `POST .../approve`
   (`routers/requirements/workflow.py`), a full edit with status approved (`routers/requirements/core.py`), `decide_change_request`
   and the stage baseline (`services/baseline.py`, which approves every Draft or Reviewed requirement in bulk, rows locked in id
   order, the whole baseline refused when separation fails for one). Each applies approval separation.
2. `approve`: the role check runs **before** the existence check (403 before 404); the MCP gate follows; the version is locked
   for update; only Draft or Reviewed may be approved (409); the new version's change note reads "Approved directly" or
   "Approved via MCP" plus the comment; one `approved` audit event carries `via` and `comment`; a pubsub notice follows.
3. Decisions and Context & Strategy bypass for a server administrator; Requirements and Change Requests have no such branch.
4. Reject and send-back need a comment (Decision, Strategy types, a failed requirement review).
5. A **failed requirement review clears the completion overlay** with its own audit event (`completion_cleared_by_review`).
6. A requirement review does **not** move `review_date`; the requirement leaves the due list because a review dated on or
   after `review_date` exists. A Risk review **does**: it writes a new version with the next review date (required, in the
   future). The two schedule models differ and the engine must support both.
7. Reminders: requirements notify the reviewer principal (every member of a group) or, if nobody can be notified, the
   project managers, once per version (`review_reminder_sent_at`), starting `review_lead_days` (default
   `Project.review_reminder_lead_days_default`, 7) before the date. Risks send "due soon" (7 days, fixed) and "overdue", once
   per date (`*_notified_for`).
8. Review gate: the assigned reviewer (or a member of the reviewer group) or a project manager.
9. A baseline captures requirement versions plus every module snapshot provider's records; a manual baseline approves and
   locks nothing.

### Result 2: findings that change the plan

| # | Finding | Consequence |
|---|---|---|
| F1 | Lifecycle configuration and approval separation shipped on 2026-11-24, after this plan was written | Q21: Phase 2 extends them; Phase 3 builds on `approval_separation` |
| F2 | Requirements and baselining are **core**; a core file may not import from `modules/traceability/`, and Governance can be switched off | Q20: the seams live in core `services/` with today's behaviour as the default; the module only registers resolvers |
| F3 | The `requirement:approve_baseline` atom exists in the vocabulary but no Requirement or Change Request path consults it, so a custom role holding it cannot approve (fails closed) | Phase 3's seam consults the atom as an additional grant; this is an access-control change, so Phase 3 re-reads the access-control policy and logs the review. Recorded here, not changed in Phase 0 |
| F4 | A stage baseline **is** the approval act for drafts | A "required approvals" check cannot demand approval before the baseline that grants it. For requirements in a stage baseline it means every approval step the type's policy needs beyond the baselining actor; for a manual baseline and for module records it demands the record is already approved. Phase 5 states this per check |
| F5 | Due-date code compares against the server date (`date.today()`, `datetime.now(UTC).date()`) and one query compares a timestamp with a date | Phase 4: a calendar date compared interactively uses `effective_today()`; the sweep has no caller, so it uses the UTC date and says so |
| F6 | The requirement reminder sweep is a core job in `services/scheduler.py`; modules register jobs through `ModuleScheduledJob` | The review engine is a core service; its single sweep stays core and consumes each type's registered adapter; Governance Health's snapshot job is a `ModuleScheduledJob` |
| F7 | Action-to-requirement membership is an **untyped** `ArtefactLink` with the action as source | A rule's requirement leaf needs a direction and an "untyped" link choice |
| F8 | `ModuleDefinition.subtype_providers` returns names for permission atoms only; nothing maps a record to its sub-type | Phase 1 adds a generic record sub-type provider (`record -> sub-type key`), so a rule can say "Project Requirement" or "Verification action" |
| F9 | The Compliance Requirement is not a registered artefact type | A rule can target it only after Module 9 Phase 1; the Traceability acceptance criterion reads "once registered" |
| F10 | Health aggregates could reveal counts of records a viewer may not open | Phase 6: Health counts only types the viewer holds `view` on, in modules enabled for the project |
| F11 | The plan's "governable-type registry" would be a fourth list beside `lifecycles`, `baseline_snapshots` and the approval gates | No separate list: a type is governable by the registrations it already has plus the new `review_adapters` and `baseline_check_providers` |
| F12 | The overview asks for organisation policy that can be enforced and can differ per kind of project; the product has no project type | Q30: governance profiles (Phase 1b) |

### Result 3: engine seams

```mermaid
flowchart LR
    TYPES["Governed types<br/>Requirement, Change Request, Decision,<br/>Strategy types, Risk"]
    subgraph CORE["Core seams in services (default = today's behaviour)"]
        LC["lifecycles.check_move"]
        AP["approval check"]
        RV["review engine"]
        BC["baseline check"]
    end
    subgraph GOV["Governance module"]
        POL["profile and policy resolvers"]
    end
    TRC["Traceability check provider"]
    CMP["Compliance check provider"]
    TYPES --> CORE
    CORE -->|"only when the module is on"| POL
    TRC -->|registers| BC
    CMP -->|registers| BC
```

Each seam asks its registered resolvers for the policy that applies, and falls back to the type's built-in default when
Governance is off, no resolver answers, or the project configures nothing.

### Result 4: rule schema checked against the overview (§18, §19, §21, §23)

| Example | Expressed as |
|---|---|
| Project Requirement, Derived From, Stakeholder Requirement, min 1, mandatory (§18) | Source (requirement, sub-type Project); one leaf: link type Derived From, outgoing, target (requirement, sub-type Stakeholder), min 1; level Required |
| No linking required (§19) | No rule, or an Informational rule |
| Type linking required | One leaf, one target type |
| Type and/or Compliance | One leaf whose target set holds both types (OR), or an `any` group of two leaves |
| Required one of several, or all of several, minimum and maximum, specific link types | `any` or `all` groups, `min`/`max` on a leaf, a link-type set on a leaf |
| Business Requirement AND Verification Action (§19) | An `all` group of two leaves; the verification leaf is incoming, **untyped**, from (action, sub-type Verification) (F7) |
| Conditional rule | `applies_when` tree, for example sub-type is Project AND component is X |
| Multi-level chain (§23) | One rule per level; the hierarchy view is a tree derived from rules |
| Per-requirement checkmarks (§21) | One result per leaf, shown against the leaf's label |

The `is_mandatory` column of Q9 is dropped: the enforcement level carries it (Informational is optional).

### Result 5: relationship model

`create_link` validates both ends only against the registry (`get_all_registered_artefact_types`), link-type source and target
restrictions are optional (`None` = any type), and cross-level links carry `source_project_id`/`target_project_id`. Arbitrary
type pairs need no per-pair code. **Module 5:** its plan confirms nothing in its Phases 2 and 3 depends on type order carrying
hierarchy meaning.

### Result 6: permission atoms (Q29)

Existing atoms `manage_org_lifecycles` and `manage_project_lifecycles` stay for lifecycle settings and approval separation.
New administrative atoms, added to `ADMINISTRATIVE_PERMISSIONS`:

| Atom | Covers | Held by |
|---|---|---|
| `manage_org_governance` | Profiles, and organisation-level approval, review and baseline policy | Organisation administrators; module role Governance Manager (organisation scope) |
| `manage_project_governance` | A project's approval, review and baseline policy, profile opt-in and opt-out, Health mode | Project administrators and managers in their project; module role Governance Manager (project scope) |
| `manage_org_traceability` | Organisation requirement types, rules, matrix definitions | Organisation administrators; Traceability Manager (organisation scope) |
| `manage_project_traceability` | A project's requirement types, rules, enforcement, matrices | Project administrators and managers; Traceability Manager (project scope) |
| `approve_traceability_exceptions` | Approving an exception when `approval_policies` is off (Q11) | Project managers; a custom role |

Exceptions use the ordinary record atoms (`traceability_exception:*`). The requester never approves their own exception.

### Result 7: open items, resolved

Compliance approval: stays with Compliance, optional 7e (Q25). Rule conditions: boolean trees (Q19). Snapshots: per project,
two modes, organisation default (Q26). Migration order: Q27. `requires`: Q28. Module 5: confirmed (Result 5).

**Exit criteria met:** audit complete, every open item answered by the user, results above.

## Phase 1 — Module skeleton, sub-components, engine registration hooks (done 2026-11-26)

**Scope:** `backend/app/modules/traceability/` and `frontend/src/modules/traceability/`;
`ModuleDefinition` with the ten `sub_components` (nine after Phase 10); the `requires` field with tests across the project, organisation and
registry tiers (Q28: ineffective, data kept, the toggle says why); the new generic registration fields on
`ModuleDefinition` and their registries in `modules/registry.py`: `review_adapters`, `baseline_check_providers`,
`record_subtypes` (F8), policy resolvers for the seams of Result 3; the five administrative atoms of Result 6 and the two
module roles. No separate governable-type list (F11).

**Why / risk / outcome:** one registration point so later phases add behaviour without touching core files. The risk is the
core-boundary failure mode: no core file imports from `modules/traceability/`, and no per-module value is added to a core
enum or column. Outcome: the module can be enabled with every part independently switchable and dependency-checked.

**Built (account in `docs/decisions.md`, "Module 7 Phase 1"; contracts in `docs/modules.md` §2a and §4l16):**

- `backend/app/modules/traceability/` and `frontend/src/modules/traceability/module.ts`: ten sub-components (nine after Phase 10), `requires` on
  `traceability_exceptions` and `cross_project_traceability`, four role definitions, `default_enabled=False`.
- `requires` on `ModuleSubComponentDefinition`, resolved at the project and organisation tiers, validated when
  `ModuleDefinition` is built, reported as `blocked_by` by both sub-component list endpoints and shown by
  `ModuleSettingsList` ("Inactive until X is on.").
- `modules/seams.py` (contracts) and `services/governance_seams.py` (project resolution): `policy_resolvers`,
  `baseline_check_providers`, `review_adapters`, `record_subtypes` and `administrative_permissions` on `ModuleDefinition`; core
  registers the requirement action's type (`services/record_subtypes_core.py`).
- **Deviation from this plan's wording:** the five atoms are `ModuleDefinition.administrative_permissions`, not additions to core's
  `ADMINISTRATIVE_PERMISSIONS` (that would hand-edit a core file per module). The seam contracts are minimal; Phases 2 to 5
  extend them. Not built here, by design: the requirement sub-type (Phase 10), any seam consumer (Phases 2 to 5, 7).
- Tests: `tests/test_module_subcomponent_requires.py`, `tests/test_governance_seams.py`,
  `app/modules/traceability/tests/test_traceability_module.py`; stories for `ModuleSettingsList`, Org Admin and Project Admin;
  Playwright `traceability-sub-component-requires.spec.ts`.

## Phase 1b — Governance profiles

**Scope** (Q30): `GovernanceProfile` (organisation-owned: name, mode Enforced, Default or Opt-in, target), its targets
(all projects, an explicit project list, a project with its nested children), per-project opt-in and opt-out, and named
exemptions from an Enforced profile (as `OrganizationLifecycleExemption`, with "include nested projects"). A profile
contributes policy rows through the `profile_id` column each policy table carries; the profile mechanism itself holds no
policy. The resolver contract (a `ProfileContributor` registered on `ModuleDefinition`) lets each later phase's table take
part, so the profile screens and bundles need no per-table code.

**Resolution:** a project's effective policy is, for each policy kind: the Enforced profiles that target it (an exempt
project is skipped), then its own opted-in and Default profiles it has not opted out of, then its own rows, then the nearest
ancestor project's (the nested fallback), then the built-in default. An Enforced profile beats a project's own choice and
cannot be relaxed by an import. Where two profiles set the same policy, each kind states its merge rule in its own phase and
the UI names the winning source.

**Design decisions to record in `docs/decisions.md`:** profile changes write one audit event each (keys only); an
organisation administrator or `manage_org_governance` holder manages profiles, `manage_project_governance` opts a project
in or out; the profile list, targets, exemptions and each project's chosen profiles travel in the organisation and project
bundles (an import never relaxes an Enforced profile); profiles are organisation configuration, not project template content
(`template_configuration_keys` for the project's opt-ins).

**Why:** the organisation needs one place to say "every regulated project runs these policies, some projects are exempt,
others may choose them", without repeating targeting on each table. The profile screens themselves ship in Phase 8.

**Built (account in `docs/decisions.md`, "Module 7 Phase 1b"; contract in `docs/modules.md` §4l17):**

- `modules/traceability/`: `models.py` (`governance_profiles`, `_targets`, `_exemptions`, `_choices`), migration `0210`,
  `profile_resolution.py` (the one outcome rule: `enforced`, `exempt`, `default`, `opted_out`, `opted_in`, `available`,
  `not_targeted`; `applicable_profiles`), `profiles.py` (writes, one audit event each), `router.py` (organisation API,
  `manage_org_governance`), `project_router.py` (a project's view and choices, `manage_project_governance`), `bundle.py`.
- **Deviations from this plan's wording (Decided by: Agent):** two target kinds (`all_projects`, `selected_projects`) with
  `include_children` per target express the three targets; exemptions belong to Enforced profiles only and choices to
  Default (opt out) and Opt-in (opt in) only; a project's choice never reaches its children; a profile may be targeted at
  no project yet.
- Generic extension points: `ModuleDefinition.profile_contributors` (`ProfileContributor`) and
  `ModuleOrgBundleHooks.export_with_projects` / `import_with_projects` (organisation content that names projects).
- Not built here, by design: the profile screens, their stories and Playwright specs (Phase 8), the policy tables that
  register a contributor (Phases 2 to 5), MCP tools (Phase 6) and the docs website page (Phase 9).
- Tests: `modules/traceability/tests/test_governance_profiles.py` (API, permissions, outcomes, order, audit, contributors)
  and `test_governance_profiles_bundle.py` (organisation round trip, merge, project choices, Enforced never relaxed).

## Phase 2 — Lifecycle policies (`lifecycle_policies`)

**Scope** (§31, Q21): extend `LifecycleDefinition` and `services/lifecycles.py`, never a second transition table. Register
Requirement and Change Request (neither has a definition today; their state enums, locks and content guards stay with them,
and the path, optional states and gated state are declared from the code the audit read). Surface the shipped settings
(optional states, organisation requirements, exemptions, skip steps) in the Governance settings and Health. Custom
user-defined states are out: each type's state enum drives guards, locks and content checks. The organisation tier is the
shipped requirement-plus-exemption pattern (Q24); a profile (Phase 1b) may carry the same settings as part of a set.

**Built (account in `docs/decisions.md`, "Module 7 Phase 2"; contract in `docs/modules.md` §4l15 and §4l17):**

- `services/lifecycles_core.py` registers `requirement` (Draft, Reviewed optional, Approved gated; Archived off the path) and
  `change_request` (Draft, Submitted, Approved gated; Rejected, Withdrawn and In review off the path; no optional state), merged by
  `get_lifecycles` with module key `""`. Their transition tables are the moves the endpoints allow, pinned by
  `tests/test_core_lifecycles.py`, which drives the real API.
- **Enforcement waits for 7d** (**Decided by: User**, "we aren't shipping prior"): neither type's endpoints call `check_move` yet,
  so a requirement's Reviewed switch is stored and has no effect until Phase 7d.
- **Profiles carry lifecycle policy** (**Decided by: User**): `governance_lifecycle_requirements` and
  `governance_lifecycle_skip_policies` (added to unreleased migration `0210`; a local database that already ran it needs a reset),
  `modules/traceability/lifecycle_policy.py` (writes, the seam answer, the `lifecycle` `ProfileContributor`) and
  `GET`/`PUT /profiles/{id}/lifecycle[/{type}|/skip]` under `manage_org_governance` and the `lifecycle_policies` part.
- **Seam contract reshaped** (Agent): `PolicyResolver` gives exactly one of `resolve` and `resolve_project`; `LifecyclePolicy` and
  `governance_seams.resolve_project_policy` are the lifecycle answer. `services.lifecycles` unions the organisation's and every
  applicable profile's required states and bans on skipping; the project response names the sources (`required_by_profiles`,
  `skip.forbidden_by_profiles`).
- **Deviation from this plan's wording:** "surface in the Governance settings and Health" is the API and the typed response fields;
  the screens are Phase 8 and Health is Phase 6.
- Tests: `modules/traceability/tests/test_governance_lifecycle_policy.py`, `tests/test_core_lifecycles.py`, the extended
  `tests/test_governance_seams.py`; the existing lifecycle, approval separation and profile suites pass.

## Phase 3 — Approval policies (`approval_policies`)

**Scope** (§32, Q22): one core function every approval path calls, replacing the five hand-written checks (the four
Requirement paths, Change Request decide, Decision, the Context & Strategy types, Risk acceptance). The default per type
reproduces today's check exactly (Result 1), including the 403-before-404 order and the server-administrator behaviour. A
policy (project row or profile row) names further roles (module, project or custom) that also satisfy the check, so it is
another way to grant the same atom, never a competing path; Decision Management's `(decision, approve_baseline, subtype)`
binding is unchanged. The seam also consults `requirement:approve_baseline` for Requirements and Change Requests (F3).
Group-held roles count through effective membership (`services/rbac.py`); policies name roles, never people. Approval
separation, the MCP gate and `APPROVAL_ACTION_ROUTE_EXTRA` stay where they are and run from the seam. No minimum-approvals
(quorum) feature.

**Why:** without centralising this, each approval path keeps drifting independently. **Security:** the access-control policy
is re-read first, and the F3 change and the identify, verify, remediate review go in `docs/decisions.md`.

**Built (account in `docs/decisions.md`, "Module 7 Phase 3"; contract in `docs/modules.md` §4l17):**

- Core `services/approval_policy.py`: `require_approver` / `may_approve` (the caller's default, then the type's `approve_baseline` atom, then the policy's roles), `holds_role` (project, module, custom; held, never composed, through new `rbac.user_holds_module_role` and `held_custom_role_ids`), the role vocabulary (`role_options`, `validate_roles`). `seams.ApproverRole` and `ApprovalPolicy` are the seam's answer.
- Paths on the check, each keeping its default and message: Requirement `approve` and edit-to-Approved (`require_requirement_approver`), Change Request decision and preview, Decision, Strategy, Future State, Guiding Principle, Risk acceptance. F3 is closed: the atom is consulted for Requirements and Change Requests.
- **Stage locking (Decided by: User):** policy roles for `requirement` may also enter or leave a locked phase of a stage or component track, and make no other move (`stage_workflows.may_lock_phases`, `rbac.require_project_manage_or`, `ProjectStageOut.can_lock`). This was the agent's recommendation to refuse; recorded for review.
- Module: tables `governance_approval_policies` and `_roles` (unreleased migration `0210`, edited in place: a local database that already ran it needs the two tables), `approval_policy.py` (writes with audit, `GovernanceSeam.APPROVAL` resolver, `approval` contributor, project bundle rows), profile and project routes, `activity_metadata_types`, `template_configuration_keys` extended.
- **Deviations from this plan's wording (Decided by: Agent):** no minimum-approvals feature (as Q22); a project's own row (not only a profile's) carries roles, with the nested fallback per type; pain points and open questions have no approval gate and are unchanged.
- Not built here, by design: the screens, their stories and Playwright specs (Phase 8), MCP tools (Phase 6), the docs website page (Phase 9), moving each type's own checks into one registry (Phase 7).
- Tests: `modules/traceability/tests/test_governance_approval_policy.py` (routes, validation, every path, separation, held roles, profile tiers, nested fallback, stage and track locking, bundles), `tests/test_approval_policy_seam.py` (the seam with no Governance module); the existing approval, stage, baseline, decision, risk and strategy suites pass unchanged.

## Phase 4 — Review policies (`review_policies`)

**Scope** (§33): interval, owner, due date, reminder, outcome, next review date, generalised
from `RequirementReview` and the Risk review logic (Q7). Due dates are calendar dates
(`date`, a person's calendar date). Interactive due lists compare with `effective_today()`; the single daily sweep has no
caller, so it compares with the UTC date and the reason is stated in code and docs (F5). Owners are principals (Q16). The
engine is a core service (Q20) that takes a type's `ReviewAdapter` (how its schedule is stored, how a review resets it:
Requirement leaves the date and relies on a later review, Risk writes the next date, and what each notifies), so both
existing models are expressible. The default policy has no interval, so Requirements keep today's behaviour; an interval is
optional and additive. The core reminder sweep becomes one job over the registered adapters. Test the boundary hours (a due
date at UTC+10 and UTC-8).

**Built (account in `docs/decisions.md`, "Module 7 Phase 4"; contract in `docs/modules.md` §4l17):**

- Core `services/review_engine.py`: `review_policy` (the seam answer, default none), `due_reviews`, `send_review_reminders` (the one
  sweep over adapters: record's reviewer, else the policy's default owner, else the project managers), `next_due_date`,
  `check_next_review_date`, `reminder_lead_days`, `reminder_open`. `ReviewAdapter` gained `pending_reminders`, `mark_reminded`
  and `notification_type`; `ReviewPolicy` and `ReviewReminder` are new. The requirement's adapter is core
  (`services/reviews.py`, `CORE_REVIEW_ADAPTERS`, module key `""`); the existing requirement review tests pass unchanged.
- Module: `GovernanceReviewPolicy` (unreleased migration `0210`, edited in place: a local database that already ran it needs the
  table), `review_policy.py` (writes with audit, the `GovernanceSeam.REVIEW` resolver, the `review` contributor, project bundle
  rows), profile and project routes, a `PrincipalReference` for the default owner.
- **The interval is engine-only until 7a and 7d (Decided by: User, 2026-11-26).** The policy stores and merges it and the engine
  offers the scheduling rules, but no shipped type applies it yet. The policy also carries a reminder lead and a default owner
  (Decided by: User), which take effect on requirements now.
- **Defect fixed:** a review was compared as an instant with the due date as UTC midnight, leaving a requirement reviewed on its due
  morning at UTC+10 overdue; a review now clears a due date once the date has begun anywhere (UTC+14). The due lists compare with
  `effective_today()`, the sweep with the UTC date.
- **Deviations from this plan's wording (Decided by: Agent):** Risk keeps its own reminder sweep and registers no adapter until 7a
  (its "due soon" and "overdue" notices, once per date, extend the contract then); the requirement review route and the
  requirement's review-date writes stay where they are until 7d.
- Not built here, by design: the screens (Phase 8), MCP tools (Phase 6), the docs website page (Phase 9), moving Risk (7a) and the
  requirement review route (7d).
- Tests: `modules/traceability/tests/test_governance_review_policy.py` (routes, validation, merge, nested fallback, the sweep's lead
  and default owner, audit, bundles); `tests/test_review_engine.py` (the core engine without the module: default sweep, boundary
  hours, interval and lead rules, a second schedule model through a fake adapter); the existing review, principal, lifecycle,
  approval and seam suites pass.

## Phase 5 — Baseline policies and check providers (`baseline_policies`) (done 2026-11-26)

**Scope** (§34): configurable pre-baseline checks (required fields, required approvals,
traceability, verification, compliance), none mandatory per project, resolved through the
check-provider registry. Built-in providers: required fields and required approvals.
Traceability (Phase 12) and Compliance (Module 9) register theirs through the same hook. The check seam is core
(`services/baseline.py` calls it); the module supplies which checks a project's policy enables. A failing check **refuses the
whole baseline** and lists every failing record and check (Q23); nothing is approved or captured. A policy chooses whether it
applies to stage baselines, manual baselines or both (default: stage only, since a manual baseline approves and locks
nothing). What "required approvals" means in a stage baseline is Result 2 F4. Stage baselining is a consumer, moved in Phase 7d.

**Why:** the rule says a link is required; the baseline policy says a missing link blocks
baselining. Without it Traceability would be purely informational.

**Built (account in `docs/decisions.md`, "Module 7 Phase 5"; contract in `docs/modules.md` §4l17):**

- Core `services/baseline.py`: `active_checks`, `check_baseline`, `preview_checks` (reused by Phase 6), `BaselineRefused` and
  `refusal_detail`. Stage and manual baselines run the enabled checks before anything is approved or written; a failure is a 409
  whose `detail` is `{message, failures[]}` from the stage transition, the component track transition and the manual baseline
  route. With checks enabled the module records are captured once and the same capture is stored.
- Seam: `BaselinePolicy(stage_checks, manual_checks)` through `GovernanceSeam.BASELINE`; `BaselineCheckFailure.code`; an empty
  `BaselineCheckProvider.artefact_types` means every type the baseline holds.
- Module: tables `governance_baseline_policies`, `_checks` and `_required_fields` (unreleased migration `0210`, edited in place:
  a local database that already ran it needs the three tables), `baseline_policy.py` (writes with audit, resolver, `baseline`
  contributor, project bundle row `governance_baseline_policy`, template configuration), `baseline_checks.py` (the two checks),
  profile routes `/profiles/{id}/baseline[/fields]`, project routes `/baseline-policy` and the preview `/baseline-checks`.
- **Required fields are any type's list columns (Decided by: User)**, custom fields included; **the review-deadline sweep skips a
  refused stage, retries daily and notifies the managers once per distinct set of failures (Decided by: User)**, through the new
  notification type `stage_baseline_refused`, switched by the baseline policy's `notify_managers` flag (default on, any
  applying policy asking for it keeps it on) and then each person's own preference for it.
- **Required approvals (Decided by: Agent, F4):** a stage baseline checks that the person may approve requirements and that
  separation allows each draft they created; a manual baseline needs approved requirements. A guard test fails when a type gains
  both an approval gate and a snapshot provider without an entry.
- **Deviations from this plan's wording (Decided by: Agent):** a policy keeps `applies_to_stage` / `applies_to_manual` per source
  (stage by default); a preview route is added for the screens and Health; a defect found on the way is fixed: one stage the
  approval rules refused (a required separate approver) stopped the whole review-deadline sweep.
- Not built here, by design: the screens (Phase 8), the check providers of Traceability (Phase 12) and Compliance (Module 9), MCP
  tools (Phase 6), the docs website page (Phase 9), and moving the stage baseline's own approval onto the engine (7d).
- Tests: `modules/traceability/tests/test_governance_baseline_policy.py` (routes, validation, merge, nested fallback, both checks
  end to end, kinds, preview, bundles) and `tests/test_baseline_checks.py` (the core seam with a fake module and no Governance:
  default, whole-baseline refusal, single capture, kinds, preview, the sweep and its notice); the existing baseline, stage,
  component stage, approval and seam suites pass.

## Phase 6 — Governance Health (`governance_health`) + Governance MCP tools (done 2026-11-26)

**Scope** (§35): percentage complete per governed category, open-question count, plus the
results of whichever check providers are enabled. Three modes (Q8, Q26): on-demand, snapshot at an interval, and snapshot
on change, chosen per project with the organisation setting the default; snapshots are labelled with their time, the
interval refresh is a `ModuleScheduledJob` on the leader, a change marks the snapshot stale and recomputes it lazily, and
"Refresh now" is offered in both. Health counts only record types the viewer holds `view` on (F10). A perf scenario in `perf/loadgen/scenarios.py` (with its budget rule) measures where on-demand becomes slow, and its
result sets the guidance threshold shown in settings.

**MCP tools** (the MCP and docs-website treatment for every unbuilt module is **Decided by:
User**, 2026-09-21; placement and names **Decided by: Agent**): policy configuration and "get
governance health", per [docs/modules.md](../../modules.md) §6, write-enabled per Q17. **No tool
may execute an approval:** a content module's `approve`/`reject` route, or any override that
finalises a blocked baseline or transition, is marked
`openapi_extra=APPROVAL_ACTION_ROUTE_EXTRA`, which excludes it from the manifest wherever
it physically lives. Update the module's `mcp_guidance.md` and run
`python scripts/generate_mcp_module_tools_reference.py` in `backend/`.

**Built (account in `docs/decisions.md`, "Module 7 Phase 6"; contract in `docs/modules.md` §4l17):**

- **Categories are a registration point.** `modules/seams.py` `HealthProvider` / `HealthMeasure` and `ModuleDefinition.health_providers` (read through `registry.get_health_providers`): one grouped statement per type, the project's own live records, `completion` (share done, rounded down) or `outstanding` (count open). Core registers the Requirement and the Change Request (`services/health_core.py`); Decisions, Risk and Context & Strategy (strategy, future state, guiding principle, open question) register their own in `<module>/health.py`, so a new type adds a provider and nothing else.
- **Three modes** (Q8, Q26): `governance_health_defaults` (organisation), `governance_health_settings` (project; null follows the organisation) and `governance_health_snapshots` (one row per project, counts only), in unreleased migration `0210`. `snapshot_on_change` finds a change from the audit trail (an event of a governed type newer than `computed_at`) and recomputes lazily under a per-project advisory lock; `snapshot_interval` is refreshed by the hourly `health_snapshots` job (`ModuleScheduledJob.hour` may now be `None`), with the intervals 1, 6, 12, 24 hours and 2, 3, 5, 7, 10, 14 days (**Decided by: User**, with the day steps). A reader that cannot take the lock is served the stored snapshot flagged stale.
- **Baseline checks run as a person (Decided by: User, 2026-11-26).** Asked how a snapshot, which has no person, handles the check results, the answer was a configured runner or person-run only. `GovernanceHealthSettings.checks_runner_id` names an active user with a role in the project (re-checked at every refresh); with none, only Refresh now runs the checks (as the caller) and any other refresh carries the last results forward with `run_by`, `run_at` and a `carried_forward` status. `services.baseline.evaluate_checks` reads a project's checks as baseline readiness. The control sits in the health settings, which the Phase 8 screen places beside the baseline checks.
- **Counts only, then the viewer's rights (F10).** A snapshot never holds a code or title; `restrict_to_viewer` drops every category, review row and check type the viewer lacks `view` on.
- **MCP.** 29 tools (`mcp_tools.py`, `mcp_guidance.md`, `module-tools.md` regenerated) covering health, a project's profile choice and approval, review and baseline policy with the check preview, and the organisation's profiles and policy. Deleting a profile and adding or removing an exemption have no tool (**Decided by: Agent**: each lifts a control an organisation enforces); no tool approves or finalises a baseline.
- **Perf.** Scenario `governance_health` (`perf/loadgen/scenarios.py`, `perf/lib/catalog.py`, a list-class rule in `perf/budgets.yaml`); the guidance threshold shown beside the mode setting is `health.ON_DEMAND_GUIDANCE_RECORDS` (300 records while checks are enabled; measurement in the decisions entry).
- **Deviations from this plan's wording (Decided by: Agent):** the per-category "percentage complete" is the share of a type's live records at its settled outcome (each provider documents it), and a count outstanding for the Change Request and the Open Question; a core type is a `HealthProvider` too, so Health works with the types of any module that is on; the core Requirement and Change Request endpoints are untouched.
- Not built here, by design: the screens (Phase 8), the docs website page (Phase 9), the traceability and compliance results in Health (they register check providers in Phase 12 and Module 9 and appear with no further edit).
- Tests: `modules/traceability/tests/test_governance_health.py` (gating, permissions, settings, live figures, viewer restriction, reviews against the caller's day, both snapshot modes, the lock, the sweep, runner and carried-forward checks, bundles, MCP), `test_governance_health_categories.py` (each module's categories), `tests/test_health_core.py` (the registration point and `evaluate_checks` with no module); the bundle template test and the MCP reference test pass.

## Phase 7 — Move existing types onto the engine

One verified step per type, each its own change with its own decisions-log review
(identify → verify → remediate), in the order of Q27. Each step: the default
policy reproduces today's behaviour; the type's existing tests pass unchanged; a parity test
runs the old and new paths on the same inputs; the audit events, notifications and locks are
identical; the SOC 2 access-control policy is re-read before the approval path changes.

| Step | Type | What moves |
|---|---|---|
| 7a | Risk | Review scheduling onto the review engine |
| 7b | Decisions | Approval and lifecycle rules onto the engine, keeping the permission atom |
| 7c | Context & Strategy | Approval and lifecycle rules |
| 7d | Requirements | Lifecycle, all four approval paths (the hard-coded project-manager check becomes the default policy), Change Request decide, stage baselining and review. Highest regression risk |
| 7e | Compliance approval | Optional (Q25); done at the user's direction on 2026-11-26 |
| 7f | Architecture lifecycles | Added 2026-11-26 (the Phase 0 audit listed only types with an approval gate or a review schedule): element, connection, diagram and state machine diagram register a lifecycle from their one status map |
| 7g | Stakeholders lifecycles | Added 2026-11-26: Persona, Stakeholder and Stakeholder Need register from their transition maps (no optional state) |
| 7h | Compliance reviews | Added 2026-11-26: the module's review sweep moves onto the review engine (`compliance_review`); standard versions deliberately not registered |
| 7i | Project stages and phases | Done 2026-11-26 at the user's request: `project_stage` registered as a lifecycle by phase kind (Review optional); `apply_phase_move` calls `check_move` |
| 7j | Component tracks | Done 2026-11-26: `component_stage` registered the same way; the track owner's right to enter a locked phase is unchanged |
| 7k | Pain Point acceptance | Done 2026-11-26: Accepted is a gated state; the accept route takes approval policy and separation |

**Built (account in `docs/decisions.md`, "Module 7 Phase 7"; contract in `docs/modules.md` §4l16 and §4l17):**

- **7a Risk.** `RISK_REVIEW_ADAPTER`; the core sweep sends "due soon" and "overdue" (the module's own job is removed); `ReviewAdapter` gained `overdue_notification_type`, `message`, `fallback_recipients`, `sub_component` and `mark_reminded(db, marks, when)`. The lead follows the project's default lead (**Decided by: User**); the interval caps the next review date; the default owner may review an unowned risk; the future-date rule compares with the caller's day.
- **7b, 7c.** Already on the seams from Phases 2 and 3 (**Decided by: Agent**), so verified by `tests/test_governed_types_parity.py` and the types' own suites.
- **7d Requirements and Change Requests.** `check_status_move` and the change request moves call `check_move` (a state a project turned off is refused as a target and stepped over by approval and baselining; the table lets a draft be approved directly, so a required state only stops it being turned off); the review route admits the default owner; the interval caps a review date a person sets (**Decided by: User**, measured from the day it is set, Agent).
- **7e Compliance** (**Decided by: User**). New generic `ModuleDefinition.approval_gates`; the assessment joins approval separation and approval policy; the routes check the approver in the handler with the same default approvers and message; a self-approval now leaves a `self_approved` event.
- **7f Architecture.** Registered lifecycles for four types from `transitions.STATUS_MOVES`, Proposed optional (Agent); status endpoints call `check_move`; offered moves resolved per project (`ProjectMoves`).
- **7g Stakeholders** (**Decided by: User**): three lifecycles from the module's maps, none configurable today. **7h Compliance reviews** (**Decided by: User**): `COMPLIANCE_REVIEW_ADAPTER`; the contract gained `also_notify`, `default_lead_days` and organisation-owned reminders; the module's 14-day lead is kept (Agent); a project or organisation with Compliance off is no longer reminded.
- **7i, 7j Stages and component tracks** (**Decided by: User**, which also narrows Q21): lifecycles by phase kind, Review optional, Locked not gated (Agent). **7k Pain Point acceptance** (**Decided by: User**): gated, approval policy and separation. Open: custom states for other types, the review deadline and phase reminders on the review engine, stage Health figures, a profile that requires a workflow, and stage screens that offer only allowed phases (Phase 8).
- **Deviations from this plan's wording:** 7f to 7k are added; Phase 4's "interval has no visible effect yet" no longer holds (Risk and Requirement apply it); Phase 2's note that endpoints do not call `check_move` is closed for Requirement and Change Request.
- Tests: `modules/risk_management/tests/test_risk_review_policy.py`, extended `tests/test_review_engine.py` (overdue stage, fallback, sub-component), `tests/test_requirement_lifecycle_enforcement.py`, `modules/traceability/tests/test_governed_types_parity.py` and the extended `test_governance_review_policy.py`, `modules/compliance/tests/test_compliance_approval_engine.py`, `modules/architecture/tests/test_architecture_lifecycle.py`.

## Phase 7.5 — Stage governance follow-ups and flexible states

**Why this phase exists:** Phase 7 registered project stages and component tracks as lifecycles (7i, 7j) and left the rest of
their governance, and the question of organisation-defined states for other types, open (`docs/decisions.md`, "Project stages
and component tracks are lifecycles"). The user asked for these to be planned as their own phase before Phase 8 (**Decided by:
User**, 2026-11-26), and said flexibility is the aim ("custom states are a good idea"). It runs before Phase 8 so the Governance
screens are built once over the final registrations. Steps a to d are build steps with the decisions each needs listed; steps e
to g begin with a decision the user must make, so each starts with `AskUserQuestion` and builds only what is answered.

**Read first:** the Phase 7 "Built" list; `docs/decisions.md` entries "Module 7 Phase 7" (all bullets, especially 7a, 7h, 7i/7j and
the Q21 narrowing); `docs/modules.md` §4l15 to §4l17; `services/lifecycles_core.py` (the stage lifecycles, `CORE_NO_LIFECYCLE`);
`services/stage_workflows.py` (`apply_phase_move`, `effective_workflows`, `default_workflow`, `may_lock_phases`);
`services/component_stages.py`; `services/stage_phase_plans.py`; `services/stages.py`; `services/review_engine.py`;
`services/health_core.py`; CLAUDE.md "Governed Records Use the Governance Engine". Facts that shape the steps:

- A stage's workflow is an organisation or project row set (`StageWorkflow`, `StageWorkflowPhase` with a name and a `StagePhaseKind`
  of open, review, locked, on_hold, closed); behaviour is read from the kind, never the name (**Decided by: User**). A project
  sees the organisation's workflows minus those it hid (`definition_suppression`, kind `stage_workflow`), then its own or the
  nearest ancestor's.
- `stage_workflows.apply_phase_move` is the one function behind a stage move, a component track move and the review-deadline sweep;
  it calls `check_move` with the type `project_stage` or `component_stage` and the phase kinds as states (Review optional).
- `ProjectStage.review_deadline` is set only while the stage is in a review phase (`routers/projects/stages.py`); stakeholders
  answer with `StageReviewResponse` (approved, rejected); `services/stages.auto_approve_overdue_stage_reviews` (daily, 01:15) moves
  a stage whose deadline passed, with no rejection, to the workflow's next locked phase and notifies members afterwards
  (`STAGE_REVIEW_AUTO_APPROVED`). Nothing warns anyone before the deadline.
- `services/stage_phase_plans.send_phase_reminders` (daily, 01:20, scheduler job `phase_reminders`) sends `STAGE_PHASE_UPCOMING`
  (a phase ahead of the current one whose `expected_from` is within the project's phase lead, `resolve_lead_days`: own, nearest
  ancestor's, default) and `STAGE_PHASE_OVERDUE` (the current phase whose `expected_to` has passed), each once per date
  (`upcoming_notified_for`, `overdue_notified_for` on `StagePhasePlan`). It compares with the latest day anywhere (UTC+14) for
  upcoming and the earliest (UTC-12) for overdue; recipients are the stage's or track's owner (a user, or every member of a group),
  else the project managers. `STAGE_PHASE_COMPLETED` is sent from `record_move` when a move completes a dated phase (event-driven,
  not part of the sweep).
- Health providers (`modules/seams.HealthProvider`, core ones in `services/health_core.py`) give one grouped statement per type, the
  project's own live records, a `completion` share or an `outstanding` count, shown only to a person who holds `view` on the
  provider's `artefact_type`.
- `GovernanceSeam` (lifecycle, approval, review, baseline), `PolicyResolver` and `ProfileContributor` (`modules/seams.py`) are the
  extension points for profile-carried policy; `modules/traceability/lifecycle_policy.py`, `approval_policy.py`, `review_policy.py`
  and `baseline_policy.py` are the templates, `profile_resolution.py` the one outcome rule.

**Common to every step:** decisions tagged `Decided by: User` or `Agent` in `docs/decisions.md` (append to a new entry "Module 7
Phase 7.5", verify the append with `tail`, never rewrite the file); tests that pin the new behaviour and leave the existing
suites unchanged (`tests/test_stage_workflows.py`, `test_component_stages.py`, `test_stage_phase_plans.py`,
`test_stage_review_and_completion.py`, `test_review_engine.py`, `test_governance_*`); `python scripts/check_mypy.py`, `ruff`,
`python3 scripts/check_comment_style.py`, `python3 scripts/check_doc_links.py` and `python backend/scripts/check_governed_records.py`
at zero; a SOC 2 identify, verify, remediate note for any access, notification-recipient or approval change; docs updated
(`docs/modules.md` §4l15 to §4l17, `docs/solution-architecture.md` where the scheduler or a seam changes, the website pages for
stages and lifecycles); the seed scripts if a schema changes; run pytest in chunks, one invocation at a time (a full run takes hours).
A migration that adds a column to a core table is a new migration (take the highest revision number across `backend/alembic` and
every module's migrations directory; check `git show main:<path>` before editing any existing one).

### 7.5a Stage figures in Governance Health

**Scope:** a core `HealthProvider` (`services/health_core.py`, module key `""`) for project stages and, when component phases are
on, a second for component tracks (`services/component_stages.project_tracks`). One grouped statement over `ProjectStage` joined to
`StageWorkflowPhase.kind` for the project's stages; `completion` kind: live = stages not in an On hold phase, done = Closed
(**Decision for the agent, record it**: whether Locked also counts as done; recommended: Closed only, because Locked is approved
but not complete). Tracks: the same over `ComponentStageState` joined by phase kind, excluding `not_applicable`, and a component with
no state row counts at the stage's start phase (`project_tracks` already resolves that in a few queries; reuse it, do not add a query
per component).

**Decisions to settle:** the provider's `artefact_type` gates who sees the figure through `restrict_to_viewer`
(`modules/traceability/health.py`); `project_stage` is not a registered record type with a permission atom, so decide and test how
the view treats it (recommended: every project member sees the stage figures, as they may see the stages themselves; give the
provider an `artefact_type` the viewer check can resolve, or extend the provider with an explicit "visible to every member" flag,
generically, never a case in the traceability module).

**Tests:** the figure for a project with stages in each kind; On hold excluded; a project with component phases off shows no track
figure; the statement count does not grow with stages or components (`tests/test_scaling_shapes.py` style); a viewer without access
is shown nothing; `tests/test_health_core.py` for the registration with no governance module. **Docs:** `docs/modules.md` §4l17
health categories, the Health section of the website page when Phase 9 lands.

### 7.5b Allowed phases in the stage and track responses, and the pickers that use them

**Scope:** `ProjectStageOut` (`schemas/project.py`, built by `routers/projects/stages._stages_out`) and `ComponentTrackOut`
(`routers/projects/component_stages._phases_out`) gain the phases the stage or track may move to: `allowed_phase_ids`, or a per
phase `{phase_id, allowed, reason}` so a picker can show a turned-off phase as unavailable with its reason. Allowed = the phase is in
the holder's workflow, is not the current phase, and `check_move` would accept the kind move (resolve `lifecycle_for(db, project_id,
"project_stage")` or `"component_stage"` **once per request**, then `lifecycles.next_states`; a move to a phase of the current kind is
always allowed), independent of `can_lock`, which stays a separate flag (the locked phases the caller may not enter). Resolve
lifecycles once, never per stage (`lifecycle_for` reads every lifecycle each call; `modules/architecture/lifecycles.ProjectMoves` is
the shape to copy, in core).

**Frontend:** `frontend/src/api/types.ts` (`ProjectStage`, the track type), `components/StagePlanTable.tsx`,
`components/ComponentTracksList.tsx`, `pages/ProjectStagePhasesPage.tsx` (the pickers that call the transition endpoints): a phase
that is not allowed is unavailable in the picker with the reason in a shared `Tooltip` (never a native `title`; docs/ux-style-guide.md
"Pattern: help on interactive elements"), the same way `can_lock` shows a locked phase as unavailable; phase kind labels go through
`STAGE_PHASE_KIND_LABEL`. **Tests:** backend: Review turned off makes the review phases not allowed for the stage and for a track
separately, a stage with review on offers every other phase, the response and the endpoint agree for every phase (drive the
endpoint for each phase of a stage and compare), statement count flat; frontend: stories for the unavailable state and a Playwright
spec for a project that turned Review off. **Docs:** website stage pages and `docs/ux-style-guide.md` if the unavailable pattern is
extended.

### 7.5c Phase-schedule reminders on the review engine

**Scope:** replace `stage_phase_plans.send_phase_reminders` and its scheduler job (`services/scheduler.py`, id `phase_reminders`) with
a `ReviewAdapter` for the type key `stage_phase` (core, `CORE_REVIEW_ADAPTERS` in `services/reviews.py`, module key `""`), so the
review policy's lead and default owner and the engine's recipient order apply to phases, and the type appears in the review policy
listing (`modules/traceability/review_policy.review_types`; label "Stage phase"). `STAGE_PHASE_COMPLETED` stays event-driven in
`record_move`; `phase_attention_counts` (overview) is untouched.

**Contract extension needed (generic, in `modules/seams.py` and `services/review_engine.py`):** the engine today derives "due" and
"overdue" from one due date. A phase row has two dates: "upcoming" is relative to `expected_from` and applies only to a phase ahead
of the current one; "overdue" is relative to `expected_to` and applies only to the current phase while it is not Closed. Add to
`ReviewReminder` an explicit stage chosen by the adapter (`kind: "due" | "overdue" | None`, `None` keeping today's date inference)
and let the adapter yield up to two reminders per row, each with its own `due_on`, marked by `ReminderMark(overdue=...)`; stamp
`upcoming_notified_for` and `overdue_notified_for` as now. Do not infer overdue from the date for these, or an "upcoming" phase whose
start has already passed would be sent as overdue.

**Decisions to settle (record each):** (1) the lead: the plan's own lead (`resolve_lead_days`: own, ancestor's, default) versus the
review policy's `lead_days`; recommended: the policy lead overrides the plan's, as the adapter's `default_lead_days` carries the plan's
resolved value (as Compliance's 14 days is carried); (2) the date semantics: keep the asymmetric day (upcoming against the latest day
anywhere, UTC+14; overdue against the earliest, UTC-12) by an optional adapter hook, or move to the engine's UTC day; recommended:
keep, it is documented behaviour and tested at the boundary hours; (3) recipients: the track or stage owner (principal) is the
reviewer, then the policy's default owner, then the project managers, which is today's order with the default owner added.
**Behaviour changes to state:** a project or a component phases switch that is off is skipped as now; an archived project is skipped.

**Tests:** keep `tests/test_stage_phase_plans.py` passing unchanged where it drives the API and the sweep through the new entry
point (change only the import of the sweep function); add engine tests for the explicit stage and two reminders per row, a policy lead
and default owner, the boundary hours at UTC+14 and UTC-12, a moved date re-arming, a component track and its not-applicable and
workflow-mismatch skips. **Docs:** `docs/modules.md` §4l16/§4l17, `docs/solution-architecture.md` (the scheduler lists the job),
the stage plan pages of the website.

### 7.5d A reminder before a stage's review deadline

**Scope:** warn people before `review_deadline` passes, because today a stage is auto-approved at the deadline with no warning to
the stakeholders who have not answered. A `ReviewAdapter` for the type key `stage_review` (core) whose due date is the deadline's
calendar day (the deadline is an instant; decide whose day it is and record it, recommended the project managers' day is not
available so use the UTC date, stated), whose reminder goes to the members who have not yet responded (`StageReviewResponse`) through
`ReviewAdapter.also_notify` plus the managers through the engine's fallback; one reminder per deadline, re-armed when the deadline
changes (a stamp column `review_deadline_reminded_for` on `ProjectStage`, or the date compared with the deadline: a **new migration**,
and `services.templates`, project export/import and `services/stage_usage.py` must carry or deliberately omit it, with a stated
reason). A new `NotificationType` `STAGE_REVIEW_DEADLINE`: follow how `STAGE_PHASE_UPCOMING` was added (the enum in
`models/notification.py`, the preference labels and email template wherever that type is listed, the frontend label map, the website
notifications page). The auto-approval itself is unchanged: it is an action, not a reminder, and stays in `services/stages.py`.

**Decisions to settle:** who "has not responded" means (every project member, or the stakeholders and reviewers the stage asks;
read how `StageReviewResponse` rows are created and who the review notification (`STAGE_REVIEW`) goes to, and match it); the lead
(the review policy's, else the project's default 7 days); whether an explicit rejection (which blocks the auto-approval) changes who
is reminded (recommended: still remind the managers, who must resolve it). **Tests:** a stage in review with a deadline in the lead
window reminds only non-responders and the managers once; a responder is not reminded; a moved deadline re-arms; a stage not in a
review phase, a stage with no deadline and a project where the stage is archived are skipped; a deadline passed is not reminded and
is auto-approved as before.

### 7.5e A governance profile that requires a stage workflow (decide first)

**Start with `AskUserQuestion`:** what "requires a workflow" means. Options to put to the user: (1) required for new stages: the
profile names an organisation workflow that every targeted project's new stages start in, and the project cannot hide it; existing
stages are untouched; (2) also restrict the choice: the project may only create stages in the profile's workflows; (3) also lock
project-own workflows. Recommended: (1), because changing a running stage's workflow is refused by the stage rules once it has left
its first phase, and a restriction beyond the default is a separate decision. Also ask the merge rule when two profiles name
different workflows (recommended: the first by profile precedence wins for the default, every named workflow stays available and
unhideable), and whether the nested-project fallback applies (it does for workflows; state how it composes).

**Build (after the answers):** a `ProfileContributor` (`workflow`) over a new module table `governance_stage_workflow_policies`
(`profile_id` or `project_id`, the organisation workflow by id, a check constraint as `governance_review_policies` has; bundle by
workflow name), a new `GovernanceSeam` member `STAGE_WORKFLOW` with a policy dataclass in `modules/seams.py` (generic, never a case
in a core file), core `stage_workflows.effective_workflows` and `default_workflow` consulting it through
`governance_seams.resolve_project_policy` with today's behaviour as the default, `definition_suppression` hide refused with a 409 for
a workflow a profile requires, an Enforced profile binding and an exemption lifting it exactly as the other policy kinds
(`profile_resolution.applicable_profiles`), organisation and project routes in `modules/traceability/` with the `workflow` part (add a
sub-component `workflow_policies` or reuse `lifecycle_policies`: decide and record), audit events with keys only, project and
organisation bundle sections and template configuration keys (the bundle template test enumerates `template_configuration_keys`
exactly), MCP tools and guidance (`mcp_tools.py`, `mcp_guidance.md`, then `python scripts/generate_mcp_module_tools_reference.py`).
**Tests:** as the other policy kinds (routes, permissions, validation, merge, nested fallback, Enforced and exempt, bundles,
template) plus: a new stage starts in the required workflow, hiding it is refused, an existing stage is unchanged, a project with the
module off behaves as today.

### 7.5f Organisation-defined states for other record types (decide first; design only)

**Start with `AskUserQuestion`; no state engine code until the user signs off the design.** The user's direction is flexibility.
The proven pattern is the stage workflow: names are free, a **kind** from a closed vocabulary carries the behaviour (guards, locks,
approval, completion). The deliverable of this step is a written design in `docs/decisions.md` (entry "Custom record states") and a
new plan document for custom record states, with phases, not code. Inputs to settle with the user:

1. **Which types, in what order.** Candidates, easiest first: Persona, Stakeholder, Stakeholder Need, the Architecture records
   (element, connection, diagram, state machine diagram), Enhancement request, Pain Point, Open Question; then Decision, Strategy,
   Future State, Guiding Principle and Risk (guards and approval on named states); last Requirement (Approved locks content, drives
   baselines and change requests across the product) and Change Request. Recommended pilot: Persona, Stakeholder and Stakeholder Need
   (no guards, no approval, a Draft, Active, Retired map each).
2. **The kind vocabulary per type**, closed and defined in code beside the type's lifecycle (for the pilot: start, working,
   inactive), and what a kind does. A custom state name carries no behaviour of its own (the CLAUDE.md rule).
3. **Where state sets live:** organisation default sets with project override, nested fallback (the `resolve_effective_action_types`
   shape) and hide and restore (`TypeVocabulary`, `ProjectDefinitionSuppression`), exactly as the type vocabularies and stage
   workflows; decide the checklist items CLAUDE.md names (nested fallback, organisation defaults a project can hide, bundles of both
   levels, template classification).
4. **Storage and migration:** a record's status moves from a fixed enum column to the id (or key) of a state row, with a data
   migration for released data and the enum labels and tones moving to the state row; reports, exports and imports (the enum label
   rule: "use the label the user sees"), search fields, the record table providers, API shapes and the frontend label maps
   (`docs/ux-style-guide.md` Principle 12) all read the state's name and kind; MCP tools and guidance; the perf probes and generators.
5. **The wider flexibility to offer on top, each its own later decision:** who may enter a state (a role per state instead of a
   fixed guard), a rule before a move (a comment or a field required to enter a state; baseline required fields is the existing
   precedent), time in a state (a "stuck for N days" reminder on the review engine) and an automatic move at a date (the stage
   review-deadline auto-approval generalised). State for each whether it belongs in the first release of custom states.
6. **Compatibility:** a project that configures nothing behaves exactly as today; the default state set of every type reproduces its
   current enum (the principle of Phase 7).

### 7.5g Compliance approval state as a lifecycle (decide first)

`ModuleDefinition.no_lifecycle` records, as a stated reason, that a Compliance assessment's approval state (`assessed`,
`pending_approval`, `approved`, `rejected` in `ProjectComplianceRequirement.approval_state`) is its own column with automatic resets
on reassessment, an applicability change and material evidence changes, and that its approval takes the approval engine through
`approval_gates`. **Ask the user** whether it should also be a registered lifecycle (the guard accepts the reason either way).
If yes: register `project_compliance_requirement` with the path assessed, pending approval, approved and `rejected` off the path, the
transitions its three actions and its automatic resets make, `pending_approval` and `approved` as the steps a project may require
(decide which are optional; submit-for-approval is a step a project may reasonably not need), `approved` gated with the record model
and creator the assessor (`modules/compliance/approval.py` already uses it), `check_move` in the three routes and in each automatic
reset (they are system moves with no caller, so decide whether a reset is a move the engine checks or an unconditional return to
`assessed`; recommended: unconditional, as an approval must never survive a change of what was approved), the entry guard the
`compliance_officer` right, the offered moves in the record's response, and remove the `no_lifecycle` reason. Tests: the existing
`test_compliance_approval_workflow.py`, `test_compliance_approval_engine.py` unchanged, plus the lifecycle registration and a project
that turns the submit step off.

**Exit criteria:** each build step above is done with its tests, docs and decisions entry, or the user has answered the decision step with "not now" and that is recorded; the status table counts the phase when every step is done or recorded as declined.

**Built (2026-11-26).** Decisions and deviations are in `docs/decisions.md`, "Module 7 Phase 7.5".

- **7.5a to 7.5d.** Stage and track Health providers (`open_to_members`, `measure` may return `None`); `unavailable_phases` on stage and track responses with `stage_workflows.PhaseMoves` and the shared `utils/phaseOptions.ts`; `stage_phase` and `stage_review` as core review adapters (contract: `ReviewReminder.kind` and `detail`, `ReviewAdapter.reminder_day` and `project_lead_days`), `STAGE_REVIEW_DEADLINE`, migration `0211`; the module's own phase sweep and its scheduler job are gone.
- **7.5e (Decided by: User).** `GovernanceSeam.STAGE_WORKFLOW`, `StageWorkflowPolicy`, `stage_workflow_policy.py`, the `stage_workflow` profile contributor in the `lifecycle_policies` part, `default` and `restrict` modes, `ModuleDefinition.stage_workflow_references`, routes and MCP tools; the table is in the unreleased migration `0210`.
- **7.5f (Decided by: User): design only.** [custom-record-states-plan.md](../custom-record-states-plan.md): pilot Persona, Stakeholder and Stakeholder Need, with a role per state, a rule before a move, time in a state and a scheduled move in the first release.
- **7.5g (Decided by: User).** The Compliance assessment approval state is a registered lifecycle; the plan's path was corrected to include Not assessed and Requires re-assessment.
- **Deviations from this phase's wording:** `unavailable_phases` instead of `allowed_phase_ids`; the workflow policy is profile-only and uses the lifecycle part; the policy's default owner joins the phase reminder recipients.
- Tests: `modules/traceability/tests/test_governance_health_stages.py`, `test_governance_stage_phase_review.py`, `test_governance_stage_workflow_policy.py`; `tests/test_stage_allowed_phases.py`, `test_stage_review_deadline_reminder.py`, `test_review_engine.py`; `modules/compliance/tests/test_compliance_approval_lifecycle.py`; stories for the unavailable phase and the Playwright spec `stage-allowed-phases.spec.ts`.

## Phase 8 — Governance frontend UI

Project settings surfaces for each policy category, following the UX style guide's
settings-hierarchy-depth model and organisation-defaults pattern, the organisation's profile screens (create a profile, set
its mode and target, add exemptions, see which projects it binds and which have opted in or out), a project's view of which
profile set each policy and why, plus the Governance Health view with its mode setting. Module-contributed through `TierAModuleDefinition`
render-prop fields. Sub-component toggles show their dependencies. Playwright e2e and
Storybook coverage; label maps; `help` on every non-obvious field.

**Built (2026-11-26; account in `docs/decisions.md`, "Module 7 Phase 8"; screens in `docs/modules.md` §4l17):**

- **Registration.** `modules/traceability/module.ts`: a project route for the Governance Health page, an organisation and a project administration group "Governance", each policy section gated on its sub-component; a backend `ModuleFrontendManifest` nav entry tied to `governance_health` and the `gauge` navigation icon.
- **Organisation.** Profiles (list, New profile, delete; a profile opens in place with Overview (details, reach, exemptions of an Enforced profile, impact per project), Lifecycle (required states, forbidding skipping steps, the required stage workflow), Approval, Review and Baseline tabs) and the default health mode.
- **Project.** Profiles with the choice switch, Approval policy, Review policy, Baseline policy with the baseline preview, Health settings, and the Governance Health page.
- **Shared.** `PolicyTable` (style guide "Pattern: policy table"), `ApproverRolesField`, `ReviewSettingsFields`, `BaselineSettingsFields`, `ProfileTargetsField`. The core Lifecycles panel names the governance profile that requires a state or forbids skipping steps.
- **Deviations from this phase's wording (Decided by: Agent):** a project's lifecycle policy stays in the core Lifecycles group instead of a second Governance screen; the Traceability half's sections are Phase 16.
- Tests: Storybook stories for every component, `modules/traceability/tests/test_traceability_module.py` (navigation entry), `tests/playwright/tests/modules/traceability/governance.spec.ts`.

## Phase 9 — Governance docs website coverage

Tracked as its own phase (**Decided by: User**, 2026-09-21; scope **Decided by: Agent**).

- A page in `docs/website/docs/modules/`: what Governance is and is not, profiles (enforced, default and opt-in, targets and
  exemptions), the four policy categories and the types each governs (an extensible registry), roles not individuals,
  the sub-components and how to turn parts off, Health in both modes, and that Requirements
  now run on the engine with their previous behaviour as the default policy.
- A Mermaid diagram of how a rule-satisfaction signal feeds a baseline policy's decision.
- Update the module index and the roadmap page.
- Screenshots per the docs-website standard (1440×900, seeded demo data, alt text plus a
  one-line caption, no explanatory prose): baseline policy settings and the Health view.

**Built (2026-11-26; account in `docs/decisions.md`, "Module 7 Phase 9"):**

- A nested category "Traceability & Governance module" under Modules (`docs/website/docs/modules/traceability-governance-module/`): Overview, Profiles, Lifecycle and approval policies, Review policies, Baseline policies, Governance health, AI assistant (MCP) integration, Known limitations; seven Mermaid diagrams, all parsed with `scripts/mermaid_parse.mjs`. The Modules overview, Roadmap, Glossary, Lifecycles, Stages and baselining and the MCP overview point at it.
- Screenshots `governance-profile.png`, `governance-baseline-policy.png` and `governance-health.png` (1440×900, demo dataset).
- **Deviations from this phase's wording (Decided by: Agent):** one page became a category; the rule-satisfaction diagram shows the check-provider registry because Traceability rules are not built (Phase 18 updates it); Known limitations says the Traceability sub-components do nothing yet.
- **UI review (Decided by: User, mid-phase):** Governance sections are headed cards and the health page's sections are cards, so tables no longer sit as white squares on the page background; the style guide's "Pattern: policy table" states the rule.
- Tests: `tests/playwright/tests/modules/traceability/governance.spec.ts` asserts the card headings; `npm run build` in `docs/website` and `scripts/check_doc_links.py` pass.

## Phase 10 — Requirement types (`requirement_types`)

Moved from Module 5 Phase 1 (**Decided by: User**, 2026-11-09). **Scope** (§14/11.1):
`RequirementTypeDefinition` (net-new; no existing enum to migrate), seeded Business /
Stakeholder / Project defaults at root projects only, a nullable `type_id` on `Requirement`,
ordered and enable/disable-able, on the shared `TypeVocabulary` with an organisation tier,
project hide/restore and nested fallback (Q14). The list order drives display only and
carries no hierarchy meaning; the separate **rank** (Q31, added after the first build) is the priority that orders lists and
reports and that rules can read. Create and edit share one field group;
list filter, export/import column, search field and report field come with the
registration.

**Why:** a fixed three-tier structure cannot represent the two- or four-tier structures
organisations use, and the hierarchy itself belongs to rules.

**Built (2026-11-26; account in `docs/decisions.md`, "Module 7 Phase 10"; design in `docs/solution-architecture.md`):**

- **Core, not a sub-component (Decided by: User).** `models/requirement_type.py` (`RequirementTypeDefinition`, `ProjectRequirementType`), `services/requirement_types.py` (`REQUIREMENT_TYPES`, `resolve_requirement_type`, `type_names`, `requirement_subtypes`, `matching_type_row_ids`, `copy_project_requirement_types`), `routers/requirement_types.py` on the shared `vocabulary_endpoints`; migration `0212` (tables, `requirement_versions.project_type_id`, `change_request_versions.proposed_project_type_id`, defaults for existing organisations). The `requirement_types` sub-component is removed.
- **Versioned content (Decided by: User).** Create, direct edit (omitted leaves, null clears), change request (`type_id` changeable field, `proposed_type_id`), alias independence, templates, project and organisation bundles, record table Export and Import (`Type` column), report field, list filter by name and sort by the configured order, MCP tool and parameters, seeds, perf generator.
- **Registered as the requirement's record sub-type** (`CORE_RECORD_SUBTYPES["requirement"]`), which Phase 11's rules use.
- **Frontend.** `RequirementTypesPanels` in Organisation Admin (Projects) and Project Admin (Fields & actions), the Type field in `RequirementFields` (create, edit, change request), the Requirements list filter, column and sort, the change request detail. Stories and the Playwright spec `requirement-types.spec.ts`.
- **Rank (Q31, Decided by: User).** `rank` on both tiers (migration `0212`), the Rank column in both panels, Sort by Type by rank, the `requirement_type_rank` report field, the Engineering Specification starter ordered by rank. Phase 11 reads it in rule conditions.
- **Deviations (Decided by: Agent):** no root-project seeding (the organisation tier carries the defaults); module report collectors and the default list order are unchanged (decisions entry).
- **Traps.** `create_project_local` ordered a new project-only entry by row count (fixed for every typed list); a stories mock that omits `/requirement-types` leaves the form with no list, so every page that renders `RequirementFields` needs the route (`buildRequirementTypes` in `storybook-helpers.tsx`); the list opens in Tile view, so an end-to-end check of the column switches to List view first.

## Phase 11 — Rule configuration (`traceability_rules`)

**Scope** (§17-19, §23, §28, Q19): per-project enablement through the sub-component tier; `TraceabilityRule` CRUD.

A rule has a **source** (artefact type and optional sub-type, through `record_subtypes`), an optional **applies when**
tree, a **requires** tree and one **enforcement level**. A tree node is `all` (AND), `any` (OR) or, in `applies when` only,
`not`. Leaves:

- *applies when*: a registered condition field (sub-type, the requirement type's rank, component, category, tag; a type may register more, such as
  status), an operator and a value.
- *requires*: a link-type set (or "any", or "untyped"), a direction (outgoing or incoming), a target set of (artefact type,
  optional sub-type) counted together, and `min`/`max`.

Limits (Agent): depth 4, 25 nodes. Stored as a validated, versioned JSON document per rule; types are referenced by id
and exported by name. Evaluation runs one bulk grouped query per leaf for the project's source records and combines the
leaf results per record, so the statement count grows with leaves, never with records (the scaling probe guards it); each
record keeps its leaf results for the §21 checkmarks. The three §19 presets are ready-made trees over the full editor, and
multi-level hierarchies are one rule per level with a derived tree view. Rows are organisation configuration through a
profile (Q30) with hide and restore (Q14) and take the nested fallback.

**Why:** enabling or disabling Traceability changes only whether rules are evaluated, never
whether relationships exist or can be created. Test that first: a project with the part off
behaves identically for relationship creation to one that never enabled it. Also test a tree that is deep, wide, and
conditional on a sub-type of a record in an ancestor project.

**Built (2026-11-26; account in `docs/decisions.md`, "Module 7 Phase 11"; contract in `docs/modules.md` §4l17):**

- `modules/traceability/`: `rule_tree.py` (the tree, its limits, parsing, canonical JSON, evaluation of scope and requirement trees; no database), `rule_fields.py` (the built-in condition fields), `rule_evaluation.py` (the evaluator), `rules.py` (writes with audit, `effective_rules`, hide and restore, the derived hierarchy, bundles), `rule_presets.py`, `rule_schemas.py`, `rules_router.py` (a profile's rules under `manage_org_traceability`, a project's under `manage_project_traceability`); table `governance_traceability_rules` in unreleased migration `0210` (edited in place: a local database that already ran it needs the table); `traceability_rules` registered as a profile contributor; the project bundle carries the project's own rules and the profile rules it hides (template configuration).
- **Generic extension points:** `ModuleDefinition.rule_condition_fields` (`RuleConditionField`); core `services/record_summaries.py` (list and read summaries for any record type; `link_graph.core_summaries` made public) and `requirement_types.requirement_ranks`.
- **Deviations from this plan's wording (Decided by: Agent):** conditions test component, category and tag by name and a status through the record's summary; a link type is stored by id and travels by name; rules of a profile name only organisation-wide link types; a rule of an Enforced profile cannot be hidden; evaluation counts links into other projects only when asked (Phase 14 gates it); the enforcement level is stored and returned and gets its behaviour in Phase 12; an evaluation route returns counts only (the per-record status is Phase 12).
- Not built here, by design: the screens and the hierarchy view (Phase 16), MCP tools (Phase 15), status and the baseline check (Phase 12), the docs website page (Phase 18), the scaling probe and perf scenario for evaluation (Phase 17).
- Tests: `tests/test_traceability_rule_tree.py`, `tests/test_traceability_rules.py` (module test directory); the template-keys test is extended.

## Phase 12 — Enforcement levels, status and baseline hand-off (done 2026-11-28)

**Scope** (§20–21): Informational / Warning / Required; a computed per-record traceability
status (per-required-relationship checkmarks); a check provider registered with
`baseline_policies` (Phase 5). Required with baselines off is configurable and labelled "not
enforced" (Q13). Traceability exposes status and never blocks.

**Why:** the preferred behaviour is to prevent formal approval or baselining, not to block
creation (§20).

**Input from the Platform Review plan (Phase 20, 2026-11-19):** a requirement made independent from an
alias is a draft that carries copies of the original's links. The status computation must be able to
show a record whose verification or validation links are all *carried over* as "verification
inherited", not as verified (the same rule as an approved waiver in Phase 13). The link carries a
note naming the source record; the status reads it through a generic link field, never a
requirement-specific case.

**Built (account in `docs/decisions.md`, "Module 7 Phase 12"; contract in `docs/modules.md` §4l17):**

- **Approvals as well as baselines (Decided by: User).** The baseline policy gained `approval_checks`: `off` (default),
  `manual`, `automated`, `manual_and_automated` (column in unreleased migration `0210`, edited in place: a local database
  that already ran it needs a reset). Core `services/baseline.check_record_approval`, run by
  `approval_separation.enforce_approval`; the edit-to-Approved path and the change request decision check the record after
  the change; the review-deadline sweep passes `automated`.
- **Opt-in enforcement (Decided by: User).** The `traceability:traceability_rules` check (`baseline_checks`); Required rules
  report `enforced_at` or `not_enforced_reason`.
- **Status.** `status.py`, `GET .../status/{type}[/{id}]`; `rule_evaluation` counts confirmed links, so a leaf, a rule and a
  record can be `inherited`.
- **Confirm link (Decided by: User).** Core `POST .../links/{link_id}/confirm`, in the Links panel and the requirement's
  Actions card (`link_id`, `link_note` on the requirement's action list).
- **Health.** Readiness runs the approval checks; an on-change snapshot is stale after a link or rule change.
- Not built here, by design: the status and rule screens (Phase 16), MCP rule and status tools (Phase 15), exceptions
  (Phase 13, which adds an `excepted` state), the docs website rule pages (Phase 18), the scaling probe and perf scenarios
  (Phase 17).
- Tests: `modules/traceability/tests/test_traceability_status.py`; stories for the policy fields, Links panel and
  activity; Playwright `traceability-enforcement.spec.ts`.

## Phase 13 — Traceability exceptions (`traceability_exceptions`) (done 2026-11-28)

**Scope** (§22): `TraceabilityException` as a registered artefact type (Q15): record, rule,
reason, requested by, approved by, expiry or review date (a calendar date), evidence.
Approval per Q11. Every surface showing traceability status distinguishes "satisfies the
rule" from "has an approved exception".

**Why:** an approved waiver must never look like real coverage.

**Built (account in `docs/decisions.md`, "Module 7 Phase 13"; contract in `docs/modules.md` §4l17):**

- `modules/traceability/`: `exceptions.py` (writes, rights, the one transition function, notifications), `exception_cover.py`
  (when an exception covers), `exception_views.py`, `exception_router.py`, `exception_schemas.py`, `exception_records.py`
  (summary, search, record table, report fields, attachments, scaling probe), `exception_governance.py` (lifecycle, review
  adapter, health), `exception_bundle.py`, `exception_perf.py` (ratio 0.02, profiles version 17), `labels.py`; four tables in
  unreleased migration `0210` (edited in place).
- **Status.** `excepted` on rules, records, list counts and evaluation counts, with the covering exception named; the baseline
  check passes on it.
- **Generic:** `LifecycleDefinition.self_approval_org_admins_only`, `enforce_approval(submitter=...)`,
  `ModuleDefinition.not_linkable` (exceptions take no links, **Decided by: User**); `services.template_reset.keeps_history`.
- **Screens (Decided by: User).** Read-only `ProjectExceptionsPage` and `ExceptionDetailPage`, a navigation entry,
  `artefactPaths`.
- **Answers (Decided by: User):** an enforced profile's rule takes organisation-level approval only; separate expiry and review
  dates; an edited rule keeps its exceptions, flagged; an organisation administrator may approve their own, with a comment,
  unless a separate approver is required.
- Not built here, by design: MCP tools (Phase 15), request, edit and approval screens and the excepted state on status views
  (Phase 16), docs website pages (Phase 18), perf scenarios (Phase 17).

## Phase 14 — Cross-project traceability (`cross_project_traceability`) (done 2026-11-28)

**Scope** (§24): links and rules between nested projects, each user seeing and creating
only links to records they may access. Any read of a related project goes through
`link_nesting.can_open_project` (applies the token's project scope).

**Why:** without it the shipped parent/child structure cannot answer whether a child's
requirement traces to the parent's business requirement.

**Built (account in `docs/decisions.md`, "Module 7 Phase 14"; contract in `docs/modules.md` §4l17):**

- `modules/traceability/cross_project.py` (the part, the counting setting, `CrossProjectView`), `cross_project_router.py`;
  `rule_tree` leaf `projects` and `needs_cross_project`; one table in unreleased migration `0210` (edited in place).
- **Counting (Decided by: User).** Screens count what the viewer can open, checks count every link; an organisation may make
  screens count everything. This replaces the scope's "any read goes through `can_open_project`" for checks and for that
  setting; no far record is ever named.
- **Reach and parent view (Decided by: User).** All parent and child links count, limitable per requirement line;
  `?project_scope=` on status and rule counts.
- Core: `link_nesting.can_open_along_chain`. `NotEnforcedReason.cross_project_off`. Health staleness across projects.
- **Screens (Decided by: Agent).** Organisation Administration → Cross-project traceability only.
- Not built here, by design: MCP tools (Phase 15), the per-line project limit in a rule editor and the counting notice on
  status views (Phase 16), docs website pages beyond the overview section (Phase 18), perf scenarios (Phase 17).
- Tests: `modules/traceability/tests/test_traceability_cross_project.py`; stories `OrgCrossProjectPanel`; Playwright
  `traceability-cross-project.spec.ts`.

## Phase 15 — Matrices, coverage and Traceability MCP tools (`traceability_matrices`) (done 2026-11-29)

**Scope** (§25–27): matrices as **generated views over the relationship graph**, never a
separately maintained structure; saved definitions and ad hoc views (Q12); coverage metrics
(percentage with required links, percentage verified, orphans, exception-covered).

**Issue #41 deliverables** (Q18), all independent of `traceability_rules`:

- **Requirement traceability matrix.** A saved or ad hoc matrix of requirements against
  requirements (or any registered type), with a cell per link, exportable as CSV, PDF and Word.
- **Link columns on the list, export and reports.** "Derived from" and "Source of" columns
  (the two directions of the project's derivation link type, labelled from the link type
  rather than hard-coded) for the Requirements list, its export (`record_tables`) and the
  requirements report, each showing record codes through `ReportContext.code`. Offered
  for every linkable type with a named direction pair, not only requirements.
- **Orphan detection.** An "Orphans" measure in coverage, and a generic list filter
  (a record with no links of any kind, respecting the caller's project scope and the
  token's project scope) contributed through a `ModuleDefinition` hook consumed by
  `TagFilter`-style list filters. The Requirements list takes no module-specific code.
  Export respects the filter.

**Aliases and carried-over links (cross-reference).** A requirement can sit in several components
with an alias code each, and making an alias independent copies the original's links onto a new
draft with `ArtefactLink.note` set to "Copied from REQ-001"
([platform-review-2026-11-19-plan.md](platform-review-2026-11-19-plan.md), phase 20; **Decided by:
User**, 2026-11-21). Coverage counts a record once under all its codes, and a record whose
verification links all carry that note reads "verification inherited", not verified, until a person
confirms or replaces them: a status input registered through this module's own extension point,
never a Traceability edit in the core requirement code. The note itself is generic and is built.

**MCP tools** (write-enabled per Q17; names **Decided by: Agent**): list/create traceability
rules, get matrix, get coverage report, request traceability exception (the request, not
the decision). Approving an exception is excluded (`APPROVAL_ACTION_ROUTE_EXTRA`). Update
`mcp_guidance.md` and regenerate the module tools reference.

**Built (account in `docs/decisions.md`, "Module 7 Phase 15"; contract in `docs/modules.md` §4l17):**

- `modules/traceability/`: `matrix_definition.py`, `matrices.py` (built-in, profile and project definitions),
  `matrix_view.py`, `matrix_output.py` (pages and files), `matrix_router.py`, `matrix_schemas.py`, `coverage.py`,
  `record_lists.py` (link columns, orphan filter); table `governance_traceability_matrices` in unreleased migration `0210`
  (edited in place: a local database that already ran it needs the table).
- Generic: `ModuleDefinition.record_list_filters` and `record_column_contributors`, `services/record_extensions.py`,
  `services/link_ends.py`, `ProjectScope.readable_projects`, `GET .../records/{type}/extensions`.
- **Answers (Decided by: User):** a definition gives a chain table and, with two columns, a grid; every link type is a
  column; verification is measured by a project's matrices and rules; the requirements report adds link columns by itself.
- 18 further MCP tools (rules, status, matrices, coverage, exception request; none decides or deletes).
- "Verification inherited" is read from the generic link note in matrices, coverage and rule status.
- Not built here, by design: the screens (Phase 16), docs website pages beyond the overview section (Phase 18), perf
  scenarios and scaling probe for matrices and coverage (Phase 17).
- Tests: `test_traceability_matrices.py`, `test_traceability_record_lists.py` (module test directory).

## Phase 16 — Traceability frontend UI (done 2026-11-29)

**Left by Phase 13:** the exception list and record page read only. Add the request form (reachable from the excepted
record's page, through the Exceptions card below; exceptions take no links, so never through the Links panel), edit,
approve, reject, revoke, withdraw, resubmit and review controls (`actions` on the record response), the lifecycle Promote
move, and the `excepted` state wherever a status is shown.

**Exceptions on the record (Decided by: User, 2026-11-28):** a record's page shows an Exceptions card listing the exceptions
raised against it and whether each covers. The exception names its record through its own field, not a link, so without the
card the record's page shows nothing of it (the list endpoint already filters by `record_id`).

**Left by Phase 15:** the matrix screens (saved, ad hoc, chain and grid, export), the coverage dashboard, and the issue #41
surfaces over `GET .../records/{type}/extensions` and `?record_filter=orphans`: lists reach them through a generic frontend
extension point, and a contributed column on screen is sortable or recorded in the sortable-column check with its reason.

**Left by Phase 14:** the rule editor offers each requirement line's project limit (`projects`; this, parent or child
project, with a label map), a status view with `cross_project_counting: viewer` says that checks count every link, and
widened status and count views label other projects' rows.

Rule configuration (the three §19 presets as a quick-setup path
over the full editor), the hierarchy tree derived from rules, per-record status with
exceptions shown distinctly, matrix viewer and saved definitions, coverage dashboard,
exception request and approval flow, and the issue #41 surfaces: an "Orphans only" filter
on record lists (state kept in the URL via `useUrlFlag`), "Derived from" / "Source of"
columns in the list column chooser, and an orphan badge on the record header. Playwright e2e and Storybook coverage; label maps.

**Built (account in `docs/decisions.md`, "Module 7 Phase 16"; contract in `docs/modules.md` §4l17):**

- **Answers (Decided by: User):** one Traceability navigation entry with Coverage, Matrices and Hierarchy tabs; rules set up in
  Project Administration, organisation rules on a profile tab; a Traceability column shown by default on record lists;
  exceptions requested from the record's card and from the exception list.
- **Module screens** (`frontend/src/modules/traceability/`): `TraceabilityPage` with `CoverageTab` (types, rules, record
  status, matrices), `MatricesTab`/`MatrixViewer`, `HierarchyTab`; rule editor (`RuleFormModal`, `RuleTreeEditor`) for
  projects and profiles; profile matrices; exception request, edit, approval moves and review; the Traceability and
  Exceptions record cards.
- **Generic extension points:** `TierAModuleDefinition.recordListColumns` and `recordDetailCards`,
  `useOptionalColumns(..., records)`, `DetailLayout record`, module filters in `useTagFilter`/`TagFilterField`, the orphan
  badge in `RecordTags`, `api/recordChanges`.
- **Backend additions:** `code` and `title` on status rows, organisation matrix options, the Traceability navigation entry.
- **Fixed on the way:** the Actions list was a hand-written table; the engagement list serialised every filter key; a long
  principal name widened any table showing it.
- **Left for Phase 18:** the docs website pages and screenshots (only statements made false were corrected).
- **Left for Phase 17:** each record list now reads the record extensions and, where rules apply, the status of its rows;
  both belong in the scenarios. The status column reads `status/{type}?record_id=` in batches of 500.
- Tests: Storybook stories per component, `tests/playwright/tests/modules/traceability/traceability-screens.spec.ts`,
  backend tests for the additions.

## Phase 17 — Performance testing, review and fixes (both halves) (done 2026-11-30)

**Scope:** measure the finished module at scale, review what the numbers show and fix every finding, before the docs
website phase (Phase 18) is written. It runs after Phase 16 so that rule evaluation, status in lists, matrices, coverage,
exceptions and cross-project reach are all in place, and the Governance engine seams are on the types Phase 7 moved. The
tooling and its rules are `perf/README.md` and `docs/performance.md`; this phase applies them and does not change them.

- **From Phase 15:** a chain matrix at depth and breadth (paths multiply: the page is built without enumerating them, an
  export is not), a grid with many columns, coverage over every record type and matrix, the orphan filter on a large list
  (it reads every candidate's links), and a record export with link columns (one links read and one record read per linked
  type).
- **Scenarios** (`perf/loadgen/scenarios.py`, `perf/lib/catalog.py`, a rule in `perf/budgets.yaml` for each): the Governance
  scenario from Phase 6 (`governance_health`, on demand and snapshot read) plus, as each exists, a requirement list that
  carries traceability status and the orphan filter, the per-record status and its leaf results, a matrix and the coverage
  view at depth and breadth, rule evaluation after a link change, the baseline refusal path with checks enabled (stage and
  manual), an exception request, and a parent project's cross-project traceability over its descendants. The exception type
  already has its scaling probe and dataset generator (standing checklist); confirm both still pass.
- **Measure** at T2 and T3 (and T4 where a request is the heavy one), at the breadth and density profiles the README names, on
  the performance stack, in dedicated mode. Compare with the earlier runs of the other scenarios so a regression elsewhere
  shows.
- **Review and fix, none deferred.** Every request over its budget, every statement count that grows with the data
  (`tests/test_scaling_shapes.py`, `KNOWN_GROWING` stays empty) and every superlinear curve is a finding: written to the
  findings register with its guard and fixed in this phase. Known starting points: the baseline checks capture every record's
  content to learn its id (about 3 ms a record, measured in Phase 6; an ids-only capture on the snapshot provider contract,
  with each module's provider updated, makes the checks flat and lifts the on-demand Health guidance), and the rule-status
  read per list page, which must read links and leaf results in bulk, never per record. Also: the required-fields check
  reads a type's whole list through its record table even when it judges one record's approval (Phase 12 made it run at
  approval), so approving one record costs in proportion to the project's size, and a bulk approval repeats it; a record
  table read narrowed to ids is the fix, measured here.
- **Settle the guidance.** Re-set `health.ON_DEMAND_GUIDANCE_RECORDS` from the measured figure, and state the figure and its
  commit in `docs/decisions.md`.
- **Docs:** `docs/performance.md` and `docs/website/docs/reference/performance-testing-method.md` /
  `docs/website/docs/installation-deployment/sizing-and-performance.mdx` where a measured number moved (`python3
  perf/plot_results.py` for the figures); `docs/modules.md` for any contract changed by a fix.

**Why / risk / outcome:** a rule evaluated per record, a status read per list row and a baseline check that reads whole
records are the shapes that surface as a user's slow screen at 5,000 records. Measuring after the last feature phase and
fixing in the same phase means the module ships with numbers that are true and no tracked slowness.

**Exit criteria:** every new scenario passes its budget at T2 and T3 or its finding is fixed; `test_scaling_shapes.py`,
`test_perf_dataset.py` and `test_perf_runner.py` pass with `KNOWN_GROWING` empty; the guidance threshold is set from a
measurement; the performance docs are current.

### Phase 17 results

Measured on Docker Desktop on a developer Mac (**Decided by: User**), one repeat. Figures and findings F24 to F34 are in
[docs/performance.md](../../performance.md), "Traceability and governance"; the decisions are in
[docs/decisions.md](../../decisions.md).

- **Scenarios.** Eight added (`perf/README.md`, "Traceability and governance"); `traceability_cross_project` needs a nested
  breadth. Defects found in the tooling and fixed: the generator could not create its people, a nested tier of 1,000 failed
  on a duplicate link, and a failed scenario setup measured nothing.
- **Fixed.** Memoised reads and column-only summaries and link rows; ids-only baseline capture; the approval check reads one
  record; orphan probing; 100 ids per browser request; paged record status; shared walks for a widened matrix; health
  guidance 4,000 records; loading indicators on the slow actions.
- **Budgets changed** (**Decided by: User**): matrix pages and coverage are judged like reports, and Coverage loads in two
  parts. A status filter and baseline check runs are report-class (**Decided by: Agent**).
- **Open, over budget** (**Decided by: User** to record): at 20,000 requirements, coverage, health with every check and the
  orphan filter (O24); over 31 projects of 1,000, the matrix page, the status table's first page and list link columns
  (O25). 31 projects of 5,000 were not measured.
- **Regression pass.** The existing list, link, search and edit scenarios at T2 are within the spread of two identical runs
  of the previous commit, with the same statement counts.

## Phase 18 — Traceability docs website coverage (done 2026-11-30)

Tracked as its own phase (**Decided by: User**, 2026-09-21; scope **Decided by: Agent**).

- Pages beside the Governance ones: the rules-only hierarchy (requirement types are documented with core Requirements management); rules and
  the guarantee that disabling Traceability never disables ordinary relationships; the three
  enforcement levels, and that Traceability only computes status while the baseline policy
  blocks; presets versus the full editor; exceptions rendered distinctly from satisfaction;
  matrices and coverage as live views; cross-project behaviour and permissions.
- The Module 0 / rules / baseline-policy boundary diagram.
- Cross-links from the Governance pages and from Requirements documentation.
- Screenshots (standard as in Phase 9): rule configuration with presets, the per-record
  status indicator, the matrix and coverage dashboard.

**Built (account in `docs/decisions.md`, "Module 7 Phase 18"):**

- Six Traceability pages beside the Governance ones in `docs/website/docs/modules/traceability-governance-module/`, each
  half a sidebar sub-category; the overview, known limitations, glossary and cross-links updated.
- Ten new screenshots and three retaken, from a throwaway demonstration stack.
- Fixed on the way: the demonstration's excepted record, record codes on the traceability screens, the position of module
  columns in the requirements list and the article before a project's own term.

## Phase 19 — Security review (done 2026-11-30)

**Scope:** a sweep of the repository's security issues and vulnerabilities, done before the plan is closed (`CLAUDE.md`, "Plan
Lifecycle"). It covers the whole repository, not only this module's files.

- Open Dependabot alerts, code-scanning (CodeQL) alerts and the dependency and image scan findings: `pip-audit`, `npm audit`,
  Bandit, Semgrep, Gitleaks and the image scan. Upgrade each vulnerable dependency to a supported version (never pin an
  older one), and fix each finding in code. Dependabot opens no pull requests, so this phase is how dependency and GitHub
  Action updates, pinned action SHAs included, are made.
- The identify, verify, remediate review the change-management policy requires for every area this plan touched: access
  control (the five administrative atoms, approval policy roles, the stage-lock gate, the health check runner, MCP write
  tools over governance policy), audit and logging (every mutation through `services/audit.py`, counts and keys only), data
  classification (no Restricted value in a snapshot, an export or a log), multi-tenant isolation (profiles, rules, matrices
  and cross-project reach), and bundle import (an import never relaxes an Enforced profile or an approval gate).
- Record each outcome in `docs/decisions.md`, and update the SOC 2 policies' Known Gaps and the control matrix where a gap
  closes.

**Flake hunt review** (**Decided by: User**): review the scheduled "Flake hunt" GitHub Actions runs
(`.github/workflows/flake-hunt.yml`: every story, shuffled, with every CPU busy) and fix each failure.

- Review every failed run to date, not only the examples below:
  `gh run list --workflow=flake-hunt.yml --status=failure`, then `gh run view <run id> --log-failed`.
- Known failures (the run id is also the shuffle seed):

  | Run | Shard | Story file (under `frontend/src/`) | Failing stories |
  |---|---|---|---|
  | [45805113426](https://github.com/ballardr/reqtrackmanager/actions/runs/45805113426) | 1 | `components/ReportLayoutFormModal.stories.tsx` | Folder Is Chosen From The Tree And Saved; Editing Changes The Folder; Folder Shows As A Value And Opens A Popover To Move |
  | 45805113426 | 2 | `modules/architecture/StateMachineEditorPage.stories.tsx` | Exporting Png Draws The Servers Svg And Copying Puts The Mermaid |
  | 45805113426 | 3 | `modules/compliance/ComplianceStatusPage.stories.tsx` | Failed Load Offers Retry |
  | [45985382272](https://github.com/ballardr/reqtrackmanager/actions/runs/45985382272) | 1 | `components/FormFields.stories.tsx` | Simple Text Areas Have No Visual Tab And Math Ones Do |
  | 45985382272 | 1 | `modules/architecture/DiagramEditorPage.stories.tsx` | Exporting Png Draws The Servers Svg |

- Reproduce in `frontend/` under CPU load with
  `npx vitest run --project=storybook --shard=<shard>/3 --sequence.shuffle --sequence.seed=<run id>`
  (`docs/development.md`, "Finding flaky tests").
- Fix each at its root cause, in the story or in the component it exposes: wait for the state the story needs, never a
  retry, a longer timeout or a skip. Look for the same shape in other stories (the two PNG export stories suggest a shared
  one).

**Why / risk / outcome:** the flake hunt runs apart from pull requests, so its failures block nothing and accumulate
unread. Each is a timing defect in a story or a component that will later fail an unrelated pull request. Reviewing them
before the plan closes leaves the shuffled, loaded suite passing.

**Exit criteria:** no open alert or scan finding that is not fixed or recorded as a documented false positive with its reason;
every flake hunt failure is fixed and passes under its original seed and shard with the CPUs loaded; the decisions entry
lists what was found and what was done.

**Built (account in `docs/decisions.md`, "Module 7 Phase 19"):**

- Scans clean after one `glob` fix; patch releases taken, minor and major releases listed there for a separate change
  (**Decided by: User**). The documentation site's dependency audit gates.
- Review: a holder of a governance permission can make themselves an approver, accepted and documented (**Decided by:
  User**, access-control policy Known Gap 13). Fixed: completing requirements through a lock-only stage move, the
  delivery plan page offering that person refused actions, and compliance data cached across sign-ins.
- Flake hunt: six failing stories fixed; all eight seed and shard pairs pass in the workflow's container image on 4 busy
  CPUs.
- **For Phase 33:** the full Playwright and Storybook suites have not been run in full on the final tree outside the
  flake hunt shards.

## Review phases (20 to 32)

From a review of the built screens and demo data (2026-11-30), with Phases 26 to 29 from a further review (2026-12-01). Each of Phases 20 to 30 ships its own tests, stories,
Playwright specs, seed data, docs website pages and screenshots, and a `docs/decisions.md` entry, per the standing
checklist. Nothing in this module is on `main`, so addresses, tables and migrations change outright, with no redirect or
compatibility code. The core Delivery status address is released and keeps working.

```mermaid
flowchart LR
    P20["20 Demo data"] --> P30["30 UI review"]
    P21["21 Tabs and admin menu"] --> P30
    P22["22 Delivery and health"] --> P30
    P23["23 Rule and matrix templates"] --> P30
    P24["24 Required groups"] --> P24b["24b Enforced parts stay on"] --> P24c["24c Audit and authority"] --> P25["25 Group approvers"] --> P26["26 Project policy control"]
    P26 --> P27["27 Project profiles"] --> P28["28 Policy files"] --> P29["29 Full setup file"] --> P30
    P30 --> P31["31 MCP with AI"] --> P32["32 Security"] --> P33["33 Local CI"]
```

Phases 20 to 24 are independent. Phase 24b needs 24 and comes before 25, whose "only these may approve" the module switch would otherwise lift. Phase 24c needs 24 and comes before 25, so that the policies added from 25 onwards are audited the same way. Phase 25 needs 24; 26 to 29 follow in order, so each file format covers what the
earlier phases add. Phase 30 comes after them so it reviews the final screens.

## Phase 20 — Demo data shows baseline checks in action (done 2026-11-30)

**Today:** `seed_demo_data.py` gives two profiles baseline checks, but no project has a baseline policy of its own, the
Scoping stage baseline is taken before the profiles exist, and the Falcon-3 health snapshot names no check runner, so the
Health page shows no check result until someone presses Refresh now.

**Scope:**

- A project-level baseline policy on one demo project, beside the profile checks, so both sources show.
- Check results visible on Governance health without any action, with at least one check that passes and one that fails
  (a real failing record, shown in the baseline preview).
- A stage baseline taken after the policy exists, with the checks passing.
- The same coverage in `seed_e2e_dataset.py` where a spec needs it; `docs/development.md` if the seeded story changes.

**Why / risk / outcome:** a check nobody can see in the demo looks absent, and goes unreviewed. Outcome: a freshly seeded
system demonstrates configuration, results and a refusal.

**Exit criteria:** both seed scripts run on an empty database and again on a seeded one; the Health page and the baseline
preview are checked in the running stack.

**Built (account in `docs/decisions.md`, "Module 7 Phase 20"):**

- Falcon-3 has its own baseline policy (requirement owner), a Preliminary Design stage baselined under both policies, the
  demonstration administrator as health check runner and one Avionics requirement with no description.
- Health shows Required fields failing for 1 of 12 requirements and Required approvals passing; the baseline preview of
  every stage names the record.
- `tests/test_seed_demo_governance.py`, a test in `governance.spec.ts`, a shared `tests/seed_routing.py`, docs website text
  and four screenshots (two new). `seed_e2e_dataset.py` is unchanged: no browser test needs it.
- **For Phase 30:** the Delivery status screenshot still shows three stages; the demonstration now has four.

## Phase 21 — Exceptions as a Traceability tab; settings under Governance (done 2026-11-30)

**Scope:**

- Traceability page tabs: Coverage, Matrices, Hierarchy, **Exceptions** (only while `traceability_exceptions` is in
  effect). The list keeps its filter panel, export and import, New exception, column chooser, sort and list position; the
  page title and tabs sit in `ListPageLayout`'s list column.
- Remove the "Traceability Exceptions" navigation entry and list route. Update `artefactListPaths`, the record page's
  back link, search and notification targets, and the nav entry's `sub_components_any`.
- Move the organisation "Cross-project traceability" and project "Traceability rules" admin sections into the Governance
  group and remove `TRACEABILITY_ADMIN_GROUP` (Q36). Sub-component gating is unchanged.

**Why / risk / outcome:** three navigation entries and two admin groups for one module scatter related screens. Risk: a
link to the removed list address. Outcome: one Traceability page and one Governance settings group.

**Built (account in `docs/decisions.md`, "Module 7 Phase 21"):**

- `ExceptionsTab` (was `ProjectExceptionsPage`) on `TraceabilityPage`, at `.../overview?view=exceptions`; the exception
  addresses are in `modules/traceability/paths.ts`. The exception record page keeps its own address.
- One Traceability navigation entry, shown while rules, matrices or exceptions are on.
- Every module settings page is in the Governance group; project order Profiles, Approval, Review, Baseline,
  Traceability rules, Health; organisation order Profiles, Cross-project traceability, Health.
- Stories, Playwright specs, docs website text with a "Where the screens are" diagram, and nine screenshots.
- Also fixed: the top bar's controls were cut off at phone widths (core).

## Phase 22 — Delivery status and Governance health on one page (done 2026-11-30)

**Scope** (Q35):

- A generic registration field (`TierAModuleDefinition`) that lets a module add a tab to a core page; core imports
  nothing from the module. Governance health registers a tab on Delivery status and loses its own route and navigation
  entry; the backend `frontend_manifest` primary entry becomes the Traceability page.
- Tabs "Stages" and "Governance health", kept in the address, each offered only when it applies. The navigation entry
  shows when either does (today: only once a project uses stages beyond the default).
- **Discoverability:** a shared `Tooltip` on the navigation entry naming what the page holds, and the health settings
  screens say in `help` where the results appear. Check the glossary, help text and docs for "Governance Health page".
- Page title stays "Delivery status" (**Decided by: Agent**, proposed: it is released and organisations can rename it;
  confirm at the start of the phase).

**Why / risk / outcome:** both pages answer "how is the project progressing", and Health already counts stages. Risk:
people who cannot find Health under a delivery heading (hence the tooltips), and a project with Health on but no stages.
Outcome: one place for project progress.

**Tests:** each combination of stages used or not and Health on or off, including a viewer with no right to Health.

**Built (account in `docs/decisions.md`, "Module 7 Phase 22"):**

- **Decided by: User** at the start of the phase: the page is called **Project status** (not the proposed "Delivery status"),
  and with Health on and the stages unused both tabs are offered, opening on Health (narrows "each offered only when it
  applies").
- `TierAModuleDefinition.projectPageTabs`, `modules/projectPageTabs.ts`, `pages/ProjectStatusPage`,
  `components/ProjectStagesTab`, `modules/traceability/GovernanceHealthTab`. The address `/stage-phases` is unchanged; a
  stage notification opens `?view=stages`.
- The navigation entry has a tooltip listing the tabs and is offered only to a person with a role in the project. The
  module's one navigation entry is Traceability.
- Fixed on the way: Notifications and Favourites let a late earlier response replace newer search results.
- Docs website pages, glossary, and the module's screenshots retaken.
- **For Phase 30** (**Decided by: User**, 2026-11-30): retake the screenshots of other features that still show
  "Delivery status" in the navigation rail, once Phases 23 to 29 have finished changing screens.

## Phase 23 — New rule and new matrix from template

**Today:** the New rule dialog has a "Start from" block offering three generic presets (`rule_presets.py`); it sits in the
middle of the form with its own button. A matrix is always defined from empty; the one built-in matrix, "Requirements to
actions", is a ready matrix in the list, not a starting point.

**Scope** (rules and matrices alike, **Decided by: User**, 2026-11-30):

- "New rule from template" as a second choice of the New rule control, and "New matrix from template" as a second choice
  of the New matrix control, on a profile's Rules and Matrices tabs and the project's Traceability rules and Matrices tab.
  One shared template chooser serves both.
- Built-in templates: complete and named, with the requirement types a template needs mapped to the organisation's or
  project's own. The result opens in the full editor before saving; it keeps no tie to the template. A template whose
  record types are unavailable is not offered.
- A person who may generate an unsaved matrix but not manage matrices can also start one from a template.
- The rule templates replace the "Start from" block and the preset API outright (and its MCP tool, if any). The built-in
  "Requirements to actions" matrix stays.
- Built-in only; organisation-defined templates are not part of this phase (not requested).
- Proposed sets, confirmed at the start of the phase (**Decided by: Agent**):

| Rule templates | Matrix templates |
|---|---|
| Requirement has a verifying action | Requirements to verifying actions |
| Project requirement derives from a Stakeholder requirement | Business to Stakeholder to Project requirements |
| Stakeholder requirement derives from a Business requirement | Stakeholder requirements to Project requirements |
| Decision addresses a Pain Point | Pain Points to Decisions |
| Generic: one type; either of two types | Generic: one record type to another |

**Built (account in `docs/decisions.md`, "Module 7 Phase 23"):**

- **Decided by: User** at the start of the phase: the proposed sets as listed, and the named link type preselected (**Any
  link** where there is none of that name).
- `templates.ts` and `TemplateChooserModal`; **New … from template** on the New rule and New matrix controls and
  **Generate from a template** in the Matrices actions menu. The preset API is removed.
- The editor options mark record types `available`; fixed on the way: both editors offered the types of switched-off modules.
- Stories, browser specs, docs website pages, glossary and screenshots.

**Why / risk / outcome:** a blank rule tree or matrix definition is hard to start. Risk: a template naming a type the
organisation renamed or removed (the mapping step covers it). Outcome: a common rule or matrix is created in a few
choices.

## Phase 24 — Required groups in governance profiles (done 2026-12-01)

**Scope** (Q32, Q34):

```mermaid
flowchart LR
    PR["Profile: required group"] --> OG["Existing organisation group"]
    PR --> PG["Project group the profile defines<br/>(project managers add members)"]
    OG --> R["Roles in each targeted project"]
    PG --> R
```

- A profile lists required groups, each with its project roles (fixed, module or custom). It applies by the profile's
  mode, targets, exemptions and project choices, to new projects too.
- Governance owns the group's presence and roles: in the project they are read-only and name the profile. A project
  manager may change a defined project group's members only; they cannot rename or delete it, change its roles or detach
  the organisation group.
- Access resolves through `services/rbac.py` and effective membership. Core gets a generic "managed grant" extension
  point, never a read of this module's tables. A group of another organisation is refused.
- Bundles carry the requirement and the members (portable keys); an import never relaxes an Enforced profile.
- The group picker is the shared principal picker; MCP tools follow the existing governance tool rules.
- Access-control policy: re-read first; record Q34's accepted risk in Known Gaps and the control matrix.

**Settle at the start of the phase (each `Decided by: User`):**

- When a profile stops applying (exemption, opt-out, retargeting, deletion, module off): proposed, the granted roles are
  withdrawn and a defined project group stays with its members and no roles, so switching back restores it.
- A name that collides with an existing project group: proposed, never adopt it silently; refuse and name the projects.
- Whether withdrawal may leave a project without a manager: proposed, no (the existing "must retain a manager" guard).
- Deleting an organisation group a profile requires: proposed, refused with the profiles named.

**Why / risk / outcome:** a role alone does not guarantee anyone holds it; a required group puts the right people in the
project with the right access. Risk: a change to access across many projects at once, so every grant and withdrawal is
audited and the profile screen shows the projects affected before saving. Outcome: an organisation can require, for
example, a safety team in every regulated project.

**Built (account in `docs/decisions.md`, "Module 7 Phase 24"; contract in `docs/modules.md` §4l18):**

- **Decided by: User** at the start of the phase: as proposed for withdrawal and deletion, except that a taken name gets a
  suffixed second group; a last manager role is kept; the project's module switch withdraws (Known Gap 15); project
  groups gain module and custom roles **with manual controls** (added scope); tokens read only.
- Core `services/managed_grants.py` and `ModuleDefinition.managed_group_providers`; core migration `0213` (project
  group module and custom roles, `managed_grants`, `managed_project_groups`); the module's tables are in the unreleased
  `0210` (a local database that already ran it needs a reset).
- Sub-component `required_groups`, a profile tab, access previews before saving, locks in Project Administration,
  bundles, one read-only MCP tool, demo data and a browser test.
- Bundle members are exported as references and never replayed on import (the existing rule for project groups).
- The organisation bundle carries custom role definitions.
- **For Phase 25:** an approval policy can name a profile's required group by its `governance_required_groups` row; the
  project's group is found through `managed_project_groups`.
- **For Phase 30:** retake the profile page screenshot (new tab) and add one of the Required groups tab.

## Phase 24b — Enforced profiles keep their parts switched on (done 2026-12-01)

**Today:** every policy applies only while the module and its part are on for the project. A project manager, a project
administrator or an organisation administrator can switch them off under Project administration, which lifts every
policy of an Enforced profile there (lifecycle, approval, review, baseline, traceability rules, required groups). A
project that has the module off from the start, such as a new one whose organisation default is off, is never bound,
while the profile's Overview shows that the profile applies to it.

**Scope** (Q41):

```mermaid
flowchart TD
    E{"Enforced profile applies<br/>to the project?"} -->|yes| L["Module and every part on,<br/>switches locked, profiles named"]
    E -->|no| S["Project's own switch applies"]
```

- A core generic extension point: a module names the parts it keeps on for a project, with why. Module state resolution
  and the switch routes use it; core imports nothing from this module.
- A locked switch is shown as on with the profiles that lock it; a request to switch it off is refused, naming them.
- Released by a mode change, an exemption, retargeting or deletion of the profile.
- The organisation module settings warn before the module or a part is switched off while Enforced profiles use it.
- The profile Overview and the access preview agree with what is in effect.
- Replace access-control Known Gap 15, the website caution on the Required groups page and the related test.

**Settle at the start of the phase (each `Decided by: User`):**

- Forced on, not only protected from being switched off: proposed yes, including projects already off and new projects.
  The project's stored switch is kept and applies again when released.
- Which parts: proposed only those an applying Enforced profile holds policy for, and what they require; an
  approval-only profile does not lock matrices.
- Organisation switch: proposed a warning with confirmation naming the profiles and projects, not a refusal.
- Server entitlement or server default removed: proposed never refused (it is licensing), with the same warning.

**Why / risk / outcome:** a control that the controlled project can switch off is not enforced. Risk: module state is read
on most requests, so the resolution must stay cheap; and switching on a part can grant access (required groups), which
the profile's preview must show. Outcome: Enforced means enforced until the organisation releases it.

**Built (account in `docs/decisions.md`, "Module 7 Phase 24b"; contract in `docs/modules.md` §2c):**

- **Decided by: User** at the start of the phase: forced on (projects already off and new ones included); **every part**
  of the module, against the proposal of only the parts a profile uses; the organisation switch warns and is not
  refused; a server change is never refused and says only that the organisation uses the module, with a project count
  and a link where the person can see that organisation's projects.
- Generic `ModuleDefinition.hold_provider`, `services/module_use.py`, locked project switches with a 409, an
  organisation warning, server preview routes, a "Module in use" filter on the project list, and the profile Overview
  saying where a profile has no effect.
- Access-control policy: Known Gap 15 replaced (the organisation and server switches still lift a profile, with a
  confirmation and an audit event) and a control added; website, tests, stories and browser tests.
- **For Phase 25:** an "only these may approve" restriction of an Enforced profile can no longer be lifted by a project
  switch; the organisation switch still lifts it.
- **For Phase 30:** retake the Project Administration and organisation Modules screenshots if they show a held module,
  and the Projects list screenshot (new filter).
- **For Phase 32:** the warnings are in the user interface only; a direct API call changes a switch without one.

## Phase 24c — Auditable governance changes and authority over required groups (done 2026-12-01)

**Today:**

- Editing a rule or matrix records which fields changed, not their values: a rule's conditions at a past date cannot be
  reconstructed. A profile description is recorded as "changed". Required group events omit the group name.
- A project hiding or restoring a profile's rule or matrix writes an event with no project, so the project's change log
  does not show it.
- Organisation-level audit events (profiles, their policies, organisation settings) can be read only in the database.
- `manage_org_governance` alone lets a holder require a group they belong to, with any project role (Q34, access-control
  Known Gap 14).

**Scope** (Q42, Q43):

```mermaid
flowchart TD
    C["Add or widen a required group"] --> S{"Setting on?"}
    S -->|yes| R{"Actor may grant those roles<br/>in the projects reached?"}
    R -->|yes| A["Saved and audited<br/>with before and after"]
    R -->|no| X["Refused, naming the roles"]
    S -->|"no (default)"| G{"manage_org_governance?"}
    G -->|yes| A
```

Audit:

- Every governance and traceability configuration change records the values before and after: rule conditions, matrix
  definitions, descriptions, policy settings, profile mode, targets, exemptions and required groups (with the group
  name). Each event type is checked against this; no record content and no personal data is added.
- Hide and restore events carry the project.
- A core organisation audit log, covering every organisation-level event rather than this module's only: filters
  (date, actor, type, action), CSV export, itself audited. Core names no module type.

Authority:

- Applies to every change that gives access or gives it to more projects: adding a required group, adding roles to
  one, and a mode, target or exemption change to a profile that holds one. Removing and narrowing stay with
  `manage_org_governance`. The route that previews and saves, and every other route making these changes, share one
  check, made by core's existing role-granting rule and not a copy of it (**Decided by: Agent**: which changes count).
- The organisation setting is off by default (**Decided by: User**), is changed only by a signed-in organisation
  administrator (never an access token or an MCP tool), is audited, and travels in the organisation bundle. An import
  never switches it off (**Decided by: Agent**).
- Switching it on withdraws nothing already granted; the setting's screen lists the required groups in place.
- Update access-control Known Gap 14 and the control matrix (closed where an organisation switches it on, accepted
  otherwise), the Required groups docs website page and the role description.

**Settle at the start of the phase (each `Decided by: User`):**

- Who may read the organisation audit log: proposed organisation administrators, and a new auditor permission that can
  be given to users or groups.
- A role the actor may grant in some reached projects only: proposed refused, naming the projects.
- A profile reaching all projects, or future ones: proposed that the actor needs the right organisation-wide.

**Not in scope:** auditing who read content, and versions of rules or profiles.

**Why / risk / outcome:** an organisation cannot show what a control required at a past date, or who relaxed it and
restored it, and a person can use a governance permission to obtain access it was not meant to give. Risk: larger audit
rows, and a delegate refused a change they could make before. Outcome: every change to a control is reconstructable and
readable, and access through required groups follows the right to grant it unless the organisation chooses otherwise.

**Built (account in `docs/decisions.md`, "Module 7 Phase 24c"; contract in `docs/modules.md` §4l18 and §4l19):**

- **Decided by: User** at the start of the phase: the check is **off by default** (the diagram and the "on by default"
  wording above are the proposal); refused as a whole; organisation-wide right where later projects are reached; the log
  is organisation-level events only, read by administrators and a new `view_org_audit_log` permission.
- `managed_grants.grant_authority` and `rbac.may_grant_project_role`; the setting and its screen (Governance, Required
  groups); before and after values on every configuration event; core organisation audit log with CSV export
  (migration `0214`; the setting's table is in the unreleased `0210`).
- Fixed on the way: delegates of organisation rights had no organisation administration screens.
- Targeted tests only; the full suites run in the closing phases (**Decided by: User**).
- **For Phase 30:** screenshots of the audit log, an audit event and the Required groups setting.
- **For Phase 31:** no new MCP tool; the profile write tools can now be refused by the check.
- **For Phase 32:** choices carried by a project bundle or template copy are not checked.
- **For Phase 33:** the required groups browser test failed once in a combined run and was not reproduced.

## Phase 25 — Groups as approvers, and "only these may approve" (done 2026-12-01)

**Scope** (Q33), needs Phase 24:

- Approval policies (profile and project) can name a group: an organisation group, a project group, or a profile's
  required group, beside the existing role kinds. Members count through effective membership.
- Per record type: **may also approve** (default, today's behaviour) or **only these may approve**.
- "Only" applies at every path on the approval seam, including stage baselines, locked-phase moves, offered lifecycle
  moves and MCP. Approval separation still applies. An empty group refuses with a message naming it; the policy screen and
  Health warn before that happens.
- No individual users in a policy (overview §48: policies reference roles, not individuals). This is a deliberate
  exception to users and groups parity, recorded in `docs/decisions.md`.

**Settle at the start of the phase:**

- Merging sources: proposed, if any applicable source says "only", the approvers are the union of the "only" sources and
  additive sources are ignored, so a project cannot widen an Enforced restriction.
- Server administrator bypass: proposed, unchanged.
- Whether an MCP tool may change "only" back to "may also": proposed, no (it lifts a control, like exemptions).

**Security:** this restricts existing approvers for the first time. A project manager who controls a defined group's
members controls who approves (separation still stops self-approval of their own record); an organisation group avoids
that, and the screen's help says so. Identify, verify, remediate review recorded.

**Why / risk / outcome:** an additional approver cannot force sign-off by a specific team. Risk: records nobody can
approve. Outcome: an organisation can reserve approval of a record type to a named group.

**Built (account in `docs/decisions.md`, "Module 7 Phase 25"; contract in `docs/modules.md` §4l17):**

- **Decided by: User** at the start of the phase: any "only" source wins, as proposed; a stage past its review deadline is
  not approved automatically under a restriction; **no server administrator bypass** (against the proposal of leaving it);
  loosening needs a signed-in person, so MCP only tightens; a change request that changes requirements needs a
  requirement approver unless the policy's author switches that off.
- **Added scope, done first (Decided by: User):** the server administrator flag gave write access inside organisations
  the person did not belong to, against requirement I-M-05. Removed from every access and approval check; join as
  administrator, disable and enable, and role granting kept. Account in `docs/decisions.md`, "Server administrator role
  removed from every access check".
- Groups in approval policies (organisation, project, a profile's required group), the restriction at every approval
  path, a warning where nobody can approve, a block on deleting a named group, bundles, MCP tool fields, demo data,
  stories, a browser test and documentation.
- **For Phase 30:** screenshots of the approval dialog, the project's Approval policy with a restriction and the Health
  warning; the profile Approval tab has a new Rule column.
- **For Phase 31:** exercise the four approval policy tools with their new fields, including a refused loosening.
- **For Phase 32:** switching the approval part or module off with a token is not guarded (Known Gap 16); membership of
  a named group changed with a token changes who approves.
- **For Phase 33:** the server administrator isolation walk takes about five minutes.

## Phase 26 — Organisation control over project-defined policies (done 2026-12-01)

**Today:** a project holder of `manage_project_governance`, `manage_project_traceability` or `manage_project_lifecycles`
sets its own policies, and the organisation can only add to them or enforce a profile. It cannot stop them.

**Scope** (Q37, Q38):

```mermaid
flowchart TD
    K{"Kind allowed for this project?<br/>(nearest exemption, else organisation setting)"}
    K -->|yes| OWN["Project and ancestor rows apply as today"]
    K -->|no| OFF["Own rows kept, not in effect, read-only"]
    OFF --> REST["Organisation profiles and built-in defaults apply"]
    OWN --> REST
```

- An organisation setting per kind: lifecycle, approval, review, baseline, traceability rules, matrices. Named project
  exemptions with a reason, optionally including nested projects (the lifecycle exemption shape).
- Both directions: "not allowed, except these projects" (the expected use) and "allowed, except these projects". Each
  exemption stores whether it allows or disallows, so changing the organisation setting never reverses its meaning. The
  nearest one applies: the project's own, then an ancestor's that includes nested projects, then the setting.
- One exemption can cover several kinds. The setting and its exemptions save together, so a project to be allowed never
  loses its policies in between.
- One resolver answers "may this project define this kind", called by every project write path (API, MCP, import,
  template copy) and every effective-policy resolver, so a stored row of a disallowed kind never takes effect.
- A project screen of a disallowed kind shows its rows as not in effect and who decided. Removal stays possible.
- Lifecycle settings and stage workflows are core: core gets a generic "project may define" seam answered by the module,
  as the other seams, with "allowed" as the default.

**Settle at the start of the phase (each `Decided by: User`):**

- Hiding an organisation default (rule, matrix) changes what applies: proposed, counted as defining that kind.
- Inherited rows: proposed, a project that may not define a kind also does not take its ancestors' rows of that kind.
- Matrices only show data and enforce nothing: confirm they belong in the list.
- Turning the `lifecycle_policies` and other parts off: proposed, the setting for that part is ignored and projects are allowed.
  Revisit with Phase 24b: lifecycle settings and stage workflows are core, so a project that can switch the part off may
  escape this control unless the control also keeps the part on.

**Security:** disallowing a kind can **remove** controls a project added (its extra required checks, its "only these may
approve"). The screen lists the affected projects and what stops applying before saving; one audit event per change; the
access-control policy is re-read and the identify, verify, remediate review recorded.

**Why / risk / outcome:** an organisation that standardises policy cannot rely on it while any project can add its own.
Outcome: the organisation decides, per kind, where projects have a choice.

**Built (account in `docs/decisions.md`, "Module 7 Phase 26"; contract in `docs/modules.md` §4l20):**

- **Decided by: User** at the start of the phase: seven kinds (stage workflows with their own switch, matrices included);
  hiding an organisation default stays allowed unless it is "required as part of the policy"; whether a refused child
  takes a parent's rows is set by both the organisation (setting or exemption) and the parent's mark, one per kind;
  the control keeps the refused kind's part switched on; organisation administrators, governance managers (five kinds)
  and traceability managers (rules, matrices) change it, a signed-in person only; opting out of a Default profile stays
  allowed.
- Core seam `GovernanceSeam.PROJECT_DEFINITION` with `services/project_definitions.py` (`effective_chain`,
  `require_may_define`), migration `0215`, and two tables in the unreleased `0210`; a refused project's rows are kept and
  never take effect. Screens: Governance, **Project policies** (setting, exemptions, preview before saving) and a notice
  on all seven project screens. Two read-only MCP tools (50 in all). Demo data, stories, a browser test, website page,
  glossary, SOC 2 (item 17, Known Gap 17) and tests.
- **To confirm with the User:** "required as part of the policy" read as an Enforced profile's rule or matrix and a
  profile-required workflow.
- A local database that ran `0210` needs `governance_definition_restrictions` and `governance_definition_exemptions`.
- **For Phase 30:** screenshots of Project policies, its two dialogs and one refused project screen.
- **For Phase 31:** the two new read tools and a policy write refused with 409.
- **For Phase 32:** a bundle or template copy storing inactive rows; a project move under another parent changing what
  a refused child inherits.
- **For Phase 33:** in one full Storybook run (5,923 tests) `ProjectStatusPage` "Stages used with governance health" failed
  once at 1.8 seconds and passed in four further runs, three with this phase's changes and one without. It touches no
  file of this phase; diagnose it there (the story waits the default one second for a lazily loaded tab).

## Phase 27 — Project-owned governance profiles (done 2026-12-01)

**Scope** (Q39), needs Phase 26:

- A project can own named profiles, with the policy kinds and modes of an organisation profile, targeted at itself and
  its child projects. The profile screens are the organisation's, as shared components.
- Allowed by an organisation setting with exemptions, beside Phase 26's; a kind the project may not define cannot be set
  in its profiles.
- Order: organisation Enforced profiles always apply first and cannot be relaxed; a project profile reaches only its own
  subtree; each effective policy names its source. A project that moves out of the subtree stops being reached.
- Profiles travel in the project bundle and organisation bundle; nested-project fallback and template copy are decided and
  recorded.

**Settle at the start of the phase:**

- Default for the organisation setting: proposed, **not allowed** until switched on, because it lets one project bind others.
- Who may bind a child: proposed, saving requires `manage_project_governance` in every targeted project, because an
  Enforced approval policy could otherwise give a parent's managers approval rights in a child they hold no role in.
- Required groups (Phase 24) in a project-owned profile: they grant access, so proposed, allowed only with the right to
  manage members in every targeted project.
- Whether a project profile's mode can be Enforced, or only Default and Opt-in: proposed, all three.

**Security:** this widens who can set policy. Cross-project access, tenant isolation and escalation are the review's
subject; recorded with the SOC 2 Known Gaps updated.

**Why / risk / outcome:** a programme with child projects must repeat the same policy in each, or ask an organisation
administrator. Outcome: a parent project defines a policy set once for its subtree.

**Built (account in `docs/decisions.md`, "Module 7 Phase 27"; contract in `docs/modules.md` §4l21):**

- **Decided by: User** at the start of the phase: the kind is **allowed by default** and saving needs **only the owning
  project's right** with the managers of the reached projects notified (both against the proposals above); required groups
  need the right to grant their roles in every project reached; all three modes, an Enforced one holding the module on.
- `governance_profiles.project_id` (the unreleased `0210`), owner-aware resolution (`profile_resolution`), the module hold,
  the reach of required groups, the eighth kind `governance_profile` (not inheritable, `ProjectDefinitionKind.inheritable`),
  one guard for the organisation-prefixed profile routes (`profile_access`), `own-profiles` routes, the notice
  `governance_profile_changed`, bundles and template copy, two MCP tools (52 in all), the Own profiles screen (the
  organisation's profile page reused), a Defined by column, demo data, stories, a browser test, website, glossary, SOC 2
  (item 18, Known Gap 18) and tests.
- A local database that ran `0210` needs `governance_profiles.project_id`, its index, and the two partial unique indexes in
  place of `uq_governance_profiles_org_name` (applied by hand in the local test database).
- **For Phase 28:** a project's profile exports by its own target and exemption only; a file naming other projects needs a
  portable reference inside the subtree (project code).
- **For Phase 29:** the project setup file carries the project's own profiles (without required groups).
- **For Phase 30:** screenshots of the Own profiles list, its New profile dialog (target kind reads "This project and its
  nested projects") and the Profiles section with the Defined by column.
- **For Phase 31:** exercise `list_project_owned_governance_profiles`, `create_project_governance_profile` and the profile
  tools on a project's profile (a 403 for the organisation's permission, a 409 when the kind is refused).
- **For Phase 32:** a project import creating an Enforced profile; the tombstones of a deleted project's hidden rules.
- **For Phase 33:** the SSO browser tests need Keycloak, which the local stack does not start.

## Phase 28 — Export and import of policies (done 2026-12-02)

**Today:** profiles and project policies move only inside the whole organisation or project bundle.

**Scope** (Q40):

- Organisation: export one, several or all profiles. Project: export its own policies, and its own profiles.
- A file from either level imports at either level: into a new or existing profile, or into a project's own policies.
- One versioned file format, built on the contributors' existing `export_rows`/`import_rows`, so the bundle and the file
  cannot drift. A new policy kind joins by registering, with no file-format code.
- Cross-references by portable key (profile, role, group, link type, requirement type, project reference); anything
  missing is listed per row.
- Import is preview then apply: creates, changes with before and after, unchanged, and refused rows with reasons. Nothing
  is deleted by an import.
- Import goes through the same write functions, permissions, Phase 26 control and audit as the screens. The file is
  untrusted input: size, version and schema are validated.

**Settle at the start of the phase:**

- A change that loosens a control (including on an Enforced profile): proposed, never applied, as in the bundle rule;
  the preview shows it so it can be made on screen.
- Targets and exemptions at another organisation: proposed, matched by project code and listed when unmatched; never
  widened to all projects.
- Format: proposed, one JSON file (policies are trees, which the record lists' CSV cannot hold). Record why the record
  export rule does not apply.
- MCP tools for export and import: proposed, export and preview only.

**Why / risk / outcome:** a policy set cannot be reviewed outside the product, kept under version control or copied to
another organisation without moving everything. Risk: an import that quietly changes many projects. Outcome: policies
move as files, with the changes seen first.

**Built (account in `docs/decisions.md`, "Module 7 Phase 28"; contract in `docs/modules.md` §4l22):**

- **Decided by: User** at the start of the phase, all as proposed: an existing **Enforced profile takes additions only**
  (changed rows, mode, exemptions and a narrower reach are refused and listed); a project code the destination lacks is
  **listed and left out**; MCP tools **export and preview only**; each file profile goes to the profile of the same name,
  another existing profile, a new name or nowhere. JSON, because a policy is a tree.
- `policy_file.run` is one function for preview and apply (a savepoint rolled back or kept, each contributor's rows diffed
  before and after, a fingerprint the apply must carry); `ProfileContributor` gained optional `row_key`,
  `definition_kind`, `org_permission`, `project_permission` and `export_project`/`import_project`, so a new kind joins the
  file by registering. The import of rules, matrices and required groups updates a row of the same name in place.
- Routes `policy-files/export|preview|apply` at both levels, four MCP tools (56 in all, preview needs write mode), the
  Export and Import rows of the Profiles and Own profiles list actions, `PolicyFileExportModal`, `PolicyFileImportModal`,
  `PolicyPlanView`, stories (with `LongText`), a browser test, website, glossary, SOC 2 (item 19, Known Gap 19), style
  guide and 33 backend tests.
- **For Phase 29:** the project setup file carries each project's own profiles and policy through the same contributors
  (`export_project`/`import_project`), so a section for "policy" is `policy_file.export_file` with its own-policy rows; the
  hidden defaults, health settings, rules and matrices hidden by a project are not in the policy file.
- **For Phase 30:** screenshots of the Export and Import dialogs and the plan view (a changed row, a refused row, a skipped
  kind); the plan list is nested lists, as `ProjectChangeList`.
- **For Phase 31:** exercise `export_governance_policy_file`, `preview_governance_policy_import` and the two project tools
  (a 404 for a foreign organisation, a 403 without the right, a 422 for a file of another version).
- **For Phase 32:** an import creating an Enforced profile in an organisation; the file size against the reverse proxy's
  request limit; an apply on a very large file.

## Phase 29 — Export and import of the full module setup (done 2026-12-02)

**Scope** (Q40), needs Phase 28:

| Level | Carries |
|---|---|
| Organisation | Sub-component switches, profiles with every policy kind, targets, exemptions, required groups, project policy control, health and cross-project settings, organisation rules, matrices, requirement types, lifecycle requirements and exemptions, stage workflows |
| Project | Sub-component switches, profile choices, own policies and profiles, rules, matrices, hidden defaults, health settings, requirement types, lifecycle settings, stage workflows |

- No records (exceptions stay in the bundles), no secrets; people only by email (the health check runner), applied only to
  a member.
- The same preview, apply, validation and audit as Phase 28, with the file made of named sections. A section the importer
  lacks the permission for is shown as skipped, never applied.
- Sections are a generic registration point: core registers its settings, this module its own, and core imports nothing
  from the module. Other modules can join later; only this module's setup is in scope.
- A test fails when a configuration key the project bundle carries (`template_configuration_keys`) has no section.

**Settle at the start of the phase:**

- Merge only, or also "replace" (remove what the file lacks): proposed, merge only.
- Sub-component switches and module state: proposed, an import never switches the module itself on.
- Project file applied to many projects at once: proposed, no (one project per import).

**Why / risk / outcome:** setting up a second organisation or deployment means re-entering every screen. Risk: a partial
import that looks complete, so every skipped item is listed. Outcome: a working setup is reproduced from one file.

**Built (account in `docs/decisions.md`, "Module 7 Phase 29"; contract in `docs/modules.md` §4l23):**

- **Decided by: User** at the start of the phase: **merge plus an optional replace** (against the proposal of merge only), an import
  may **switch the module and its parts on or off** (against "never switches the module on"), one project per import (as proposed).
- Generic: `ModuleDefinition.setup_file` (`SetupFileDefinition`, `SetupSection`), the engine `services/setup_files.py`, the core
  sections (requirement types, lifecycle settings, stage workflows; `vocabulary_section` for any typed list), the switches factory,
  `services/module_switches.py` (the settings endpoints' write path, now shared) and `routers/setup_files.py` included in the
  module's own routers. The module registers ten sections; a test fails for a `template_configuration_keys` key no section names.
- Replace: the policy file gained `replace` (`ProfileContributor.remove_rows`/`remove_project`); an Enforced profile is never
  deleted or reduced by a file; sections remove only what the screens remove.
- Four MCP tools (60 in all, previews are `POST`), the export and import dialogs on the Profiles list and the project's Profiles
  section, `PolicyDestinationFields` extracted from the policy import dialog, a plan state `remove` in `PolicyPlanView`, stories,
  a browser test, website page, glossary, SOC 2 (item 20, Known Gap 20), style guide pattern and tests.
- **For Phase 30:** screenshots of the Export setup and Import setup dialogs, the preview with a removal and the Replace
  confirmation; the checkbox-over-select layouts of `SetupSectionList` and `PolicyDestinationFields` are not column grids, so their
  `LongText` stories use `orphanedControlViolations` and `sidewaysOverflow` instead of `expectStressStable`.
- **For Phase 31:** exercise the four setup tools (a 404 for a foreign organisation, a 403 without the right, a 422 for a file of
  another version, a section named that does not exist) and read the preview's `skipped` and `refused` reasons.
- **For Phase 32:** a replace import deleting a non-Enforced profile; a switches import turning the module on; file size against
  the reverse proxy's limit; the control of project policy saved by a file.
- **For Phase 33:** the SSO browser tests need Keycloak (five failed locally for that reason only); a full backend run was done
  for `modules/traceability/tests` (611 passed) and the module-system test files.

## Phase 30 — UI review of the configuration pages and forms (done 2026-12-02)

**Scope:** every configuration screen and dialog of the module: the profile pages and each tab, the project policy
panels, health and cross-project settings, and the rule, matrix, exception, lifecycle, review and approval dialogs.

- Observed: the Baseline policy form is one unbroken column of captions, checkboxes and hints under two tables; the
  profile Overview stacks full-width inputs with a Save per group; the Lifecycle tab's three sections each look
  different; the rule dialog is long and flat.
- Review each screen in the running stack, empty and populated, at desktop and phone width, against
  `docs/ux-style-guide.md`: headed settings groups, field grids, one primary action, help in `(?)`, long text.
- Fix with shared components. Where the same shape is needed twice (a headed settings group), extract it and move every
  existing use to it, core screens included; add the pattern to the style guide if it is missing.
- Refresh stories (with `LongText` where a grid changes), Playwright specs and docs screenshots.

**Why / risk / outcome:** an unstructured form hides which fields belong together and what a Save covers. Outcome:
screens grouped consistently.

**Exit criteria:** a findings list with each item fixed; before and after screenshots shown to the user and accepted.

**Built (account and findings table in `docs/decisions.md`, "Module 7 Phase 30"; pattern in the style guide, "Pattern: headed settings group"):**

- Eight findings, all fixed: hand-written group headings the size of the card title, a flat profile Overview, an unbroken
  baseline form, three different Lifecycle sections, a flat rule dialog, Add buttons floating above empty lists, a Defined by
  column breaking mid-word, and table cells with no caption on a phone.
- `HeadedSection` (`components/HeadedSection.tsx`) moved every settings group of the product onto one heading, help,
  pill, actions slot and separating rule, core screens included; `FormGrid` gained `legend`; `DirectoryTable` captions its
  stacked cells; `scripts/check_headed_section.py` (empty baseline) and a `CLAUDE.md` bullet keep it so.
- **Decided by: User:** all 46 documentation images that still showed "Delivery status" are retaken, and the tooling is kept:
  `scripts/docs-screenshots.sh` and `tests/playwright/docs-screenshots/` (a manifest of entries, Playwright against a throwaway
  Compose project seeded with the demonstration data), described in `docs/development.md`, "Documentation screenshots".
- New and retaken screenshots from earlier phases: profile Overview and Required groups tab, Own profiles, New profile,
  Profiles with Defined by, Project policies (page, confirmation, the exemption dialog and a refused project screen), Export
  and Import setup, the Required groups setting, the audit log, the profile and project Approval policy, Projects and the
  organisation Modules page. The audit event, the approval dialog and the health warning need a record in a particular state
  and are not in the manifest; `--list` names every image still without an entry.
- **For Phase 31:** nothing changed in a tool; the review changed layout only.
- **For Phase 32:** the screenshot stack uses the public demonstration account on its own database and ports.
- **For Phase 33:** the lifecycle-skip browser test took 22 s of its 30 s under two workers (it passed alone); the full
  Storybook run is the check for the table caption rule.

## Phase 31 — MCP tools verified with an AI client

**Scope:** the repository rule for any plan that changes MCP tools. No such run is recorded for this module, so it covers
**every** module tool (Governance, Traceability and those added in Phases 20 to 30), not only the new ones.

- Start the local stack and MCP server with seeded data; a fresh AI session with no repository context does plain-language
  tasks with each tool, using a temporary token that is revoked afterwards.
- Fix each failure and run it again; record tool, task and result in `docs/decisions.md`; update `mcp_guidance.md` and the
  generated reference.

**Why / risk / outcome:** tool tests pass while a client cannot work out how to call a tool. Outcome: each tool is proven
usable from its name, description and schema.

**Done 2026-12-02** (account and the per-tool table: `docs/decisions.md`, "Module 7 Phase 31"). A fresh session with no repository context
exercised all 60 tools. It found three defects, each fixed and re-run: a declared type `uuid` written into the tool schema (a validating client
rejected 403 of the server's 496 tools), `null` never sent (a policy or profile choice could not be cleared through a token; parameters now declare
`nullable`), and three misleading descriptions.

**Notes for later phases**

- **For Phase 32:** the new `nullable` manifest key lets a client send `null` for a declared body parameter; the proxied route's checks still apply.
  The approval-loosening refusal for a token was seen working (403).
- **For Phase 33:** `mcp-server/tests/test_server.py::test_tools_are_discoverable` fails against a stack with writes disabled; the CI stack enables
  them (it passes with `MCP_WRITES_ENABLED=true`).

## Phase 32 — Security review of Phases 20 to 31 (done 2026-12-02)

**Scope:** as Phase 19, for the work added since: open alerts and scan findings, dependency upgrades, and the identify,
verify, remediate review of access control (required groups, Q34 and Q42, the organisation audit log, group approvers, the "only" restriction, the
module tab extension point, project policy control, project-owned profiles, policy and setup file import), audit, bundle import, tenant isolation and MCP writes. Record in `docs/decisions.md` and
update the SOC 2 Known Gaps.

**Exit criteria:** nothing open that is not fixed or recorded with its reason.

**Done 2026-12-02** (account in `docs/decisions.md`, "Module 7 Phase 32"). Scans clean after dependency fixes (the three open Dependabot alerts, new
documentation site advisories, one development-only `cross-spawn`). One defect fixed: a project import made with a token applied profile choices that grant
access through required groups; it now imports none. New standing guard: `test_governance_route_gates.py` walks 128 routes as nobody, an outsider and a
plain member, and walks another organisation's profile ids.

**Notes for Phase 33**

- A local image build reuses cached `apk upgrade` layers and reports OpenSSL findings CI does not; build with `--no-cache --pull` before scanning.
- Gitleaks `dir` over a working directory reads git-ignored folders; scan a copy of `git ls-files -co --exclude-standard`.
- The Dependabot alerts close only when the branch merges and GitHub rescans `main`.

## Phase 33 — Local CI test review

**Scope:** the plan's last phase, run before the pull request is created. Run every check the pipeline defines, locally,
against the plan's branch, never by pushing and reading GitHub runs: every job in `.github/workflows/` (backend, frontend,
Storybook, Playwright, lint, type-check, docs, security scans).

- Run each job with `act` where it works (`docs/development.md`, "Testing the pipeline locally with `act`"). For a job `act`
  cannot run, read the workflow and run the same commands directly: the project scripts, `pytest`, `vitest`, Playwright, the
  `scripts/check_*.py` guards, the linters, `mypy` and the scanners. Run backend `pytest` invocations one at a time.
- Skip only what cannot run locally (Dependabot, registry pushes, the `docker-publish` job) and list each skipped job with its
  reason in the close-out note.
- Fix every failure within the phase without asking for further approval, until every runnable check passes. A flake is
  diagnosed to its root cause (never a timeout bump or a re-run as the fix), and a failure unrelated to the plan is fixed too.

**Exit criteria:** every runnable check passes; the close-out note lists the skipped jobs and why.

**Done 2026-12-02** (results per job, the six defects found and the skipped jobs: `docs/decisions.md`, "Module 7 Phase 33"). Every job
that can run locally passes. Fixed in this phase: the credential recovery command line (`python -m app.cli.credentials`) failed to start
on a circular import, a date-dependent evidence test, a route-name collision in the profiling test, an import statement-count test that
included fixed cost, a Storybook preload now done in the preview for every story, and a Playwright test split in two. Skipped, with
reasons in the decisions entry: the Playwright specs this branch did not touch (by the user's choice), `cla`, `publish-badges`,
`docker-build`, `docker-publish`, `images-gate`, `docs-deploy`, `version`, and the two scheduled workflows.

## Standing checklist per phase

Each phase applies the `CLAUDE.md` rules this module touches. Mark each as done, or give a
reason in `docs/decisions.md`.

- **Boundary:** no core file imports from `modules/traceability/`; every new core hook
  (`requires`, check providers, governable-type registry) is generic.
- **Bundles:** every table ships `project_bundle_hooks`/`org_bundle_hooks` with a round-trip
  test, template classification (`template_configuration_keys` for policies, rules, matrix
  definitions and types, and a project's profile opt-ins and opt-outs; `template_record_keys` with `template_reset` for exceptions, never
  carrying approval state), and hidden organisation defaults travel too.
- **Audit and SOC 2:** every mutation goes through `services/audit.py`; the identify → verify
  → remediate review goes in `docs/decisions.md`; update the policies' Known Gaps if one closes.
- **Artefact types** (exceptions): code via `generate_unique_code`, summary and search
  providers, `record_tables` with `count`, scaling probe, perf generator, `TagField`,
  quick-link, placements, `RecordCode`.
- **Frontend:** shared components only; `help` on non-obvious fields; `required` markers;
  `ListPageLayout`; `back` on record headers; label maps; `FormActions` header.
- **Time:** state which shape each date is and test boundary hours.
- **Seeds:** `seed_demo_data.py` and `seed_e2e_dataset.py` demonstrate each sub-component.
- **Docs:** `docs/modules.md`, `docs/solution-architecture.md`, `docs/mcp-server.md` where
  they change; the docs website per the phases above; `python scripts/check_doc_links.py`.
- **Tests:** a backend test per behaviour; `python scripts/check_mypy.py` at zero findings;
  one `pytest` run at a time.

## Acceptance criteria (overview §48, both subsets)

**Governance**

- Governance can be enabled/disabled per project, and each sub-component separately.
- Projects can configure lifecycle, approval, review and baseline policies.
- Policies reference roles rather than specific individuals.
- Governance can use Traceability results and Compliance results *(Module 9)*.
- Governance checks provide an overall project health view.
- Existing types run on the engine with unchanged default behaviour.
- An organisation can define profiles of policy, enforce them on every project or a chosen set, exempt named projects, and
  offer others as opt-in; a project sees which profile set each policy.

**Traceability**

- Requirement Types are configurable per project and can be ordered *(moved from Module 5)*.
- Traceability can be enabled/disabled per project; disabling it does not disable normal
  relationships.
- Projects can define rules built from nested AND and OR conditions and requirements, targeting requirement
  types and, once Module 9 registers them, Compliance Requirements; hierarchies of any depth are expressed as rules.
- Rules have configurable enforcement, and missing mandatory relationships are clearly
  identified.
- Traceability can prevent approval/baselining where configured *(through the baseline policy)*.
- Exceptions can be formally approved and are shown distinctly from satisfaction.
- Matrices are generated from actual relationships.
- A requirements traceability matrix can be produced and exported, and the requirements list,
  export and report show "Derived from" and "Source of" columns *(issue #41)*.
- Records with no links can be found with a list filter and counted in coverage, with
  `traceability_rules` switched off *(issue #41)*.
- Cross-project relationships are supported subject to permissions.

**Review additions (Q32 to Q40)**

- A profile can require a group in projects, with access and roles the project cannot change.
- A project cannot switch off what an Enforced profile uses there.
- Approval policies can name groups, as additional or as the only approvers.
- A rule and a matrix can each be created from a built-in template.
- Exceptions are a Traceability tab; Delivery status and Governance health share one page; traceability settings sit
  under Governance.
- The seeded demo shows a passing and a failing baseline check.
- An organisation decides, per policy kind, whether projects define their own, and can allow projects to own profiles.
- Policies, and the full module setup, export to a file and import with a preview.

**Combined**

- Any sub-component can be switched off without breaking the others, and none appears
  effective while a requirement of it is off.
- Each half is releasable without the other's unbuilt phases.
