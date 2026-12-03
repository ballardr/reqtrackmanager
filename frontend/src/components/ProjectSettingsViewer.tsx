/**
 * Module: components/ProjectSettingsViewer
 *
 * What a person who can view a project but not manage it finds on its settings page: the members' names, handles and roles
 * when the project's setting allows it (`ProjectMembersTable` in its read-only mode), else a statement that only project managers see them.
 * Everything else on the page is a manager's, so none of it is drawn.
 *
 * `api` is injectable for stories.
 */
import { useState } from "react";

import { memberRoleVisibilityApi, type MemberRole, type MemberRoleVisibilityApi } from "../api/memberRoleVisibility";
import type { ModuleRoleDefinition } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { HeadedSection } from "./HeadedSection";
import { ProjectMembersTable } from "./ProjectMembersTable";
import { Spinner } from "./Spinner";

/**
 * @param projectId The project.
 * @param canSeeRoles Whether the setting lets the caller read the members' roles.
 * @param api The calls (the live ones by default).
 */
export function ProjectSettingsViewer({
  projectId, canSeeRoles, api = memberRoleVisibilityApi,
}: { projectId: string; canSeeRoles: boolean; api?: MemberRoleVisibilityApi }) {
  const strings = useStrings();
  const text = strings.memberRoleVisibility.viewer;
  const [members, setMembers] = useState<MemberRole[] | null>(null);
  const [moduleRoles, setModuleRoles] = useState<ModuleRoleDefinition[]>([]);
  const [projectName, setProjectName] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useLoadOnChange(async () => {
    setProjectName(await api.projectName(projectId).catch(() => null));
    if (!canSeeRoles) return;
    try {
      const [found, roles] = await Promise.all([api.members(projectId), api.moduleRoles(projectId).catch(() => [])]);
      setMembers(found);
      setModuleRoles(roles);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [api, projectId, canSeeRoles]);

  return (
    <div className="stack">
      <div className="stack" style={{ gap: "0.15rem" }}>
        <h1 style={{ margin: 0 }}>{projectName ?? ""}</h1>
        <p className="text-muted" style={{ margin: 0 }}>{strings.nav.admin}</p>
      </div>
      <HeadedSection title={text.heading}>
        {!canSeeRoles && <p className="text-muted">{text.notAvailable}</p>}
        {canSeeRoles && failed && !members && <p className="text-muted" role="alert">{text.loadFailed}</p>}
        {canSeeRoles && !failed && !members && <Spinner />}
        {canSeeRoles && members && <ProjectMembersTable readOnlyMembers={members} availableModuleRoles={moduleRoles} ariaLabel={text.table} />}
      </HeadedSection>
    </div>
  );
}
