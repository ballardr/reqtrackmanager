---
sidebar_position: 56
---

# Traceability rules

A **traceability rule** states which links a record of one type is expected to have, for example "every Project Requirement derives from at least one Stakeholder Requirement". Rules are judged against the [links](../../core-features/links-and-traceability.md) that exist; they create, change and remove none.

**Switching traceability off never affects linking.** With the module or the **Traceability rules** part disabled, records are linked, traced and listed exactly as in a project that never enabled it. Rules are kept and are judged again when the part is switched back on.

## What does what

```mermaid
flowchart LR
    LINKS["Links<br/>core, always available<br/>which relationships exist"]
    RULES["Traceability rules<br/>which links are expected<br/>computes a status"]
    BASE["Baseline policy<br/>what an unmet rule refuses"]
    LINKS --> RULES
    RULES -->|"status per rule and record"| BASE
    BASE -->|"refuses"| STOP["A baseline or an approval"]
    RULES -->|"a Blocking rule can refuse"| NOW["A link past a maximum<br/>A forward change of status"]
```

Traceability computes and shows status. Only a Blocking rule refuses anything, in three places:

| What is refused | When |
| --- | --- |
| A baseline or an approval | A [baseline policy](./baseline-policies.md) in force runs the **Traceability rules** check |
| A link that exceeds a maximum | The rule's option is on: see [Refusing a link when it is made](./status-and-enforcement.md#refusing-a-link-when-it-is-made) |
| A forward change of status | The rule's option is on: see [Refusing a change of status](./status-and-enforcement.md#refusing-a-change-of-status) |

## The parts of a rule

The **New rule** dialog asks in this order: **Which records**, **What each one must have**, **If one does not** and **Name**. It states the rule in a sentence, and names a new rule from its record type and requirement until a name is typed.

