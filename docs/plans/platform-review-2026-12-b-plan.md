# Platform Review, December 2026 (second review): Plan

**Status:** planned 2026-12-17; Phase 0 (sign-off) complete 2026-12-18: D1 to D16 all decided and recorded in `docs/decisions.md`. Phases 1, 2, 2b, 2c, 2d, 2d.2, 2e, 2f, 2g, 2h and 2i are done; the triage of Phase 2 added Phases 2c to 2i, and the triage of Phase 2i added Phases 2j and 2k. **Delivery:** one plan, one pull request unless the user says otherwise. **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`. A decision tagged `Agent (proposed)` is a recommendation awaiting sign-off in Phase 0.

**Source:** the user's review notes of 2026-12-17 (**Decided by: User**), fourteen items, in the order of section 1. Ordering instruction (**Decided by: User**): after the last implementation phase comes one **[R] Review** phase in which the user reviews every change together, and after it a phase that updates the documentation website.

## Status / Resume Here

12 / 34 phases complete. Next: Phase 2j (copy a diagram and the copy mechanism).

| # | Phase | Review item | Status |
| --- | --- | --- | --- |
| 0 | Sign-off of the decisions in section 4 | all | [x] |
| 1 | Module file ownership: inventory, moves, ownership check | 6 | [x] |
| 2 | Consistency review of every part of the app, core and modules (report) and your triage | 4, 16 | [x] |
| 2b | Consistency fixes: state labels, plural and sentence-case names, role display names, Evidence tag filter | 4, 16 | [x] |
| 2c | Consistency fixes: one comment system (Markdown and attachments in the shared table, 13 types moved) | 4, 16 | [x] |
| 2d | Consistency fixes: approval and comment notifications for module records | 4, 16 | [x] |
| 2d.2 | Consistency fixes: subscribers on every record; a first comment subscribes the commenter | 4, 16 | [x] |
| 2e | Consistency fixes: Decision Types get an organisation tier | 4, 16 | [x] |
| 2f | Consistency fixes: review dates for the approved-record types | 4, 16 | [x] |
| 2g | Consistency fixes: Compliance and Traceability reports in the report designer | 4, 16 | [x] |
| 2h | Consistency fixes: module route coverage check and the missing browser specifications | 4, 16 | [x] |
| 2i | Consistency fixes: behaviour parity of editors and record actions (survey, triage, auto-save, conflict notice, Save key) | 4, 16 | [x] |
| 2j | Consistency fixes: copy a diagram, and one copy mechanism for records | 4, 16 | [ ] |
| 2k | Consistency fixes: the editors that hold their own unsaved state (overview dashboard, report pack, record grid) | 4, 16 | [ ] |
| 3 | Traceability rules: conditions on the record at the other end of a link (owner scope, approval state) | 1, 5, 12 | [ ] |
| 3b | Standard end states (Completed, Withdrawn with a reason, Cancelled), for every record type: design and sign-off | 15, 16 | [ ] |
| 3c | Standard end states: build and migration, every record type | 15, 16 | [ ] |
| 3d | Links to withdrawn records: marks, review and policy | 15 | [ ] |
| 4 | Traceability: required modules and registered configuration checks | 1, 9 | [ ] |
| 4b | Governance profiles force and set project configuration (apply and lock on the Phase 4 registry) | 17 | [ ] |
| 5 | Traceability: refuse a link that breaks a rule when it is made (option per rule, strict by default) | 12 | [ ] |
| 6 | Project creation: optional modules step | 2 | [ ] |
| 7 | Page groups: Decisions with Open Questions; Strategy with Future States and Guiding Principles | 10, 11 | [ ] |
| 8 | Future State into Strategy: design and sign-off | 13 | [ ] |
| 9 | Future State into Strategy: build and migration (after the Phase 8 sign-off and Phase 3c) | 13 | [ ] |
| 10 | Service user tokens are findable | 8 | [ ] |
| 11 | MCP tool budget: generic record tools modules register into, presets | 14 | [ ] |
| 12 | Forms: conformance harness and sweep | 7 | [ ] |
| 13 | Button outlines and chevrons review | 3 | [ ] |
| 14 | MCP verification with a fresh AI session | 14 | [ ] |
| 15 | **[R] Review**: the user reviews all changes together | all | [ ] |
| 16 | Documentation website, README, architecture, decisions log, SOC 2 check | all | [ ] |
| 17 | Security review | all | [ ] |
| 18 | Local CI review | all | [ ] |

A phase that a later decision closes counts as complete, with the decision cited. Phases 12 and 13 follow every phase that adds interface, so new screens are swept too.

```mermaid
flowchart LR
    P0["0 Sign-off"] --> P1["1 Ownership"]
    P1 --> P2["2 Consistency report, all parts, and triage"]
    P2 --> P2b["2b Names and labels"]
    P2b --> P2c["2c One comment system"]
    P2c --> P2d["2d Notifications"]
    P2d --> P2d2["2d.2 Subscribers"]
    P2d2 --> P2e["2e Decision Types"]
    P2e --> P2f["2f Review dates"]
    P2f --> P2g["2g Reports"]
    P2g --> P2h["2h Route coverage"]
    P2h --> P2i["2i Editor parity"]
    P2i --> P2j["2j Copy"]
    P2j --> P2k["2k Other editors"]
    P2k --> P3["3 Link conditions"]
    P3 --> P3b["3b End states design"]
    P3b --> P3c["3c End states build"]
    P3c --> P3d["3d Links to withdrawn records"]
    P3 --> P4["4 Required modules, checks"]
    P4 --> P4b["4b Force and set configuration"]
    P3 --> P5["5 Refuse at link time"]
    P4b --> P6["6 Project creation step"]
    P2b --> P7["7 Page groups"]
    P7 --> P8["8 Future State design"]
    P8 --> P9["9 Future State build"]
    P6 --> P10["10 Service user tokens"]
    P9 --> P11["11 MCP tool budget"]
    P5 --> P11
    P3d --> P11
    P3c --> P8
    P10 --> P12["12 Forms sweep"]
    P11 --> P12
    P12 --> P13["13 Button review"]
    P13 --> P14["14 MCP verification"]
    P14 --> P15["15 R Review"]
    P15 --> P16["16 Docs website"]
    P16 --> P17["17 Security review"]
    P17 --> P18["18 Local CI"]
