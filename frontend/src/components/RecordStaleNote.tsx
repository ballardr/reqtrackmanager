/**
 * Module: components/RecordStaleNote
 *
 * The line under a record's title that says it has had no activity: after its reminder was sent, or once the reminder is
 * due, when the record is abandoned automatically unless there is activity.
 *
 * Responsibilities: draw one muted line from a `StaleState` (`api/endState`); draw nothing for a record with no stale
 * policy or one whose reminder is not yet due, so a record that is being worked on carries no extra text.
 *
 * Design decisions: the dates are the browser's date format of the server's UTC instants; the server decides what is due
 * (`StaleState`), so the note never recomputes a threshold.
 *
 * Dependencies: `api/endState` types, `i18n/strings`.
 */
import type { StaleState } from "../api/endState";
import { t } from "../i18n/strings";

const strings = t();

/** @param value A UTC instant. @returns The date in the browser's format. */
function day(value: string): string {
  return new Date(value).toLocaleDateString();
}

/**
 * @param stale The record's standing under the stale policy, or `null`.
 * @returns The note, or `null` when there is nothing to say.
 */
export function RecordStaleNote({ stale }: { stale: StaleState | null | undefined }) {
  if (!stale) return null;
  const abandonAt = stale.abandon_at ? day(stale.abandon_at) : null;
  let text: string | null = null;
  if (stale.reminded_at) text = strings.stillNeeded.reminded(stale.idle_days, abandonAt);
  else if (stale.reminder_due) text = strings.stillNeeded.standing(stale.idle_days, abandonAt);
  if (text === null) return null;
  return <p className="text-muted" style={{ margin: 0 }} data-testid="record-stale">{text}</p>;
}
