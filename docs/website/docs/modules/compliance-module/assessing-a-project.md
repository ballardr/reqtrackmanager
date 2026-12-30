---
sidebar_position: 3
---

# Assessing a project

Once a standard version is [published](./data-model-and-lifecycle.md#standards-lifecycle), a Compliance Manager assigns it to a project. From there, the project's Project Manager or Compliance Officer(s) work through the assessment.

## The five things an assessment tracks

- **Applicability** — each requirement is marked Applicable or Not Applicable (with a mandatory justification for Not Applicable), inherited down the requirement hierarchy: marking a parent section Not Applicable makes its children Not Applicable too, unless a child is explicitly overridden back to Applicable. Not Applicable requirements never count against the compliance percentage.

  For example, marking "Section 4 — Physical Security" Not Applicable with the justification "fully outsourced to a colocation provider covered by its own SOC 2 report" cascades Not Applicable to every requirement underneath it. If one of those child requirements turns out to still apply — say, a badge-access log requirement the project's own team is separately responsible for — it can be flipped back to Applicable individually without disturbing the rest of the section.

- **Compliance status** — an applicable requirement is assessed Not Started / In Progress / Compliant / Non-Compliant / Blocked / Pending Review / Rejected (a mandatory justification is required for Non-Compliant). A Non-Compliant status with its justification is exactly the kind of thing the [dashboards](#overall-status-and-dashboards) below and the [notification sweeps](./reviews-and-notifications.md#notification-triggers) both surface without anyone having to go looking for it.

- **Required actions** — each requirement's required actions get their own per-project assessment (status, assignee, due date, completion). The assignee is a user or a group of the organisation or the project, independent of the requirement's overall compliance status. A requirement can be marked Compliant while one of its required actions (say, an annual penetration test) is still open with a future due date — the two are tracked, and can be reported on, separately.

- **Evidence** — a piece of evidence (a certificate, test report, or similar; each has a record code such as `EVD-001`) can support one or many requirements and/or required actions at once. Evidence can carry an expiry date; the module tracks Valid / Expiring Soon / Expired independently, and a revalidation records the previous and new expiry alongside who did it and why, without losing that history. Evidence is linked from the requirement's panel, and from each required action in the same panel, so an action can cite its own evidence apart from the requirement's. A single penetration-test report, for instance, might support several requirements at once across "network security" and "vulnerability management" sections — uploading it once and linking it to each is enough; there's no need to duplicate the file per requirement. On the project's **Evidence** tab, opening a row takes you to the evidence's own page: its details, files, revalidation history, links to other records and activity, with Edit, Revalidate and Archive in its header. A search result or an expiry notification opens the same page.

- **Links to requirements** — a requirement links to the clauses it satisfies from its own **Links** panel, under **Compliance standard clause**, like any other link; the clause's page is the Standards page. See [Links and traceability](../../core-features/links-and-traceability.md#the-links-panel).

- **Approval/sign-off** — a formally distinct step from assessment: an assessed requirement is submitted for approval, then approved or rejected, with the decision and its rationale retained. A material change afterwards (the applicability decision changing, or linked evidence being archived/revalidated) automatically flags an approved or pending requirement as **Requires Re-assessment**, so a stale sign-off is never silently left looking current.

| Assessing a standard |
| --- |
| One standard's assignment: overall compliance status, per-status breakdown, and the requirement tree with each requirement's applicability, status, and approval state |
| ![ASA-1 assignment page with an Overall compliance status card showing Non-compliant and a status breakdown, and the Requirements tab listing the clauses of the standard](../../../static/img/screenshots/compliance-assessment-view.png) |

```mermaid
stateDiagram-v2
    [*] --> NotAssessed
    NotAssessed --> Assessed: assess compliance status
    Assessed --> PendingApproval: submit for approval
    PendingApproval --> Approved: approve
    PendingApproval --> Rejected: reject
    Approved --> RequiresReassessment: material change
    PendingApproval --> RequiresReassessment: material change
    RequiresReassessment --> Assessed: re-assess
```

A project can turn off the **Pending approval** step under **Project Admin → Lifecycles**: an assessed requirement is then approved or rejected directly, still only by a person who may approve and, where the organisation requires it, not by the person who assessed it. A reassessment or a material change still returns an approved assessment to Assessed or Requires reassessment, whatever the project turned off.

Every applicability/status/approval change is logged to the same audit trail every other ReqTrackManager mutation goes through, viewable per-requirement as its own compliance history.

## Overall status and dashboards

For each assignment, the module calculates a compliance percentage (compliant applicable requirements ÷ all applicable requirements), an overall compliance state (Compliant / Non-Compliant / In Progress / Not Applicable), and an overall approval state — kept as two separate figures, since a project can be 100% compliant while still Pending Approval. For example, an assignment with 50 applicable requirements, 42 of them Compliant and the rest In Progress, reports 84% and an overall state of In Progress — its approval state is tracked and shown alongside that, independently, rather than folded into the same number.

A project's own Compliance page has three tabs, each with a search and filters that are kept in the page address:

- **Standards** lists the assigned standards with these figures. Search by the name of the standard, and filter by **Compliance**, **Standard version** and **Target date** (overdue, due within 30 days, or none set); **Show archived** adds archived assignments.
- **Evidence** lists the evidence supplied for the project's requirements.
- **Outstanding** lists Non-Compliant requirements, outstanding required actions, expiring or expired evidence, and reviews due. Search by the requirement or the standard, and filter by standard, version and section.

The search narrows the list on screen only; an exported report is not limited by it.

The organisation-wide figures are on the Organisation Overview (the Compliance summary and Compliance attention widgets, including a "standards with the most outstanding issues" summary) and on two tabs of the **Compliance standards** page, beside the list of standards:

- **By standard** shows each standard with the projects assigned to it and their states, or each project with its standards.
- **Outstanding** lists the Non-Compliant requirements, assessments awaiting approval, outstanding required actions, expired or expiring evidence, and reviews due or overdue, across every project.

Both tabs are filtered, and exported, from the side panel. They are offered to a person who holds the Compliance Manager role (or is an organisation administrator) in at least one organisation; a person in several organisations sees every one of them until the **Organisation** filter chooses one, and each row names its organisation: in an **Organisation** column on By standard, and as a label at the start of each item on Outstanding. A report is produced for one organisation, so **Export** appears once the filter has chosen one. On the **By standard** tab, **Assign standard** assigns a standard version to a project of the organisation chosen by the filter, without opening that project. The list of standards has the same **Organisation** filter, and each standard states its organisation; **Compliance settings** is in the page's actions menu. The tiles of the Compliance summary widget open the matching tab already filtered.

## Where this fits

See [Data model and standards lifecycle](./data-model-and-lifecycle.md) for what a standard/version/requirement actually is before it's assigned, [Scheduled reviews and notifications](./reviews-and-notifications.md) for how people are kept aware of what an assessment needs next, and [Reporting and export](./reporting-and-export.md) for turning an assessment into a PDF/CSV report.
