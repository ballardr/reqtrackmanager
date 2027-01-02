/**
 * Module: modules/decisions/comparisons/EnforcedCriteria
 *
 * How a comparison shows what its type enforces: the padlock beside an enforced criterion, and the notice that lists the enforced
 * criteria that are missing or differ, with the button that applies them.
 *
 * Design decisions:
 * - The mark is a padlock whose tooltip names the type and what is fixed, so a name keeps its room in the matrix and the tables.
 * - Applying is always a person's action. Where it would delete values or change the scale of scores, the server asks first.
 *
 * External dependencies: `Notice`, `Tooltip`, `ExistingScoresDialog`, `partsApi`.
 */
import { Lock } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { Notice } from "../../../components/Notice";
import { Tooltip } from "../../../components/Tooltip";
import { enforcedReason } from "./enforcedText";
import { ExistingScoresDialog } from "./ExistingScoresDialog";
import { applyEnforcedCriteria } from "./partsApi";
import type { EnforcedApplied, ExistingAnswers } from "./partTypes";
import type { Comparison, Criterion, EnforcedGap } from "./types";
import { usePartsWrite } from "./usePartsWrite";
import "./matrix.css";

/** @param typeName The comparison type that enforces the criterion. */
export function EnforcedMark({ typeName }: { typeName: string }) {
  const id = useId();
  return (
    // The press pins the reason and does not open the row the mark stands in.
    <span className="enforced-mark" onClick={(event) => event.stopPropagation()}>
      <Tooltip label={enforcedReason(typeName)} wrap pinnable bubbleId={id}>
        <button type="button" aria-label={`Enforced by ${typeName}`} aria-describedby={id}><Lock size={14} aria-hidden="true" /></button>
      </Tooltip>
    </span>
  );
}

/** A criterion's name with the mark of its type where it is enforced. */
export function CriterionName({ criterion, children }: { criterion: Pick<Criterion, "enforced_by_type">; children: ReactNode }) {
  if (!criterion.enforced_by_type) return children;
  return (
    <span className="row" style={{ flexWrap: "nowrap", gap: "var(--space-1)", minWidth: 0 }}>
      {children}
      <EnforcedMark typeName={criterion.enforced_by_type} />
    </span>
  );
}

const counted = (count: number, done: string) => `${count} ${count === 1 ? "criterion" : "criteria"} ${done}`;

/** What applying did, for example `2 criteria added, 1 criterion changed.` */
function appliedText({ criteria_added: added, criteria_changed: changed }: EnforcedApplied): string {
  const parts = [added > 0 && counted(added, "added"), changed > 0 && counted(changed, "changed")].filter(Boolean);
  return parts.length > 0 ? `${parts.join(", ")}.` : "The comparison has every enforced criterion.";
}

/**
 * @param projectId / comparison The comparison.
 * @param gaps What is missing or differs; nothing is drawn for none.
 * @param onApplied Called after the criteria were applied; left out for a reader who may not change the comparison.
 */
export function EnforcedCriteriaNotice({ projectId, comparison, gaps, onApplied }: {
  projectId: string;
  comparison: Comparison;
  gaps: EnforcedGap[];
  onApplied?: () => void;
}) {
  const write = usePartsWrite(() => onApplied?.());
  const [answers, setAnswers] = useState<ExistingAnswers>({});
  if (gaps.length === 0) return null;
  const apply = (given: ExistingAnswers) => {
    setAnswers(given);
    void write.submit(() => applyEnforcedCriteria(projectId, comparison.id, comparison.row_version, given), appliedText);
  };
  return (
    <>
      <Notice
        tone="warning" title="Enforced criteria are missing or differ" label="Enforced criteria"
        action={onApplied && <button type="button" className="btn" disabled={write.busy} onClick={() => apply({})}>Apply enforced criteria</button>}
      >
        The type {comparison.comparison_type_name} enforces evaluation criteria. The comparison cannot be concluded until they are applied.
        <ul>{gaps.map((gap) => <li key={gap.label}>{gap.text}</li>)}</ul>
        {write.error && <p role="alert">{write.error}</p>}
      </Notice>
      {write.question && (
        <ExistingScoresDialog
          key={write.question.field} question={write.question} deleteTitle="Delete the values of the changed criteria?"
          deleteLabel="Delete values and apply" onCancel={write.clear} onAnswer={(answer) => apply({ ...answers, ...answer })}
        />
      )}
    </>
  );
}
