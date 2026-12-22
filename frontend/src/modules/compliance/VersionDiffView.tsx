/**
 * Module: modules/compliance/VersionDiffView
 *
 * The five categories of a standard-version diff (§27): added, removed, modified, replaced and re-mapped requirements. The one
 * drawing of a `StandardVersionDiff`, shared by the read-only comparison (`VersionDiffModal`) and the preview of a version
 * migration (`MigrateVersionModal`), so both read the same.
 *
 * Responsibilities:
 * - Draw each category with its count and a "None." state.
 * - Let a caller add a control to each replaced row (the migration's carry-forward choice).
 *
 * Dependencies: none beyond the diff types.
 */
import type { ReactNode } from "react";

import type { ComplianceRequirementSummary, ReplacedRequirement, StandardVersionDiff } from "./types";

function requirementLabel(requirement: ComplianceRequirementSummary): string {
  return `${requirement.reference ? `${requirement.reference} — ` : ""}${requirement.name}`;
}

/**
 * @param diff The diff to draw.
 * @param versionLabel Names a version of the diff by its id.
 * @param replacedControl A control drawn after each replaced row, for a caller that lets the person act on it.
 */
export function VersionDiffView({
  diff, versionLabel, replacedControl,
}: {
  diff: StandardVersionDiff;
  versionLabel: (versionId: string) => string;
  replacedControl?: (row: ReplacedRequirement) => ReactNode;
}) {
  return (
    <div className="stack">
      <p className="text-muted" style={{ margin: 0 }}>
        Comparing {versionLabel(diff.old_version_id)} (older) to {versionLabel(diff.new_version_id)} (newer).
      </p>

      <DiffSection title={`Added (${diff.added.length})`}>
        {diff.added.map((row) => <li key={row.requirement.id}>{requirementLabel(row.requirement)}</li>)}
      </DiffSection>

      <DiffSection title={`Removed (${diff.removed.length})`}>
        {diff.removed.map((row) => <li key={row.requirement.id}>{requirementLabel(row.requirement)}</li>)}
      </DiffSection>

      <DiffSection title={`Modified (${diff.modified.length})`}>
        {diff.modified.map((row) => (
          <li key={row.new_requirement.id}>
            {requirementLabel(row.new_requirement)}
            <span className="text-muted"> (changed: {row.changed_fields.join(", ")})</span>
          </li>
        ))}
      </DiffSection>

      <DiffSection title={`Replaced (${diff.replaced.length})`}>
        {diff.replaced.map((row) => (
          <li key={row.mapping_id}>
            {row.old_requirement.name} → {row.new_requirement.name}
            <span className="text-muted">
              {" "}
              ({row.implies_equivalence ? "eligible for assessment carry-forward" : "not eligible for carry-forward"})
            </span>
            {replacedControl?.(row)}
          </li>
        ))}
      </DiffSection>

      <DiffSection title={`Re-mapped (${diff.re_mapped.length})`}>
        {diff.re_mapped.map((row) => (
          <li key={row.new_requirement.id}>
            {requirementLabel(row.new_requirement)}
            <span className="text-muted"> — mapping links may need re-establishing</span>
          </li>
        ))}
      </DiffSection>
    </div>
  );
}

function DiffSection({ title, children }: { title: string; children: ReactNode }) {
  const isEmpty = Array.isArray(children) ? children.length === 0 : false;
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <h4 style={{ margin: 0 }}>{title}</h4>
      {isEmpty ? <p className="text-muted" style={{ margin: 0 }}>None.</p> : <ul style={{ margin: 0 }}>{children}</ul>}
    </div>
  );
}
