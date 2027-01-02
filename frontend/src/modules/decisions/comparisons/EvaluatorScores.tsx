/**
 * Module: modules/decisions/comparisons/EvaluatorScores
 *
 * One evaluator's own scores: the matrix of the criteria assigned to them, with the submission that locks it.
 *
 * Responsibilities: score in the cells or a cell's dialog, compare options in pairs, review what an AI client proposed for this
 * evaluator, submit, and withdraw the submission while the scores are sealed.
 *
 * Design decisions:
 * - No total or rank is shown: an evaluator scores each criterion on its own, and a running result would steer the scores.
 * - Every page of the evaluator's scores is read before the matrix is drawn, because a save checks all stored values.
 *
 * External dependencies: `AssessmentMatrix`, `useScoreEdits`, `partsApi`.
 */
import { Undo2 } from "lucide-react";
import { useMemo, useState } from "react";

import { DetailCard } from "../../../components/DetailCard";
import { LoadFailed } from "../../../components/LoadFailed";
import { Notice } from "../../../components/Notice";
import { Spinner } from "../../../components/Spinner";
import { ToggleButton } from "../../../components/ToggleButton";
import { toErrorMessage } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { AssessmentMatrix } from "./AssessmentMatrix";
import { CellDialog } from "./CellDialog";
import { cellView, criterionLine, emptyCell, optionQuestion } from "./cellView";
import { scaleOf } from "./criterionSettings";
import { COMPARISONS_HELP } from "./help";
import { JudgementsDialog } from "./JudgementsDialog";
import { cellKey, cellText, isBadEdit, scoreEntries, type RuleOf } from "./matrixModel";
import type { Evaluator, EvaluatorScoresPage } from "./partTypes";
import {
  getEvaluatorScores, getOptionJudgements, saveEvaluatorScores, saveOptionJudgements, submitEvaluatorScores, withdrawSubmission,
} from "./partsApi";
import { ProposalsDialog } from "./ProposalsDialog";
import { TurnMatrixButton } from "./TurnMatrixButton";
import type { Comparison, Criteria, Criterion } from "./types";
import { useMatrixOrientation } from "./useMatrixOrientation";
import { usePartsWrite } from "./usePartsWrite";
import { useScoreEdits } from "./useScoreEdits";
import { useShownNames } from "./useShownNames";

/** The most options one request reads. */
const PAGE = 200;

/** Every option as the evaluator scored it. */
async function readAll(projectId: string, comparisonId: string, evaluatorId: string): Promise<EvaluatorScoresPage> {
  const first = await getEvaluatorScores(projectId, comparisonId, evaluatorId, 0, PAGE);
  const items = [...first.items];
  while (items.length < first.total_count) {
    const { items: more } = await getEvaluatorScores(projectId, comparisonId, evaluatorId, items.length, PAGE);
    if (more.length === 0) break;
    items.push(...more);
  }
  return { ...first, items };
}

const storedValues = (page: EvaluatorScoresPage) => new Map(page.items.flatMap((option) => (
  option.cells.map((cell) => [cellKey(option.option_id, cell.criterion_id), cellText(cell)] as const)
)));

/**
 * @param projectId The comparison's project.
 * @param comparison / criteria The comparison.
 * @param evaluator The evaluator, whose scores the reader may enter.
 * @param onChanged Called after a change, to read the evaluators again.
 */
