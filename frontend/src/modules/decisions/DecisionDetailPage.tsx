/**
 * Module: modules/decisions/DecisionDetailPage
 *
 * A single Decision's full detail (management and full context) as a routed page
 * (`/projects/:projectId/modules/decisions/:decisionId`, `module.ts`). `docs/ux-style-guide.md` "Pattern: entity
 * detail panel" calls for a page here: the detail carries a comment thread, file attachments, a Links panel and three
 * or more lifecycle actions each with a `ConfirmDialog`. `ProjectDecisionsPage.tsx`'s rows link here.
 *
 * Fetches its own data on mount (`project`, `orgUsers`, `decisionTypes` and the `Decision` through
 * `decisionsApi.getDecision`), as `RequirementDetailPage.tsx` does, so the route is deep-linkable.
 *
 * The page offers what the reader may do (`useRecordRights`): a control they may not use is absent, and a next step they
 * may not make is a padlock with the reason. Content edit and file controls are also absent once `decision.is_locked`.
 */
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import type { OrgUser, Project } from "../../api/types";
import { api } from "../../api/client";
import { ArtefactCommentsSection } from "../../components/ArtefactCommentsSection";
import { toggledReaction } from "../../components/commentReactions";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { RecordActivity } from "../../components/RecordActivity";
import { recordActivityKey } from "../../components/recordActivityKey";
import { RecordTags } from "../../components/RecordTags";
import { ApprovalAdvisories } from "../../components/ApprovalAdvisories";
import { CommentConfirmDialog } from "../../components/CommentConfirmDialog";
import { lifecycleSteps } from "../../components/lifecycleSteps";
import { useApprovalStatus } from "../../hooks/useApprovalStatus";
import { useProjectLifecycle } from "../../hooks/useProjectLifecycle";
import { useSkipSteps } from "../../components/useSkipSteps";
import { withLifecycleSkip } from "../../api/client";
import { DetailLayout } from "../../components/DetailLayout";
import { FileAttachmentList } from "../../components/FileAttachmentList";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { RecordField, RecordFieldGroup } from "../../components/RecordDetailParts";
import { RecordHeader } from "../../components/RecordHeader";
import type { LifecyclePromote } from "../../components/LifecycleTrack";
import { Spinner } from "../../components/Spinner";
import { SupersedeAction } from "../../components/SupersedeAction";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import * as decisionsApi from "./api";
import { DecisionComparisonsCard } from "./comparisons/DecisionComparisonsCard";
import { DecisionFormModal } from "./DecisionFormModal";
import { DECISION_STATUS_DESCRIPTION, DECISION_STATUS_LABEL } from "./types";
import type { Decision, DecisionComment, DecisionFieldValues, DecisionTypeEntry } from "./types";
import type { FileAsset } from "../../api/types";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useRecordRights } from "../../hooks/useRecordRights";
import { useRecordCode } from "../../hooks/useRecordCode";
import { DetailCard } from "../../components/DetailCard";
import { MarkdownView } from "../../components/MarkdownView";
import { DECISIONS_HELP } from "./help";

/** The main path; a project may turn Under review off. */
const PATH = ["draft", "under_review", "approved"] as const;

/** Why an approved or withdrawn Decision cannot be edited directly. */
const LOCKED_REASON = "Locked: approved and withdrawn Decisions cannot be edited.";

