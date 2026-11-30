---
sidebar_position: 56
---

# Traceability rules

A **traceability rule** states which links a record of one type is expected to have, for example "every Project Requirement derives from at least one Stakeholder Requirement". Rules are judged against the [links](../../core-features/links-and-traceability.md) that exist; they create, change and remove none.

**Switching traceability off never affects linking.** With the module or the **Traceability rules** part disabled, records are linked, traced and listed exactly as in a project that never enabled it. Rules are kept and are judged again when the part is switched back on. No rule refuses a link: a rule only says what is missing.

## What does what

```mermaid
flowchart LR
    LINKS["Links<br/>core, always available<br/>which relationships exist"]
    RULES["Traceability rules<br/>which links are expected<br/>computes a status"]
    BASE["Baseline policy<br/>what an unmet rule refuses"]
    LINKS --> RULES
    RULES -->|"status per rule and record"| BASE
    BASE -->|"refuses"| STOP["A baseline or an approval"]
```

Traceability only computes and shows status. The [baseline policy](./baseline-policies.md) is the one place where a missing link refuses anything, and only where it runs the **Traceability rules** check.

## The parts of a rule

| Part | What it states |
| --- | --- |
| **Name** and **Description** | How the rule is named on records, in refusals and in reports. |
| **Level** | **Informational**, **Warning** or **Required**: see [Status and enforcement](./status-and-enforcement.md#enforcement-levels). |
| **Switched on** | A rule that is switched off is kept and not evaluated. |
| **Record type** and **Sub-type** | The records the rule judges, for example Requirement, limited to Project Requirement. |
| **Applies when** | Optional conditions that narrow those records further. Without one the rule judges all of them. |
| **Requires** | The links a record must have to meet the rule. At least one is needed. |

### Applies when

Each condition compares a property of the record with a value. Every record type offers **sub-type**, **component**, **category**, **tag** and **status**; a requirement also offers the **rank** of its [requirement type](../../core-features/requirements-management.md#requirement-types). A component, category or tag is matched by name, so a profile's rule works in every project that uses the name. **Negate** reverses a condition.

### Requires

Each link requirement says:

| Field | Meaning |
| --- | --- |
| **Record types** | The types at the other end, counted together. |
| **Direction** | **From the record**: the judged record links to the other. **To the record**: the other record links to it, as an action links to the requirement it verifies. |
| **Link types** | Any link, untyped links only, or chosen link types. |
| **At least** and **At most** | How many different records must, and may, be linked. |
| **Linked record is in** | Any project (the default), or any of this project, a parent project and a child project: see [Cross-project traceability](./cross-project-traceability.md). |
| **Label** | A name for this requirement on a record's status, in place of the generated description. |

An archived record, or one that no longer exists, is not counted.

### Combining parts

Both **Applies when** and **Requires** are built from **All of** and **Any of** groups, which can be nested. A rule holds at most 25 parts, nested to a depth of 4.

```mermaid
flowchart TD
    R["Requires: All of"] --> A["Any of"]
    R --> C["At least 1 link to an Action<br/>(to the record)"]
    A --> A1["At least 1 link to a<br/>Stakeholder Requirement"]
    A --> A2["At least 1 link to a<br/>Compliance requirement"]
```

| The rules in effect |
| --- |
| A project's rules, each with its level, what it requires, its source and where it is enforced |
| ![The Traceability rules page of Project Administration for the Falcon-3 Inspection Drone project, listing the rules with their level, requirement, source, Enforced at and State](../../../static/img/screenshots/traceability-rules.png) |

## Starting from a template

**New rule** opens the full editor, empty. Its second choice, **New rule from template**, starts from a complete built-in rule: choose the template, say which of your requirement types and link types it means, and **Continue**. The rule opens in the editor, filled in, and nothing is saved before **Create**. It keeps no tie to the template.

```mermaid
flowchart LR
    NEW["New rule from template"] --> CHOOSE["Template and the types it means"]
    CHOOSE --> EDITOR["Full editor, filled in"]
    EDITOR -->|"Create"| RULE["A rule like any other"]
```

| Template | What it requires |
| --- | --- |
| **Requirement has a verifying action** | Every requirement has at least one action linked to it. |
| **Project requirement derives from a Stakeholder requirement** | A *Derives from* link from each project requirement to a stakeholder requirement. |
| **Stakeholder requirement derives from a Business requirement** | A *Derives from* link from each stakeholder requirement to a business requirement. |
| **Decision addresses a Pain Point** | An *Addresses* link from each decision to a pain point. |
| **Generic: link to one record type** | A link from each record of one type to a record of another. |
| **Generic: link to either of two record types** | A link to a record of either of two types. |

- Requirement types and link types are preselected by their default names. A renamed requirement type is chosen manually unless one name clearly matches; a renamed or removed link type is preselected as **Any link**.
- A template whose record types are unavailable, because their module is switched off, is not offered.
- Templates are available in a project and on the **Rules** tab of a profile.

| Choosing a template |
| --- |
| The New rule from template dialog with the project requirement derivation chosen, its two requirement types and the links counted |
| ![The New rule from template dialog of the Falcon-3 Inspection Drone project with the template Project requirement derives from a Stakeholder requirement, the two requirement types and the Derives from link type chosen](../../../static/img/screenshots/traceability-rule-template.png) |

## Where rules come from

A project is judged by every rule from these sources together; each rule is evaluated on its own.

| Source | Set up under | A project may |
| --- | --- | --- |
| **Profile**, [Enforced](./profiles.md#modes) | The **Rules** tab of a profile | Not change or hide it |
| **Profile**, Default or Opt-in | The **Rules** tab of a profile | Hide it, and show it again |
| **This project** | **Project Administration → Governance → Traceability rules** | Edit and delete it |
| **Parent project** | The parent project | Not change or hide it. Adding a first rule of its own replaces the parent's rules |

```mermaid
flowchart TD
    PROF["Rules of the profiles that apply"] --> SET["Rules in effect"]
    Q{"Does the project have<br/>rules of its own?"}
    Q -->|yes| OWN["The project's rules"] --> SET
    Q -->|no| PAR["The nearest ancestor<br/>project's rules"] --> SET
    HIDE["Default and Opt-in profile rules<br/>the project hides"] -.->|"removed from"| SET
```

A profile's rule names only organisation-wide link types. A rule that names something no longer available is kept, marked with the reason and **Not evaluated**; it refuses nothing.

## Reading the rules

The rules table names each rule's record type, level, requirement, source, what it is **Enforced at** and its state. **Show results** counts the records the rule applies to and how many meet it. The **Hierarchy** tab draws the rules as a tree: see [Requirement hierarchy](./requirement-hierarchy.md).

## Permissions

| Action | Permission |
| --- | --- |
| Create, change, delete, hide and restore a project's rules | **Manage project traceability** (project administrators, project managers and the Traceability Manager role) |
| Create, change and delete a profile's rules | **Manage organisation traceability** (organisation administrators and the Organisation Traceability Manager role). A server administrator has no bypass |
| Read the rules in force | Any project member |
| See a record type's results and statuses | **View** on that record type |

Every change to a rule is recorded in the audit log. A project's rules, and the profile rules it hides, travel in its export and are copied to projects created from a [template](../../core-features/project-templates.md).
