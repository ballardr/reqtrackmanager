/**
 * Module: modules/decisions/comparisons/ComparisonResultTab
 *
 * The Result tab of a comparison: the ranking and its certainty, with what a person can do about each thing that weakens it.
 *
 * Responsibilities: say when weights changed after scoring started and by whom; offer to confirm values whose records changed, to
 * review values an AI client proposed, and to recommend options.
 *
 * External dependencies: `ComparisonResult`, `ProposalsDialog`, `RecommendOptionsDialog`, `partsApi`.
 */
import { useState } from "react";

import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { Notice } from "../../../components/Notice";
import { ComparisonResult } from "./ComparisonResult";
import { confirmScores, recommendOptions } from "./partsApi";
import { ProposalsDialog } from "./ProposalsDialog";
import { RecommendOptionsDialog } from "./RecommendOptionsDialog";
import type { Comparison, Criteria, Ranking } from "./types";
import { usePartsWrite } from "./usePartsWrite";

/**
 * @param projectId The comparison's project.
 * @param comparison / criteria / ranking What is shown.
 * @param editable Whether the person may change the comparison as it is.
 * @param updating Whether a later result is being read. Nothing is recommended from the one shown until then.
 * @param mayConfirm Whether the person may confirm values and settle proposals.
 * @param onChanged Called after a change.
 */
export function ComparisonResultTab({ projectId, comparison, criteria, ranking, editable, updating = false, mayConfirm, onChanged }: {
  projectId: string;
  comparison: Comparison;
  criteria: Criteria;
  ranking: Ranking;
  editable: boolean;
  updating?: boolean;
  mayConfirm: boolean;
  onChanged: () => void;
}) {
  const write = usePartsWrite(onChanged);
  const [dialog, setDialog] = useState<"recommend" | "proposals" | "confirm" | null>(null);
  const close = () => { setDialog(null); write.clear(); };
  const { needs_reassessment: marked, proposed_values: proposed, unagreed_cells: unagreed } = ranking;
  const notices = (
    <>
      {ranking.weights_changed_at && (
        <Notice title="Weights changed after scoring started">
          Last changed on {new Date(ranking.weights_changed_at).toLocaleString()}
          {ranking.weights_changed_by_name && <> by {ranking.weights_changed_by_name}</>}.
        </Notice>
      )}
      {marked > 0 && (
        <Notice
          tone="warning" title="Values to be confirmed"
          action={mayConfirm && <button type="button" className="btn" onClick={() => setDialog("confirm")}>Confirm all</button>}
        >
          {marked === 1 ? "One value rests" : `${marked} values rest`} on a record that changed since.
        </Notice>
      )}
      {proposed > 0 && (
        <Notice
          tone="warning" title="Values proposed by AI"
          action={<button type="button" className="btn" onClick={() => setDialog("proposals")}>{mayConfirm && !comparison.is_locked ? "Review" : "Show"}</button>}
        >
          {proposed === 1 ? "One value was" : `${proposed} values were`} proposed and not confirmed by a person.
        </Notice>
      )}
      {unagreed > 0 && !ranking.scores_withheld && (
        <Notice tone="warning" title="Scores not agreed">
          {unagreed === 1 ? "One score is" : `${unagreed} scores are`} not agreed. The mean of the evaluators counts until then.
        </Notice>
      )}
    </>
  );
  return (
    <>
      <ComparisonResult
        ranking={ranking} criteria={criteria} scale={{ min: comparison.scale_min, max: comparison.scale_max }} notices={notices}
        action={editable && !ranking.scores_withheld && ranking.options.length > 0 && (
          <button type="button" className="btn btn-sm" disabled={updating} onClick={() => setDialog("recommend")}>Recommend options…</button>
        )}
      />
      {dialog === "recommend" && (
        <RecommendOptionsDialog
          options={ranking.options} reason={comparison.recommendation_reason} error={write.error} onClose={close}
          onSave={async (ids, reason) => {
            if (await write.submit(() => recommendOptions(projectId, comparison.id, comparison.row_version, ids, reason), "Recommended options updated.")) close();
          }}
        />
      )}
      {dialog === "proposals" && (
        <ProposalsDialog
          projectId={projectId} comparisonId={comparison.id} editable={mayConfirm && !comparison.is_locked} onChanged={onChanged} onClose={close}
        />
      )}
      {dialog === "confirm" && (
        <ConfirmDialog
          title="Confirm every marked value?" confirmLabel="Confirm all" confirmTone="primary" onCancel={close}
          message="This states that each value still stands although a record it rests on changed."
          onConfirm={() => { close(); void write.run(() => confirmScores(projectId, comparison.id, null), "Values confirmed."); }}
        />
      )}
    </>
  );
}
