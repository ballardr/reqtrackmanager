/**
 * Module: modules/workflow_capture/workflowColumns
 *
 * The columns of a workflow list, shared by the project list and the organisation list so the two cannot differ.
 *
 * Title carries the chevron that opens a row's kept versions in place (`useWorkflowVersionRows`) for a workflow that has
 * some; Type is the name of the workflow's type; Steps is off until chosen; Status is the one state column: the status readers see, with a pending revision as a badge beside it.
 */
import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { CellText } from "../../components/CellText";
import type { DirectoryColumn } from "../../components/DirectoryTable";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { TreeRow } from "../../components/TreeRow";
import {
  WORKFLOW_STATUS_LABEL, WORKFLOW_STATUS_TONE, codeRecord, revisionBadgeLabel, servedStatus, type Workflow,
} from "./types";
import type { WorkflowVersionExpansion } from "./useWorkflowVersionRows";

/**
 * @param versions Opens and closes a row's kept versions; omit for a list with no such control.
 * @param rows The rows being listed, so a list where no workflow has a version keeps no room for the chevron.
 * @returns The columns, in order.
 */
export function workflowColumns(
  versions?: WorkflowVersionExpansion, rows: readonly Workflow[] = [],
): DirectoryColumn<Workflow>[] {
  const reserve = rows.some((w) => w.version_count > 0);
  return [
    { key: "unique_code", label: "Code", sortable: true, render: (w) => <ScopedRecordCode record={codeRecord(w)} /> },
    {
      key: "title", label: "Title", sortable: true,
      render: (w) => {
        const text = <><CellText lines={2}>{w.title}</CellText><ProjectScopeLabel row={w} /></>;
        if (!versions || !reserve) return text;
        const open = versions.isOpen(w.id);
        return (
          <TreeRow
            depth={0} guides={[]} hasChildren={w.version_count > 0} expanded={open} onToggle={() => versions.toggle(w.id)}
            name={`${w.unique_code} versions`}
            toggleLabel={`${open ? "Hide" : "Show"} the ${w.version_count} kept ${w.version_count === 1 ? "version" : "versions"} of ${w.unique_code}`}
          >
            {text}
          </TreeRow>
        );
      },
    },
    {
      key: "status", label: "Status", sortable: true,
      render: (w) => (
        <span className="stack" style={{ gap: "var(--space-1)" }}>
          <BadgeList>
            <Badge tone={WORKFLOW_STATUS_TONE[servedStatus(w)]}>{WORKFLOW_STATUS_LABEL[servedStatus(w)]}</Badge>
            {w.has_pending_revision && <Badge tone="warning">{revisionBadgeLabel(w)}</Badge>}
          </BadgeList>
        </span>
      ),
    },
    {
      key: "type", label: "Type", sortable: true, optional: true,
      render: (w) => (w.workflow_type_name ? <CellText lines={2}>{w.workflow_type_name}</CellText> : <span className="text-muted">None</span>),
    },
    { key: "owner", label: "Owner", sortable: true, optional: true, render: (w) => <PrincipalBadge principal={w.owner} lines={2} /> },
    { key: "steps", label: "Steps", sortable: true, optional: true, defaultHidden: true, render: (w) => w.step_count },
  ];
}
