---
sidebar_position: 2
---

# Requirements, versions, and the lifecycle

## Identity vs. version

A requirement's **identity** — its project, component, category, generated ID (e.g. `SW-PERF-014`), creator, and archival state — never changes once created. Everything that *can* change (name, reasoning, description, status, custom field values, and more) lives on a separate, versioned record. Editing a requirement doesn't overwrite anything; it closes the current version and opens a new one, stamped with when it became current.

```mermaid
flowchart LR
    R["Requirement\n(stable identity)"] --> V1["Version 1\nvalid_from → valid_to"]
    R --> V2["Version 2\nvalid_from → valid_to"]
    R --> V3["Version 3 (current)\nvalid_from → open"]
    V1 -. superseded by .-> V2
    V2 -. superseded by .-> V3
```

This gives a simple mental model with a real payoff: you can ask "what did this requirement say on a given date" and get a real answer, because the current version is just the one row with no `valid_to` yet — every prior version is still there, unmodified. Change requests are built the same way, with their own versioned record.

## The lifecycle

A requirement moves through a fixed sequence of statuses: **Draft** → **Under review** → **Approved**, with a **Withdrawn** exit available from Approved and an **Abandoned** exit from Draft or Under review. Each exit asks for a reason, and a requirement is marked **Completed** separately, as an overlay on Approved. A requirement reaches Approved by an authorised person approving it, by an approved change request, or by a project stage being approved, which approves its requirements together (see [Change requests and baselines](./change-requests-and-baselines.md)). Every route applies the same permission, separation and [baseline policy](../modules/traceability-governance-module/baseline-policies.md#checking-approvals) rules.

## Locking

Once a requirement is **Approved** or **Completed**, it is locked: the edit form disables itself, and any further change has to go through a formal change request rather than a silent edit. This is what makes a baseline mean something — "approved" is a real commitment, not a label that can quietly drift. The full mechanics of proposing and approving a change to a locked requirement, plus what happens if someone tries to edit one directly, are covered in [Workflows → Authoring and reviewing requirements](../workflows/authoring-and-reviewing-requirements.md).

## Why it's built this way

A spreadsheet's "latest" tab has no way to answer "what did we actually approve, and when." Splitting identity from version, and locking a requirement once it's approved, makes that question answerable by construction rather than by discipline — nobody has to remember to keep an audit trail, because there is no code path that lets an approved requirement change without one.
