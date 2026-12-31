/**
 * Module: modules/compliance/reviewsSource
 *
 * The request functions of one list of scheduled compliance reviews, so the one `ReviewsPanel` serves both places a review is
 * scheduled: a project's assignment of a standard (`project`) and a standard itself (`standard`, an organisation-level review of
 * the standard such as an annual audit).
 *
 * Responsibilities:
 * - Pick the project-router or organisation-router endpoint for each operation from the scope.
 *
 * Design decisions:
 * - The two scopes share one review shape (`ComplianceReview`) and one payload, so the panel never branches on the scope; only
 *   evidence links (a project's own evidence) and project-group owners are project-only, and the panel reads those from `scope`.
 *
 * Dependencies: `./api`.
 */
import * as complianceApi from "./api";
import type { ComplianceReview } from "./types";

/** Which reviews a list shows: an assignment's own, or a standard's own. */
export type ReviewsScope =
  | { kind: "project"; projectId: string; projectComplianceId: string }
  | { kind: "standard"; standardId: string };

/** The operations of one review list. */
export interface ReviewsSource {
  list: () => Promise<ComplianceReview[]>;
  get: (reviewId: string) => Promise<ComplianceReview>;
  create: (payload: complianceApi.ComplianceReviewPayload) => Promise<ComplianceReview>;
  update: (reviewId: string, payload: complianceApi.ComplianceReviewPayload) => Promise<ComplianceReview>;
  remove: (reviewId: string) => Promise<void>;
  complete: (reviewId: string, payload: { outcome: string; notes?: string }) => Promise<ComplianceReview>;
}

/**
 * @param scope The list the operations act on.
 * @param organizationId The organisation that owns the standard (the standard scope's routes are organisation-level).
 * @returns The scope's operations.
 */
export function reviewsSource(scope: ReviewsScope, organizationId: string): ReviewsSource {
  if (scope.kind === "project") {
    const { projectId, projectComplianceId } = scope;
    return {
      list: () => complianceApi.listProjectReviews(projectId, projectComplianceId),
      get: (reviewId) => complianceApi.getProjectReview(projectId, reviewId),
      create: (payload) => complianceApi.createProjectReview(projectId, projectComplianceId, payload),
      update: (reviewId, payload) => complianceApi.updateProjectReview(projectId, reviewId, payload),
      remove: (reviewId) => complianceApi.deleteProjectReview(projectId, reviewId),
      complete: (reviewId, payload) => complianceApi.completeProjectReview(projectId, reviewId, payload),
    };
  }
  const { standardId } = scope;
  return {
    list: () => complianceApi.listStandardReviews(organizationId, standardId),
    get: (reviewId) => complianceApi.getStandardReview(organizationId, standardId, reviewId),
    create: (payload) => complianceApi.createStandardReview(organizationId, standardId, payload),
    update: (reviewId, payload) => complianceApi.updateStandardReview(organizationId, standardId, reviewId, payload),
    remove: (reviewId) => complianceApi.deleteStandardReview(organizationId, standardId, reviewId),
    complete: (reviewId, payload) => complianceApi.completeStandardReview(organizationId, standardId, reviewId, payload),
  };
}
