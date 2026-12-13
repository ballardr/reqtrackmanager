/**
 * Module: modules/workflow_capture/WorkflowVersionRows
 *
 * The kept versions of a workflow, drawn in place under its row of a workflow list.
 *
 * Responsibilities:
 * - Read the workflow's versions when the panel appears (the list itself carries only `version_count`, so it does not
 *   grow with the number of versions) and again when `version_count` changes (an approval made meanwhile).
 * - Draw one link per version, newest first.
 *
 * Design decisions:
 * - A version's link is the workflow's own address with `?version=<id>`, the address the version control of the workflow
 *   page writes, so a list row and the page's control reach the same view.
 * - The panel is placed level with the Title column and indented past the chevron (`TreeRowDetails`). It is a stacked
 *   list of one-line rows, each a single link, so it opts out of the grid check's one-line-per-row rule (`data-wrap-ok`);
 *   a row's text is cut with `CellText` and its badge and number keep their line.
 *
 * External dependencies: `TreeRowDetails`, `CellText`, `Badge`, the module's `WorkflowApi`.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { TreeRowDetails } from "../../components/TreeRow";
import { toErrorMessage } from "../../context/ToastContext";
import { useLatest } from "../../hooks/useLatest";
import type { WorkflowApi, WorkflowScope } from "./api";
import { versionSummary, type Workflow, type WorkflowVersion } from "./types";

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
  return (
    <TreeRowDetails depth={0} guides={[]}>
      {versions === null && <p className="text-muted" role="status">Loading versions…</p>}
      {typeof versions === "string" && <p role="alert" style={{ color: "var(--color-danger)" }}>{versions}</p>}
      {Array.isArray(versions) && (
        <ul data-wrap-ok aria-label={`Versions of ${workflow.unique_code}`} style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {versions.map((version) => (
            <li key={version.id}>
              <Link
                to={`${href}?version=${version.id}`}
                className="row" style={{ gap: "var(--space-2)", minWidth: 0, padding: "var(--space-1) 0", flexWrap: "nowrap" }}
              >
                <strong style={{ flex: "none" }}>Version {version.version_no}</strong>
                <CellText className="text-muted">{versionSummary(version)}</CellText>
                {version.is_served && <span style={{ flex: "none" }}><Badge tone="accent">In use</Badge></span>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </TreeRowDetails>
  );
}
