/**
 * Module: modules/compliance/EvidenceLinker
 *
 * The one control that links a project's evidence to a record that cites it: a list of the linked evidence, each with an
 * Unlink button, and a picker with a Link button for the project's other evidence.
 *
 * Responsibilities:
 * - Draw the linked list, the empty state and the picker; call back to link and unlink.
 * - Leave loading, the toasts and the choice of record to the caller, so a requirement, a required action and a review
 *   share one control over their own endpoints.
 *
 * Design decisions:
 * - `noun` names the record the evidence is linked to ("this requirement", "required action Verify access"); the linker is a
 *   group with that name and its picker carries it, so a panel that holds several linkers (one per required action) gives
 *   each a distinct accessible name.
 * - Titles are `CellText`, so a long title never moves the Unlink button off its row.
 *
 * Dependencies: `CellText`, `InlineSelect`.
 */
import { useState, type ReactNode } from "react";

import { CellText } from "../../components/CellText";
import { InlineSelect } from "../../components/LabeledSelect";

/** The part of a piece of evidence the linker shows. */
export interface LinkableEvidence {
  id: string;
  title: string;
}

/**
 * Lists linked evidence and offers the rest of the project's evidence to link.
 *
 * @param linked The evidence already linked.
 * @param candidates The evidence that could be linked; entries already in `linked` are left out here.
 * @param noun Names what the evidence is linked to ("this requirement", "this review"); it is part of the accessible names.
 * @param onLink Links the chosen evidence; the caller reloads and reports.
 * @param onUnlink Unlinks one evidence.
 * @param emptyText Shown when nothing is linked.
 * @param extra More controls on the picker's row, such as a button that uploads new evidence.
 */
export function EvidenceLinker({
  linked, candidates, noun, onLink, onUnlink, emptyText = "No evidence linked yet.", extra,
}: {
  linked: LinkableEvidence[];
  candidates: LinkableEvidence[];
  noun: string;
  onLink: (evidenceId: string) => Promise<void>;
  onUnlink: (evidenceId: string) => Promise<void>;
  emptyText?: string;
  extra?: ReactNode;
}) {
  const [chosen, setChosen] = useState("");
  const linkedIds = new Set(linked.map((e) => e.id));
  const linkable = candidates.filter((e) => !linkedIds.has(e.id));

  return (
    <div className="stack" role="group" aria-label={`Evidence for ${noun}`}>
      {linked.length === 0 ? (
        <p className="text-muted" style={{ margin: 0 }}>{emptyText}</p>
      ) : (
        <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {linked.map((e) => (
            <li
              key={e.id} className="row" data-stress-row
              style={{ justifyContent: "space-between", flexWrap: "nowrap", padding: "var(--space-1) 0" }}
            >
              <CellText lines={2}>{e.title}</CellText>
              <button
                className="btn btn-danger" style={{ flex: "none" }} aria-label={`Unlink ${e.title}`}
                onClick={() => void onUnlink(e.id)}
              >
                Unlink
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="row" style={{ gap: "var(--space-3)", flexWrap: "wrap" }}>
        {linkable.length > 0 && (
          <>
            <InlineSelect
              ariaLabel={`Link existing evidence to ${noun}`} value={chosen} placeholder="Select evidence to link…"
              onChange={setChosen} fixedWidth="16rem"
              options={linkable.map((e) => ({ value: e.id, label: e.title }))}
            />
            <button
              className="btn" disabled={!chosen}
              onClick={() => { void onLink(chosen).then(() => setChosen("")); }}
            >
              Link
            </button>
          </>
        )}
        {extra}
      </div>
    </div>
  );
}
