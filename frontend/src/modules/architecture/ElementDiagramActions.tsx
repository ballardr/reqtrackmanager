/**
 * Module: modules/architecture/ElementDiagramActions
 *
 * The controls on the heading of an element's Diagrams card: the primary **New state machine diagram** button and an
 * actions menu whose row **Add to a diagram** opens `AddToDiagramDialog`. A menu holds the second action so the card has
 * one primary button (style guide, "Pattern: page actions menu"); its rows are added here, never as further buttons.
 *
 * Each is offered only to a person who may create or change that kind of diagram.
 *
 * External dependencies: `ActionMenu`, `NewStateMachineDiagramButton`, `AddToDiagramDialog`.
 */
import { useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { AddToDiagramDialog } from "./AddToDiagramDialog";
import { NewStateMachineDiagramButton } from "./NewStateMachineDiagramButton";
import type { ArchitectureElement } from "./types";

/**
 * @param projectId The element's project.
 * @param element The element whose Diagrams card this is.
 * @param candidates The elements a new state machine diagram may describe.
 * @param mayEditDiagrams Whether the reader may change block diagrams, which placing the element needs.
 * @param onChanged Called after the element is placed on a diagram, so the card reads its list again.
 */
export function ElementDiagramActions({
  projectId, element, candidates, mayEditDiagrams, onChanged,
}: { projectId: string; element: ArchitectureElement; candidates: ArchitectureElement[]; mayEditDiagrams: boolean; onChanged: () => void }) {
  const [adding, setAdding] = useState(false);
  return (
    <>
      <NewStateMachineDiagramButton projectId={projectId} element={element} candidates={candidates} />
      {mayEditDiagrams && (
        <ActionMenu triggerLabel={`${element.name} diagram actions`} items={[{ label: "Add to a diagram", onSelect: () => setAdding(true) }]} />
      )}
      {adding && (
        <AddToDiagramDialog
          projectId={projectId} element={element} onCancel={() => setAdding(false)} onAdded={() => { setAdding(false); onChanged(); }}
        />
      )}
    </>
  );
}
