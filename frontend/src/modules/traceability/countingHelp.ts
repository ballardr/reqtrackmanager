/**
 * Module: modules/traceability/countingHelp
 *
 * The help on a figure that counts links into parent and child projects by the viewer's own access.
 */
import type { StatusCounting } from "./ruleTypes";

const COUNTING_HELP =
  "A link to a record in a parent or child project counts only where you can open that record. Baseline and approval checks count every link, so their result can differ.";

/**
 * @param help What the figure means.
 * @param counting The response's `cross_project_counting`: only `viewer` makes two people's figures differ.
 * @returns `help`, with the counting rule on its own line where it applies.
 */
export function withCountingHelp(help: string, counting: StatusCounting | null | undefined): string {
  return counting === "viewer" ? `${help}\n${COUNTING_HELP}` : help;
}
