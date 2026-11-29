---
sidebar_position: 50
---

# Overview

The Traceability & Governance module lets an organisation set the rules a project works under, instead of each project configuring them alone. This section covers its **Governance** half: policy for lifecycles, approvals, reviews and baselines, set once by the organisation as **profiles**, and a **Governance health** view of how a project stands against them.

For example, an organisation requires that every project passes a requirement through *Reviewed*, that Stakeholders may also decide change requests, that requirements are reviewed at least every 90 days, and that a stage baseline is refused when a requirement has no description. It writes this once as an Enforced profile; every project follows it, and one named project is exempt.

| Project admin: Baseline policy |
| --- |
| The checks in force for a project and the profile each comes from |
| ![Baseline policy page of the Falcon-3 Inspection Drone project listing the Required approvals and Required fields checks and the required Description field, each with the source Regulated programmes](../../../static/img/screenshots/governance-baseline-policy.png) |

## What Governance is, and is not

- **It sets and enforces policy.** A policy states who may approve, which states a record must pass through, how often it is reviewed and what must be true before a baseline.
- **It adds to the product's own rules and never removes one.** Without Governance, every record type behaves as it always has; a policy can only add approvers, require states, shorten a review interval or add a baseline check.
- **It is not a second workflow engine.** Each record type keeps its own states, locks and permissions. Governance supplies the policy that the one shared engine applies, so a record type behaves identically whichever module owns it.
- **It does not approve anything.** No policy, tool or setting approves a record on a person's behalf.

```mermaid
flowchart LR
    ORG["Organisation<br/>profiles"] --> POL["Effective policy<br/>of a project"]
    OWN["Project's own settings"] --> POL
    DEF["Built-in default<br/>of the record type"] --> POL
    POL --> ENG["Shared engine<br/>lifecycle · approval · review · baseline"]
    ENG --> REC["Requirements, Change requests,<br/>Decisions, Risks and the other governed types"]
    REC --> HLT["Governance health"]
```

## Governed record types

A record type is governed when it uses the shared engine. The built-in default of each type is its behaviour before Governance existed, so a project that configures nothing sees no change.

| Policy | Record types |
| --- | --- |
| Lifecycle | Requirement, Change request, Decision, Strategy, Future State, Guiding Principle, Pain Point, Open Question, Risk, Enhancement request, Persona, Stakeholder, Stakeholder need, Element, Connection, Diagram, State machine diagram, Compliance requirement assessment, Project stage, Component stage |
| Approval | Requirement, Change request, Decision, Strategy, Future State, Guiding Principle, Pain Point, Risk, Compliance requirement assessment |
| Review | Requirement, Risk, Compliance review, Stage phase, Stage review |
| Baseline | Every record type a baseline holds: Requirements and the records of each module that supports baselines |

A module that is not enabled for a project contributes no types to it. A module installed later adds its own types with no change to Governance.

## Parts of the module

