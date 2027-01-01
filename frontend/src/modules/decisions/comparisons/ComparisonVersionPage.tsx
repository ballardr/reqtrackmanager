/**
 * Module: modules/decisions/comparisons/ComparisonVersionPage
 *
 * One conclusion of an options comparison as it was recorded
 * (`/projects/:projectId/modules/decisions/comparisons/:comparisonId/versions/:versionNumber`).
 *
 * Responsibilities: show the title, the question, the conclusion, the result, the matrix and the files of that version, say whether it is
 * the present one and, where it is not, who ended it, when and why, and lead back to the comparison.
 *
 * Design decisions:
 * - The page is read-only and has an address of its own, so a report or a message can cite exactly what was approved.
 * - A file that is no longer attached is named without a link, because the version records that it was there.
 *
 * External dependencies: `RecordHeader`, `ComparisonConclusion`, `ComparisonResult`, `ComparisonVersionContent`.
 */
import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";

import { fileUrl } from "../../../api/client";
import { Badge } from "../../../components/Badge";
import { DetailCard } from "../../../components/DetailCard";
import { DetailLayout } from "../../../components/DetailLayout";
import { MarkdownView } from "../../../components/MarkdownView";
import { Notice } from "../../../components/Notice";
import { PrincipalBadge } from "../../../components/PrincipalBadge";
import { RecordFieldGroup } from "../../../components/RecordDetailParts";
import { RecordHeader } from "../../../components/RecordHeader";
import { Spinner } from "../../../components/Spinner";
import { toErrorMessage } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { getComparison, getVersion } from "./api";
import { ComparisonConclusion } from "./ComparisonConclusion";
import { ComparisonResult } from "./ComparisonResult";
import { ComparisonVersionContent } from "./ComparisonVersionContent";
import { ConclusionWarnings } from "./ConcludeComparisonDialog";
import { COMPARISONS_HELP } from "./help";
import { versionStatus } from "./versionText";
import type { ComparisonVersion } from "./types";
import { NO_CODES, RecordCodesContext, useShownNames } from "./useShownNames";

/** The version in the address. */
export function ComparisonVersionPage() {
  const { projectId = "", comparisonId = "", versionNumber = "" } =
    useParams<{ projectId: string; comparisonId: string; versionNumber: string }>();
  const [loaded, setLoaded] = useState<{ code: string; version: ComparisonVersion } | null>(null);
  const names = useShownNames(loaded?.version.record_codes ?? NO_CODES);
  const version = useMemo(() => loaded && {
    ...loaded.version, recommended_options: names.showAll(loaded.version.recommended_options),
    criteria: { ...loaded.version.criteria, items: names.showAll(loaded.version.criteria.items) },
    ranking: { ...loaded.version.ranking, options: names.showAll(loaded.version.ranking.options) },
  }, [loaded, names]);
  const [loadError, setLoadError] = useState<string | null>(null);

  useLoadOnChange(async () => {
    try {
      const [comparison, version] = await Promise.all([
        getComparison(projectId, comparisonId), getVersion(projectId, comparisonId, Number(versionNumber)),
      ]);
      setLoaded({ code: comparison.unique_code, version });
    } catch (err) {
      setLoadError(toErrorMessage(err, "This version could not be found, or you do not have access to it."));
    }
  }, [projectId, comparisonId, versionNumber]);

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (loaded === null || version === null) return <Spinner />;

  return (
    <DetailLayout>
      <RecordHeader
        recordLabel="Comparison version" title={version.title} code={loaded.code} version={version.version_number}
        back={{ to: `/projects/${projectId}/modules/decisions/comparisons/${comparisonId}`, label: "Comparison" }}
        subtitle={version.comparison_type_name ?? "—"}
        badges={<Badge tone={version.is_current ? "accent" : "muted"}>{versionStatus(version)}</Badge>}
      />
      {!version.is_current && (
        <Notice title="Earlier version" label="Earlier version">
          {version.ended_at && (
            <>
              {version.ended_as === "returned" ? "Returned to work" : "Reopened"} on {new Date(version.ended_at).toLocaleString()}
              {version.ended_by_name && <> by {version.ended_by_name}</>}.{" "}
            </>
          )}
          {version.ended_reason}
        </Notice>
      )}
      <ConclusionWarnings warnings={version.warnings} />
      <DetailCard>
        {version.question ? <MarkdownView math text={version.question} /> : <p className="text-muted">No question recorded.</p>}
        <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
          {version.owner && (
            <RecordFieldGroup help={COMPARISONS_HELP.owner} label="Owner"><PrincipalBadge principal={version.owner} /></RecordFieldGroup>
          )}
          {version.moderator && (
            <RecordFieldGroup help={COMPARISONS_HELP.moderator} label="Moderator"><PrincipalBadge principal={version.moderator} /></RecordFieldGroup>
          )}
        </div>
      </DetailCard>
      <ComparisonConclusion conclusion={version} />
      <ComparisonResult ranking={version.ranking} criteria={version.criteria} scale={{ min: version.scale_min, max: version.scale_max }} />
      <RecordCodesContext.Provider value={version.record_codes}>
        <ComparisonVersionContent projectId={projectId} comparisonId={comparisonId} version={version} />
      </RecordCodesContext.Provider>
      {version.files.length > 0 && (
        <DetailCard heading="Attachments" rank="supporting">
          <ul style={{ margin: 0, overflowWrap: "anywhere" }}>
            {version.files.map((file, index) => (
              <li key={`${file.filename}-${index}`}>
                {file.file_id ? <a href={fileUrl(file.file_id)}>{file.filename}</a> : <>{file.filename} (no longer attached)</>}
              </li>
            ))}
          </ul>
        </DetailCard>
      )}
    </DetailLayout>
  );
}
