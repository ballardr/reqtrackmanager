/**
 * Module: api/moduleRoleLinks
 *
 * The switches that let a module's roles also be carried by another module's roles, for an organisation and for a project
 * (`backend/app/routers/module_role_links.py`).
 *
 * Design decisions: the two tiers answer one shape, so a screen draws both; only a project can have no value of its own.
 */
import { api } from "./client";

/** One pair: whoever holds the source role also holds the role. */
export interface LinkedRole {
  role_key: string;
  role_name: string;
  source_role_key: string;
  source_role_name: string;
}

export type RoleLinkSource = "project" | "parent_project" | "organization" | "default";

/** The organisation or the project a setting is read for. */
export type RoleLinkScope = { organizationId: string } | { projectId: string };

export interface ModuleRoleLink {
  /** The module that declares the link. */
  module_key: string;
  link_key: string;
  name: string;
  description: string;
  source_label: string;
  roles: LinkedRole[];
  /** The value in effect. */
  enabled: boolean;
  source: RoleLinkSource;
}

const base = (scope: RoleLinkScope) =>
  "projectId" in scope ? `/api/v1/projects/${scope.projectId}/module-role-links` : `/api/v1/orgs/${scope.organizationId}/module-role-links`;

export const moduleRoleLinksApi = {
  /** The links that can apply in the scope, of every module. */
  list: (scope: RoleLinkScope) => api.get<ModuleRoleLink[]>(base(scope)),
  /** Stores the scope's own value; null, for a project only, follows its parent project and then the organisation. */
  set: (scope: RoleLinkScope, link: ModuleRoleLink, enabled: boolean | null) =>
    api.put<ModuleRoleLink>(`${base(scope)}/${link.module_key}/${link.link_key}`, { enabled }),
};
