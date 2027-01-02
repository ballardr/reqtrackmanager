# Module 20 — Gap analysis — Plan

**Status:** planned 2026-12-29, nothing is built. **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`.

**Source:** user request 2026-12-29 (**Decided by: User**), from gap analyses the User's team carried out. They found two different analyses: what stops the current platform being usable (from Pain Points, placed on two axes, toil and Cost of Delay), and how far the project is from where it wants to be (from requirements and strategy). An AI drafted the analysis and asked people questions, whose answers were the judgements.

It is its own module because it is commercial in nature and many users of the product will not need it (**Decided by: User**). Hard-depends on Module 0 and on the shared assessment parts built by [Options comparison (MCA)](options-comparison-mca-plan.md) (its section 3.7, Phases 1, 2, 5 and 6, role linking included), except Phase 1 below, which needs neither. Soft dependencies through generic links: Context & Strategy, Stakeholders & Personas, Product Feedback, Decisions.

## Status / Resume Here

0 / 16 phases complete. Phase 0 is next.

| # | Phase | Status |
|---|-------|--------|
| 0 | Sign-off: confirm the Agent decisions listed in section 5 | [ ] |
| 1 | Toil criterion and priority map for Pain Points and Enhancement Requests | [ ] |
| 2 | Skeleton and data model: registration, entitlement, roles with linking, tables, migration | [ ] |
| 3 | Gap analysis record API: lifecycle, codes, types with templates, links, search, record table, copy, audit | [ ] |
| 4 | Items, measures, current and target levels, importance and priority API | [ ] |
| 5 | Rounds: repeating an analysis and showing movement | [ ] |
| 6 | Judging: pairwise, AI-assisted and independent, on the shared parts | [ ] |
| 7 | Conclusion, approval, closing work, companion analyses, hand-over to an options comparison | [ ] |
| 8 | Frontend: list, record page, forms, types and settings | [ ] |
| 9 | Frontend: priority map, gap list, judging, rounds | [ ] |
| 10 | Project and organisation bundles, reports, notifications | [ ] |
| 11 | MCP tools and agent skill | [ ] |
| 12 | Seeds, performance and docs website | [ ] |
| 13 | MCP verification with a fresh AI session | [ ] |
| 14 | Security review | [ ] |
| 15 | Local CI test review, run before the pull request | [ ] |

Phase 1 gives Pain Points toil and the map without this module, and can be released first.

## 1. What it is

| | Usability gap | Strategic gap |
|---|---|---|
| Question | What stops the current platform being usable? | How far are we from where the project wants to be? |
| Usual items | Pain Points, Findings | Requirements, Strategies (Future states included), Enhancement Requests |
| Basis | Two measures: **Toil** and **Cost of Delay** | **Current** and **target** level, with importance |
| Main view | Priority map | Gap list, highest priority first |

```mermaid
flowchart TD
    PP["Pain Points, Findings"] -.-> U["Usability gap<br/>GAP-nnn"]
    RQ["Requirements, Strategies, ..."] -.-> T["Strategic gap<br/>GAP-nnn"]
    U <-- "companion" --> T
    U --> MAP["Priority map<br/>Toil × Cost of Delay"]
    T --> LIST["Gap list<br/>(target − current) × importance"]
    MAP --> CLOSE["Closing work:<br/>Requirement, Decision, Action, Risk"]
    LIST --> CLOSE
    MAP -- "gaps become criteria" --> OPT["Options comparison<br/>which solution closes the most?"]
    LIST -- "gaps become criteria" --> OPT
