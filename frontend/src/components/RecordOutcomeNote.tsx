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
 * - A named successor is a link to the record (`getArtefactPath`) when the page knows its project and the server named the
 *   record, so the replacement is reachable from the record it replaced.
 *
 * Dependencies: `api/endState` types, `MarkdownSummary`, `i18n/strings`.
 */
import { Link } from "react-router-dom";

import type { RecordOutcome } from "../api/endState";
import { STATE_KIND_LABEL } from "../api/endState";
import { t } from "../i18n/strings";
import { getArtefactPath } from "../modules/artefactPaths";
import { MarkdownSummary } from "./MarkdownSummary";

const strings = t();

/**
 * @param outcome The record's outcome, or `null` for a record with none.
 * @param projectId The project that holds the record, used to link its successor.
 * @returns The note, or `null` when there is nothing to say.
 */
export function RecordOutcomeNote({ outcome, projectId }: { outcome: RecordOutcome | null; projectId?: string }) {
  if (!outcome) return null;
  const heading = strings.endState.outcome(STATE_KIND_LABEL[outcome.end_kind], outcome.reason_name, "");
  const window = outcome.can_reinstate && outcome.reinstate_until
    ? strings.endState.reinstateUntil(new Date(outcome.reinstate_until).toLocaleDateString())
    : outcome.end_kind === "withdrawn" ? strings.endState.reinstateClosed : null;
  const successorPath = outcome.successor_type && outcome.successor_id && projectId
    ? getArtefactPath(outcome.successor_type, projectId, outcome.successor_id)
    : null;
  return (
    <div className="text-muted" style={{ margin: 0 }} data-testid="record-outcome">
      <strong>{heading}</strong>
      {outcome.successor_label ? (
        <> · {strings.endState.successor} {successorPath ? <Link to={successorPath}>{outcome.successor_label}</Link> : outcome.successor_label}.</>
      ) : null}
      {window ? <> · {window}</> : null}
      {outcome.note ? <MarkdownSummary text={outcome.note} lines={2} /> : null}
    </div>
  );
}
