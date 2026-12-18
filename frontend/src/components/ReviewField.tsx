/**
 * Module: components/ReviewField
 *
 * The "Review" field of a create form: the date the new record is first due for review and who reviews it. Nothing is
 * written here; the choice is held for `useCommitTags`, which saves it once the record exists, the same contract as
 * `TagField`, `ReferenceField` and `QuickLinkField` (`hooks/pendingReviews`).
 *
 * It asks the server about a record that does not exist yet (`DRAFT_ARTEFACT_ID`), so the caller's authority is the one
 * that will apply, and it renders nothing when the type has no review date in the project, the caller may not set one or
 * the read fails: a form never offers a field that would be refused. `TagField` renders it, so every create form that has
 * tags has this too. It is made of the shared `ReviewFields`, the same group the record page's dialog uses.
 */
import { useEffect, useState } from "react";

import { DRAFT_ARTEFACT_ID } from "../api/artefactLinks";
import { recordReviewApi, reviewTypes, type RecordReview, type RecordReviewApi } from "../api/recordReviews";
import { setPendingReview } from "../hooks/pendingReviews";
import { BLANK_REVIEW, type ReviewDraft } from "../hooks/reviewDraft";
import { ReviewFields } from "./ReviewFields";

/**
 * @param projectId The project the record is being created in.
 * @param artefactType The registered type of the record being created.
 * @param api Injectable calls (stories pass a fake).
 */
export function ReviewField({
  projectId, artefactType, api = recordReviewApi,
}: { projectId: string; artefactType: string; api?: RecordReviewApi }) {
  const [offered, setOffered] = useState<RecordReview | null>(null);
  const [draft, setDraft] = useState<ReviewDraft>(BLANK_REVIEW);

  useEffect(() => {
    let active = true;
    reviewTypes(api, projectId)
      .then((types) => (types.includes(artefactType) ? api.get({ projectId }, artefactType, DRAFT_ARTEFACT_ID) : null))
      .then((result) => active && setOffered(result && result.supported && result.can_edit && result.organization_id ? result : null))
      .catch(() => active && setOffered(null));
    return () => {
      active = false;
    };
  }, [api, projectId, artefactType]);

  // A form that closes (saved or cancelled) leaves nothing behind for the next create of this type.
  useEffect(() => () => setPendingReview(projectId, artefactType, { review_date: null, reviewer: null }), [projectId, artefactType]);

  if (!offered?.organization_id) return null;
  const change = (next: ReviewDraft) => {
    setDraft(next);
    setPendingReview(projectId, artefactType, { review_date: next.date || null, reviewer: next.reviewer });
  };
  return (
    <ReviewFields
      draft={draft} onChange={change} organizationId={offered.organization_id} projectId={projectId}
      intervalDays={offered.interval_days}
    />
  );
}
