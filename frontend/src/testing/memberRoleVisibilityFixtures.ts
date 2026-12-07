/**
 * Module: testing/memberRoleVisibilityFixtures
 *
 * Builders and a fake `MemberRoleVisibilityApi` for the stories of the members' roles setting and the read-only member
 * list: a project setting, a few members with project and module roles, and writes that answer as the server does.
 */
import { fn } from "storybook/test";

import type { MemberRole, MemberRoleVisibilityApi, OrgMemberRoleVisibility, ProjectMemberRoleVisibility } from "../api/memberRoleVisibility";
import type { ModuleRoleDefinition } from "../api/types";

export function buildProjectVisibility(overrides: Partial<ProjectMemberRoleVisibility> = {}): ProjectMemberRoleVisibility {
  return {
    visibility: "managers", source: "organization", enforced: false, own_visibility: null, organization_visibility: "managers",
    has_parent: false, can_manage: true, can_see_roles: true, ...overrides,
  };
}

export function buildMemberRole(overrides: Partial<MemberRole> = {}): MemberRole {
  return {
    user_id: "u-alex", display_name: "Alex Morgan", handle: "morgana", is_service_account: false, effective_role: "project_manager",
    roles: ["project_manager", "member"], module_roles: [], ...overrides,
  };
}

/** Four members: a manager, a stakeholder with a module role, a plain member and a service user. */
export function buildMemberRoles(): MemberRole[] {
  return [
    buildMemberRole(),
    buildMemberRole({
      user_id: "u-priya", display_name: "Priya Shah", handle: "shahp", effective_role: "stakeholder", roles: ["stakeholder", "member"],
      module_roles: [{ module_key: "compliance", role_key: "compliance_officer" }],
    }),
    buildMemberRole({ user_id: "u-jordan", display_name: "Jordan Lee", handle: null, effective_role: "member", roles: ["member"] }),
    buildMemberRole({
      user_id: "u-bot", display_name: "Build bot", handle: "bot", is_service_account: true, effective_role: "member", roles: ["member"],
    }),
  ];
}

export function buildModuleRoleDefinitions(): ModuleRoleDefinition[] {
  return [{ module_key: "compliance", role_key: "compliance_officer", name: "Compliance officer", description: "" }];
}

/** A fake API; each write answers with what the server would. */
export function buildMemberRoleVisibilityApi(
  settings: ProjectMemberRoleVisibility = buildProjectVisibility(), overrides: Partial<MemberRoleVisibilityApi> = {},
): MemberRoleVisibilityApi {
  const organization: OrgMemberRoleVisibility = { visibility: settings.organization_visibility, enforced: settings.enforced };
  return {
    projectSettings: fn(async () => settings),
    setProjectVisibility: fn(async (_p: string, visibility) => ({
      ...settings, own_visibility: visibility, visibility: visibility ?? settings.organization_visibility,
      source: visibility ? "project" : settings.source,
    })),
    organizationSettings: fn(async () => organization),
    setOrganizationSettings: fn(async (_o: string, visibility, enforced) => ({ visibility, enforced })),
    members: fn(async () => buildMemberRoles()),
    moduleRoles: fn(async () => buildModuleRoleDefinitions()),
    projectName: fn(async () => "Atlas Platform"),
    ...overrides,
  };
}
