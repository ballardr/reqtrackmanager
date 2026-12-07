/**
 * Module: modules/workflow_capture/workflowColumns
 *
 * The columns of a workflow list, shared by the project list and the organisation list so the two cannot differ.
 */
import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { CellText } from "../../components/CellText";
import type { DirectoryColumn } from "../../components/DirectoryTable";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import {
  PERSPECTIVE_LABEL, WORKFLOW_STATUS_LABEL, WORKFLOW_STATUS_TONE, codeRecord, type Workflow,
} from "./types";
import { sourceText } from "./workflowSort";

/** The "derived from" cell: the source's code as the viewer sees it, with its title. */
function sourceCell(workflow: Workflow) {
  const source = workflow.derived_from;
  if (!source || source.locked) return sourceText(workflow) ?? "—";
  return <><ScopedRecordCode record={codeRecord({ ...source, unique_code: source.unique_code ?? "" })} /> {source.title}</>;
}

export function workflowColumns(): DirectoryColumn<Workflow>[] {
  return [
    { key: "unique_code", label: "Code", sortable: true, render: (w) => <ScopedRecordCode record={codeRecord(w)} /> },
    {
      key: "title", label: "Title", sortable: true,
      render: (w) => <><CellText lines={2}>{w.title}</CellText><ProjectScopeLabel row={w} /></>,
    },
    { key: "perspective", label: "Perspective", sortable: true, optional: true, render: (w) => PERSPECTIVE_LABEL[w.perspective] },
    {
      key: "status", label: "Status", sortable: true,
      render: (w) => (
        <span className="stack" style={{ gap: "var(--space-1)" }}>
          <BadgeList>
            <Badge tone={WORKFLOW_STATUS_TONE[w.status]}>{WORKFLOW_STATUS_LABEL[w.status]}</Badge>
            {w.has_pending_revision && <Badge tone="warning">Revision pending</Badge>}
          </BadgeList>
        </span>
      ),
    },
    { key: "owner", label: "Owner", sortable: true, optional: true, render: (w) => <PrincipalBadge principal={w.owner} lines={2} /> },
    { key: "steps", label: "Steps", sortable: true, optional: true, render: (w) => w.step_count },
    { key: "diagrams", label: "Diagrams", sortable: true, optional: true, defaultHidden: true, render: (w) => w.diagram_count },
    {
      key: "derived_from", label: "Derived from", sortable: true, optional: true, defaultHidden: true,
      render: (w) => <CellText lines={2}>{sourceCell(w)}</CellText>,
    },
  ];
}
