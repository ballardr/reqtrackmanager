# Options comparison (MCA) in Decision Management — Plan

**Status:** in progress since 2026-12-31. The API of the comparison is built up to its conclusion, versions, the Decision created from it and the templates of its types (Phases 1 to 8), and so are its screens: the record, its types and its settings (Phase 9), and the matrix, weights, judging, moderation and demonstration data (Phase 10). **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`.

**Source:** user request 2026-12-29 (**Decided by: User**): multi-criteria analysis (MCA) for comparing architectures, designs, off-the-shelf products, tenders or any other solutions against weighted criteria drawn from requirements, decisions and other records; with pairwise comparison (AHP), independent scoring by several evaluators, and an AI that drafts the analysis and asks people for the judgements.

It extends the Decision Management module ([Module 4](module-04-decision-management-plan.md)). See [../modules.md](../modules.md) for the registration contract. Related plans: [Gap analysis](module-20-gap-analysis-plan.md) reuses the shared parts built here, [participants-only access](record-level-access-plan.md) adds per-record access later, and [Investigations](module-19-investigations-plan.md) supplies evidence through links. None of them is needed first.

## Status / Resume Here

15 / 26 phases complete. Phase 15 is next. The phases with a "Review item" in section 4 come from the user's review of the built screens.

| # | Phase | Status |
|---|-------|--------|
| 0 | Sign-off (section 6) | [x] Complete (2026-12-29) |
| 1 | Pairwise comparison (AHP): core engine, judging component, criteria weights in Pain Point and Enhancement Request scoring models | [x] Complete (2026-12-31) |
| 2 | Skeleton and data model: sub-components, roles and their linking, shared assessment parts in core, tables, migrations | [x] Complete (2026-12-31) |
| 3 | Comparison record API: lifecycle, codes, types, links, search, record table, copy, audit | [x] Complete (2026-12-31) |
| 4 | Options, evaluation criteria, weights, scores, ranking and sensitivity API | [x] Complete (2026-12-31) |
| 5 | Independent scoring: evaluators, sealed scores, moderation, agreed scores | [x] Complete (2027-01-01) |
| 6 | AI-assisted judging: basis of each value, proposals and confirmation, judging questions | [x] Complete (2027-01-01) |
| 7 | Conclusion and approval: recommended options, optional approval, creating and linking the Decision, starting from other records | [x] Complete (2027-01-01) |
| 8 | Type templates | [x] Complete (2027-01-01) |
| 9 | Frontend: list, record page, forms, types and settings | [x] Complete (2027-01-01) |
| 10 | Frontend: matrix, weighting, judging, ranking, sensitivity, moderation; demo seed | [x] Complete (2027-01-01) |
| 11 | Controls follow the reader's rights on the other 12 record types | [x] Complete (2027-01-02) |
| 12 | Criterion types | [x] Complete (2027-01-02) |
| 13 | Enforced criteria of a comparison type | [x] Complete (2027-01-02) |
| 14 | Own scale for a criterion, and numbers that count | [x] Complete (2027-01-02) |
| 15 | Comparison rounds: rules and API | [ ] |
| 16 | Bundle round trip, reports, notifications | [ ] |
| 17 | Consistent notices | [ ] |
| 18 | One setup tab | [ ] |
| 19 | Clear evaluation matrix | [ ] |
| 20 | Comparison rounds: screens; demonstration data | [ ] |
| 21 | MCP tools and agent skill | [ ] |
| 22 | Seeds, performance and docs website | [ ] |
| 23 | MCP verification with a fresh AI session | [ ] |
| 24 | Security review | [ ] |
| 25 | Local CI test review, run before the pull request | [ ] |

Phase 1 depends on nothing else here and can be released first.

## 1. What it is

A record that compares options against criteria, shows which ranks first and how certain that is, and gives a Decision its evidence.

```mermaid
flowchart LR
    GAP["Gap analysis<br/>where are we short?"] -. "gaps become criteria" .-> MCA["Options comparison<br/>MCA-nnn"]
    INV["Investigation"] -. "evidence for scores" .-> MCA
    REQ["Requirements, Decisions,<br/>Risks, ..."] -. "sources of criteria" .-> MCA
    MCA -- "informs" --> DEC["Decision<br/>DEC-nnn<br/>(its own approval)"]
```

| Record | Role | Relationship to an options comparison |
|--------|------|---------------------------------------|
| Decision | Commits to a choice | Cites comparisons; never approved by one |
| Investigation | Finds out what is not known | Linked as evidence for a score |
| Gap analysis | Shows where something falls short and what matters most | Its gaps can become criteria |
| Alternative Designs ([Module 6](module-06-engineering-design-plan.md) Phase 2) | Ordinary Designs, with a marker showing which is active | Can be compared here like any other record; Module 6 has no matrix, and a comparison never changes which Design is active |

## 2. Challenges to the request (read first)

- **Placement.** It is a second record type of the Decisions module and not a section of a Decision, because comparing usually starts before a Decision is written, and a comparison may be issued as a report in its own right. **Decided by: User.**
- **A weighted total can hide a failed must-have.** Any criterion can be **mandatory**, and an option that fails a mandatory Pass or Fail, or scores below the minimum of a mandatory Scale, is visibly ruled out of the ranking. **Decided by: User.**
- **One criterion per requirement does not work.** Overlapping requirements count twice and the matrix becomes unreadable. One criterion cites as many records as it rests on. **Decided by: User.**
- **Weights can be adjusted until a preferred option wins, and totals suggest a precision they do not have.** Weight changes after scoring starts are audited and shown, a missing score is "Incomplete" and never zero, and the screen states how far each weight must move before the first-ranked option changes. **Decided by: User.**
- **A ranking can be mistaken for the decision.** It informs the recommendation and never sets it; the Decision makes the choice under its own gate. **Decided by: User.**
- **An approved comparison can be mistaken for an approved Decision.** Approval says that the comparison was carried out properly and its result is accepted as evidence. It commits to nothing, never changes a Decision's status, and the screen and report say "Comparison approved". **Decided by: Agent** (approval itself: **Decided by: User**).
- **Independent scores are independent only if the server withholds them.** Hiding them on screen is not enough. **Decided by: Agent.**
- **Gap analysis needs the same calculations from another module.** Modules cannot import each other, so the shared parts are built in core from the start (section 3.7), not copied later. **Decided by: Agent.**

## 3. Design

### 3.1 The record and its lifecycle

| Field | Notes |
|-------|-------|
| `unique_code` | `MCA-001`, from `generate_unique_code`. |
| `title`, `question` | What has to be chosen. `question` is Markdown. |
| `comparison_type` | Organisation vocabulary with templates: Solution selection, Architecture, Product selection, Tender evaluation, Prioritisation (fresh-install seeds). |
| `owner` | A user or a group. |
| `due_date` | A calendar date, compared with `effective_today()`. |
| `status` | See the diagram. |
| Conclusion | `summary`, `recommendation`, recommended options, the reason where they are not the highest ranked, `concluded_at` (UTC). |
| Approval | Who approved it, when (UTC) and an optional comment, through the core approval mechanism. |
| tags, places, links, comments, attachments | Core mechanisms. |

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> in_progress: started
    in_progress --> concluded: concluded
    concluded --> approved: approver accepts (optional state)
    concluded --> in_progress: returned or reopened with a reason
    approved --> in_progress: reopened with a reason
    draft --> abandoned: with a reason
    in_progress --> abandoned: with a reason
    concluded --> withdrawn: with a reason
    approved --> withdrawn: by an approver, with a reason
    withdrawn --> concluded: reinstated
    withdrawn --> approved: reinstated by an approver
    abandoned --> draft: restarted
```

- **End states.** Withdraw is offered from Concluded and Approved, Abandon from Draft and In progress; an abandoned comparison restarts as a draft (**Decided by: User**).
- **What counts as approved** (**Decided by: User**). A project setting says whether a rule that asks for an approved record accepts Approved comparisons only (the default) or Concluded ones as well. A governance profile can require, apply or lock it.
- **Approval covers the whole comparison** (**Decided by: User**): its options, criteria and scores have no approval of their own.
- **Done once.** A comparison is normally concluded, locked and kept as the evidence behind a Decision (**Decided by: User**). It is reopened, with a reason, only when something changed.
- **Approval is available and not compulsory** (**Decided by: User**). A concluded comparison can be used as it is, or approved, for example before it is issued as a report. How it works (**Decided by: Agent**):
  - `approved` is an optional state of the `LifecycleDefinition`: a project may turn it off, and an organisation may require it, through the existing lifecycle settings.
  - Approving calls `approval_policy.require_approver` and `approval_separation.enforce_approval`, so a policy can name the approvers and the person who created the comparison is separated from its approval as for other types. Over MCP it needs the organisation and project AI approval settings.
  - Approval is refused while scores are sealed. Incomplete, stale or unconfirmed values are listed to the approver as a warning.
  - An approver may return the comparison with a reason.
- **Versions.** Concluding stores a numbered version of the whole result. Reopening a concluded or approved comparison keeps that version, with its approval, readable and reportable; the new work needs its own conclusion and approval. **Decided by: Agent.**
- **No Save and activate,** because the type has an approval step (`CLAUDE.md`, "Save and Activate"). **Decided by: Agent.**
- **Screen name:** "Options comparison (MCA)", so that people who know the abbreviation find it. **Decided by: Agent.**
- **Switches.** Decisions gains two sub-components: Decisions (on by default, so nothing changes) and Options comparisons, also **on by default** (**Decided by: User**). An organisation that already uses Decisions therefore sees it after the upgrade, which the release notes state; one without Decisions sees nothing new. Either can be switched off and used alone.
- **Its own permissions, which can follow Decisions** (**Decided by: User**). Two module roles of its own, with the matching fine-grained permissions so that custom roles can use them (names and mapping: **Decided by: Agent**):

| Role | May | Linked Decision role |
|------|-----|----------------------|
| `comparison_lead` | Create, edit, conclude, abandon and reopen any comparison | `decision_owner` |
| `comparison_approver` | Approve or return a concluded comparison | `decision_approver` |

