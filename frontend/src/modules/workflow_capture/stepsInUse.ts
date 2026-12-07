/**
 * Module: modules/workflow_capture/stepsInUse
 *
 * Reads the refusal the server gives when a change would remove steps that have links or comments, so a page can ask
 * what to do with them.
 */
import { ApiError } from "../../api/client";

/** @returns The codes of the affected steps, or `null` for any other failure. */
export function stepsInUse(error: unknown): string[] | null {
  if (!(error instanceof ApiError)) return null;
  const detail = error.detail as { code?: unknown; steps?: unknown } | undefined;
  return detail?.code === "steps_in_use" && Array.isArray(detail.steps) ? detail.steps.map(String) : null;
}
