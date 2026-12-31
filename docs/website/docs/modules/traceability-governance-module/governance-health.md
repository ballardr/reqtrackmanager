---
sidebar_position: 55
---

# Governance health

**Governance health** shows what a project has achieved, in three parts: progress per record type, reviews due, and the results of the baseline checks. It is a tab of the project's [Project status](../../core-features/stages-and-baselining.md#project-status) page, beside **Stages**, and is read by any project member.

```mermaid
flowchart TD
    N["Project navigation: Project status"] --> U{"Does the project use its stages?"}
    U -->|yes| S["Opens the Stages tab"]
    U -->|no| G["Opens the Governance health tab"]
    S <--> G
```

A project uses its stages once it has more than the default stage, or that stage has moved on or has an owner, a review deadline or a schedule, or component statuses are on. Both tabs are always available while Governance health is on. The tooltip on the navigation entry names them.

| Governance health |
| --- |
| Progress, reviews due and check results for the Falcon-3 Inspection Drone project, as a snapshot recomputed on change |
| ![Project status page with the Governance health tab selected, showing a Snapshot on change badge, a Refresh now button and a Categories card listing Requirements, Change requests, Project stages, Decisions, Risks and other types with progress and record counts](../../../static/img/screenshots/governance-health.png) |

## What it shows

| Part | Content |
| --- | --- |
| **Categories** | One row per record type. A type that is completed shows the share at its settled outcome, rounded down so it never shows 100% before the last record (Requirements approved, Decisions approved, Stages in a Closed status); a type that is outstanding shows a count still open (Change requests awaiting a decision, Open Questions). |
| **Reviews due** | The number of records past their review date, for each type with a [review schedule](./review-policies.md). |
| **Inactive records** | For each record type that has an [inactivity threshold](../../core-features/lifecycles.md#inactive-records-reminders-and-automatic-abandon), the records past the reminder threshold and those past the abandon threshold. Absent when no threshold applies. |
| **Baseline checks** | For each enabled [baseline check](./baseline-policies.md) and record type, the records checked, how many fail and the share passing. |

A warning above the figures names each record type that [only named approvers may approve](./lifecycle-and-approval-policies.md#when-nobody-can-approve) and that nobody in the project can approve. It reflects the policy and group membership as they stand, not a stored snapshot.

| Baseline check results |
| --- |
| Required fields fails for one requirement; Required approvals passes |
| ![Baseline checks card showing the status Current and who ran it, then a table of check, record type, records failing and share passing](../../../static/img/screenshots/governance-health-checks.png) |

A module that is on for the project adds its own record types with no change to Governance. With [traceability exceptions](./exceptions.md) on, a category shows how many of the requested and approved exceptions are in force, so what is excepted can be read beside the check results, which pass for excepted records.

## Only what you may read

A person sees only the record types they may view. A missing category is therefore not zero. Health holds numbers and keys, never a record's code or title, so one stored figure serves every viewer. The failing records themselves appear only in the baseline preview, which needs **Manage project governance**.

## Modes

Each project chooses a mode under **Project administration, Governance, Health**, and the organisation sets the default under **Organisation administration, Governance, Health**. The project's own choice wins; a project that has none follows the organisation, and the page says which.

| Mode | How it is produced |
| --- | --- |
| **On demand** | Computed for each viewer when the page opens. Nothing is stored. This is the default. |
| **Snapshot at an interval** | A stored snapshot refreshed every 1, 6, 12 or 24 hours, or every 2, 3, 5, 7, 10 or 14 days. |
| **Snapshot on change** | A stored snapshot recomputed on the first read after a governed record or a governance policy changes. |

```mermaid
flowchart TD
    V["A person opens Governance health"] --> M{"Mode"}
    M -->|On demand| L["Compute now, checks run as the viewer"]
    M -->|Snapshot on change| S{"A governed record changed since the snapshot?"}
    S -->|yes| R["Recompute"]
    S -->|no| T["Show the stored snapshot"]
    M -->|Snapshot at an interval| T
    J["Hourly job"] -->|"Interval has elapsed"| R
    R --> T
    L --> F["Show only the types the viewer may read"]
    T --> F
```

A snapshot is labelled with the time it was taken. **Stale** appears when the stored snapshot is shown because another refresh is still running. **Refresh now** recomputes a snapshot on request, needs **Manage project governance**, and is offered only in a snapshot mode.

## Baseline checks and who runs them

A check lists records through a person's own view, so it is never run as nobody.

- **On demand:** the viewer runs it.
- **In a snapshot:** the project's **check runner** runs it, an active user who holds a role in the project and is chosen in the health settings. The role is checked at every refresh. A group cannot be the runner.
- **With no runner:** the checks run only when a person presses **Refresh now**. Any other refresh carries the last results forward, labelled with who ran them and when.

The check status states which applies: current, carried forward, not run or runner unavailable. A carried-forward result is older than the snapshot and is not a current result.

## Choosing a mode

With baseline checks enabled, on demand runs every check over the records a baseline would hold. It stays within about one second up to **4,000 records** and takes about 9 seconds at 38,000, so the settings page advises a snapshot mode for a larger project with checks. The figures alone, without checks, stay under a second at 38,000 records. See [Sizing and performance](../../installation-deployment/sizing-and-performance.mdx).

| Action | Permission |
| --- | --- |
| Read Governance health | Any project member |
| Change a project's mode, interval or check runner; Refresh now | **Manage project governance** |
| Set the organisation's default mode | **Manage organisation governance** |
