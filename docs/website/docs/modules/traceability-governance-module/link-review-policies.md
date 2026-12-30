---
sidebar_position: 53.5
---

# Link review policies

A **link review policy** says what happens to a link whose other record is Withdrawn, Rejected or Abandoned. The link is always [marked for review](../../core-features/links-and-traceability.md#links-to-records-that-left-force); the policy decides what the mark causes for the record that holds the link.

## Rows

A policy is a list of rows. Each row names a **record type** (the record that holds the link, or every type) and a **link type** (or every link type), and sets three effects.

| Effect | What it does |
| --- | --- |
| **Review required** | The record cannot be approved, baselined or moved forward along its state path while a marked link is unhandled. The refusal names how many links need handling, never the record that left force. This is the baseline and approval check *Links reviewed*. |
| **Not valid** | A [traceability rule](./traceability-rules.md) does not count the marked link, so a rule that needs it reports the link as set aside until it is handled. |
| **Notify** | Tells the owner of the record that holds the link and the project managers when a link is marked. On by default; the person who caused the mark is not told. |

With no row for a record type and link type, the link is marked, the owner and project managers are told, nothing is refused and rules still count the link. A row for one record type and link type applies before a row that names every type.

An abandoned record counts towards a traceability rule unless a row sets its links aside.

## Where a policy comes from

```mermaid
flowchart TD
    P["Governance profiles that apply"] --> E["Rows in force"]
    O["The project's own rows"] --> E
    A["The nearest parent project's rows"] -->|"when the project has none"| E
    E --> M["A marked link"]
```

- A **profile** holds rows under **Link review** on its **Lifecycle and review** tab and applies them to the projects it reaches, like its other policies.
- A **project** with rows of its own uses them with those of its profiles; a project with none follows the nearest parent project. **Use inherited value** returns a project to its parent's rows.
- An organisation decides under [Project policies](./project-policies.md) whether projects may keep rows of their own.

A policy file and a setup file carry the rows with the rest of the governance policy. They also travel in the project and organisation export, and a project made from a template keeps them.

## Governance health

The **Links to review** figure on the Health tab counts the marked links still to be handled in a project.

## Permissions

Reading needs membership of the project. Changing a project's rows needs the right to manage the project's governance, and a profile's rows need the organisation's governance right. Every change is recorded in the activity of the project or profile.
