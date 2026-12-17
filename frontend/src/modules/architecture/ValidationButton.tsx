/**
 * Module: modules/architecture/ValidationButton
 *
 * The toolbar button for a state machine diagram's validation: the shared `IssuesButton` fed with the server's issues
 * (`state_machine_checks`; nothing here computes them). A row about a state selects it on the canvas, so the Selection card's
 * "N issues" link can open the list at a state (`focusSubject`).
 */
import { IssuesButton, type IssueRow } from "../../components/IssuesButton";
import { ARCHITECTURE_HELP } from "./help";
import type { StateMachineValidationIssue } from "./types";

/** The button's visible text and the start of its accessible name. */
const VALIDATION_LABEL = "Validation";

/**
 * @param issues The diagram's validation issues, errors first.
 * @param open Whether the list is open.
 * @param onOpenChange Called with the new open state when the button is pressed or the list closes itself.
 * @param onSelect Called with an issue's subject (a state code; never empty) when its row is chosen.
 * @param focusSubject A subject whose rows are marked as current, for a list opened from that state's card.
 */
export function ValidationButton({
  issues, open, onOpenChange, onSelect, focusSubject = null,
}: {
  issues: readonly StateMachineValidationIssue[];
  open: boolean;
  onOpenChange: (next: boolean) => void;
  onSelect: (subject: string) => void;
  focusSubject?: string | null;
}) {
  const rows: IssueRow[] = issues.map((issue, index) => ({
    key: `${issue.code}:${issue.subject}:${index}`, severity: issue.severity, message: issue.message, subject: issue.subject,
  }));
  return (
    <IssuesButton
      label={VALIDATION_LABEL} help={ARCHITECTURE_HELP.stateMachineValidation} groupLabel="Validation issues" issues={rows}
      open={open} onOpenChange={onOpenChange} onSelect={onSelect} focusSubject={focusSubject}
    />
  );
}
