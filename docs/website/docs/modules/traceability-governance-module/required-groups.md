---
sidebar_position: 51.5
---

# Required groups

A [profile](./profiles.md) can require **groups**: every project the profile applies to holds them, with the roles the profile sets. A role alone does not guarantee that anyone holds it; a required group puts the right people in the project with the right access.

```mermaid
flowchart LR
    P["Profile: required group"] --> OG["Existing organisation group"]
    P --> PG["Project group the profile defines"]
    OG --> R["Roles in each project"]
    PG --> R
    PM["Project managers"] -->|add members| PG
```

Required groups are under **Required groups** on the **Required setup** tab of a profile. Each names either an **existing organisation group** or a **new project group**, and one or more roles: [project roles](../../concepts/roles-groups-and-access-control.md), roles a module contributes, and the organisation's project-scoped custom roles. Add a project role, such as Member, for members to open the project.

| Organisation admin: the Required setup tab | Project admin: the group the project holds |
| --- | --- |
| The Regulated programmes profile requiring an organisation group | The Engineering review board there by policy, with its role read-only |
| ![Required groups of a profile listing the Safety Assurance organisation group with the Member role and an Add required group button](../../../static/img/screenshots/governance-required-groups.png) | ![Groups table where the Engineering review board shows the Member role and the Source By policy, while other groups read Direct and have a role menu](../../../static/img/screenshots/governance-required-group-project.png) |

## What the project can change

| | Existing organisation group | Project group the profile defines |
| --- | --- | --- |
| Members | Managed by the organisation | Managed by the project |
| Delete or detach | No | No |
| Required roles | Cannot be removed | Cannot be removed or added to |
| Other roles | The project may add its own | No |

In Project Administration, **Groups** and **Members**, the **Source** of a required group reads **By policy**, and hovering over it names the profiles. A group the project had also added itself, or that holds a role no profile gave it, reads **Direct and by policy**. A person who has access through a required group reads **By policy** too, with the group and the profiles shown on hover. A project sees the groups each profile requires on **Governance, Profiles**.

## When a requirement applies

A required group follows the profile's [mode, targets, exemptions and project choices](./profiles.md), and reaches new projects when they are created. Before a change that would grant or withdraw access is saved, a list shows each affected project and what its groups gain and lose.

When a requirement stops applying, through an exemption, an opt-out, a change of targets, its removal or the deletion of the profile:

- The roles it gave are withdrawn. A role the project had granted before the requirement named it stays.
- A project group the profile defined stays, with its members, and is the project's to manage. If the requirement applies again, the same group is used.
- A **project manager** role whose withdrawal would leave the project without a manager stays, as an ordinary grant.

A project cannot switch off Traceability & Governance, or its Required groups part, while an [Enforced profile keeps them on](./profiles.md#an-enforced-profile-keeps-the-module-on). Under a Default or Opt-in profile, switching either off in a project withdraws the groups required there.

:::caution
Switching the module, or its Required groups part, off for the whole organisation, or withdrawing it at server level, withdraws the required groups' roles in every affected project, whatever the profile's mode.
:::

## The right to grant a group's roles

| Organisation admin: Required groups |
| --- |
| The setting, and the required groups in place across the profiles |
| ![The Required groups page of Organisation Administration with the Require the right to grant a group's roles toggle and a table of the required groups in place](../../../static/img/screenshots/governance-grant-authority.png) |


By default, anyone who manages organisation governance can require any group with any role. An organisation can instead require the person to be able to grant those roles themselves: **Organisation administration, Governance, Required groups**, **Require the right to grant a group's roles**.

```mermaid
flowchart TD
    C["A change that adds access"] --> S{"Setting on?"}
    S -->|"no (default)"| A["Saved"]
    S -->|yes| R{"May the person grant each added role<br/>in every project it adds?"}
    R -->|yes| A
    R -->|no| X["Refused, naming the roles and projects.<br/>Nothing changes."]
```

| With the setting on | Rule |
| --- | --- |
| Changes checked | Adding a required group, adding roles to one, and a mode, target, exemption or project choice change that makes a profile holding one reach more projects |
| Not checked | Removing a group or a role, and any change that narrows where a profile applies |
| A role in a project | The project's manager or administrator, an organisation administrator, or a holder of **Grant Roles** |
| A custom role | An organisation administrator or a holder of **Grant Roles** |
| A profile reaching projects created later (all projects, or a project with its children) | An organisation administrator or a holder of **Grant Roles** for the organisation |

Only a signed-in organisation administrator can change the setting. Switching it on withdraws nothing already granted; the same screen lists the required groups in place. The setting travels in the organisation export, and an import can switch it on but never off. Choices carried by a project export or a template are not checked: they reach only the new project, which its creator manages.

## Names, deletion and copies

- A project that already has a group with the name of a defined group keeps it unchanged. The profile's group is created beside it, with the profile's name after it, for example `Safety team (Regulated)`.
- An organisation group or custom role that a profile requires cannot be deleted; the refusal names the profiles.
- Project exports and templates carry a defined group and its own roles, but not the roles a profile gave it, which the receiving organisation's profiles apply. Membership is never granted by a project import; a project made from a template copies it.
- The organisation export carries each profile's required groups.

## Permissions

| Action | Who |
| --- | --- |
| Add, change and remove a required group | **Manage organisation governance**, signed in. A personal access token can list required groups and cannot change them |
| Change targets, mode, exemptions or choices in a way that alters access | The permission for that change, signed in |
| Import a project with governance profile choices | Whoever may create projects. A project import made with a personal access token leaves the choices out and says so in its warnings, because a choice can grant access |
| Switch the right-to-grant setting | Organisation administrator, signed in |
| Add and remove members of a defined group | Whoever manages the project's groups |

With [the setting](#the-right-to-grant-a-groups-roles) off, a holder of **Manage organisation governance** can give themselves access to a project by requiring a group they belong to, so grant that permission accordingly or switch the setting on. Every grant and withdrawal is recorded in the [audit log](../../workflows/administering-an-organisation.md#audit-log), and a project's managers are notified when someone else changes its access this way.
