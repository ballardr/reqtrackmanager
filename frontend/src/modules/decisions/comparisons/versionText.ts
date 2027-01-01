/**
 * Module: modules/decisions/comparisons/versionText
 *
 * The standing of a comparison's version in words, for the versions list and a version's own page.
 *
 * External dependencies: none.
 */
import type { ComparisonVersionRow } from "./types";

/**
 * @param version The version.
 * @returns `Approved` or `Concluded` for the present conclusion, `Returned` or `Reopened` for one that ended.
 */
export function versionStatus(version: ComparisonVersionRow): string {
  if (version.ended_as === "returned") return "Returned";
  if (version.ended_as === "reopened") return "Reopened";
  return version.approved_at ? "Approved" : "Concluded";
}
