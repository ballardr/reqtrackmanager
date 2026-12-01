/**
 * Module: modules/traceability/changeLines
 *
 * The sentences a confirmation dialog shows about what a change does to one project: its access through required
 * groups, and which project policies stop or start applying.
 *
 * Dependencies: `types`, `definitionApi`.
 */
import type { DefinitionPreview } from "./definitionApi";
import type { ProjectAccessChange } from "./types";

/** @param change One project's changes. @returns One sentence per group created, role granted, withdrawn or kept. */
export function accessLines(change: ProjectAccessChange): string[] {
  return [
    ...change.created_groups.map((name) => `New project group: ${name}`),
    ...change.added.map((role) => `${role.group_name} gains ${role.role_label}`),
    ...change.removed.map((role) => `${role.group_name} loses ${role.role_label}`),
    ...change.kept.map((role) => `${role.group_name} keeps ${role.role_label}, so the project keeps a project manager`),
  ];
}

/** One project of a preview with its sentences. */
export interface ProjectChanges {
  id: string;
  name: string;
  lines: string[];
}

/** @param change One kind's change in a project. @returns What stops and what starts applying, in words. */
function effectLine(change: DefinitionPreview["changes"][number]): string {
  const subject = change.items.length > 0 ? `${change.label} (${change.items.join(", ")})` : change.label;
  const of = (owner: string) => (owner === change.project_name ? "its own" : `those of ${owner}`);
  const parts = [
    change.was_from !== null ? `${of(change.was_from)} stop applying` : "",
    change.now_from !== null ? `${of(change.now_from)} apply` : "",
  ].filter(Boolean);
  return `${subject.charAt(0).toUpperCase()}${subject.slice(1)}: ${parts.join("; ")}`;
}

/**
 * @param preview What saving the control would change.
 * @returns Each affected project with its policy changes, the parts switched on in it and its access changes.
 */
export function definitionChanges(preview: DefinitionPreview): ProjectChanges[] {
  const found = new Map<string, ProjectChanges>();
  const add = (id: string, name: string, lines: string[]) => {
    const entry = found.get(id) ?? { id, name, lines: [] };
    entry.lines.push(...lines);
    found.set(id, entry);
  };
  for (const change of preview.changes) add(change.project_id, change.project_name, [effectLine(change)]);
  for (const part of preview.switched_on) add(part.project_id, part.project_name, [`${part.part} is switched on and locked`]);
  for (const access of preview.access) add(access.project_id, access.project_name, accessLines(access));
  return [...found.values()].sort((a, b) => a.name.localeCompare(b.name));
}
