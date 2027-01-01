/**
 * Module: modules/decisions/comparisons/DecisionComparisonsCard
 *
 * The options comparisons that support a Decision, on the Decision's page: each with its status and what it recommends.
 * Nothing is drawn when none is linked or Options comparisons are off.
 *
 * Design decisions: the Links panel lists the same records as links; this card adds what they recommend, which is what a person
 * who decides reads first.
 *
 * External dependencies: `DetailCard`, `MarkdownSummary`, `ScopedRecordCode`.
 */
import { useState } from "react";
import { Link } from "react-router-dom";

import { rowProjectId } from "../../../api/projectScope";
import { Badge } from "../../../components/Badge";
import { CellText } from "../../../components/CellText";
import { DetailCard } from "../../../components/DetailCard";
import { MarkdownSummary } from "../../../components/MarkdownSummary";
import { RecordCode } from "../../../components/RecordCode";
import { toErrorMessage, useToast } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { useRecordCode } from "../../../hooks/useRecordCode";
import { listSupportingComparisons } from "./api";
import { COMPARISONS_HELP } from "./help";
import { COMPARISON_STATUS_LABEL, COMPARISON_STATUS_TONE } from "./types";
import type { SupportingComparison } from "./types";
import { shownNames } from "./useShownNames";

/**
 * @param projectId The Decision's project.
 * @param decisionId The Decision.
 */
export function DecisionComparisonsCard({ projectId, decisionId }: { projectId: string; decisionId: string }) {
  const { showToast } = useToast();
  const { code } = useRecordCode();
  const [rows, setRows] = useState<SupportingComparison[]>([]);

  useLoadOnChange(async () => {
    try {
      setRows(await listSupportingComparisons(projectId, decisionId));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load the options comparisons of this Decision."), "error");
    }
  }, [projectId, decisionId]);

  if (rows.length === 0) return null;
  return (
    <DetailCard heading="Options comparisons" help={COMPARISONS_HELP.supporting}>
      <table className="table" aria-label="Options comparisons">
        <thead>
          <tr><th>Comparison</th><th>Status</th><th>Recommended</th></tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>
                <Link to={`/projects/${rowProjectId(row, projectId)}/modules/decisions/comparisons/${row.id}`}><CellText lines={3}>{row.title}</CellText></Link>
                <span className="text-muted"><RecordCode code={row.unique_code} ownerProjectCode={row.from_project_code} /></span>
              </td>
              <td><Badge tone={COMPARISON_STATUS_TONE[row.status]}>{COMPARISON_STATUS_LABEL[row.status]}</Badge></td>
              <td>
                <CellText lines={2}>{shownNames(row.record_codes, (bare) => code(bare, row.from_project_code)).showAll(row.recommended_options).map((o) => o.label).join(", ") || "None"}</CellText>
                {row.recommendation && <MarkdownSummary text={row.recommendation} math lines={2} className="text-muted" />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </DetailCard>
  );
}
