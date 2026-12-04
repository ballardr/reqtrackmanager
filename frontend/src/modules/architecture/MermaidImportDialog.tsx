/**
 * Module: modules/architecture/MermaidImportDialog
 *
 * The dialog of the Text tab's **Import from Mermaid…** row: paste a Mermaid flowchart or state diagram, choose the types it
 * becomes, and add it to the diagram text as new lines for the normal preview.
 *
 * Responsibilities:
 * - Collect the Mermaid text and, for a block diagram, the element type and connection type, and ask the server to convert it
 *   (`DiagramTextApi.importMermaid`); the converted text replaces the draft through `onImported`.
 * - List every statement the server did not import and every change it made to what was written, so nothing is dropped
 *   without being shown. A clean import closes the dialog; one with findings stays open on the list until the person is done.
 *
 * Design decisions:
 * - The server is the only reader of Mermaid (one reader for the screen and the MCP-free API); this component never parses it.
 * - Nothing is stored here: the result is text, and the Text tab's Preview and Apply are the only writers.
 * - Follows the form header, required-field and field-help patterns; long statements are wrapped, never cut.
 *
 * Dependencies: `DiagramTextApi`, `FormActions`, `Modal`, `TextAreaField`, `LabeledSelect`, `Badge`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { TextAreaField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import { ARCHITECTURE_HELP } from "./help";
import { findingHeading, importSummary, splitFindings } from "./mermaidImportModel";
import type { DiagramTextApi, MermaidImportFinding, MermaidImportResult, MermaidTypeChoices } from "./types";

/** The face source text is shown in, as in the diagram text box. */
const MONOSPACE = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";

/**
 * One group of findings: its heading, then a row per statement with its source line, the reason and the statement.
 *
 * @param findings The findings of one kind; nothing is drawn for an empty list.
 * @param kind Which kind they are, for the heading.
 */
export function MermaidFindingList({ findings, kind }: { findings: readonly MermaidImportFinding[]; kind: MermaidImportFinding["kind"] }) {
  if (findings.length === 0) return null;
  const title = findingHeading(findings.length, kind);
  return (
    <div className="stack" style={{ gap: "var(--space-2)" }}>
      <strong>{title}</strong>
      <ul aria-label={title} style={{ margin: 0, paddingLeft: "var(--space-4)" }}>
        {findings.map((finding, index) => (
          <li key={index} data-stress-row style={{ overflowWrap: "anywhere" }}>
            <span>Line {finding.line}: {finding.message}</span>
            <div className="text-muted" style={{ overflowWrap: "anywhere", fontFamily: MONOSPACE, fontSize: "0.85em" }}>
              {finding.statement}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * @param api The text calls of the diagram.
 * @param text The diagram text being edited, which the imported lines are added to.
 * @param types The type names a flowchart can become, for a block diagram; omitted for a state machine diagram.
 * @param onImported Called with the server's result (the new text and what it created) as soon as the conversion succeeds.
 * @param onClose Closes the dialog.
 */
export function MermaidImportDialog({
  api, text, types, onImported, onClose,
}: {
  api: DiagramTextApi;
  text: string;
  types?: MermaidTypeChoices;
  onImported: (result: MermaidImportResult) => void;
  onClose: () => void;
}) {
  const [source, setSource] = useState("");
  const [elementType, setElementType] = useState(types?.elements[0] ?? "");
  const [connectionType, setConnectionType] = useState(types?.connections[0] ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<MermaidImportResult | null>(null);
  const block = types !== undefined;

  async function convert() {
    setBusy(true);
    setError(null);
    try {
      const converted = await api.importMermaid({
        mermaid: source, text, element_type: block ? elementType : null, connection_type: block ? connectionType || null : null,
      });
      onImported(converted);
      if (converted.findings.length === 0) onClose();
      else setResult(converted);
    } catch (err) {
      setError(toErrorMessage(err, "The Mermaid text could not be converted."));
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    const { unsupported, adjusted } = splitFindings(result.findings);
    return (
      <Modal title="Import from Mermaid" onClose={onClose}>
        <div className="stack">
          <FormActions onCancel={onClose} onSave={onClose} saveLabel="Done" />
          <span role="status">{importSummary(result)}</span>
          <MermaidFindingList findings={unsupported} kind="unsupported" />
          <MermaidFindingList findings={adjusted} kind="adjusted" />
        </div>
      </Modal>
    );
  }

  return (
    <Modal title="Import from Mermaid" onClose={onClose} dirty={source.trim() !== ""}>
      <div className="stack">
        <FormActions
          error={error} onCancel={onClose} onSave={() => void convert()} saveLabel={busy ? "Converting…" : "Convert"}
          saveDisabled={busy || source.trim() === "" || (block && elementType === "")}
        />
        <TextAreaField
          required label="Mermaid text" help={ARCHITECTURE_HELP.mermaidSource} value={source} onChange={setSource} rows={10}
          plainText="Mermaid source text, read by the Mermaid importer"
          inputProps={{ spellCheck: false, style: { fontFamily: MONOSPACE } }}
        />
        {block && (
          <>
            <LabeledSelect
              required label="Element type" help={ARCHITECTURE_HELP.mermaidElementType} value={elementType}
              options={types.elements.map((name) => ({ value: name, label: name }))} onChange={setElementType} placeholder={null}
            />
            <LabeledSelect
              label="Connection type" help={ARCHITECTURE_HELP.mermaidConnectionType} value={connectionType}
              options={types.connections.map((name) => ({ value: name, label: name }))} onChange={setConnectionType} placeholder={null}
            />
          </>
        )}
      </div>
    </Modal>
  );
}
