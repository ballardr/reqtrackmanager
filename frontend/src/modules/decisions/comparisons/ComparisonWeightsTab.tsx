/**
 * Module: modules/decisions/comparisons/ComparisonWeightsTab
 *
 * The Weights tab of a comparison: how much each weighted criterion counts, by the comparison's weighting method, with the result
 * the weights give.
 *
 * Responsibilities:
 * - Entered weights: a number for each criterion, with its share.
 * - Order of importance: the criteria in order, moved with a grip, with ties.
 * - Pairwise comparison: the shares, and the dialog that asks the questions.
 * - Show the trial result of unsaved weights beside the stored ranks, save all of them at once, or discard them.
 *
 * Design decisions: unsaved weights are kept and checked as unsaved scores are (`useScoreEdits`): each with the value it replaces,
 * so a weight somebody else changed is never overwritten.
 *
 * External dependencies: `RowReorder`, `utils/assessment`, `partsApi`.
 */
import { Undo2 } from "lucide-react";
import { useMemo, useState } from "react";

import { CellText } from "../../../components/CellText";
import { DetailCard } from "../../../components/DetailCard";
import { DirectoryTable, type DirectoryColumn } from "../../../components/DirectoryTable";
import { InlineCheckbox, InlineTextInput } from "../../../components/FormFields";
import { MarkdownSummary } from "../../../components/MarkdownSummary";
import { Notice } from "../../../components/Notice";
import { flatRows } from "../../../components/reorderSlots";
import { ReorderGrip, RowReorder } from "../../../components/RowReorder";
import { cycleSort, type SortState } from "../../../components/sortState";
import { ToggleButton } from "../../../components/ToggleButton";
import { rankOrderWeights, weightProblem, weightShares } from "../../../utils/assessment";
import { sortRows } from "../../../utils/sortRows";
import { getCriteria } from "./api";
import { CriteriaTable } from "./CriteriaTable";
import { CriterionEditor } from "./CriterionEditor";
import { CriterionName } from "./EnforcedCriteria";
import { COMPARISONS_HELP } from "./help";
import { JudgementsDialog } from "./JudgementsDialog";
import { ruledOutExtremes, trialResult, valueText } from "./matrixModel";
import type { ScoreGrid } from "./partTypes";
import { getWeightJudgements, saveWeightJudgements, updateWeights } from "./partsApi";
import { ResultTable, type ResultExtreme, type ResultRow } from "./ResultTable";
import { ScoringSettingsButton } from "./ScoringSettingsButton";
import { amount, WEIGHTING_METHOD_LABEL } from "./types";
import type { Comparison, Criteria, Criterion, WeightingMethod } from "./types";
import { usePartsWrite } from "./usePartsWrite";
import { useScoreEdits } from "./useScoreEdits";
import { moved, placed, ranksOf, type PlacedCriterion } from "./weightOrder";
import "./matrix.css";

const WEIGHT = /^\d{1,6}(\.\d{1,6})?$/;

/** The stored weight, or place in the order, of each weighted criterion as text. */
const storedValues = (criteria: Criteria, method: WeightingMethod) => new Map(
  criteria.items.filter((c) => c.is_weighted).map((c) => [c.id, valueText(method === "ranked" ? c.importance_rank : c.weight)] as const),
);

/** The result of a trial, the ranked options first, as the table shows it; null while the weights give none. */
function trialRows(grid: ScoreGrid, criteria: Criteria, weights: Record<string, number>): { rows: ResultRow[]; extremes: ResultExtreme[] } | null {
  const stored = trialResult(grid);
  const trial = trialResult(grid, {}, weights);
  if (!trial) return null;
  const criterionNames = new Map(criteria.items.map((c) => [c.id, c.label]));
  const optionNames = new Map(grid.option_ids.map((id, index) => [id, grid.option_labels[index]]));
  const names = (ids: string[]) => ids.map((id) => criterionNames.get(id) ?? "");
  const rows = grid.option_ids.map((id, index): ResultRow => {
    const { state, rank, total, missing, failed } = trial.get(id)!;
    return {
      id, label: grid.option_labels[index], isRecommended: grid.recommended_option_ids.includes(id), state, rank, total, missing: names(missing),
      failed: names(failed), was: stored?.get(id)?.rank ?? null,
    };
  }).sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity) || 0);
  const extremes = Object.entries(ruledOutExtremes(grid, trial)).map(([id, held]) => (
    { criterion: criterionNames.get(id) ?? "", options: held.map((option) => optionNames.get(option) ?? "") }
  ));
  return { rows, extremes };
}

/**
 * @param projectId The comparison's project.
 * @param comparison / criteria What is shown.
 * @param grid Every score, for the trial result; null while it loads.
 * @param editable Whether the person may change the comparison as it is.
 * @param onChanged Called after a change.
 */
