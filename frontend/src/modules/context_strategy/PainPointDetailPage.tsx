/**
 * Module: modules/context_strategy/PainPointDetailPage
 *
 * A single Pain Point's full detail: fields, lifecycle actions, attachments, comments and relationships. It mirrors
 * `StrategyDetailPage.tsx` with three differences:
 *
 * 1. Project-scoped only: no `organizationId` route parameter and always `projectPainPointApi`.
 * 2. A branching lifecycle: from `TRIAGED` the page offers Accept, Reject and Mark Duplicate
 *    (`service._PP_ALLOWED_TRANSITIONS[TRIAGED]`). Confirmation tiers follow `docs/ux-style-guide.md`: `triage` is a
 *    plain click; `reject` and `mark-duplicate` use a `ConfirmDialog` with a mandatory comment, matching the backend
 *    (both `project_router` endpoints return 400 without one); `accept`, `address` and `close` use one with an
 *    optional comment.
 * 3. Evidence upload is open to any project member and only removal is manager-gated, as the backend allows. Every
 *    mutating control renders whatever the caller's role (see `StrategyDetailPage.tsx`) and a 403 surfaces as a toast;
 *    `is_locked` covers only the terminal states `REJECTED`, `DUPLICATE` and `CLOSED`
 *    (`service.PAIN_POINT_LOCKED_STATUSES`), so no manager-only conditional is needed.
 *
 * The page hosts `PainPointScoringPanel` (per-persona Severity/Frequency/Confidence scoring and the chosen-when-viewing
 * roll-up) and an "Intentional" badge for deliberate limitations.
 *
 * `owner` (a user, an organisation group or a project group) is assigned through `RecordPrincipalField`, not a
 * `PainPointFormModal` field (see `types.ts` `PainPointFieldValues`). The page loads the project's organisation user
 * list once and calls `projectPainPointApi.update` with the current content fields plus the chosen `owner`.
 */
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import type { FileAsset, OrgUser, PrincipalRef, Project } from "../../api/types";
import { api } from "../../api/client";
import { ArtefactLinksPanel } from "../../components/ArtefactLinksPanel";
import { RecordActivity } from "../../components/RecordActivity";
import { recordActivityKey } from "../../components/recordActivityKey";
import { RecordTags } from "../../components/RecordTags";
import { RecordField, RecordPrincipalField } from "../../components/RecordDetailParts";
import { ArtefactCommentsSection } from "../../components/ArtefactCommentsSection";
import { toggledReaction } from "../../components/commentReactions";
import { CommentConfirmDialog } from "../../components/CommentConfirmDialog";
import { DetailLayout } from "../../components/DetailLayout";
import { FileAttachmentList } from "../../components/FileAttachmentList";
import { Spinner } from "../../components/Spinner";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { projectPainPointApi } from "./api";
import { PainPointFormModal } from "./PainPointFormModal";
import { PainPointScoringPanel } from "./PainPointScoringPanel";
import { PAIN_POINT_PRIORITY_LABEL, PAIN_POINT_STATUS_DESCRIPTION, PAIN_POINT_STATUS_LABEL, PAIN_POINT_STATUS_TONE, TERMINAL_LOCKED_REASON } from "./types";
import type { EffectivePainPointType, PainPoint, PainPointComment, PainPointFieldValues } from "./types";
import { RecordHeader } from "../../components/RecordHeader";
import { lifecycleSteps } from "../../components/lifecycleSteps";
import type { LifecyclePromote } from "../../components/LifecycleTrack";
import { useArchiveAction } from "../../components/useConfirmedAction";
import { Badge } from "../../components/Badge";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useProjectLifecycle } from "../../hooks/useProjectLifecycle";
import { useSkipSteps } from "../../components/useSkipSteps";
import { withLifecycleSkip } from "../../api/client";
import { DetailCard } from "../../components/DetailCard";

/** The three optional-comment, positive/neutral-progression actions —
 * mirrors `StrategyDetailPage.tsx`'s `TransitionAction`/`TRANSITION_COPY`
 * shape for its own `approve`/`activate`/`supersede`/`retire` tier. */
