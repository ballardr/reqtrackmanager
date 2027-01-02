/**
 * Module: modules/decisions/comparisons/CriterionEditor
 *
 * The criterion dialog with its save, for every tab that opens a criterion.
 *
 * Design decisions: a new type, scoring method or way of giving the value can leave values that the criterion can no longer hold. The server then
 * asks first, and its words are repeated in a confirmation.
 *
 * External dependencies: `CriterionDialog`, `partsApi`.
 */
import { useState } from "react";

import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { CriterionDialog } from "./CriterionDialog";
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
        <ConfirmDialog
          title="Delete the values of this criterion?" message={write.question} confirmLabel="Delete values and save" onCancel={write.clear}
          onConfirm={() => void save({ ...values, discard_scores: true })}
        />
      )}
    </>
  );
}
