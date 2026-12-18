/**
 * Module: hooks/useRecordReview
 *
 * One existing record's review: when it is next due, who reviews it and the review last recorded, read and saved on
 * its own endpoint (`api/recordReviews`). `RecordReviewChip` (the record header's review control) draws it through this
 * hook, so the load and the saves live once and the component only lays out.
 *
 * Responsibilities:
 * - Ask whether the record's type has a review date in the project (one read per project, shared by every record on the
 *   page) before reading the record, so a type without one costs no request of its own.
 * - Load the review when the record changes; show nothing (`data` null) for a type without one and for a failed read,
 *   because a review date is secondary to the record.
 * - Save a schedule or a recorded review, keep the answer and tell the person it was saved; a refusal is thrown to the
 *   caller, which shows it beside its form.
 *
 * Design decisions: `enabled` turns the read off (a page that has no record yet) without a conditional hook call.
 */
import { useCallback, useEffect, useState } from "react";

import {
  recordReviewApi, reviewTypes, type RecordReview, type RecordReviewApi, type ReviewRecord, type ReviewSchedule,
  type ReviewScope,
} from "../api/recordReviews";
import { useStrings } from "../context/TerminologyContext";
import { useToast } from "../context/ToastContext";

/**
 * @param scope The record's project, or the organisation that owns it.
 * @param artefactType The record's registered artefact type.
 * @param artefactId The record's id.
 * @param api The calls (the live ones by default).
 * @param onChanged Called after a change was saved (the page refreshes its Activity tab).
 * @param enabled False skips the read.
 * @returns `data` (null until read, for a type without a review date and when the read failed), `pending`, and the saves
 *   `save(schedule)` and `record(review)`, which reject with the server's message when a change is refused.
 */
export function useRecordReview(
  scope: ReviewScope, artefactType: string, artefactId: string, api: RecordReviewApi = recordReviewApi,
  onChanged?: () => void, enabled = true,
) {
  const strings = useStrings();
  const { showToast } = useToast();
  const [data, setData] = useState<RecordReview | null>(null);
  const [pending, setPending] = useState(enabled);
  const { projectId, organizationId } = scope;

  useEffect(() => {
    if (!enabled) return undefined;
    let active = true;
    const here: ReviewScope = projectId !== undefined ? { projectId } : { organizationId: organizationId as string };
    const offered = projectId !== undefined ? reviewTypes(api, projectId).then((types) => types.includes(artefactType)) : Promise.resolve(true);
    offered
      .then((has) => (has ? api.get(here, artefactType, artefactId) : null))
      .then((result) => active && setData(result && result.supported ? result : null))
      .catch(() => active && setData(null))
      .finally(() => active && setPending(false));
    return () => {
      active = false;
    };
  }, [api, enabled, projectId, organizationId, artefactType, artefactId]);

  const here = useCallback(
    (): ReviewScope => (projectId !== undefined ? { projectId } : { organizationId: organizationId as string }),
    [projectId, organizationId],
  );

  const save = useCallback(async (schedule: ReviewSchedule) => {
    setData(await api.set(here(), artefactType, artefactId, schedule));
    showToast(strings.recordReviews.saved, "success");
    onChanged?.();
  }, [api, artefactId, artefactType, here, onChanged, showToast, strings]);

  const record = useCallback(async (review: ReviewRecord) => {
    setData(await api.record(here(), artefactType, artefactId, review));
    showToast(strings.recordReviews.recorded, "success");
    onChanged?.();
  }, [api, artefactId, artefactType, here, onChanged, showToast, strings]);

  return { data, pending, save, record };
}