```

## 1. The review items and what the code shows

Facts below were read from the code on this branch (`feature/platform-review-dec-2026-02`) on 2026-12-17, when it was based on `main` at #81. `main` has since taken Module 16 (#82), so Workflow Capture is on this branch; the module and tool counts below are re-measured in Phases 1, 2 and 11.

| Item | Request (the user's wording, formalised) | Finding | Phase |
| --- | --- | --- | --- |
| 1 | Traceability policies enforce project configuration (for example, workflows need diagrams) | A profile already enforces lifecycle states, approval, review, baseline checks, stage workflow, required groups, traceability rules, matrices and which kinds of policy a project may define (`docs/modules.md` §4l17). Gaps: a profile cannot require **another module** to be on (the hold of `modules/traceability/hold.py` keeps only Traceability itself on); a baseline check of a module that is off is skipped silently; no module registers a check for "a workflow has a diagram" or "a standard is assigned". | 4 |
| 2 | An optional step at project creation to choose the enabled modules | `ProjectCreate` carries no module choice; a template project copies module state (`services/template_content.py`); switches are made afterwards in project administration (`services/module_switches.py`). | 6 |
| 3 | Review button outlines and chevrons | `.btn` is outlined by default (`theme.css`) and `.app-header .btn` forces a translucent outline, so the header carries outlined buttons. 46 `ChevronDown` uses across 21 components. | 13 |
| 4 | Find the inconsistencies between modules (widened 2026-12-17 to every part of the app, item 16) | Nine modules are present on this branch (Workflow Capture came with C1). The report is `docs/consistency-report.md`; your triage chose the fixes in Phases 2b to 2i. | 2, 2b to 2i |
| 5 | Can traceability require that an approved record's links are approved too? (Added: enforced only when the record moves to approved.) | **No.** A link leaf counts records by link type, direction, record type, sub-type and project (`rule_tree.py` `LinkLeaf`, `Target`); it cannot test the state of the record at the other end. The only related control is the change-request lock on links of approved requirements. | 3 |
| 6 | All module files, tests included, are inside the module | Backend module tests are in `backend/app/modules/<key>/tests/`; 22 files in `backend/tests/` import a module package and Playwright specs of modules sit in both `tests/playwright/tests/modules/<key>/` and `e2e-workflows/`. Some are legitimate core tests that use a module as a fixture. `seed_demo_data.py` (5,382 lines) holds module data. | 1 |
| 7 | Sweep all forms for style guide compliance | Every static check has an empty baseline (`check_field_help`, `check_form_markup`, `check_required_markers`, others), so what remains is what a script reading source cannot see (header actions reachable, create and edit parity, widths, behaviour). 143 files use `FormActions`. | 12 |
| 8 | Cannot find how to add a personal access token for a service account | It exists: People, **Add user**, **New service user**, then open the service user in the Users list and choose **Issue token** (`ServiceUserDetailModal.tsx`). The person's own tokens are under Preferences, which says nothing about service users. The product says "service user"; the request says "service account"; the API field is `is_service_account`. | 10 |
| 9 | Traceability enforces the Compliance module being on and standards linked to the project | Same gap as item 1. Compliance has `ProjectCompliance` (a project's standard assignment) but registers no baseline check or health provider for it. | 4 |
| 10 | One page for Decisions and Open Questions | Decisions is module `decisions`; Open Questions is module `context_strategy`. They are separate rail entries. A page that spans two modules needs a generic mechanism (C3). | 7 |
| 11 | One page for Future State, Strategy and Guiding Principles | All three are in `context_strategy`, each with its own rail entry (five entries for the module). | 7 |
| 12 | Enforce that a requirement may use only organisation strategy, not project strategy | Strategy is scoped to the organisation or a project. A rule leaf cannot name the owner scope of the record at the other end. Rules are evaluated at baselines and approvals only, never when a link is made. | 3, 5 |
| 13 | Merge Future State into Strategy, perhaps as a type | Field overlap is about 80% (`models.py`: both have current state, desired state, outcomes, measures, constraints; Future State adds target date and assumptions; Strategy adds objective, rationale, priority, time horizon). Both have the same seven states, the same org or project scope and versions. About 70 files name Future State (38 backend module files, 20 frontend, 9 backend tests, docs). | 8, 9 |
| 14 | Too many MCP tools: VS Code loads about 150, there are 550+ | **Confirmed**: 93 hand-written + 39 declared core + 426 module tools = 558 on this branch; Workflow Capture adds 48 on its branch (606). A toolset filter exists (`X-Reqtrack-Toolsets`, `?toolsets=`) but the default is every tool, and the VS Code setup page does not mention it. Single modules exceed a client cap (Compliance 85, Stakeholders 80, Context & Strategy 75). | 11 |
| 15 | Added 2026-12-17: when a linked record passes approval (superseded, retired, withdrawn), force a review of the links or mark them not valid | There is no such mechanism: no link carries a review or validity mark (the carried-over `note` and Confirm link serve a different purpose), and rules do not look at the far record's state. `ModuleDefinition.on_artefact_changed` already reports a record's change. | 3d |
| 17 | Added 2026-12-18: a governance profile can force and set project configuration, not only check it | A profile enforces lifecycle, approval, review, baseline and group policy and can hold a module on (`hold`) or grant managed groups, but no mechanism lets a profile set a project's configuration value or stop the project changing it. The Phase 4 registry (D9) checks only. | 4b |
| 16 | Added 2026-12-17: the whole app, core included, should be consistent; end states are the example, so one term, **Withdrawn**, with a reason (for example Superseded or Retired) | The same idea has different states by type: Requirement `archived`; Strategy, Future State, Guiding Principle `superseded` and `retired`; Decision `superseded`; Persona, Stakeholder, Need and Architecture records `retired`; Change Request and Open Question `withdrawn` (a different meaning: pulled back before a decision, see D13); and an unconditional archive flag on 12 models, so an Active record can be archived with its state unchanged. | 2, 2b, 3b, 3c |

## 2. Challenges to the request (read first)

- **C1. Workflow Capture was not on this branch.** Module 16 (the 77-phase Workflow Capture module) lives on `feature/workflow-capture`, 82 commits that are not in `main`; `backend/app/modules/workflow_capture/` holds no tracked file here. Item 1's example (workflows need diagrams), the module count in item 4, the tool count in item 14 and the Future State and page work (Workflow Capture adds record types) depend on it. Building on this branch and merging Module 16 later would mean rework in Phases 1, 2, 4, 11 and 16. **Decided (D1, User):** merge Module 16 first, then rebase this branch before Phase 1. **Done:** Module 16 merged as #82 and this branch sits on it (`backend/app/modules/workflow_capture/` is present).
- **C2. Item 13 reverses an explicit User decision.** Module 1's sign-off made Future State a separate artefact (`docs/decisions.md`, "Future State becomes a separate, first-class artefact", **Decided by: User**). Its reason was that organisation and project outcomes differ in shape. That reason concerns **scope**, and both types already have the same org or project scope, so it does not by itself require two types. The merge is still costly: a data migration of released rows, a code prefix and counter per project, link and bundle references by type string, 75 tool definitions in the module, reports and search. **Decided (D2, User):** merge, but only after a design phase (8) that settles codes, links and migration and is signed off; Phase 7 delivers the single page either way.
- **C3. A page that spans modules must not be a cross-module import.** Decisions and Open Questions are in different modules; the boundary rule forbids one importing the other. The solution is a generic **page group** on the registration schema (Phase 7), used by both pairs.
- **C4. "Enforce" has three timings, and the product enforces only two.** Rules and checks run at baselines and at approval (`GovernanceSeam.BASELINE`) and are shown in health; drafts are never blocked, by design. "A requirement can only use organisation strategy" reads as a refusal when the link is made. Without Phase 5 it is reported and blocked at approval, not prevented. **Decided (D3, User):** an option per rule, strict by default, limited to rules at the Required level whose maximum the new link would exceed.
- **C5. "Approved records must have approved links" can deadlock.** If requirement A and requirement B link each other and each needs the other approved first, neither can be approved. Mitigations built into Phase 3: the condition names direction and link types (a "depends on" link, not every link); a baseline that approves a set counts the members of the set as approved; an approved traceability exception remains the escape. Enforcing only at the move to approved (**Decided by: User**) is a per-rule `enforce_at` (Phase 3): it lets drafts link freely and removes the check from baselines and reports, but it does not by itself break a mutual-link deadlock, so the mitigations stay. A link added to an approved record afterwards is caught by Phase 5, not by the approval check.
- **C6. "Approved" is not one state.** Requirements, decisions, strategies and others have different paths and labels. Phase 3 adds `LifecycleDefinition.state_kinds`, a closed vocabulary of kinds that carry behaviour, mapped from each type's own state names (the pattern the stage workflow already uses: free names over closed kinds). It starts with `approved` (the record has passed its approval gate and is in force) and gains `withdrawn` in Phase 3c. A registry test fails a type with a gated state and no `approved` mapping; a type with no approval concept is not judged, never treated as unapproved.
- **C7. The MCP problem is the count, and the cause is one tool per verb per record type.** Of the 426 module tools, about 300 are list (90), get (86), create (45), update (36), archive, retire, approve and similar verbs repeated for each type. No generic record tool exists today: generic REST routes exist for export, import, search and links only, so each module declares a tool per route. The user's direction (D4) is generic tools with the record type as a parameter, which modules register into. The cost is that a typed tool gives an AI client an exact schema; a generic `create_record` must instead give it `describe_record_type`, so Phase 11 keeps the typed tools until a fresh AI session (Phase 14) completes the same tasks with the generic ones. The estimate is about 260 tools after the change (a default list still above a 128 cap), so presets stay for the cap. The toolset filter already exists, so the demonstration also failed on documentation: the VS Code page does not mention it.
- **C8. "Review all modules" and "all forms" are unbounded unless given a finish line.** Phase 2 fixes the dimensions and produces a report; you triage it and Phase 2b (with further lettered phases if the triage needs them) makes the fixes in this plan, before the phases that build on module structure. The Status table is updated at triage so the count is true. A finding that Phases 3c, 7, 12 or 13 already cover is assigned there, not done twice. Your aim that every part of the app, core included, is consistent (item 16) is the standard the review applies: a difference between two record types is a finding unless the report gives its reason. Phase 12 builds a harness so the sweep cannot regress, instead of a one-off manual pass.
- **C10. One Withdrawn state with a reason is a good idea, and a large change.** Decided (D10, **User**): a single standard state, **Withdrawn**, takes an **approved** record out of force (only an approved record can be withdrawn), and a **reason** says why (D12: Superseded, Retired, Archived). Consequences the plan accepts and manages: (a) it is a **released-data migration** across every type that has such a state today (Strategy, Future State, Guiding Principle, Decision, Persona, Stakeholder, Stakeholder Need, Architecture records, Requirement if `archived` means out of force), with the reason derived from the old state; the Change Request and Open Question states called `withdrawn` are a different matter (they are pulled back before any approval) and are settled by D13; (b) it **changes shipped values** in API responses, filters, saved reports, notifications, MCP parameters and CSV files, so legacy values stay accepted on input (imports, bundles, filters, saved definitions) and map to Withdrawn with the reason, and the output change is listed in `docs/decisions.md` with the reason it is justified (a released contract is never changed silently); (c) **Archived and Withdrawn meet at approval** (**Decided by: User**): archiving an approved record is a withdrawal with the reason **Archived** (it leaves force and is hidden); a record that is not approved is simply Archived (hidden, as today) and is never Withdrawn. Today an Active Strategy can be archived with its state unchanged, and rule evaluation then skips it silently (`docs/modules.md` §4l17), which is the traceability gap this closes. Traceability treats an archived record and a withdrawn one alike (Phase 3d); (d) **Rejected stays**: it is a reviewers' decision on a proposal, Withdrawn is the owner's or organisation's act on something that was proposed or in force; (e) the reason and the optional successor are an **overlay on the Withdrawn state**, as completion is an overlay on a requirement: stored once, in a shared table keyed by record type and id (as tags and placements are), never as a state per reason and never as a column a module adds; whether the **withdrawal itself** should also be an overlay on Approved, with the status left as Approved, is a design question for Phase 3b (its comparison is in 3b (j); the recommendation is a state, because an overlay that negates the status it sits on makes every reader of `status`, list, filter, export and tool show an "Approved" record that is not in force, which completion does not, since a completed requirement is still in force); (f) a person's word "phase" for this is the lifecycle **state**; "phase" in the product means a project stage phase, so the term is not reused. Phase 3b tabulates every record type and you sign off the mapping before Phase 3c migrates anything.
- **C11. Completed belongs in the standard set, as a kind, but not in every lifecycle.** You asked whether Complete should be standard (an Open Question is answered and then complete). Yes, as a fourth end kind beside Withdrawn: the terminal kinds become **Completed** (finished with its result: an Open Question answered, a Pain Point addressed, a Risk closed after treatment, an Enhancement Request delivered), **Withdrawn** (an approved record taken out of force, with a reason), **Cancelled** (abandoned before approval or completion, D13) and **Rejected** (declined by reviewers), with Archived as the hide flag. Limits: (a) a Strategy, Decision or Guiding Principle does not complete, so the kind is offered only where a type's lifecycle has a result state; (b) a Requirement's completion is an **overlay** independent of lifecycle state (C-G-11, **Decided by: User**: it can be reversed by a failed review and leaves the requirement approved and locked), so the Requirement keeps it and exposes it through the same `is_complete(record)` reading as a state would; an **Action already uses a state** (`outcome_status`: pending, completed, failed). The code records both terminal values the same way (`completed_at` is "when the outcome was recorded, whichever of the two it landed on") and nothing treats them differently except filters and reports, so (**Decided by: User**, as a reading of the model) a failed action is a **completed** one whose **result** is Failed: the state is Completed, the result (Passed or Failed) is an overlay on it, as the reason is on Withdrawn. A reused action raises a further question (3b (k)): an Action serves several requirements and today holds one outcome, which a re-run resets to pending (`services/actions.py`), so the result belongs to each use (D15); whether the Requirement should also move to a state is a Phase 3b question, not assumed, because it reverses C-G-11; (c) the kind is the standard and the label may differ where a domain term is established, but the default is the one label, **Completed**, with the type's nuance in an optional outcome note, because your aim is one term for one thing (D14); (d) the shape is the same for every end kind: a **kind** (the state) and an optional **overlay** (a reason for Withdrawn, a result for Completed) held in the one shared record, so a list can show "Completed (Failed)" and filter on the result, and a report that counts completed actions states whether it includes failed ones; (e) Completed has no traceability marks: a link to a completed record stays valid, unlike a link to a withdrawn, cancelled or archived one.
- **C12. Going back from Withdrawn: allowed for a short time, then only through the full path.** You want to undo an accidental withdrawal without opening a way round approval later. What a return can bypass depends on what changed meanwhile, so the controls are: (a) **content is frozen while withdrawn** (no edit, new version or link change that the type's approved state would not allow), so a **Reinstate** restores exactly the version that was approved and approves no new content; (b) Reinstate is available only for a **reinstate window** after the withdrawal, **a governance policy** (**Decided by: User**) with a default of **7 days** (**Decided by: User**): a field of the lifecycle policy (`LifecyclePolicy`, `GovernanceSeam.LIFECYCLE`, the Lifecycle tab of a profile and the project's own lifecycle policy), per record type or for every type, merged as the other lifecycle policies are, so the shortest window among the applying sources wins and no source relaxes another; 0 means never, and a policy may choose no limit, shown with a warning, because the limit exists for an integrity reason and the flexible reading applies; (c) Reinstate is an **approval act**: by default it needs the type's approval right (`require_approver`, **Decided by: User**), and the **approval policy** may name explicit roles or groups for it, to widen it (added to the default) or to restrict it (`only` these, as the approval policy's restriction already works and merges), in a "Who may reinstate" column of the approval policy table; it follows approval separation, the approval policy and the AI-approval gate, needs a comment, and is recorded as `reinstated` in the history and versions beside the original approval; (d) where a project locks approved records behind a change request, Reinstate follows that lock as Withdraw does; (e) a **Superseded** record cannot be reinstated while its successor is in force, and a record withdrawn with the reason Archived is reinstated by Unarchive under the same window; (f) after the window, or where the approver wants changes, **Restart** moves the record to Draft (a new version for a versioned type) so it takes the whole path, approval included, which is a return without a bypass; (g) Reinstate clears only the link marks that the withdrawal made and that nobody has yet handled (Phase 3d). The window, its default and the right needed to reinstate (the approval right by default, widened or restricted by the approval policy) are decided (D16).
- **C9. Terminology.** "Phase" in item 15 is the lifecycle **state**. "Product" in items 12 and 13 is read as **project** (the terminology setting maps the label); "PAT" is a **personal access token**; "service account" is the **service user** (the UI and documentation term; Phase 10 uses one term everywhere).

## 3. What a profile can enforce, and where

```mermaid
flowchart TB
    subgraph NOW["Enforced today"]
        L["Lifecycle: required states"]
        A["Approval: who may approve"]
        RV["Review: interval, owner"]
        B["Baseline: required fields, approvals, rules at Required"]
        SW["Stage workflow"]
        RG["Required groups"]
        DC["Project definition control"]
    end
    subgraph NEW["Added by this plan"]
        RM["Required modules and parts (4)"]
        CK["Registered checks: standards assigned, workflow has a diagram (4)"]
        FE["Far-end conditions: owner scope, approval state (3)"]
        PL["Refuse at link time (5)"]
    end
    NOW --> W["At baseline and at approval"]
    NOW --> H["In governance health"]
    NEW --> W
    NEW --> H
    PL --> M["When a link is made"]
