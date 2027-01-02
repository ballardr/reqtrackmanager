/**
 * Module: modules/architecture/DiagramTextPanel
 *
 * The Text tab of both diagram editors: the diagram as one line per record in an editable text box, a Preview that lists the
 * problems by line and column or every change in order, and an Apply that stores the previewed text in one transaction.
 *
 * Responsibilities:
 * - Read the text with the diagram `version` it was read at, keep what the person types in the draft the page holds (so a
 *   change of tab keeps it), and show the problems and changes the server found; nothing is stored until Apply.
 * - Apply only a text whose preview is current and clean. A text with deletions asks for a confirmation that lists them; a
 *   stale `version` offers to replace the text with the current one instead of overwriting a newer save.
 *
 * Design decisions:
 * - The server is the only judge of the text (one planner for Preview and Apply), so this component never parses it.
 * - The draft lives in the page, not here, so leaving the tab and coming back shows the same text and its stored base.
 * - The page saves or discards unsaved drawing changes before this tab opens, so a stored text never races a pending layout.
 * - Import from Mermaid only adds lines to the draft (`MermaidImportDialog`); like any edit it is stored by Preview and Apply.
 *
 * Dependencies: `DiagramTextApi` (block or state machine calls), `TextProblemList`, `ConfirmDialog`, `MermaidImportDialog`.
 */
import { useEffect, useRef, useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { AutoGrowTextarea } from "../../components/AutoGrowTextarea";
import { Badge } from "../../components/Badge";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FieldShell } from "../../components/FieldHelp";
import { InlineMessage } from "../../components/InlineMessage";
import { Spinner } from "../../components/Spinner";
import { TextProblemList } from "../../components/TextProblemList";
import { focusLine } from "../../utils/focusLine";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { ARCHITECTURE_HELP } from "./help";
import {
  actionLabel, appliedSummary, isDraftChanged, previewSummary, problemRows, removals, type DiagramTextDraft,
} from "./diagramTextModel";
import { importSummary } from "./mermaidImportModel";
import { MermaidImportDialog } from "./MermaidImportDialog";
import {
  DIAGRAM_TEXT_ACTION_TONE, DIAGRAM_TEXT_RECORD_LABEL, type DiagramTextApi, type DiagramTextPreview, type MermaidImportResult,
  type MermaidTypeChoices,
} from "./types";
import { isStaleVersion } from "./useStateMachineEditor";

/** The most lines the text box shows before it scrolls. */
const EDITOR_MAX_LINES = 40;

/** A preview with the exact text it was made for, so an edit after it makes it out of date. */
interface CheckedPreview {
  result: DiagramTextPreview;
  text: string;
}

/**
 * @param api The text calls of this diagram.
 * @param kind Which diagram kind, which chooses the help text.
 * @param mermaidTypes The element and connection type names a pasted flowchart can become (a block diagram); omitted for a state machine diagram.
 * @param editable False for an archived diagram: the text is shown read-only.
 * @param draft The text being edited, or null before it is read.
 * @param mayEdit False when the reader may not change the diagram: the text is shown with no Preview, Apply or Revert.
 * @param onDraftChange Sets the draft (the page keeps it across tabs); null clears it.
 * @param onApplied Called after an apply is stored, so the page reads the diagram again.
 */
