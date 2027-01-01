/**
 * Module: modules/decisions/comparisons/ComparisonConclusion
 *
 * What a comparison concludes, as one card: the recommended options, the recommendation, the summary, why a lower-ranked option
 * was preferred, and who concluded and approved it. The comparison's page and a version's page share it.
 *
 * External dependencies: `DetailCard`, `RecordDetailParts`.
 */
import { DetailCard } from "../../../components/DetailCard";
import { RecordField, RecordFieldGroup } from "../../../components/RecordDetailParts";
import type { RecommendedOption } from "./types";

/** The fields both a comparison and a version have. */
export interface ConclusionFields {
  recommended_options: RecommendedOption[];
  recommendation: string | null;
  recommendation_reason: string | null;
  summary: string | null;
  concluded_at: string | null;
  concluded_by_name: string | null;
  approved_at: string | null;
  approved_by_name: string | null;
  approval_comment: string | null;
}

/** A moment in the reader's own format, and the person. */
function moment(at: string, by: string | null): string {
  return `${new Date(at).toLocaleString()}${by ? ` by ${by}` : ""}`;
}

/** @param conclusion What is concluded so far; the card is left out while nothing is. */
export function ComparisonConclusion({ conclusion: c }: { conclusion: ConclusionFields }) {
  if (!c.concluded_at && !c.summary && !c.recommendation && c.recommended_options.length === 0) return null;
  return (
    <DetailCard heading="Conclusion">
      {(c.concluded_at || c.recommended_options.length > 0) && (
        <RecordFieldGroup helpNotNeeded label="Recommended options">
          {c.recommended_options.length === 0 ? <span>None</span> : (
            <ul style={{ margin: 0, overflowWrap: "anywhere" }}>{c.recommended_options.map((o) => <li key={o.id}>{o.label}</li>)}</ul>
          )}
        </RecordFieldGroup>
      )}
      {c.recommendation && <RecordField markdown math label="Recommendation" value={c.recommendation} />}
      {c.recommendation_reason && <RecordField markdown math label="Reason for the recommendation" value={c.recommendation_reason} />}
      {c.summary && <RecordField markdown math label="Summary" value={c.summary} />}
      {(c.concluded_at || c.approved_at) && (
        <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
          {c.concluded_at && <RecordField label="Concluded" value={moment(c.concluded_at, c.concluded_by_name)} />}
          {c.approved_at && <RecordField label="Approved" value={moment(c.approved_at, c.approved_by_name)} />}
        </div>
      )}
      {c.approval_comment && <RecordField markdown label="Approval comment" value={c.approval_comment} />}
    </DetailCard>
  );
}
