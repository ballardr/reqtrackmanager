/**
 * Module: modules/decisions/comparisons/ComparisonMatrixTab
 *
 * The Matrix tab of a comparison: its options against its evaluation criteria, where both are added and the options are scored.
 *
 * Responsibilities:
 * - Add an option by typing its name, options from records, and criteria; open, order and delete them.
 * - Score in the cells, with the ranks following at once, and save or discard all changes together.
 * - Open a cell for its rationale and evidence, or the pairwise comparison of a criterion scored that way.
 *
 * Design decisions:
 * - Nothing typed in a cell is stored until Save; a cell's dialog stores that one cell, because its rationale belongs to it.
 * - With independent evaluators a cell is read: their scores are given on the Evaluators tab and agreed on Moderation. Only a text or
 *   number that is entered once is written here, also while the scores are sealed.
 * - A new order is shown at once and kept until the scores are read again, so a dropped row does not jump back.
 *
 * External dependencies: `AssessmentMatrix`, `useScoreEdits`, `partsApi`.
 */
import { Undo2 } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";

import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { DetailCard } from "../../../components/DetailCard";
import { InlineTextInput } from "../../../components/FormFields";
import { Notice } from "../../../components/Notice";
import { Spinner } from "../../../components/Spinner";
import { ToggleButton } from "../../../components/ToggleButton";
import { AssessmentMatrix } from "./AssessmentMatrix";
import { CellDialog } from "./CellDialog";
import { cellView, criterionLine, emptyCell, optionQuestion } from "./cellView";
import { CriterionEditor } from "./CriterionEditor";
import { EnforcedMark } from "./EnforcedCriteria";
import { enforcedReason } from "./enforcedText";
import { COMPARISONS_HELP } from "./help";
import { JudgementsDialog } from "./JudgementsDialog";
import { isEnteredOnce, scaleOf } from "./criterionSettings";
import { cellKey, gridValues, isBadEdit, numberPoints, resultLine, scoreEntries, trialResult, type RuleOf } from "./matrixModel";
import { OptionDialog } from "./OptionDialog";
import type { ComparisonOption } from "./partTypes";
import {
  addOption, addOptionsFromRecords, confirmScores, getOptionJudgements, getScores, orderCriteria, orderOptions, removeCriterion, removeOption,
  saveOptionJudgements, saveScores, updateOption,
} from "./partsApi";
import { ComparisonRecordPicker } from "./PartReferences";
import { ScoringSettingsButton } from "./ScoringSettingsButton";
import { TurnMatrixButton } from "./TurnMatrixButton";
import type { Comparison, Criteria, Criterion } from "./types";
import type { MatrixContent } from "./useMatrixContent";
import { useMatrixOrientation } from "./useMatrixOrientation";
import { usePartsWrite } from "./usePartsWrite";
import { useScoreEdits } from "./useScoreEdits";

/** What is open over the matrix. */
type Open =
  | { kind: "cell"; optionId: string; criterionId: string }
  | { kind: "option"; optionId: string }
  | { kind: "criterion"; criterion: Criterion | null }
  | { kind: "pairs"; criterion: Criterion }
  | { kind: "records" }
  | { kind: "delete-option"; optionId: string }
  | { kind: "delete-criterion"; criterion: Criterion };

/** An order the person just made, until the stored one is read. */
interface NewOrder {
  axis: "options" | "criteria";
  ids: string[];
  version: number;
}

/**
 * @param projectId The comparison's project.
 * @param comparison / criteria What is shown.
 * @param content The scores and the texts of the options.
 * @param editable Whether the person may change the comparison as it is.
 * @param onChanged Called after a change.
 */
