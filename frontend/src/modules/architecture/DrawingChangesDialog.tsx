/**
 * Module: modules/architecture/DrawingChangesDialog
 *
 * The prompt a diagram editor shows when the person opens the Text tab with unsaved drawing changes: Save them, Discard them
 * or Cancel and stay. The text is read from, and applied to, the stored diagram, so the drawing is settled first.
 *
 * Design: a tier-1 confirm built on `ModalBase` like `DiscardChangesDialog`, with a third choice because the changes are
 * worth keeping as often as not; Cancel is the default focus and leaves everything as it was.
 */
import { ModalBase } from "../../components/ModalBase";

/**
 * @param saving True while the drawing is being saved; both choices are unavailable meanwhile.
 * @param onSave Stores the drawing, then opens the Text tab.
 * @param onDiscard Drops the unsaved drawing changes, then opens the Text tab.
 * @param onCancel Closes the prompt and stays on the current tab.
 */
export function DrawingChangesDialog({
  saving, onSave, onDiscard, onCancel,
}: { saving: boolean; onSave: () => void; onDiscard: () => void; onCancel: () => void }) {
  return (
    <ModalBase title="Unsaved drawing changes" onClose={onCancel}>
      <p className="text-muted" style={{ margin: 0 }}>
        The text shows the stored diagram, not your unsaved drawing changes. Save them to include them in the text, or discard them.
      </p>
      <div className="row" style={{ justifyContent: "flex-end", flexWrap: "wrap" }}>
        <button type="button" className="btn" onClick={onCancel} autoFocus>Cancel</button>
        <button type="button" className="btn btn-danger" disabled={saving} onClick={onDiscard}>Discard changes</button>
        <button type="button" className="btn btn-primary" disabled={saving} onClick={onSave}>{saving ? "Saving…" : "Save drawing"}</button>
      </div>
    </ModalBase>
  );
}
