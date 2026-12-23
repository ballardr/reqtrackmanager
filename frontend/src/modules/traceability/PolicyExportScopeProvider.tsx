/**
 * Module: modules/traceability/PolicyExportScopeProvider
 *
 * Names the project that owns a profile for the profile page's tabs, so a project's own profile is exported through the
 * project's route and an organisation's profile through the organisation's.
 *
 * Dependencies: `OwnerProjectContext` in `policyExport`.
 */
import type { ReactNode } from "react";

import { OwnerProjectContext } from "./policyExport";

/**
 * @param ownerProjectId The project that owns the profile the tabs show, when a project does.
 * @param children The profile page's tabs.
 */
export function PolicyExportScopeProvider({ ownerProjectId, children }: { ownerProjectId: string | undefined; children: ReactNode }) {
  return <OwnerProjectContext.Provider value={ownerProjectId}>{children}</OwnerProjectContext.Provider>;
}