export function ComparisonMatrixTab({ projectId, comparison, criteria, content, editable, onChanged }: {
  projectId: string;
  comparison: Comparison;
  criteria: Criteria;
  content: MatrixContent;
  editable: boolean;
  onChanged: () => void;
}) {
  const { grid, options } = content;
  const comparisonId = comparison.id;
  const scale = { min: comparison.scale_min, max: comparison.scale_max };
  const write = usePartsWrite(onChanged);
  const [open, setOpen] = useState<Open | null>(null);
  const [name, setName] = useState("");
  const [newOrder, setNewOrder] = useState<NewOrder | null>(null);
  const [turned, turn] = useMatrixOrientation(grid?.option_ids.length ?? 0);
  const isAgreed = comparison.scoring_mode === "agreed";
  const enters = (criterion: Criterion) => editable && (isAgreed || isEnteredOnce(criterion));
  const scores = editable && (isAgreed || criteria.items.some(enters));

  const stored = useMemo(() => (grid ? gridValues(grid) : null), [grid]);
  const criterionOf = new Map(criteria.items.map((c) => [c.id, c]));
  const ruleOf: RuleOf = (id) => {
    const criterion = criterionOf.get(id);
    return criterion && { type: criterion.criterion_type, scale: scaleOf(criterion, scale) };
  };
  const edits = useScoreEdits({
    draftKey: scores ? `comparison-scores-${comparisonId}` : null, stored,
    blocked: (held) => Object.entries(held).some(([key, edit]) => isBadEdit(key, edit.value, ruleOf)),
    read: async () => gridValues(await getScores(projectId, comparisonId)),
    write: (held) => saveScores(projectId, comparisonId, scoreEntries(held, ruleOf)),
    onSaved: onChanged,
  });
  const results = useMemo(() => grid && trialResult(grid, edits.edits), [grid, edits.edits]);
  const points = useMemo(() => grid && numberPoints(grid, edits.edits), [grid, edits.edits]);
  const before = useMemo(() => grid && trialResult(grid), [grid]);

  if (!grid) return <Spinner />;

  const close = () => { setOpen(null); write.clear(); };
  const placedBy = (axis: NewOrder["axis"], ids: string[]) => (
    newOrder?.axis === axis && newOrder.version === grid.row_version && newOrder.ids.length === ids.length ? newOrder.ids : ids
  );
  const labelOf = new Map(grid.option_ids.map((id, index) => [id, grid.option_labels[index]]));
  const optionIds = placedBy("options", grid.option_ids);
  const criterionIds = placedBy("criteria", criteria.items.map((c) => c.id));
  const cellOf = (optionId: string, criterionId: string) => options.get(optionId)?.cells.find((c) => c.criterion_id === criterionId);
  const problems = Object.entries(edits.edits).some(([key, edit]) => isBadEdit(key, edit.value, ruleOf));

  async function add(event: FormEvent) {
    event.preventDefault();
    const label = name.trim();
    if (label === "" || write.busy) return;
    const added = await write.run(() => addOption(projectId, comparisonId, {
      label, description: null, supplier: null, external_reference: null, url: null, record: null,
    }), "Option added.");
    if (added) setName("");
  }

  async function order(axis: NewOrder["axis"], ids: string[]) {
    setNewOrder({ axis, ids, version: grid!.row_version });
    const put = axis === "options" ? orderOptions : orderCriteria;
    if (!await write.run(() => put(projectId, comparisonId, comparison.row_version, ids), "Order updated.")) setNewOrder(null);
  }

  const openCell = (optionId: string, criterionId: string) => {
    const criterion = criterionOf.get(criterionId)!;
    setOpen(criterion.score_method === "pairwise" && isAgreed
      ? { kind: "pairs", criterion } : { kind: "cell", optionId, criterionId });
  };
  const optionHeadings = optionIds.map((id) => {
    const result = results?.get(id);
    const was = edits.count > 0 ? before?.get(id)?.rank ?? null : undefined;
    const rating = options.get(id)?.record_rating;
    return {
      id, name: labelOf.get(id) ?? "", line: grid.scores_withheld || result?.state === "ruled_out" ? "" : resultLine(result, scale, was),
      isRuledOut: !grid.scores_withheld && result?.state === "ruled_out", isRecommended: grid.recommended_option_ids.includes(id),
      rating: rating ? `Rated ${rating}` : undefined,
      actions: editable ? [
        { label: "Edit…", onSelect: () => setOpen({ kind: "option", optionId: id }) },
        { label: "Delete…", danger: true, onSelect: () => setOpen({ kind: "delete-option", optionId: id }) },
      ] : undefined,
    };
  });
  const criterionHeadings = criterionIds.map((id) => {
    const criterion = criterionOf.get(id)!;
    const inPairs = criterion.score_method === "pairwise" && isAgreed;
    return {
      id, name: criterion.label, line: criterionLine(criterion),
      mark: criterion.enforced_by_type && <EnforcedMark typeName={criterion.enforced_by_type} />,
      actions: editable || inPairs ? [
        ...(editable ? [{ label: "Edit…", onSelect: () => setOpen({ kind: "criterion", criterion }) }] : []),
        ...(inPairs ? [{ label: editable ? "Compare options in pairs…" : "Show comparisons", onSelect: () => setOpen({ kind: "pairs", criterion }) }] : []),
        ...(editable ? [{
          label: "Delete…", danger: true, onSelect: () => setOpen({ kind: "delete-criterion", criterion }),
          ...(criterion.enforced_by_type ? { disabled: true, hint: `Enforced by ${criterion.enforced_by_type}`, title: enforcedReason(criterion.enforced_by_type) } : {}),
        }] : []),
      ] : undefined,
    };
  });
  const openedOption: ComparisonOption | undefined = open?.kind === "option" ? options.get(open.optionId) : undefined;
  const openedCriterion = open?.kind === "cell" ? criterionOf.get(open.criterionId) : undefined;
  const isEmpty = optionIds.length === 0 || criterionIds.length === 0;

  return (
    <DetailCard
      heading="Evaluation matrix" help={COMPARISONS_HELP.matrix}
      action={(
        <div className="row">
          {editable && <button type="button" className="btn btn-sm" onClick={() => setOpen({ kind: "criterion", criterion: null })}>Add criterion…</button>}
          {editable && <ScoringSettingsButton projectId={projectId} comparison={comparison} onChanged={onChanged} />}
          <TurnMatrixButton turned={turned} onTurn={turn} />
          {scores && (
            <>
              <ToggleButton label="Discard changes" disabled={edits.count === 0} onClick={edits.discard}><Undo2 /></ToggleButton>
              <button type="button" className="btn btn-sm btn-primary" disabled={edits.count === 0 || problems || edits.saving} onClick={() => void edits.save()}>
                {edits.count === 0 ? "Save" : `Save ${edits.count} ${edits.count === 1 ? "change" : "changes"}`}
              </button>
            </>
          )}
        </div>
      )}
    >
      {editable && (
        <form className="row" onSubmit={(event) => void add(event)}>
          <span style={{ flex: "0 1 22rem" }}><InlineTextInput ariaLabel="Name of the new option" placeholder="Name of a new option" value={name} onChange={setName} /></span>
          <button type="submit" className="btn" disabled={name.trim() === "" || write.busy}>Add option</button>
          <button type="button" className="btn" onClick={() => setOpen({ kind: "records" })}>Add from records…</button>
        </form>
      )}
      {grid.scores_withheld && <Notice>The evaluators' scores are sealed. They are shown once a moderator opens them.</Notice>}
      {edits.count > 0 && !grid.scores_withheld && <Notice title="Trial result (not saved)">The ranks follow your changes. Save stores them, and Discard changes returns to the stored scores.</Notice>}
      {isEmpty && (
        <p className="text-muted">
          {optionIds.length === 0 && criterionIds.length === 0 ? "This comparison has no options and no evaluation criteria yet."
            : optionIds.length === 0 ? "This comparison has no options yet." : "This comparison has no evaluation criteria yet."}
        </p>
      )}
      {(optionIds.length > 0 || criterionIds.length > 0) && (
        <AssessmentMatrix
          label="Evaluation matrix" criteria={criterionHeadings} options={optionHeadings} turned={turned}
          cell={(optionId, criterionId) => {
            const key = cellKey(optionId, criterionId);
            const criterion = criterionOf.get(criterionId)!;
            return {
              ...cellView(criterion, stored?.get(key) ?? "", cellOf(optionId, criterionId), edits.edits[key], enters(criterion), scaleOf(criterion, scale), points?.get(criterionId)?.get(optionId) ?? null),
              isSealed: grid.scores_withheld && !isEnteredOnce(criterion),
            };
          }}
          onChange={scores ? (optionId, criterionId, value) => edits.change(cellKey(optionId, criterionId), value) : undefined}
          onOpenCell={openCell} onOpenOption={(optionId) => setOpen({ kind: "option", optionId })}
          onOpenCriterion={(id) => setOpen({ kind: "criterion", criterion: criterionOf.get(id)! })} onVisibleOptions={content.onVisibleOptions}
          reorder={editable ? { options: (ids) => void order("options", ids), criteria: (ids) => void order("criteria", ids) } : undefined}
        />
      )}

      {open?.kind === "cell" && openedCriterion && options.has(open.optionId) && (
        <CellDialog
          projectId={projectId} comparisonId={comparisonId} option={{ id: open.optionId, label: labelOf.get(open.optionId) ?? "" }}
          criterion={openedCriterion} cell={cellOf(open.optionId, open.criterionId) ?? emptyCell(open.criterionId)}
          unsaved={edits.edits[cellKey(open.optionId, open.criterionId)]?.value} scale={scaleOf(openedCriterion, scale)} editable={enters(openedCriterion)} error={write.error} onClose={close}
          onSave={async (entry) => {
            if (!await write.submit(() => saveScores(projectId, comparisonId, [entry]), "Value saved.")) return;
            edits.forget(cellKey(entry.option_id, entry.criterion_id));
            close();
          }}
          onConfirm={enters(openedCriterion) ? async () => {
            const cells = [{ option_id: open.optionId, criterion_id: open.criterionId }];
            if (await write.submit(() => confirmScores(projectId, comparisonId, cells), "Value confirmed.")) close();
          } : undefined}
        />
      )}
      {openedOption && (
        <OptionDialog
          projectId={projectId} comparisonId={comparisonId} option={openedOption} scale={scale} editable={editable} error={write.error} onClose={close}
          onFilesChanged={onChanged}
          onSave={async (values) => {
            if (await write.submit(() => updateOption(projectId, comparisonId, openedOption.id, values), "Option updated.")) close();
          }}
        />
      )}
      {open?.kind === "criterion" && (
        <CriterionEditor
          projectId={projectId} comparison={comparison} criterion={open.criterion && (criterionOf.get(open.criterion.id) ?? open.criterion)} editable={editable} onChanged={onChanged} onClose={close}
        />
      )}
      {open?.kind === "pairs" && (
        <JudgementsDialog
          title={`Compare options: ${open.criterion.label}`} question={optionQuestion(open.criterion)} editable={enters(open.criterion)} error={write.error}
          items={optionIds.map((id) => ({ key: id, label: labelOf.get(id) ?? "" }))} onClose={close}
          read={() => getOptionJudgements(projectId, comparisonId, open.criterion.id)}
          onSave={async (change) => {
            if (await write.submit(() => saveOptionJudgements(projectId, comparisonId, open.criterion.id, change), "Comparisons saved.")) close();
          }}
        />
      )}
      {open?.kind === "records" && (
        <ComparisonRecordPicker
          projectId={projectId} comparisonId={comparisonId} title="Add options from records" multiple error={write.error} onCancel={close}
          present={new Set([...options.values()].flatMap(({ record }) => (record?.record_type ? [`${record.record_type}:${record.record_id}`] : [])))}
          saveLabel={(count) => `Add ${count} ${count === 1 ? "option" : "options"}`}
          onChoose={async (records) => {
            const added = await write.submit(
              () => addOptionsFromRecords(projectId, comparisonId, records.map(({ type, id }) => ({ type, id }))),
              ({ option_ids: added, already_present: present }) => (
                `${added.length} ${added.length === 1 ? "option" : "options"} added.${present > 0 ? ` ${present} already present.` : ""}`
              ),
            );
            if (added) close();
          }}
        />
      )}
      {open?.kind === "delete-option" && (
        <ConfirmDialog
          title={`Delete ${labelOf.get(open.optionId) ?? "this option"}?`} message="The option is deleted with its scores, rationale and files."
          confirmLabel="Delete option" onCancel={close}
          onConfirm={() => { close(); void write.run(() => removeOption(projectId, comparisonId, open.optionId), "Option deleted."); }}
        />
      )}
      {open?.kind === "delete-criterion" && (
        <ConfirmDialog
          title={`Delete ${open.criterion.label}?`} message="The criterion is deleted with every value under it." confirmLabel="Delete criterion"
          onCancel={close}
          onConfirm={() => { close(); void write.run(() => removeCriterion(projectId, comparisonId, open.criterion.id), "Criterion deleted."); }}
        />
      )}
    </DetailCard>
  );
}