```

| Neighbour | Boundary |
|-----------|----------|
| Options comparison (MCA) | Chooses between options, normally once. A gap analysis weighs shortfalls and can be repeated |
| Traceability coverage and exceptions, compliance and risk reports | Computed; list what is missing and judge nothing. A record they name can be an item here |
| Investigation ([Module 19](module-19-investigations-plan.md)) | Finds out why a gap exists; connected by links |

## 2. Challenges to the request (read first)

- **One combined number would hide the point.** High toil with a low Cost of Delay calls for a different response from the reverse, so two measures are never combined into one score by default. **Decided by: User** (two axes).
- **Pairwise comparison does not find gaps;** it orders the ones people have named. **Decided by: Agent.**
- **A priority is a guide.** A small gap in something mandatory can matter more than a large one elsewhere, so mandatory items are listed first. **Decided by: Agent.**
- **An AI draft can be read as the team's judgement.** The marking and confirmation of [the MCA plan](options-comparison-mca-plan.md) section 3.5 applies unchanged. **Decided by: Agent.**
- **The team's own analysis is confidential,** so the definition of toil, the quadrant names and the question wording are the Agent's and are to be tried by the User on invented data in Phase 9. **Decided by: Agent.**

## 3. Design

### 3.1 The record

- `unique_code` `GAP-001`; title, question (Markdown), owner (user or group), due date (calendar date), type, conclusion, and the core mechanisms (tags, places, links, comments, attachments).
- **Types** are an organisation vocabulary with templates (basis, measures and their criteria, scale, axis choice, dividing lines, quadrant names; never items or levels). Usability gap and Strategic gap are seeded, and neither restricts what may be entered. Hide and restore, and nearest-ancestor fallback with root-only seeding. The template can be one extra column of the type list, as for comparison types (`docs/decisions.md`, "Options comparison: type templates"). **Decided by: Agent.**
- **Lifecycle:** `draft`, `in_progress`, `concluded`, optionally `approved`, or `abandoned`, with reopening for a reason.
- **Approval is available and not compulsory** (**Decided by: User**), under the rules of [the MCA plan](options-comparison-mca-plan.md) section 3.1: an optional state that a project may turn off and an organisation may require; the shared approver and separation checks; refused while scores are sealed; incomplete, stale or unconfirmed values listed to the approver; may be returned with a reason. Approval means the analysis is accepted as a sound account of the gaps. It commits to no work and changes no linked record.
- **Versions.** Concluding stores a numbered version, kept with its approval when the analysis is reopened. A round is approved on its own, and approving a later round leaves the earlier approval in place. No Save and activate, because the type has an approval step. **Decided by: Agent.**

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> in_progress: started
    in_progress --> concluded: concluded
    concluded --> approved: approver accepts (optional state)
    concluded --> in_progress: returned or reopened
    approved --> in_progress: reopened with a reason
    approved --> next: next round started
    concluded --> next: next round started
    state "in_progress (next round)" as next
    draft --> abandoned
    in_progress --> abandoned
```

### 3.2 Items, measures and levels

- **Items** are free text or any record, added in bulk from the picker inside the analysis (`RecordPickerDialog`; lists of other records offer no such action, **Decided by: User**), and follow the option rules of [the MCA plan](options-comparison-mca-plan.md) section 3.2: linked back, marked when the record changes, and nothing written back. Only a record's code and title are copied, because a Finding's text can quote participants.
- **Measures.** A measure is one criterion or a weighted group with its own total. Cost of Delay is the group value, time criticality and risk reduction, as in Pain Point scoring; Toil is one criterion. The shared criterion columns of `models/assessment.py` also carry a type and a mandatory setting; a measure is always a weighted Scale criterion that is not mandatory, on the analysis's own scale.
- Each measure is scored on the scale or by pairwise comparison of the items. A Pain Point already scored on the same criteria offers its scores as the starting values.
- **Toil is a judgement** (**Decided by: User**): the repeated manual effort a problem causes, considering the time lost each occurrence, how often and how many people. A measured figure goes in the rationale.
- **Current and target.** Each level has a rationale and its own record references (evidence for the current level, source of the target). Gap = target − current, never below zero; an item at or above target is "Met". Priority = gap × importance, with importance set directly, by ranking or by pairwise comparison.
- **Mandatory items** come first whatever their priority.
- **Size:** the configurable server ceiling of the MCA plan, 1,500 items by default.

### 3.3 Priority map

Two measures as axes, items as points with their codes, dividing lines that can be moved and quadrants that can be named (defaults: "Address first", "Reduce effort", "Plan ahead", "Monitor"). A table with the same content is always available. The strategic kind can be shown on it as gap size against importance. The `PriorityMap` component is core, because the Pain Point and Enhancement Request pages use it too.

