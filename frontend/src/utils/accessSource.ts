/**
 * Module: utils/accessSource
 *
 * How a person or a group holds access to a project, and the phrase an access list words it with ("Direct", "Group",
 * "By policy" and their combinations), which is also the Source column's sort value. Drawn by
 * `components/AccessSource`.
 */
import type { Strings } from "../i18n/strings";

/** The ways access is held; any combination applies. */
export interface AccessOrigin {
  /** Added to the project on its own account. */
  direct: boolean;
  /** Held through a group, a project reference, organisation-wide visibility or inheritance. */
  group: boolean;
  /** Required by something, such as a governance profile (`services.managed_grants`). */
  policy: boolean;
}

/** A group on a project, as far as its source goes (`ProjectGroup`, `OrgGroupProjectRoleSummary`). */
export interface SourcedGroup {
  /** What requires the group. */
  required_by?: string[];
  /** False when the group's access comes only from what requires it. */
  added_directly?: boolean;
}

/**
 * @param strings The resolved UI strings.
 * @param origin How the access is held.
 * @returns The Source column's phrase, which is also its sort value.
 */
export function accessSourceLabel(strings: Strings, { direct, group, policy }: AccessOrigin): string {
  const text = strings.membersTable;
  if (policy) {
    if (direct) return group ? text.sourceSummaryDirectGroupAndPolicy : text.sourceSummaryDirectAndPolicy;
    return group ? text.sourceSummaryGroupAndPolicy : text.sourceSummaryPolicy;
  }
  if (group) return direct ? text.sourceSummaryDirectAndGroup : text.sourceSummaryGroup;
  return text.sourceDirectRole;
}

/**
 * @param group A group on the project.
 * @returns How the group holds its access: directly unless it is there only because something requires it.
 */
export function groupAccessOrigin(group: SourcedGroup): AccessOrigin {
  const policy = (group.required_by?.length ?? 0) > 0;
  return { direct: !policy || group.added_directly !== false, group: false, policy };
}
