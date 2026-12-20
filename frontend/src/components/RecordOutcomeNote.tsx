/**
 * Module: components/RecordOutcomeNote
 *
 * The line under a record's title that says how it left force: the end kind with its reason, the note, and until when it
 * can be reinstated.
 *
 * Responsibilities: draw one muted block from a `RecordOutcome` (`api/endState`); draw nothing for a record with no
 * outcome (one still in force, or one that was never withdrawn).
 *
 * Design decisions:
 * - The reinstate date is the browser's date format of the server's UTC instant; the server decides whether the window is
 *   open (`can_reinstate`), so the note never recomputes it.
 * - The note is Markdown (`MarkdownSummary`), shown as its plain text.
 *
 * Dependencies: `api/endState` types, `MarkdownSummary`, `i18n/strings`.
 */
import type { RecordOutcome } from "../api/endState";
import { STATE_KIND_LABEL } from "../api/endState";
import { t } from "../i18n/strings";
import { MarkdownSummary } from "./MarkdownSummary";

const strings = t();

/**
 * @param outcome The record's outcome, or `null` for a record with none.
 * @returns The note, or `null` when there is nothing to say.
 */
export function RecordOutcomeNote({ outcome }: { outcome: RecordOutcome | null }) {
  if (!outcome) return null;
  const heading = strings.endState.outcome(STATE_KIND_LABEL[outcome.end_kind], outcome.reason_name, "");
  const window = outcome.can_reinstate && outcome.reinstate_until
    ? strings.endState.reinstateUntil(new Date(outcome.reinstate_until).toLocaleDateString())
    : outcome.end_kind === "withdrawn" ? strings.endState.reinstateClosed : null;
  return (
    <div className="text-muted" style={{ margin: 0 }} data-testid="record-outcome">
      <strong>{heading}</strong>
      {window ? <> · {window}</> : null}
      {outcome.note ? <MarkdownSummary text={outcome.note} lines={2} /> : null}
    </div>
  );
}
