/**
 * Module: hooks/useCommitTags
 *
 * Applies the tags, components, external references and review date a create form collected with `TagField` (which
 * also offers `ComponentField`, `ReferenceField` and `ReviewField`), once the record exists. The record is already saved, so a
 * refused set never undoes it: the user is told what failed and where to add them manually (the record's header).
 */
import { useCallback } from "react";

import { recordReferencesApi, type RecordReferencesApi } from "../api/externalReferences";
import { recordPlacementsApi, type RecordPlacementsApi } from "../api/placements";
import { recordReviewApi, type RecordReviewApi } from "../api/recordReviews";
import { recordTagsApi, type RecordTagsApi } from "../api/tags";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { takePendingPlacements } from "./pendingPlacements";
import { takePendingReferences } from "./pendingReferences";
import { takePendingReview } from "./pendingReviews";

/**
 * @param projectId The project the record was created in.
 * @param artefactType The record's registered artefact type.
 * @param api Injectable calls (stories pass a fake); defaults to the live API.
 * @param placementsApi Injectable placement calls; defaults to the live API.
 * @param referencesApi Injectable external reference calls; defaults to the live API.
 * @param reviewApi Injectable review date calls; defaults to the live API.
 * @returns A function that tags the new record with `names`, places it where `ComponentField` chose, adds the
 *   references `ReferenceField` collected and sets the review `ReviewField` chose, reporting a failure in a toast; it resolves `true` when there was nothing
 *   to apply or everything was saved, and never throws.
 */
export function useCommitTags(
  projectId: string, artefactType: string, api: RecordTagsApi = recordTagsApi,
  placementsApi: RecordPlacementsApi = recordPlacementsApi, referencesApi: RecordReferencesApi = recordReferencesApi,
  reviewApi: RecordReviewApi = recordReviewApi,
): (artefactId: string, names: string[]) => Promise<boolean> {
  const strings = useStrings();
  const { showToast } = useToast();
  return useCallback(async (artefactId, names) => {
    const sentence = (message: string) => (message.endsWith(".") ? message : `${message}.`);
    let saved = true;
    const places = takePendingPlacements(projectId, artefactType);
    const references = takePendingReferences(projectId, artefactType);
    const review = takePendingReview(projectId, artefactType);
    if (names.length > 0) {
      try {
        await api.set(projectId, artefactType, artefactId, names);
      } catch (err) {
        showToast(strings.tags.create.failed(sentence(toErrorMessage(err, strings.common.error))), "error");
        saved = false;
      }
    }
    if (places.length > 0) {
      try {
        await placementsApi.set(projectId, artefactType, artefactId, places);
      } catch (err) {
        showToast(strings.placements.create.failed(sentence(toErrorMessage(err, strings.common.error))), "error");
        saved = false;
      }
    }
    for (const reference of references) {
      try {
        await referencesApi.add(projectId, artefactType, artefactId, reference);
      } catch (err) {
        showToast(strings.references.create.failed(sentence(toErrorMessage(err, strings.common.error))), "error");
        saved = false;
      }
    }
    if (review) {
      try {
        await reviewApi.set({ projectId }, artefactType, artefactId, review);
      } catch (err) {
        showToast(strings.recordReviews.create.failed(sentence(toErrorMessage(err, strings.common.error))), "error");
        saved = false;
      }
    }
    return saved;
  }, [api, placementsApi, referencesApi, reviewApi, projectId, artefactType, showToast, strings]);
}
