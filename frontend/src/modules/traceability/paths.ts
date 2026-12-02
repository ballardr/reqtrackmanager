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
