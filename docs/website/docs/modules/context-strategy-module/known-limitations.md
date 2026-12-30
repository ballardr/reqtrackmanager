---
sidebar_position: 22
---

# Known limitations

- **Resolving an Open Question is separate from its Decision.** Linking a Decision that resolves a question does not mark the question Resolved.
- **A Guiding Principle has no type.** Principles cannot be filtered or grouped by type as Pain Points can; use [tags](../../core-features/tags.md).
- **No approval control per record type on this module's own screens.** Who may approve, activate or resolve one kind of record is set with a [custom role](../../core-features/role-management.md).
- **An intentional limitation can't yet be linked to its product tier.** Pain Points can be flagged intentional and are reported separately ([Pain point scoring](./pain-point-scoring.md#intentional-limitations), [R9 Upgrade drivers](./report-reference.md#r9-upgrade-drivers)), but the *intentional in* / *removed by* links to a product tier are reserved until the Product Tiers module exists, so R9 groups by Pain Point rather than by tier for now.
- **Organisation-wide R1 matrix colours come from one project.** When an organisation report spans projects with different rating-band overrides, the matrix uses the first project's bands.
- **Pain Point and Open Question have no supersession concept.** Unlike Strategy and Guiding Principle, there's no "this record supersedes that one" relationship for either — a Pain Point believed obsolete is instead recorded as a **Duplicate of** another, and there's no equivalent mechanism for Open Question at all.

## Where this fits

See [Overview](./overview.md) for what the module *does* support.
