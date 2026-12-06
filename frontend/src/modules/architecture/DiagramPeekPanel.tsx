/**
 * Module: modules/architecture/DiagramPeekPanel
 *
 * The panel that previews what is inside a block without leaving the diagram being edited, so the person keeps their place and
 * their unsaved edits. It is the shared `SidePanel` holding either the list of what the block offers (when there are several)
 * or one read-only drawing (`DiagramPeekViews`).
 *
 * - Drilling deeper (a block of the preview that has something inside) adds a step; the Back control removes one and, after the
 *   first preview of a block with several choices, returns to their list.
 * - Open leaves for the diagram's own page. The panel does not navigate: `onOpen` belongs to the editor page, which asks before
 *   discarding unsaved changes.
 * - The panel is resizable (its width is kept for the session) and the drawing takes all the height under the title row.
 * - The panel reads only; the keyboard route is every control being a real button (the badge, the Selection card action, the
 *   Outline button, the list rows and Back and Open here).
 */
import { useState } from "react";

import { BackLink } from "../../components/BackLink";
import { CellText } from "../../components/CellText";
import { SidePanel } from "../../components/SidePanel";
import { useRecordCode } from "../../hooks/useRecordCode";
import { BlockDiagramPeek, StateMachinePeek } from "./DiagramPeekViews";
import { backLabelOf, canGoBack, currentOf, drillInto, goBack, type PeekState, type PeekTarget } from "./diagramPeek";

const KIND_LABEL: Record<PeekTarget["kind"], string> = { diagram: "Diagram", machine: "State machine diagram" };

/**
 * What a block offers a preview of, one row per diagram.
 *
 * @param title The element's name, naming the list.
 * @param choices The diagrams on offer.
 * @param label Names a diagram by its code (as the person's settings show it) and name.
 * @param onChoose Called with the diagram chosen.
 */
export function PeekChoiceList({
  title, choices, label, onChoose,
}: { title: string; choices: readonly PeekTarget[]; label: (target: PeekTarget) => string; onChoose: (target: PeekTarget) => void }) {
  return (
    <ul className="stack" aria-label={`Inside ${title}`} style={{ listStyle: "none", margin: 0, padding: 0, gap: "var(--space-1)" }}>
      {choices.map((target) => (
        <li key={target.id}>
          <button type="button" className="menu-item" data-stress-row onClick={() => onChoose(target)}>
            <CellText lines={2}>{label(target)}</CellText>
            <span className="text-muted" style={{ flex: "none" }}>{KIND_LABEL[target.kind]}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/**
 * @param projectId The project the diagrams belong to.
 * @param initial The first state (`openPeek`); the panel keeps its own trail from there.
 * @param onClose Closes the panel.
 * @param onOpen Opens a previewed diagram's own page (the page confirms before leaving unsaved changes).
 */
export function DiagramPeekPanel({
  projectId, initial, onClose, onOpen,
}: { projectId: string; initial: PeekState; onClose: () => void; onOpen: (target: PeekTarget) => void }) {
  const [state, setState] = useState(initial);
  const formatCode = useRecordCode();
  const label = (target: PeekTarget) => `${formatCode.code(target.code)} ${target.name}`;
  const current = currentOf(state);
  const drill = (target: PeekTarget) => setState((s) => drillInto(s, target));

  return (
    <SidePanel title={current ? `Preview of ${label(current)}` : `Inside ${state.title}`} onClose={onClose} wide resizable="architecture-peek">
      {current ? (
        <div className="stack" style={{ flex: "1 0 auto" }}>
          {canGoBack(state) && <BackLink onClick={() => setState((s) => goBack(s))} label={backLabelOf(state, label)} />}
          <div className="row" style={{ alignItems: "flex-start", justifyContent: "space-between", gap: "var(--space-2)", flexWrap: "nowrap" }}>
            <div className="stack" style={{ gap: "var(--space-1)", flex: "1 1 0", minWidth: 0 }}>
              <CellText lines={2}>{current.name}</CellText>
              <span className="text-muted">{KIND_LABEL[current.kind]} {formatCode.code(current.code)}</span>
            </div>
            <button type="button" className="btn btn-sm" style={{ flex: "none" }} onClick={() => onOpen(current)}>
              Open {KIND_LABEL[current.kind].toLowerCase()}
            </button>
          </div>
          {current.kind === "machine"
            ? <StateMachinePeek key={current.id} projectId={projectId} machineId={current.id} />
            : <BlockDiagramPeek key={current.id} projectId={projectId} diagramId={current.id} onPeek={drill} />}
        </div>
      ) : (
        <PeekChoiceList title={state.title} choices={state.choices} label={label} onChoose={drill} />
      )}
    </SidePanel>
  );
}
