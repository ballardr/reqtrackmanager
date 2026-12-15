/**
 * Module: modules/workflow_capture/WorkflowVersionRows
 *
 * The kept versions of a workflow, drawn in place under its row of a workflow list.
 *
 * Responsibilities:
 * - Read the workflow's versions when the panel appears (the list itself carries only `version_count`, so it does not
 *   grow with the number of versions) and again when `version_count` changes (an approval made meanwhile).
 * - Draw one link per version, newest first, as the children of the workflow's row in the shared tree (`TreeRow`): one line
 *   runs from the workflow's chevron to the last version, with a branch to each.
 *
 * Design decisions:
 * - A version's link is the workflow's own address with `?version=<id>`, the address the version control of the workflow
 *   page writes, so a list row and the page's control reach the same view.
 * - The panel starts at the Title column's edge, so its branches sit under the workflow's chevron. Each version is its own
 *   `.tree-host` (the box its guide line runs the height of), because the panel is one table cell holding every row.
 * - A version's line is a grid of fixed tracks (number, marker, summary): the In use marker has its own slot, so it is
 *   never placed by the length of a summary. The summary is cut with `CellText`.
 * - The panel is a stacked list of one-line rows, each a single link, so it opts out of the grid check's
 *   one-line-per-row rule (`data-wrap-ok`).
 *
 * External dependencies: `TreeRow`, `treeGuides`, `CellText`, `Badge`, the module's `WorkflowApi`.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { TreeRow, TreeRowDetails } from "../../components/TreeRow";
import { treeGuides } from "../../components/treeGuides";
import { toErrorMessage } from "../../context/ToastContext";
import { useLatest } from "../../hooks/useLatest";
import type { WorkflowApi, WorkflowScope } from "./api";
import { versionSummary, type Workflow, type WorkflowVersion } from "./types";

/** A version's line: its number, a fixed slot for the In use marker, then the summary, so the markers line up down the list. */
const VERSION_LINK_STYLE = {
  display: "grid", gridTemplateColumns: "5.5rem 4rem minmax(0, 1fr)", columnGap: "var(--space-2)", alignItems: "center", minWidth: 0,
} as const;

/**
 * The panel under a workflow's row.
 *
 * @param client The module's API.
 * @param scope The project or organisation that owns the workflow.
 * @param workflow The row's workflow.
 * @param href The address of the workflow's page.
 */
export function WorkflowVersionRows({
  client, scope, workflow, href,
}: { client: WorkflowApi; scope: WorkflowScope; workflow: Workflow; href: string }) {
  // The versions, or the reason they could not be loaded; `null` while loading.
  const [versions, setVersions] = useState<WorkflowVersion[] | string | null>(null);
  // The scope is rebuilt on every render of the list; the request depends on its owner only.
  const latestScope = useLatest(scope);
  const owner = scope.kind === "project" ? scope.projectId : scope.organizationId;
  useEffect(() => {
    let live = true;
    client.versions(latestScope.current, workflow.id)
      .then((found) => { if (live) setVersions(found); })
      .catch((err) => { if (live) setVersions(toErrorMessage(err, "Could not load the versions.")); });
    return () => { live = false; };
  }, [client, latestScope, owner, workflow.id, workflow.version_count]);
  if (!Array.isArray(versions)) {
    return (
      <TreeRowDetails depth={0} guides={[]}>
        {versions === null && <p className="text-muted" role="status">Loading versions…</p>}
        {typeof versions === "string" && <p role="alert" style={{ color: "var(--color-danger)" }}>{versions}</p>}
      </TreeRowDetails>
    );
  }
  const guides = treeGuides(versions.map(() => 1));
  return (
    <ul data-wrap-ok aria-label={`Versions of ${workflow.unique_code}`} style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {versions.map((version, index) => (
        <li key={version.id} className="tree-host">
          <TreeRow depth={1} guides={guides[index]} name={`Version ${version.version_no}`}>
            <Link to={`${href}?version=${version.id}`} style={VERSION_LINK_STYLE}>
              <strong>Version {version.version_no}</strong>
              <span>{version.is_served && <Badge tone="accent">In use</Badge>}</span>
              <CellText className="text-muted">{versionSummary(version)}</CellText>
            </Link>
          </TreeRow>
        </li>
      ))}
    </ul>
  );
}
