# Usability report: traceability, lifecycle and governance

Method: seventeen tasks in plain words for four roles, each carried out in the running application by a fresh AI session with a browser and no knowledge of the repository (only the task wording and a sign-in). The tester recorded steps, dead ends and missing knowledge, and a machine check read the stored result. The tasks were run before and after the fixes below; each task is now a Playwright specification (`tests/playwright/tests/governance-tasks.spec.ts`, drivers in `governanceTasks/drivers.ts`) that performs the task through the screens and runs the same machine check.

Action counts come from one AI session per task and vary by a few steps between runs; the verdict and the dead ends are what carry the result.

## Results

| Task | Role | Before | After |
| --- | --- | --- | --- |
| M1 Find why a requirement cannot be approved | Member | Pass, 17 actions | Pass, 9 |
| M2 Withdraw a decision and name its successor | Member | Pass, 46 (withdrew, reinstated, linked and withdrew again: the successor was stored and shown nowhere) | Pass, 12 (the outcome line links the successor) |
| M3 Abandon a draft with a reason | Member | Pass, 11 | Pass, 10 |
| M4 Make a link a rule refuses | Member | Fail, 40 (asked for an exception; the note beside the rule said "Not enforced" although the link was refused) | Pass, 24 |
| M5 Find and clear a marked link | Member | Fail, 47 (the person was a stakeholder without the Link permission; the refusal offered a change request that cannot remove a link) | Pass, 12 (project manager); a stakeholder asks the Link holders from the row menu (phase 16c) |
| A1 Approve a record whose linked records are not approved | Approver | Pass, 21 | Pass, 27 |
| A2 Bring back a withdrawn record | Approver | Pass, 10 | Pass, 10 |
| A3 See what a baseline will check before it is created | Approver | Pass, 15 | Pass, 14 |
| P1 Start a project with the modules it needs | Project administrator | Passed on screen; the machine check read the wrong list | Pass, 13 |
| P2 Add a rule and see its effect before saving | Project administrator | Tester saved the rule switched off to read its results (no preview existed); 49 actions | Pass, 25 (Preview results in the form) |
| P3 Set when stale drafts are reminded and abandoned | Project administrator | Pass, 17 | Pass, 11 |
| P4 Find what a profile locks here and why | Project administrator | Pass, 13 | Pass, 12 |
| P5 Find why a module cannot be switched off | Project administrator | Pass, 16 | Pass, 12 |
| G1 Create a profile and choose what it enforces | Governance administrator | Pass, 22 | Pass, 22 |
| G2 Require a module and a configuration check | Governance administrator | Pass, 22 | Pass, 36 |
| G3 Go from a rule to the records it affects | Governance administrator | Pass, 15 (counts only; the records were found through another menu) | Pass, 12 (link from the results) |
| G4 Add an organisation reason for abandoning | Governance administrator | Passed on screen; the machine check was too strict | Pass, 22 |

The checks of P1, P2 and G4 were too strict or read the wrong list; they were corrected before the second run. The tester had completed P1 and G4 each time, and completed P2 only by saving the rule switched off, because no preview existed.

## Findings and what was done

| # | Finding | Task | Action |
| --- | --- | --- | --- |
| 1 | A rule enforced only at approvals refused a link between two drafts, contradicting the rule templates ("drafts may link to drafts"). | M1, A1 | Fixed: the link guard skips an approval-only rule on a record not yet approved. |
| 2 | Withdrawing with a successor stored it but never showed it; the person made a separate Supersedes link. | M2 | Fixed: the outcome line names the successor and links to it. Creating the typed link at withdrawal is 16b. |
| 3 | "Not enforced: the baseline policy does not run the traceability check" read as "nothing stops this" although the link is refused when made. | M4 | Fixed: the note says the rule is not enforced at approvals or baselines and that a breaking link is refused when it is made (`refuses_links` on the rule status). |
| 4 | A rule's effect could only be read after it was live. | P2 | Fixed: Preview results in the New rule and Edit rule forms; the server counts inside a rolled-back savepoint. |
| 5 | The results of a rule were counts with no path to the records. | G3 | Fixed: a link to the record status list of the rule's record type. |
| 6 | A locked setting or a module kept on said what locked it but not who can change it. | P4, P5 | Fixed: both notes say an organisation administrator can change it. Fixed in 16e: the governance overview names the people who can change each setting. |
| 7 | The baseline preview named records by code only, as plain text. | A3 | Fixed: each code links to its record. |
| 8 | The reason's Kind was a text box; the person had to know the seven values. | G4 | Fixed: a select in the organisation and project lists and in the Add dialog (`DefinitionList` takes `options`). |
| 9 | A refused removal said to propose a change request, which cannot remove or confirm a link. | M5 | Message fixed. 16c: the row menu offers Request removal and Request confirmation, sent to the Link holders. |
| 10 | An approval refusal is a toast naming the rule and a count but not the blocking records. | M1, A1 | Fixed in 16d: a notice that stays on the page lists the records in the way, with links (records the person may not open are counted, not named). |
| 11 | Governance settings are spread over Project admin (Profiles, Own profiles, Approval, Review, Link review, Baseline policy, Configuration requirements, Traceability rules, Health) and Lifecycles; profile rows in the project list are not links; End reasons sit in a collapsed section under Projects. | P4, P5, G2, G4 | Fixed in 16e: **Governance overview** is the first page of the group, one table of every setting with its source, lock and who can change it; each row opens the setting; a profile pill opens a read-only view of the profile; End reasons have a row. |
| 12 | A rule condition on Status takes typed text; the allowed values are not offered. | P2 | Fixed in 16f: the value is chosen by label from the record type's states, and "is one of" offers them as a list to tick. |
| 13 | A read-only member opens the record actions menu and finds only Subscribe, with no reason given. | M1 | Noted; the lifecycle track already shows the padlock and reason. |