- **Linking.** The setting "Decision roles also apply to options comparisons" gives holders of a Decision role the linked comparison role as well. It is on by default, set by the organisation with a project override, and shown on both roles' member lists as "Through Decision roles". It works in that direction only: a comparison role never gives a right on Decisions. Switching it off leaves only the comparison roles that were granted directly. The mechanism is a generic one (a module names, by key, a role of another module that may also carry its role; one step, never a chain), because [Gap analysis](module-20-gap-analysis-plan.md) links to the comparison roles in the same way. Changes are audited, and rights are resolved on each request, so nothing is copied that could go stale. **Decided by: User** (that they can be linked; default, direction and mechanism: Agent).
- **Owner.** A comparison's owner, user or group, may edit, conclude and reopen it without holding either role. Ownership gives no right to approve. **Decided by: Agent.**

### 3.2 Options, criteria and scores

```mermaid
flowchart LR
    EXT["Outside the product<br/>off-the-shelf product, tender,<br/>supplier, approach, ..."] -- "described on" --> OPT["Options"]
    REC["Any record (optional)<br/>requirement, Pain Point,<br/>element, Design, ..."] -. "is evaluated by" .-> OPT
    SRC["Requirement, Decision,<br/>Risk, ..."] -. "is the source of" .-> CRI["Evaluation criteria<br/>Scale, Pass or Fail, Text, Number"]
    OPT --> CELL["Score per option and criterion<br/>with rationale"]
    CRI --> CELL
    FND["Evidence<br/>investigation, Finding, ..."] -. "supports" .-> CELL
    CELL --> RANK["Ranking and sensitivity<br/>(derived, not stored)"]
    RANK -- "informs" --> RECO["Recommended options<br/>(set by a person)"]
    RECO --> DEC["Decision"]
```

| Part | Fields |
|------|--------|
| Comparison settings | `scale_min`, `scale_max` (default 1 to 5), `weighting_method` (`direct` / `ranked` / `pairwise`), `scoring_mode` (`agreed` / `independent`). |
| Option | `label`, `description` (Markdown), `position`. All optional: `supplier`, `external_reference` (a product, quotation or tender number), `url` (`http`/`https`, stored and never fetched by the server), files, and a record reference to any registered record type. |
| Pairwise judgements | One per pair, for the criteria weights and for each criterion scored pairwise: the two items, the judgement, the person and UTC time. See section 3.4. |
| Evaluation criterion | `score_method` (`scale` / `pairwise`), `label`, `description` (Markdown), `criterion_type` (`scale` / `pass_fail` / `text` / `number`), `is_mandatory`, `minimum_score` (a mandatory Scale), `is_weighted` (all but Text), its own `scale_min` and `scale_max` (null follows the comparison), `pass_score` and `fail_score` (Pass or Fail), `number_scoring` and `unit` (Number), `given_by_evaluators` (Text, Number), `weight`, `position`, scoring guidance (what the lowest and highest scores mean), any number of source record references. |
| Score | One per option and criterion: the value of the criterion's type (`score`, `result`: `pass` / `fail`, `text_value` in Markdown, or `number_value`), `rationale` (Markdown), scorer, UTC time, any number of linked records that support it (an investigation, a Finding, a test result). |

- **An option stands on its own.** Only its label is required. It may be something the organisation does not own or record anywhere, such as an off-the-shelf product, a tender, a supplier, a process or "make no change", and one comparison may mix these with options that name records. No screen, API, report or template assumes that an option is a Design or any other record, and the comparison works in full with every other module unavailable. **Decided by: User** (option fields: Agent).
- **Requirements and Pain Points can be the items compared**, as well as the source of criteria (**Decided by: User**): ranking Pain Points by which to solve first, or requirements by which to deliver first, is the same matrix. What this use needs beyond choosing one solution (**Decided by: Agent**):
  - **Adding many at once** from the record picker with its filters (component, tag, status), each becoming an option labelled by its code and title.
  - **Several recommended options**, since the answer is often "these five" (see Concluding).
  - **Existing ratings beside the option, read-only.** A Pain Point's own score comes through the existing record-rating hook. It is context and never enters the total, because it was made on other criteria.
  - **Nothing is written back.** A requirement's priority or a Pain Point's score does not change as a result; those follow their own edit and approval rules. The record shows the comparison through its link.
  - **The same record as option and criterion source** is allowed and shows a notice, since an item scored against itself always does well.
- **No kind field on an option.** What is being compared is said by the comparison's type, which an organisation defines, so a new use (a grant application, a site) needs no change to the product. **Decided by: Agent.**
- **Commercial information.** Tender prices and supplier documents are readable by everyone who can read the comparison, and the create form says so. Until [participants-only access](record-level-access-plan.md) is built, a sensitive tender belongs in a project with restricted membership. The seeded Tender evaluation type suggests independent scoring and never forces it. **Decided by: Agent.**
- **Mandatory by default for binding sources.** A criterion created from an approved requirement or an approved decision starts as a mandatory Pass or Fail; the person may change it. **Decided by: User** (default; which states count as binding: Agent).
- **Weights** are entered directly, as any non-negative numbers shown as percentages of their total, or derived from the order of the criteria. A ranked order of *n* criteria uses rank-order centroid weights, `w(i) = (1/n) × Σ(k=i..n) 1/k`; tied criteria share the mean of their places. A third method derives them from pairwise judgements (section 3.4). Switching to direct keeps the derived weights as the starting values. **Decided by: User** (all three methods; formula: Agent).
- **A higher score is always better.** For cost or effort the scoring guidance states it ("5 = lowest cost"), so no Scale criterion is inverted. **Decided by: Agent.** A measured value can be a **Number** criterion, whose settings say whether the lowest or the highest number is best (**Decided by: User**).
- **Scales.** Each score enters the total by its place on its criterion's scale, and the total is on the comparison's scale, shown as `3.8 / 5 (76%)`. A Number with a weight becomes a score by ranges, in proportion, or by its order among all options (Phase 14). **Decided by: User** (formula: Agent).
- **Calculation.** The weighted sum is `services.scoring.compute_score` with a `ScoringModelDefinition` built in memory (`combination="weighted_sum"`, one axis per weighted criterion). A core scoring scheme is not used, because its axes belong to an organisation or project and these belong to one comparison. Totals and ranks are derived on read and never stored. **Decided by: Agent.**
- **Option states:** `ranked`; `incomplete` (a weighted or mandatory criterion has no value; no rank and the missing cells are named); `ruled_out` (a mandatory Pass or Fail failed, or a score is below the mandatory minimum; no rank, the criterion is named). Equal totals share a rank. A comparison without a weighted criterion shows which options pass and gives no rank. **Decided by: Agent.**
- **Sensitivity.** For each weighted criterion: the smallest change to its weight, the others keeping their proportions, that changes the first-ranked option, or "No change alters the first-ranked option". When several options are recommended, the same is stated for the recommended set. The browser recalculates while weights are edited; the server calculates the same for reports and MCP; both are tested against one shared fixture. A trial change to weights is not saved until the person saves it. **Decided by: Agent.**
- **Weight changes after scoring starts** (a weight, type, mandatory setting, minimum or method changed, or a criterion added or removed, once any score exists) are allowed, audited with the old and new values, and shown as "Weights changed after scoring started" with who and when. **Decided by: User** (audit and visibility; presentation: Agent).
- **Agreed score.** The ranking uses one agreed score per cell. In the default `agreed` scoring mode a person enters it directly; in `independent` mode it is set in moderation (section 3.3). The score table has a nullable `evaluator` principal in its unique key (null = the agreed score, with nulls treated as equal). **Decided by: Agent.**
- **References are visible from the other end.** Naming a record as an option or a criterion source also creates the ordinary link (section 3.6), so a requirement shows which comparisons used it. Removing the last reference removes a link the comparison created, never one a person made. A referenced record that the viewer may not read is shown as the Links panel shows it. **Decided by: Agent.**
- **Stale scores.** When a referenced record changes after a cell was scored, `on_artefact_changed` marks the affected cells "Needs reassessment"; the scores still count and the comparison says so. Confirming or changing a score clears the mark. Concluded comparisons are marked too, because a Decision may rest on them. **Decided by: Agent.**
- **Concluding.** Recommended options are optional, and there may be one or several. Recommending *n* options that are not the first *n* in the ranking, including an incomplete or ruled-out one, requires a reason, stored, shown and audited; options that share a rank at the boundary are interchangeable. Incomplete or stale cells give a warning and concluding proceeds. **Decided by: User** (reason; several options and warning only: Agent).
- **Who:** anyone who may edit the comparison, except that independent scores are entered only by their evaluator. Audit events carry labels, scores and weights, never rationale text.
- **Size.** There is no product rule on how many options or criteria a comparison has. A server setting holds a safety ceiling, by default 1,500 options and 100 criteria, which a server administrator can raise; it exists so that one request or import cannot exhaust the server, and its message names the setting's value. **Decided by: User** (1,500 or configurable; ceiling as a server setting and the criteria figure: Agent).
- **Reading a large comparison.** Options are read a page at a time with their rationale and references. Totals, ranks and sensitivity are calculated on the server over every option, so a page always shows true ranks. While weights are edited the browser reads the scores alone in a compact form, without text. The number of statements does not depend on the size. **Decided by: Agent.**
- **Not included:** scoring formulas and probability distributions; a completed analysis can be attached. **Decided by: Agent.**

### 3.3 Independent scoring

With `scoring_mode = independent`, several evaluators score separately before a result is agreed.

```mermaid
stateDiagram-v2
    [*] --> scoring: evaluators assigned
    scoring --> moderation: every evaluator submitted, or opened early with a reason
    moderation --> agreed: every cell has an agreed score
    moderation --> scoring: reopened with a reason
    agreed --> moderation: an agreed score cleared, or a cell added
    agreed --> scoring: reopened with a reason
```

