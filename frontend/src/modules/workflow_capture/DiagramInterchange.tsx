/**
 * Module: modules/workflow_capture/DiagramInterchange
 *
 * The dialogs that bring a BPMN diagram into a workflow: importing a file made in another tool, and converting a written
 * diagram.
 *
 * Responsibilities:
 * - `ImportDiagramModal`: choose a file and a name, import it, and say what the import could not carry over.
 * - `ConvertDiagramModal`: say what a conversion changes and which connections it removes, then convert.
 *
 * Design decisions:
 * - A conversion is always confirmed: it cannot be reversed except by restoring a version.
 *
 * External dependencies: the module's API, `bpmnImport`, `bpmnConvert`, `bpmnXml`.
 */
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { CellText } from "../../components/CellText";
import { FormActions } from "../../components/FormActions";
import { FileField, TextField } from "../../components/FormFields";
import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { drawingFromOutline } from "./bpmnConvert";
import { drawnForImport, readBpmnFile } from "./bpmnImport";
import { writeDrawing } from "./bpmnXml";
import { WORKFLOW_HELP } from "./help";
import { NAME_MAX, type Diagram, type Drawing } from "./types";

/** The document a conversion draws on: a BPMN file with nothing in it. */
const EMPTY_DOCUMENT = '<?xml version="1.0" encoding="UTF-8"?>'
  + '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Definitions_1" '
  + 'targetNamespace="http://bpmn.io/schema/bpmn" />';

const nameFrom = (fileName: string) => Array.from(fileName.replace(/\.(bpmn|xml)$/i, "")).slice(0, NAME_MAX).join("");

/**
 * @param drawingPath The address of an imported diagram's drawing.
 * @param onImported Called once the diagram exists.
 * @param onClose Closes the dialog.
 */
export function ImportDiagramModal({
  client, scope, workflowId, drawingPath, onImported, onClose,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  drawingPath: (diagramId: string) => string;
  onImported: (drawing: Drawing) => void;
  onClose: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [imported, setImported] = useState<Drawing | null>(null);

  const choose = (chosen: File | null) => {
    setFile(chosen);
    setError(null);
    if (chosen && !name.trim()) setName(nameFrom(chosen.name));
  };
  const send = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const xml = await drawnForImport(await readBpmnFile(file));
      const drawing = await client.importDiagram(scope, workflowId, name.trim(), xml);
      onImported(drawing);
      if (drawing.warnings?.length) setImported(drawing);
      else onClose();
    } catch (err) {
      setError(toErrorMessage(err, "The file could not be imported."));
    } finally {
      setBusy(false);
    }
  };

  if (imported) {
    return (
      <Modal title="Diagram imported" onClose={onClose}>
        <div className="stack">
          <p style={{ margin: 0 }}>The diagram was imported. Not everything in the file became a step or a connection:</p>
          <ul style={{ margin: 0 }}>
            {imported.warnings?.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
          <div><Link to={drawingPath(imported.diagram.id)}>Open diagram</Link></div>
          <FormActions onCancel={onClose} cancelLabel="Close" />
        </div>
      </Modal>
    );
  }
  return (
    <Modal title="Import BPMN file" onClose={onClose}>
      <div className="stack">
        <FileField label="File" required accept=".bpmn,.xml" help={WORKFLOW_HELP.bpmnImportFile} onChange={choose} />
        <TextField
          helpNotNeeded required label="Name" ariaLabel="Diagram name" value={name} onChange={setName}
          inputProps={{ maxLength: NAME_MAX }}
        />
        <FormActions
          error={error} onCancel={onClose} saveLabel="Import" saveDisabled={busy || !file || !name.trim()}
          onSave={() => void send()}
        />
      </div>
    </Modal>
  );
}

/**
 * @param diagram The written diagram to convert.
 * @param onConverted Called once the diagram is a BPMN diagram.
 * @param onClose Closes the dialog.
 */
export function ConvertDiagramModal({
  client, scope, workflowId, diagram, onConverted, onClose,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  diagram: Diagram;
  onConverted: () => void;
  onClose: () => void;
}) {
  const drawing = useMemo(() => drawingFromOutline(diagram), [diagram]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const convert = async () => {
    setBusy(true);
    setError(null);
    try {
      await client.convertDiagram(scope, workflowId, diagram.id, {
        row_version: diagram.row_version, xml: await writeDrawing(EMPTY_DOCUMENT, drawing.model),
        placed: drawing.placed, placed_lanes: drawing.placedLanes,
      });
      onConverted();
    } catch (err) {
      setError(toErrorMessage(err, "The diagram could not be converted."));
      setBusy(false);
    }
  };

  return (
    <Modal title="Convert to BPMN" onClose={onClose}>
      <div className="stack">
        <p style={{ margin: 0 }}>
          The diagram becomes a BPMN diagram, drawn automatically. Its steps keep their codes and links. It cannot be changed
          back; a version is kept first, from which the written form can be restored.
        </p>
        {drawing.moved && <p style={{ margin: 0 }}>A step in no lane is drawn in the first lane.</p>}
        {drawing.left.length > 0 && (
          <>
            <p style={{ margin: 0 }}>These connections cannot be drawn and will be removed:</p>
            <ul className="stack" style={{ gap: "var(--space-1)", margin: 0 }} aria-label="Connections that will be removed">
              {drawing.left.map((flow) => (
                <li key={flow.id}>
                  <CellText lines={2}>{flow.title}</CellText>
                  <span className="text-muted">{flow.problem}</span>
                </li>
              ))}
            </ul>
          </>
        )}
        <FormActions error={error} onCancel={onClose} saveLabel="Convert" saveDisabled={busy} onSave={() => void convert()} />
      </div>
    </Modal>
  );
}
