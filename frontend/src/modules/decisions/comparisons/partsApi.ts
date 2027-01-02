/**
 * Module: modules/decisions/comparisons/partsApi
 *
 * The calls that read and change the parts of an options comparison: scoring settings, criteria, weights, options, scores,
 * pairwise answers, proposals, evaluators, moderation, and the options and answers of a version.
 *
 * Design decisions:
 * - A change of settings, order or weights quotes the `row_version` the person was looking at, because it replaces a whole; a
 *   change of one option, criterion or cell does not.
 * - Pairwise answers and proposals have one pair of calls for the agreed values and one for an evaluator's own, chosen by
 *   `evaluatorId`, so one screen edits either.
 */
import { api } from "../../../api/client";
import type { FileAsset } from "../../../api/types";
import { comparisonUrl } from "./api";
import type {
  CriterionValues, EnforcedApplied, EvaluatorAddValues, EvaluatorScoresPage, Evaluators, ExistingAnswers, Judgements, JudgementsChange, ModerationPage,
  ModerationShow, OptionsAdded, OptionsPage, OptionValues, PartsChanged, ProposalsPage, ProposalsResolved, RecordRefIn, ScoreEntry, ScoreGrid,
  ScoringValues, VersionOptionsPage, WeightEntry,
} from "./partTypes";

/** The most cells one request may write. */
const MAX_CELLS = 1000;

// --- settings, criteria and weights -----------------------------------------------------------------------------------

export function updateScoring(projectId: string, comparisonId: string, rowVersion: number, values: ScoringValues) {
  return api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/scoring`, { row_version: rowVersion, ...values });
}

export function addCriterion(projectId: string, comparisonId: string, values: CriterionValues) {
  return api.post<PartsChanged & { criterion_id: string }>(`${comparisonUrl(projectId, comparisonId)}/criteria`, values);
}

export function updateCriterion(projectId: string, comparisonId: string, criterionId: string, values: CriterionValues) {
  return api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/criteria/${criterionId}`, values);
}

export function removeCriterion(projectId: string, comparisonId: string, criterionId: string) {
  return api.delete<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/criteria/${criterionId}`);
}

/** Adds the criteria the comparison's type enforces and sets those that differ. Refused while values would be deleted or their scale changes, until `answers` say what to do. */
export function applyEnforcedCriteria(projectId: string, comparisonId: string, rowVersion: number, answers: ExistingAnswers) {
  return api.post<EnforcedApplied>(
    `${comparisonUrl(projectId, comparisonId)}/apply-enforced-criteria`, { row_version: rowVersion, ...answers },
  );
}

export function orderCriteria(projectId: string, comparisonId: string, rowVersion: number, ids: string[]) {
  return api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/criteria/order`, { row_version: rowVersion, ids });
}

export function updateWeights(projectId: string, comparisonId: string, rowVersion: number, weights: WeightEntry[]) {
  return api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/weights`, { row_version: rowVersion, weights });
}

export function getWeightJudgements(projectId: string, comparisonId: string) {
  return api.get<Judgements>(`${comparisonUrl(projectId, comparisonId)}/weight-judgements`);
}

export function saveWeightJudgements(projectId: string, comparisonId: string, change: JudgementsChange) {
  return api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/weight-judgements`, change);
}

// --- options ----------------------------------------------------------------------------------------------------------

export function listOptions(projectId: string, comparisonId: string, offset: number, limit: number) {
  return api.get<OptionsPage>(`${comparisonUrl(projectId, comparisonId)}/options?limit=${limit}&offset=${offset}`);
}

export function addOption(projectId: string, comparisonId: string, values: OptionValues) {
  return api.post<PartsChanged & { option_id: string }>(`${comparisonUrl(projectId, comparisonId)}/options`, values);
}

/** Adds one option for each record; a record that is an option already is left out. */
export function addOptionsFromRecords(projectId: string, comparisonId: string, records: RecordRefIn[]) {
  return api.post<OptionsAdded>(`${comparisonUrl(projectId, comparisonId)}/options/from-records`, { records });
}

export function updateOption(projectId: string, comparisonId: string, optionId: string, values: Partial<OptionValues>) {
  return api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/options/${optionId}`, values);
}

export function removeOption(projectId: string, comparisonId: string, optionId: string) {
  return api.delete<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/options/${optionId}`);
}