type OptionalCommentAction = "accept" | "address" | "close";

const OPTIONAL_COMMENT_COPY: Record<OptionalCommentAction, { title: string; body: string; confirmLabel: string }> = {
  accept: {
    title: "Accept this Pain Point?",
    body: "This moves it into active work. A comment is optional.",
    confirmLabel: "Accept",
  },
  address: {
    title: "Mark this Pain Point addressed?",
    body: "This records that the underlying problem has been dealt with. A comment is optional.",
    confirmLabel: "Address",
  },
  close: {
    title: "Complete this Pain Point?",
    body: "This ends its lifecycle. A comment is optional.",
    confirmLabel: "Complete",
  },
};

/** The two mandatory-comment, negative/terminal-branch actions — mirrors
 * this codebase's standing "comment required on a negative/terminal-branch
 * outcome" convention (`StrategyDetailPage.tsx`'s `send-back`). */
type MandatoryCommentAction = "reject" | "mark_duplicate";

const MANDATORY_COMMENT_COPY: Record<MandatoryCommentAction, { title: string; hint: string; confirmLabel: string }> = {
  reject: {
    title: "Reject this Pain Point?",
    hint: "A comment explaining why is required.",
    confirmLabel: "Reject",
  },
  mark_duplicate: {
    title: "Mark this Pain Point a duplicate?",
    hint: "A comment naming the canonical Pain Point is required. To record a real link to it, use the Relationships section's \"Duplicate of another Pain Point\" option too.",
    confirmLabel: "Mark duplicate",
  },
};

/** The move request that enters each later step a skip may target. */
const SKIP_ACTIONS: Record<string, "accept" | "address" | "close"> = { accepted: "accept", addressed: "address", completed: "close" };

const MAIN_PATH = ["submitted", "triaged", "accepted", "addressed", "completed"] as const;

