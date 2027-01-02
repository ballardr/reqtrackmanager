/**
 * Module: modules/decisions/comparisons/ScoringSettingsDialog
 *
 * How a comparison is scored: its scale, where the weights come from, and whether scores are agreed together or given by
 * independent evaluators.
 *
 * Design decisions: a change to independent evaluators keeps the scores entered so far, which count as the agreed ones, and withholds them until
 * the evaluators' are opened. The server refuses it until that is confirmed, and the confirmation repeats its words. It also asks what happens to
 * the scores already given when their scale changes, so both answers are kept until the change is made.
 *
 * External dependencies: `Modal`, the shared form fields, `ExistingScoresDialog`.
 */
import { useState } from "react";

import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { FormActions } from "../../../components/FormActions";
import { TextField } from "../../../components/FormFields";
import { FormGrid } from "../../../components/FormGrid";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { Modal } from "../../../components/Modal";
import { labelOptions } from "../../../utils/labelOptions";
import { isScale, MAX_SCALE, SCALE_HINT } from "./criterionSettings";
import { COMPARISONS_HELP } from "./help";
import { ExistingScoresDialog } from "./ExistingScoresDialog";
import type { ScoringValues } from "./partTypes";
import { SCORING_MODE_LABEL, WEIGHTING_METHOD_LABEL } from "./types";
import type { Comparison, ScoringMode, WeightingMethod } from "./types";
import type { PartsQuestion } from "./usePartsWrite";

const SELECT_WIDTH = "14rem";

/**
 * @param comparison The comparison whose settings are edited.
 * @param error The message of the last refused save.
 * @param question What the server asks first; null when it asks nothing.
 * @param onSave Receives the settings, with the answers the person has given.
 * @param onDismiss Called when the person answers the question with no.
 * @param onClose Closes the dialog.
 */
export function ScoringSettingsDialog({ comparison, error, question, onSave, onDismiss, onClose }: {
  comparison: Comparison;
  error?: string | null;
  question?: PartsQuestion | null;
  onSave: (values: ScoringValues) => void;
  onDismiss: () => void;
  onClose: () => void;
}) {
  const [lowest, setLowest] = useState(String(comparison.scale_min));
  const [highest, setHighest] = useState(String(comparison.scale_max));
  const [method, setMethod] = useState<WeightingMethod>(comparison.weighting_method);
  const [mode, setMode] = useState<ScoringMode>(comparison.scoring_mode);
  const [spread, setSpread] = useState(String(Number(comparison.spread_threshold)));

  const [answers, setAnswers] = useState<Pick<ScoringValues, "confirm_mode_change" | "existing_scores">>({});

  const scaleValid = isScale(lowest, highest);
  const valid = scaleValid && /^\d+(\.\d{1,3})?$/.test(spread);
  const values: ScoringValues = {
    scale_min: Number(lowest), scale_max: Number(highest), weighting_method: method, scoring_mode: mode, spread_threshold: spread,
  };

  const answer = (given: typeof answers) => {
    setAnswers(given);
    onSave({ ...values, ...given });
  };

  return (
    <Modal title="Scoring settings" onClose={onClose}>
      <div className="stack">
        <FormGrid minColumn="14rem">
          <TextField
            required help={COMPARISONS_HELP.defaultScale} label="Lowest score" value={lowest} onChange={setLowest}
            inputProps={{ type: "number", min: 0, max: MAX_SCALE, step: 1 }}
          />
          <TextField
            required help={COMPARISONS_HELP.defaultScale} label="Highest score" value={highest} onChange={setHighest}
            inputProps={{ type: "number", min: 1, max: MAX_SCALE, step: 1 }}
            hint={scaleValid ? undefined : SCALE_HINT}
          />
          <LabeledSelect
            fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.weightingMethod} label="Weighting" value={method}
            onChange={(next) => setMethod(next as WeightingMethod)} options={labelOptions(WEIGHTING_METHOD_LABEL)}
          />
          <LabeledSelect
            fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.scoringMode} label="Scoring" value={mode}
            onChange={(next) => setMode(next as ScoringMode)} options={labelOptions(SCORING_MODE_LABEL)}
          />
          {mode === "independent" && (
            <TextField
              required help={COMPARISONS_HELP.spreadThreshold} label="Difference to discuss" value={spread} onChange={setSpread}
              inputProps={{ type: "number", min: 0, step: "any" }}
            />
          )}
        </FormGrid>
        <FormActions error={error} onCancel={onClose} saveDisabled={!valid} onSave={() => answer({})} />
        {question?.field === "confirm_mode_change" && (
          <ConfirmDialog
            title="Change how the comparison is scored?" message={question.text} confirmLabel="Change scoring" confirmTone="primary"
            onCancel={onDismiss} onConfirm={() => answer({ ...answers, confirm_mode_change: true })}
          />
        )}
        {question?.field === "existing_scores" && (
          <ExistingScoresDialog
            question={question} onCancel={onDismiss} onAnswer={({ existing_scores }) => answer({ ...answers, existing_scores })}
          />
        )}
      </div>
    </Modal>
  );
}