## Review against the fixed questions

| Question | Verdict |
| --- | --- |
| One term per thing | Withdrawn and Abandoned read the same on the record, the actions menu, the dialogs and the reason lists in every run; Rejected and Completed were not exercised by the tasks. "Rule" (traceability), "check" (baseline), "policy" (a project's settings of one kind) and "profile" (an organisation bundle) were used correctly by the testers without help; the one misreading was "Not enforced" (finding 3). |
| One place to start, with each setting's source and lock | Met: the Governance overview lists every setting with its source, lock and the people who can change it, and a profile named on a row opens the profile (findings 6 and 11, 16e). |
| A refusal names the rule, the blocking record and the way forward, with links | Met: link-time refusals name the rule, the limit and the way forward; approval refusals name the rule and list the blocking records with links (finding 10, 16d); removal refusals name the Link permission and the row offers a request to its holders (finding 9, 16c). |
| A preview of effect before a rule, profile or policy is saved | Met for baselines (Preview a baseline), policy files (import preview) and now rules (finding 4). A profile has an Effect on projects table on its overview. |
| State, padlocks and reasons visible without opening a dialog | Met for lifecycle steps (padlock with reason), locked settings and modules kept on. |
| Empty states say what to do next | Met on the rules list and the profile list in every run; the read-only member's empty actions menu is finding 13. |
| One path from a problem to its cause and from a rule to its records | Met after findings 5 and 7: record to rule (Traceability card), rule to records (Show results, link), baseline failure to record (code link). |

## Which screen answers which governance question

```mermaid
flowchart LR
  subgraph Q[Question]
    q1[Why can this record not be approved?]
    q2[What will a baseline check, and would it pass?]
    q3[What would this rule affect?]
    q4[Which records break this rule?]
    q5[What locks this setting, and who can change it?]
    q6[Which profile applies, and what does it enforce?]
    q7[Which links need review?]
    q8[When are idle drafts reminded and abandoned?]
    q9[Which reasons end a record?]
  end
  subgraph S[Screen]
    s1[Record page: Traceability card, lifecycle track, Links panel]
    s2[Project admin, Governance, Baseline policy: Preview a baseline]
    s3[New rule or Edit rule: Preview results]
    s4[Traceability, Coverage: rule Show results, then record status]
    s5[The setting itself: lock note, source pill]
    s6[Project admin, Governance, Profiles; Organisation settings, Governance, Profiles]
    s7[Record page banner Review links, Links panel marks]
    s8[Project admin, Lifecycles; profile Lifecycle tab]
    s9[Organisation settings, Projects, End reasons; Project admin, Fields and actions]
  end
  q1 --> s1
  q2 --> s2
  q3 --> s3
  q4 --> s4
  q5 --> s5
  q5 --> s6
  q6 --> s6
  q7 --> s7
  q8 --> s8
  q9 --> s9
```

## Phases opened by this review

| Phase | Change | Decided by |
| --- | --- | --- |
| 16b | Withdrawing with Replaced by also creates (or reuses) the typed Supersedes link, so the replacement is recorded once and appears in the Links panel of both records. | User |
| 16c | A person without the Link permission can ask for a link on an approved record to be removed or confirmed: a request to the Link holders, and a change request that removes a link to any kind of record. | User |
| 16d | An approval refusal lists the blocking records with links, as a notice that stays on the page, shared by every refusal. | User |
| 16e | One governance starting page listing every governance setting with its source and lock and the people who can change it; profile rows open the profile; End reasons reachable from it. | User |
| 16f | A rule condition on Status (and any property with a closed set) offers the allowed values, with their labels. | Agent |