export function orderOptions(projectId: string, comparisonId: string, rowVersion: number, ids: string[]) {
  return api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/options/order`, { row_version: rowVersion, ids });
}

export function listOptionFiles(projectId: string, comparisonId: string, optionId: string) {
  return api.get<FileAsset[]>(`${comparisonUrl(projectId, comparisonId)}/options/${optionId}/files`);
}

export function uploadOptionFile(projectId: string, comparisonId: string, optionId: string, file: File) {
  return api.postFile<FileAsset>(`${comparisonUrl(projectId, comparisonId)}/options/${optionId}/files`, file);
}

export function removeOptionFile(projectId: string, comparisonId: string, optionId: string, fileId: string) {
  return api.delete<void>(`${comparisonUrl(projectId, comparisonId)}/options/${optionId}/files/${fileId}`);
}

/** Replaces the recommended options; the reason is needed when they are not the highest ranked. */
export function recommendOptions(projectId: string, comparisonId: string, rowVersion: number, optionIds: string[], reason: string | null) {
  return api.put<PartsChanged>(
    `${comparisonUrl(projectId, comparisonId)}/recommended-options`, { row_version: rowVersion, option_ids: optionIds, reason },
  );
}

// --- scores -----------------------------------------------------------------------------------------------------------

/** Every score, for calculating the result in the browser. */
export function getScores(projectId: string, comparisonId: string) {
  return api.get<ScoreGrid>(`${comparisonUrl(projectId, comparisonId)}/scores`);
}

/** Runs `write` for the cells in requests of a size the server accepts, and answers with the last version and every notice. */
async function inParts(scores: ScoreEntry[], write: (part: ScoreEntry[]) => Promise<PartsChanged>): Promise<PartsChanged> {
  let last: PartsChanged = { row_version: 0, notices: [] };
  const notices: string[] = [];
  for (let start = 0; start < scores.length; start += MAX_CELLS) {
    last = await write(scores.slice(start, start + MAX_CELLS));
    notices.push(...last.notices);
  }
  return { row_version: last.row_version, notices: [...new Set(notices)] };
}

export function saveScores(projectId: string, comparisonId: string, scores: ScoreEntry[]) {
  return inParts(scores, (part) => api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/scores`, { scores: part }));
}

/** Confirms that scores marked for reassessment still stand: those named, or every one. */
export function confirmScores(projectId: string, comparisonId: string, cells: { option_id: string; criterion_id: string }[] | null) {
  return api.post<PartsChanged & { confirmed: number }>(`${comparisonUrl(projectId, comparisonId)}/scores/confirm`, { cells });
}

// --- pairwise answers about options -----------------------------------------------------------------------------------

export function getOptionJudgements(projectId: string, comparisonId: string, criterionId: string, evaluatorId?: string) {
  return evaluatorId
    ? api.get<Judgements>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/criteria/${criterionId}/judgements`)
    : api.get<Judgements>(`${comparisonUrl(projectId, comparisonId)}/criteria/${criterionId}/judgements`);
}

export function saveOptionJudgements(
  projectId: string, comparisonId: string, criterionId: string, change: JudgementsChange, evaluatorId?: string,
) {
  return evaluatorId
    ? api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/criteria/${criterionId}/judgements`, change)
    : api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/criteria/${criterionId}/judgements`, change);
}

// --- proposals --------------------------------------------------------------------------------------------------------

export function listProposals(projectId: string, comparisonId: string, limit: number, evaluatorId?: string) {
  return evaluatorId
    ? api.get<ProposalsPage>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/proposals?limit=${limit}`)
    : api.get<ProposalsPage>(`${comparisonUrl(projectId, comparisonId)}/proposals?limit=${limit}`);
}