### 3.4 Rounds

```mermaid
flowchart LR
    R1["Round 1<br/>concluded, kept"] -- "Start next round" --> R2["Round 2<br/>concluded, kept"]
    R2 --> R3["Round 3<br/>in progress"]
```

A gap analysis can be repeated to see whether gaps are closing. A new round starts from the last concluded or approved one's items, measures and importance; levels and scores start empty with the earlier value beside them. Earlier rounds are read-only. The list and the map show movement, with new, closed and removed items named. A change of measures or scale between rounds is stated, since results are then not comparable. One analysis with one round is the ordinary case. **Decided by: Agent, to confirm.**

### 3.5 Closing work, companions and hand-over

- **Closing work.** Each item can link or create the Requirement, Decision, Action or Risk that will close it; items with none show "No closing work".
- **Companions.** A usability and a strategic gap analysis can be linked as companions. Their combined view shows both side by side and lists items connected through links (a Pain Point and the Requirement that addresses it), so work that closes both is visible.
- **To an options comparison.** "Compare solutions for these gaps" hands chosen items over as criteria (label, weight, record reference) through a generic hand-over extension point, shown only when options comparisons are enabled. For two measures the person picks which one gives the weights.
- **Independent scoring and AI-assisted judging** come from the shared core parts, with the same rules.

All rules in section 3 are **Decided by: Agent** unless marked.

### 3.6 Cross-cutting obligations (all through `ModuleDefinition`)

Code, summary, search provider and comments, record table with `count` (import creates drafts only), copy (items, measures and importance; never levels, scores or the conclusion), placements, tags, lifecycle through `check_move`, health provider, baseline snapshot, due-date reminders through a `ReviewAdapter` or a stated reason, bundles at both levels with keys classified for project templates, long text declared, scaling probe with `WriteCeilings`, perf generator, MCP tools with guidance. Users and groups on parity.

### 3.7 Roles and linking

Its own permissions, which other roles can also carry (**Decided by: User**; names and mapping **Decided by: Agent, to confirm**).

| Role | May | Also held through, when linked |
|---|---|---|
| `gap_contributor` | Add items, levels and scores where asked | — |
| `gap_lead` | Create, edit, conclude, abandon, reopen, start a round | `comparison_lead` |
| `gap_approver` | Approve or return a concluded analysis | `comparison_approver` |
| `gap_admin` | Manage types and templates | — |

- **Linking.** The setting "Options comparison roles also apply to gap analyses" works as the one in the MCA plan: set by the organisation with a project override, on by default, shown on the member lists as "Through options comparison roles", and in one direction only. It links to the comparison roles because the same people usually run both.
- **One step only.** A person who holds a comparison role *through* a Decision role does not gain a gap role from it; otherwise a Decision approver would gain rights two modules away that nobody chose.
- **No import between modules.** The gap analysis module names the role by its key through the generic role-linking extension point that the MCA plan builds. With Decisions or options comparisons off, only the gap roles count.
- **Owner.** The owner, user or group, may edit, conclude and reopen. Ownership gives no right to approve.

## 4. Phase specs

### Phase 0 — Sign-off
- **Why:** several rules are the Agent's. **Risk:** rework after the tables exist. **Outcome:** section 5 confirmed or changed. **Tests:** none.

### Phase 1 — Toil and the priority map (Pain Points and Enhancement Requests)
- **Why:** the User's team ranked Pain Points this way, and the product cannot show it: Toil does not exist, and the present matrix chart plots two single criteria, so Cost of Delay cannot be an axis. **Risk:** existing scores changing; overlapping points; a chart unusable without colour or a pointer. **Outcome:** a Toil criterion in the Pain Point scheme (existing models unchanged) and a core `PriorityMap` that plots any two criteria or models, on both record types' pages.
- **Tests:** Toil added to an existing organisation changes no score; Cost of Delay on the map equals the model's result; unscored items listed, not drawn; stories with 1, 30 and 300 points, coincident points and long labels; Playwright by keyboard.

