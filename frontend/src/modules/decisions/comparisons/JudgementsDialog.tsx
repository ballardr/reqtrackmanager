/**
 * Module: modules/decisions/comparisons/JudgementsDialog
 *
 * The pairwise answers about the options under one criterion, or about the weights, in a dialog.
 *
 * Responsibilities:
 * - `JudgementsDialog`: answer, change and remove comparisons, and save them together with a reason.
 * - `JudgementsTable`: the stored answers as a read-only table, for a reader, a locked comparison and a version.
 *
 * Design decisions:
 * - The dialog holds the answers until Save, because the scores they give are calculated from all of them.
 * - The reason is one field for the answers changed in this sitting; a pair that is not touched keeps its own.
 * - An evaluator's answers leave out what an AI client proposed: a proposal counts nothing until the evaluator confirms it, and
 *   showing it beside the question would steer the answer.
 *
 * External dependencies: `PairwiseJudgements`, `judgementChange`.
 */
import { useState } from "react";

import { CellText } from "../../../components/CellText";
import { DirectoryTable } from "../../../components/DirectoryTable";
import { FilteredRows } from "../../../components/FilteredRows";
import { FormActions } from "../../../components/FormActions";
import { TextAreaField } from "../../../components/FormFields";
import { LoadFailed } from "../../../components/LoadFailed";
import { MarkdownSummary } from "../../../components/MarkdownSummary";
import { Modal } from "../../../components/Modal";
import { Notice } from "../../../components/Notice";
import { PairwiseJudgements } from "../../../components/PairwiseJudgements";
import { cycleSort, type SortState } from "../../../components/sortState";
import { Spinner } from "../../../components/Spinner";
import { toErrorMessage } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { PAIRWISE_STRENGTH_LABEL } from "../../../utils/pairwise";
import { sortRows } from "../../../utils/sortRows";
import { COMPARISONS_HELP } from "./help";
import { heldFrom, judgementChange, type HeldJudgement } from "./judgementChange";
import type { Judgement, Judgements, JudgementsChange } from "./partTypes";

const SEARCH_ABOVE = 10;

/**
 * @param judgements The stored answers.
 * @param nameOf The name of an item.
 */
export function JudgementsTable({ judgements, nameOf }: { judgements: Judgement[]; nameOf: (id: string) => string }) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState | null>(null);
  return (
    <FilteredRows
      sectionKey="stored-judgements" rows={judgements} noun="comparisons" search={search} onSearch={setSearch} searchAbove={SEARCH_ABOVE}
      searchPlaceholder="Search by name or reason" searchText={(j) => [nameOf(j.preferred_id), nameOf(j.other_id), j.rationale ?? ""]}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel="Pairwise comparisons" rowKey={(j) => j.id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key))}
          emptyState={<p className="text-muted">Nothing has been compared yet.</p>}
          rows={sortRows(matching, sort, {
            preferred: (j) => nameOf(j.preferred_id), other: (j) => nameOf(j.other_id), answer: (j) => j.strength, reason: (j) => j.rationale ?? null,
          })}
          columns={[
            { key: "preferred", label: "Preferred", sortable: true, render: (j) => <CellText lines={2}>{nameOf(j.preferred_id)}</CellText> },
            { key: "other", label: "Compared with", sortable: true, render: (j) => <CellText lines={2}>{nameOf(j.other_id)}</CellText> },
            {
              key: "answer", label: "Answer", sortable: true,
              render: (j) => <>{PAIRWISE_STRENGTH_LABEL[j.strength]} ({j.strength}){j.is_proposed && <span className="text-muted"> · Proposed by AI</span>}</>,
            },
            { key: "reason", label: "Reason", sortable: true, render: (j) => (j.rationale ? <MarkdownSummary text={j.rationale} math lines={2} /> : "–") },
          ]}
        />
      )}
    </FilteredRows>
  );
}

/**
 * @param title The dialog's title.
 * @param question The question asked of each pair.
 * @param items The items compared, in order.
 * @param read Reads the stored answers.
 * @param editable Whether the person may answer.
 * @param own Whether the answers are an evaluator's own.
 * @param error The message of the last refused save.
 * @param onSave Receives the change.
 * @param onClose Closes the dialog.
 */
export function JudgementsDialog({ title, question, items, read, editable, own = false, error, onSave, onClose }: {
  title: string;
  question: string;
  items: { key: string; label: string }[];
  read: () => Promise<Judgements>;
  editable: boolean;
  own?: boolean;
  error?: string | null;
  onSave: (change: JudgementsChange) => void;
  onClose: () => void;
}) {
  const [stored, setStored] = useState<Judgement[] | null>(null);
  const [held, setHeld] = useState<HeldJudgement[]>([]);
  const [reason, setReason] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const nameOf = (id: string) => items.find((item) => item.key === id)?.label ?? "";

  const load = async () => {
    try {
      const { judgements } = await read();
      const shown = own ? judgements.filter((j) => !j.is_proposed) : judgements;
      setStored(shown);
      setHeld(heldFrom(shown));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load the comparisons."));
    }
  };
  useLoadOnChange(load, [title]);

  const change = judgementChange(stored ?? [], held, reason);
  const dirty = change.judgements.length > 0 || change.remove.length > 0;
  const proposed = stored?.filter((j) => j.is_proposed).length ?? 0;

  return (
    <Modal title={title} onClose={onClose} size="lg" dirty={dirty}>
      <div className="stack">
        {failure && <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />}
        {!failure && stored === null && <Spinner />}
        {stored !== null && proposed > 0 && (
          <Notice tone="warning" title="Proposed by AI">
            {proposed === 1 ? "One of these answers was" : `${proposed} of these answers were`} proposed by an AI client and not confirmed.
          </Notice>
        )}
        {stored !== null && !editable && <JudgementsTable judgements={stored} nameOf={nameOf} />}
        {stored !== null && editable && items.length < 2 && <p className="text-muted">Comparing in pairs needs at least two items.</p>}
        {stored !== null && editable && items.length >= 2 && (
          <>
            <PairwiseJudgements items={items} judgements={held} question={question} onChange={(next) => setHeld(next as HeldJudgement[])} />
            <TextAreaField markdown="math" label="Reason for the changed answers" help={COMPARISONS_HELP.judgementReason} value={reason} onChange={setReason} />
          </>
        )}
        {editable && <FormActions error={error} onCancel={onClose} saveDisabled={!dirty} onSave={() => onSave(change)} />}
      </div>
    </Modal>
  );
}