| Part | What it states |
| --- | --- |
| **Name** and **Description** | How the rule is named on records, in refusals and in reports. |
| **Level** | **Note**, **Warning** or **Blocking**: see [Status and enforcement](./status-and-enforcement.md#enforcement-levels). |
| **Enforced at** | The points where a Blocking rule refuses: stage baselines, manual baselines, manual approvals, automated approvals. Empty means every point the baseline policy enables. Offered for a Blocking rule. See [Status and enforcement](./status-and-enforcement.md#from-status-to-refusal). |
| **Refuse a link that exceeds a maximum** | Whether a Blocking rule also refuses a link that would take a requirement past its maximum when the link is made. On for a new rule; a rule that existed before the option was added keeps it off. |
| **Refuse a forward change of status** | Whether a Blocking rule also refuses to move a record forward while the record does not meet the rule: before every forward change, or before chosen statuses. Off for a new rule. |
| **Switched on** | A rule that is switched off is kept and not evaluated. |
| **Record type** and **Sub-type** | The records the rule judges, for example Requirement, limited to Project Requirement. |
| **Applies when** | Optional conditions that narrow those records further. Without one the rule judges all of them. |
| **Requires** | The links a record must have to meet the rule. At least one is needed. |

### Applies when

Each condition compares a property of the record with a value. Every record type offers **sub-type**, **component**, **category**, **tag** and **status**; a requirement also offers the **rank** of its [requirement type](../../core-features/requirements-management.md#requirement-types). A component, category or tag is matched by name, so a profile's rule works in every project that uses the name. **Negate** reverses a condition.

Where a property has a fixed set of values, the value is chosen from it and not typed: a **status** is chosen by its label from the states of the rule's record type (for example Under review), and **is one of** offers the same states as a list to tick. A property with no fixed set, such as a tag, takes typed text.

### Requires

Each link requirement says:

| Field | Meaning |
| --- | --- |
| **Record types** | The types at the other end, counted together. |
| **Direction** | **From the record**: the judged record links to the other. **To the record**: the other record links to it, as an action links to the requirement it verifies. |
| **Link types** | Any link, untyped links only, or chosen link types. |
| **At least** and **At most** | How many different records must, and may, be linked. |
| **Linked record is in** | Any project (the default), or any of this project, a parent project and a child project: see [Cross-project traceability](./cross-project-traceability.md). |
| **Owner of linked record** | Any owner (the default), the organisation, or a project. Judges whether the record at the other end belongs to the organisation or to a project, for a type that either can own (a Strategy, for instance). |
| **Approval of linked record** | Any (the default), approved, or not approved. Judges whether the record at the other end has passed its approval. |
| **Conditions on the linked Engagement** | Shown when Engagement is a chosen record type: which persona it covers, which stakeholder group it includes, who facilitated it and whether it has taken place. See [Conditions on an engagement](#conditions-on-an-engagement). |
| **Label** | A name for this requirement on a record's status, in place of the generated description. |

An ended record, or one that no longer exists, is not counted.

The two conditions on the linked record narrow what is counted. Several record types at the other end share one pair of conditions; a type with its own pair is counted separately.

- **Approval** reads each record type's own states: a requirement is approved when its status is Approved, a Strategy when it is Approved or Active, a Pain Point when it is Accepted, Addressed or Closed, a Risk when it is Accepted. A record type with no approval step (a Persona, for instance) is not judged: it counts as neither approved nor not approved, so the condition never matches it.
- A baseline or approval that approves several records together counts each of them as approved when it judges the others, so two requirements that link to each other can be approved in one baseline. Approving one of them alone is still refused while the other is a draft; an approved [exception](./exceptions.md) is the way out.
- "Every linked record is approved" is a requirement over the chosen link types with **Approval of linked record** *Not approved* and **At most** 0. "Use organisation Strategy only" is a requirement over Strategies with **Owner of linked record** *A project* and **At most** 0.

### Conditions on an engagement

A rule can ask for an engagement that met particular people, so that an Architecture decision, for instance, is approved only after the review meeting it depends on. One engagement must meet every condition set; within a condition, any one of the choices is enough.

| Condition | An engagement counts when |
| --- | --- |
| **Covers persona** | The persona is recorded as covered, or a participating stakeholder represents it (an anonymous participant too, while Research extras are on). This is the engagement page's own list of personas covered. |
| **Includes stakeholder group** | The group is its audience, or a member of the group, or of a group beneath it, took part. |
| **Facilitated by** | The user or group is recorded as a facilitator. A group counts only where the group itself is recorded, not where one of its members facilitated alone. |
| **Has taken place** | Its date is today or earlier. A planned engagement does not count. |

```mermaid
flowchart LR
    D["Decision<br/>(Architecture)"] -->|"at least 1 link"| E["Engagement"]
    E -->|"covers persona"| P["Clinician"]
    E -->|"facilitated by"| G["Review board"]
    E -->|"has taken place"| T["Date is today or earlier"]
```

- Set **Refuse a forward change of status** for *Approved* to hold the decision back until such an engagement is linked.
- A rule keeps to the persona, group or person chosen, so renaming it changes the name shown and not the rule. If it is deleted, the rule shows a problem and no engagement meets the condition until the rule is changed. A user group that a rule names cannot be deleted.
- A project's rule may name the project's own personas and groups and the organisation's. A governance profile's rule may name only the organisation's.
- An exported file carries names, not identifiers. On import each name is looked up again; one that is not found is reported, and a rule left with an empty condition is not imported.
- For a formal sign-off by a group, use the [approval policy](./lifecycle-and-approval-policies.md) instead: a rule asks that a meeting took place, not that anyone approved the record.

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

## What a rule needs

A rule names record types, and sometimes sub-types such as a requirement type or a decision type, that a project must have before the rule can be met. The rule and the [required setup](./configuration-requirements.md) are therefore linked.

```mermaid
flowchart TD
    R["A rule names a module<br/>or a sub-type"] --> B{"Blocking, and cannot be<br/>met without it?"}
    B -->|yes| K["Kept: the module is switched on<br/>and the sub-type is added"]
    B -->|no| S["Recommended:<br/>Add to required setup"]
```

- **Kept**: in every project the rule applies to, the module cannot be switched off and the sub-type cannot be renamed, removed, hidden or disabled. Its screen shows the control as unavailable, with the reason. Changing the rule releases it.
- **Recommended**: what a Note or Warning rule names, and what is only one of several alternatives, is listed with **Add to required setup**.
- A module that the organisation does not have is listed as unavailable and is not switched on.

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
| **Approved records link only to approved records** | A requirement of the chosen type has no *Depends on* link to a record of the chosen type that is not approved. Enforced at manual and automated approvals only, so drafts may link to drafts. |
| **Uses organisation Strategy only** | A record has no link to a Strategy that a project owns. Offered when the Strategy type is available. |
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

The rules table names each rule's record type, level, requirement, source, what it is **Enforced at** and its state. **Show results** counts the records the rule applies to and how many meet it. The **Rules** tab of the project's **Traceability** page shows everyone the rules in effect, in three views:

- **Table**: each rule with its record type and level. Its actions menu offers **Show rule**, **Show results** and **Show record status**.
- **Tree**: the hierarchy the rules describe. See [Requirement hierarchy](./requirement-hierarchy.md).
- **Diagram**: every rule with its alternatives and conditions. An arrow points to the record a rule needs, so the context a project starts from is on the left. Select an arrow to read its rule.

The view chosen last is the one the tab opens with.

| The Diagram view of the Rules tab |
| --- |
| Each box is a kind of record and each arrow a rule, from the record that has the rule to the record it needs |
| ![Part of the rules diagram of the Product traceability profile: boxes for record types such as Requirement, Open Question and Decision, joined by arrows labelled with their link types](../../../static/img/screenshots/traceability-rules-diagram.png) |

## Permissions

| Action | Permission |
| --- | --- |
| Create, change, delete, hide and restore a project's rules | **Manage project traceability** (project administrators, project managers and the Traceability Manager role) |
| Create, change and delete a profile's rules | **Manage organisation traceability** (organisation administrators and the Organisation Traceability Manager role). |
| Read the rules in force | Any project member |
| See a record type's results and statuses | **View** on that record type |

Every change to a rule is recorded in the audit log. A project's rules, and the profile rules it hides, travel in its export and are copied to projects created from a [template](../../core-features/project-templates.md).
