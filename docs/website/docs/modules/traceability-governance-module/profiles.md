---
sidebar_position: 51
---

# Profiles

A **profile** is a named set of policy that an organisation applies to projects. It holds the lifecycle, approval, review and baseline policy of the [policies](./lifecycle-and-approval-policies.md) pages, [required groups](./required-groups.md), and [traceability rules](./traceability-rules.md) and [matrices](./matrices-and-coverage.md), together with a **mode** and a **target**. The profile screens are under **Organisation administration, Governance, Profiles**; a project reads its profiles under **Project administration, Governance, Profiles**.

| Organisation admin: a profile |
| --- |
| The Regulated programmes profile, Enforced and reaching all projects, with a tab for each kind of policy, rules and matrices |
| ![Profile page of the Enforced profile Regulated programmes with its name, description, Mode and Reaches fields and the Overview, Required groups, Lifecycle, Approval, Review, Baseline, Rules and Matrices tabs](../../../static/img/screenshots/governance-profile.png) |

## Modes

| Mode | Applies to a project it reaches | The project may |
| --- | --- | --- |
| **Enforced** | Always, unless the project is exempt | Nothing. Only the organisation can exempt a project. The [module stays switched on](#an-enforced-profile-keeps-the-module-on) |
| **Default** | Unless the project opts out | Opt out |
| **Opt-in** | Only where the project opts in | Opt in |

Use Enforced for a control the organisation must be able to show is in force, Default for good practice a project may reasonably leave, and Opt-in for policy that suits only some projects, such as a safety case.

## An Enforced profile keeps the module on

```mermaid
flowchart TD
    E{"Enforced profile applies<br/>to the project?"} -->|yes| L["Module and every part on,<br/>switches locked, profiles named"]
    E -->|no| S["The project's own switches apply"]
```

While an Enforced profile applies to a project, Traceability & Governance and all its parts are on there. This includes a project that had them off and a new project in an organisation whose default is off. **Project administration, Modules** shows each switch on and locked, with the profiles that keep it on, and the API refuses to switch it off.

The project's own switches are kept. They apply again as soon as no Enforced profile applies: after a change of mode, an exemption, a change of targets or the deletion of the profile.

The server and the organisation still come first:

| Change | Effect | Before it is saved |
| --- | --- | --- |
| The organisation switches the module, or a part, **Off** | It is off everywhere, profiles included | A confirmation names the Enforced profiles and gives the number of projects using it, with a link to them |
| A server administrator withdraws the module, or changes the entitlement policy or a server default | It is off for the organisations affected | A confirmation names the organisations actively using it. A project count and link appear only for an organisation the administrator also administers |

## Targets

A profile reaches **All projects** of the organisation, or **Selected projects**. Each selected project can include its **nested child projects**, so one entry covers a programme and its sub-projects. A profile may be created before it reaches any project.

A project's own choice never covers its children. Reach down the hierarchy is the organisation's decision, so a manager of a parent project cannot decide for children they do not manage.

## Exemptions

An Enforced profile can **exempt** a project, optionally with its nested projects. Each exemption records the **project** and a **reason** kept for audit, for example the approval or the accepted risk. An exemption lifts only that profile; the organisation's other profiles and the project's own settings still apply. Only an organisation administrator or an Organisation Governance Manager can add or remove an exemption.

## What a project sees

A project is told only about the profiles that reach it. Each profile shows its **outcome** for the project:

```mermaid
flowchart TD
    P["Profile and project"] --> R{"Reaches the project?"}
    R -->|no| N["Not targeted"]
    R -->|yes| M{"Mode"}
    M -->|Enforced| E{"Exempt?"}
    E -->|yes| X["Exempt"]
    E -->|no| F["Enforced: applies"]
    M -->|Default| D{"Opted out?"}
    D -->|yes| O["Opted out"]
    D -->|no| DF["Default: applies"]
    M -->|Opt-in| I{"Opted in?"}
    I -->|yes| OI["Opted in: applies"]
    I -->|no| A["Available"]
```

Enforced, Default and opted-in profiles apply. A project with **Manage project governance** chooses for a Default or Opt-in profile with the **Applies to this project** switch. For an Enforced profile the switch is unavailable: on, or off where the organisation has exempted the project; its tooltip gives the reason. A choice or exemption left from an earlier mode is ignored and kept, so changing a profile's mode back restores it.

The **Overview** tab opens with **What this profile sets**: each kind of policy with how many rows the profile holds and a button that adds to it, such as **Add a rule for a record type**. The **Rules** tab is the second tab. A project's **Governance overview** offers the same button for the project's own rules.

The **Overview** tab also lists, for every project in the organisation, the outcome, whether the profile applies and the project's choice. The list is searched by project name or code and filtered by outcome, by whether the profile applies and by the project's choice; **Exemptions** is searched by project or reason. A Default or opted-in profile has no effect where the project has switched the module, or a part the profile holds policy for, off; the **Applies** column says so.

## How policy combines

A project's effective policy is built in this order, for each kind of policy:

1. The **Enforced** profiles that reach the project.
2. The Default and opted-in profiles that apply to it.
3. The project's **own** settings, or those of its nearest ancestor project when it has none.
4. The built-in default of the record type.

Policy only adds. Required states unite across every source, the shortest review interval and the longest reminder lead win, approver roles and groups unite (where a source says only its approvers may approve, only those sources count), baseline checks unite, required groups and their roles unite, and traceability rules and matrices accumulate. A project's own setting never relaxes a profile, and every page names the source of each value, as a profile name, *This project* or *Parent project*.

## Changing and removing a profile

Every profile change, and every change to its policy, rules and matrices, is recorded as one audit event with the values before and after, so what a profile required on a past date can be read from the [audit log](../../workflows/administering-an-organisation.md#audit-log). An exemption's reason is shown there and not in the project's history. A project hiding or restoring a profile's rule or matrix appears in that project's history. Deleting a profile removes its policy from every project it reached, so an Enforced profile is deleted with a confirmation. Where the profile [requires groups](./required-groups.md), every change that would alter who has access first lists the affected projects.

| Organisation admin: Audit log |
| --- |
| The log in which every change to a profile is one event |
| ![The Audit log page of Organisation Administration listing events with their time, person, kind and subject](../../../static/img/screenshots/governance-audit-log.png) |

A profile travels in the organisation's export with its targets, exemptions and policy. A project's choices travel in its own export, and a project created from a [template](../../core-features/project-templates.md) copies them. An import never relaxes an Enforced profile: a project import carries no exemption and cannot opt out of an Enforced profile.

## Profiles a project owns

A project can own profiles of its own, under **Project administration, Governance, Own profiles**. A project's profile has the same modes, policy, rules, matrices and tabs as an organisation's, and reaches only **the project and the projects nested in it**: its reach, its exemptions and its selected projects stay within that subtree, and a project moved out of it is no longer reached. A programme can therefore set a policy once for all its sub-projects.

| Project admin: Own profiles | Project admin: Profiles |
| --- | --- |
| The profiles the project owns, and the dialog that creates one | Every profile that reaches the project, with who defines it |
| ![The New profile dialog of the Own profiles page with the name Drone programme standards, Default mode and the reach This project and its nested projects](../../../static/img/screenshots/governance-own-profile-new.png) | ![The Profiles section of the Falcon-3 Inspection Drone project with a Defined by column naming the organisation or the project for each profile](../../../static/img/screenshots/governance-project-profiles.png) |

```mermaid
flowchart TD
    O["Organisation profiles"] --> A["Policy that applies to a project"]
    P["Profiles of the project and of the projects it is nested in"] --> A
    C["Organisation control:<br/>may the owner define profiles?"] --> P
```

- **Order.** Within a mode, the organisation's profiles apply before a project's, and a project's before those of a project nested in it. Pages name a project's profile as *Name (Project)*, and the project's **Profiles** section shows who defines each one.
- **What a reached project can do.** The same as for an organisation's profile: nothing about an Enforced profile except to be exempted by its owner, a choice for a Default or Opt-in profile. The module and its parts stay on while an Enforced profile applies.
- **Who may manage it.** The governance managers of the owning project (and its traceability managers for rules and matrices). An organisation governance manager does not manage a project's profile, and a project's manager does not manage the organisation's. The project's managers are not asked about the projects it reaches; instead **the project managers of every reached project are notified** when a profile is created, changed or deleted.
- **Required groups.** A project's profile can require a group only where the person adding it may grant its roles in every project it reaches, and a profile that also reaches projects created later needs that right across the organisation. A project's export does not carry required groups.
- **The organisation's control.** Defining profiles is one of the kinds in [Project policies](./project-policies.md), allowed unless the organisation disallows it. While it is not allowed for a project, its profiles are kept, do not apply and can only be removed.

A project's own profiles travel in its export and are copied to a project made from a template.

## Exporting and importing policy

An organisation's profiles, or a project's own profiles and its own policy, can be written to one file and read back at either level. Open **List actions** on the Profiles list (Project administration, Governance, Own profiles for a project) and choose **Export policies…** or **Import policies…**.

```mermaid
flowchart LR
    E["Export policies…<br/>choose the profiles"] --> F["JSON file"]
    F --> I["Import policies…<br/>choose the file"]
    I --> V["Preview: what would be created,<br/>changed, refused and skipped"]
    V --> A["Import"]
```

- **The file.** It holds each chosen profile's name, description, mode, the projects it reaches, its exemptions and every kind of policy it holds, naming projects by project code. A project's file can also carry the project's own approval, review and baseline policy, rules and matrices. It can hold a person's email address (the default owner of a review policy), so keep it where only people who may read policy can.
- **Preview first.** Nothing is written until the changes shown have been read and **Import** is chosen. Each profile, field, project and policy row is shown as new, changed (with the value before and after), unchanged, refused or skipped, with the reason. If the policy changes between the preview and **Import**, the import is refused and the preview is read again.
- **Where each profile goes.** A profile of the file goes to the profile of the same name, or to another existing profile or a new name that you choose, or is left out. An organisation's file can be imported by a project and a project's file by the organisation.
- **What an import does not do by default.** It deletes nothing: a row the file lacks is left as it is, the projects a profile reaches only grow, and a profile's reach is never narrowed. A [setup file](./setup-files.md) import offers **Replace**, which also removes what the file lacks from profiles that are not Enforced. An **Enforced** profile that exists already takes additions only: a row it lacks is added, while a changed row, a new mode and an exemption are refused and listed, so that they are made on screen. A project that is not found by its code is listed and left out, and a file never widens a profile to every project.
- **What is skipped.** A kind of policy the importer has no right to change (rules and matrices need the traceability right), a kind the organisation does not let a project define, and [required groups](./required-groups.md) in a project's profile, which grant access. A project's own policy in a file cannot be imported by the organisation, which has none outside its profiles.
- **Who may.** The same people who manage the profiles: **Manage organisation governance** or **Manage project governance**. An assistant using a token can export and preview but not import.

Every imported profile is recorded in the audit log with the rows created and changed (their names, not their values).

### Exporting one list

Each policy list has an **Export** row in its actions menu, so a single kind of policy can be written without choosing profiles first.

| Where | Row | What the file holds |
| --- | --- | --- |
| A profile's tab (Rules, Matrices, Approval, Lifecycle and review, Baseline, Required setup) | For example **Export rules** | That profile's rows of the kind (each part of a tab has its own actions menu; the lifecycle part holds the lifecycle and the stage workflow). |
| A project's Traceability rules, Matrices, Approval policy, Review policy, Link review policy, Baseline policy and Configuration lists | For example **Export rules** | Every row **in effect** for the project, whoever owns it: the organisation's profiles that reach it, the project's own profiles and its own policy. Shown to people who may manage project governance. |

The file is the same policy file, so an import reads it unchanged. A project's file records `source.scope` as `in_effect` and each profile's `owner_project_code`. A profile the project has hidden a row of is still written whole, and importing the file into a project creates the project's own copy of those rows.

The **Export policies** dialog of a project also has **Policy in effect for the project**, which writes the same file for every kind at once.

### The policy summary

**Export policy summary…**, in the same menu of the Profiles list, and **Governance policy summary** in the Reports dialog, write a readable document of the policy as Word, PDF or CSV. It is generated from the same data as the policy file, so it states what an import would read, never something different. A project's summary covers the policy in effect for the project; the organisation's covers its profiles. It can be limited to one profile and needs **Manage organisation governance** or **Manage project governance**.

| Section | Columns |
| --- | --- |
| Policy | Profile, Mode, Reach, Source, Policy, Requirement or setting |
| Profiles | Profile, Mode, Reach, Source, Exemptions, Policy rows, Description |
| Exemptions | The projects exempt from each Enforced profile, with the reason |

A cell that would be read as a formula in a spreadsheet is written as text. The document states the time it was generated in UTC.

### The file format

The file is JSON with a `format` and `version`, the profiles in order, and each profile's policy rows grouped by kind.

```json
{
  "format": "reqtrack-governance-policies",
  "version": 1,
  "source": { "level": "organisation", "scope": "own" },
  "profiles": [
    {
      "name": "Safety critical",
      "description": "Every project that ships",
      "mode": "enforced",
      "target_kind": "selected_projects",
      "targets": [{ "project_code": "HBR", "include_children": true }],
      "exemptions": [],
      "policies": {
        "traceability:review": [
          { "kind": "review", "artefact_type": "requirement", "interval_days": 45 }
        ]
      }
    }
  ],
  "own_policies": null
}
```

A kind with no rows is absent. The kind keys are `traceability:required_groups`, `lifecycle`, `stage_workflow`, `approval`, `review`, `link_review`, `configuration_requirements`, `traceability_rules`, `traceability_matrices` and `baseline`. A project's choice to follow an opt-in profile is not in the file; the [setup file](./setup-files.md) carries it.

## Permissions

| Action | Permission |
| --- | --- |
| Create, change and delete an organisation's profile, set targets, add or remove an exemption | **Manage organisation governance**, with the module on. |
| Create, change and delete a project's own profile, set its targets, add or remove an exemption | **Manage project governance** in the owning project (**Manage project traceability** for its rules and matrices). |
| Opt a project in or out of a profile | **Manage project governance** |
| Export policies, preview an import and import | **Manage organisation governance** (organisation) or **Manage project governance** (project), and the kind's own right for rules and matrices. |
| Read the profiles that reach a project | Any project member |
