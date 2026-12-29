---
sidebar_position: 60
---

# Matrices and coverage

With the **Traceability matrices** part on, the product reports what is linked to what. It needs no traceability rules, and it stores no copy of the links: every matrix, coverage figure and column is generated from the current links when it is asked for. Only a matrix's definition is saved.

## Matrices

A matrix is a first column of records and one to five further columns, each reached from the column before by links. It is on the **Matrices** tab of the project's **Traceability** page, which lists each matrix with its number of **First-column records** and its **Reach**: how many of those records have a record in each further column. The figures are computed from every link, so they follow the list; a matrix that is unavailable or not in effect shows a dash.

```mermaid
flowchart LR
    C1["First column<br/>Business Requirement"] -->|"links"| C2["Column 2<br/>Stakeholder Requirement"] -->|"links"| C3["Column 3<br/>Project Requirement"]
```

Each column chooses its record types, link types, direction and, optionally, projects. The first column can be limited by sub-type and by conditions.

| Layout | What it shows |
| --- | --- |
| **Chain table** | One row for each path through the columns, with the gaps. |
| **Grid** | First-column records against second-column records, for a matrix with two columns. |

| A matrix |
| --- |
| A saved matrix from Business Requirements to the Stakeholder and Project Requirements linked to them |
| ![The Matrices tab of the Falcon-3 Inspection Drone project with the list of matrices and the chain table of Business to project requirements below it](../../../static/img/screenshots/traceability-matrix.png) |

- **Gaps only** keeps the rows with a missing link. Tag, component and project filters narrow the first column.
- **Generate an unsaved matrix**, in the actions menu, answers a question without saving it; **Save as a matrix** keeps it.
- A matrix downloads as CSV, PDF, Word, HTML, OpenDocument or Excel.
- A record you may not open is never named: it is counted as *not shown*, and is not a gap.

### Starting from a template

**New matrix from template**, the second choice of **New matrix**, starts from a built-in definition. Choose the template and the types it means; the matrix opens in the editor, filled in, and nothing is saved before **Create**. Anyone may use **Generate from a template**, in the actions menu, to generate one without saving it.

| Template | Columns |
| --- | --- |
| **Requirements to verifying actions** | Requirements, then their actions. |
| **Business to Stakeholder to Project requirements** | The three requirement types, following *Derives from*. |
| **Stakeholder requirements to Project requirements** | The two requirement types, following *Derives from*. |
| **Pain Points to Decisions** | Pain points, then the decisions that *Addresses* links connect to them. |
| **Generic: one record type to another** | Any two record types, following any link. |

Types and links are preselected as for [rule templates](./traceability-rules.md#starting-from-a-template). A template whose record types are unavailable is not offered. A profile's **Matrices** tab offers the same templates.

### Where saved matrices come from

A project is offered its own matrices (or its parent's, when it has none), those of the [profiles](./profiles.md) that apply, and the built-in **Requirements to actions**. It can hide a built-in or optional profile matrix and show it again, but not one of an Enforced profile.

## Coverage

The **Coverage** tab says how complete the project's links are. It is computed from every link, so a large project takes a while.

For each record type it gives the number of records, **orphans**, the share linked and, with rules on, the share meeting the rules and how many are excepted or incomplete. Search by name, or use **Coverage gap** to list the types that have orphans, have unmet rules or have no rule.

| Coverage |
| --- |
| Record types with their orphans and rule standing |
| ![The Coverage tab of the Falcon-3 Inspection Drone project with the Record types and Matrices tables](../../../static/img/screenshots/traceability-coverage.png) |

The rules themselves, with the results of each, are on the [Rules tab](./traceability-rules.md).

What *verified* means is for the project to say: a matrix from requirements to their verifying records, or a rule that requires such a link, measures it. A link carried over from another record counts as *inherited*, not as reached, until a person confirms it. An excepted record is counted apart, never as complete.

## Orphans and link columns on every list

These need only the **Traceability matrices** part, on every record list, export and record list report.

- An **orphan** is a record with no link to any record that exists and is not ended. Filter a list or export with **Orphans only**; an orphan's page shows an **Orphan** badge.
- **Link columns**: one for each link direction the listed records use, such as *Derives from* and *Is the source of*, naming the linked records by code. On screen they are in the column chooser, hidden until chosen. In an export, report and the [requirements report](../../core-features/reports-and-export.md) they are added automatically. A linked record you may not open is counted as *not shown*. Importing the file again writes nothing from them.

A title that your organisation's [personal data policy](../../core-features/reports-and-export.md) leaves out of record exports is left out of a matrix file too, and the record is named by its code.

## Reports

The **Reports** page offers the same figures as three reports (and a fourth for the policy), so they can be saved, embedded as tables in a [custom report layout](../../core-features/custom-reports/overview.md), included in a report pack and read by an AI assistant. Each applies the permissions of the person who runs it, so a record type you may not view is neither counted nor named.

| Report | Contents | Options |
| --- | --- | --- |
| **Traceability matrices** | Each matrix in effect as a table, laid out as in a PDF or Word file | Matrix, Layout (Chain or Grid), Gaps only |
| **Traceability coverage** | Record types with their orphans and rule standing, and the reach of each matrix | none |
| **Traceability exceptions** | Each [exception](./exceptions.md) with its status, record, rule, expiry, review date, decision and whether it is in force | Status, Open only, Include ended |
| **Governance policy summary** | The [policy](./profiles.md#the-policy-summary) of the organisation's profiles, or in effect for the project, with each row's source and the exemptions | Profile |

A matrix larger than a document allows (see Limits) is left out of the matrices report with a note; generate it on screen or download its CSV.

## Limits

| Output | Limit |
| --- | --- |
| Screen | 500 rows; download a file for more |
| PDF and Word | 5,000 rows and 40 columns |
| Other files | 50,000 rows and 250,000 cells |
| Saved matrices | 100 for each project or profile |

## Permissions

Any project member can generate a matrix, saved or not, and sees the records they may view. Saving, changing, hiding and restoring a project's matrices needs **Manage project traceability**; a profile's needs **Manage organisation traceability**.
