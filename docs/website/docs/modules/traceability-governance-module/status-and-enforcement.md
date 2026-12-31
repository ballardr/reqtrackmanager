---
sidebar_position: 58
---

# Status and enforcement

Every record that a [traceability rule](./traceability-rules.md) applies to has a status. It is computed from the current links each time it is read, so it needs no refresh and cannot be set manually.

## Record status

| Status | Meaning |
| --- | --- |
| **Complete** | Every rule that applies is met. |
| **Excepted** | A rule is not met and an approved [exception](./exceptions.md) covers it. It is not coverage, and is never shown as met. |
| **Inherited** | A rule is met only through links carried over from another record, which no person has confirmed. |
| **Incomplete** | A rule is not met. |
| **Not applicable** | No rule applies. |

Where rules differ, the record shows the most serious: Incomplete, then Inherited, then Excepted, then Complete.

```mermaid
flowchart LR
    R["A rule and the record's links"] --> S{"Does it hold?"}
    S -->|"yes, with confirmed links"| M["Met"]
    S -->|"yes, only with carried-over links"| I["Inherited"]
    S -->|"no"| U["Not met"]
    I -->|"Confirm link"| M
    I --> E["Excepted<br/>(approved exception)"]
    U --> E
```

A link carried over, for example when a requirement's alias is made independent, has a note saying where it came from. [Confirm link](../../core-features/links-and-traceability.md#carried-over-links) removes the note.

## Where status is shown

| Place | What it shows |
| --- | --- |
| **Traceability** column on record lists | Each record's status. Shown by default where a rule applies; it can be hidden in the column chooser. |
| **Traceability** card on a record | Every rule that applies, each link requirement with how many records are linked, and where a Blocking rule is enforced. |
| **Traceability → Coverage** | Figures per record type, and the status of every record of a type with **Show record status**, which filters by status and by project. |
| **Traceability → Rules** | The rules in effect, and the figures of one rule with **Show results**. |

| A record's status |
| --- |
| The Traceability card of an excepted requirement, naming the exception that covers it, with the Exceptions card beneath |
| ![A requirement page of the Falcon-3 Inspection Drone project with a Traceability card marked Excepted, listing each rule with its level and link counts, and an Exceptions card with a covering exception](../../../static/img/screenshots/traceability-record-status.png) |

| Status on a record list |
| --- |
| The Traceability column of the requirements list, with an excepted record shown apart from complete ones |
| ![The requirements list of the Falcon-3 Inspection Drone project with a Traceability column showing Complete, Incomplete and Excepted](../../../static/img/screenshots/traceability-list-column.png) |

## Enforcement levels

| Level | Effect |
| --- | --- |
| **Note** | Records that do not meet the rule are reported. |
| **Warning** | They are highlighted. |
| **Blocking** | A baseline or an approval can be refused, where the baseline policy runs the traceability check. A link or a forward change of status can be refused too, by the rule's own options. |

No level stops a record being created or edited. The rule's own options are described under [Refusing a link when it is made](#refusing-a-link-when-it-is-made) and [Refusing a change of status](#refusing-a-change-of-status).

## From status to refusal

A Blocking rule refuses a baseline or an approval only when a [baseline policy](./baseline-policies.md) in force runs the **Traceability rules** check. The rules table and each record say which it is:

| Shown | Meaning |
| --- | --- |
| **Enforced at** | Where the rule refuses: stage baselines, manual baselines, manual approvals, automated approvals. A rule may name fewer points than the policy runs. |
| **Not enforced: Baseline policies are off** | The Baseline policies part is disabled. |
| **Not enforced: The baseline policy does not run the traceability check** | No policy in force enables it. |
| **Not enforced: No enabled check covers this record type** | The record type is in none of the baselines or approvals the check runs for. |
| **Not enforced: The rule is set to refuse only at points the policy does not run** | The rule's **Enforced at** names none of the points where the policy in force runs the check. |
| **Not enforced: The rule is switched off or hidden** | The rule is not in effect. |
| **Not enforced: The rule needs cross-project traceability, which is off** | The rule can be met only by a link into another project. |

```mermaid
flowchart TD
    A["A stage or manual baseline, or an approval"] --> C{"Does the baseline policy run<br/>the traceability check here?"}
    C -->|no| OK["Proceeds"]
    C -->|yes| R{"Every Blocking rule met<br/>or excepted, for every record covered?"}
    R -->|yes| OK
    R -->|no| NO["Refused, naming each record and rule<br/>Nothing is approved or stored"]
```

Note and Warning rules never refuse. An **Inherited** record fails the check; an **Excepted** one passes it.

A refused approval, move, baseline or link leaves a notice on the page. It names the check that failed and links to each record in the way that you may open; records you may not open are counted, not named. The notice stays until you close it, so the records can be opened one after another.

## Refusing a link when it is made

A Blocking rule whose requirement has a **maximum** (for example "at most one Stakeholder Requirement") can refuse a link at the moment a person, the API or an AI client makes it. The option **Refuse a link that exceeds a maximum** is on for a new rule and off for a rule that existed before the option was added, so no link that was valid before is refused after an upgrade.

```mermaid
flowchart TD
    L["A link is made"] --> R{"Does an enabled Blocking rule with the option on<br/>apply to a record at either end?"}
    R -->|no| OK["The link is made"]
    R -->|yes| X{"Does the link take a requirement of the rule<br/>past its maximum, so the rule is unmet?"}
    X -->|no| OK
    X -->|yes| E{"Does an approved exception<br/>cover the record?"}
    E -->|yes| OK
    E -->|no| NO["The link is refused, naming the rule and the requirement<br/>Nothing is created"]
```

- Both ends are judged, each by the rules of its own project. A link that adds no record to a count (the record at the other end is already counted through another link) is not refused, and neither is a link when another part of the rule still holds.
- The message names the rule and the requirement and never another record.
- A link made by a baseline, a change request approval, a project import or a template is not refused: those restore or replay links that were already accepted. The rule still reports the record as unmet at a baseline or an approval.
- A deployment can switch off the log line each refusal writes with `LINK_REFUSAL_LOG_ENABLED=false`; see the [configuration reference](../../installation-deployment/configuration-reference.md).

## Refusing a change of status

A Blocking rule can refuse to move a record forward while the record does not meet it, for example "an Open Question cannot be completed until a Decision resolves it". The option **Refuse a forward change of status** is off until it is chosen, and needs no baseline policy.

```mermaid
flowchart TD
    M["A record is moved forward"] --> S{"Does the rule check the new status,<br/>or one the move skips?"}
    S -->|no| OK["The record moves"]
    S -->|yes| R{"Is the rule met, as if the record<br/>were already in the new status?"}
    R -->|yes| OK
    R -->|no| E{"Does an approved exception<br/>cover the record?"}
    E -->|yes| OK
    E -->|no| NO["The move is refused, naming the rule<br/>and what is missing"]
```

- The rule is checked before **Every forward change**, or only before the statuses chosen.
- A move back to an earlier status is never refused, and neither is withdrawing, abandoning or archiving a record.
