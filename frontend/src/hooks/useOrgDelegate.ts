/**
 * Module: hooks/useOrgDelegate
 *
 * What a person may manage in an organisation, for organisation administration: an administrator is offered every
 * section, and someone with a delegated right (an administrative permission or a module's organisation role) is offered
 * the module sections that right reaches (`OrgAdminSectionDef.delegates`) and the audit log if they may read it.
 *
 * Design decisions: this only shapes what is offered; every API route checks its own gate. A failed read offers nothing
 * extra. The member-readable module list is read only for a non-administrator, since the administrator's own list
 * already says which modules are enabled.
 *
 * Dependencies: `GET /orgs/{id}/my-access`, `GET /orgs/{id}/enabled-modules`.
 */
import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { OrgAccess, OrgEnabledModule } from "../api/types";
import type { OrgAdminSectionDef } from "../modules/types";

/** The state of `useOrgDelegate`. */
export interface OrgDelegate {
  /** The caller's access, `null` until read or when the read fails. */
  access: OrgAccess | null;
  /** The caller is not an administrator and holds a delegated right over some module section's subject. */
  active: boolean;
  /** The modules the organisation can use (read only for a non-administrator). */
  moduleKeys: string[];
  /** Whether a module's section is offered to this delegate. */
  offers: (moduleKey: string, section: OrgAdminSectionDef) => boolean;
}

/**
 * @param orgId The organisation being administered.
 * @returns What the caller may manage there.
 */
export function useOrgDelegate(orgId: string | undefined): OrgDelegate {
  const [access, setAccess] = useState<OrgAccess | null>(null);
  const [modules, setModules] = useState<OrgEnabledModule[]>([]);

  useEffect(() => {
    if (!orgId) return;
    let cancelled = false;
    async function read() {
      const found = await api.get<OrgAccess>(`/api/v1/orgs/${orgId}/my-access`);
      if (cancelled) return;
      setAccess(found);
      if (found?.is_org_admin !== false) return;
      const enabled = await api.get<OrgEnabledModule[]>(`/api/v1/orgs/${orgId}/enabled-modules`);
      if (!cancelled) setModules(enabled);
    }
    read().catch(() => {
      if (!cancelled) {
        setAccess(null);
        setModules([]);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [orgId]);

  const active = access?.is_org_admin === false
    && ((access.permissions?.length ?? 0) > 0 || (access.module_roles?.length ?? 0) > 0);

  function offers(moduleKey: string, section: OrgAdminSectionDef): boolean {
    const wanted = section.delegates;
    const usable = modules.find((m) => m.module_key === moduleKey);
    if (!access || !wanted || !usable) return false;
    if (section.subComponent && usable.disabled_sub_components.includes(section.subComponent)) return false;
    if ("permission" in wanted) return access.permissions.includes(wanted.permission);
    if ("anyPermission" in wanted) return wanted.anyPermission.some((key) => access.permissions.includes(key));
    return access.module_roles.some((r) => r.module_key === moduleKey && r.role_key === wanted.moduleRole);
  }

  return { access, active, moduleKeys: modules.map((m) => m.module_key), offers };
}
