/**
 * Module: hooks/pendingReviews
 *
 * The review schedule a create form has collected for a record that does not exist yet, handed from the form's
 * `ReviewField` to the create path's `useCommitTags` without every form's `onSave` signature growing a parameter. Keyed
 * by project and record type, because a create form is open for one record type at a time; the field clears its entry
 * when it unmounts, so a cancelled form leaves nothing behind.
 *
 * The same contract as `pendingReferences`: collected on the form, applied once the record exists.
 */
import type { ReviewSchedule } from "../api/recordReviews";

const pending = new Map<string, ReviewSchedule>();

const keyOf = (projectId: string, artefactType: string) => `${projectId}:${artefactType}`;

/** Records the schedule chosen on the open create form (a schedule with nothing set removes the entry). */
export function setPendingReview(projectId: string, artefactType: string, schedule: ReviewSchedule): void {
  if (schedule.review_date === null && schedule.reviewer === null) pending.delete(keyOf(projectId, artefactType));
  else pending.set(keyOf(projectId, artefactType), schedule);
}

/** Returns the schedule chosen on the create form and forgets it, so a second create never reuses it; null for none. */
export function takePendingReview(projectId: string, artefactType: string): ReviewSchedule | null {
  const key = keyOf(projectId, artefactType);
  const schedule = pending.get(key) ?? null;
  pending.delete(key);
  return schedule;
}
