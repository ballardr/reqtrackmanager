/**
 * Module: traceability/approverRoles
 *
 * Labels and small helpers for the roles and groups an approval policy names, shared by the profile and project approval
 * screens and their fields. `ApproverRole` and its option types are in `types.ts`.
 *
 * Responsibilities: label each role kind and scope, give a role one string identity (`kind` and `key`), and turn the
 * source of an effective role into words.
 */
import type {
  ApprovalPolicyValues, ApproverGroupKind, ApproverGroupRef, ApproverRole, ApproverRoleKind, ApproverRoleOption,
} from "./types";

/** A policy that names nobody and restricts nothing: the starting point of a type with none. */
export const EMPTY_APPROVAL_POLICY: ApprovalPolicyValues = {
  roles: [], groups: [], only_these_may_approve: false, covers_change_requests: true,
};

/** The heading of each kind of role in the role list. */
export const APPROVER_ROLE_KIND_LABEL: Record<ApproverRoleKind, string> = {
  project: "Project roles",
  module: "Module roles",
  custom: "Custom roles",
};

/** The order the kinds are listed in. */
export const APPROVER_ROLE_KIND_ORDER: readonly ApproverRoleKind[] = ["project", "module", "custom"];

/** Where a role is granted. */
export const APPROVER_ROLE_SCOPE_LABEL: Record<ApproverRoleOption["scope"], string> = {
  org: "Organisation role",
  project: "Project role",
};

/** The heading of each kind of group in the group list. */
export const APPROVER_GROUP_KIND_LABEL: Record<ApproverGroupKind, string> = {
  org_group: "Organisation groups",
  project_group: "Project groups",
  required_group: "Groups this profile requires",
};

/** The order the kinds of group are listed in. */
export const APPROVER_GROUP_KIND_ORDER: readonly ApproverGroupKind[] = ["required_group", "org_group", "project_group"];

/** The two rules an approval policy can follow, as shown in a table. */
export const APPROVAL_RULE_LABEL = { also: "May also approve", only: "Only these may approve" } as const;

/**
 * @param group A group reference.
 * @returns A string that is the same for the same `kind` and `id` and differs otherwise.
 */
export function groupId(group: ApproverGroupRef): string {
  return `${group.kind}:${group.id}`;
}

/**
 * @param role A role.
 * @returns A string that is the same for the same `kind` and `key` and differs otherwise.
 */
export function roleId(role: ApproverRole): string {
  return `${role.kind}:${role.key}`;
}

/**
 * @param source One entry of an effective role's `sources`: `project`, `parent_project` or a profile's name.
 * @returns The source in words.
 */
export function sourceLabel(source: string): string {
  if (source === "project") return "This project";
  if (source === "parent_project") return "Parent project";
  return source;
}
