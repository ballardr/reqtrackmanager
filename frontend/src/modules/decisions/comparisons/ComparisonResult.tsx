/**
 * Module: modules/decisions/comparisons/ComparisonResult
 *
 * The result of a comparison as read-only cards: each option with its rank and total, and each criterion with its share of the
 * weight. The comparison's page and the page of an earlier version draw it from the same shapes, so they read alike.
 *
 * Design decisions:
 * - What keeps an option without a rank is said in words in the rank's place, never by colour or an empty cell.
 * - Anything that makes the result incomplete or provisional stands above it, because a total alone reads as final.
 *
 * External dependencies: `DetailCard`, `Notice`, `CellText`, `MarkdownSummary`.
 */
import { Badge } from "../../../components/Badge";
import { CellText } from "../../../components/CellText";
import { DetailCard } from "../../../components/DetailCard";
import { MarkdownSummary } from "../../../components/MarkdownSummary";
import { Notice } from "../../../components/Notice";
import { COMPARISONS_HELP } from "./help";
import { amount, CRITERION_KIND_LABEL, OPTION_STATE_LABEL } from "./types";
import type { Criteria, Ranking } from "./types";

/**
 * @param ranking The result: every option, the ranked ones first.
 * @param criteria The criteria in order.
 * @param scale The lowest and highest score, shown with the totals.
 */
export function ComparisonResult({ ranking, criteria, scale }: {
  ranking: Ranking; criteria: Criteria; scale: { min: number; max: number };
}) {
  return (
    <>
      <DetailCard heading="Result" help={COMPARISONS_HELP.result}>
        {ranking.scores_withheld && <Notice>The evaluators' scores are sealed. The result is shown once a moderator opens them.</Notice>}
        {!ranking.scores_withheld && ranking.weight_problem && <Notice tone="warning">{ranking.weight_problem}</Notice>}
        {ranking.is_provisional && <Notice tone="warning">The result is provisional: some of its values have not been confirmed or agreed.</Notice>}
        {!ranking.scores_withheld && ranking.options.length === 0 && <p className="text-muted">This comparison has no options yet.</p>}
        {ranking.options.length > 0 && (
          <table className="table" aria-label="Options by rank">
            <thead>
              <tr><th>Rank</th><th>Option</th><th>Total (from {scale.min} to {scale.max})</th></tr>
            </thead>
            <tbody>
              {ranking.options.map((option) => (
                <tr key={option.option_id}>
                  <td>{option.rank ?? OPTION_STATE_LABEL[option.state]}</td>
                  <td>
                    <CellText lines={3}>{option.label}</CellText>
                    {option.is_recommended && <Badge tone="accent">Recommended</Badge>}
                  </td>
                  <td>{amount(option.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </DetailCard>
      <DetailCard heading="Evaluation criteria" help={COMPARISONS_HELP.criteria}>
        {criteria.items.length === 0 ? <p className="text-muted">This comparison has no evaluation criteria yet.</p> : (
          <table className="table" aria-label="Evaluation criteria">
            <thead>
              <tr><th>Criterion</th><th>Kind</th><th>Share of the weight</th></tr>
            </thead>
            <tbody>
              {criteria.items.map((criterion) => (
                <tr key={criterion.id}>
                  <td>
                    <CellText lines={3}>{criterion.label}</CellText>
                    {criterion.description && <MarkdownSummary text={criterion.description} math lines={2} className="text-muted" />}
                  </td>
                  <td>{CRITERION_KIND_LABEL[criterion.kind]}</td>
                  <td>{criterion.share === null ? "—" : `${amount(criterion.share, 1)}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </DetailCard>
    </>
  );
}