export function PainPointDetailPage() {
  const { projectId, painPointId } = useParams<{ projectId: string; painPointId: string }>();
  const { user } = useAuth();
  const { showToast } = useToast();

  const [project, setProject] = useState<Project | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [painPoint, setPainPoint] = useState<PainPoint | null>(null);
  const lifecycle = useProjectLifecycle(projectId, "pain_point");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [types, setTypes] = useState<EffectivePainPointType[]>([]);
  const [comments, setComments] = useState<PainPointComment[] | null>(null);
  const [files, setFiles] = useState<FileAsset[]>([]);

  const [editing, setEditing] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [optionalAction, setOptionalAction] = useState<OptionalCommentAction | null>(null);
  const [mandatoryAction, setMandatoryAction] = useState<MandatoryCommentAction | null>(null);

  useEffect(() => {
    if (!projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((p) => {
      setProject(p);
      void api.get<OrgUser[]>(`/api/v1/orgs/${p.organization_id}/users`).then(setOrgUsers).catch(() => setOrgUsers([]));
    });
    void projectPainPointApi.listTypes(projectId).then(setTypes).catch(() => setTypes([]));
  }, [projectId]);

  useEffect(() => {
    if (!projectId || !painPointId) return;
    projectPainPointApi.get(projectId, painPointId).then(setPainPoint).catch((err) => {
      setLoadError(toErrorMessage(err, "This Pain Point could not be found, or you do not have access to it."));
    });
  }, [projectId, painPointId]);

  /** Reads the record again after a move made outside this page's own actions. */
  async function reloadRecord() {
    if (!projectId || !painPointId) return;
    try {
      setPainPoint(await projectPainPointApi.get(projectId, painPointId));
    } catch (err) {
      showToast(toErrorMessage(err, "Could not reload this Pain Point."), "error");
    }
  }

  async function reloadCommentsAndFiles() {
    if (!projectId || !painPointId) return;
    try {
      const [c, f] = await Promise.all([
        projectPainPointApi.listComments(projectId, painPointId),
        projectPainPointApi.listFiles(projectId, painPointId),
      ]);
      setComments(c);
      setFiles(f);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load this Pain Point's comments/files."), "error");
    }
  }

  useLoadOnChange(reloadCommentsAndFiles, [projectId, painPointId]);

  async function runTransition(action: () => Promise<PainPoint>, successMessage: string) {
    try {
      const updated = await action();
      showToast(successMessage);
      setPainPoint(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update this Pain Point."), "error");
    }
  }

  const skipSteps = useSkipSteps<PainPoint>({
    lifecycle, current: painPoint?.status ?? "", labels: PAIN_POINT_STATUS_LABEL, noun: "Pain Point",
    move: (target, reason) => {
      if (!projectId || !painPoint || !(target in SKIP_ACTIONS)) return Promise.reject(new Error("This move is not available."));
      return withLifecycleSkip(reason, () => projectPainPointApi[SKIP_ACTIONS[target]](projectId, painPoint.id));
    },
    onMoved: setPainPoint,
  });

  async function saveEdit(values: PainPointFieldValues) {
    if (!projectId || !painPoint) return;
    setFormError(null);
    try {
      const updated = await projectPainPointApi.update(projectId, painPoint.id, { ...values, owner: painPoint.owner });
      showToast("Pain Point updated.");
      setEditing(false);
      setPainPoint(updated);
    } catch (err) {
      setFormError(toErrorMessage(err, "Could not update this Pain Point."));
    }
  }

  async function assignOwner(owner: PrincipalRef | null) {
    if (!projectId || !painPoint) return;
    try {
      const updated = await projectPainPointApi.update(projectId, painPoint.id, {
        pain_point_type_id: painPoint.pain_point_type_id, title: painPoint.title, description: painPoint.description,
        source: painPoint.source, impact: painPoint.impact, evidence: painPoint.evidence, priority: painPoint.priority,
        date_identified: painPoint.date_identified, owner,
      });
      showToast("Owner updated.");
      setPainPoint(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update this Pain Point's owner."), "error");
    }
  }

  const archive = useArchiveAction({
    noun: "Pain Point",
    isArchived: painPoint?.is_archived ?? false,
    hidden: !painPoint,
    archiveBody: "This Pain Point will no longer appear in the active list. Nothing is deleted, and it remains available for historical purposes.",
    onToggle: async () => {
      if (!projectId || !painPoint) return;
      await runTransition(
        () => (painPoint.is_archived ? projectPainPointApi.unarchive(projectId, painPoint.id) : projectPainPointApi.archive(projectId, painPoint.id)),
        painPoint.is_archived ? "Pain Point unarchived." : "Pain Point archived.",
      );
    },
  });

  if (!projectId || !painPointId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (painPoint === null) return <Spinner />;

  /** Attaches a file to this record: the Attachments card and the Markdown fields' Picture button share it. */
  const uploadAttachment = async (file: File): Promise<FileAsset> => {
    const asset = await projectPainPointApi.uploadFile(projectId, painPoint.id, file);
    setFiles((prev) => [...prev, asset]);
    return asset;
  };

  // The next forward move: a plain call for triage, otherwise the move's comment dialog.
  // The move goes to the next step the project uses, so a project that turned Triaged off promotes Submitted straight to Accepted.
  const next = lifecycle.nextOnPath(MAIN_PATH, painPoint.status);
  let promote: LifecyclePromote | undefined;
  if (next === "triaged") {
    promote = { to: "triaged", onPromote: () => runTransition(() => projectPainPointApi.triage(projectId, painPoint.id), "Pain Point triaged.") };
  } else if (next === "accepted") {
    promote = { to: "accepted", onPromote: () => setOptionalAction("accept") };
  } else if (next === "addressed") {
    promote = { to: "addressed", onPromote: () => setOptionalAction("address") };
  } else if (next === "completed") {
    promote = { to: "completed", onPromote: () => setOptionalAction("close") };
  }

  // A rejected Pain Point (a duplicate is rejected with the original as its successor) ended after triage; a withdrawn one
  // was in work.
  const offPath = painPoint.status === "rejected" || painPoint.status === "withdrawn"
    ? {
        key: painPoint.status,
        label: PAIN_POINT_STATUS_LABEL[painPoint.status],
        description: PAIN_POINT_STATUS_DESCRIPTION[painPoint.status],
        locked: true,
        lockedReason: TERMINAL_LOCKED_REASON,
        after: lifecycle.lastOnPath(MAIN_PATH, painPoint.status === "rejected" ? "triaged" : "accepted"),
      }
    : undefined;

  return (
    <DetailLayout
      record={projectId ? { projectId, artefactType: "pain_point", artefactId: painPoint.id } : undefined}
      pictures={{ files, upload: uploadAttachment }}
      activity={projectId ? <RecordActivity projectId={projectId} artefactType="pain_point" artefactId={painPoint.id} refreshToken={recordActivityKey(painPoint)} /> : undefined}
      aside={
        <ArtefactLinksPanel
          projectId={projectId}
          artefactType="pain_point"
          artefactId={painPoint.id}
        />
      }
    >
      <RecordHeader
        recordLabel="Pain Point"
        title={painPoint.title}
        code={painPoint.unique_code}
        copy={{ artefactType: "pain_point", code: painPoint.unique_code, projectId }}
        tags={projectId ? <RecordTags projectId={projectId} artefactType="pain_point" artefactId={painPoint.id} /> : undefined}
        back={{ to: `/projects/${projectId}/modules/context_strategy/pain-points`, label: "Pain points" }}
        badges={
          <>
            {painPoint.is_intentional && <Badge tone="info">Intentional</Badge>}
            <Badge tone={PAIN_POINT_STATUS_TONE[painPoint.status]}>
              {PAIN_POINT_STATUS_LABEL[painPoint.status]}
            </Badge>
          </>
        }
        subtitle={
          <>
            {painPoint.pain_point_type_name} · {PAIN_POINT_PRIORITY_LABEL[painPoint.priority]} priority · identified {painPoint.date_identified}
          </>
        }
        onEdit={painPoint.is_locked ? undefined : () => setEditing(true)}
        endState={{
          artefactType: "pain_point", recordId: painPoint.id, projectId, onChanged: () => void reloadRecord(),
          stateLabels: PAIN_POINT_STATUS_LABEL, refreshKey: painPoint.status,
        }}
        actions={[
          skipSteps.menuRow,
          lifecycle.canMove(painPoint.status, "rejected", painPoint.status === "triaged") && { label: "Reject", danger: true, onSelect: () => setMandatoryAction("reject") },
          lifecycle.canMove(painPoint.status, "rejected", painPoint.status === "triaged") && { label: "Mark duplicate", onSelect: () => setMandatoryAction("mark_duplicate") },
          archive.item,
        ]}
        lifecycle={{
          steps: lifecycle.visibleSteps(
            lifecycleSteps(MAIN_PATH, PAIN_POINT_STATUS_LABEL, {
              descriptions: PAIN_POINT_STATUS_DESCRIPTION,
              locked: { completed: TERMINAL_LOCKED_REASON },
            }),
            painPoint.status,
          ),
          current: painPoint.status,
          offPath,
          promote,
          skip: skipSteps.track,
        }}
      />
      {archive.dialog}


        <DetailCard>
          {painPoint.description && <RecordField markdown math label="Description" value={painPoint.description} />}
          {painPoint.source && <RecordField markdown math label="Source" value={painPoint.source} />}
          {painPoint.impact && <RecordField markdown math label="Impact" value={painPoint.impact} />}
          {painPoint.evidence && <RecordField markdown math label="Evidence" value={painPoint.evidence} />}

          <RecordPrincipalField
            label="Owner" ariaLabel="Pain Point owner" principal={painPoint.owner} orgUsers={orgUsers}
            organizationId={project?.organization_id} projectId={projectId} readOnly={false} onChange={assignOwner}
          />
        </DetailCard>

        <PainPointScoringPanel projectId={projectId} painPointId={painPoint.id} locked={painPoint.is_locked} />


        <DetailCard heading="Evidence" rank="supporting">
          <FileAttachmentList
            files={files}
            disabled={painPoint.is_locked}
            emptyHint={painPoint.is_locked ? "This Pain Point has reached a terminal outcome; new evidence can no longer be added." : undefined}
            onUpload={async (file) => { await uploadAttachment(file); }}
            onRemove={async (fileId) => {
              await projectPainPointApi.unlinkFile(projectId, painPoint.id, fileId);
              setFiles((prev) => prev.filter((f) => f.id !== fileId));
            }}
          />
        </DetailCard>

        <ArtefactCommentsSection
          comments={comments ?? []}
          currentUserId={user?.id}
          onPost={async (body) => {
            const comment = await projectPainPointApi.addComment(projectId, painPoint.id, body);
            setComments((prev) => [...(prev ?? []), comment]);
            return comment;
          }}
          onEdit={async (commentId, body) => {
            const updated = await projectPainPointApi.editComment(projectId, painPoint.id, commentId, body);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? updated : c)));
          }}
          onDelete={async (commentId) => {
            await projectPainPointApi.deleteComment(projectId, painPoint.id, commentId);
            setComments((prev) => (prev ?? []).filter((c) => c.id !== commentId));
          }}
          onToggleReaction={async (commentId, reacted) => {
            await projectPainPointApi.reactToComment(projectId, painPoint.id, commentId, reacted);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? toggledReaction(c, reacted) : c)));
          }}
          onUploadAttachment={async (commentId, file) => {
            const asset = await projectPainPointApi.uploadCommentAttachment(projectId, painPoint.id, commentId, file);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? { ...c, attachments: [...c.attachments, asset] } : c)));
          }}
          onRemoveAttachment={async (commentId, fileId) => {
            await projectPainPointApi.removeCommentAttachment(projectId, painPoint.id, commentId, fileId);
            setComments((prev) => (prev ?? []).map((c) => (c.id === commentId ? { ...c, attachments: c.attachments.filter((a) => a.id !== fileId) } : c)));
          }}
        />

      {editing && (
        <PainPointFormModal
          initial={painPoint}
          types={types}
          error={formError}
          onCancel={() => { setEditing(false); setFormError(null); }}
          onSave={saveEdit}
        />
      )}

      {skipSteps.dialog}

      {optionalAction && (
        <CommentConfirmDialog
          title={OPTIONAL_COMMENT_COPY[optionalAction].title}
          intro={OPTIONAL_COMMENT_COPY[optionalAction].body}
          ariaLabel="Transition comment"
          confirmLabel={OPTIONAL_COMMENT_COPY[optionalAction].confirmLabel}
          onConfirm={async (comment) => {
            const action = optionalAction;
            setOptionalAction(null);
            await runTransition(
              () => projectPainPointApi[action](projectId, painPoint.id, comment),
              `Pain Point ${OPTIONAL_COMMENT_COPY[action].confirmLabel.toLowerCase()}ed.`,
            );
          }}
          onCancel={() => setOptionalAction(null)}
        />
      )}

      {mandatoryAction && (
        <CommentConfirmDialog
          title={MANDATORY_COMMENT_COPY[mandatoryAction].title}
          intro={MANDATORY_COMMENT_COPY[mandatoryAction].hint}
          commentLabel={mandatoryAction === "reject" ? "Rejection comment" : "Duplicate comment"}
          commentRequired
          confirmLabel={MANDATORY_COMMENT_COPY[mandatoryAction].confirmLabel}
          onConfirm={async (comment) => {
            const action = mandatoryAction;
            setMandatoryAction(null);
            if (action === "reject") {
              await runTransition(() => projectPainPointApi.reject(projectId, painPoint.id, comment), "Pain Point rejected.");
            } else {
              await runTransition(() => projectPainPointApi.markDuplicate(projectId, painPoint.id, comment), "Pain Point marked a duplicate.");
            }
          }}
          onCancel={() => setMandatoryAction(null)}
        />
      )}

    </DetailLayout>
  );
}