- **Evaluators** are users or groups. Adding a group asks for "One score for the group" (the group is one evaluator and any effective member enters it) or "A score from each member" (its current members are added as individual evaluators; later membership changes add nobody). **Decided by: Agent.**
- **Criteria per evaluator.** An evaluator scores every criterion, or only those assigned, so technical and commercial criteria can have different evaluators. **Decided by: Agent.**
- **Sealed until opened.** During `scoring` an evaluator reads only their own scores and rationale. Everyone else, the owner and administrators included, sees only who has submitted. The rule is in the one function that reads scores, used by the API, reports, bundles, MCP and copy; audit events for sealed scores say that a score was entered and not its value. No ranking is shown while scores are sealed.
- **Submitting** requires a score for each assigned cell and locks them; an evaluator may withdraw a submission until scoring is opened.
- **Moderator:** a named user or group, or the owner where none is named. By default everyone who may edit the comparison (its owner and the leads) may open the scores and record the agreed ones beside the moderator; a setting of the project or the organisation, which a governance profile can lock, limits this to the moderator (**Decided by: User**). A moderator who is also an evaluator sees only their own scores until opening. Opening before everyone has submitted needs a reason and names who is outstanding; scores not submitted are opened, counted and marked (**Decided by: User**).
- **After opening** moderators, evaluators and editors read each evaluator's scores and rationale; other readers get the agreed scores, the mean and the spread (**Decided by: User**).
- **Added while people score.** An option or criterion may be added; the submissions it affects return to their evaluators, who keep their scores, and the person adding it is told who they are (**Decided by: User**).
- **Moderation** shows each cell's scores, lowest, highest and mean, and marks a **spread** at or above a threshold (default 2 points, set on the comparison). The mean is offered as the agreed score and never applied automatically; a result or a number is offered only when unanimous, and a text never. An agreed score needs a rationale when the spread is marked or the score is outside the evaluators' range. Until every cell is agreed the ranking uses the means where no agreed score exists and is labelled "Provisional".
- **Reopened scoring** is marked "Rescored after opening", because those scores are no longer independent.
- **An evaluator who leaves** can be withdrawn with a reason: their submitted scores stay readable and are left out of the mean and the spread.
- **Changing mode:** agreed to independent keeps existing scores as agreed ones and asks for confirmation; independent to agreed is allowed once scoring has been opened, and keeps the evaluators' scores as history.
- **Concluding** before every score is agreed is a warning, as for incomplete cells (section 3.2); sealed scores must be opened first, since a conclusion cannot rest on scores nobody has read.
- **Not included:** weighting one evaluator above another, conflict-of-interest declarations and staged disclosure of prices. **Decided by: User.**

All rules in this section are **Decided by: Agent** unless marked; the feature is **Decided by: User**.

### 3.4 Pairwise comparison (AHP)

The Analytic Hierarchy Process asks "which of these two matters more, and by how much?" for every pair and calculates weights from the answers (**Decided by: User**, 2026-12-29). It is always a choice beside the existing methods and never the default.

```mermaid
flowchart LR
    J["Judgements<br/>one per pair"] --> E["Core pairwise engine<br/>weights and consistency"]
    E --> W["Criteria weights"]
    E --> S["Scores of the options<br/>under one criterion"]
    W --> C["Options comparison"]
    S --> C
    W --> M["Scoring models<br/>Pain Points,<br/>Enhancement Requests"]
    E --> G["Gap analysis<br/>(its own module)"]
```

| Where | What is compared in pairs | Result |
|-------|---------------------------|--------|
| Options comparison | The evaluation criteria | Their weights |
| Options comparison, per criterion | The options | Their scores under that criterion |
| Gap analysis ([Module 20](module-20-gap-analysis-plan.md)), per measure | The items, such as Pain Points | Their positions on that axis of the priority map |
| Scoring models of Pain Points and Enhancement Requests | The criteria of a weighted-sum model | Its importance percentages |
| Options comparison of Pain Points, Findings or Enhancement Requests | The records, added inside the comparison | Their order of priority |

- **Core engine.** `services/pairwise.py` (pure: judgements in, weights and consistency out) and one shared `PairwiseJudgements` component. It belongs to core because four modules use it (Decisions, Context & Strategy, Product Feedback and Gap analysis) and none may import another.
- **Judgements** use the standard nine-point scale with words ("Equal", "Moderately more", "Strongly more", "Very strongly more", "Extremely more", and the steps between). Weights are the logarithmic least-squares solution, which equals the normalised geometric means of the rows when every pair is judged and also works on a partial set.
- **Consistency.** The judgements that conflict most with the result are named, with a suggestion to review them. A complete set of up to 15 items also shows the consistency ratio, with 0.10 as the usual limit; the published reference values stop there, so larger and partial sets show the conflicts only. It never blocks saving, since a person may have a reason.
- **Not every pair needs judging.** A result is given once the judgements connect every item (at least *n* − 1 of them), labelled "Estimated from 24 of 105 pairs". Fewer judgements mean a less certain order, so neighbours whose order could change with one more answer are marked "Close". Until the items are connected there are no weights and the screen says which items are missing.
- **Judging questions.** The engine chooses the next most useful pair: first those that connect the items, neighbours in the provisional order before distant ones, then the pairs marked "Close" or in conflict. It uses people's answers only, never an AI's proposals. A person answers in the browser, or an AI client asks them (section 3.5), and may stop at any time after the items are connected.
- **Size:** a server safety ceiling as in section 3.2, by default 200 items in one pairwise set, because the calculation grows with the cube of the number of items.
- **Options scored pairwise.** Each option's derived value is divided by the best one's, so the best option under that criterion gets the full score and the result combines with criteria scored on the scale in the same weighted sum. The two kinds may be mixed in one comparison. An added option needs only enough judgements to connect it.
- **Independent scoring:** for a criterion scored pairwise each evaluator judges the pairs, the judgements are sealed like scores, and moderation compares the derived scores. The criteria weights are one agreed set.
- **Changes** to judgements after scoring starts follow the rule for weight changes (section 3.2): audited and shown.
- **Pain Points and Enhancement Requests.** The scoring model form offers "Pairwise comparison" for the importance of a weighted-sum model's criteria. The judgements are stored in the model's definition with the percentages they produced, so scoring itself is unchanged and existing models are unaffected. Changing the percentages manually discards the judgements after a confirmation. It is available to whoever may edit the model today, with Decisions on or off, and to any later scheme that allows custom criteria.
- **Findings** have no scoring scheme, so they gain no weights of their own; they are compared as options of a comparison.
- **Records are added inside the comparison only.** "Add from records…" on the matrix opens a picker over every record type the person may read, with that type's filters, and adds many at once. Record lists have no "Compare selected" action (**Decided by: User**, 2027-01-01). Only a record's code and title become the option's label, because a Finding's text can quote participants.
- **Nothing is written back** to the records compared (section 3.2).

All rules in this section are **Decided by: Agent** unless marked. Reading "add to Pain Points, Engagement Findings and Enhancement Requests" as both criteria weights and comparing the records themselves is also the Agent's reading.

### 3.5 AI-assisted judging

The working method this supports (**Decided by: User**): an AI drafts the analysis from the project's records, then asks people questions and uses the answers as the judgements.

```mermaid
sequenceDiagram
    participant H as Person
    participant AI as AI client
    participant R as ReqTrackManager (MCP)
    AI->>R: read Requirements, Decisions, Pain Points
    AI->>R: propose options, criteria and draft scores, each with rationale and sources
    loop until the order is settled or the person stops
        AI->>R: next judging question
        R-->>AI: the pair, wording and progress
        AI->>H: Which matters more, and by how much?
        H-->>AI: answer and reason
        AI->>R: record the answer
    end
    H->>R: review, confirm proposals, conclude
```

- **The product calls no AI model.** The person's own AI client works through the MCP tools with that person's rights; the same questions can be answered in the browser with no AI. Seeing them needs nothing new from a vendor or the server.
- **Proposed or answered.** Every score, weight and judgement recorded through MCP states its basis: `proposed` (the AI's own view) or `answered` (a person's answer that the AI relayed). They are shown as "Proposed by AI" and "Answered through AI", with the token's owner and time. The server knows that a call came through MCP and sets `proposed` when the basis is missing; it cannot verify that a person gave the answer, and the help text says so.
- **Proposals are provisional.** They count in a result labelled "Provisional: 14 values proposed by AI", and a person confirms, changes or removes them in the browser, singly or together. Concluding with unconfirmed proposals is a warning.
- **A proposal needs a rationale**, and names the records it rests on where there are any.
- **A proposal never replaces a person's judgement** (**Decided by: User**). It fills an empty value or replaces an earlier unconfirmed proposal. To change a person's value the AI asks, and records the answer as `answered`.
- **The importance of a criterion an AI adds is a proposal too** (**Decided by: User**): its weight, or that it is mandatory, needs a rationale and is counted until a person confirms it.
- **Questions do not reveal the AI's proposal** or the present order, since either would steer the answer. The difference is shown afterwards.
- **Several people:** an AI interviewing a group records the agreed answer. For independent scores each evaluator uses their own token, and a proposal never counts as an evaluator's score until that evaluator confirms it.
- **Conclusion:** an AI may draft it; the existing audit "via MCP" mark applies.

Rules in this section are **Decided by: Agent** unless marked.

### 3.6 Links and hand-over

| Forward | Reverse | Source → target |
|---------|---------|-----------------|
| Supports | Is supported by | Comparison → Decision (existing link type where one fits) |
| Evaluates | Is evaluated by | Comparison → any record named as an option |
| Uses as a criterion | Is a criterion for | Comparison → any record named as a criterion source |

- **To a Decision:** concluding offers to create or link a Decision. A new one is a draft filled in with the options considered, the recommendation and its reasons, as text the person can edit; it is not updated afterwards.
- **From other records:** a comparison is created from a Decision, Investigation, Requirement or any other record through the Links panel's create-new mechanism (`linkedRecordCreators`), so no module names another. The comparison's status and recommendation show on the linked record.
- **From a gap analysis:** a generic hand-over (label, weight, record reference) that the comparison accepts as criteria. It is built with the Gap analysis module, its first user.
- **Decision approval:** approving a Decision whose linked comparison is not concluded, or not approved where approval is required, shows an advisory and never blocks. It uses the generic `approval_advisories` hook that [Module 19](module-19-investigations-plan.md) section 3.4 describes; whichever plan is built first builds the hook. **Decided by: Agent.**

### 3.7 Shared parts built in core

| Part | Used by |
|------|---------|
| `services/pairwise.py`: weights, consistency, next question | Comparisons, scoring models, gap analysis |
| Assessment service: weighted totals, ranking, means and spread, the sealed-score read rule, basis and confirmation | Comparisons, gap analysis |
| Column mixins for criteria, scores, judgements and evaluators; each module keeps its own tables | Comparisons, gap analysis |
| Role linking: a role that another module's role can also carry, with its setting and member-list label | Comparisons, gap analysis |
| Shared components: `PairwiseJudgements`, one-question judging view, proposal marks, moderation view | Comparisons, gap analysis |

Core names no module. Gap analysis is the second user, so the shape is checked against [its plan](module-20-gap-analysis-plan.md) in Phase 2. **Decided by: Agent.**

### 3.8 Type templates