```

## 4. Decisions

All decisions were answered in Phase 0 (D10 to D16 were raised after the first draft). Where the answer differs from the recommendation, the Recommendation column keeps the proposal and the Status column states what was decided.

| # | Decision | Recommendation | Tag | Status |
| --- | --- | --- | --- | --- |
| D1 | Sequencing with Workflow Capture (C1) | Merge Module 16 to `main`, rebase, then start Phase 1 | User | Decided 2026-12-17 |
| D2 | Future State becomes a Strategy type (C2) | Merge after a signed-off design (Phase 8); the page group (Phase 7) ships regardless | User | Decided 2026-12-17 |
| D3 | Refuse a rule-breaking link when it is made (C4) | A per-rule option on a Required rule with a maximum, **on by default for a new rule**; an existing rule keeps the option off so an upgrade changes no behaviour (**Agent**, to avoid refusing links that are valid today) | User (option, default strict), Agent (existing rules) | Decided 2026-12-17 |
| D4 | How the MCP tool count falls (C7) | Generic record tools with the record type as a parameter, into which each module registers its types; typed list, get, create, update and state tools are retired once a fresh AI session matches them; named presets cover the remainder and the VS Code cap | User (direction), Agent (details) | Decided 2026-12-17 |
| D5 | Module step at project creation | A second step after Details, skippable; starts from the chosen template's module state, else the organisation's defaults; modules held on by an Enforced profile or required by another are locked on with the reason shown | User (agreed to the recommendation) | Decided 2026-12-18 |
| D6 | Page group form | One rail entry per group, tabs per record type with an **All** tab only if it costs no new query shape (design in Phase 7); each type keeps its own route, list and detail page | User (agreed to the recommendation) | Decided 2026-12-18 |
| D7 | Module consistency findings | Report, then your triage, then the fixes in this plan as Phase 2b and lettered phases (replacing the proposal to report only) | User | Decided 2026-12-17 |
| D8 | Button chrome | Outlined only for secondary buttons in page content; no outline in the application header or navigation; a chevron only where a control opens a choice of values (a picker, a split button), never on an actions menu or a navigation entry | User (agreed to the recommendation) | Decided 2026-12-18 |
| D9 | Project-level versus record-level checks (Phase 4) | The recommendation was to reuse `BaselineCheckProvider` and `HealthProvider` with a project-level flag, so a profile has one place to enable a check. **Decided: a new project-configuration check registry** (`ModuleDefinition.configuration_checks`), because those providers are shaped around a baseline's records of a type and the checks asked for are facts about a project's configuration; the existing providers are not extended for it | User (chose against the recommendation) | Decided 2026-12-18 |
| D10 | One standard end state (C10) | **Withdrawn** with a reason, for approved records of every type, core and modules; archiving an approved record is a withdrawal with the reason Archived; a record that is not approved is Archived, never Withdrawn; Rejected stays separate | User | Decided 2026-12-17 |
| D12 | Withdrawal reasons and what they do | An overlay on the Withdrawn state, not a state each (shared record, as completion is an overlay on a requirement); closed kinds **Superseded** (a successor may be named and linked), **Retired** (end of life, nothing replaces it) and **Archived** (the record was archived while approved); a reason is required except for Archived, a note is optional; **Decided: an organisation may add its own reason names over the three kinds** (free names over a closed vocabulary of kinds, the stage workflow pattern; the kind carries the behaviour, never the name); its storage, hiding and restoring, and nested-project fallback are designed in Phase 3b | User (names over kinds), Agent (kinds) | Decided 2026-12-18 |
| D13 | Change Request and Open Question "withdrawn" (pulled back before approval) | Rename both to **Cancelled** (the proposer or owner abandons it before a decision), legacy `withdrawn` values accepted on input | User (agreed to the recommendation) | Decided 2026-12-17 |
| D14 | Completed as a standard end kind (C11) | Kinds Completed (with a result overlay: Passed or Failed where the type records one, so an Action's failed outcome becomes Completed with the result Failed), Withdrawn (reason overlay), Cancelled, Rejected, with one label each; Completed offered only where a type has a result state; the Requirement's completion stays an overlay (C-G-11), read through one helper, and an Action's completed and failed outcomes become Completed with a result; the type's nuance goes in an outcome note | User (agreed to the recommendation) | Decided 2026-12-18 |
| D16 | Going back from Withdrawn (C12) | Reinstate within a window set by lifecycle policy (default 7 days; 0 means never; the shortest applying window wins); by default needs the approval right, and the approval policy may name explicit roles or groups to widen or restrict it; an approval act with a comment; Restart as Draft at any time; content frozen while withdrawn | User (window, default, who may reinstate), Agent (the rest) | Decided 2026-12-17 |
| D15 | Where an Action's Passed or Failed result lives (C11, 3b (k)) | Per use, on the action's link to each requirement it serves, not once on the action | User | Decided 2026-12-17 |
| D11 | Approval-only enforcement of far-end conditions | Per-rule `enforce_at`; the approved-links template uses `approval` alone | User | Decided 2026-12-17 |

## 5. Phase specs

Each phase states why it exists, the risk it addresses and the outcome; every phase also meets the standing checklist (section 6).

### Phase 0. Sign-off

- **Why:** several items reverse or extend earlier User decisions (C2) or change what "enforce" means (C4). D1 to D4, D7, D10, D11, D13, D15 and D16 were answered on 2026-12-17 and D5, D6, D8, D9, D12 and D14 on 2026-12-18 (**Decided by: User**).
- **Risk:** building a migration or a seam that the user would not have chosen.
- **Outcome (done 2026-12-18):** D1 to D16 answered and recorded in `docs/decisions.md` as `Decided by: User`; this plan edited to match (Phase 5 is confirmed by D3; Phase 3b (b) and Phase 4 follow D12 and D9).

### Phase 1. Module file ownership (item 6)

- **Why:** the module system exists so a module's code, tests, stories, specs and seed data can be moved or removed with its directory.
- **Risk:** a module test left in core hides module behaviour from the module's own run and breaks when the module changes; a core test that names a module's table couples core to it.
- **Outcome:** an inventory (generated, committed under `docs/`) classifying every file outside `backend/app/modules/<key>/` and `frontend/src/modules/<key>/` whose subject is one module (backend tests, Playwright specs, scripts, seeds, perf data, stories); each moved into the module (`backend/app/modules/<key>/tests/`, `tests/playwright/tests/modules/<key>/`, a module seed hook). A test that exercises a core mechanism with a module as one fixture stays, and the inventory says why. Seed data moves behind a generic `ModuleDefinition` seed hook (consumed by `seed_demo_data.py` and `seed_e2e_dataset.py`), never a per-module edit of those scripts.
- **Done 2026-12-18:** see `docs/decisions.md` ("Phase 2c, one comment system") and `docs/modules.md` §4l8. The shared table gained attachments (`record_comment_files`) and reactions (`record_comment_reactions`); sixteen types moved through migrations 0223 to 0230 (Requirement, Change Request and Action in 0230, after a review that found their own tables had no reason to stay apart); every type gained Delete (author or manager) and file attachments; one `ArtefactCommentsSection` replaced the two thread components.
- **Check:** `scripts/check_module_ownership.py` fails a file in a core location whose imports or name make exactly one module its subject, with a short named exemption list; it runs in `.githooks/pre-commit` and CI.
- **Tests:** the check's own test; the full backend suite and Playwright shards still discover every moved file (`check_playwright_shards.py`).

### Phase 2. Consistency review of every part of the app, and triage (items 4, 16)

- **Why:** each module and each core area was built in its own plan; differences that you would see as inconsistency, or that complicate the next module, are not recorded. The scope is every registered record type, core (requirements, change requests, actions, stages, projects, organisations, users) and modules alike.
- **Risk:** an open-ended review that produces opinion and no decision.
- **Outcome:** a consistency report, created in the `docs/` folder by this phase: a matrix of modules against fixed dimensions with a verdict per cell, and a ranked list of differences, each with an effort estimate and the plan phase (if any) that already covers it. Dimensions: lifecycle vocabulary (state names, which state means approved, which take a record out of force, label wording); rail entries and their count; administration layout and names; sub-component naming; role naming (`*_owner`/`*_approver` against `*_manager`); lifecycle shape and labels; code prefixes; list, detail, create and edit patterns from the style guide; export, import, tags, placements and search coverage; report coverage; MCP naming, count and guidance; seed and demo data; documentation page and screenshot coverage; settings location (module panel, project, organisation). The phase makes no code change; it ends with your triage (fix, defer with a reason, or accept as intended), recorded in `docs/decisions.md`.
- **Tests:** none (report); the matrix is generated where a dimension can be read from the registry, so it can be re-run.
- **Done 2026-12-18:** see `docs/decisions.md` ("Phase 2c, one comment system") and `docs/modules.md` §4l8. The shared table gained attachments (`record_comment_files`) and reactions (`record_comment_reactions`); sixteen types moved through migrations 0223 to 0230 (Requirement, Change Request and Action in 0230, after a review that found their own tables had no reason to stay apart); every type gained Delete (author or manager) and file attachments; one `ArtefactCommentsSection` replaced the two thread components.

### Phase 2b. Consistency fixes: names and labels

- **Why:** the report (`docs/consistency-report.md`, F3, F9, F10, F12) found the same idea under different words and one list without a filter the backend already supports; each is a small change, and the Phase 7 pages take their names from this phase.
- **Risk:** a label changed in one place and not the others reads as two things; a rename of released stored values would break clients (stored keys stay).
- **Outcome:** (a) state labels one wording: "Under review" for change request and Workflow (keys unchanged), "Rejected" for the Enhancement Request label "Declined" (key unchanged), "Ready for decision", "Requires reassessment"; (b) rail entries, sub-component names and list labels are plural for a list and in sentence case (Strategies, Future states, Pain points, Guiding principles, Open questions, Enhancement requests, Research extras); (c) administration section labels, tab labels and group names in sentence case; the style guide states the rule and a check fails a Title Case section label; (d) role display names formal ("Architecture Organisation Admin"), `org_reports_viewer` described as the Context & Strategy reports role, and a naming rule for new roles in `docs/modules.md`; (e) the Compliance Evidence list gets `TagFilterField` with `useTagFilter`.
- **Tests:** a backend test reading names from the registry (rail, sub-components, sections, roles, state labels) for case, plural and the abbreviation; the style guide check for frontend section labels; Storybook and a Playwright specification for the Evidence tag filter; the consistency matrices re-run.

### Phase 2c. Consistency fixes: one comment system

- **Why:** thirteen record types keep their own comment table and comment-attachment table while Architecture and Workflow Capture use the shared `record_comments` table (F1); every comment improvement is built twice and Future State and Strategy (Phase 9) would migrate two comment tables.
- **Risk:** the shared table is plain text with no attachments, so a move that does not extend it first loses Markdown and files from released comments; a migration of comment rows must keep authors, times and edit stamps.
- **Outcome:** `record_comments` carries a Markdown body and attachments through a shared comment-file link, with `ModuleDefinition.record_comments` unchanged for a module that opts in; the thirteen types (Decision, Strategy, Future State, Pain Point, Guiding Principle, Open Question, Persona, Stakeholder, Stakeholder Need, Engagement, Risk, Enhancement Request, Traceability exception) are moved with one migration that copies rows and files and drops the per-type tables; their comment routes, MCP tools, bundle sections and search fields keep their shape and read the shared table; Markdown declarations move to the shared columns. The Requirement, change request and action comments move too, and every comment gains a heart reaction (`record_comment_reactions`) and Delete (author or manager).
- **Tests:** a migration test on populated data (counts, authors, edit stamps, files); a bundle round trip; the comment, search and MCP tests of every moved type; the registry check that no module declares a comment table of its own.
- **Done 2026-12-18:** see `docs/decisions.md` ("Phase 2c, one comment system") and `docs/modules.md` §4l8. The shared table gained attachments (`record_comment_files`) and reactions (`record_comment_reactions`); sixteen types moved through migrations 0223 to 0230 (Requirement, Change Request and Action in 0230, after a review that found their own tables had no reason to stay apart); every type gained Delete (author or manager) and file attachments; one `ArtefactCommentsSection` replaced the two thread components.

### Phase 2d. Consistency fixes: notifications for module records

- **Why:** an approver of a Decision, Strategy, Future State, Guiding Principle or Workflow is never told that a record awaits approval, and a comment on a module record notifies nobody (F2).
- **Risk:** a per-module sender repeats the drift; notices to the wrong people would disclose a record, so the recipients are those who may already read it.
- **Outcome:** `services.lifecycles.check_move` (or the transition seam it belongs to) notifies the holders of the approval right when a record enters a gated state, and a decision on it notifies the author, through registered notification types named for the record type; comments on a record of a module notify its owner and earlier commenters through the shared comment service (after Phase 2c); no module writes a sender.
- **Tests:** a registry test that every gated lifecycle produces the notification; recipient and isolation tests (a user who cannot read the record gets none); no sending inside the request (`services.after_commit.defer`).
- **Done 2026-12-18:** `services/record_notices.py` sends the request, decision and comment notices for every registered lifecycle and comment system through `after_commit.defer`; two generic types replace per-record-type ones; organisation-owned records are included (`Notification.organization_id`, migration 0231); account and gaps in `docs/decisions.md` and `docs/modules.md` section 4l28.

### Phase 2d.2. Consistency fixes: subscribers on every record

- **Why:** only the Requirement and the Change Request have subscribers (a Subscribe action, a Watching tab, users and groups as watchers); a module record has none (F2, raised in review of Phase 2d). Phase 2d tells a record's owners and its earlier commenters of a new comment, and a commenter cannot opt out.
- **Risk:** a second follower mechanism beside `subscriptions`; notices to a person who lost access to the record; `subscriptions.entity_type` is 20 characters and a module's record type names are longer; a mass change of who is told on released records if existing commenters are subscribed.
- **Outcome:** the `subscriptions` table and its `watchers` and `subscription` routes serve every registered artefact type (`/projects/{id}/artefacts/{type}/{id}/subscription` and `/watchers`, the shape the Requirement already has), with `entity_type` widened in migration 0231 (unreleased, edited in place). A person's first comment on a record subscribes them (`record_notices`, beside `queue_comment_notice`; a later comment never re-subscribes, so an unsubscribe holds). The comment notice goes to the record's subscribers (users, and the members of watching groups) and its owners, minus the author, filtered to people who can open the record; the earlier-commenter rule and the follower hook (`core_comments.notify_followers`) are removed, so Requirement, Change Request and Action are told by the same sender. `DetailLayout` draws the Watching tab for every page that passes `record` (a Subscribe or Unsubscribe button above the watchers; managers add and remove users and groups), and the Requirement and Change Request pages use it too. Existing commenters are not subscribed by the migration.
- **Tests:** subscribe, unsubscribe and watcher routes for a core and a module type (a record the caller cannot open is 404); the first comment subscribes and a later one does not after an unsubscribe; recipient, group-expansion and isolation tests; no duplicate notice for a Requirement; org-owned record; `test_write_ceilings` and `test_scaling_shapes` stay flat; Storybook for the tab; a Playwright specification (comment, receive, unsubscribe, comment again).
- **Done 2026-12-18:** see `docs/decisions.md` ("Phase 2d.2, subscribers on every record") and `docs/modules.md` section 4l29. Added to the plan's wording: `subscriptions` carries the record's `project_id` or `organization_id` (cascade, so access loss and disposal are complete), organisation-owned records are served too (`/orgs/{id}/artefacts/{type}/{id}`, `organizationRecord` on `DetailLayout`, organisation pages of five types), and the header Subscribe action stays on Requirement and Change Request with the "Subscribed" badge removed (**Decided by: User**).

### Phase 2e. Consistency fixes: Decision Types organisation tier

- **Why:** Decision Types are the only vocabulary a project owns alone; the others reach projects as organisation defaults a project can hide and restore (F6).
- **Risk:** a change to released project types; nested-project fallback must not regress.
- **Outcome:** organisation-owned Decision Types through `TypeVocabulary` and its shared routes; hide and restore in a project (`ProjectTypeVocabularyPanel`); bundles and templates carry them; existing project types stay as project rows; the nested-project decision is recorded.
- **Tests:** vocabulary, suppression and bundle round-trip tests; Storybook; a Playwright specification.
- **Done 2026-12-19:** see `docs/decisions.md` ("Phase 2e, Decision Types organisation tier") and `docs/modules.md` section 4l30. Migration 0232 (unreleased module chain) renames the project table, seeds the organisation list and converts existing rows.

### Phase 2f. Consistency fixes: review dates for the approved-record types

- **Why:** only four record types can be given a review date (F7); a Decision, Strategy, Future State, Guiding Principle or Workflow that is approved is never reviewed again.
- **Risk:** a per-type sweep or reminder; a new column on released tables.
- **Outcome:** a review date and a `ReviewAdapter` for Decision, Strategy, Future State, Guiding Principle and Workflow, reminders by `services.review_engine`, the Review policy tab listing them, the review date in each create and edit form, export, import, bundles, search and reports. The date is a calendar date (a person's own day, `effective_today()`).
- **Tests:** per type: adapter, reminders at the boundary hours, bundle round trip, the policy tab; Storybook and Playwright.
- **Done 2026-12-19:** see `docs/decisions.md` ("Phase 2f, review dates for approved records") and `docs/modules.md` section 4l31. One shared table `record_reviews` (migration 0233) and `ModuleDefinition.review_dates` instead of a column per type; the date is edited from the record header and chosen on the create form.

### Phase 2g. Consistency fixes: Compliance and Traceability reports

- **Why:** neither module registers a `ReportDefinition`, so no saved run, layout, pack or MCP report tool exists for them (F8).
- **Risk:** two report generators to maintain; a move that changes released output.
- **Outcome:** the Compliance project and organisation reports and the Traceability matrices, coverage and exceptions are `ReportDefinition`s with a collector, parameters and starter sections; the existing PDF and CSV outputs keep their content and remain reachable from the same screens; the module MCP guidance and tool reference are regenerated.
- **Tests:** per report: collector tests on seeded data, output parity with the earlier PDF and CSV, `test_report_record_codes.py`; Playwright for each export entry.
- **Done 2026-12-19:** see `docs/decisions.md` ("Phase 2g, Compliance and Traceability reports") and `docs/modules.md` section 4l32. Five definitions (Compliance assessment and roll-up; Traceability matrices, coverage and exceptions) read the same data layer as the downloads, which keep their routes and files; parity is tested against that data layer and the matrix CSV export rather than by comparing PDF bytes.

### Phase 2h. Consistency fixes: route coverage and browser specifications

- **Why:** Traceability, Workflow Capture and Risk have few browser specifications for their screens and nothing lists a screen without one (F15).
- **Risk:** a screen changed with no end-to-end test; a check with a large baseline that is never burned down.
- **Outcome:** `scripts/check_route_specs.py` lists every module route (frontend `routes`, project and organisation) that no specification visits, in the CI `docs` job and `.githooks/pre-commit`; its baseline is written empty by adding the missing specifications for the three modules; any other module's gap found is closed here.
- **Tests:** the check's own test; the new specifications; `check_playwright_shards.py`.
- **Done 2026-12-19:** see `docs/decisions.md` ("Phase 2h, module screen coverage") and `docs/modules.md` section 4l33. The check reads administration and organisation resource sections as well as routes (56 gaps: 7 routes, 49 sections); a `settings-screens.spec.ts` per module and four route specifications close them, and the baseline is empty.

### Phase 2i. Consistency fixes: behaviour parity of editors and record actions

- **Why:** the first pass compared structure and shared components, not behaviour; Workflow Capture autosaves its drawings while the System Architecture editors only had a Save button (F17), and other behaviours a person expects of any editor or record action may differ the same way.
- **Risk:** an open-ended survey; a fix that copies one module's behaviour instead of using a shared mechanism.
- **Outcome:** (a) a parity survey in `docs/consistency-report.md` (every editor and record action, each cell read from the code); (b) your triage (**Decided by: User**): auto-save, one shared conflict notice, a Save key and Copy a diagram are fixed, Auto-save is on by default for the Architecture editors under the one shared `editor-autosave` choice, and the survey is widened to the non-drawing modules; the rest is split into Phases 2j and 2k; (c) fixes: `useDrawingSaving` (over `useEditorAutoSave`, with `AutoSaveStatus` and a browser draft restored on opening, a draft of an older version restored with the conflict notice) for both Architecture editors, `EditorConflictNotice` for the two Architecture pages and the Workflow views, `useSaveShortcut` for the Architecture editors, the Workflow views and the report designer.
- **Tests:** Storybook for the shared pieces and for each editor (automatic save, kept draft, older draft, Save key); a Playwright specification `diagram-autosave.spec.ts`; the existing Architecture specifications updated for the status line and the notice.
- **Done 2026-12-19:** see `docs/decisions.md` ("Phase 2i, editor behaviour parity") and the style guide's "Pattern: editor saving".

### Phase 2j. Consistency fixes: copy a diagram

- **Why:** a Workflow and a report layout or pack can be copied; a block diagram and a state machine diagram cannot, and no other record type can (P4, P8).
- **Risk:** a copy that carries links, comments or approval state it should not; a per-type copy route repeated in every module instead of one mechanism.
- **Outcome:** a design recorded in `docs/decisions.md` of what a copy carries (content, tags and places, never comments, links, approval state or versions), whether one generic mechanism (`ModuleDefinition`) serves every type, and which types follow; then Copy for block and state machine diagrams as a row of the actions menu, the route, the MCP tool and its skill reference, the project bundle needing no change.
- **Tests:** backend route and isolation tests, a copy of a diagram with notes, anchors and boundaries compared with its source, Storybook and Playwright.

### Phase 2k. Consistency fixes: the editors that hold their own unsaved state

- **Why:** the overview dashboard editor, the report pack editor and the record grid each hold unsaved state and warn on a closed tab in their own way (P9).
- **Risk:** a fourth variation of saving beside the shared pieces; moving an editor that has its own reason to differ.
- **Outcome:** each is read against `useEditorAutoSave`, `AutoSaveStatus`, `EditorConflictNotice` and `useSaveShortcut`; where it fits it moves to them (and its call sites with it); where it does not, the reason is recorded in the consistency report.
- **Tests:** Storybook and Playwright for each change.

### Phase 3. Conditions on the record at the other end of a link (items 5, 12)

- **Why:** a rule can say how many links a record needs but not what is at the other end.
- **Risk:** approved work resting on unapproved records; project-owned strategies used where the organisation wants its own.
- **Outcome:** two optional conditions on a link leaf's target (`Target`), evaluated in bulk with the far records already read: `owner_scope` (`any`, `organisation`, `project`) and `approval` (`any`, `approved`, `not_approved`). "Every linked record is approved" is a leaf over the chosen link types with `approval: not_approved` and maximum 0; "only organisation strategy" is a leaf with `owner_scope: project` and maximum 0 beside one with `owner_scope: organisation` and minimum 1. The `approval` condition reads `LifecycleDefinition.state_kinds` (C6): a type with a gated state must map its approved states; a type without is not judged. A baseline or approval that approves a set counts the set's members as approved (C5). A rule also gains `enforce_at` (any of `approval`, `stage_baseline`, `manual_baseline`): the points at which its Required level is checked, defaulting for a rule that exists before the change to every point the baseline policy enables (so nothing changes on upgrade), and for the template "Approved records link only to approved records" to `approval` alone, so a draft can link to drafts and the check applies when the record moves to approved (**Decided by: User**). The rule editor, status view, templates (`templates.ts`), policy file, bundles and the `traceability` MCP tools carry both fields; a rule naming a state or scope unavailable is kept with a problem, as today. Organisation-owned far records are read through the existing owner resolution; the phase first verifies how an organisation-owned record at the end of a link is counted by `rule_evaluation` and fixes any gap.
- **Tests:** evaluation matrix (scope and approval against each type with a gate and one without; the registry test for `state_kinds`); `enforce_at` at each point (a draft links to drafts freely, the move to approved is refused, a baseline ignores the rule when it is not listed); mutual-link deadlock case; set-approval case; statement-count test stays flat (`test_traceability_statement_counts.py`); policy-file round trip; project import; a registry test for `approved_states`.

### Phase 3b. Standard end states: design (items 15, 16)

- **Why:** the same event, a record leaving force, is a different state in each type (`superseded`, `retired`, `archived`, `withdrawn`), so no rule, report or person can treat them alike. You asked for one term with a reason.
- **Risk:** a migration of released data and a change to released values (C10); a state added without the behaviour that makes it worth having; confusion with Archived and Rejected.
- **Outcome:** a design signed off by you and recorded in `docs/decisions.md`: (a) the table of every registered record type, core and modules: its current states, where Withdrawn sits in its path, which old states map to which reason, and each type's rule for who may withdraw and whether it needs approval (today's `retire` and `supersede` rules carry over); (b) the terminal kinds in `state_kinds` (`completed`, `withdrawn`, `cancelled`, `rejected`, C11) with `withdrawn`, reachable only from a state of kind `approved`, and the reasons (D12), with the organisation's own reason names over the kinds (decided: allowed; the design settles their table, hiding and restoring in a project, the nested-project fallback and bundle coverage, per the organisation-defaults and nested-project rules); the effect of the user's rule that only an approved record can be withdrawn on each type, and D13 for the two types that use the word before approval; (c) the shared record `record_outcomes` (type, id, the end kind, the reason or result, note, successor type and id, who, when), its bundle and template handling and its removal when a record is reinstated, with the audit event; (d) the compatibility rule of C10 (b): which legacy values stay accepted on input, for how long, and the list of output changes; (e) the single code path, `services/withdrawal.py`, that every type's transition calls, so a type cannot withdraw without a reason or skip the review of its links (Phase 3d); (f) the shared interface: one **Withdraw** row in the record's actions menu, present only for an approved record, opening one dialog (reason, note, successor picker); the **Archive** row on an approved record performing the same withdrawal with the reason Archived (and **Unarchive** reinstating it where the type allows, with the approval rules that apply); Archive on a record that is not approved unchanged; the label **Withdrawn** with its reason in lists and the lifecycle track as a branch state, and the **Reinstate** and **Restart** moves of C12 (D16), with the reinstate window as a field of the lifecycle policy (default 7 days) in the profile and project editors, policy file and bundles; where a project locks approved records behind a change request, the withdrawal follows that lock; (g) the migration of archived records that are approved (they become Withdrawn with the reason Archived and stay hidden) and how Rejected and the project stage phases stay distinct, with glossary wording; (k) **Action reuse** (D15, decided): the Passed or Failed result is held **per use**, one for each requirement an action serves, so a review can pass for one requirement and fail for another; the design settles where it is stored (a table keyed by action and requirement, not a column on the generic link), what the action's own state becomes (Active and Archived, with Completed derived when every use has a result, or an explicit completion that records the same result on every use unless set individually), what a re-run does to the results, the migration of today's single outcome onto each existing use, and the effect on the Actions MCP tools, record table, bundles, reports and requirement views; the Action has no approval gate, so an overlay on Approved is not used; (j) the comparison of **Withdrawn as a state** against **Withdrawn as an overlay on Approved** for every type: the migration size, the number of readers of `status` that would show an in-force record that is not, the central guard that blocks further moves and edits (`services.lifecycles.check_move` covers moves only), the effect on baselines and approval history, and whether `effective_kind(record)` can make an overlay safe for every reader; the design chooses one and records why; (i) for each type, which terminal kinds it has, the label each takes (default one label per kind, D14), what its old states map to (for example Open Question `resolved` to Completed and `withdrawn` to Cancelled; Risk, Pain Point and Enhancement Request result states per the table), and how the Requirement's overlay completion is read; (h) the effect on Phase 9, which builds the merged Strategy type on the standard state. Two columns come from the consistency review (`docs/consistency-report.md`, F4 and F5, decided in Phase 2): (l) **how an approved record is changed** for every type (Decision locks and supersedes; Strategy, Future State, Guiding Principle, Persona, Stakeholder, Need, Risk and Enhancement Request take a new version in place; Workflow starts a revision; Pain Point and Open Question are edited in place), with the design stating which of these stays and why; (m) **reopening a rejected record** (Architecture, Enhancement Request and traceability exceptions reopen; Decisions and Pain Points do not), settled as one rule.
- **Tests:** none (design); the design lists the tests of Phase 3c, including that a record that is not approved cannot be withdrawn, that Reinstate works inside the window and is refused after it, the window merges to the shortest of the applying policies and a project cannot lengthen a profile's, needs the approval right by default, honours a policy that widens or restricts the roles, follows separation and needs a comment, cannot restore a Superseded record whose successor is in force and restores the same version, that a withdrawn record cannot be edited, that Restart returns it to Draft, that Completed is reached only where a type has a result state and the Requirement reports its overlay through the same helper and that archiving an approved one withdraws it.

### Phase 3c. Standard end states: build and migration (items 15, 16)

- **Why and risk:** as Phase 3b.
- **Outcome:** as designed, for every type in the signed-off table: each `LifecycleDefinition` (path, transitions, labels, `state_kinds`), enum, transition function and entry guard; the stored keys `in_review` (change request, Workflow) and `declined` (Enhancement Request) become `under_review` and `rejected` in the same migration (legacy values accepted on input, F3); one migration per module and core area that maps old states to Withdrawn with the reason (down-migration maps back); `record_outcomes`; `services/withdrawal.py`; the shared Withdraw dialog and the lifecycle track branch state; list filters, badges, record tables (export and import, legacy values accepted), reports, search, notifications, review adapters, health providers and baselines that name an old state; the project and organisation bundles and template classification; the MCP tools, skill and module references; the demo and e2e seeds; the glossary. The registry tests fail a type whose lifecycle has a state that leaves force with no `withdrawn` mapping.
- **Tests:** per type, withdraw with each reason, reinstate where allowed, the entry guard and approval rules unchanged; migration up and down on populated data (counts, reasons, links, versions); a project and an organisation bundle exported before the change import correctly; legacy CSV and filter values accepted; every registry completeness test passes; Storybook for the dialog and badge; archiving an approved record withdraws it with the reason Archived, archiving a draft does not, and withdrawing a record that is not approved is refused; Playwright withdrawing a record of at least four types from different areas.

### Phase 3d. Links to withdrawn records (item 15)

- **Why:** a record that is withdrawn is no longer in force, yet records that depend on it keep their links, so a requirement can silently rest on a strategy that was replaced.
- **Risk:** a mark that is ignored; a mechanism that floods owners with reviews; a refusal that blocks work without notice.
- **Outcome:** a nullable review mark on the link itself (reason, the state entered, when), not the carried-over `note`, with its migration; detection in `services/withdrawal.py` (so every type is covered by the one path); an archived far record of any state is treated like a withdrawn one, and rule evaluation no longer skips it silently; a Traceability profile contributor `withdrawn_links`, per source type and link types, choosing any of **review required** (the owner or reviewers are told through the review engine and `notify`, and a baseline or approval check, `traceability:links_reviewed`, refuses while a link is marked), **not valid** (a marked link is not counted by rules and the status view shows the record as incomplete) and **notify only**; with no profile setting, the default is a visible mark and no refusal; a person clears a mark by confirming the link (the existing Confirm link route), replacing it (offering the successor of a Superseded record) or removing it, each audited; a reinstated far record clears its marks; a far record the viewer cannot open shows the mark without being named; the Links panel and record header show a marked link and its actions; the health measure; export, import and bundles; the Traceability MCP tools, guidance and generated reference.
- **Tests:** withdrawing a record marks its dependants once, not on every read; each policy choice (review required refuses approval and baseline, not valid changes rule status, notify only changes nothing else); clearing by confirm, replace and remove; reinstate clears; an unviewable record is not named; bundle and template round trips; the statement-count test stays flat with many links to one withdrawn record; migration on populated data; Playwright and Storybook for the panel and the editor.

### Phase 4. Required modules and registered configuration checks (items 1, 9)

- **Why:** a check from a module that is off is skipped, so "Compliance must be used" cannot be enforced by a check alone; and no module offers the checks the user asked for.
- **Risk:** a profile that appears to enforce something it silently skips; a per-module edit of the traceability code.
- **Outcome:** (a) a generic registry seam, `ModuleDefinition.module_demands` (a policy source names modules and parts that must be on in a project; the registry merges demands from every module into the hold it already applies), so the Traceability profile contributor `required_modules` keeps another module on, shows the source on the module switches (as `hold` does) and warns before an organisation switches a module off. (b) A generic **project-configuration check registry** (D9), `ModuleDefinition.configuration_checks` (`ConfigurationCheck`: key, formal name, `check(db, project)` returning failures, optional sub-component), separate from `BaselineCheckProvider` and `HealthProvider`, which stay record-shaped and are not extended. A profile owns rows that enable a check and set its level (a Traceability `ProfileContributor`, so counts, bundles and policy files follow); a check is evaluated in governance health, as a refusal before a baseline when its level is Required, and as a warning when a module switch would break it. One file each in the owning module: `compliance:standard_assigned` (a project has at least one standard assigned, optionally a named one) and `workflow_capture:diagram_present` (every workflow has at least one diagram). The phase starts by designing the registry's shape and records it in `docs/decisions.md`, including whether a project's own rows (not only a profile's) are allowed and the nested-project fallback decision for them. (c) A check of a module that is off but required reports "module not enabled" and is never skipped silently.
- **Tests:** a profile with `required_modules` holds Compliance on at creation and after a project switch attempt; the check fails, passes and reports on a project with and without a standard; skipped-silently regression; bundle and policy-file round trip of the new rows; a module-boundary test that core imports no module.

### Phase 4b. Governance profiles force and set project configuration (item 17)

- **Why:** a profile that can only report a mismatch leaves the correction to each project; the aim is that an organisation states how projects are configured and a profile applies it.
- **Risk:** a profile that overwrites a project's choice without a trace; two sources that disagree; a setting that bypasses an approval gate or holds a secret; a locked screen with no stated reason.
- **Outcome:** the Phase 4 registry gains, per entry, an optional **apply** (the profile's value is written to the project, audited, with its source shown) and **lock** (the editing screen shows the value as set by the profile, with the reason, as module holds do), beside the check. Each entry declares a merge rule (required set, stricter value, first source wins) so no source relaxes another; an Enforced profile adds and never removes (as for policy files); applying needs the right to change the setting on the project, and a setting that must not be set from a profile (a secret, an approval gate) is marked check only with its reason. The phase opens with a design recorded in `docs/decisions.md` and signed off by the user, covering the first settings registered (candidates: module state through `module_demands`, default scoring model, workflow types, terminology) and the nested-project rule for a child project. Bundles, policy files and the Traceability MCP tools carry the new rows.
- **Tests:** apply writes the value once, audited, and a second apply changes nothing; lock refuses the project's edit through the API and shows the reason; merge rules per entry; an Enforced profile cannot remove a requirement; a check-only entry refuses apply; authorisation (a caller without the setting's right cannot apply by attaching a profile); bundle and policy-file round trip; Storybook and Playwright for the locked state.

### Phase 5. Refuse a rule-breaking link when it is made (item 12)

- **Why:** the user's intent is that a requirement cannot use a project strategy, not that it is flagged later.
- **Risk:** a write path that blocks work without a stated reason, and a second source of truth for the rule.
- **Outcome:** a `GovernanceSeam.LINK` answer consulted by `services/link_authoring.create_link_for_artefact` (the one write path, so the Links panel, import, MCP and Make independent all follow). It refuses a link only when a Required rule with a maximum applies to the source record, would be exceeded by the new link and has the per-rule option on (on for a new rule, off for each rule that exists before the change, so no link that is valid today is refused after an upgrade; the editor shows the option beside the level); the message names the rule, never another record. An exception covering the rule lifts the refusal. Audit event as for any refused change.
- **Tests:** refusal through the panel, API, import and MCP; exception lifts it; option off allows it; an existing rule keeps the option off after the migration; the cost of a link write stays within its write ceiling (`test_write_ceilings.py`).

### Phase 6. Project creation: optional modules step (item 2)

- **Why:** modules are switched on after the project exists, so a project starts with defaults that may be wrong for it, and the first screen a project manager sees may offer modules the project will not use.
- **Risk:** a client-side-only choice that the server does not validate, and a choice that bypasses an organisation's floor or an Enforced profile's hold.
- **Outcome:** the New project dialog becomes two steps (`StepIndicator`): Details, then **Modules** (skippable, "Create with defaults"). The second step uses the shared `ModuleSettingsList`, starts from the chosen template's module state, else the organisation's defaults, and shows locked rows with the reason (organisation does not allow it; held on by a profile; required by another module, `blocked_by`). `ProjectCreate` gains `modules` (module key to on or off, plus parts); the server applies them after any template copy through `services/module_switches.py`, in the create transaction, with the same rules and audit as the administration screen. The creator needs the right to switch modules; without it the step is absent.
- **Tests:** creation with and without choices, with a template, under a hold and under an organisation floor; a refused switch rolls the create back; Playwright of the two-step dialog; Storybook for the step and its locked rows; project bundle unaffected (the choice is the project's existing module state).

### Phase 7. Page groups (items 10, 11)

- **Why:** the module registers five rail entries for related records, and Decisions and Open Questions are one working area in two modules.
- **Risk:** a cross-module import, or a mixed list that reads every record type (a new query shape that grows with the project).
- **Outcome:** a generic `group` (key, label, order) on a module's navigation entries, on the backend manifest and `TierAModuleDefinition`. The rail draws one entry per group, linking to the first member whose module and part are on; the pages of a group share a tab strip (the style guide's `Tabs`), so a group with one member in effect looks as before. Groups: **Decisions** (Decisions, Open Questions) and **Strategy** (Strategy, Future States, Guiding Principles; Future States becomes a filter of Strategy if Phase 9 is built). Routes, detail pages, codes and links are unchanged. An **All** tab is built from the record summary provider only if it adds no new per-type query (D6).
- **Tests:** rail entries with each module and part on and off; deep links and back links (`RecordHeader back`); Storybook; Playwright; list position kept per tab.

### Phase 8. Future State into Strategy: design (item 13)

The design assumes the standard Withdrawn state of Phase 3c: the merged type has no `superseded` or `retired` state of its own.

- **Why:** C2: a released type, several mechanisms and a decision of the user are affected.
- **Risk:** data loss on migration, broken citations of `FST-nnn`, links and reports that name `future_state`.
- **Outcome:** a signed-off design in `docs/decisions.md` that answers: the union of fields and which are optional; the kind vocabulary (a Strategy type with organisation and project tiers, hiding and restoring as for every vocabulary) and its default rows; code handling (existing `FST-nnn` rows keep their code as a stored code with the counter moved past them, or are renumbered with the old code kept as an alias, as requirements do); how links, tags, placements, comments, files, versions, review dates and baselines move; bundle and template compatibility for files exported before the change; the MCP tool consolidation (75 tools in the module); and the one migration that does it. Released data is migrated, never abandoned.
- **Tests:** none (design); the design lists the tests of Phase 9.

### Phase 9. Future State into Strategy: build and migration

- **Why and risk:** as Phase 8.
- **Outcome:** as designed, after Phase 3c so Future State rows are migrated once, directly to the final shape. One migration creates the final shape and moves rows, versions, comments, files, links, placements and tags; `future_state` is removed from the registered types, search, record tables, scaling probes, perf generators, summaries, reports, MCP tools (skill and module reference regenerated), the e2e and demo seeds, the docs and the glossary.
- **Tests:** migration up and down on a populated database (counts, codes, links, versions); round trip of a project and an organisation bundle exported before the change; every registry completeness test (`test_search`, record tables, probes, generators, long text, bundles) passes with the type gone; Playwright of creating and linking a Strategy of the former kind.

### Phase 10. Service user tokens are findable (item 8)

- **Why:** the feature exists and cannot be found; an administrator looking for it opens Preferences or the Users list, and neither points to it.
- **Risk:** teams create a token under a named person's account because the correct route is hidden.
- **Outcome:** one term, **service user**, in every visible string (and "service account" as a search and help alias); a **Service users** filter or tab on the organisation's People view with an **Issue token** row action in the row's actions menu; after **New service user** is saved, the dialog opens on its token section with the prompt to issue one; the Tokens section of Preferences gains a line, for an organisation administrator, that tokens for a service user are issued from People; the documentation page leads with the path. No new endpoint.
- **Tests:** Storybook for the list action and the post-create state; Playwright creating a service user and issuing and revoking a token from the first screen found by the visible path; wording check (`check_status_wording.py`).

### Phase 11. MCP tool budget (item 14)

- **Why:** a client that caps tools shows an error or silently drops tools, and a large tool list costs tokens in every session and lowers the accuracy of tool choice. About 300 of the 426 module tools are the same six verbs repeated for each record type.
- **Risk:** an AI client does worse with a generic `create_record` than with a typed tool whose schema names every field; a generic tool becomes a way around a per-route permission or the AI-approval gate.
- **Outcome:** (a) **Measure** per toolset: tool count and the size of its definitions in tokens, recorded in `docs/mcp-server.md`. (b) **Generic record tools** in core, `list_record_types`, `describe_record_type` (fields, required fields, states and moves, as JSON Schema), `list_records`, `get_record`, `create_record`, `update_record` (omitted fields keep their value), `transition_record`, `archive_record` and `unarchive_record`, comments and files, each taking `record_type`. (c) **Registration**: `ModuleDefinition.mcp_record_types[type]` (a registry field, never an edit of `mcp-server/`) names the routes of the type's own router and derives the schemas from its Pydantic create and update models, so a new type is reachable with no tool code. Each generic call is proxied to the type's own route, so the caller's role, locks, approval separation and the AI-approval gate with its "via MCP" mark apply unchanged; `transition_record` into an approval state follows the same gate as `approve_*` today. (d) **Retirement**: once Phase 14 shows the generic tools match them, the typed list, get, create, update, archive and state tools of module types are removed from the manifest; tools with their own meaning (reports, matrices, coverage, rule evaluation, imports, scoring, graphs) stay typed. Core tools are treated the same where a type is generic (requirements stay typed because their workflow tools are specific). (e) **Presets**: named toolset presets (for example `requirements`, `governance`, `compliance`), each under a documented cap, a clear error naming the cap when a selection exceeds a client's declared cap, and the VS Code and Copilot setup pages given a preset in their example. Core tools update `mcp-server/skill/reqtrack-mcp/SKILL.md` and the generated reference; module tools update `mcp_guidance.md` and `generate_mcp_module_tools_reference.py`.
- **Tests:** counts per toolset and preset (a test fails when a preset exceeds its cap); for every registered type with an MCP record type, a generated test that lists, reads, creates, updates and transitions through the generic tools and checks the same result as the typed route; a negative test that a caller without the route's right is refused and that an approval needs the AI-approval opt-in; the skill and reference tests (`mcp-server/tests/test_skill.py`, `backend/tests/test_mcp_skill_reference.py`).

### Phase 12. Forms: conformance harness and sweep (item 7)

- **Why:** the style guide has many form rules; scripts verify the ones visible in source, and the rest were checked by hand once.
- **Risk:** a form that passes every script and still has Save below the fold, a create form that omits a field its edit form has, an unlabelled control or a field that changes width with its text.
- **Outcome:** a Storybook interaction harness that opens every create and edit form story and asserts the rules readable at runtime: header actions present and reachable with a long form, no second Save, required markers equal to the API's required fields (`requiredCaptions`), every non-obvious field has help, create and edit expose the same field groups, `QuickLinkField` and `TagField` on create forms of linkable and taggable types (or a recorded reason), Save and activate absent on gated types, controls named, long text stable (`expectStressStable`). Every failing form is fixed in the phase; forms added in Phases 3 to 10 are in scope. A form that deliberately differs states why in `docs/decisions.md`.
- **Tests:** the harness is the test; it fails on a new form that lacks a story.

### Phase 13. Button outlines and chevrons (item 3)

- **Why:** the application header and some controls carry an outline or a chevron that does not help a person find or use them.
- **Risk:** changing appearance by taste, with no rule, so the next page reverts it.
- **Outcome:** an audit of every button and menu trigger by region (header, navigation, page title row, list toolbar, row actions, dialogs, forms) from the running application with screenshots, then D8 written into the style guide as "Pattern: button chrome" and applied through the shared components (`.btn` variants, `MenuButton`, `ActionMenu`, `SplitButtonTrigger`, `EntitySwitcher`, `ResourceMenu`, tree and disclosure rows), never per page. `scripts/check_button_chrome.py` fails a hand-written outline override in the header and a chevron on an actions menu trigger. Before and after screenshots are presented at [R].
- **Tests:** the check; Storybook stories for each variant including the existing button-size check (`buttonHeightViolations`); Playwright for the header on narrow and wide screens, light and dark themes.

### Phase 14. MCP verification with a fresh AI session

- **Why:** tool tests pass while a client rejects a tool or an AI cannot work out how to call it (project rule).
- **Risk:** the generic tools or the new rule fields work in tests and fail in use.
- **Outcome:** a fresh AI session with no repository context, given plain-language tasks against locally seeded data and a temporary token (revoked afterwards): create and read a rule with a far-end condition and an `enforce_at` choice, read a project's required modules and checks, find and clear a marked link to an ended record, and complete the same record tasks (find, read, create, edit, move through states, link, comment) once with the typed tools and once with the generic ones, for at least four record types from different modules, comparing success and tool calls. Every failure is fixed and the run repeated; the result per tool (tool, task, result) is recorded in `docs/decisions.md`. The typed tools are removed (Phase 11 (d)) only if the generic ones match them, and the removal is made in this phase.

### Phase 15. [R] Review

- **Why:** the user asked to review all changes together, not phase by phase.
- **Outcome:** a single review pack: a list of changes by review item with screenshots (project creation, merged pages, service users, header and chevrons, the Withdraw dialog and a marked link), the module consistency report with what Phase 2b changed and what was accepted, the rule editor with the new conditions, the MCP tool counts before and after, and the migration result on a copy of demo data. The user's findings are recorded in this plan as new phases or fixes before Phase 16 starts. The phase closes when the user says so.

### Phase 16. Documentation website, README, architecture, decisions log, SOC 2 check

- **Why:** documentation describes the behaviour after [R], so it is written once.
- **Outcome:** `docs/website/` pages updated: creating a project (modules step), governance (far-end conditions, required modules and checks, refusing at link time), Decisions and Strategy page groups, service users and tokens, MCP generic record tools and presets (with the VS Code example), the glossary terms (Withdrawn with its reasons, and how it differs from Archived and Rejected), button chrome in the style guide; screenshots refreshed without the demonstration banner. `README.md`, `docs/solution-architecture.md`, `docs/modules.md` (the new seams), `docs/mcp-server.md` and `docs/ux-style-guide.md` updated; `docs/decisions.md` entries tagged; the SOC 2 policies and control matrix checked for the areas touched (access control, change management) with the Known Gaps sections updated if a gap closes. The System Architecture module gains its Known limitations and MCP pages (F14 of the consistency report); the consistency report is re-generated and ends the plan as an accurate description, with every remaining difference listed with its reason. The two performance pages are reviewed if a list, search or export path changed. `python scripts/check_doc_links.py` passes; every Mermaid diagram is parsed with `scripts/mermaid_parse.mjs`.

### Phase 17. Security review

- **Why and outcome:** per `CLAUDE.md`: open Dependabot and code-scanning alerts, dependency and image scans (`pip-audit`, `npm audit`, Bandit, Semgrep, Gitleaks); dependencies upgraded, never pinned back; and an identify, verify, remediate review of every area touched: authorisation of the new link and module-switch paths (tenant isolation of organisation-owned records at the end of a link, the module step honouring floors and holds), the generic MCP record tools (no bypass of per-route authorisation or the AI-approval gate), the service user token flow, and the migration of Future State data. Outcome recorded in `docs/decisions.md`.

### Phase 18. Local CI review

- **Why and outcome:** every job in `.github/workflows/` run locally against this branch (with `act` where it works, otherwise the same commands), each failure fixed in the phase, flakes root-caused; backend `pytest` one invocation at a time. Skipped jobs (Dependabot, registry pushes, `docker-publish`) listed with reasons in the close-out note.

## 6. Standing checklist per phase

- Requirements carry reasoning (why, risk, outcome); formal wording in every visible string; present-tense code comments with no plan or phase reference (`scripts/check_comment_style.py`, `check_doc_links.py`).
- Tests: backend test for every backend change; Storybook and Playwright for every UI change; tests independent of order and repeatable; every multi-row query ordered.
- Core files import no module symbol; a core change for a module is a generic extension point (registry fields, not special cases). New project-scoped tables decide nested-project fallback and bundle coverage.
- New record types or fields: code, search, record tables, tags, placements, bundles (round trip), scaling probe, perf generator, demo and e2e seeds.
- Traceability, approval, link or module-switch changes: consult the SOC 2 policies and record the identify, verify, remediate outcome in `docs/decisions.md`.
- Time handling: say which of the three shapes a new time field is (past instant, scheduled wall-clock time with zone, calendar date).
- `python scripts/check_mypy.py` at zero findings; no lint rule edited to hide a warning; a flaky test is root-caused in the same change.
- The user commits; this plan's work is handed back ready to commit.

## 7. Risks

| Risk | Mitigation |
| --- | --- |
| Module 16 lands after this plan starts (C1) | D1; Phases 1, 2, 4, 11 and 16 are the ones to repeat |
| Future State migration damages released data | Phase 8 design sign-off, migration tested on populated data, bundle compatibility test |
| Far-end conditions increase evaluation cost | Bulk read of far records, statement-count test |
| Generic tools lower AI accuracy | `describe_record_type`, typed tools kept until a fresh AI session matches them (Phase 14) |
| Module ownership moves break shard discovery or CI | `check_playwright_shards.py`, full local CI (Phase 18) |
| The triage in Phase 2 produces more fixes than expected | Lettered phases, the Status total updated at triage, findings already covered elsewhere assigned there |
| Withdrawn changes released values that clients rely on (C10) | Legacy values accepted on input, output changes listed in `docs/decisions.md`, bundle and CSV compatibility tests, the MCP skill and references regenerated |
| Scope growth from [R] findings | Findings become dated phases in this plan; the Status table counts them |

When the table reads 32 / 32: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py` (see `CLAUDE.md`, "Plan Lifecycle").
