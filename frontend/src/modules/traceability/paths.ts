/**
 * Module: modules/traceability/paths
 *
 * The addresses of the module's project screens that more than one file links to. No dependencies, so the module's
 * registration can read them without loading any screen.
 */

/** The Traceability page, whose tabs are chosen by its `view` parameter. */
export const traceabilityPagePath = (projectId: string) => `/projects/${projectId}/modules/traceability/overview`;

/** The exception list: the Exceptions tab of the Traceability page. */
export const exceptionListPath = (projectId: string) => `${traceabilityPagePath(projectId)}?view=exceptions`;

/** One exception's own page. */
export const exceptionPath = (projectId: string, exceptionId: string) =>
  `/projects/${projectId}/modules/traceability/exceptions/${exceptionId}`;

/**
 * Where a row of the governance starting page opens its setting: a section of the project's Governance group, or the page
 * that holds the setting when it is not one (matrices, lifecycles, end reasons).
 *
 * @param projectId The project.
 * @param key The row's key.
 */
export function governanceRowPath(projectId: string, key: string): string {
  if (key === "traceability-matrices") return `${traceabilityPagePath(projectId)}?view=matrices`;
  if (key === "lifecycles") return `/projects/${projectId}/admin/lifecycles`;
  if (key === "end-reasons") return `/projects/${projectId}/admin/fieldsActions`;
  return `/projects/${projectId}/admin/governance/${key}`;
}
