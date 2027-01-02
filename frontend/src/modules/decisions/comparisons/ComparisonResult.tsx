/**
 * Module: modules/decisions/comparisons/ComparisonResult
 *
 * The result of a comparison as read-only cards: each option with its rank, its total and what keeps it from a rank, and how far
 * the weights can move before the result changes. The comparison's page and the page of an earlier version draw it from the same
 * shapes, so they read alike.
 *
 * Design decisions:
 * - What keeps an option without a rank is said in words, never by colour or an empty cell.
 * - Anything that makes the result incomplete or provisional stands above it, because a total alone reads as final.
 *
 * External dependencies: `DetailCard`, `Notice`, `ResultTable`, `SensitivityTable`.
 */
import type { ReactNode } from "react";

import { DetailCard } from "../../../components/DetailCard";
import { HeadedSection } from "../../../components/HeadedSection";
import { Notice } from "../../../components/Notice";
import { COMPARISONS_HELP } from "./help";
import { ResultTable } from "./ResultTable";
import { SensitivityTable } from "./SensitivityTable";
import type { Criteria, Ranking } from "./types";

/**
 * @param ranking The result: every option, the ranked ones first.
 * @param criteria The criteria in order.
 * @param scale The lowest and highest score, shown with the totals.
 * @param notices What the person should know about the result and can act on, above the table.
 * @param action A control of the result's heading.
 */
export function ComparisonResult({ ranking, criteria, scale, notices, action }: {
  ranking: Ranking; criteria: Criteria; scale: { min: number; max: number }; notices?: ReactNode; action?: ReactNode;
}) {
  const criteriaById = new Map(criteria.items.map((c) => [c.id, c.label]));
  const optionsById = new Map(ranking.options.map((o) => [o.option_id, o.label]));
  const criterionName = (id: string) => criteriaById.get(id) ?? "a deleted criterion";
  const optionName = (id: string) => optionsById.get(id) ?? "a deleted option";
  const { first_ranked: first, recommended } = ranking;
  const isSame = first !== null && recommended !== null && JSON.stringify(first) === JSON.stringify(recommended);
  const sensitivity = (title: string, rows: Ranking["first_ranked"]) => rows && (
    <SensitivityTable label={title} rows={rows} criterionName={criterionName} optionName={optionName} />
  );
  return (
    <>
      <DetailCard heading="Result" help={COMPARISONS_HELP.result} action={action}>
        {ranking.scores_withheld && <Notice>The evaluators' scores are sealed. The result is shown once a moderator opens them.</Notice>}
        {!ranking.scores_withheld && ranking.weight_problem && <Notice tone="warning">{ranking.weight_problem}</Notice>}
        {ranking.is_provisional && <Notice tone="warning">The result is provisional: some of its values have not been confirmed or agreed.</Notice>}
        {ranking.rescored_after_opening && <Notice>Evaluators changed scores after all of them had been opened, so they are not fully independent.</Notice>}
        {Object.entries(ranking.unconnected_options).map(([criterionId, apart]) => (
          <Notice key={criterionId} tone="warning" title={`Pairwise comparison not complete: ${criterionName(criterionId)}`}>
            Not compared with the others yet: {apart.map(optionName).join(", ")}.
          </Notice>
        ))}
        {notices}
        {!ranking.scores_withheld && (
          <ResultTable
            label="Options by rank" scale={scale}
            extremes={Object.entries(ranking.ruled_out_extremes).map(([id, held]) => ({ criterion: criterionName(id), options: held.map(optionName) }))}
            rows={ranking.options.map((o) => ({
              id: o.option_id, label: o.label, isRecommended: o.is_recommended, state: o.state, rank: o.rank, total: o.total,
              missing: o.missing_criterion_ids.map(criterionName), failed: o.failed_criterion_ids.map(criterionName),
            }))}
          />
        )}
      </DetailCard>
      {(first !== null || recommended !== null) && (
        <DetailCard heading="Sensitivity" help={COMPARISONS_HELP.sensitivity}>
          {first === null || recommended === null || isSame
            ? sensitivity(first === null ? "Sensitivity of the recommended options" : "Sensitivity of the first ranked option", first ?? recommended)
            : (
              <>
                <HeadedSection title="First ranked option">{sensitivity("Sensitivity of the first ranked option", first)}</HeadedSection>
                <HeadedSection title="Recommended options">{sensitivity("Sensitivity of the recommended options", recommended)}</HeadedSection>
              </>
            )}
        </DetailCard>
      )}
    </>
  );
}
