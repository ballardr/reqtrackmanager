/**
 * Module: modules/decisions/comparisons/ComparisonVersionsCard
 *
 * The conclusions of a comparison, the latest first, each opening its own page. Nothing is drawn before the first conclusion.
 *
 * Design decisions: a version is a page and not a panel, because it is as large as the comparison and is what a reader cites.
 *
 * External dependencies: `DetailCard`, `LoadMoreButton`.
 */
import { useState } from "react";
import { Link } from "react-router-dom";

import { Badge } from "../../../components/Badge";
import { CellText } from "../../../components/CellText";
import { DetailCard } from "../../../components/DetailCard";
import { withDetailRank } from "../../../components/detailCardOrder";
import { LoadMoreButton } from "../../../components/LoadMoreButton";
import { toErrorMessage, useToast } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { useRecordCode } from "../../../hooks/useRecordCode";
import { listVersions } from "./api";
import { COMPARISONS_HELP } from "./help";
import { shownNames } from "./useShownNames";
import { versionStatus } from "./versionText";
import type { ComparisonVersionsPage } from "./types";

const PAGE_SIZE = 20;

/**
 * @param projectId The comparison's project.
 * @param comparisonId The comparison.
 * @param reloadKey Changes when a move may have added or ended a version (the comparison's `row_version`).
 */
export function ComparisonVersionsCard({ projectId, comparisonId, reloadKey }: { projectId: string; comparisonId: string; reloadKey: number }) {
  const { showToast } = useToast();
  const { code } = useRecordCode();
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [page, setPage] = useState<ComparisonVersionsPage | null>(null);

  useLoadOnChange(async () => {
    try {
      setPage(await listVersions(projectId, comparisonId, limit));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load the versions of this comparison."), "error");
    }
  }, [projectId, comparisonId, reloadKey, limit]);

  if (!page || page.items.length === 0) return null;
  return (
    <DetailCard heading="Versions" help={COMPARISONS_HELP.versions} rank="supporting">
      <table className="table" aria-label="Versions">
        <thead>
          <tr><th>Version</th><th>Status</th><th>Recommended</th><th>Concluded</th></tr>
        </thead>
        <tbody>
          {page.items.map((version) => (
            <tr key={version.version_number}>
              <td>
                <Link to={`/projects/${projectId}/modules/decisions/comparisons/${comparisonId}/versions/${version.version_number}`}>
                  Version {version.version_number}
                </Link>
              </td>
              <td><Badge tone={version.is_current ? "accent" : "muted"}>{versionStatus(version)}</Badge></td>
              <td><CellText lines={2}>{shownNames(version.record_codes, (bare) => code(bare)).showAll(version.recommended_options).map((o) => o.label).join(", ") || "None"}</CellText></td>
              <td>
                {new Date(version.concluded_at).toLocaleString()}
                {version.concluded_by_name && <CellText lines={2} className="text-muted">{version.concluded_by_name}</CellText>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <LoadMoreButton loaded={page.items.length} total={page.total_count} onClick={() => setLimit((now) => Math.min(now + PAGE_SIZE, 200))} />
    </DetailCard>
  );
}
withDetailRank(ComparisonVersionsCard, "supporting");
