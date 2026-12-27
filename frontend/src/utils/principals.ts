/**
 * Module: utils/principals
 *
 * Names a person or group a form has chosen but not saved, from the directory lists the form has loaded. A saved value
 * carries the server's own view (`PrincipalOut`), which is preferred.
 */
import type { OrgUser, Principal, PrincipalRef } from "../api/types";

/**
 * Best-effort display for a value the record did not carry.
 *
 * @param value The chosen principal.
 * @param users The loaded users.
 * @param orgGroups The loaded organisation groups.
 * @param projectGroups The loaded project groups.
 * @returns The principal with a label; a user not in `users` is shown as unknown and a group not listed as "Group".
 */
export function resolvePrincipal(
  value: PrincipalRef,
  users: OrgUser[],
  orgGroups: { id: string; name: string }[],
  projectGroups: { id: string; name: string }[],
): Principal {
  if (value.type === "user") {
    const user = users.find((u) => u.user_id === value.id);
    return { ...value, label: user ? `${user.display_name} (${user.email})` : "Unknown user", member_count: null, exists: !!user };
  }
  const group = (value.type === "org_group" ? orgGroups : projectGroups).find((g) => g.id === value.id);
  return { ...value, label: group?.name ?? "Group", member_count: null, exists: true };
}