A comparison type can carry the scale, weighting method, scoring mode and evaluation criteria (label, description, type with its settings, weight, scoring guidance), copied on create. Never options, scores, people or record references. Templates follow the type's own rules: organisation defaults, project override, hide and restore, nearest-ancestor fallback with root-only seeding (**Decided by: Agent**, as Decision Types do), and travel with the type in the bundles.

**Enforced criteria** are the exception to the copy: the type keeps deciding them (**Decided by: User**; recognition by name and the handling of scales: **Agent**).

| A criterion that is | Binds | Effect |
|---------------------|-------|--------|
| Enforced | The comparison | It has to be in every comparison of the type |
| Mandatory | The options | An option that does not meet it is ruled out |

```mermaid
flowchart LR
    ORG["Organisation's template"] -- "its enforced criteria<br/>always apply" --> EFF["Template in effect"]
    PRJ["Project's own template"] -- "may add more" --> EFF
    EFF -- "create, import, copy,<br/>change of type" --> CMP["Comparison"]
    EFF -- "checked when concluding" --> GAP{"Missing or<br/>different?"}
    GAP -- "no" --> DONE["Concluded"]
    GAP -- "yes: a person applies them" --> CMP
```

- **Fixed:** name, type and mandatory setting, and the minimum score and scale of a Scale. **Open:** weight, description, order, scoring guidance, how a number, a pass or a fail is scored.
- **Recognised by name**, without regard to case, in the template in effect at that moment; nothing is stored on the criterion. A template cannot enforce two criteria of one name.
- **A later change of the type** changes no comparison. One in progress shows what is missing or differs and cannot be concluded until a person applies it. A concluded one and its versions keep what applied then.
- **On another scale** an enforced minimum keeps its place: 3 of 1 to 5 is 5.5 of 1 to 10.

### 3.9 Cross-cutting obligations (all through `ModuleDefinition`)

- Code, summary, search provider and comments; `RecordTableProvider` with `count` (import creates drafts and never a status, a score or an approval); placements; tags; `HealthProvider`; `BaselineSnapshotProvider`; `LifecycleDefinition` through `check_move`; `due_date` reminders through a `ReviewAdapter` or a stated reason for another mechanism.
- `RecordCopier`: copies options, criteria, weights and references; never scores, judgements, evaluators, the conclusion, versions or approval.
- Bundles at both levels with every key classified for project templates; long text declared; `scaling_probes` with `WriteCeilings`; `perf_generators`; `mcp_tools`, `mcp_families` and guidance.
- Users and groups on parity for owner, evaluator and moderator.

## 4. Phase specs

### Phase 0 — Sign-off
- **Why:** the record's shape was settled in discussion but some rules are the Agent's. **Risk:** rework after the tables exist. **Outcome:** the Agent decisions of section 6 confirmed or changed. **Tests:** none.

### Phase 1 — Pairwise comparison (core and scoring models)
- **Why:** people find it hard to say "cost is 40%" and easier to say which of two criteria matters more; the reasoning behind a weight is then on record. **Risk:** a second set of weights that disagrees with the first; three modules each building their own; rounding that breaks the total of 100. **Outcome:** `services/pairwise.py`, the `PairwiseJudgements` component, the choice of the next judging question, the option in the scoring model form for schemes with custom criteria, judgements in `ScoringCustomModel.definition` and so in the organisation and project bundles, the API and MCP guidance of both modules, and their docs website pages. It needs nothing from options comparisons and can be released alone.
- **Tests:** published worked examples for weights and consistency ratio; one, two, 15 and 200 items, and the ceiling refused; least squares equal to the geometric mean on a complete set; partial sets from a known order recover it; unconnected set gives no weights and names the missing items; the next question connects the items in *n* − 1 answers and never repeats a pair; perfectly consistent and contradictory judgements; percentages total exactly 100 after rounding; an existing model scores the same before and after; manual change discards judgements; bundle round trip; a criterion hidden or deleted later; Python and TypeScript results against one shared fixture; Storybook stories including keyboard use and long labels; Playwright setting a Pain Point model's and an Enhancement Request model's weights.
- **Close-out (2026-12-31).** Built as specified; decisions and test results are in `docs/decisions.md`, "Options comparison: pairwise comparison and the importance of scoring criteria". For Phases 2 and 4: `evaluate(items, judgements)` takes any keys, so criteria and options use it unchanged; `PairwiseJudgements` takes the question's words, but its table headings and help say "criterion", so comparing options needs them as a parameter. "Close" is shown as "Could change". The judgement has no `basis` yet (Phase 6 adds it in the comparison's own rows).

### Phase 2 — Skeleton and data model
- **Why:** everything else needs the tables, and the shared parts must fit a second module. **Risk:** Decisions behaviour changing for existing organisations; shared parts shaped for comparisons only. **Outcome:** the two sub-components, the two roles with their permissions and the linking setting; core mixins and assessment service; tables for the comparison, types and their templates, options, criteria, scores, judgements, evaluators with assigned criteria, and references; the migrations, numbered at build time from the maximum across the core and module directories. The artefact type itself is registered in Phase 3 (**Decided by: User**).
- **Tests:** existing Decisions behave as before; an organisation with Decisions gets Options comparisons switched on and one without sees nothing; each sub-component used alone; registry tests; migration up and down; core imports nothing from a module.

- **Close-out (2026-12-31).** Built; decisions and test results are in `docs/decisions.md`, "Options comparison: two parts, linked roles and the data model". For the next phases:
  - **Phase 3** registers `options_comparison`, which makes the registry tests ask for its provider of each kind; the permission atoms are already on the roles. Add the `PrincipalReference`s for `owner` and `moderator`, the type seeds, and `MarkdownImages` on the comparison's Markdown fields.
  - **Phase 4** checks that an option and a criterion belong to the same comparison, which the tables do not enforce.
  - **Phase 5** reads scores only through `services.assessment.readable_scores` and adds the `PrincipalReference` for `evaluator`.
  - **Phase 7** adds the table for concluded versions, whose content depends on what a conclusion holds.
  - **Phase 9** builds the screen of the linking setting and removes the four `INTERFACE_GAPS` entries for `module-role-links`.

### Phase 3 — Comparison record API
- **Why:** the record must exist before its parts. **Risk:** a second type in Decisions drifting from the first. **Outcome:** the registered type; create, edit with version lock, lifecycle, types, owner as principal, list through `ProjectScope`, search, record table, copy, placements, audit, health, and the bundle entries of the record and its types.
- **Tests:** transition table, with the approved state on, off and required; permission matrix for each role, a custom role, user and group owners, and Decision roles with linking on, off and overridden by a project; a comparison role gives nothing on Decisions; switching linking off takes effect on the next request; cross-project isolation; type fallback, hide and restore; due date at 23:00 UTC-8 and 09:00 UTC+10; scaling probe flat.

- **Close-out (2026-12-31).** Built; decisions, the defects found and the checks are in `docs/decisions.md`, "Options comparison: the record, its approval and its rights". For the next phases:
  - **Phase 4** adds the export and import of each table it writes to `comparisons/export.py`, whose record entry already carries the scale, methods and thresholds; adds a baseline snapshot provider once there is a matrix to keep; and decides how a file attached to an option travels, since the bundle carries the comparison's files without naming an option.
  - **Phase 4** also calls `edits.require_unlocked` in every write to a part, because approval locks the whole comparison.
  - **Phase 7** adds `recommendation_reason` to the API, the check that no score is sealed before approval, and the versions kept on conclusion (`approved_change` is already `new_version`).
  - **Phase 9** adds the pages at the addresses already declared in `frontend/src/modules/decisions/module.ts` (a link or search result for a comparison leads nowhere until then), a create dialog (replacing the no-form reason in `scripts/create_form_registry.json`) with the removal of the type from `not_creatable_from_links`, and the settings and type panels, and removes the 18 entries it answers from `INTERFACE_GAPS`.
  - **Phase 16** adds reminders of a due date; until then an overdue comparison is shown by `is_overdue` and the `overdue` filter only.
  - **Phase 21** extends the basic MCP tools (read, create, edit, move, types, files) to the parts.

### Phase 4 — Options, criteria, scores and ranking
- **Why:** choosing between architectures, designs or products is a common reason for a Decision, and without structure the reasoning ends up in a spreadsheet the Decision cannot cite. **Risk:** a failed must-have hidden by a total; weights changed unseen; per-cell queries; a reference exposing a record the viewer may not read. **Outcome:** endpoints for the comparison, options, criteria, scores and references (a bulk score write for the matrix); all three weighting methods; criteria scored on the scale or pairwise; ranking, option states and sensitivity through one pure module over `compute_score`; the links kept in step; the reassessment mark through `on_artefact_changed`; the bundle entries of all of these.
- **Tests:** pairwise and scale criteria mixed in one total; an option added to a pairwise criterion needs only its own connection; Pain Points, Findings, Enhancement Requests and requirements as options, added in bulk, their own score and priority unchanged afterwards; an existing rating shown and absent from the total; a record used as both option and criterion source; a comparison of 1,500 options by 50 criteria ranked correctly across pages, in the same number of statements as a small one; the ceiling enforced on the API, bulk add and import, and following the setting when it is changed; a comparison whose options name no record, and one mixing external and record options, each with every optional module off; a `url` with another scheme refused; an option's file refused to another project's user; a worked example with known totals; direct and ranked weights, including ties and the switch; equal totals share a rank; missing score is incomplete, never zero; failed mandatory criterion ruled out despite the highest total; only mandatory criteria; zero total weight refused; sensitivity against the shared fixture, including the case where nothing alters the result; score outside the scale refused, and a scale change that would strand a score refused with the cells named; weight change before and after the first score; link created, kept while another reference uses it, a person's own link kept; reassessment set and cleared, also when concluded; locked when concluded; another project's user refused; an unreadable referenced record not disclosed; audit events without rationale; statement count equal at two matrix sizes.

- **Close-out (2026-12-31).** Built; decisions, the defects found and the checks are in `docs/decisions.md`, "Options comparison: options, criteria, scores, ranking and reassessment". For the next phases:
  - **Phase 5** adds the evaluator routes. Agreed scores are already refused, and nothing is calculated, while evaluators' scores are withheld; every read goes through `comparisons/matrix.py`. It adds evaluators and their opened scores to `comparisons/part_export.py`.
  - **Phase 6** adds the next question and confirmation of proposals. `POST .../scores/confirm` clears the reassessment mark only.
  - **Phases 9 and 10** remove the comparison entries from `INTERFACE_GAPS` and show the `notices` each write returns (a link left out, weights changed after scoring).
  - **Phase 10** holds the browser calculation to `frontend/src/utils/assessmentCases.json`, which holds 13 worked rankings with their sensitivity.
  - **Phase 16** checks the bundle as a whole and sends the "needs reassessment" notification; only the mark and its audit event exist.
  - **Phase 21** adds MCP tools for the parts, whose routes are complete.
  - **Phase 10** adds comparisons to the demo seed, and **Phase 22** large matrices to the performance dataset.

