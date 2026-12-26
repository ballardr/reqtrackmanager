---
sidebar_position: 52
---

# Lifecycle and approval policies

A **lifecycle policy** controls which states a record passes through. An **approval policy** controls who may approve a record. Both extend settings that already exist; neither replaces a record type's own rules.

## Lifecycle policy

A profile can set three things for the projects it applies to. They are edited under **Lifecycle** on the **Lifecycle and review** tab of a [profile](./profiles.md).

| Setting | Effect |
| --- | --- |
| **Required states** | An optional state of a record type that every project must keep. The project cannot turn it off. Only an optional state can be required; a start state, an end state and an approval state are never optional. |
| **Inactivity thresholds** | The days without activity after which a draft or a record under review is reminded about and, optionally, abandoned automatically. A project can shorten a threshold but not lengthen it. See [Inactive records](../../core-features/lifecycles.md#inactive-records-reminders-and-automatic-abandon). |
| **Forbid skipping steps** | No record in the project can [skip steps](../../core-features/lifecycles.md#skipping-steps-on-one-record), whatever the project's own switch says. |
| **Required stage workflow** | New stages of the project start in the named organisation [stage workflow](../../core-features/stages-and-baselining.md). |

A required stage workflow has two modes:

| Mode | Effect |
| --- | --- |
| Start new stages in it | The project may still use its other workflows. |
| Start new stages in it and allow only the named workflows | The project may use only the workflows its profiles name. |

In both modes the project cannot hide the required workflow, existing stages are not moved, and the organisation cannot delete a workflow that a profile requires.

The project's own **Project administration, Lifecycles** page is where its optional states are turned off. It shows the badge *Required by governance profile* with the profile's name on each state a profile requires, and *Not allowed by governance profile* beside the skip switch when a profile forbids skipping. A project's lifecycle policy is therefore read in the existing [Lifecycles](../../core-features/lifecycles.md) page, not on a second Governance screen.

A required state unites with the states the organisation requires under **Organisation administration, Lifecycles**; no source relaxes another. A project exempt from the organisation's requirement is still bound by an Enforced profile, and an exemption from a profile lifts only that profile.

## Approval policy

A policy has one general row, **All record types**, which applies to every record type with an approval step and no row of its own. **Add record type** gives a type its own row; that row replaces the general one for the type, and **Remove record type row** returns the type to the general row. The general row cannot be limited to one type of record. **Required states** have no general row, because the states differ between types: the table lists only the types added.

| Organisation admin: a profile's Approval tab | Project admin: Approval policy |
| --- | --- |
| Approvers and rule for each record type | The policy that applies, with its source |
| ![The Approval tab of a profile listing the record types with their approvers, rule and a row menu](../../../static/img/screenshots/governance-profile-approval.png) | ![The Approval policy page of the Falcon-3 Inspection Drone project listing each record type with its effective approvers, rule and source](../../../static/img/screenshots/governance-project-approval.png) |


Each record type with an approval step has a default rule for who may approve: Requirements and Change requests need a project manager, a Decision needs the permission of its type, a Risk acceptance needs the Risk Acceptor role, and so on. An approval policy names further **roles** and **groups**, and follows one of two rules:

| Rule | Who may approve |
| --- | --- |
| **May also approve** (the default) | Whoever the record type already admits, and everyone the policy names. |
| **Only these may approve** | Only the people the policy names. The record type's own approvers, project managers included, lose the right unless they are named. |

```mermaid
flowchart TD
    A["A person approves a record"] --> O{"Does any source say<br/>only these may approve?"}
    O -->|yes| N{"Named by one of<br/>those sources?"}
    N -->|yes| OK["Admitted"]
    N -->|no| NO["Refused, naming who may approve"]
    O -->|no| D{"The record type's own rule<br/>or approve permission admits them?"}
    D -->|yes| OK
    D -->|no| P{"Named by the policy?"}
    P -->|yes| OK
    P -->|no| NO2["Refused, with the record type's own message"]
    OK --> S["Then: approval separation, the AI approval setting, the record lock"]
```

### What a policy can name

- **Roles:** a project role, a role contributed by a module, or a custom role. A person holds a role directly or through a group; a role merely composed into a wider one does not count, so an administrator is not admitted by a role they only inherit elsewhere. A role of a module that is off for the project admits nobody.
- **Groups:** an organisation group; in a project's own policy, a project group; in a profile, one of the groups the profile [requires](./required-groups.md). Members of nested groups count.
- **Never individual people.** Approval must not depend on one account.

A project manager who manages a project group's members thereby controls who approves through it. Naming an organisation group avoids this. A group named by a policy cannot be deleted until it is removed from the policy.

### How sources combine

Profiles, the project's own policy and (when the project has none of its own) the nearest ancestor's are combined for each record type:

- With no **Only these may approve**, the approvers of every source are added together.
- With one or more, the approvers are those of the sources that say so, together. Sources that only add are ignored, so a project cannot widen an organisation's restriction.

The Approval policy page lists an **All record types** row, followed by the record types that have a row of their own, the **effective approvers**, their **source**, the **rule** and who set it. An ignored approver is marked. A person with **Manage project governance** selects **Edit approvers** on a row. Leaving the value unset follows the nearest ancestor project; a policy that names nobody stops the ancestor's applying, but never removes anything a profile names.

### Limiting a policy to one type of record

A policy may be limited to one type of a record type: a requirement type, a decision type or a workflow type. Select **Add approvers limited to one Requirement type** on the record type's row, choose the type under **Limited to** and name the approvers. The row appears under its record type.

- For a record of that type, the row for the type applies in place of the policy for the whole record type, within the same source. A record of any other type follows the policy for the whole record type.
- Sources combine as above. A row for one type never relaxes a restriction another source sets, and an Enforced profile is never relaxed.
- A change request is judged under the type of the requirement it changes. A baseline check of required approvals judges each requirement under its own type.
- Moving a locked stage reads the policy for the whole record type only, because it concerns no single record.
- A type that a policy names cannot be renamed, deleted or hidden until the policy for it is removed. It can be disabled.
- A project's policy for a type that its list no longer offers is marked **Type no longer in the list** and applies to no record.

```mermaid
flowchart LR
    R["Record of type T"] --> A{"This source has a row<br/>limited to T?"}
    A -->|yes| U["Use that row"]
    A -->|no| W["Use the row for the whole record type"]
    U --> M["Merge with the other sources"]
    W --> M
```

### Where a restriction applies

- Every approval action of the record type, in the application, the API and the MCP server. A record page offers approval only to those who may use it, and otherwise states who may.
- **Stages and component tracks** (Requirements): only the named approvers may move into or out of a locked status. Managing the project or owning the track is not enough.
- **Review deadlines** (Requirements): a stage is not approved automatically. It stays in review and the project managers are told who may move it.
- **Change requests** (Requirements): approving one also needs a named approver of requirements, unless the policy's **Change requests also need one of these approvers** is cleared. Rejecting is unaffected.
- **Traceability exceptions** to an Enforced rule need both the organisation's authority and, where restricted, to be named.

The server administrator role admits nobody to any approval.

### When nobody can approve

A restriction can name only empty groups, or roles nobody holds. The project's Approval policy page then shows **Nobody can approve**, [Governance health](./governance-health.md) shows a warning, and an attempt to approve is refused with the names the policy gives. Add a member to a named group, or change the policy.

### Loosening a restriction

Turning **Only these may approve** off, removing the policy, naming more approvers of a restricted type, or a profile change that does any of these (mode, targets, exemptions, a project's choice, deletion) needs a signed-in person. A personal access token, and therefore an MCP tool, can make a restriction stricter but not looser.

Other properties:

- **Separation still applies.** [Approval separation](../../core-features/lifecycles.md#who-may-approve-the-creator-or-another-person) (whether the creator may approve), the setting that allows AI approval, and the record lock apply after the policy.
- **Requirements and Change requests honour the permission.** Where nothing restricts them, a role holding the `approve_baseline` permission for the type is admitted, in addition to project managers.
- **Stage locking.** Someone named for Requirements may move a stage or a component track into or out of a locked status, and make no other move; marking the requirements completed while moving still needs project management. The permission alone does not admit it.
- **Compliance.** The Compliance requirement assessment uses the same policy.

:::caution[Whoever edits the approval policy decides who approves]

A person with **Manage project governance** or **Manage organisation governance** can name a role or a group that includes them, and then approve with it. This includes a **Governance Manager**, who cannot assign roles. Grant these permissions only to people trusted to decide who approves. Where a record must be approved by someone other than its creator, [require a separate approver](../../core-features/lifecycles.md#who-may-approve-the-creator-or-another-person); an approval policy does not remove that requirement. Every change to an approval policy is recorded in the audit history, with the values before and after.

:::

## Permissions

| Action | Permission |
| --- | --- |
| Set a profile's lifecycle or approval policy | **Manage organisation governance** |
| Set a project's approvers | **Manage project governance** |
| Read either | Any project member |
