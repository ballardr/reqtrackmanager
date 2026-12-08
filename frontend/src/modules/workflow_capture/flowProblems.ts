/**
 * Module: modules/workflow_capture/flowProblems
 *
 * Reads the refusal the server gives when the flow check stops a submission or activation.
 */
import { ApiError } from "../../api/client";
import type { FlowProblem } from "./types";

/** @returns What the check found, or `null` for any other failure. */
export function flowProblems(error: unknown): FlowProblem[] | null {
  if (!(error instanceof ApiError)) return null;
  const detail = error.detail as { code?: unknown; problems?: unknown } | undefined;
  return detail?.code === "workflow_invalid" && Array.isArray(detail.problems) ? (detail.problems as FlowProblem[]) : null;
}

/**
 * For a form that has nowhere to list problems: the refusal with each error in its message.
 *
 * @throws The failure it was given, its message extended when it is a flow check's.
 */
export function withProblems(error: unknown): never {
  const found = flowProblems(error);
  if (!found) throw error;
  const errors = found.filter((p) => p.severity === "error").map((p) => p.message);
  const refused = error as ApiError;
  throw new ApiError(refused.status, `The workflow cannot be activated yet. ${errors.join(" ")}`, refused.detail);
}