### Phase 5 — Independent scoring
- **Why:** when evaluators see each other's scores first, the later ones follow the earlier ones, and formal tender evaluation expects separate scores and a recorded moderation. **Risk:** a sealed score leaking through a total, a count, an audit event or an export; a comparison stuck on an absent evaluator. **Outcome:** evaluators with assigned criteria, submission, opening, moderation, agreed scores, spread and the state rules of section 3.3, all reading scores through one function; their bundle entries, sealed scores left out.
- **Tests:** while sealed, another evaluator, the owner, the moderator and an administrator obtain no score, mean, rank or rationale from any route, export, report, audit event or MCP tool; both ways of adding a group; assigned criteria only; submit refused with a gap; early opening needs a reason; spread at, below and above the threshold; agreed score outside the range needs a rationale; mandatory result offered only when unanimous; pairwise judgements sealed like scores; withdrawn evaluator left out of the mean; rescored mark; both mode changes; two people saving at once.
- **Close-out (2027-01-01).** Built; decisions, the access review, accepted limits and checks are in `docs/decisions.md`, "Options comparison: independent scoring". For the next phases:
  - **Phase 6:** a score an AI client writes for an evaluator is stored as proposed and counts in the mean like any other; confirming it, and leaving proposals out of the mean, are still to be built. A sealed comparison must give the same question and refusal whether or not anyone has scored.
  - **Phase 7:** concluding and approving are already refused while the scores are sealed. It adds the warning for unagreed cells (`unagreed_cells` of the ranking).
  - **Phase 9:** the settings screens cover two settings at two levels (`comparison-settings` of the project and the organisation).
  - **Phase 10:** the moderation page is paged and filtered (`show=unagreed` or `marked`), and says through `shows_individual` whether names and single scores are included. `is_editable`, `may_moderate` and `missing` tell a screen what to offer.
  - **Phase 16:** the evaluators and their scores are in the bundle. Reports read through `matrix.load`, which returns nothing while sealed; a report never lists individual scores to a reader who may not see them. Notifications for evaluators do not exist yet.
  - **Phase 21:** the evaluator routes have no MCP tool; its leak tests extend `test_comparison_evaluators.py` to each tool.

### Phase 6 — AI-assisted judging
- **Why:** the User's team worked this way: an AI drafted, then asked. **Risk:** an AI's view read as a person's judgement; answers steered by the question. **Outcome:** basis (`proposed` / `answered` / entered in the browser) on every score, weight and judgement; confirmation; the next question and the recording of its answer.
- **Tests:** missing basis over MCP stored as proposed; a proposal without a rationale refused; provisional label and count; confirm singly and together; a proposal never counted as an evaluator's score; a question response contains neither the proposal nor the present order.
- **Close-out (2027-01-01).** Built; decisions, the access review, accepted limits and checks are in `docs/decisions.md`, "Options comparison: AI-assisted judging". For the next phases:
  - **Phase 7:** the warning for unconfirmed values reads `proposed_values` of the ranking. Proposals cannot be confirmed once a comparison is concluded.
  - **Phases 9 and 10:** `GET .../proposals` is the review list; confirm and discard send back its `recorded_until`, with `ids` for single values. Send only the weights a person changed, because giving a proposed value again confirms it. The moderation view shows `proposed_score` beside the mean. The question routes serve judging in the browser.
  - **Phase 16:** the basis, rationale and confirmation are in the bundle. The report lists unconfirmed proposals from `proposals.page`.
  - **Phase 21:** tools for the next question, for recording an answer (the judgement `PUT` with `basis: answered`), and for listing and discarding proposals. Confirming gets no tool. `replaced_proposals` in the answer's response is where the AI shows how its view differed. Say in the guidance that the basis is the AI's own statement.

### Phase 7 — Conclusion, approval and Decision
- **Why:** the comparison exists to support a choice. **Risk:** a ranking read as a decision; an approval bypassed; an approved result changed afterwards. **Outcome:** conclude endpoint with recommended options and reason; approve and return; numbered versions; warnings for incomplete, stale, unconfirmed and unagreed values; create or link a Decision; the advisory.
- **Tests:** the first *n* of a ranking need no reason, a set that skips one does, and either of two tied at the boundary is accepted; no recommended option accepted; the new Decision is a draft and not updated afterwards; concluding or approving a comparison changes no Decision; approval refused for a person without the right, for the creator where separation applies, over MCP without the AI approval settings, and while scores are sealed; a returned comparison needs its reason; an approved version unchanged after reopening; imports and copies carry no approval; sealed scores must be opened first; advisory shown, never blocking.
- **Close-out (2027-01-01).** Built; decisions, the access review, accepted limits and checks are in `docs/decisions.md`, "Options comparison: conclusion, versions and the Decision". The advisory shows in the Decision approval dialog. For the next phases:
  - **Phase 9:** the conclude dialog reads `GET .../conclusion-check` (`reason_required`, `warnings`), sets options with `PUT .../recommended-options` or in `POST .../conclude`, and offers `POST .../decision` afterwards, whose `notices` must be shown. Versions: `GET .../versions`, `/versions/{n}`, `/options` and `/judgements`, in the shapes of the live comparison. Starting a comparison from another record works through the generic create with links; it needs the create form registered in `linkedRecordCreators`. The Decision's view of its comparisons, with their recommendation, is still to be built.
  - **Phase 16:** versions are in the bundle. The report of a version reads `version_reading`, never the working tables. Notifications for concluded, approved and returned use the existing approval notices only.
  - **Phase 21:** `conclude_comparison` takes the recommended options, but no tool lists options yet, so an AI client cannot find their ids. Tools are needed for the conclusion check, creating the Decision and reading versions; an AI client that approves a Decision should be told the advisories.
  - **Phase 22:** the performance generator writes no versions, options or criteria.

### Phase 8 — Type templates
- **Why:** a standard tender or product selection should not be typed again. **Risk:** a template change altering past comparisons. **Outcome:** template tables, editing and apply on create.
- **Tests:** copied values are independent afterwards; hidden and inherited types; MCP create with and without the template.
- **Close-out (2027-01-01).** Built; decisions, the access review and checks are in `docs/decisions.md`, "Options comparison: type templates". A template is one column of the type (`comparisons/type_templates.py`) and not tables of its own. For the next phases:
  - **Phase 9:** the type list routes read and write `template` whole, so the editor sends the complete template. In a project, `null` follows the organisation's template and a template with empty `criteria` gives none; the editor needs both choices. The create dialog states what the chosen type brings and offers to leave it out (`apply_template`). A comparison without criteria offers `POST .../apply-template`. Storing a comparison's criteria as its type's template needs no new route: read the criteria, then write the type. Remove the `apply-template` entry from `INTERFACE_GAPS`.
  - **Phase 16:** the bundle carries templates at both levels.
  - **Phase 21:** AI clients read templates and cannot write them. Keep it so, or mark weights an AI client wrote as proposed: a template's weights count as a person's judgement.
  - **Phase 10:** the demo tender can start from the template of Tender evaluation.

### Phase 9 — Frontend: record
- **Why:** reachable and readable. **Risk:** two lists in Decisions that behave differently. **Outcome:** Options comparisons beside Decisions in the navigation, list, record page, create and edit forms with `QuickLinkField` and `TagField`, type administration with templates, settings with the linking switch, the conclude, approve and return dialogs, versions, and the Decision's view of its comparisons. Follows the `frontend-ui` skill.
- **Tests:** Storybook for each component; Playwright for create, start, conclude, approve by a second person, return, create the Decision, reopen with the earlier version still readable, and each sub-component switched off.
- **Close-out (2027-01-01).** Built; decisions, the defects found and the checks are in `docs/decisions.md`, "Options comparison: the screens of the record". For the next phases:
  - **Phase 10:** `ComparisonResult` is the read-only result of the record page and the version page. The matrix replaces it on the record page; the version page keeps it or shows the matrix read-only. The entries left in `interface_declarations.py` of the module are the operations the matrix, evaluator and judging screens answer. The conclude dialog already sets the recommended options.
  - **Phase 10** also adds comparisons to the demo seed, which has none.
  - **Phase 22:** the docs website has no page for options comparisons yet.
  - **Rights (added the same day, Decided by: User).** The comparison and Decision pages offer only what the reader may do: a padlock with its reason on a next step they may not make, and no other control they may not use. The mechanism is `ModuleDefinition.record_rights` and `useRecordRights` (`docs/modules.md` section 4l54). **Phase 10** draws the matrix, weights and scores editable only with the `edit` right, and adds rights for evaluators and moderators to `modules/decisions/rights.py`. **Phase 11** does the same for the other record types.

### Phase 10 — Frontend: matrix and judging
- **Why:** the matrix is where the comparison is done and read; an editor that is slower than a spreadsheet will not be used. **Risk:** a wide table that breaks on long labels or a phone; colour as the only signal. **Outcome:** the matrix with options as columns and criteria as rows, or turned so that options are rows (the default above eight options, and remembered per person), a fixed first column, drawing only the visible part of a large matrix, keyboard entry, and rationale and evidence opened from a cell; adding an option by typing its name as the first action, with supplier, reference, address, files and record as optional details; adding an option or criterion from a record through the shared record picker, including several requirements at once into one criterion and many requirements or Pain Points at once as options, with an existing rating shown beside each; weight entry, ordering with `RowReorder` and pairwise judgement of criteria or options; ranking, ruled-out and incomplete options with their reasons; sensitivity; the notices for changed weights and reassessment; the recommended options in the conclude dialog; for independent scoring, the evaluator list with progress, an evaluator's own scoring view, and the moderation view with spread and agreed scores. Follows the `frontend-ui` skill; any new pattern goes into the style guide. **The demo seed is part of this phase**, so the finished screens can be reviewed with realistic data: `seed_demo_data.py` gains comparisons (architecture elements with a ruled-out option and a Decision; off-the-shelf products with no linked records; a prioritisation weighted in pairs; a tender in moderation with three evaluators; one approved) (**Decided by: User**, who reviews after this phase; moved from Phase 22).
- **Tests:** the demo seed script runs on an empty database and again on the same one; Storybook stories for each component and state, with the long-text stress story; Playwright covering a comparison of an off-the-shelf product, a tender and a linked element against three criteria, one failed mandatory criterion, ranked weights, a trial weight change discarded, concluding with an option not ranked first, and creating the Decision; adding Pain Points, Findings and Enhancement Requests to a comparison through its picker; criteria weighted by pairwise comparison with an inconsistent set shown; prioritising several Pain Points added at once and recommending the first three; and two evaluators scoring separately, neither seeing the other's scores, followed by moderation to a ranking; the browser calculation against the shared fixture.
- **Close-out (2027-01-01).** Built; decisions, the defects found and the checks are in `docs/decisions.md`, "Options comparison: the matrix and judging screens". The User chose tabs on the record page, a dialog for a cell's rationale and evidence, a Save button with a count, and no action on other lists. For the next phases:
  - **Phase 11:** the comparison needed no further record rights: evaluators and moderators are told by the evaluation answer what they may do.
  - **Phase 16:** comments of a comparison already travel in the project bundle.
  - **Phase 22:** the performance generator covers options and scores; the matrix reads one page of option texts at a time and every score once, which is what a budget for 1,500 options should measure.

