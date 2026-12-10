/**
 * Module: components/issueSummary
 *
 * The counts and wording shared by `IssuesButton` and its callers' tests: how many issues of each severity a list holds and
 * the button's accessible name. Pure functions of an issue list a server has already worked out.
 */

/** The severity of one issue: an error blocks, a warning never does. */
export type IssueSeverity = "error" | "warning";

/** @returns How many of `issues` have each severity. */
export function countIssues(issues: readonly { severity: IssueSeverity }[]): { errors: number; warnings: number } {
  const errors = issues.filter((i) => i.severity === "error").length;
  return { errors, warnings: issues.length - errors };
}

/** @returns "1 error", "2 warnings" and so on, with the singular where it belongs. */
export function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

/**
 * @param label The button's visible text.
 * @param counts What the checks found, or `null` before a check has run.
 * @returns The button's accessible name: the visible word first (WCAG 2.5.3), then what the checks found.
 */
export function issuesName(label: string, counts: { errors: number; warnings: number } | null): string {
  if (counts === null) return `${label}: not checked`;
  const { errors, warnings } = counts;
  if (errors === 0 && warnings === 0) return `${label}: no issues`;
  return `${label}: ${[errors > 0 && plural(errors, "error"), warnings > 0 && plural(warnings, "warning")].filter(Boolean).join(" and ")}`;
}