export function DiagramTextPanel({
  api, kind, mermaidTypes, editable, mayEdit = true, draft, onDraftChange, onApplied,
}: {
  api: DiagramTextApi;
  kind: "block" | "state";
  mermaidTypes?: MermaidTypeChoices;
  editable: boolean;
  mayEdit?: boolean;
  draft: DiagramTextDraft | null;
  onDraftChange: (draft: DiagramTextDraft | null) => void;
  onApplied: () => void;
}) {
  const { showToast } = useToast();
  const wrap = useRef<HTMLDivElement>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [preview, setPreview] = useState<CheckedPreview | null>(null);
  const [busy, setBusy] = useState<"preview" | "apply" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [replacing, setReplacing] = useState(false);
  const [importing, setImporting] = useState(false);
  const hasDraft = draft !== null;

  useEffect(() => {
    if (hasDraft) return;
    let live = true;
    api.read().then(
      (stored) => {
        if (!live) return;
        onDraftChange({ text: stored.text, base: stored.text, version: stored.version });
        setLoadError(null);
      },
      (err) => { if (live) setLoadError(toErrorMessage(err, "The diagram text could not be read.")); },
    );
    return () => { live = false; };
  }, [hasDraft, api, onDraftChange]);

  if (loadError) return <InlineMessage>{loadError}</InlineMessage>;
  if (!draft) return <Spinner />;

  const changed = isDraftChanged(draft);
  const current = preview && preview.text === draft.text ? preview.result : null;
  const errors = current ? problemRows(current.issues, "error") : [];
  const warnings = current ? problemRows(current.issues, "warning") : [];
  const canApply = editable && !!current && current.ok && current.changes.length > 0 && busy === null;
  const deletions = current ? removals(current.changes) : [];

  function edit(text: string) {
    if (!draft) return;
    onDraftChange({ ...draft, text });
    setError(null);
  }

  async function runPreview() {
    if (!draft) return;
    setBusy("preview");
    setError(null);
    try {
      setPreview({ result: await api.preview(draft.text), text: draft.text });
    } catch (err) {
      setError(toErrorMessage(err, "The text could not be checked."));
    } finally {
      setBusy(null);
    }
  }

  async function runApply() {
    if (!draft || !current) return;
    setBusy("apply");
    setError(null);
    try {
      const applied = await api.apply(current.version, draft.text, current.requires_confirmation);
      onDraftChange({ text: applied.text, base: applied.text, version: applied.version });
      setPreview(null);
      setStale(false);
      showToast(appliedSummary(applied.counts));
      onApplied();
    } catch (err) {
      if (isStaleVersion(err)) setStale(true);
      else setError(toErrorMessage(err, "The text could not be applied."));
    } finally {
      setBusy(null);
    }
  }

  function imported(result: MermaidImportResult) {
    if (!draft) return;
    onDraftChange({ ...draft, text: result.text });
    setError(null);
    showToast(importSummary(result));
  }

  function revert() {
    if (!draft) return;
    onDraftChange({ ...draft, text: draft.base });
    setPreview(null);
    setError(null);
  }

  function reload() {
    setReplacing(false);
    setStale(false);
    setPreview(null);
    setError(null);
    onDraftChange(null);
  }

  const jump = (line: number) => focusLine(wrap.current?.querySelector("textarea") ?? null, draft.text, line);

  return (
    <div className="stack">
      {mayEdit && <div className="row" style={{ gap: "var(--space-2)", flexWrap: "wrap" }}>
        <button type="button" className="btn" disabled={!editable || busy !== null} onClick={() => void runPreview()}>
          {busy === "preview" ? "Checking…" : "Preview changes"}
        </button>
        <button
          type="button" className="btn btn-primary" disabled={!canApply}
          onClick={() => (current?.requires_confirmation ? setConfirming(true) : void runApply())}
        >
          {busy === "apply" ? "Applying…" : "Apply"}
        </button>
        <button type="button" className="btn" disabled={!changed || busy !== null} onClick={revert}>Revert changes</button>
        {editable && (
          <ActionMenu
            triggerLabel="Diagram text actions" disabled={busy !== null}
            items={[{ label: "Import from Mermaid…", onSelect: () => setImporting(true) }]}
          />
        )}
      </div>}

      {stale && (
        <div role="alert" className="card stack">
          <p style={{ margin: 0 }}>
            Someone changed this diagram after the text was read, so the text was not applied. Replace your text with the current
            version to continue; your edits to the text will be lost.
          </p>
          <button type="button" className="btn btn-primary" style={{ alignSelf: "flex-start" }} onClick={() => setReplacing(true)}>
            Replace with the current text
          </button>
        </div>
      )}
      <InlineMessage>{error}</InlineMessage>

      <div ref={wrap}>
        <FieldShell
          label="Diagram text" controlId="diagram-text"
          help={kind === "block" ? ARCHITECTURE_HELP.diagramTextBlock : ARCHITECTURE_HELP.diagramTextState}
        >
          <AutoGrowTextarea
            plainText="The diagram's source text, read by the diagram text parser"
            id="diagram-text" className="input layout-editor" value={draft.text} onChange={edit} rows={16}
            maxVisibleLines={EDITOR_MAX_LINES} aria-label="Diagram text" spellCheck={false} readOnly={!editable}
          />
        </FieldShell>
      </div>

      <div aria-live="polite" className="stack">
        {busy === "preview" && <span className="text-muted">Checking…</span>}
        {current && current.ok && current.changes.length === 0 && <span className="text-muted">This text makes no change.</span>}
        {current && current.ok && current.changes.length > 0 && <strong>{previewSummary(current.counts)}</strong>}
        <TextProblemList problems={errors} onJump={jump} />
        <TextProblemList problems={warnings} onJump={jump} title={warnings.length === 1 ? "1 warning" : `${warnings.length} warnings`} />
      </div>

      {current && current.ok && current.changes.length > 0 && (
        <ol className="stack" aria-label="Changes this text makes" style={{ margin: 0, padding: 0, listStyle: "none", gap: "var(--space-2)" }}>
          {current.changes.map((change, index) => (
            <li key={index} className="card stack" style={{ gap: "var(--space-1)", overflowWrap: "anywhere" }}>
              <div className="row" data-stress-row style={{ gap: "var(--space-2)", flexWrap: "nowrap", alignItems: "baseline" }}>
                <span style={{ flex: "none" }}><Badge tone={DIAGRAM_TEXT_ACTION_TONE[change.action]}>{actionLabel(change)}</Badge></span>
                <span className="text-muted" style={{ flex: "none" }}>{DIAGRAM_TEXT_RECORD_LABEL[change.record_type]}</span>
                <strong style={{ flex: "1 1 0", minWidth: 0, overflowWrap: "anywhere" }}>{change.label}</strong>
                {change.line !== null && (
                  <button type="button" className="btn btn-sm" style={{ flex: "none" }} onClick={() => jump(change.line ?? 1)}>Line {change.line}</button>
                )}
              </div>
              {change.note && <span className="text-muted">{change.note}</span>}
              {change.fields.length > 0 && (
                <dl style={{ margin: 0 }}>
                  {change.fields.map((field) => (
                    <div key={field.field}>
                      <dt className="text-muted">{field.field}</dt>
                      <dd style={{ margin: 0 }}>
                        <span style={{ textDecoration: "line-through" }}>{field.before || "empty"}</span>
                        {" → "}
                        <span>{field.after || "empty"}</span>
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
            </li>
          ))}
        </ol>
      )}

      {confirming && (
        <ConfirmDialog
          title="Delete records?" confirmLabel="Apply and delete"
          message={
            <div className="stack">
              <span>Applying this text deletes the following. This cannot be undone.</span>
              <ul style={{ margin: 0 }}>
                {deletions.map((change, index) => <li key={index} style={{ overflowWrap: "anywhere" }}>{change.label}</li>)}
              </ul>
            </div>
          }
          onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); void runApply(); }}
        />
      )}
      {importing && (
        <MermaidImportDialog api={api} text={draft.text} types={mermaidTypes} onImported={imported} onClose={() => setImporting(false)} />
      )}
      {replacing && (
        <ConfirmDialog
          title="Replace your text?" confirmLabel="Replace" confirmTone="primary"
          message="Your edits to the text are replaced with the diagram's current text, and nothing from them is applied."
          onCancel={() => setReplacing(false)} onConfirm={reload}
        />
      )}
    </div>
  );
}