### Phase 11 — Controls follow the reader's rights on the other record types
- **Why:** the style guide asks for a padlock on a step the reader may not make and no control they may not use. Twelve record types still draw every control and let the server refuse, so the same button means different things on different pages (**Decided by: User**: a phase of its own after Decisions and Options comparisons). **Risk:** a right described differently from the check the route makes, which hides a control from a person who may use it; an organisation-owned record with no project to read the rights from. **Outcome:** Strategies, Guiding Principles, Risks, Pain Points, Open Questions, Personas, Stakeholders, Engagements, Needs, Compliance evidence, Architecture Elements and Connections each declare `record_rights`, every right calling the check its routes call, and their pages use `useRecordRights` for Promote, Edit, attachments, supersession, skipped steps and the rows of the actions menu. Their lists offer "New ..." only to a person who may create (`useMayCreateRecord`).
- **Also:** the rights route gains its organisation counterpart for records the organisation owns; Actions, diagrams, state machines, baselines and the confidential mark of a picture (shown to every reader, allowed to the uploader and project managers) are checked and brought into line where they differ; a registered type with a record page and no provider fails a test unless it gives a reason.
- **Tests:** per type, what the route states against what each operation allows, for a holder, an owner and a plain member; a story of each page for a reader without rights; Playwright per module for a reader (padlock, no control) and for a person holding one right.
- **Close-out (2027-01-02):** done for the twelve types, Actions, diagrams and state machine diagrams. Account in `docs/decisions.md`, "What a reader may do to a record: every record type"; mechanism in `docs/modules.md` section 4l54. No migration. A later phase that adds a control to the comparison page checks it with `expectReadOnlyRecord` (`tests/playwright/tests/modules/recordRights.ts`).

### Phase 12 — Criterion types
- **Review items (2027-01-02, Decided by: User):** mandatory means that a criterion has to be met, not that it cannot be weighted; "mandatory criteria" as a kind of their own are removed, and a criterion has a type instead, such as Pass or Fail, Scale and Text.
- **Cause:** one field (`kind`: mandatory or weighted) decides how a criterion is judged, whether failing rules an option out, and whether it counts toward the total. "At least 3 of 5, and better is worth more" needs two criteria for one subject, and a fact about an option (its licence model, where it is hosted) has no place in the matrix.
- **Why:** how a criterion is judged and what follows from it are separate choices. **Risk:** the same subject entered twice, with a pass that contradicts its score; facts kept outside the comparison. **Outcome:** `kind` is replaced by a **type**, which decides what a cell holds and which settings the criterion offers:

| Type | A cell holds | Weight | When it is mandatory |
|------|--------------|--------|----------------------|
| Scale | A score, entered or derived from comparing the options in pairs | Yes | A **mandatory minimum** score; an option below it is ruled out |
| Pass or Fail | Pass, Fail or Not assessed; Pass counts as the highest score and Fail as the lowest | Yes | An option that fails is ruled out |
| Text | A text in Markdown, for information | No | It has to be filled in; the option is incomplete until then |

  - **Mandatory is a setting that any criterion can have** (**Decided by: User**), and not a type. What it means follows from the type, as above, and the criterion that rules an option out is named. A criterion made from an approved requirement or decision starts as a mandatory Pass or Fail.
  - **Text never enters the total** and an empty one makes an option incomplete only where the criterion is mandatory, because words give no number to calculate with. To judge a text, use a Scale criterion and give the text as its rationale. The cell shows the text shortened and plain; it is edited in the dialog.
  - **Changing the type** of a criterion that has values says how many are removed and asks first.
- **Limit to explain on the screen:** a weight on a mandatory Pass or Fail criterion never changes the order, because every option still ranked has passed it. It is permitted, starts without a weight, and its help says so.
- **Answers (2027-01-02, Decided by: User):**
  - A Scale criterion compared in pairs may have a mandatory minimum. Its help says that such scores are relative to the best option.
  - With independent evaluators, who gives a Text is chosen for each criterion: entered once by those who edit the comparison and never sealed (the default), or given by each evaluator, sealed and then agreed. A minimum is checked against the agreed score.
  - A **Number** type with a unit is added now. Mandatory means that it has to be filled in. It was for information only until Phase 14 let it count.
- **Scope:** the calculation on the server and in the browser with their shared cases, sensitivity, weighting by order and in pairs, evaluators and moderation, AI proposals, versions, type templates, copies, export and import, search, the criterion form, demonstration data. The text column is declared as Markdown. Nothing is released, so the migration that creates the tables is edited and no value is converted; a local database must be reset. It stands before the reports so that they are written once. Section 3.2 and decision M6 are updated in the same change, and the gap analysis plan, which reuses the shared parts, is checked.
- **Tests:** shared cases for each type with and without a weight, and mandatory or not; a score at, below and above the minimum; a missing score is incomplete and not ruled out; an empty text changes nothing unless it is mandatory; the order unchanged by a weight on a mandatory Pass or Fail criterion; a change of type with values; round trip of a template, a version and the bundle; Playwright for a comparison that uses all three types, with one option ruled out by a minimum.
- **Close-out (2027-01-02):** done. Account in `docs/decisions.md`, "Options comparison: criterion types". Migration `0261` was edited, so a local database that has it must be reset. Phase 16 writes the bundle, and carries the six criterion settings and the four value columns. Phase 21 describes the types in the MCP tools.

### Phase 13 — Enforced criteria of a comparison type
- **Review item (2027-01-02, Decided by: User):** a comparison type can enforce criteria on its comparisons, which is separate from a criterion being mandatory for the options.
- **Cause:** a type's template is copied once. Its criteria can then be changed or deleted, left out when the comparison is created, or missing because the type was chosen later, and a project can replace the organisation's template.
- **Why:** an organisation that requires every tender to be judged on, for example, data location needs more than a suggestion. **Risk:** a required criterion is removed without anyone noticing, and the comparison is approved without it. **Outcome:**
  - Each criterion of a type's template can be **Enforced**. The word differs from Mandatory on purpose: *enforced* is a rule for the comparison (the criterion has to be in it), *mandatory* is a rule for the options (they have to meet it). A criterion can be either, both or neither.
  - In a comparison, an enforced criterion cannot be deleted, and its name, type, mandatory setting and minimum cannot be changed. It is marked with the type it comes from, and each unavailable control says why. Its weight, description and order stay open.
  - It is always added: when a comparison is created without the template, by import, through MCP, or when the type is changed later. The same check serves every route.
  - A comparison cannot be concluded while an enforced criterion of its type is missing, which covers a criterion enforced after the comparison was created. The message names it and offers to add it. Nothing is added to an existing comparison without a person's action, and a concluded comparison or a kept version never changes.
- **Answers (2027-01-02, Decided by: User):**
  - A project may not drop a criterion that the organisation enforces. Its own template keeps it and can add more; hiding the type stays possible.
  - The weight stays open.
  - An enforced criterion that is changed later is treated as a missing one: a comparison in progress says what differs and is not concluded until a person applies it.
  - A comparison sets a default scale, and a criterion can use a scale of its own. That is Phase 14.
- **Scope:** the template stored with the type, its editor and API, the check in the comparison's own write path, the conclusion check, copies, the bundles and module setup files of both levels, audit of a change to what is enforced, demonstration data. Changing what is enforced needs the right to manage the types, as the template does today. Section 3.8 is updated in the same change.
- **Tests:** each way to create or change a comparison keeps the criterion (API, import, MCP, copy, change of type); delete and a change of a fixed field refused on every route; conclusion refused and then permitted; a criterion enforced later leaves existing comparisons as they are until conclusion; the organisation's enforced criterion under a project's own template and in a child project; Playwright for enforcing a criterion on a type and seeing it locked in a comparison.
- **Close-out (2027-01-02):** done. Account in `docs/decisions.md`, "Options comparison: enforced criteria". No migration. Decisions has no module setup file (only Traceability & Governance has one), so nothing was added there; the template travels in both bundles. Phase 15 checks an enforced criterion in its round, Phase 18 carries the padlock and the unavailable Delete to the Setup tab, and Phase 21 adds the remaining tools (`decisions_apply_enforced_criteria` exists).

### Phase 14 — Own scale for a criterion, and numbers that count
- **Enhancement (2027-01-02, Decided by: User):** a comparison sets the default scale, and a criterion can use its own. While confirming it, the User added that a Number can count toward the total and that the scores of a pass and a fail are adjustable, all built in this phase.
- **Cause:** the scale belongs to the comparison, so every Scale criterion is scored on the same one, and a price or a mass has to be turned into a score outside the product.
- **Why:** a score people already know in its own scale, and a number they already have, should be entered as they are. **Risk:** a total that adds scores of different scales favours the criterion with the longest one; a minimum or a spread read on the wrong scale; a ruled-out option that sets the other scores without anyone noticing. **Outcome:**
  - A criterion that gives a score follows the comparison's default or has its own lowest and highest score. A change of the default reaches only those that follow it.
  - Each score enters the total by its place on its own scale, so a criterion's share of the weight means the same whatever its scale is.
  - The minimum score, the meanings of the ends and the difference to discuss are read on the criterion's scale. The difference to discuss is stated for the default scale and applies in proportion.
  - A template can carry all of it; an enforced Scale criterion fixes its scale.
  - The matrix, the criterion form, the evaluators' and moderation views show the scale where it is not the default.