export function EvaluatorScores({ projectId, comparison, criteria, evaluator, onChanged }: {
  projectId: string;
  comparison: Comparison;
  criteria: Criteria;
  evaluator: Evaluator;
  onChanged: () => void;
}) {
  const comparisonId = comparison.id;
  const scale = { min: comparison.scale_min, max: comparison.scale_max };
  const names = useShownNames();
  const [read, setPage] = useState<EvaluatorScoresPage | null>(null);
  const page = useMemo(() => read && { ...read, items: names.showAll(read.items) }, [read, names]);
  const [failure, setFailure] = useState<string | null>(null);
  const [cellOpen, setCellOpen] = useState<{ optionId: string; criterionId: string } | null>(null);
  const [pairs, setPairs] = useState<Criterion | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const [turned, turn] = useMatrixOrientation(page?.items.length ?? 0);

  const load = async () => {
    try {
      setPage(await readAll(projectId, comparisonId, evaluator.id));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load your scores."));
    }
  };
  useLoadOnChange(load, [projectId, comparisonId, evaluator.id, comparison.row_version, evaluator.submitted_at, evaluator.criterion_ids]);
  const changed = () => { void load(); onChanged(); };
  const write = usePartsWrite(changed);

  const assigned = new Set(evaluator.criterion_ids);
  const shownCriteria = criteria.items.filter((c) => assigned.has(c.id));
  const criterionOf = new Map(shownCriteria.map((c) => [c.id, c]));
  const stored = useMemo(() => (page ? storedValues(page) : null), [page]);
  const editable = page?.is_editable ?? false;
  const ruleOf: RuleOf = (id) => {
    const criterion = criterionOf.get(id);
    return criterion && { type: criterion.criterion_type, scale: scaleOf(criterion, scale) };
  };
  const isBad = (key: string, value: string) => isBadEdit(key, value, ruleOf);
  const edits = useScoreEdits({
    draftKey: editable ? `evaluator-scores-${evaluator.id}` : null, stored,
    blocked: (held) => Object.entries(held).some(([key, edit]) => isBad(key, edit.value)),
    read: async () => storedValues(await readAll(projectId, comparisonId, evaluator.id)),
    write: (held) => saveEvaluatorScores(projectId, comparisonId, evaluator.id, scoreEntries(held, ruleOf)),
    onSaved: changed,
  });

  const title = `Scores of ${evaluator.evaluator.label}`;
  if (failure) return <DetailCard heading={title}><LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} /></DetailCard>;
  if (!page) return <DetailCard heading={title}><Spinner /></DetailCard>;

  const missing = Object.values(evaluator.missing ?? {}).reduce((total, count) => total + count, 0);
  const options = new Map(page.items.map((option) => [option.option_id, option]));
  const cellOf = (optionId: string, criterionId: string) => options.get(optionId)?.cells.find((c) => c.criterion_id === criterionId);
  const proposed = page.items.some((option) => option.cells.some((c) => c.is_proposed));
  const close = () => { setCellOpen(null); setPairs(null); setReviewing(false); write.clear(); };
  const opened = cellOpen && criterionOf.get(cellOpen.criterionId);
  const unready = edits.count > 0 ? "Save or discard your changes first." : missing > 0 ? `${missing} ${missing === 1 ? "value is" : "values are"} missing.` : null;

  return (
    <DetailCard
      heading={title} help={COMPARISONS_HELP.matrix}
      action={(
        <div className="row">
          <TurnMatrixButton turned={turned} onTurn={turn} />
          {editable && (
            <>
              <ToggleButton label="Discard changes" disabled={edits.count === 0} onClick={edits.discard}><Undo2 /></ToggleButton>
              <ToggleButton
                iconOnly={false} label="Submit scores" help={unready ?? COMPARISONS_HELP.submit} disabled={unready !== null || write.busy}
                onClick={() => void write.run(() => submitEvaluatorScores(projectId, comparisonId, evaluator.id), "Scores submitted.")}
              >
                Submit scores
              </ToggleButton>
              <button
                type="button" className="btn btn-sm btn-primary" onClick={() => void edits.save()}
                disabled={edits.count === 0 || edits.saving || Object.entries(edits.edits).some(([key, edit]) => isBad(key, edit.value))}
              >
                {edits.count === 0 ? "Save" : `Save ${edits.count} ${edits.count === 1 ? "change" : "changes"}`}
              </button>
            </>
          )}
          {!editable && evaluator.submitted_at && !comparison.scoring_opened_at && !comparison.is_locked && (
            <button
              type="button" className="btn btn-sm" disabled={write.busy}
              onClick={() => void write.run(() => withdrawSubmission(projectId, comparisonId, evaluator.id), "Submission withdrawn.")}
            >
              Withdraw submission
            </button>
          )}
        </div>
      )}
    >
      {editable && missing > 0 && <span className="text-muted">{missing} {missing === 1 ? "value" : "values"} missing</span>}
      {evaluator.submitted_at && (
        <Notice>Submitted on {new Date(evaluator.submitted_at).toLocaleString()}{evaluator.submitted_by_name && <> by {evaluator.submitted_by_name}</>}.</Notice>
      )}
      {editable && proposed && (
        <Notice tone="warning" title="Values proposed by AI" action={<button type="button" className="btn" onClick={() => setReviewing(true)}>Review</button>}>
          They do not count until you confirm them.
        </Notice>
      )}
      {shownCriteria.length === 0 || page.items.length === 0 ? (
        <p className="text-muted">{page.items.length === 0 ? "This comparison has no options to score yet." : "No evaluation criterion is assigned to this evaluator."}</p>
      ) : (
        <AssessmentMatrix
          label={title} turned={turned} options={page.items.map((option) => ({ id: option.option_id, name: option.label, line: "" }))}
          criteria={shownCriteria.map((c) => ({
            id: c.id, name: c.label, line: criterionLine(c),
            actions: c.score_method === "pairwise"
              ? [{ label: editable ? "Compare options in pairs…" : "Show comparisons", onSelect: () => setPairs(c) }] : undefined,
          }))}
          cell={(optionId, criterionId) => {
            const key = cellKey(optionId, criterionId);
            const criterion = criterionOf.get(criterionId)!;
            return cellView(criterion, stored?.get(key) ?? "", cellOf(optionId, criterionId), edits.edits[key], editable, scaleOf(criterion, scale));
          }}
          onChange={editable ? (optionId, criterionId, value) => edits.change(cellKey(optionId, criterionId), value) : undefined}
          onOpenCell={(optionId, criterionId) => {
            const criterion = criterionOf.get(criterionId)!;
            if (criterion.score_method === "pairwise") setPairs(criterion);
            else setCellOpen({ optionId, criterionId });
          }}
        />
      )}
      {cellOpen && opened && (
        <CellDialog
          projectId={projectId} comparisonId={comparisonId} option={{ id: cellOpen.optionId, label: options.get(cellOpen.optionId)?.label ?? "" }}
          criterion={opened} cell={cellOf(cellOpen.optionId, cellOpen.criterionId) ?? emptyCell(cellOpen.criterionId)}
          unsaved={edits.edits[cellKey(cellOpen.optionId, cellOpen.criterionId)]?.value} scale={scaleOf(opened, scale)} editable={editable} error={write.error} onClose={close}
          onSave={async (entry) => {
            if (!await write.submit(() => saveEvaluatorScores(projectId, comparisonId, evaluator.id, [entry]), "Score saved.")) return;
            edits.forget(cellKey(entry.option_id, entry.criterion_id));
            close();
          }}
        />
      )}
      {pairs && (
        <JudgementsDialog
          title={`Compare options: ${pairs.label}`} question={optionQuestion(pairs)} editable={editable} own error={write.error} onClose={close}
          items={page.items.map((option) => ({ key: option.option_id, label: option.label }))}
          read={() => getOptionJudgements(projectId, comparisonId, pairs.id, evaluator.id)}
          onSave={async (change) => {
            if (await write.submit(() => saveOptionJudgements(projectId, comparisonId, pairs.id, change, evaluator.id), "Comparisons saved.")) close();
          }}
        />
      )}
      {reviewing && (
        <ProposalsDialog
          projectId={projectId} comparisonId={comparisonId} evaluatorId={evaluator.id} editable={editable} onChanged={changed} onClose={close}
        />
      )}
    </DetailCard>
  );
}