### Phase 2 — Skeleton and data model
- **Why:** everything else needs the tables. **Risk:** core edits per module. **Outcome:** registration, entitlement, roles, tables from the core assessment mixins (analyses, rounds, versions, items, measures, criteria, scores, judgements, evaluators, references, types with templates), one migration numbered at build time.
- **Tests:** registry and boundary tests; migration up and down; roles with linking on, off and overridden by a project; a role held through a Decision role gives nothing here; a gap role gives nothing on comparisons.

### Phase 3 — Record API
- **Why:** the record must exist before its parts. **Risk:** drift from how other records behave. **Outcome:** create, edit with version lock, lifecycle, types, list, search, record table, copy, audit.
- **Tests:** transition matrix with the approved state on, off and required; permission matrix with user and group owners; cross-project isolation; type fallback, hide and restore; due-date boundary hours; scaling probe flat.

### Phase 4 — Items, measures, levels and priority
- **Why:** the content of the analysis. **Risk:** a combined number replacing two axes; per-item queries. **Outcome:** endpoints for items, measures, levels, importance and priority over the core assessment service.
- **Tests:** a worked example of each kind; grouped measure equal to Pain Point Cost of Delay for the same scores; at or above target is Met; mandatory first; missing level is incomplete, never zero; starting from existing scores leaves them unchanged; same statement count at two sizes, and at 1,500 items.

### Phase 5 — Rounds
- **Why:** the value of a gap analysis is seeing the gap close. **Risk:** earlier results changed; incomparable rounds compared. **Outcome:** start a round, keep the earlier ones, movement per item.
- **Tests:** earlier round immutable; movement for changed, new, closed and removed items; changed scale stated; a record deleted between rounds.

### Phase 6 — Judging
- **Why:** pairwise and AI-assisted judging is how the User's team works. **Risk:** behaviour differing from options comparisons. **Outcome:** the shared parts applied to items and importance.
- **Tests:** one measure pairwise and the other on the scale; the shared sealed-score, basis and confirmation tests run against this module.

### Phase 7 — Conclusion, approval, closing work and hand-over
- **Why:** an analysis that leads to no work is wasted, and one issued as a report may need approval. **Risk:** hand-over coupling two modules; an approval bypassed; an approved result changed afterwards. **Outcome:** conclude with warnings, approve and return, numbered versions, closing work, companions, the generic hand-over with options comparisons as its first receiver.
- **Tests:** approval refused without the right, for the creator where separation applies, while scores are sealed, and over MCP without the AI approval settings; the approved version unchanged after reopening and after the next round; approving changes no linked record; warnings never block; criteria created with the right weights; nothing offered when options comparisons are off; connected items found across companions; no import between the two modules.

### Phase 8 — Frontend: record
- **Why:** reachable and readable. **Risk:** drift from the list and form patterns. **Outcome:** list, record page, forms with `QuickLinkField` and `TagField`, type administration with templates, settings with the linking switch, the conclude, approve and return dialogs, help text. Follows the `frontend-ui` skill.
- **Tests:** Storybook for each component; Playwright for create from each type, start, conclude, approve by a second person, return, and reopen with the earlier version still readable.

### Phase 9 — Frontend: map, gap list and judging
- **Why:** the map is what people discuss together. **Risk:** proposals confirmed unread. **Outcome:** the map on the record, the gap list, one-question judging with progress and stop, proposals with rationale and sources, rounds, companions. The User tries it on invented data and the toil definition, quadrant names and question wording are adjusted.
- **Tests:** Playwright for a usability gap judged in pairs on Toil and scored on Cost of Delay, a strategic gap with a mandatory item, confirming proposals, a second round showing movement, and starting an options comparison from gaps.

### Phase 10 — Bundles, reports, notifications
- **Why:** the analysis must survive a move and be presentable outside the product. **Risk:** rounds or references lost. **Outcome:** everything stored travels at both levels, sealed scores excepted, and an import never carries an approval past the gate; report **Gap analysis** (map as figure and table or gap list, judgements with basis, unconfirmed proposals, closing work, movement between rounds, approval or "Not approved") and **Gap register**; notifications for due, overdue, evaluator, approval requested, approved, returned and needs reassessment.
- **Tests:** round trip with three rounds; one test per report.