- **Answers (2027-01-02, Decided by: User):**
  - Changing the scale of a criterion that has scores asks each time: **convert** (4 of 1 to 5 becomes 7.75 of 1 to 10) or **keep** (refused while a score is outside the new scale).
  - A total reads `3.8 / 5 (76%)`: score, highest possible score, percentage.
  - Scores from pairs count by their share of the best option; an own scale changes only how they are shown.
  - A weighted **Number** becomes a score by **ranges**, **in proportion** between two numbers, or by **order** among the options (best, worst, all others; equal numbers get equal scores). Without a weight it stays information.
  - Order counts every option, ruled-out ones included and clearly marked. Results hide ruled-out options by default behind **Show ruled-out options**; the matrix always shows them.
  - A pass scores the highest and a fail the lowest unless the criterion says otherwise.
- **Scope:** columns on the criterion (the unreleased migration is edited, so a local database must be reset), the calculation on the server and in the browser with their shared cases, sensitivity, moderation, versions, templates, copies, export and import, the Decision draft, demonstration data. It stands before the rounds because it changes how a total is calculated.
- **Close-out (2027-01-02):** done. Account in `docs/decisions.md`, "Options comparison: scales and numbers that count". Migration `0261` was edited, so a local database that has it must be reset. Phase 16 carries the new criterion settings through the reports and the full round trip, Phase 19 keeps the ruled-out marks, and Phase 21 describes `number_scoring` and `existing_scores` in its tools.

