/**
 * Module: modules/workflow_capture/StepConnections
 *
 * One step's connections, read from the workflow's content: those that reach it and those that leave it, explicit and
 * implied, each worded as its reason, direction and the step at the other end.
 *
 * Responsibilities:
 * - `ConnectionGroups`: the Incoming and Outgoing lists, read-only or with a menu on each row, a row opening the step
 *   at the other end where the screen can.
 *
 * Design decisions:
 * - The outline draws no list of every connection; a step's own connections are read in a hover card and in the step's
 *   panel, and written in the step's editor (`StepConnectionFields`). The cards share `ConnectionGroups`, so a row reads
 *   the same wherever it is shown: `<reason> – to – <number> <name> (<code>)`, where an incoming row says "from" because "to" would
 *   state the opposite direction.
 * - A group with no connections says "None" instead of disappearing, so a missing incoming or outgoing connection is
 *   visible as such.
 * - A row's words are one `CellText`, so a long label or step name never changes the shape of the list.
 *
 * External dependencies: `ActionMenu`, `ItemRow`, `CellText`, `ScopedRecordCode`.
 */
import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { ItemRow } from "../../components/ItemRow";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { otherStepName, type StepConnection } from "./connectionsOf";
import { codeRecord } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";

/**
 * One connection's words, in one clamped text: the reason, the direction, the other step's number and name and, muted, its
 * code. With `onOpenStep` the words are the control that opens the other step.
 */
function ConnectionWords({
  connection: c, onOpenStep, tabbable,
}: { connection: StepConnection; onOpenStep?: (stepId: string) => void; tabbable: boolean }) {
  const code = useWorkflowCode(c.other?.organization_id);
  const other = c.other;
  const direction = c.direction === "outgoing" ? "to" : "from";
  const lead = `${c.reason} – ${direction} – ${otherStepName(c)}`;
  const plain = other?.unique_code ? `${lead} (${code(other.unique_code)})` : lead;
  const words = (
    <CellText lines={2} plain={plain}>
      {lead}
      {other?.unique_code && <span className="text-muted"> (<ScopedRecordCode record={codeRecord(other)} />)</span>}
    </CellText>
  );
  if (!onOpenStep || !other) return words;
  return (
    <button
      type="button" className="link-button" tabIndex={tabbable ? undefined : -1}
      aria-label={`Open ${plain}`}
      onMouseDown={tabbable ? undefined : (event) => event.preventDefault()}
      onClick={() => onOpenStep(other.id)}
    >
      {words}
    </button>
  );
}

/**
 * @param connections The step's connections.
 * @param menuFor Rows of the actions menu of a connection; omit for a read-only list.
 * @param ariaLabel Names the lists for a screen reader ("connections of STP-001").
 * @param onOpenStep Opens the step at the other end; omit where a row only reads.
 * @param tabbable Whether a row's open control is a tab stop; false inside a hover card, which holds no tab stops.
 */
export function ConnectionGroups({
  connections, menuFor, ariaLabel, onOpenStep, tabbable = true,
}: {
  connections: StepConnection[]; menuFor?: (c: StepConnection) => ActionMenuItem[]; ariaLabel: string;
  onOpenStep?: (stepId: string) => void; tabbable?: boolean;
}) {
  const groups = [
    { direction: "incoming" as const, title: "Incoming" },
    { direction: "outgoing" as const, title: "Outgoing" },
  ].map((g) => ({ ...g, rows: connections.filter((c) => c.direction === g.direction) }));
  return (
    <div className="stack" style={{ gap: "var(--space-2)", minWidth: 0 }}>
      {groups.map((group) => (
        <div key={group.direction} className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
          <strong>{group.title}</strong>
          {group.rows.length === 0 ? <span className="text-muted">None</span> : (
            <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label={`${group.title} ${ariaLabel}`}>
              {group.rows.map((c) => {
                const items = menuFor?.(c) ?? [];
                return (
                  <ItemRow
                    as="li" key={c.key} data-stress-row
                    actions={items.length > 0 ? <ActionMenu size="sm" triggerLabel={`Actions for the connection ${c.direction === "outgoing" ? "to" : "from"} ${otherStepName(c)}`} items={items} /> : undefined}
                  >
                    <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
                      <ConnectionWords connection={c} onOpenStep={onOpenStep} tabbable={tabbable} />
                      {c.flow === null && <Badge tone="muted">Implied</Badge>}
                    </span>
                  </ItemRow>
                );
              })}
            </ul>
          )}
        </div>
      ))}
    </div>
  );
}
