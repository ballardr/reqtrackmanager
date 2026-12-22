/**
 * Module: utils/legacyStatus
 *
 * The status spellings that links and bookmarks made before the standard end states still carry, and the status each now
 * means, for `useUrlChoice`'s `aliases`. A spelling applies only where the page's own list of statuses has the new value
 * and not the old one, so `withdrawn` reads as `abandoned` on a type that has no Withdrawn state and stays itself on one that has.
 *
 * Responsibilities:
 * - `LEGACY_STATUS_PARAMS`: one map of old spelling to current status for every page that filters on a status.
 *
 * External dependencies: none.
 */

/** Old status spelling to the status it is now (`archived` and `superseded` and `retired` leave force as `withdrawn`). */
export const LEGACY_STATUS_PARAMS: Readonly<Record<string, string>> = {
  in_review: "under_review",
  declined: "rejected",
  duplicate: "rejected",
  resolved: "completed",
  closed: "completed",
  delivered: "completed",
  superseded: "withdrawn",
  retired: "withdrawn",
  revoked: "withdrawn",
  archived: "withdrawn",
  withdrawn: "abandoned",
  cancelled: "abandoned",
  requested: "under_review",
  proposed: "under_review",
  submitted: "under_review",
  triaged: "under_review",
  addressed: "completed",
  ready_for_decision: "investigating",
  approved: "active",
  active: "approved",
  published: "active",
};