### Phase 15 — Comparison rounds: rules and API
- **Enhancement (2027-01-02, suggested by the User; the design below is by the Agent and needs the User's sign-off before building):** a comparison can have rounds: an initial comparison, then further ones, and in each an option can be ruled out.
- **Why:** choices are often made in steps: many options checked against a few criteria, then a shortlist judged in depth. **Risk:** without rounds, every option has to be scored on every criterion or shows as incomplete, or people start a second comparison and lose why the others were dropped. **Outcome:**

```mermaid
flowchart LR
    R1["Round 1: Screening<br/>12 options, 4 criteria"] -- "closed: 4 go on,<br/>8 ruled out with a reason" --> R2["Round 2: Detailed<br/>4 options, 10 criteria"]
    R2 -- "closed: 2 go on" --> R3["Round 3: Demonstration<br/>2 options"]
    R3 --> C["Concluded"]
```

  Read from left to right: closing a round keeps its result unchanged and decides which options go on.

  - **One round is the default.** A comparison that does not use rounds looks and works as it does without them.
  - **A criterion belongs to the round it is first used in.** A later round has its own criteria and can carry earlier ones over, with their scores, which may then be changed. Its total counts the criteria it uses.
  - **Closing a round** lists every option as going on or ruled out. Options that failed a mandatory criterion are suggested as ruled out; a person decides, and gives a reason for ruling out an option that did not fail one. The round is kept unchanged through the versions that a conclusion already stores.
  - **An option can also be ruled out during a round,** with a reason, in a comparison of one round too. It stays visible with its round and reason, needs no further scores and has no rank. It can be brought back with a reason. Each of these is audited.
  - **Independent scoring runs per round:** evaluators, sealing, opening and moderation start again, and a round cannot be closed while scores are sealed or not agreed.
  - **Conclusion and approval** stay once for the whole comparison. A type's template can name its rounds and their criteria, and an enforced criterion is checked in its round.
- **To confirm with the user before building:**
  - The word. Recommended: "Round", as in tendering; "Stage" already means a project stage. The gap analysis plan uses "round" for repeating a whole analysis later, which is not built, so that one would be renamed.
  - Whether a later round starts from its own criteria only (recommended, with carrying over as a choice) or always adds to the earlier total.
  - Whether the last closed round can be reopened with a reason (recommended: yes, until the next one has scores).
  - Staged disclosure of prices stays left out (M13): a price criterion can wait for a later round, but a price in a file of the option is readable from the start.
- **Scope:** tables (the unreleased migration is edited), ranking and sensitivity per round, evaluators, versions, templates, copies, export and import, audit, rights. It stands before the reports so that they show rounds from the start. No later phase depends on it except its screens, so both can move to a plan of their own if the User prefers to release sooner.
- **Tests:** a comparison of one round gives the same answers as before; three rounds with options dropped in each; a carried score changed later leaves the closed round as it was; an option ruled out and brought back; sealed scores of one round never shown through another; closing refused with sealed or open scores; the statement count does not grow with the number of rounds or options.

### Phase 16 — Bundle round trip, reports, notifications
- **Scope:** each phase that first writes a table adds its export and import (**Decided by: User**); this phase checks the whole and adds what crosses the parts.
- **Why:** a comparison must survive a move and be readable outside the product. **Risk:** sealed scores exported; references lost. **Outcome:** options, criteria, weights, judgements with their basis, scores, conclusion, versions, types with templates and hidden defaults; record references by portable key in `import_late`; files through the bundle mechanism; sealed scores left out, which the export states. Reports: **Options comparison** (matrix, weights with method and consistency, ranking, ruled-out options, sensitivity, spread once opened, unconfirmed proposals, recommendation, and the version with its status, approver and date, so that it can be issued on its own) and **Comparison register**. Notifications: added as an evaluator, all evaluators submitted, due soon, overdue, concluded (to those who may approve, where approval is on), approved, returned, needs reassessment.
- **Tests:** round trip at both levels; an unresolved reference keeps its label; one test per report; recipients with access only.

### Phase 17 — Consistent notices
- **Review item (2027-01-02, Decided by: User):** on the Result tab, two warnings in one stack look different: "The result is provisional…" is a plain line, and "Values proposed by AI" has a bold heading with text below it.
- **Cause:** `title` is optional on `Notice` and the style guide gives no rule for using it. 28 notices have a heading and 43 do not, in 45 files. The two warnings also repeat each other: a result is provisional only because of proposed values or a moderation still open, and each already has its own notice.
- **Why:** notices of equal weight should look equal. **Risk:** a reader takes the bold notice as the more serious one, and repeated warnings are read by nobody. **Outcome:**
  - On the Result tab, the notice that gives the cause (proposed values, scores not agreed) also says that the result is provisional; the general notice shows only where no cause is shown, such as a kept version.
  - "Pattern: standing notice" states when a notice has a heading, and every notice in the product follows it, core and modules.
  - `scripts/check_notices.py` fails for a notice that does not.
- **To confirm with the user before building:** the heading rule. Recommended: every notice has a short heading with its text below, which is one rule a script can check; the cost is one more line on the 43 short notices. Alternative: a heading only where a notice has an action or can show beside another, which is more compact and cannot be checked reliably.
- **Tests:** stories of the Result tab with proposed values, with scores not agreed, with both, and of a kept version, each showing the provisional state once; the updated check and `backend/tests/test_notices.py`; the Playwright specification of the Result tab; specifications and stories that match the text of a changed notice.

### Phase 18 — One setup tab
- **Review items (2027-01-02, Decided by: User):** on the Weights tab, the copy of the result is not needed, because the result has its own tab; mandatory and weighted criteria belong in one table, as the matrix already shows them together; adding criteria could move from the matrix to this tab, which then becomes the setup, now spread over several tabs. From the review of the matrix: the add controls take a row of their own, and "Add from records…" does not say that it adds options.
- **Why:** setting up a comparison and scoring it are different work, often by different people. **Risk:** a criterion added on one tab and weighted on another is left without a weight; a control that adds an option is taken for one that adds a criterion. **Outcome:** the Weights tab becomes **Setup**, the one place that defines what is compared and how:
  - **Options:** a table with search and paging (up to 1,500), with **Add option** and, as its second choice, **Options from records…**; edit, order and delete in the row. Adding several options one after another stays quick.
  - **Criteria:** one table of every criterion, **Add criterion…**, and its weight, place in the order of importance or comparison in pairs in the same table. Its type and whether it is mandatory (with the minimum score) are columns (Phase 12). "—" stands only for a criterion without a weight, which a Text criterion always is.
  - **Scoring:** the scale, the weighting method and who scores, now behind a settings button on two tabs.
  - **No copy of the result.** While weights are changed and not saved, one notice names the options whose rank would change ("HangarLog Cloud: rank 2, was 1"), or says that no rank changes, because a change must be seen before it is saved (an earlier decision of the User). Nothing is shown otherwise.
  - The page opens on Setup while the comparison has no options or no criteria, and an empty matrix links to it. The address of the tab is renamed without a redirect, because it is not released. Evaluators keep their own tab.
- **To confirm with the user before building:** the name. Recommended: "Setup". "Options" already means the things being compared, so a tab of that name holding the criteria and weights would mislead.
- **Changes earlier decisions:** the tabs of the record page, where it opens first, and adding an option by typing its name above the matrix. "Pattern: evaluation matrix" and `docs/decisions.md` are updated in the same change.
- **Tests:** stories of the tab for each weighting method, with every criterion type, with no weighted criterion, empty, read-only, with long text and with many options; the notice with and without a changed rank, and none while scores are sealed; Playwright for setting up a comparison on this tab alone, then scoring it on the matrix; the existing specifications that add options or criteria on the matrix.

### Phase 19 — Clear evaluation matrix
- **Review item (2027-01-02, Decided by: User):** "Proposed by AI" puts the fields of a row out of line; rows need alternate shading; details should be per row; the details icon differs between cells with and without a rationale; "Add criterion", "Add option" and "Add from records" belong under one button, which also removes a row of controls; the matrix is bland, does not lead the eye and has too many buttons and switches.
- **Cause:** every cell draws a bordered field and a button whatever its state, so a matrix of 4 criteria and 4 options shows 16 fields and 16 buttons of equal weight, and a score of 5 looks like a score of 1. The note stands under the value in a cell centred by height, so the value moves up. "Add from records…" does not say that it adds options.
- **Why:** the matrix is read more often than it is edited, and its main message (where each option is strong or weak, and on what weight) is not visible. **Risk:** a wrong score goes unnoticed, and people return to a spreadsheet. **Outcome:**
  - **Aligned:** values of a row share one line whatever note is under them, and the heading row is no taller than its text. Without a button in each cell the columns are narrower, so more options fit.
  - **Scoring only:** options and criteria are added, ordered and deleted on the Setup tab (Phase 18), so the matrix has no add controls, grips or row menus. A name still opens its option or criterion. "Compare options in pairs", which is scoring, moves to the details of the row.
  - **Details per row:** one button per row, with one icon, opens a dialog with the value, rationale and evidence of each cell in that row. Each rationale still belongs to its own cell in the data. A cell that has one carries a small mark, with words for a screen reader. A row of up to 1,500 options is read a page at a time.
  - **Values first:** a cell shows its value as text and becomes a field on hover, focus or touch.
  - **Emphasis:** the strength of a score is shown by a tint of one colour behind its value, from the theme's variables, always with the number; the first-ranked option and a failed mandatory criterion stand out; a Text criterion has no tint and shows its words shortened; a criterion's share of the weight is drawn as a small bar. Rows have alternate shading, including the fixed first column.
  - **Fewer controls:** Discard shows only while there are changes, and the scoring settings are on the Setup tab. The orientation button and Save remain.
  - The same matrix serves the evaluators' scores and a kept version; sealed scores and totals stay withheld there as they are today.
- **First step, before building:** a mock-up (story) in light and dark, with 4 and with 30 options, for the user's approval, because alternate shading and score tints are used nowhere else in the product. To decide on it:
  - Alternate shading together with score tints, or only one of them; two background colours can compete.
  - Whether the bulk edit grid gets the same shading and text-first cells. Recommended: yes, so that the two grids match.
- **Changes earlier decisions:** the details button and dialog of each cell, and its two icons. "Pattern: evaluation matrix" and `docs/decisions.md` are updated in the same change.
- **Tests:** stories for each state, including a noted cell beside plain ones with the values measured on one line, long text, dark theme, phone and 1,500 options; contrast of every tint; keyboard entry (Tab, Enter, arrows) as before; Playwright for entering and saving scores, and a row's details.

### Phase 20 — Comparison rounds: screens
- **Why:** people need to see where a comparison stands, who is left and why the others went. **Risk:** rounds add controls to screens that Phases 18 and 19 simplify. **Outcome:** nothing is added for a comparison of one round except **Rule out…** for an option. With several, one round selector serves the Setup, Matrix and Result tabs, a closed round is read-only, closing is one dialog that lists the options with their rank and reason, and the Result shows the round in which each option was ruled out.
- **First step, before building:** a mock-up for the User's approval, on the screens as Phases 18 and 19 leave them.
- **Demonstration data is part of this phase (Decided by: User, 2027-01-02),** so the finished screens can be reviewed with realistic rounds. **Why:** the six seeded comparisons have one round each. **Risk:** the round selector, closed rounds and ruled-out options would be reviewed only in stories. **Outcome:** `modules/decisions/comparisons/seed_demo.py` gains, through the API as the others do (the examples: **Agent**; they follow Phase 15 as signed off):
  - **Three rounds, concluded with a Decision:** the flight battery supplier. Screening of eight suppliers on a few criteria, a detailed round of four, and a demonstration round of two. It shows options ruled out by a failed mandatory criterion and by a person with a reason, a criterion carried over with a score changed later, and a ranking that differs between rounds.
  - **Two rounds, the second in progress:** a tender with independent scoring. The first round is moderated and closed; in the second one evaluator has submitted and the others have not, so its scores are sealed beside a readable closed round.
  - **One round with an option ruled out:** the existing fleet maintenance system comparison gains one option ruled out and another ruled out and brought back, each with a reason.
- **Tests:** the demo seed script runs on an empty database and again on the same one, and the seeded comparisons have the rounds, ruled-out options and states listed above; stories for one round, several, a closed one and sealed scores, with long text and on a phone; Playwright from a first round with one option ruled out to a conclusion in the second.

### Phase 21 — MCP tools and skill
- **Why:** AI-assisted judging happens through these tools. **Risk:** an assistant that reveals its proposal while asking. **Outcome:** list, get, create, edit, add options and criteria, set weights by each method, score in bulk, next question, record an answer, evaluators and moderation, conclude, approve and return, create the Decision; guidance describing section 3.5 step by step; both reference generators run.
- **Tests:** `test_mcp_skill_reference.py` passes unchanged.

### Phase 22 — Seeds, performance and docs
- **Why:** the feature must be demonstrable and measured. **Risk:** a slow large matrix found by a user. **Outcome:** the fixed e2e dataset holds the comparisons the browser tests need; perf generator with one comparison of 1,500 options and its budget; a new performance baseline (`perf/run_baseline.sh`), because the published figures include garbage collection pauses that no longer occur; docs website pages with Mermaid diagrams, README, `docs/modules.md`, `docs/solution-architecture.md`, glossary, SOC 2 policy check.
- **Tests:** seed scripts run; `test_perf_dataset.py`; docs build and link check.

### Phase 23 — MCP verification with a fresh AI session
- **Why:** tool tests can pass while a client cannot work out how to call a tool. **Risk:** unusable tools released. **Outcome:** a fresh AI session with no repository context, local seeded data and a temporary token (revoked afterwards) completes plain-language tasks over every tool, including "compare these two products against these requirements, ask me what you need, and tell me how certain the result is". Failures fixed and run again; result per tool in `docs/decisions.md`.

### Phase 24 — Security review
- **Why:** a new approval, linked roles, sealed scores, commercial files and cross-record references. **Risk:** a right gained through linking that nobody intended; a sealed score or an unreadable record disclosed. **Outcome:** the access control policy describes the roles and the linking; identify, verify and remediate review; Dependabot, CodeQL, `pip-audit`, `npm audit`, Bandit, Semgrep, Gitleaks and image scan findings fixed; outcome in `docs/decisions.md`.

### Phase 25 — Local CI test review
- **Why:** the pipeline is expected to pass on its first run. **Risk:** a red pipeline left for the next session. **Outcome:** every runnable job in `.github/workflows/` passes locally before the pull request, each failure fixed at its cause, each skipped job listed with its reason.

## 5. Standing checklist per phase

- A phase that first writes a table ships its export, import and round-trip test (**Decided by: User**).
- One `pytest` run at a time; tests independent of each other.
- No import between modules; core names no module; no plan reference in source.
- Formal wording through label maps; style guide checklist; long text never breaks a layout.
- Users and groups on parity; nested-projects decision recorded for each vocabulary.
- `mypy`, lint, comment-style and doc-link checks at zero.

## 6. Decisions

| # | Question | Decision | Decided by |
|---|----------|----------|------------|
| M1 | Where MCAs live | An extension of the Decisions module | User |
| M2 | Own record or part of a Decision | Own record type with its own switch, on by default | User |
| M3 | Name and code | "Options comparison (MCA)", `MCA-nnn` | User |
| M4 | Lifecycle and approval | Draft, In progress, Concluded, optionally Approved, or Abandoned; reopen with a reason; versions kept | User (approval available; states and versions: Agent) |
| M5 | Permissions | Its own roles, `comparison_lead` and `comparison_approver`, which Decision roles can also carry through a setting | User (names, mapping, default on: Agent) |
| M6 | Criteria and weights | Each criterion has a type and can be mandatory, weighted, both or neither (M15); weights direct, ranked or pairwise; one criterion may cite several records | User |
| M7 | What an option can be | Anything, inside or outside the product, including requirements and Pain Points; nothing written back | User (no write-back: Agent) |
| M8 | Scores | One agreed score per cell, optionally reached through independent, sealed scoring and moderation | User (rules: Agent) |
| M9 | Ranking and recommendation | Informs and never sets; a reason when not the highest ranked | User |
| M10 | Size | No product limit; a configurable server ceiling, 1,500 options by default | User (100 criteria: Agent) |
| M11 | Pairwise comparison | Core engine; partial sets allowed; also weights Pain Point and Enhancement Request models | User (rules: Agent) |
| M12 | AI-assisted judging | Through MCP; proposals marked and provisional until confirmed | User (marking: Agent) |
| M13 | Left out | Conflict-of-interest declarations, evaluator weighting, staged price disclosure | User |
| M14 | Alternatives in Module 6 | Ordinary Designs with an Active marker, which a comparison can name like any record; no second matrix; the connection is optional | User |
| M15 | Criterion types | A criterion has a type (Scale, Pass or Fail, Text, Number); mandatory and weight are settings, and a Scale, also one compared in pairs, can have a mandatory minimum. Who gives a Text or Number is set for each criterion. Built in Phase 12; a Number with a weight counts since Phase 14 | User (2027-01-02; Text outside the total and what mandatory means for a Text or Number: Agent) |
| M16 | Enforced criteria | A comparison type can enforce criteria on its comparisons. A project cannot drop its organisation's, the weight stays open, and a later change is applied by a person before the conclusion. Built in Phase 13 | User (2027-01-02; recognised by name, scales: Agent) |
| M17 | Rounds | A comparison can have several rounds, and an option can be ruled out in each; Phases 15 and 20 | Suggested by the User (2027-01-02); design by the Agent, sign-off open |
| M18 | Own scale | A comparison sets a default scale and a criterion can use its own; the scores are converted or kept as the person chooses when a scale changes. Built in Phase 14 | User (2027-01-02; the calculation: Agent) |
| M19 | Numbers, passes and ruled-out options | A Number can count by ranges, in proportion or by order; the scores of a pass and a fail are adjustable; order counts ruled-out options, which results hide by default. Built in Phase 14 | User (2027-01-02) |

## 7. Risks

| Risk | Mitigation |
|------|------------|
| A total hides a failed must-have | Mandatory criteria rule an option out |
| An approved comparison read as an approved Decision | Wording, no effect on the Decision, separate approval |
| Linking gives more rights than intended | One direction, shown on the member list, audited, can be switched off |
| Weights adjusted to favour an option | Changes audited and shown; sensitivity; report |
| Out of date as requirements change | Needs reassessment mark and notification |
| Sealed scores disclosed early | One read function; tests per path and role in Phase 5 |
| Scoring waits on an absent evaluator | Early opening or withdrawal with a reason |
| An AI's view read as people's judgement | Basis on every value, provisional label, confirmation |
| Partial judgements give a false order | Count shown, "Close" neighbours marked, conflicts named |
| A comparison discloses a record the reader may not open | Same resolution as the Links panel; Phase 24 |
| Sensitive tenders visible to the whole project | Stated on the create form; restricted project until participants-only access exists |
| Shared parts do not fit gap analysis | Checked against that plan in Phase 2 |

When the table reads 26/26: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py` (see `CLAUDE.md` "Plan Lifecycle").
