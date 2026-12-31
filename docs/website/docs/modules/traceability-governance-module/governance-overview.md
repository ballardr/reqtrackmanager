---
sidebar_position: 50.5
---

# Governance overview

The **Governance overview** is the first page of **Project administration, Governance**. It lists every governance setting of the project in one table, so a person who does not know which menu holds a setting starts here.

```mermaid
flowchart LR
    O["Governance overview"] --> R["A row opens its setting"]
    O --> P["A profile pill opens the profile's read-only view"]
    O --> L["Locked project settings: what a profile requires"]
    R --> S["Approval policy, Review policy, Baseline policy, Traceability rules, Lifecycles, End reasons and the others"]
    P --> W["What it sets, required groups, who can change it"]
```

## The table

Each row is one setting, shown only while its part of the module is on for the project. The same rules resolve each row as the setting's own screen, so the two never disagree.

| Column | Shows |
| --- | --- |
| Setting | The setting's name; the row opens the setting. |
| What is set | A one-line summary, for example "2 checks and 1 required field apply." |
| Set by | Where the value comes from: a profile (a pill that opens the profile), **This project**, **Parent project**, **Organisation default** or **Built-in default**. |
| Area, Lock, Who can change it | Optional columns, chosen with the column chooser. **Lock** names the Enforced profile that gives part of the setting; **Who can change it** names the people who hold the right. |

**Who can change it** lists the first ten display names in alphabetical order and then a count ("Ana Ruiz, Ben Hale and 4 others"). When the project has more candidates than the page searches, the count reads "at least 4 others". A person without the right sees the row but no way to change it.

The page opens for people who manage the project's settings. Through the API, a member who may not see members' roles, as [Who can see members' roles](../../workflows/administering-a-project.md#who-can-see-members-roles) decides, receives the right each setting needs and no names.

## Locked project settings

When an Enforced profile fixes part of a setting, the **Locked project settings** table below the main table lists each locked setting, the profile that locks it and the value it holds. An Enforced profile can only be added to, so a project keeps its own additions beside the locked part. The people who can change an Enforced profile are the holders of **Manage organisation governance**, named in the **Who can change it** column.

## Opening a profile

A profile named on a row opens a read-only view of that profile. Any member of a project the profile reaches may read it through the API. The view shows the profile's mode and outcome for this project, **What it sets** (each kind of policy and how many rows), the **Required groups** it gives and **Who can change it**. It shows nothing about the profile's targets or exemptions for other projects. A person who may manage the profile also gets a link to its page.

Next: [Profiles](./profiles.md), [Lifecycle and approval policies](./lifecycle-and-approval-policies.md).
