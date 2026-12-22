/**
 * Module: modules/architecture/AddToDiagramDialog
 *
 * The "Add to a diagram" dialog of an element's Diagrams card: the person picks one block diagram and the element is placed
 * on it, in the first free position, without opening the diagram's editor.
 *
 * Responsibilities:
 * - Offer the project's block diagrams that are in use and do not yet show the element.
 * - Work out the box in the browser from the diagram's saved layout (`nextFreePosition`) and send it with the diagram's
 *   version (`POST .../placements`); the server checks the version, the element and the right to change the diagram.
 *
 * Design decisions: the picker lists diagrams only; the position is not a field, because the editor moves a box
 * afterwards and a form for coordinates would add nothing a person can judge. A refusal (a stale version, no right to
 * change the diagram) stays in the dialog header with the form.
 *
 * External dependencies: `projectDiagramApi`, `projectElementApi`, `diagramEditorModel`, `useCreatedToast`.
 */
import { useEffect, useState } from "react";

import { FormActions } from "../../components/FormActions";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { useRecordCode } from "../../hooks/useRecordCode";
import { projectDiagramApi, projectElementApi } from "./api";
import { BOX_HEIGHT, BOX_WIDTH, layoutFromView, nextFreePosition } from "./diagramEditorModel";
import { ARCHITECTURE_HELP } from "./help";
import type { ArchitectureDiagram, ArchitectureElement } from "./types";
import { isOutOfUse } from "./types";

/**
 * @param projectId The element's project.
 * @param element The element to place.
 * @param onCancel Closes the dialog without placing.
 * @param onAdded Called once the element is on the diagram, after the confirmation toast.
 */
export function AddToDiagramDialog({
  projectId, element, onCancel, onAdded,
}: {
  projectId: string;
  element: ArchitectureElement;
  onCancel: () => void;
  onAdded: () => void;
}) {
  const { code } = useRecordCode();
  const announce = useCreatedToast(projectId, "architecture_diagram");
  const [diagrams, setDiagrams] = useState<ArchitectureDiagram[] | null>(null);
  const [diagramId, setDiagramId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let live = true;
    Promise.all([projectDiagramApi(projectId).list(), projectElementApi(projectId).diagrams(element.id)])
      .then(([all, showing]) => {
        if (!live) return;
        const placed = new Set(showing.filter((d) => d.kind === "block" && d.usage === "placed").map((d) => d.id));
        setDiagrams(all.filter((d) => !d.is_ended && !isOutOfUse(d.status) && !placed.has(d.id)));
      })
      .catch((err) => { if (live) { setDiagrams([]); setError(toErrorMessage(err, "Could not load the diagrams.")); } });
    return () => { live = false; };
  }, [projectId, element.id]);

  async function add() {
    if (!diagramId || saving) return;
    setSaving(true);
    setError(null);
    try {
      const api = projectDiagramApi(projectId);
      const view = await api.view(diagramId);
      const at = nextFreePosition(layoutFromView(view));
      const updated = await api.addPlacement(diagramId, view.diagram.version, {
        element_id: element.id, x: at.x, y: at.y, width: BOX_WIDTH, height: BOX_HEIGHT, collapsed: false,
      });
      announce("Diagram", updated, "now shows this element");
      onAdded();
    } catch (err) {
      setError(toErrorMessage(err, "Could not add the element to the diagram."));
      setSaving(false);
    }
  }

  const options = (diagrams ?? []).map((d) => ({ value: d.id, label: `${code(d.unique_code)} ${d.name}` }));
  return (
    <Modal title={`Add ${element.name} to a diagram`} onClose={onCancel}>
      <div className="stack">
        <LabeledSelect
          required label="Diagram" help={ARCHITECTURE_HELP.elementDiagram} value={diagramId} onChange={setDiagramId}
          placeholder={diagrams === null ? "Loading…" : options.length === 0 ? "No diagram to add it to" : "Choose a diagram"}
          options={options} disabled={diagrams === null || options.length === 0}
        />
        <FormActions error={error} onCancel={onCancel} onSave={() => void add()} saveLabel="Add" saveDisabled={!diagramId || saving} />
      </div>
    </Modal>
  );
}