/** Confirms proposals as the person's own judgement: those named, or every one as it was at `recordedUntil`. */
export function confirmProposals(projectId: string, comparisonId: string, recordedUntil: string, ids: string[] | null, evaluatorId?: string) {
  const body = { recorded_until: recordedUntil, ids };
  return evaluatorId
    ? api.post<ProposalsResolved>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/proposals/confirm`, body)
    : api.post<ProposalsResolved>(`${comparisonUrl(projectId, comparisonId)}/proposals/confirm`, body);
}

/** Deletes proposed scores and answers; the importance of a criterion is kept. */
export function discardProposals(projectId: string, comparisonId: string, recordedUntil: string, ids: string[] | null, evaluatorId?: string) {
  const body = { recorded_until: recordedUntil, ids };
  return evaluatorId
    ? api.post<ProposalsResolved>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/proposals/discard`, body)
    : api.post<ProposalsResolved>(`${comparisonUrl(projectId, comparisonId)}/proposals/discard`, body);
}

// --- evaluators and moderation ----------------------------------------------------------------------------------------

export function getEvaluators(projectId: string, comparisonId: string) {
  return api.get<Evaluators>(`${comparisonUrl(projectId, comparisonId)}/evaluators`);
}

export function addEvaluators(projectId: string, comparisonId: string, values: EvaluatorAddValues) {
  return api.post<PartsChanged & { evaluator_ids: string[] }>(`${comparisonUrl(projectId, comparisonId)}/evaluators`, values);
}

/** Replaces the criteria an evaluator scores; none means every criterion. */
export function assignEvaluator(projectId: string, comparisonId: string, evaluatorId: string, criterionIds: string[]) {
  return api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}`, { criterion_ids: criterionIds });
}

export function removeEvaluator(projectId: string, comparisonId: string, evaluatorId: string) {
  return api.delete<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}`);
}

export function withdrawEvaluator(projectId: string, comparisonId: string, evaluatorId: string, reason: string) {
  return api.post<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/withdraw`, { reason });
}

export function reinstateEvaluator(projectId: string, comparisonId: string, evaluatorId: string) {
  return api.post<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/reinstate`, {});
}

export function getEvaluatorScores(projectId: string, comparisonId: string, evaluatorId: string, offset: number, limit: number) {
  return api.get<EvaluatorScoresPage>(
    `${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/scores?limit=${limit}&offset=${offset}`,
  );
}

export function saveEvaluatorScores(projectId: string, comparisonId: string, evaluatorId: string, scores: ScoreEntry[]) {
  return inParts(scores, (part) => (
    api.put<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/scores`, { scores: part })
  ));
}

export function submitEvaluatorScores(projectId: string, comparisonId: string, evaluatorId: string) {
  return api.post<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/submit`, {});
}

export function withdrawSubmission(projectId: string, comparisonId: string, evaluatorId: string) {
  return api.post<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/evaluators/${evaluatorId}/withdraw-submission`, {});
}

/** Opens the evaluators' scores; the reason is needed while an evaluator has not submitted. */
export function openScoring(projectId: string, comparisonId: string, rowVersion: number, reason: string | null) {
  return api.post<PartsChanged>(`${comparisonUrl(projectId, comparisonId)}/scoring/open`, { row_version: rowVersion, reason });
}

/** Seals the scores again, for the evaluators named or for all of them. */
export function reopenScoring(projectId: string, comparisonId: string, rowVersion: number, reason: string, evaluatorIds: string[] | null) {
  return api.post<PartsChanged>(
    `${comparisonUrl(projectId, comparisonId)}/scoring/reopen`, { row_version: rowVersion, reason, evaluator_ids: evaluatorIds },
  );
}

export function getModeration(projectId: string, comparisonId: string, show: ModerationShow, offset: number, limit: number) {
  return api.get<ModerationPage>(`${comparisonUrl(projectId, comparisonId)}/moderation?show=${show}&limit=${limit}&offset=${offset}`);
}

// --- versions ---------------------------------------------------------------------------------------------------------

export function listVersionOptions(projectId: string, comparisonId: string, versionNumber: number, offset: number, limit: number) {
  return api.get<VersionOptionsPage>(
    `${comparisonUrl(projectId, comparisonId)}/versions/${versionNumber}/options?limit=${limit}&offset=${offset}`,
  );
}

/** One set of a version's pairwise answers: about the weights, or about the options under a criterion. */
export function getVersionJudgements(
  projectId: string, comparisonId: string, versionNumber: number, criterionId: string | null,
) {
  const query = criterionId ? `?criterion_id=${criterionId}` : "";
  return api.get<Judgements>(`${comparisonUrl(projectId, comparisonId)}/versions/${versionNumber}/judgements${query}`);
}
