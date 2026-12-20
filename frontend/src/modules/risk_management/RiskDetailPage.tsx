/**
 * Module: modules/risk_management/RiskDetailPage
 *
 * A single risk's full detail as a routed page (`/projects/:projectId/modules/risk_management/risks/:riskId`, the path
 * `module.ts` also declares for `artefactPaths`). A risk carries a lifecycle with a dialog per move, treatment
 * verdicts, a review history, versions, attachments, comments and a Links panel, so it is a page rather than a
 * `SidePanel` (docs/ux-style-guide.md "Pattern: entity detail panel").
 *
 * The page fetches its own data. Edit is a Modal layer that sends only changed fields (a new version). The matrix
 * shows where the risk sits, inherent and residual, on the project's configured grid. The Links panel makes the
 * relationships (Mitigated by, Treated by, Verified by, ...); `RiskTreatmentsPanel` records whether each treatment
 * works. Every mutating control renders whatever the role; the backend enforces Risk Manager / Risk Acceptor and a 403
 * surfaces as a toast or in the dialog.
 */
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { api } from "../../api/client";
import type { OrgUser, Project } from "../../api/types";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { RecordActivity } from "../../components/RecordActivity";
import { recordActivityKey } from "../../components/recordActivityKey";
import { RecordTags } from "../../components/RecordTags";
import { DetailLayout } from "../../components/DetailLayout";
import { RecordDiscussion } from "../../components/RecordDiscussion";
import { RecordHeader } from "../../components/RecordHeader";
import { useArchiveAction } from "../../components/useConfirmedAction";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { MarkdownView } from "../../components/MarkdownView";
import { RecordField, RecordFieldGroup, VersionHistoryTable } from "../../components/RecordDetailParts";
import { Spinner } from "../../components/Spinner";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { riskApi } from "./api";
import { diffRiskFields, valuesFromRisk } from "./riskFields";
import { RiskFormModal } from "./RiskFormModal";
import { RiskMatrix } from "./RiskMatrix";
import { RiskRatingBadge } from "./RiskRatingBadge";
import { RiskReviewsPanel } from "./RiskReviewsPanel";
import { RiskTransitionDialog } from "./RiskTransitionDialog";
import { RiskTreatmentsPanel } from "./RiskTreatmentsPanel";
import {
  CONSEQUENCE_AXIS, DETECTABILITY_AXIS, levelName, LIKELIHOOD_AXIS, useRiskScheme,
} from "./useRiskScheme";
import { RISK_MAIN_PATH, RISK_STATUS_DESCRIPTION, RISK_STATUS_LABEL, RISK_STATUS_TONE, TREATMENT_STRATEGY_LABEL } from "./types";
import type { Risk, RiskFieldValues, RiskStatus, RiskVersion } from "./types";
import { Badge } from "../../components/Badge";
import { RISK_HELP } from "./help";
import { DetailCard } from "../../components/DetailCard";
import type { ActionMenuItem } from "../../components/ActionMenu";
import { lifecycleSteps } from "../../components/lifecycleSteps";
import { useApprovalStatus } from "../../hooks/useApprovalStatus";
import { useProjectLifecycle } from "../../hooks/useProjectLifecycle";
import { useSkipSteps } from "../../components/useSkipSteps";
import { withLifecycleSkip } from "../../api/client";

/** Why the signed-off assessment of an accepted risk cannot be changed. */
const ACCEPTED_LOCKED_REASON = "Locked: the rating, acceptance criteria and treatment strategy are signed off.";

/** Outcome statuses, drawn as the one branch step while current. */
const OUTCOME_STATUSES: readonly RiskStatus[] = ["accepted", "transferred", "avoided", "realised", "rejected", "withdrawn"];

/** The menu row that moves a risk to a status other than the next forward step. */
function moveLabel(target: RiskStatus): string {
  if (OUTCOME_STATUSES.includes(target)) return `Mark as ${RISK_STATUS_LABEL[target]}`;
  return `Return to ${RISK_STATUS_LABEL[target]}`;
}