export function ComparisonWeightsTab({ projectId, comparison, criteria, grid, editable, onChanged }: {
  projectId: string;
  comparison: Comparison;
  criteria: Criteria;
  grid: ScoreGrid | null;
  editable: boolean;
  onChanged: () => void;
}) {
  // From the criteria and not the comparison, so the method and the weights shown are always of the same reading.
  const method = criteria.weighting_method;
  const write = usePartsWrite(onChanged);
  const [opened, setOpened] = useState<Criterion | null>(null);
  const [sort, setSort] = useState<SortState | null>(null);
  const [judging, setJudging] = useState(false);
  const weighted = criteria.items.filter((c) => c.is_weighted);
  const others = criteria.items.filter((c) => !c.is_weighted);

  const stored = useMemo(() => storedValues(criteria, method), [criteria, method]);
  const typed = (id: string) => edits.edits[id]?.value ?? stored.get(id) ?? "";
  const badWeight = (value: string) => method === "direct" && !WEIGHT.test(value);

  const edits = useScoreEdits({
    draftKey: editable && method !== "pairwise" ? `comparison-weights-${method}-${comparison.id}` : null, stored,
    blocked: (held) => Object.values(held).some((edit) => badWeight(edit.value)),
    read: async () => storedValues(await getCriteria(projectId, comparison.id), method),
    write: (held) => updateWeights(projectId, comparison.id, comparison.row_version, Object.entries(held).map(([criterion_id, { value }]) => (
      method === "ranked" ? { criterion_id, importance_rank: Number(value) } : { criterion_id, weight: value }
    ))),
    onSaved: onChanged, noun: ["weight", "weights"],
  });

  const order = placed(weighted.map((c) => c.id), (id) => (typed(id) === "" ? null : Number(typed(id))));
  const weights: Record<string, number> = method === "direct"
    ? Object.fromEntries(weighted.map((c) => [c.id, Number(typed(c.id)) || 0]))
    : method === "ranked" && edits.count > 0 ? rankOrderWeights(ranksOf(order))
    : Object.fromEntries(weighted.map((c) => [c.id, Number(c.weight)]));
  const problem = edits.count > 0 ? weightProblem(Object.values(weights)) : criteria.weight_problem;
  const shares = weightProblem(Object.values(weights)) ? {} : weightShares(weights);
  const blocked = problem !== null || weighted.some((c) => edits.edits[c.id] && badWeight(edits.edits[c.id].value));
  const setOrder = (next: PlacedCriterion[]) => Object.entries(ranksOf(next)).forEach(([id, rank]) => edits.change(id, String(rank)));
  const byId = new Map(weighted.map((c) => [c.id, c]));
  const shown = method === "ranked" ? order.map(({ id }) => byId.get(id)!) : weighted;
  const isRanked = method === "ranked";

  const columns: DirectoryColumn<Criterion>[] = [
    {
      key: "criterion", label: "Criterion", sortable: true,
      render: (c) => (
        <span className="row" style={{ flexWrap: "nowrap", gap: "var(--space-1)" }}>
          {isRanked && <ReorderGrip id={c.id} />}
          <CriterionName criterion={c}>
            <button type="button" className="link-button" style={{ textAlign: "left", minWidth: 0 }} onClick={() => setOpened(c)}>
              <CellText lines={2}>{c.label}</CellText>
            </button>
          </CriterionName>
        </span>
      ),
    },
    ...(method === "direct" ? [{
      key: "weight", label: "Weight", sortable: true, help: COMPARISONS_HELP.weight, fixedWidth: "9rem",
      render: (c: Criterion) => (
        <>
          <InlineTextInput type="number" ariaLabel={`Weight of ${c.label}`} value={typed(c.id)} onChange={(value) => edits.change(c.id, value)} />
          {badWeight(typed(c.id)) && edits.edits[c.id] && <span style={{ color: "var(--color-danger)", fontSize: "0.75rem" }}>A number from 0, at most 6 decimal places</span>}
        </>
      ),
    }] : []),
    ...(isRanked ? [{
      key: "tied", label: "As important as the one above", help: COMPARISONS_HELP.sameImportance, fixedWidth: "11rem",
      render: (c: Criterion) => {
        const index = order.findIndex(({ id }) => id === c.id);
        return index > 0 && (
          <InlineCheckbox
            ariaLabel={`${c.label} is as important as ${shown[index - 1].label}`} checked={order[index].isTied}
            onChange={(isTied) => setOrder(order.map((placedOne) => (placedOne.id === c.id ? { ...placedOne, isTied } : placedOne)))}
          />
        );
      },
    }] : []),
    { key: "share", label: "Share", sortable: true, fixedWidth: "6rem", render: (c) => (shares[c.id] === undefined ? "—" : `${amount(shares[c.id], 1)}%`) },
    {
      key: "reason", label: "Reason", sortable: true,
      render: (c) => (
        <>
          {c.importance_rationale ? <MarkdownSummary text={c.importance_rationale} math lines={2} /> : "—"}
          {c.is_proposed && <span className="text-muted">Proposed by AI</span>}
        </>
      ),
    },
  ];
  const table = (
    // filter-not-needed: the criteria are weighed against each other, which a search would hide
    <DirectoryTable
      ariaLabel="Weights" sort={isRanked ? null : sort} onSort={isRanked ? undefined : (key) => setSort(cycleSort(sort, key))}
      rows={sortRows(shown, isRanked ? null : sort, {
        criterion: (c) => c.label, weight: (c) => Number(typed(c.id)), share: (c) => shares[c.id] ?? null, reason: (c) => c.importance_rationale,
      })} rowKey={(c) => c.id} columns={columns} rowExtras={(c) => ({ className: edits.edits[c.id] ? "comparison-weights__changed" : undefined })}
      emptyState={<p className="text-muted">No weighted criterion yet. Add one on the Matrix tab.</p>}
    />
  );
  const trial = grid && !grid.scores_withheld ? trialRows(grid, criteria, weights) : null;

  return (
    <>
      <DetailCard
        heading="Weights" help={`${COMPARISONS_HELP.weights}${isRanked ? `\n${COMPARISONS_HELP.orderOfImportance}` : ""}`}
        action={(
          <div className="row">
            <span className="text-muted">{WEIGHTING_METHOD_LABEL[method]}</span>
            {editable && <ScoringSettingsButton projectId={projectId} comparison={comparison} onChanged={onChanged} />}
            {editable && method !== "pairwise" && (
              <>
                <ToggleButton label="Discard changes" disabled={edits.count === 0} onClick={edits.discard}><Undo2 /></ToggleButton>
                <button type="button" className="btn btn-sm btn-primary" disabled={edits.count === 0 || blocked || edits.saving} onClick={() => void edits.save()}>
                  {edits.count === 0 ? "Save" : `Save ${edits.count} ${edits.count === 1 ? "change" : "changes"}`}
                </button>
              </>
            )}
            {method === "pairwise" && weighted.length > 1 && (
              <button type="button" className={editable ? "btn btn-sm btn-primary" : "btn btn-sm"} onClick={() => setJudging(true)}>
                {editable ? "Compare in pairs…" : "Show comparisons"}
              </button>
            )}
          </div>
        )}
      >
        {problem && weighted.length > 0 && <Notice tone="warning">{problem}</Notice>}
        {!editable || method === "pairwise" ? <CriteriaTable criteria={shown} onOpen={setOpened} />
          : isRanked ? (
            <RowReorder
              rows={flatRows(shown.map((c) => c.id))} nest={false} enabled noun="criterion" labelOf={(id) => byId.get(id)?.label ?? ""}
              onMove={({ id, position }) => setOrder(moved(order, id, position))}
            >
              {table}
            </RowReorder>
          ) : table}
      </DetailCard>
      {others.length > 0 && (
        <DetailCard heading="Criteria without a weight" help={COMPARISONS_HELP.withoutWeight}>
          <CriteriaTable criteria={others} onOpen={setOpened} />
        </DetailCard>
      )}
      {grid && grid.option_ids.length > 0 && weighted.length > 0 && !grid.scores_withheld && (
        <DetailCard heading={edits.count > 0 ? "Trial result (not saved)" : "Result"} help={COMPARISONS_HELP.result}>
          {trial
            ? <ResultTable label="Result with these weights" rows={trial.rows} extremes={trial.extremes} scale={{ min: grid.scale_min, max: grid.scale_max }} />
            : <p className="text-muted">These weights give no result.</p>}
        </DetailCard>
      )}
      {opened && (
        <CriterionEditor
          projectId={projectId} comparison={comparison} criterion={criteria.items.find((c) => c.id === opened.id) ?? opened} editable={editable} onChanged={onChanged} onClose={() => setOpened(null)}
        />
      )}
      {judging && (
        <JudgementsDialog
          title="Compare the criteria in pairs" question="Which criterion matters more?" editable={editable} error={write.error}
          items={weighted.map((c) => ({ key: c.id, label: c.label }))} read={() => getWeightJudgements(projectId, comparison.id)}
          onClose={() => { setJudging(false); write.clear(); }}
          onSave={async (change) => {
            if (await write.submit(() => saveWeightJudgements(projectId, comparison.id, change), "Comparisons saved.")) setJudging(false);
          }}
        />
      )}
    </>
  );
}
