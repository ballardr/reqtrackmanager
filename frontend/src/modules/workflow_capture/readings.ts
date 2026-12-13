/**
 * Module: modules/workflow_capture/readings
 *
 * The address form of a comparison's readings: a workflow, or a workflow and one of its kept versions.
 *
 * Responsibilities: read and write one `reading` query parameter, `<workflow id>` or `<workflow id>:<version id>`, and
 * name the most readings compared (the comparison report's limit).
 */

/** The most readings compared at once. */
export const MAX_READINGS = 4;

/** A reading as the address holds it. */
export interface Reading {
  workflowId: string;
  versionId: string | null;
}

/**
 * @param value One `reading` parameter.
 * @returns The workflow and version it names (null: the one in use).
 */
export function parseReading(value: string): Reading {
  const [workflowId, versionId] = value.split(":");
  return { workflowId, versionId: versionId || null };
}

/**
 * @param reading The reading to write.
 * @returns The value of its `reading` parameter.
 */
export function readingText(reading: Reading): string {
  return reading.versionId ? `${reading.workflowId}:${reading.versionId}` : reading.workflowId;
}