/** "Likely × Major" (and "× Undetectable" when scored), or "—" when nothing is set. */
function levelSummary(
  scheme: ReturnType<typeof useRiskScheme>, likelihood: string | null, consequence: string | null, detectability: string | null,
): string {
  const parts = [
    levelName(scheme, LIKELIHOOD_AXIS, likelihood),
    levelName(scheme, CONSEQUENCE_AXIS, consequence),
    ...(detectability ? [levelName(scheme, DETECTABILITY_AXIS, detectability)] : []),
  ];
  return parts.every((p) => p === "—") ? "—" : parts.join(" × ");
}

export function RiskDetailPage() {
  const { projectId, riskId } = useParams<{ projectId: string; riskId: string }>();
  const lifecycle = useProjectLifecycle(projectId, "risk");
  const { user } = useAuth();
  const { showToast } = useToast();
  const scheme = useRiskScheme(projectId);

  const [project, setProject] = useState<Project | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [riskTypes, setRiskTypes] = useState<{ id: string; name: string }[]>([]);
  const [risk, setRisk] = useState<Risk | null>(null);
  const approval = useApprovalStatus(projectId ? { projectId } : null, "risk", risk?.id, risk?.status);
  const [versions, setVersions] = useState<RiskVersion[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [treatmentsRefresh, setTreatmentsRefresh] = useState(0);
  const [moveTarget, setMoveTarget] = useState<RiskStatus | null>(null);

  useEffect(() => {
    if (!projectId || !riskId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((proj) => {
      setProject(proj);
      api.get<OrgUser[]>(`/api/v1/orgs/${proj.organization_id}/users`).then(setOrgUsers).catch(() => setOrgUsers([]));
    });
    riskApi
      .listTypes(projectId)
      .then((types) => setRiskTypes(types.filter((t) => t.is_enabled).map((t) => ({ id: t.id, name: t.name }))))
      .catch(() => setRiskTypes([]));
    riskApi.get(projectId, riskId).then(setRisk).catch((err) => {
      setLoadError(toErrorMessage(err, "This Risk could not be found, or you do not have access to it."));
    });
  }, [projectId, riskId]);

  const version = risk?.version_number;
  useEffect(() => {
    if (!projectId || !riskId || version === undefined) return;
    let active = true;
    riskApi.listVersions(projectId, riskId).then((list) => active && setVersions(list)).catch(() => active && setVersions([]));
    return () => {
      active = false;
    };
  }, [projectId, riskId, version]);

  /** Reloads the risk (its derived fields move when treatments, reviews or links change). */
  async function reloadRisk() {
    if (!projectId || !riskId) return;
    try {
      setRisk(await riskApi.get(projectId, riskId));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not refresh this Risk."), "error");
    }
  }

  async function saveEdit(values: RiskFieldValues, changeNote: string) {
    if (!projectId || !risk) return;
    setFormError(null);
    const changed = diffRiskFields(valuesFromRisk(risk), values);
    if (Object.keys(changed).length === 0) {
      showToast("Nothing changed.");
      setEditing(false);
      return;
    }
    try {
      const updated = await riskApi.update(projectId, risk.id, { ...changed, change_note: changeNote });
      showToast("Risk updated.");
      setEditing(false);
      setRisk(updated);
    } catch (err) {
      setFormError(toErrorMessage(err, "Could not update this Risk."));
    }
  }

  const archive = useArchiveAction({
    noun: "Risk",
    isArchived: risk?.is_archived ?? false,
    hidden: !risk,
    archiveBody: "This Risk will no longer appear in the active register. Nothing is deleted, and it remains available for historical purposes.",
    onToggle: async () => {
      if (!projectId || !risk) return;
      try {
        setRisk(await (risk.is_archived ? riskApi.unarchive(projectId, risk.id) : riskApi.archive(projectId, risk.id)));
        showToast(risk.is_archived ? "Risk unarchived." : "Risk archived.");
      } catch (err) {
        showToast(toErrorMessage(err, "Could not update this Risk."), "error");
      }
    },
  });

  const skipSteps = useSkipSteps<Risk>({
    lifecycle, current: risk?.status ?? "", labels: RISK_STATUS_LABEL, noun: "Risk",
    move: (target, reason) => {
      if (!projectId || !risk) return Promise.reject(new Error("This move is not available."));
      return withLifecycleSkip(reason, () => riskApi.transition(projectId, risk.id, target as RiskStatus, ""));
    },
    onMoved: setRisk,
    hidden: risk?.is_archived ?? false,
  });

  if (!projectId || !riskId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (risk === null || project === null) return <Spinner />;

  // The next forward move, when the backend allows it; every other allowed move is a row of the actions menu.
  const nextOnPath = lifecycle.nextOnPath(RISK_MAIN_PATH, risk.status) as RiskStatus | undefined;
  const promoteTo: RiskStatus | undefined = risk.is_archived ? undefined
    : OUTCOME_STATUSES.includes(risk.status) && risk.status !== "withdrawn" ? "completed"
    : nextOnPath;
  const promote = promoteTo && risk.allowed_next_statuses.includes(promoteTo)
    ? { to: promoteTo, onPromote: () => setMoveTarget(promoteTo) }
    : undefined;
  const moveRows: ActionMenuItem[] = risk.is_archived ? [] : risk.allowed_next_statuses
    .filter((s) => s !== promote?.to && s !== "withdrawn" && risk.status !== "completed" && risk.status !== "withdrawn")
    .map((s) => ({ label: moveLabel(s), onSelect: () => setMoveTarget(s), danger: s === "rejected" }));
  const offPathStep = OUTCOME_STATUSES.includes(risk.status) ? {
    key: risk.status,
    label: RISK_STATUS_LABEL[risk.status],
    description: RISK_STATUS_DESCRIPTION[risk.status],
    after: risk.status === "rejected" ? "identified" : risk.status === "withdrawn" ? "accepted" : "assessed",
    ...(risk.status === "accepted" ? { locked: true, lockedReason: ACCEPTED_LOCKED_REASON } : {}),
  } : undefined;

  const userNames = Object.fromEntries(orgUsers.map((u) => [u.user_id, u.display_name]));

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "risk", artefactId: risk.id } : undefined}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="risk" artefactId={risk.id} refreshToken={recordActivityKey(risk)} /> : undefined}
      aside={
        <ArtefactLinksPanel
          projectId={projectId}
          artefactType="risk"
          artefactId={risk.id}
          onChanged={() => {
            setTreatmentsRefresh((n) => n + 1);
            void reloadRisk();
          }}
        />
      }
    >
      <RecordHeader
        recordLabel="Risk"
        title={risk.title}
        code={risk.unique_code}
        copy={{ artefactType: "risk", code: risk.unique_code, projectId }}
        approval={approval.status}
        tags={projectId ? <RecordTags projectId={projectId} artefactType="risk" artefactId={risk.id} /> : undefined}
        back={{ to: `/projects/${projectId}/modules/risk_management/risks`, label: "Risks" }}
        badges={
          <>
            {risk.is_review_overdue && <Badge tone="danger">Review overdue</Badge>}
            {risk.is_archived && <Badge tone="muted">Archived</Badge>}
            <Badge tone={RISK_STATUS_TONE[risk.status]}>{RISK_STATUS_LABEL[risk.status]}</Badge>
          </>
        }
        version={risk.version_number}
        subtitle={
          <>
            {risk.risk_type_name ?? "No type"} · Owner: <PrincipalBadge principal={risk.owner} /> ·{" "}
            {risk.treatment_strategy ? `Strategy: ${TREATMENT_STRATEGY_LABEL[risk.treatment_strategy]}` : "No treatment strategy"}
          </>
        }
        onEdit={risk.is_archived ? undefined : () => setEditing(true)}
        endState={{
          artefactType: "risk", recordId: risk.id, projectId, onChanged: () => void reloadRisk(),
          stateLabels: RISK_STATUS_LABEL, refreshKey: risk.status,
        }}
        actions={[skipSteps.menuRow, ...moveRows, archive.item]}
        lifecycle={{
          steps: lifecycle.visibleSteps(lifecycleSteps(RISK_MAIN_PATH, RISK_STATUS_LABEL, { descriptions: RISK_STATUS_DESCRIPTION }), risk.status),
          current: risk.status,
          offPath: offPathStep,
          promote,
          skip: skipSteps.track,
        }}
      />
      {archive.dialog}
      {skipSteps.dialog}

      {moveTarget && (
        <RiskTransitionDialog
          risk={risk}
          target={moveTarget}
          onClose={() => setMoveTarget(null)}
          onTransition={async (status, comment) => {
            setRisk(await riskApi.transition(projectId, risk.id, status, comment));
            showToast(`Risk moved to ${RISK_STATUS_LABEL[status]}.`);
          }}
        />
      )}
        <DetailCard>
          {risk.statement && <MarkdownView text={risk.statement} />}
          {risk.cause && <RecordField markdown label="Cause" value={risk.cause} />}
          {risk.risk_event && <RecordField markdown label="Risk event" value={risk.risk_event} />}
          {risk.consequence && <RecordField markdown label="Consequence" value={risk.consequence} />}
          {risk.acceptance_criteria && <RecordField markdown label="Acceptance criteria" value={risk.acceptance_criteria} />}
        </DetailCard>

        <DetailCard heading="Rating">
          <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
            <RecordFieldGroup help={RISK_HELP.riskInherent} label="Inherent">
              <RiskRatingBadge rating={risk.inherent_rating} />
              <span className="text-muted">
                {levelSummary(scheme, risk.inherent_likelihood_level_id, risk.inherent_consequence_level_id, risk.inherent_detectability_level_id)}
              </span>
            </RecordFieldGroup>
            <RecordFieldGroup help={RISK_HELP.riskResidual} label="Residual">
              <RiskRatingBadge rating={risk.residual_rating} />
              <span className="text-muted">
                {levelSummary(scheme, risk.residual_likelihood_level_id, risk.residual_consequence_level_id, risk.residual_detectability_level_id)}
              </span>
            </RecordFieldGroup>
            <RecordFieldGroup help={RISK_HELP.riskTreatmentSummary} label="Treatment">
              <Badge tone={risk.is_effectively_treated ? "accent" : "muted"}>
                {risk.is_effectively_treated ? `${risk.effective_treatment_count} effective` : "No effective treatment"}
              </Badge>
            </RecordFieldGroup>
          </div>
          <RiskMatrix scheme={scheme} risks={[risk]} basis="both" />
        </DetailCard>

        <RiskTreatmentsPanel projectId={projectId} riskId={risk.id} refreshToken={treatmentsRefresh} onChanged={reloadRisk} />
        <RiskReviewsPanel risk={risk} scheme={scheme} userNames={userNames} onRecorded={reloadRisk} />

        <VersionHistoryTable<RiskVersion>
          versions={versions}
          columns={[
            { header: "Status", render: (v) => RISK_STATUS_LABEL[v.status] },
            { header: "Owner", render: (v) => <PrincipalBadge principal={v.owner} /> },
            { header: "Inherent", render: (v) => levelSummary(scheme, v.inherent_likelihood_level_id, v.inherent_consequence_level_id, v.inherent_detectability_level_id) },
            { header: "Residual", render: (v) => levelSummary(scheme, v.residual_likelihood_level_id, v.residual_consequence_level_id, v.residual_detectability_level_id) },
          ]}
        />

        <RecordDiscussion
          api={riskApi}
          scopeId={projectId}
          recordId={risk.id}
          noun="Risk"
          currentUserId={user?.id}
          attachmentsReadOnly={risk.is_archived}
          attachmentsHint="This Risk is archived; new attachments can no longer be added."
        />

      {editing && (
        <RiskFormModal
          initial={risk}
          scheme={scheme}
          riskTypes={riskTypes}
          orgUsers={orgUsers}
          organizationId={project.organization_id}
          projectId={projectId}
          currentUserId={user?.id}
          error={formError}
          onCancel={() => { setEditing(false); setFormError(null); }}
          onSave={saveEdit}
        />
      )}
    </DetailLayout>
  );
}
