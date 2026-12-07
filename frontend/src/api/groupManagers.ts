/**
 * Module: api/groupManagers
 *
 * Calls for group managers and for the groups a person manages: a group's managers and the caller's rights
 * (`.../groups/{id}/managers`), appointing, changing and removing a manager, the member changes a manager may make
 * (`.../groups/{id}/members`, read and written), and every group of the person's organisations they manage (`/orgs/{id}/managed-groups`).
 *
 * Design decisions: one {@link GroupScope} addresses an organisation group and a project group alike, so the screens
 * that edit either kind share one component. {@link GroupManagersApi} is injectable so stories stay off the network.
 */
import { api } from "./client";
import type { GroupManager, GroupManagers, ManagedGroup, ManagedGroupMember, Organization, PrincipalRef } from "./types";

/** Which group a call addresses: an organisation group, or a group of one project. */
export type GroupScope =
  | { kind: "org_group"; organizationId: string; groupId: string }
  | { kind: "project_group"; organizationId: string; projectId: string; groupId: string };

/** A member to add: a user, or an organisation group nested in the group. */
export interface GroupMemberRef {
  type: "user" | "org_group";
  id: string;
}

/** The groups a person manages across their organisations, with those organisations for naming them. */
export interface ManagedGroupsResult {
  organizations: Organization[];
  groups: ManagedGroup[];
}

/** The calls the group manager screens make; injectable for stories. */
export interface GroupManagersApi {
  list(scope: GroupScope): Promise<GroupManagers>;
  /** Names a manager; naming an existing one again sets its `mayAppoint`. */
  add(scope: GroupScope, principal: PrincipalRef, mayAppoint: boolean): Promise<GroupManager>;
  setMayAppoint(scope: GroupScope, managerId: string, mayAppoint: boolean): Promise<GroupManager>;
  remove(scope: GroupScope, managerId: string): Promise<void>;
  /** The group's direct members with their names, for whoever may change them. */
  members(scope: GroupScope): Promise<ManagedGroupMember[]>;
  addMember(scope: GroupScope, member: GroupMemberRef): Promise<void>;
  /** Removes a user or nested group; `memberId` is the user's or group's id. */
  removeMember(scope: GroupScope, memberId: string): Promise<void>;
  /** Every group the caller manages in each of their organisations. */
  managedGroups(): Promise<ManagedGroupsResult>;
}

/**
 * The address of a group under the API.
 *
 * @param scope The group.
 * @returns `/api/v1/orgs/{org}/groups/{id}` or `/api/v1/projects/{project}/groups/{id}`.
 */
export function groupPath(scope: GroupScope): string {
  return scope.kind === "org_group"
    ? `/api/v1/orgs/${scope.organizationId}/groups/${scope.groupId}`
    : `/api/v1/projects/${scope.projectId}/groups/${scope.groupId}`;
}

/**
 * The body that adds a member: an organisation group nests as `member_org_group_id` in an organisation group and as
 * `org_group_id` in a project group.
 */
function memberBody(scope: GroupScope, member: GroupMemberRef): Record<string, string> {
  if (member.type === "user") return { user_id: member.id };
  return scope.kind === "org_group" ? { member_org_group_id: member.id } : { org_group_id: member.id };
}

/** The live implementation of {@link GroupManagersApi}. */
export const groupManagersApi: GroupManagersApi = {
  list: (scope) => api.get<GroupManagers>(`${groupPath(scope)}/managers`),
  add: (scope, principal, mayAppoint) =>
    api.post<GroupManager>(`${groupPath(scope)}/managers`, { principal, may_appoint: mayAppoint }),
  setMayAppoint: (scope, managerId, mayAppoint) =>
    api.patch<GroupManager>(`${groupPath(scope)}/managers/${managerId}`, { may_appoint: mayAppoint }),
  remove: async (scope, managerId) => {
    await api.delete(`${groupPath(scope)}/managers/${managerId}`);
  },
  members: (scope) => api.get<ManagedGroupMember[]>(`${groupPath(scope)}/members`),
  addMember: async (scope, member) => {
    await api.post(`${groupPath(scope)}/members`, memberBody(scope, member));
  },
  removeMember: async (scope, memberId) => {
    await api.delete(`${groupPath(scope)}/members/${memberId}`);
  },
  managedGroups: async () => {
    const organizations = await api.get<Organization[]>("/api/v1/orgs?mine=true");
    const lists = await Promise.all(
      organizations.map((org) => api.get<ManagedGroup[]>(`/api/v1/orgs/${org.id}/managed-groups`)),
    );
    return { organizations, groups: lists.flat() };
  },
};
