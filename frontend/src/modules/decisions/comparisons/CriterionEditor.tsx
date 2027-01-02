/**
 * Module: modules/decisions/comparisons/CriterionEditor
 *
 * The criterion dialog with its save, for every tab that opens a criterion.
 *
 * Design decisions: a new type, scoring method or way of giving the value can leave values that the criterion can no longer hold, and a new
 * scale leaves scores given on the old one. The server then asks first, one question at a time, and every answer is sent with the change.
 *
 * External dependencies: `CriterionDialog`, `ExistingScoresDialog`, `partsApi`.
 */
import { useState } from "react";

import { CriterionDialog } from "./CriterionDialog";
import { ExistingScoresDialog } from "./ExistingScoresDialog";
import type { CriterionValues } from "./partTypes";
import { addCriterion, updateCriterion } from "./partsApi";
import type { Comparison, Criterion } from "./types";
import { usePartsWrite } from "./usePartsWrite";

/**
 * @param projectId / comparison The comparison.
 * @param criterion The criterion; null for a new one.
 * @param editable Whether the person may change it.
 * @param onChanged Called after a save.
 * @param onClose Closes the dialog.
 */
export function CriterionEditor({ projectId, comparison, criterion, editable, onChanged, onClose }: {
  projectId: string;
  comparison: Comparison;
  criterion: Criterion | null;
  editable: boolean;
  onChanged: () => void;
  onClose: () => void;
}) {
  const comparisonId = comparison.id;
  const write = usePartsWrite(onChanged);
  const [values, setValues] = useState<CriterionValues | null>(null);

  async function save(next: CriterionValues) {
    setValues(next);
    const saved = await write.submit(
      () => (criterion ? updateCriterion(projectId, comparisonId, criterion.id, next) : addCriterion(projectId, comparisonId, next)),
      criterion ? "Criterion updated." : "Criterion added.",
    );
    if (saved) onClose();
  }

  return (
    <>
      <CriterionDialog
        projectId={projectId} comparisonId={comparisonId} criterion={criterion} editable={editable} error={write.error}
        scale={{ min: comparison.scale_min, max: comparison.scale_max }} isIndependent={comparison.scoring_mode === "independent"}
        onSave={(next) => void save(next)} onClose={onClose}
      />
      {write.question && values && (
        <ExistingScoresDialog
          key={write.question.field} question={write.question} deleteTitle="Delete the values of this criterion?" deleteLabel="Delete values and save"
          onCancel={write.clear} onAnswer={(answer) => void save({ ...values, ...answer })}
        />
      )}
    </>
  );
}