### Phase 11 — MCP tools and skill
- **Why:** the AI-led method runs through these tools. **Risk:** an assistant revealing its proposal while asking. **Outcome:** list, get, create, propose items and levels, next question, record an answer, read the map or gap list, rounds, conclude, approve and return; guidance step by step; both reference generators run. **Tests:** `test_mcp_skill_reference.py` passes unchanged.

### Phase 12 — Seeds, performance and docs
- **Why:** the module must be demonstrable and measured. **Risk:** a slow large analysis found by a user. **Outcome:** demo and e2e seeds (companion analyses, two rounds with the first approved, some values still proposed by AI), perf generator and budget, docs website pages with Mermaid diagrams, README, `docs/modules.md`, `docs/solution-architecture.md`, glossary (Toil included).
- **Tests:** seed scripts run; `test_perf_dataset.py`; docs build and link check.

### Phase 13 — MCP verification with a fresh AI session
- **Why:** tool tests can pass while a client cannot work out how to call a tool. **Risk:** unusable tools released. **Outcome:** a fresh AI session with no repository context, local seeded data and a temporary token (revoked afterwards) is asked to "analyse the gaps in our Pain Points, then ask me what you need to rank them by toil and Cost of Delay", ending with answers recorded as answered and its own values as proposed; every other tool is covered too. Failures fixed and run again; result per tool in `docs/decisions.md`.

### Phase 14 — Security review
- **Why:** sensitive commercial content, a new approval, linked roles and cross-record references. **Risk:** a right gained through linking that nobody intended; disclosure across projects, sealed scores, content in logs. **Outcome:** the access control policy describes the roles and linking; identify, verify and remediate review; Dependabot, CodeQL, `pip-audit`, `npm audit`, Bandit, Semgrep, Gitleaks and image scan findings fixed; outcome in `docs/decisions.md`.

### Phase 15 — Local CI test review
- **Why:** the pipeline is expected to pass on its first run. **Risk:** a red pipeline left for the next session. **Outcome:** every runnable job in `.github/workflows/` passes locally before the pull request, each failure fixed at its cause, each skipped job listed with its reason.

## 5. Decisions

| # | Question | Decision | Decided by |
|---|----------|----------|------------|
| G1 | Its own module | Yes; commercial and not needed by many users | User |
| G2 | Kinds | Usability and strategic, as seeded types | User |
| G3 | Axes of the usability kind | Toil and Cost of Delay, kept apart | User |
| G4 | Toil | A judgement; definition as in section 3.2 | User (definition: Agent, to confirm) |
| G5 | Strategic basis | Current against target level, times importance | Agent, to confirm |
| G6 | Rounds | An analysis can be repeated with earlier rounds kept | Agent, to confirm |
| G7 | Quadrant names | "Address first", "Reduce effort", "Plan ahead", "Monitor" | Agent, to confirm in Phase 9 |
| G8 | AI-assisted method | Draft, then questions to people, through MCP | User (marking: Agent) |
| G9 | Findings | Compared as items; no scoring scheme of their own | Agent, to confirm |
| G10 | Code, states and versions | As in section 3.1 | Agent, to confirm |
| G11 | Approval | Available, not compulsory | User |
| G12 | Permissions | Its own roles, which options comparison roles can also carry through a setting | User (names, which roles link, default on, one step only: Agent, to confirm) |

## 6. Standing checklist per phase

As in [the MCA plan](options-comparison-mca-plan.md) section 5.

## 7. Risks

| Risk | Mitigation |
|------|------------|
| Shared parts do not fit | Their shape is checked against this plan when they are built |
| An AI's view read as judgement | Basis, provisional label, confirmation, report |
| Rounds compared that are not comparable | Changed measures or scale stated on the result |
| Sensitive analysis visible to a whole project | [Participants-only access](record-level-access-plan.md); until then a restricted project |
| An approved analysis read as agreed work | Wording; no effect on linked records; closing work has its own approval |
| Confused with the coverage reports | Boundary table; help states which to use |

When the table reads 16/16: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py` (see `CLAUDE.md` "Plan Lifecycle").