export function DecisionDetailPage() {
  const { projectId, decisionId } = useParams<{ projectId: string; decisionId: string }>();
  const { user } = useAuth();
  const { showToast } = useToast();

  const recordCode = useRecordCode();
  const [project, setProject] = useState<Project | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [decisionTypes, setDecisionTypes] = useState<DecisionTypeEntry[]>([]);
  const [decision, setDecision] = useState<Decision | null>(null);
  const lifecycle = useProjectLifecycle(projectId, "decision");
  const approval = useApprovalStatus(projectId ? { projectId } : null, "decision", decision?.id, decision?.status);
  const rights = useRecordRights(projectId, "decision", decision?.id, decision?.updated_at);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [editing, setEditing] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [approving, setApproving] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [comments, setComments] = useState<DecisionComment[] | null>(null);
  const [files, setFiles] = useState<FileAsset[]>([]);

  useEffect(() => {
    if (!projectId || !decisionId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((proj) => {
      setProject(proj);
      api.get<OrgUser[]>(`/api/v1/orgs/${proj.organization_id}/users`).then(setOrgUsers);
    });
    decisionsApi.listDecisionTypes(projectId).then(setDecisionTypes);
    decisionsApi.getDecision(projectId, decisionId).then(setDecision).catch((err) => {
      setLoadError(toErrorMessage(err, "This Decision could not be found, or you do not have access to it."));
    });
  }, [projectId, decisionId]);

  async function reloadCommentsAndFiles() {
    if (!projectId || !decisionId) return;
    try {
      const [c, f] = await Promise.all([
        decisionsApi.listDecisionComments(projectId, decisionId),
        decisionsApi.listDecisionFiles(projectId, decisionId),
      ]);
      setComments(c);
      setFiles(f);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load this Decision's comments/files."), "error");
    }
  }

  useLoadOnChange(reloadCommentsAndFiles, [projectId, decisionId]);

  async function runTransition(action: () => Promise<Decision>, successMessage: string) {
    try {
      const updated = await action();
      showToast(successMessage);
      setDecision(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update this Decision."), "error");
    }
  }

  /** What the approver should know, read when an approval dialog opens. */
  const advisories = projectId && decision ? <ApprovalAdvisories projectId={projectId} artefactType="decision" recordId={decision.id} /> : null;

  const skipSteps = useSkipSteps<Decision>({
    lifecycle, current: decision?.status ?? "", labels: DECISION_STATUS_LABEL, noun: "Decision",
    move: (target, reason) => {
      if (!projectId || !decision) return Promise.reject(new Error("This move is not available."));
      if (target === "under_review") return withLifecycleSkip(reason, () => decisionsApi.submitDecisionForReview(projectId, decision.id));
      if (target === "approved") return withLifecycleSkip(reason, () => decisionsApi.approveDecision(projectId, decision.id));
      return Promise.reject(new Error("This move is not available."));
    },
    onMoved: setDecision,
    notice: (target) => (target === "approved" ? advisories : null),
    mayEnter: (state) => rights.may(state === "approved" ? "approve" : "submit"),
  });

  async function saveEdit(values: DecisionFieldValues) {
    if (!projectId || !decision) return;
    setFormError(null);
    try {
      const updated = await decisionsApi.updateDecision(projectId, decision.id, values);
      showToast("Decision updated.");
      setEditing(false);
      setDecision(updated);
    } catch (err) {
      setFormError(toErrorMessage(err, "Could not update this Decision."));
    }
  }

  if (!projectId || !decisionId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (decision === null || project === null) return <Spinner />;

  // The next forward move; Reject is a row of the actions menu.
  // It goes to the next step the project uses: with Under review turned off, Draft goes to Approved
  // through the approval dialog and the approver's permission.
  const next = lifecycle.nextOnPath(PATH, decision.status);
  const promote: LifecyclePromote | undefined =
    next === "under_review" ? rights.promote("submit", DECISION_STATUS_LABEL.under_review, {
      to: "under_review", onPromote: () => void runTransition(() => decisionsApi.submitDecisionForReview(projectId, decision.id), "Decision submitted for review."),
    })
    : next === "approved" ? rights.promote("approve", DECISION_STATUS_LABEL.approved, approval.approve("approved", () => setApproving(true)))
    : undefined;
  const offPathStep = decision.status === "rejected" || decision.status === "withdrawn" || decision.status === "abandoned" ? {
    key: decision.status,
    label: DECISION_STATUS_LABEL[decision.status],
    description: DECISION_STATUS_DESCRIPTION[decision.status],
    after: lifecycle.lastOnPath(PATH, decision.status === "rejected" || decision.status === "abandoned" ? "under_review" : "approved"),
    ...(decision.status === "withdrawn" ? { locked: true, lockedReason: LOCKED_REASON } : {}),
  } : undefined;
  const canEdit = rights.may("edit") && !decision.is_locked;

  /** Attaches a file to this record: the Attachments card and the Markdown fields' Picture button share it. */
  const uploadAttachment = async (file: File): Promise<FileAsset> => {
    const asset = await decisionsApi.uploadDecisionFile(projectId, decision.id, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  };

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "decision", artefactId: decision.id } : undefined}
      pictures={{ files, upload: canEdit ? uploadAttachment : undefined }}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="decision" artefactId={decision.id} refreshToken={recordActivityKey(decision)} /> : undefined}
      aside={
        <ArtefactLinksPanel
          projectId={projectId}
          artefactType="decision"
          artefactId={decision.id}
          actions={rights.may("edit") ? ({ reload }) => (
            <SupersedeAction
              artefactLabel="Decision"
              onDone={reload}
              loadCandidates={async () =>
                (await decisionsApi.listDecisions(projectId))
                  .filter((d) => d.id !== decision.id)
                  .map((d) => ({ id: d.id, label: `${recordCode.code(d.unique_code)} — ${d.title}` }))
              }
              onSupersede={async (oldId) => {
                await decisionsApi.createSupersession(projectId, decision.id, oldId);
              }}
            />
          ) : undefined}
        />
      }
    >
      <RecordHeader
        recordLabel="Decision"
        title={decision.title}
        code={decision.unique_code}
        copy={{ artefactType: "decision", code: decision.unique_code, projectId }}
        approval={approval.status}
        tags={projectId ? <RecordTags projectId={projectId} artefactType="decision" artefactId={decision.id} /> : undefined}
        back={{ to: `/projects/${projectId}/modules/decisions`, label: "Decisions" }}
        subtitle={decision.decision_type_name ?? "—"}
        onEdit={canEdit ? () => setEditing(true) : undefined}
        endState={{
          artefactType: "decision", recordId: decision.id, projectId,
          onChanged: () => void decisionsApi.getDecision(projectId, decision.id).then(setDecision),
          stateLabels: DECISION_STATUS_LABEL, refreshKey: decision.status,
        }}
        actions={[
          skipSteps.menuRow,
          rights.may("approve") && lifecycle.canMove(decision.status, "rejected", decision.status === "under_review") && { label: "Reject", danger: true, onSelect: () => setRejecting(true) },
        ]}
        lifecycle={{
          steps: lifecycle.visibleSteps(
            lifecycleSteps(PATH, DECISION_STATUS_LABEL, {
              descriptions: DECISION_STATUS_DESCRIPTION,
              locked: { approved: LOCKED_REASON },
            }),
            decision.status,
          ),
          current: decision.status,
          offPath: offPathStep,
          promote,
          skip: skipSteps.track,
        }}
      />
        <DetailCard>
          <MarkdownView math text={decision.decision_statement} />
          <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
            <RecordFieldGroup help={DECISIONS_HELP.decisionOwner} label="Owner"><PrincipalBadge principal={decision.owner} /></RecordFieldGroup>
            <RecordFieldGroup help={DECISIONS_HELP.decisionMaker} label="Decision maker"><PrincipalBadge principal={decision.decision_maker} /></RecordFieldGroup>
          </div>

          {decision.context && <RecordField markdown math label="Context" value={decision.context} />}
          {decision.options_considered && <RecordField markdown math label="Options considered" value={decision.options_considered} />}
          {decision.chosen_option && <RecordField markdown math label="Chosen option" value={decision.chosen_option} />}
          {decision.rationale && <RecordField markdown math label="Rationale" value={decision.rationale} />}
          {decision.consequences && <RecordField markdown math label="Consequences" value={decision.consequences} />}
          {decision.assumptions && <RecordField markdown math label="Assumptions" value={decision.assumptions} />}
          {decision.constraints && <RecordField markdown math label="Constraints" value={decision.constraints} />}
        </DetailCard>

        <DecisionComparisonsCard projectId={projectId} decisionId={decision.id} />

        {decision.document && (
          <DetailCard heading="Document">
            <MarkdownView math text={decision.document} />
          </DetailCard>
        )}

        <DetailCard heading="Attachments" rank="supporting">
          <FileAttachmentList
            files={files}
            disabled={!canEdit}
            emptyHint={decision.is_locked ? "This Decision is approved or withdrawn; new attachments can no longer be added." : !canEdit && files.length === 0 ? "No files are attached." : undefined}
            onUpload={async (file) => { await uploadAttachment(file); }}
            onRemove={async (fileId) => {
              await decisionsApi.unlinkDecisionFile(projectId, decision.id, fileId);
              setFiles((prev) => prev.filter((f) => f.id !== fileId));
            }}
          />
        </DetailCard>

        <ArtefactCommentsSection
          comments={comments ?? []}
          currentUserId={user?.id}
          onPost={async (body) => {
            const comment = await decisionsApi.addDecisionComment(projectId, decision.id, body);
            setComments((prev) => [...(prev ?? []), comment]);
            return comment;
          }}
          onEdit={async (commentId, body) => {
            const updated = await decisionsApi.editDecisionComment(projectId, decision.id, commentId, body);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? updated : c)));
          }}
          onDelete={async (commentId) => {
            await decisionsApi.deleteDecisionComment(projectId, decision.id, commentId);
            setComments((prev) => (prev ?? []).filter((c) => c.id !== commentId));
          }}
          onToggleReaction={async (commentId, reacted) => {
            await decisionsApi.reactToDecisionComment(projectId, decision.id, commentId, reacted);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? toggledReaction(c, reacted) : c)));
          }}
          onUploadAttachment={async (commentId, file) => {
            const asset = await decisionsApi.uploadDecisionCommentAttachment(projectId, decision.id, commentId, file);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? { ...c, attachments: [...c.attachments, asset] } : c)));
          }}
          onRemoveAttachment={async (commentId, fileId) => {
            await decisionsApi.removeDecisionCommentAttachment(projectId, decision.id, commentId, fileId);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? { ...c, attachments: c.attachments.filter((a) => a.id !== fileId) } : c)));
          }}
        />

      {editing && (
        <DecisionFormModal
          initial={decision}
          decisionTypes={decisionTypes}
          orgUsers={orgUsers}
          organizationId={project.organization_id}
          projectId={projectId}
          currentUserId={user?.id}
          error={formError}
          onCancel={() => { setEditing(false); setFormError(null); }}
          onSave={saveEdit}
        />
      )}

      {skipSteps.dialog}

      {approving && (
        <CommentConfirmDialog
          title="Approve this Decision?"
          intro="This records a formal approval in the audit trail. A comment is optional."
          notice={advisories}
          commentLabel="Approval comment"
          confirmLabel="Approve"
          onConfirm={async (comment) => {
            setApproving(false);
            await runTransition(() => decisionsApi.approveDecision(projectId, decision.id, comment), "Decision approved.");
          }}
          onCancel={() => setApproving(false)}
        />
      )}

      {rejecting && (
        <CommentConfirmDialog
          title="Reject this Decision?"
          intro="A comment explaining the rejection is required."
          commentLabel="Rejection comment"
          commentRequired
          confirmLabel="Reject"
          onConfirm={async (comment) => {
            setRejecting(false);
            await runTransition(() => decisionsApi.rejectDecision(projectId, decision.id, comment), "Decision rejected.");
          }}
          onCancel={() => setRejecting(false)}
        />
      )}
    </DetailLayout>
  );
}
