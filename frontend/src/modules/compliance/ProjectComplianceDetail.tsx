/**
 * Module: modules/compliance/ProjectComplianceDetail
 *
 * One project's assignment to a single compliance standard version: §20's overall status summary (the raw counts always
 * beside the calculated percentage, so the percentage cannot mislead), archive and unarchive, and two `Tabs`: "Requirements"
 * (`ApplicabilityTree`, §8-§10, §12, §16) and "Reviews" (`ReviewsPanel`, §17). It replaces the assignment list in the full
 * content column (`ProjectCompliancePage`'s `selected` state) rather than opening a `SidePanel`, because a requirement tree
 * editor needs more than 420px. "Migrate to a newer version" (§27, `MigrateVersionModal`) is a row of the header menu while the
 * assignment is active; a migration opens the new assignment through `onMigrated`.
 */
import { useEffect, useState } from "react";
import { Spinner } from "../../components/Spinner";

import type { OrgUser } from "../../api/types";
import { ListActions, ListActionsMenu } from "../../components/ListActions";
import { RecordHeader } from "../../components/RecordHeader";
import { Tabs, tabPanelProps } from "../../components/Tabs";
import { useConfirmedAction } from "../../components/useConfirmedAction";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { ApplicabilityTree } from "./ApplicabilityTree";
import * as complianceApi from "./api";
import { MigrateVersionModal } from "./MigrateVersionModal";
import { ReviewsPanel } from "./ReviewsPanel";
import {
  COMPLIANCE_APPROVAL_STATE_LABEL,
  COMPLIANCE_OVERALL_STATE_LABEL,
  COMPLIANCE_STATUS_LABEL,
  type ComplianceStatus,
  type ProjectCompliance,
  type ProjectComplianceMigrationResult,
  type ProjectComplianceStatus,
} from "./types";
import { Badge } from "../../components/Badge";
import { useResetOnChange } from "../../hooks/useResetOnChange";
import { DetailCard } from "../../components/DetailCard";

type DetailTabKey = "requirements" | "reviews";

