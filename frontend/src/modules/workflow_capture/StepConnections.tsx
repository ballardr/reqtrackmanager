/**
 * Module: modules/workflow_capture/StepConnections
 *
 * One step's connections, read from the workflow's content: those that leave it and those that reach it, explicit and
 * implied, each with the other step's code and name.
 *
 * Responsibilities:
 * - `ConnectionGroups`: the Outgoing and Incoming lists, read-only or with a menu on each row.
 * - `StepConnectionsDialog`: the same lists in a dialog where the viewer adds, edits, removes and makes explicit.
 *
 * Design decisions:
 * - The outline draws no list of every connection; a step's own connections are read in a hover card and in the step's
 *   panel, and written in the dialog this module draws. The three share `ConnectionGroups`, so a row reads the same
 *   wherever it is shown.
 * - A change is made on the edited content (one undo step) and stored by the editor's save, as every other outline edit.
 *
 * External dependencies: `Modal`, `ActionMenu`, `ItemRow`, `contentModel`.
 */
import { Plus } from "lucide-react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { ItemRow } from "../../components/ItemRow";
import { Modal } from "../../components/Modal";
import { addFlow, removeFlow } from "./contentModel";
import { connectionsOf, type StepConnection } from "./connectionsOf";
import { FLOW_KIND_LABEL, type Flow, type WorkflowContent } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

/** The words of one connection: the other step, then its kind (when not a sequence) and label. */
function connectionText(c: StepConnection): string {
  return [c.other, c.kind === "sequence" ? "" : FLOW_KIND_LABEL[c.kind], c.label].filter(Boolean).join(" · ");
}

/**
 * @param connections The step's connections.
 * @param menuFor Rows of the actions menu of a connection; omit for a read-only list.
 * @param ariaLabel Names the lists for a screen reader ("Connections of STP-001").
 */
export function ConnectionGroups({
  connections, menuFor, ariaLabel,
}: { connections: StepConnection[]; menuFor?: (c: StepConnection) => ActionMenuItem[]; ariaLabel: string }) {
  if (connections.length === 0) return <p className="text-muted" style={{ margin: 0 }}>This step has no connections.</p>;
  const groups = [
    { direction: "outgoing" as const, title: "Outgoing" },
    { direction: "incoming" as const, title: "Incoming" },
  ].map((g) => ({ ...g, rows: connections.filter((c) => c.direction === g.direction) })).filter((g) => g.rows.length > 0);
  return (
    <div className="stack" style={{ gap: "var(--space-2)", minWidth: 0 }}>
      {groups.map((group) => (
        <div key={group.direction} className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
          <strong>{group.title}</strong>
          <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label={`${group.title} ${ariaLabel}`}>
            {group.rows.map((c) => {
              const items = menuFor?.(c) ?? [];
              return (
                <ItemRow
                  as="li" key={c.key} data-stress-row
                  actions={items.length > 0 ? <ActionMenu size="sm" triggerLabel={`Actions for the connection to ${c.other}`} items={items} /> : undefined}
                >
                  <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
                    <CellText lines={2}>{connectionText(c)}</CellText>
                    {c.flow === null && <Badge tone="muted">Implied</Badge>}
                  </span>
                </ItemRow>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param stepId The step whose connections are listed.
 * @param nameOf The code and name of a step, by id.
 * @param onNew Opens the new connection dialog starting at this step.
 * @param onEdit Opens the dialog that edits a stored connection.
 * @param onClose Closes the dialog.
 */
export function StepConnectionsDialog({
  content, editor, stepId, nameOf, onNew, onEdit, onClose,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  stepId: string;
  nameOf: (id: string) => string;
  onNew: () => void;
  onEdit: (flow: Flow) => void;
  onClose: () => void;
}) {
  const name = nameOf(stepId);
  const menuFor = (c: StepConnection): ActionMenuItem[] => c.flow
    ? [
      { label: "Edit connection", onSelect: () => onEdit(c.flow as Flow) },
      { label: "Delete connection", danger: true, onSelect: () => editor.edit((x) => removeFlow(x, (c.flow as Flow).id)) },
    ]
    : [{ label: "Make explicit", onSelect: () => editor.edit((x) => addFlow(x, { source: c.sourceId, target: c.targetId, kind: c.kind }).content) }];
  return (
    <Modal title={`Connections of ${name}`} onClose={onClose}>
      <div className="stack">
        <ConnectionGroups connections={connectionsOf(content, stepId, nameOf)} menuFor={menuFor} ariaLabel={`connections of ${name}`} />
        <div>
          <button type="button" className="btn" onClick={onNew}><Plus aria-hidden="true" /> New connection</button>
        </div>
      </div>
    </Modal>
  );
}
