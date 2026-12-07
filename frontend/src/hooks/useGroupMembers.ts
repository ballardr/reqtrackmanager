/**
 * Module: hooks/useGroupMembers
 *
 * A group's direct members with their names, read from the group's own `members` endpoint, for a group page that must
 * name every member however many people the organisation has.
 *
 * Responsibilities: load on mount and whenever the caller's `refreshKey` changes (the group's membership as the page
 * last saw it), keep the previous list while the next one loads, and ignore a response that a newer request has
 * replaced.
 *
 * Design decisions: the page's own paged people list never names a group's members, because a member can sit beyond
 * its first page; this hook is the one source of names for the editor. An address that fails (the person may not change
 * the group) leaves the list empty.
 *
 * Dependencies: `api/groupManagers` (injectable).
 */
import { useEffect, useState } from "react";

import { groupManagersApi, type GroupManagersApi, type GroupScope } from "../api/groupManagers";
import type { ManagedGroupMember } from "../api/types";

/**
 * @param scope The group, or null while none is open.
 * @param refreshKey A value that changes whenever the group's membership changes, to load again.
 * @param api The calls, injectable for stories.
 * @returns The group's direct members, empty until the first load completes.
 */
export function useGroupMembers(
  scope: GroupScope | null,
  refreshKey: string,
  api: GroupManagersApi = groupManagersApi,
): ManagedGroupMember[] {
  const [loaded, setLoaded] = useState<{ groupId: string; members: ManagedGroupMember[] } | null>(null);
  const groupId = scope?.groupId ?? null;
  const orgId = scope?.organizationId;
  const projectId = scope?.kind === "project_group" ? scope.projectId : undefined;

  useEffect(() => {
    if (!groupId || !orgId) return;
    let current = true;
    const address: GroupScope = projectId
      ? { kind: "project_group", organizationId: orgId, projectId, groupId }
      : { kind: "org_group", organizationId: orgId, groupId };
    api.members(address).then(
      (members) => {
        if (current) setLoaded({ groupId, members });
      },
      () => {
        if (current) setLoaded({ groupId, members: [] });
      },
    );
    return () => {
      current = false;
    };
  }, [api, groupId, orgId, projectId, refreshKey]);

  return loaded && loaded.groupId === groupId ? loaded.members : [];
}
