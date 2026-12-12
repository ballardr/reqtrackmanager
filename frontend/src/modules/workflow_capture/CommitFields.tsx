/**
 * Module: modules/workflow_capture/CommitFields
 *
 * The fields of the BPMN and Blueprint selection panels: each reports its value once, on leaving it (a one-line field also on
 * Enter), so one edit is one undo step. A form that holds its own draft passes `live` and gets every change at once. A caller keys a field by its subject; a value changed elsewhere (undo, a save)
 * replaces what the field shows without remounting it, so the field keeps the focus.
 */
import { useState } from "react";

import { TextAreaField, TextField } from "../../components/FormFields";
import { NAME_MAX, TEXT_MAX } from "./types";

/** What the field shows while it is edited, replaced when the stored value changes. */
function useFieldDraft(value: string) {
  const [state, setState] = useState({ value, draft: value });
  if (state.value !== value) setState({ value, draft: value });
  return [state.draft, (draft: string) => setState({ value, draft })] as const;
}

/** A one-line field. A required value that has been emptied returns to what it was; a `live` field reports each change. */
export function CommitField({
  label, value, onCommit, help, required = false, disabled = false, live = false,
}: { label: string; value: string; onCommit: (value: string) => void; help: string; required?: boolean; disabled?: boolean; live?: boolean }) {
  const [draft, setDraft] = useFieldDraft(value);
  const commit = () => {
    const next = draft.trim();
    if (required && !next) setDraft(value);
    else if (next !== value) onCommit(next);
  };
  return (
    <TextField
      help={help} label={label} value={draft} required={required} disabled={disabled}
      onChange={(next) => { setDraft(next); if (live) onCommit(next); }}
      inputProps={{ maxLength: NAME_MAX, onBlur: live ? undefined : commit, onKeyDown: live ? undefined : (e) => { if (e.key === "Enter") commit(); } }}
    />
  );
}

/** A Markdown field, committed when focus leaves the editor and its view switch (each change when `live`). */
export function CommitMarkdownField({
  label, value, onCommit, help, live = false,
}: { label: string; value: string; onCommit: (value: string) => void; help: string; live?: boolean }) {
  const [draft, setDraft] = useFieldDraft(value);
  return (
    <div onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget) && draft !== value) onCommit(draft); }}>
      <TextAreaField
        markdown label={label} help={help} rows={3} value={draft}
        onChange={(next) => { setDraft(next); if (live) onCommit(next); }} inputProps={{ maxLength: TEXT_MAX }}
      />
    </div>
  );
}
