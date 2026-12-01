/**
 * Module: modules/traceability/ProjectChangeList
 *
 * The list a confirmation dialog draws of what a change does, project by project.
 *
 * Design decisions: the whole of the server's preview is listed, never truncated, so nobody confirms a change they have
 * not been shown; long names wrap.
 *
 * Dependencies: `changeLines`.
 */
import type { ProjectChanges } from "./changeLines";

const WRAP = { overflowWrap: "anywhere" } as const;

/**
 * @param projects The affected projects with their sentences.
 * @param ariaLabel The list's accessible name.
 */
export function ProjectChangeList({ projects, ariaLabel }: { projects: ProjectChanges[]; ariaLabel: string }) {
  return (
    <ul className="stack" aria-label={ariaLabel} style={{ margin: 0, paddingLeft: "1.25rem" }}>
      {projects.map((project) => (
        <li key={project.id} data-stress-row style={{ minWidth: 0 }}>
          <strong style={WRAP}>{project.name}</strong>
          <ul style={{ margin: 0, paddingLeft: "1.25rem" }}>
            {project.lines.map((line, index) => <li key={index} style={WRAP}>{line}</li>)}
          </ul>
        </li>
      ))}
    </ul>
  );
}
