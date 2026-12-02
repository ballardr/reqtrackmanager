/**
 * Module: modules/traceability/useOrgProjectChoices
 *
 * Loads the organisation's projects for the pickers of a governance profile (the projects it reaches and the projects it
 * exempts), as one list shared by every picker of a screen.
 *
 * Responsibilities: read `loadOrgProjects` once per organisation; report a failed read so a picker can say so instead of
 * offering an empty list; name a project the way every picker shows it; narrow the list to one project and the projects
 * nested in it for a profile that project owns.
 *
 * Dependencies: `api/lifecycles` (`loadOrgProjects`), `useLoadOnChange`.
 */
import { useCallback, useState } from "react";

import { loadOrgProjects } from "../../api/lifecycles";
import type { Project } from "../../api/types";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";

/** A project as a picker offers it. */
/** `parent_project_id` is present on what the live loader returns and used only to narrow to a project's subtree. */
export type ProjectChoice = Pick<Project, "id" | "name" | "code"> & { parent_project_id?: string | null };

/**
 * @param projects The organisation's projects.
 * @param ownerId The project whose subtree is wanted.
 * @returns The project and every project nested in it, at any depth (cycle-safe).
 */
export function withinProject(projects: ProjectChoice[], ownerId: string): ProjectChoice[] {
  const inside = new Set<string>([ownerId]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const project of projects) {
      if (!inside.has(project.id) && project.parent_project_id != null && inside.has(project.parent_project_id)) {
        inside.add(project.id);
        grew = true;
      }
    }
  }
  return projects.filter((project) => inside.has(project.id));
}

/**
 * @param project The project.
 * @returns Its code and name, as every Governance picker and list shows it.
 */
export function projectChoiceLabel(project: Pick<Project, "name" | "code">): string {
  return `${project.code} ${project.name}`;
}

/**
 * @param orgId The organisation whose projects are listed.
 * @param within A project that owns the profile: only it and the projects nested in it are listed.
 * @returns The projects (`null` while loading) and whether the read failed.
 */
export function useOrgProjectChoices(orgId: string, within?: string): { projects: ProjectChoice[] | null; failed: boolean } {
  const [projects, setProjects] = useState<ProjectChoice[] | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(async () => {
    try {
      setProjects(await loadOrgProjects(orgId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [orgId]);
  useLoadOnChange(load, [orgId]);
  return { projects: projects !== null && within !== undefined ? withinProject(projects, within) : projects, failed };
}
