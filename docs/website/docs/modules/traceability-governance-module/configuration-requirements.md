---
sidebar_position: 53.7
---

# Configuration requirements

A **configuration requirement** says what a project must have set up: a module (or a part of one) that is on, a **type name** that is offered, a **configuration check** that passes, such as a compliance standard being assigned, or a project **setting** that holds a value. Each requirement has a level, and a requirement at the **Blocking** level refuses a stage or manual baseline while it is not met. A governance profile can also write a module or setting to its projects and keep it there ([Applying and locking](#applying-and-locking)).

## Adding a requirement

**Add requirement** offers **Require a module**, **Require a type name**, **Require a setting value** (profiles only) and **Require a check to pass**. Each dialog asks only the questions of its kind, and states in a sentence what the requirement will do.

## Rows

| Kind | What it asks | Example |
| --- | --- | --- |
| **Module** | A module, or one part of it, is on in the project. | Compliance |
| **Type name** | A record type offers a sub-type of that name. | A decision type named Architecture |
| **Check** | A check provided by a module passes for the project. | A compliance standard is assigned; every workflow has a diagram |
| **Setting** | A project setting holds a value. Only a governance profile requires a setting. | Workflow flow check: Steps required; Terminology: Stage is "Horizon" |

| Level | What it causes |
| --- | --- |
| **Note** | Counted in the project's [governance health](./governance-health.md). |
| **Warning** | Counted and highlighted as a warning. |
| **Blocking** | Also refuses a stage baseline or a manual baseline while the requirement is not met. Approvals and record moves are not refused. |

Where several sources name the same requirement, the strictest level applies and each source is named.

## Applying and locking

Each module, type name and setting row says what happens when a project does not meet it (the **Action** column). A check is always **Report only**.

| Module | Type name | Setting | What it does |
| --- | --- | --- | --- |
| **Report only** | **Report only** | **Report only** | A project that does not hold the value is reported, nothing is changed. |
| **Turn on once** | **Add once** | **Set once** | The value is written to each project the profile reaches. The project may change it later; the status then shows the difference. |
| **Turn on and lock** | **Add and lock** | **Set and lock** | The value is written and kept. The project cannot change it to anything weaker: the setting's own screen shows the field as unavailable and names the profile, and a change made through the API is refused. A project may set a stricter value. |

The value is written when the profile is saved, when a project is created, moved, attached or imported, on the scheduled reconcile and on **Apply now** (a row of the actions menu on the profile's **Required setup** tab and on a project's status table). **Apply now** writes the value again, replacing a value the project has changed since.

Where several profiles require the same setting, none relaxes another: for an ordered choice the stricter value applies, a list of values takes the union, and for any other choice (and each entry of a mapping such as Terminology) the first source applies, an Enforced profile first and then by profile name.

| Setting | Value |
| --- | --- |
| Workflow flow check, Workflow type rule, Workflow review guard | A choice, applied by the Workflow Capture settings. |
| Workflow common step types | A set of step types. |
| Terminology | A term for each noun a project renames (an entry left empty is not required). |
| Default scoring model | A model for each scoring scheme. |
| AI approvals | Report only: it decides who may approve a record, so a profile never changes it. |

A person without the right to change a setting in a project applies nothing there; a module is switched on only by a person, never by a scheduled run.

## The checks

| Check | Passes when |
| --- | --- |
| A compliance standard is assigned | At least one active compliance standard is assigned to the project. |
| Every workflow has a diagram | Each workflow has at least one step and shows a BPMN diagram or a service blueprint. Withdrawn and abandoned workflows are not judged, and the failure names each workflow that has none. |

A module adds a check by registering it; no change to Traceability & Governance is needed.

## A module that is off

A requirement is never skipped because its module is off. It reports **Module not enabled** and, at the Blocking level, refuses a baseline.

Only a module row of an **Enforced** profile keeps the module on in the projects the profile binds, with its switch unavailable on **Project Admin → Modules**. A requirement from any other source (a Default or Opt-in profile, a project's own rows, the module of a required check) does not switch the module on: the module's switch shows **Required by** with the source, and the organisation is warned before it switches the module off.

## How each requirement stands

| State | Meaning |
| --- | --- |
| **Met** | The module is on, or the check found nothing wrong. |
| **Not met** | The check found failures; each is listed with the record's code where it is about a record. |
| **Module not enabled** | The module, or the module of the check, is off in the project. |
| **Check not available** | No registered module provides the check; it neither counts nor refuses. |

The status and the failures are shown only to a person who may manage the project's governance; everyone with access to the project sees the requirements in force.

## Where a requirement comes from

```mermaid
flowchart TD
    P["Governance profiles that apply"] --> E["Requirements in force"]
    O["The project's own requirements"] --> E
    A["The nearest parent project's requirements"] -->|"when the project has none"| E
    E --> S["Status now, health and baselines"]
```

- A **profile** holds requirements on its **Required setup** tab and applies them to the projects it reaches.
- A **project** with requirements of its own uses them with those of its profiles; a project with none follows the nearest parent project. **Use inherited value** returns a project to its parent's requirements.
- An organisation decides under [Project policies](./project-policies.md) whether projects may keep requirements of their own.
- Only modules the organisation has on are offered.

A policy file and a setup file carry the requirements with the rest of the governance policy. They also travel in the project and organisation export, and a project made from a template keeps them.

## Permissions

Reading the requirements in force needs membership of the project. Changing a project's requirements needs the right to manage the project's governance, and a profile's requirements need the organisation's governance right. Every change is recorded in the activity of the project or profile.