export function ProjectComplianceDetail({
  orgId,
  projectId,
  assignment,
  status,
  orgUsers,
  onBack,
  onArchiveToggled,
  onMigrated,
}: {
  orgId: string;
  projectId: string;
  assignment: ProjectCompliance;
  status: ProjectComplianceStatus | null;
  orgUsers: OrgUser[];
  onBack: () => void;
  onArchiveToggled: (updated: ProjectCompliance) => void;
  /** Called with the result of a version migration, whose new assignment replaces this one. */
  onMigrated: (result: ProjectComplianceMigrationResult) => void;
}) {
  const { showToast } = useToast();
  const [tab, setTab] = useState<DetailTabKey>("requirements");
  const [migrating, setMigrating] = useState(false);
  // `status` carries `standard_id` for an active assignment; an archived one (excluded from `GET .../status`) is resolved
  // client-side (`api.ts::resolveStandardIdForVersion`) because no endpoint gives it directly.
  const [fetchedStandardId, setFetchedStandardId] = useState<string | null>(null);
  const resolvedStandardId = status ? status.standard_id : fetchedStandardId;
  // Held in local state, not read off the `status` prop, so a nested requirement change can refresh it
  // (`handleAssessmentChanged`, `ApplicabilityTree`'s `onAssessmentChanged`) without the parent re-fetching its assignment list.
  const [liveStatus, setLiveStatus] = useState<ProjectComplianceStatus | null>(status);

  useResetOnChange([status], () => setLiveStatus(status));

  useEffect(() => {
    if (status) return;
    let cancelled = false;
    complianceApi.resolveStandardIdForVersion(orgId, assignment.standard_version_id).then((id) => {
      if (!cancelled) setFetchedStandardId(id);
    });
    return () => {
      cancelled = true;
    };
  }, [orgId, assignment.standard_version_id, status]);

  async function handleAssessmentChanged() {
    try {
      const statuses = await complianceApi.getProjectComplianceStatus(projectId);
      const updated = statuses.find((s) => s.project_compliance_id === assignment.id);
      if (updated) setLiveStatus(updated);
    } catch {
      // Best-effort refresh only — the tree's own badges are already the
      // authoritative live view; a failed status re-fetch here just leaves
      // this summary card at its previous value, not a broken page.
    }
  }

  async function handleArchiveToggle() {
    try {
      const updated = assignment.is_archived
        ? await complianceApi.unarchiveProjectCompliance(orgId, projectId, assignment.id)
        : await complianceApi.archiveProjectCompliance(orgId, projectId, assignment.id);
      showToast(assignment.is_archived ? "Assignment unarchived." : "Assignment archived.");
      onArchiveToggled(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update this assignment."), "error");
    }
  }

  const archiveAction = useConfirmedAction({
    label: assignment.is_archived ? "Unarchive" : "Archive",
    danger: !assignment.is_archived,
    title: assignment.is_archived ? "Unarchive this assignment?" : "Archive this assignment?",
    message: assignment.is_archived
      ? "This assignment will count as active again and reappear in the project's overall status."
      : "This assignment will be hidden from the active list and excluded from the project's overall status. Nothing is deleted.",
    onConfirm: handleArchiveToggle,
  });

  return (
    <div className="stack">
      <RecordHeader
        recordLabel="Compliance assignment"
        headingLevel="h2"
        back={{ onClick: onBack, label: "Compliance assignments" }}
        title={liveStatus ? `${liveStatus.standard_reference} — ${liveStatus.standard_name}` : "Compliance assignment"}
        subtitle={liveStatus?.version_label}
        actions={[
          ...(assignment.is_archived || resolvedStandardId === null
            ? []
            : [{ label: "Migrate to a newer version", onSelect: () => setMigrating(true) }]),
          archiveAction.item,
        ]}
      />
      {archiveAction.dialog}
      {migrating && resolvedStandardId !== null && (
        <MigrateVersionModal
          orgId={orgId} projectId={projectId} standardId={resolvedStandardId} assignment={assignment}
          onClose={() => setMigrating(false)}
          onMigrated={(result) => { setMigrating(false); onMigrated(result); }}
        />
      )}

      {assignment.is_archived && (
        <p className="text-muted">This assignment is archived. It is retained for history but no longer counted as active.</p>
      )}

      {liveStatus && (
        <DetailCard heading="Overall compliance status">
          <div className="row" style={{ flexWrap: "wrap", gap: "var(--space-6)" }}>
            <Stat label="Overall state" value={COMPLIANCE_OVERALL_STATE_LABEL[liveStatus.overall_compliance_state]} />
            <Stat label="Approval state" value={COMPLIANCE_APPROVAL_STATE_LABEL[liveStatus.overall_approval_state]} />
            <Stat
              label="Compliance"
              value={`${liveStatus.compliance_percentage.toFixed(1)}% (${liveStatus.applicable_count} of ${liveStatus.total_requirements} applicable)`}
            />
            <Stat label="Not applicable" value={String(liveStatus.not_applicable_count)} />
            <Stat label="Target date" value={liveStatus.target_compliance_date ?? "—"} />
            {liveStatus.has_non_compliant && (
              <Badge tone="danger">
                Contains non-compliant requirements
              </Badge>
            )}
            {!liveStatus.has_non_compliant && liveStatus.not_yet_assessed && (
              <Badge tone="warning">
                Not yet assessed
              </Badge>
            )}
          </div>
          <div className="row" style={{ flexWrap: "wrap", gap: "var(--space-4)" }}>
            {Object.entries(liveStatus.counts_by_status).map(([key, count]) => (
              <Badge key={key}>
                {COMPLIANCE_STATUS_LABEL[key as ComplianceStatus] ?? key}: {count}
              </Badge>
            ))}
          </div>
        </DetailCard>
      )}

      <Tabs<DetailTabKey>
        idPrefix="project-compliance-detail"
        active={tab}
        onChange={setTab}
        tabs={[
          { key: "requirements", label: "Requirements" },
          { key: "reviews", label: "Reviews" },
        ]}
      />
      {tab === "requirements" && (
        <div {...tabPanelProps("project-compliance-detail", "requirements")}>
          <div className="row" style={{ gap: "var(--space-3)", justifyContent: "flex-end" }}>
            <ListActionsMenu>
              <ListActions
                projectId={projectId} recordType="project_compliance_requirement" kindLabel="assessments"
                filters={`assignment=${assignment.id}`}
              />
              <ListActions
                projectId={projectId} recordType="compliance_required_action_assessment" kindLabel="required actions"
                filters={`assignment=${assignment.id}`}
              />
            </ListActionsMenu>
          </div>
          {resolvedStandardId === null ? (
            <Spinner />
          ) : (
            <ApplicabilityTree
              orgId={orgId}
              projectId={projectId}
              standardId={resolvedStandardId}
              versionId={assignment.standard_version_id}
              projectComplianceId={assignment.id}
              orgUsers={orgUsers}
              onAssessmentChanged={handleAssessmentChanged}
            />
          )}
        </div>
      )}
      {tab === "reviews" && (
        <div {...tabPanelProps("project-compliance-detail", "reviews")}>
          <ReviewsPanel
            scope={{ kind: "project", projectId, projectComplianceId: assignment.id }} organizationId={orgId} orgUsers={orgUsers}
          />
        </div>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stack" style={{ gap: "0.1rem" }}>
      <span className="text-muted" style={{ fontSize: "0.8rem" }}>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
