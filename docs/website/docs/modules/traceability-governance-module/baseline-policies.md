---
sidebar_position: 54
---

# Baseline policies

A **baseline policy** is a set of checks that must pass before a baseline is taken and, if chosen, before a record is approved or moves forward along its status path. Without a policy no check runs.

| Project admin: Baseline policy |
| --- |
| Checks and required fields in force for the Falcon-3 Inspection Drone project, each naming the profile or the project that supplies it |
| ![Baseline policy page with the Checks in force table (Required approvals from Regulated programmes; Required fields from Regulated programmes and This project), the Required fields in force table (Description from the profile, Owner from the project) and the project's own policy form](../../../static/img/screenshots/governance-baseline-policy.png) |

## When the checks run

A check runs before either kind of baseline, as the policy chooses:

| Kind | When | Default |
| --- | --- | --- |
| **Stage baseline** | A stage enters a locked status | On |
| **Manual baseline** | A person takes a baseline without a stage | Off, because a manual baseline approves and locks nothing |

A failing check refuses the **whole** baseline. The refusal lists every record and check at fault, and nothing is approved, locked or stored.

```mermaid
flowchart TD
    B["Stage enters a locked status, or a manual baseline is taken"] --> P{"Does the policy enable checks for this kind?"}
    P -->|no| W["Write the baseline as before"]
    P -->|yes| C["Capture the records once"]
    C --> K["Run each enabled check over the records the baseline would hold"]
    K --> F{"Any failure?"}
    F -->|no| W
    F -->|yes| R["Refuse the whole baseline, listing every failure<br/>Nothing is approved, locked or stored"]
```

## Checking approvals

**Check record approvals** also runs the policy's checks when a record is approved. A failing check refuses the approval, names what is wrong and changes nothing.

| Value | The checks also run |
| --- | --- |
| **Off** (default) | Never on an approval |
| **Manual approvals only** | When a person approves one record, including through a change request |
| **Automated approvals only** | When a stage is approved automatically at its review deadline |
| **Manual and automated approvals** | In both cases |

A stage approved at its review deadline is also checked whenever **Stage baseline** is selected. A policy may select approvals with no kind of baseline.

```mermaid
flowchart TD
    A{"What is being approved?"}
    A -->|"a person approves a record"| M{"Manual approvals checked?"}
    A -->|"review deadline approves a stage"| U{"Stage baseline selected, or<br/>automated approvals checked?"}
    M -->|yes| C["Run the checks"]
    M -->|no| OK["Approve"]
    U -->|yes| C
    U -->|no| OK
    C -->|pass| OK
    C -->|fail| NO["Refuse; nothing changes"]
```

## Checking status changes

**Check forward status changes** runs the policy's **Required fields** check before a record moves forward along its status path, such as submitting a draft for review or approving it. A refusal names each blank field and changes nothing.

| Move | Checked |
| --- | --- |
| Forward along the status path (submit, approve, activate) | Yes |
| Saving a draft or editing a record that stays in its status | No |
| Backward along the path (revert) or to a status off the path (reject, withdraw, retire) | No |

A [stage baseline](../../core-features/stages-and-baselining.md) judges every requirement it would approve before approving the first, so a refusal approves none of them. A policy may select forward status changes with no kind of baseline and no approval check.

```mermaid
flowchart TD
    M["A record moves to another status"] --> F{"Forward along the status path?"}
    F -->|no| OK["Move"]
    F -->|yes| P{"Does a policy check status changes,<br/>with the Required fields check enabled?"}
    P -->|no| OK
    P -->|yes| C["Check every field the record's type, and its kind, requires"]
    C -->|all filled| OK
    C -->|any blank| NO["Refuse, naming each blank field; nothing changes"]
```

## The checks

| Check | Passes when |
| --- | --- |
| **Required fields** | Every record of a chosen type has each chosen field filled. A field is any column of the type's list, so a project's custom fields are included. |
| **Required approvals** | A stage baseline: the person taking it may approve Requirements, and approval separation lets them approve each draft they created, because the stage baseline is itself the approval. A manual baseline: the Requirements are already approved. Either kind: every other record it holds whose type needs approval, such as an options comparison, is already in a state that counts as approved. It does not judge the approval being made. |
| **Traceability rules** | Every record meets every **Blocking** [traceability rule](./traceability-rules.md) that applies to it, using links a person added or confirmed. |

A module can register further checks, which then appear in the same list with no change to Governance. A check that names record types applies only to them.

```mermaid
flowchart LR
    RF["Required fields"] --> POL
    RA["Required approvals"] --> POL
    MOD["A check registered by another module"] --> POL
    POL["Baseline policy of the project<br/>chooses which checks run"] --> DEC{"Every enabled check passes?"}
    DEC -->|yes| OK["Baseline is taken"]
    DEC -->|no| NO["Baseline is refused with every failure"]
```

## Settings

| Setting | Effect |
| --- | --- |
| **Baselines the checks run before** | Stage baseline, Manual baseline or both. |
| **Check record approvals** | Which approvals the checks also run before. |
| **Check forward status changes** | Whether the Required fields check also runs before a record moves forward. At least one baseline kind, approval value or forward status changes is required. |
| **Notify project managers** | Tells the project managers when a failing check stops the automatic approval of a stage at its review deadline. On by default. |
| **Checks** | Which checks run. |
| **Required fields** | The record type and field each requirement names, optionally **Limited to** one kind of record (a requirement type or a workflow type). A profile accepts any field, and offers a project's fields when a project is chosen. A project accepts only its own. |

A stage that the review-deadline sweep cannot approve because a check fails stays in review and is retried daily. The managers are notified once for each distinct set of failures.

A field limited to a kind is required of records of that kind only, in addition to the fields required of the whole type. A kind that a required field names cannot be renamed or removed while the field is required.

## Required traceability rules

A [traceability rule](./traceability-rules.md) states the links a record is expected to have, at one of three levels. Only **Blocking** rules can refuse anything, and only where the policy enables the **Traceability rules** check; elsewhere a Blocking rule is reported as [not enforced, with the reason](./status-and-enforcement.md#from-status-to-refusal). Rules are set up under **Project Administration → Governance → Traceability rules**, or on the **Rules** tab of a [profile](./profiles.md).

A rule met only by [carried-over links](../../core-features/links-and-traceability.md#carried-over-links) is *inherited*: it fails the check until each link is confirmed or replaced. A record an approved [exception](./exceptions.md) covers passes it.

## What a refusal shows

A refusal is a notice below the page title that stays until it is dismissed, the page changes or another refusal replaces it. It gives the headline, each failed check with the record it concerns, and the **Records in the way**: the linked records that count against a rule (for example a record that is not approved, or a link that has left force), each opening the record. A record the person may not open is counted ("2 more records you cannot open"), never named. The same notice appears when a link is refused as it is made, and the same records are listed under each unmet rule on the record's Traceability card.

## Preview a baseline

**Preview a baseline** at the foot of the page lists the failures that a baseline taken now would be refused over, for a chosen kind of baseline and stage. It writes nothing. It needs **Manage project governance**, because it names the failing records.

A stage baseline holds no requirement of a component that has its own track on that stage, so the preview of that stage does not name those records.

| Preview a baseline |
| --- |
| A stage baseline of the Detailed Design stage would be refused over one requirement with no description |
| ![Preview a baseline section with Stage baseline and Detailed Design chosen, listing the checks that would run and one failure: a requirement whose Description field is required and blank](../../../static/img/screenshots/governance-baseline-preview.png) |

## How policies combine

Checks unite across the profiles that apply and the project's own policy; each keeps its own *kinds*. The page lists every check in force with its source. A project that has no policy of its own uses its nearest ancestor project's.

| Action | Permission |
| --- | --- |
| Set a profile's baseline policy | **Manage organisation governance** |
| Set a project's baseline policy, preview a baseline | **Manage project governance** |
| Read the policy in force | Any project member |

See [Stages and baselining](../../core-features/stages-and-baselining.md) for the baseline itself.
