/**
 * Module: modules/decisions/comparisons/ExistingScoresDialog
 *
 * The questions the server asks before a change reaches values that were already given: whether those the criterion can no longer hold
 * are deleted, and whether scores are kept or converted when their scale changes.
 *
 * Design decisions: neither answer about a scale is chosen in advance, because each gives another result and only the person knows
 * which scale the scores were given on.
 *
 * External dependencies: `ConfirmDialog`, `RadioGroupField`.
 */
import { useState } from "react";

import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { RadioGroupField, type RadioOption } from "../../../components/RadioGroupField";
import { COMPARISONS_HELP } from "./help";
import type { ExistingAnswers, ExistingScores } from "./partTypes";
import type { PartsQuestion } from "./usePartsWrite";

const CHOICES: RadioOption<ExistingScores | "">[] = [
  { value: "convert", label: "Convert the scores", description: "Each keeps its place on the scale: 4 of 1 to 5 becomes 7.75 of 1 to 10." },
  { value: "keep", label: "Keep the scores", description: "The figures stay as they are: 4 of 1 to 5 becomes 4 of 1 to 10. Refused while a score is outside the new scale." },
];

/**
 * @param question What the server asks.
 * @param deleteTitle / deleteLabel The title and the button of the question whether values are deleted; left out where no change deletes any.
 * @param onAnswer Receives the answer, which the caller sends with the same change.
 * @param onCancel Called when the person leaves the question unanswered.
 */
export function ExistingScoresDialog({ question, deleteTitle = "Delete values?", deleteLabel = "Delete values", onAnswer, onCancel }: {
  question: PartsQuestion;
  deleteTitle?: string;
  deleteLabel?: string;
  onAnswer: (answer: ExistingAnswers) => void;
  onCancel: () => void;
}) {
  const [choice, setChoice] = useState<ExistingScores | "">("");
  if (question.field !== "existing_scores") {
    return (
      <ConfirmDialog
        title={deleteTitle} message={question.text} confirmLabel={deleteLabel} onCancel={onCancel} onConfirm={() => onAnswer({ discard_scores: true })}
      />
    );
  }
  return (
    <ConfirmDialog
      title="Keep or convert the scores?" confirmLabel="Save" confirmTone="primary" confirmDisabled={choice === ""} onCancel={onCancel}
      onConfirm={() => choice && onAnswer({ existing_scores: choice })}
      message={(
        <div className="stack">
          <span>{question.text}</span>
          <RadioGroupField required label="Scores already given" help={COMPARISONS_HELP.existingScores} value={choice} options={CHOICES} onChange={setChoice} />
        </div>
      )}
    />
  );
}
