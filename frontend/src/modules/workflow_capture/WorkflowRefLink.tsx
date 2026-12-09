/**
 * Module: modules/workflow_capture/WorkflowRefLink
 *
 * Another workflow a record names (its source, its organisation copies, what a version was published from), as a link
 * where the viewer may open it and as unavailable where not.
 */
import { Link } from "react-router-dom";

import { CellText } from "../../components/CellText";
import type { WorkflowScope } from "./api";
import { ownedWorkflowPath } from "./diagramEditor";
import type { WorkflowRef } from "./types";
import { useOwnedCodes } from "./useWorkflowCode";

/**
 * @param record The reference.
 * @param scope The project or organisation the page is in.
 */
export function WorkflowRefLink({ record, scope }: { record: WorkflowRef; scope: WorkflowScope }) {
  const codeOf = useOwnedCodes([record]);
  if (record.locked) return <span className="text-muted">A workflow that is not available to you</span>;
  return (
    <Link to={ownedWorkflowPath(scope, record.project_id, record.id)}>
      <CellText lines={2}>{`${codeOf(record)} ${record.title}`}</CellText>
    </Link>
  );
}
