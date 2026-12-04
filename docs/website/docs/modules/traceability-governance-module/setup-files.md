---
sidebar_position: 59
---

# Setup files

A **setup file** holds the whole configuration of Traceability & Governance for an organisation or for one project, so that a working setup is reproduced in another organisation, deployment or project from one file instead of being entered again on every screen. It holds no records (exceptions stay in the organisation and project bundles) and no passwords or keys. Open **List actions** on the Profiles list (Organisation administration, Governance) or on the project's Governance settings and choose **Export setup…** or **Import setup…**.

```mermaid
flowchart LR
    E["Export setup…<br/>choose the sections"] --> F["JSON file"]
    F --> I["Import setup…<br/>choose the file, sections,<br/>Merge or Replace"]
    I --> V["Preview: each section and row<br/>created, changed, removed,<br/>refused or skipped"]
    V --> A["Import"]
```

| Organisation admin: Export setup | Organisation admin: Import setup |
| --- | --- |
| Choose the sections the file holds | A file with a changed profile and a removed one, in Replace mode |
| ![The Export setup dialog listing the sections of the organisation setup, each with a checkbox](../../../static/img/screenshots/governance-setup-export.png) | ![The Import setup dialog with a file chosen, the Replace import mode and the sections and profiles the file holds](../../../static/img/screenshots/governance-setup-import.png) |

## What a file carries

| Section | Organisation file | Project file |
| --- | --- | --- |
| Module and sub-component switches | The module and each part, with the default a new project gets | The project's own state of the module and each part |
| Governance policy | Profiles with mode, reach, exemptions and every kind of policy row, required groups included | The project's own profiles and its own approval, review and baseline policy, traceability rules and matrices |
| Control of project policy | The kinds of policy projects may define for themselves, and the exempt projects | Not applicable |
| Governance health default | The mode and interval new projects follow | Not applicable (the project's own settings are in the health section) |
| Cross-project counting | The counting choice | Not applicable |
| Right to grant required groups | Whether granting a required group's roles needs the right to grant them | Not applicable |
| Profile choices | Not applicable | The project's opt-outs and opt-ins |
| Hidden profile rules and matrices | Not applicable | The rules and matrices of Default and Opt-in profiles the project hides |
| Governance health settings | Not applicable | The project's mode and interval, and the person its baseline checks run as, by email address |
| Requirement types | The organisation's types | The project's own types and the organisation types it hides |
| Lifecycle settings | The required states, the projects exempt from them and the rule on skipping steps | The optional states the project turns off and its choice on skipping steps |
| Stage workflows | The organisation's workflows and their statuses | The project's own workflows and the organisation workflows it hides |

Projects are named by project code, profiles and types by name, and people by email address, so a file moves between organisations. A file can hold a person's email address (a health check runner or a review policy's default owner), so keep it where only people who may manage governance can read it.

## Importing

1. **Choose the file.** A file of another module, another version or that is not a setup file is refused with the reason.
2. **Choose the sections.** Each section in the file has a checkbox. A section the person importing may not change is unavailable, with the reason, and a section whose part is not switched on is skipped.
3. **Choose Merge or Replace.**
   - **Merge** adds and updates what the file names and leaves everything else as it is.
   - **Replace** also removes, from each chosen section, what the file lacks. It is confirmed a second time because it removes configuration. Only what the screens themselves can remove is removed: a requirement type in use, a workflow a stage follows, a module switch something keeps on and anything on an **Enforced** profile are listed as refused and kept.
4. **Preview.** Each section is shown as updated, unchanged, skipped or refused, and each row as new, changed (with the value before and after), unchanged, removed, kept, refused or skipped, with the reason. Governance policy is shown as the policy plan described in [Profiles](./profiles.md#exporting-and-importing-policy), with a destination for each profile of the file.
5. **Import.** Nothing is written until **Import** is chosen. If the configuration changes between the preview and **Import**, the import is refused and the preview is read again.

- **What an import never does.** It never loosens an **Enforced** profile (an existing Enforced profile takes additions only, and is never removed by a file), never writes a record, and never applies a person named in the file unless they are a member of the organisation who holds a role in the project. A section that is refused is undone as a whole and the other sections are kept.
- **Switches.** An import can switch the module and its parts on or off, within the organisation's entitlement and floor and subject to what keeps a part on. Only a value that differs from the destination's is written.
- **Who may.** **Manage organisation governance** for an organisation file and **Manage project governance** for a project file, and, for each section, the right its own screen needs: an organisation administrator (or project settings authority) for the switches, requirement types, lifecycle settings and stage workflows, and **Manage organisation traceability** or **Manage project traceability** for cross-project counting and the hidden rules and matrices. An assistant using a token can export and preview but not import.

Each export and each import is recorded in the audit log with the section names, their outcomes and the counts, never the values.
