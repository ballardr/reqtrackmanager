/**
 * Module: api/memberRoleVisibility
 *
 * Types and calls for who may see members' effective roles: the project setting and the organisation default with its
 * enforcement (`/projects/{id}/member-role-visibility`, `/orgs/{id}/member-role-visibility`), and the read-only member
 * list the setting governs (`/projects/{id}/member-roles`).
 *
 * {@link MemberRoleVisibilityApi} is injectable so stories stay off the network.
 */
import { api } from "./client";
import type { ModuleRoleDefinition, ModuleRoleGrant, ProjectRole } from "./types";

/** Who may see members' roles. */
export type MemberRoleVisibility = "managers" | "members";

/** The tier a project's effective value came from. */
export type MemberRoleVisibilitySource = "project" | "parent_project" | "organization";

/** A project's effective setting and what it allows the caller. */
export interface ProjectMemberRoleVisibility {
  visibility: MemberRoleVisibility;
  source: MemberRoleVisibilitySource;
  /** The organisation limits every project to managers, so the project's own value is ignored. */
  enforced: boolean;
  /** The project's own value; `null` follows the nearest parent project that sets one, else the organisation. */
  own_visibility: MemberRoleVisibility | null;
  organization_visibility: MemberRoleVisibility;
  has_parent: boolean;
  /** The caller may manage the project's settings. */
  can_manage: boolean;
  /** The caller may read the member list with roles. */
  can_see_roles: boolean;
}

/** An organisation's default and whether it is enforced on every project. */
export interface OrgMemberRoleVisibility {
  visibility: MemberRoleVisibility;
  enforced: boolean;
}

/** One member of the read-only list: no email address and no source of access. */
export interface MemberRole {
  user_id: string;
  display_name: string;
  /** Without the `@`; null while the organisation hides handles. */
  handle: string | null;
  is_service_account: boolean;
  effective_role: ProjectRole;
  /** Every effective project role, highest first. */
  roles: ProjectRole[];
  module_roles: ModuleRoleGrant[];
}

/** The calls the member role surfaces make; injectable for stories. */
export interface MemberRoleVisibilityApi {
  projectSettings(projectId: string): Promise<ProjectMemberRoleVisibility>;
  /** Sets the project's own value (`null` follows the parent project, else the organisation). */
  setProjectVisibility(projectId: string, visibility: MemberRoleVisibility | null): Promise<ProjectMemberRoleVisibility>;
  organizationSettings(organizationId: string): Promise<OrgMemberRoleVisibility>;
  setOrganizationSettings(organizationId: string, visibility: MemberRoleVisibility, enforced: boolean): Promise<OrgMemberRoleVisibility>;
  members(projectId: string): Promise<MemberRole[]>;
  /** The project roles of enabled modules, for the names a member's module roles are shown with. */
  moduleRoles(projectId: string): Promise<ModuleRoleDefinition[]>;
  /** The project's name, for the heading of the read-only settings page. */
  projectName(projectId: string): Promise<string>;
}

/** The live implementation of {@link MemberRoleVisibilityApi}. */
export const memberRoleVisibilityApi: MemberRoleVisibilityApi = {
  projectSettings: (projectId) => api.get<ProjectMemberRoleVisibility>(`/api/v1/projects/${projectId}/member-role-visibility`),
  setProjectVisibility: (projectId, visibility) =>
    api.put<ProjectMemberRoleVisibility>(`/api/v1/projects/${projectId}/member-role-visibility`, { visibility }),
  organizationSettings: (organizationId) => api.get<OrgMemberRoleVisibility>(`/api/v1/orgs/${organizationId}/member-role-visibility`),
  setOrganizationSettings: (organizationId, visibility, enforced) =>
    api.put<OrgMemberRoleVisibility>(`/api/v1/orgs/${organizationId}/member-role-visibility`, { visibility, enforced }),
  members: (projectId) => api.get<MemberRole[]>(`/api/v1/projects/${projectId}/member-roles`),
  moduleRoles: (projectId) => api.get<ModuleRoleDefinition[]>(`/api/v1/projects/${projectId}/module-roles`),
  projectName: async (projectId) => (await api.get<{ name: string }>(`/api/v1/projects/${projectId}`)).name,
};
