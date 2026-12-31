---
sidebar_position: 63
---

# Known limitations

## Not built yet

- **Some record pages have no Traceability or Exceptions card.** A record with no page of its own (a research finding, a stakeholder group, a Compliance requirement) shows none; request its exception from the Traceability page's **Exceptions** tab.
- **Coverage is for one project.** A parent project reads each sub-project's coverage; the figures are not summed, since rules and matrices belong to each project.
- **Large projects are slow in places.** At around 20,000 requirements, Coverage, Governance health with every check and the **Orphans only** filter take longer than other screens, as do matrix and status views across about thirty nested projects. Figures are in [Sizing and performance](../../installation-deployment/sizing-and-performance.mdx).
- **Traceability columns are not sortable.** The **Traceability** and link columns on a record list cannot be sorted by; use the record status view on the Traceability page's **Coverage** tab to order records by status.
- **A project's lifecycle policy has no Governance screen of its own.** It is set on the existing [Lifecycles](../../core-features/lifecycles.md) page, which names the profile behind each required state.
- **Custom record states.** An organisation cannot define its own states for a record type. Each type keeps its states, locks and checks; a project's stage and component statuses are the one exception, because they follow the type of status a [workflow](../../core-features/stages-and-baselining.md) defines.
- **No minimum number of approvers.** An approval policy says who may approve; it cannot require two approvals.
- **Review interval is applied to Requirements, Risks and Traceability exceptions.** For the other record types with a review schedule, the interval has no effect; the reminder lead and default owner do.

## By design

- **Disabling traceability never disables links.** Linking is core; the module only reads links.
- **Rules and matrices count what exists now.** Nothing is stored for a past date.
- **Exceptions take no links.** An exception names its record and rule in its own fields.
- **An approval policy editor can make themselves an approver.** A holder of a governance permission can name a role they hold or a group they belong to. Approval separation still applies, and each change is audited.
- **A project role of this module alone does not open the project's settings pages.** A Governance Manager or Traceability Manager who does not also manage the project's settings (project manager, project administrator or organisation administrator) uses the right through the API or an AI assistant.
- **A project cannot relax an organisation's profile.** Policy otherwise only adds; the one restriction is **Only these may approve** on an approval policy.
- **The right to grant a required group's roles is not checked by default.** An organisation administrator [switches it on](./required-groups.md#the-right-to-grant-a-groups-roles).
- **A project's own profile binds the projects nested in it.** A project's governance managers can create an Enforced [profile](./profiles.md#profiles-a-project-owns) that applies to every project nested in it, without those projects' managers agreeing. They are notified, the owner can exempt a project, and the organisation can disallow the kind or allow it for named projects only.
- **A refused project keeps its policy, not in effect.** Where the organisation does not [let a project define its own](./project-policies.md) policy of a kind, what it holds is kept and ignored; any control it added, including an approval restriction, stops with it. The organisation sees the effect before it saves.
- **A project cannot lift an Enforced profile.** Within a project it is lifted only by an exemption, which an organisation administrator or Organisation Governance Manager adds.
- **Switching the module off above the project lifts every profile.** An organisation administrator, or a server administrator through entitlement, can switch it off after a confirmation. The confirmation is part of the screens; a direct API call changes the switch without it.
- **An import never relaxes an Enforced profile.** A project import carries no exemption and cannot opt out of an Enforced profile.
- **A project's choice does not reach its nested projects.** Reach down the hierarchy is the organisation's decision.
- **Health shows counts, never titles.** A person without permission to view a record type sees no figure for it.
- **Baseline checks in a snapshot need a runner.** Without one, only a person pressing Refresh now runs them.
- **No tool deletes a profile, adds an exemption, changes or deletes a rule or matrix, or approves anything.** Each stays a person's act.

- **A policy file can hold an email address.** A review policy's default owner is exported by email address so that it can be matched in another organisation. The export is recorded in the audit log with counts only.
- **A project's in-effect export is not limited to rows the project owns.** An organisation rule the project has hidden is still written with its profile, and importing the file into a project makes the project's own copy.
- **A policy file merges unless Replace is chosen.** With the default a file never deletes or narrows; with Replace it removes what the file lacks, but an Enforced profile that exists takes only additions from a file and is never removed by one.
- **A setup file can hold an email address.** A health check runner and a review policy's default owner are exported by email address. The export is recorded in the audit log with section names only.
- **Replace is not offered for single values.** The module switches and the health, cross-project and group-authority settings are set from a file, never reset by one.

## Where this fits

See [Overview](./overview.md) for what the module does support.