The module has nine independently switchable parts, called [sub-components](../overview.md#sub-component-enablement-finer-grained-than-a-whole-module). The five below are the Governance half. When the module is enabled, all its parts are on; an administrator switches off those not wanted.

| Sub-component | What it provides |
| --- | --- |
| Lifecycle policies | Required states, a ban on skipping steps and a required stage workflow, in [profiles](./profiles.md) |
| Approval policies | Roles that may also approve a record type |
| Review policies | Review interval, reminder lead and default owner |
| Baseline policies | Checks that run before a baseline |
| Governance health | The Governance health page and its settings |

The other four parts (Traceability rules, exceptions, matrices and cross-project traceability) belong to the Traceability half: its **Traceability** page, rules under Project Administration, an **Exceptions** list, and the Traceability column and cards on records. A part switched off hides its screens and tools and keeps its data.

## Cross-project traceability

With this part on, traceability rules count the [links](../../core-features/links-and-traceability.md) between a project and its parent or child projects, so a requirement of a subsystem can be shown to derive from a requirement of its programme. A rule can require the other record to be in this project, a parent project or a child project. Switching the part off never removes or blocks a link.

Baseline and approval checks count every such link. An organisation administrator or Organisation Traceability Manager chooses what status screens count, under **Organisation Administration → Cross-project traceability**:

| Links counted on status screens | A person sees |
| --- | --- |
| **Projects the person can open** (default) | Only links into projects they have access to. A record can read as not meeting a rule for one person and meeting it for another, and a baseline can pass although their screen shows a gap. |
| **Every parent and child project** | The same result as everyone else. They learn that a qualifying link exists in a project they cannot open, never which record it reaches. |

A rule that can only be met by a link into another project is not evaluated while the part is off, and refuses nothing.

## Traceability matrices, coverage and link columns

With the **Traceability matrices** part on, the product reports what is linked to what. It needs no traceability rules, and it stores no copy of the links: every view is generated when it is asked for.

**On every record list.** An export, a record list report and the [requirements report](../../core-features/reports-and-export.md) gain one column for each link direction the listed records use, such as *Derives from* and *Is the source of*, naming the linked records by code. A linked record the person may not open is counted as *not shown* and never named. These columns are for reading: importing the file again writes nothing from them.

On screen, each list's column chooser offers the same link columns, hidden until chosen.

**Orphans.** An orphan is a record with no link to any record that exists and is not archived. Every record list and export has an **Orphans only** filter, and an orphan's page shows an **Orphan** badge.

**Matrices and coverage** are on the project's **Traceability** page, and available through the [MCP tools](./mcp-integration.md):

| Part | What it gives |
| --- | --- |
| Matrix | A first column of records and one to five further columns, each reached from the one before by links. Shown as a chain table (one row per path, with the gaps), or as a grid of rows against columns when there are two columns. Exported as CSV, PDF, Word, HTML, OpenDocument or Excel. |
| Saved matrices | A project's own, those of its parent when it has none, and those a [profile](./profiles.md) gives. Every project is also offered **Requirements to actions**, which it may hide. A matrix can also be generated without being saved. |
| Coverage | For each record type, its orphans and, with traceability rules on, how many records are complete, excepted or incomplete; for each matrix, how many first-column records reach each further column. |

What *verified* means is for the project to say: a matrix from requirements to their verifying records, or a rule that requires such a link, measures it. A link carried over when a requirement was made independent counts as *inherited*, not as reached, until a person confirms it.

A title that your organisation's [personal data policy](../../core-features/reports-and-export.md) leaves out of record exports is left out of a matrix file too, and the record is named by its code.

## Enabling the module

Traceability & Governance is **not** enabled by default. A server administrator makes it available to an organisation, and an organisation administrator turns it on, in the same way as every module (see [Modules → Overview](../overview.md#gating-entitlement--enablement--overrides)). Disabling the module hides its screens and ends the enforcement of its policy, and deletes no data.

## Roles and permissions

The module contributes four roles and five permissions, in addition to the core roles.

| Role | Scope | Permission granted |
| --- | --- | --- |
| **Organisation Governance Manager** | Organisation | Manage organisation governance (profiles and organisation-level policy), and manage project governance in every project |
| **Governance Manager** | Project | Manage project governance (a project's approval, review and baseline policy, its profile choices and its health settings) |
| **Organisation Traceability Manager** | Organisation | Chooses what status screens count across projects; manages profile traceability rules and matrices |
| **Traceability Manager** | Project | Manages the project's traceability rules and matrices |

Organisation administrators hold the organisation permission, and project administrators and managers hold the project permission within their project. Any project member can read a project's governance policy and health. Roles are described in [Roles, groups and access control](../../concepts/roles-groups-and-access-control.md) and [Role management](../../core-features/role-management.md).

## In this section

- [Profiles](./profiles.md): Enforced, Default and Opt-in, targets and exemptions.
- [Lifecycle and approval policies](./lifecycle-and-approval-policies.md): required states, skipping, stage workflows and approver roles.
- [Review policies](./review-policies.md): interval, reminder lead and default owner.
- [Baseline policies](./baseline-policies.md): the checks that run before a baseline.
- [Governance health](./governance-health.md): progress per record type, reviews due and check results, in three modes.
- [AI assistant (MCP) integration](./mcp-integration.md): the tools an AI assistant can call.
- [Known limitations](./known-limitations.md): what the module does not do yet.

## Where this fits

See [Modules → Overview](../overview.md) for the module system, [Lifecycles](../../core-features/lifecycles.md) for the project-level and organisation-level lifecycle settings that profiles extend, and [Stages and baselining](../../core-features/stages-and-baselining.md) for the baseline that the checks protect.
