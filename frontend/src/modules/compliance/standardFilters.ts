/**
 * Module: modules/compliance/standardFilters
 *
 * The filter values of the project's Standards list and the rules that match a row, apart from the page so they read as one
 * set. The target date is a calendar date a person chose, so it is compared with the viewer's own day.
 */
import { localToday } from "../../utils/localDate";
import type { ListedProjectCompliance, ProjectComplianceStatus } from "./types";

/** One row of the Standards list: an assignment and, while it is active, its computed status. */
export interface AssignmentRow {
  assignment: ListedProjectCompliance;
  status: ProjectComplianceStatus | null;
}

export const STANDARD_STATES = ["compliant", "non_compliant", "in_progress", "not_assessed", "not_applicable"] as const;
export type StandardState = (typeof STANDARD_STATES)[number];
/** The list separates a standard with no assessment from one in progress; the computed state calls both in progress. */
export const STANDARD_STATE_LABEL: Record<StandardState, string> = {
  compliant: "Compliant",
  non_compliant: "Non-compliant",
  in_progress: "In progress",
  not_assessed: "Not assessed",
  not_applicable: "Not applicable",
};

export const TARGET_DATE_FILTERS = ["overdue", "soon", "none"] as const;
export type TargetDateFilter = (typeof TARGET_DATE_FILTERS)[number];
export const TARGET_DATE_LABEL: Record<TargetDateFilter, string> = {
  overdue: "Overdue",
  soon: "Due within 30 days",
  none: "No target date",
};
const SOON_DAYS = 30;

/** The state an active assignment is filtered by, or `null` for an archived one. */
export function standardState({ status }: AssignmentRow): StandardState | null {
  if (!status) return null;
  return status.not_yet_assessed ? "not_assessed" : status.overall_compliance_state;
}

/**
 * Whether a row's target date answers the filter. A standard that is compliant or does not apply has met its date, so it
 * is never overdue or due.
 *
 * @param row The row.
 * @param filter The chosen value.
 * @param now The current time (injectable for tests); its local calendar day is compared.
 */
export function matchesTargetDate(row: AssignmentRow, filter: TargetDateFilter, now: Date = new Date()): boolean {
  const target = row.assignment.target_compliance_date;
  if (filter === "none") return target === null;
  const state = standardState(row);
  if (target === null || state === "compliant" || state === "not_applicable") return false;
  const today = localToday(now);
  if (filter === "overdue") return target < today;
  return target >= today && target <= localToday(new Date(now.getFullYear(), now.getMonth(), now.getDate() + SOON_DAYS));
}
